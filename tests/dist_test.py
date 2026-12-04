import sys,json
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
from ut_fixture import oracle,apply,summary,make
import os,openpyxl,datetime
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT; F=FIX
if not os.path.exists(F+'UT_3meses.xlsx'): make(F+'UT_3meses.xlsx')
if not os.path.exists(F+'UT_eco.xlsx'):
    _wb=openpyxl.Workbook();_ws=_wb.active;_ws.append(['Num vehiculo','last_date','% Conectado','Modelo de equipo'])
    for _d in (1,2): _ws.append(['ECO 1',datetime.datetime(2026,9,_d),1.0,'Queclink'])
    for _m in (9,10,11):
        for _d in (1,2): _ws.append(['ECO 2',datetime.datetime(2026,_m,_d),0.5,'Queclink'])
    _wb.save(F+'UT_eco.xlsx')
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:400])
OLD=['titulo_reporte','fecha_generacion','fecha_larga','total_vehiculos','uptime_promedio','meses_analizados','tipo_reporte']
SIX=['vehiculos_alto','vehiculos_medio','vehiculos_bajo','porcentaje_alto','porcentaje_medio','porcentaje_bajo']
def check(tag,pg,sm):
    pl=pg.evaluate("buildReportPayload('uptime')")
    T=sm['veh']
    chk(tag+': campos exactos (previos + 6)',sorted(pl)==sorted(OLD+SIX),sorted(pl))
    chk(tag+': todos cadenas',all(isinstance(v,str) for v in pl.values()))
    chk(tag+': conteos esperados',[pl['vehiculos_alto'],pl['vehiculos_medio'],pl['vehiculos_bajo']]==[str(sm['high']),str(sm['med']),str(sm['low'])],pl)
    chk(tag+': conteos suman total',int(pl['vehiculos_alto'])+int(pl['vehiculos_medio'])+int(pl['vehiculos_bajo'])==int(pl['total_vehiculos'])==T,pl)
    pc=lambda n:f'{n/T*100:.1f}%'
    chk(tag+': porcentajes con 1 decimal y %',[pl['porcentaje_alto'],pl['porcentaje_medio'],pl['porcentaje_bajo']]==[pc(sm['high']),pc(sm['med']),pc(sm['low'])],pl)
    s=sum(float(pl[k].rstrip('%')) for k in ('porcentaje_alto','porcentaje_medio','porcentaje_bajo'))
    chk(tag+': porcentajes suman 100 (±0.2 por redondeo)',abs(s-100)<=0.2,s)
    chk(tag+': ceros -> "0" y "0.0%"',all((pl[c]=='0')==(pl[p]=='0.0%') for c,p in zip(SIX[:3],SIX[3:])),pl)
    return pl
with sync_playwright() as p:
    b,pg,errs=new_page(p,HTML)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1500); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(1500)
    pg.set_input_files('#utFileInput',F+'UT_eco.xlsx'); pg.wait_for_timeout(2500)
    pl=check('ECO',pg,{'veh':2,'avg':75,'high':1,'med':0,'low':1})
    chk('ECO: 50.0% / 0.0% / 50.0%',[pl['porcentaje_alto'],pl['porcentaje_medio'],pl['porcentaje_bajo']]==['50.0%','0.0%','50.0%'])
    # medio con vehículos y filtros
    pg.set_input_files('#utFileInput',F+'UT_3meses.xlsx'); pg.wait_for_timeout(3000)
    recs,model=oracle(F+'UT_3meses.xlsx')
    def go(tag,mes='',lvl='',q=''):
        pg.select_option('#utFilterMes',mes); pg.select_option('#utFilterRange',lvl); pg.fill('#utSearch',q); pg.wait_for_timeout(600)
        return check(tag,pg,summary(apply(recs,mes,lvl,q),model))
    pl=go('sin filtros'); chk('Medio con vehículos (>0)',int(pl['vehiculos_medio'])>0,pl)
    go('mes oct',mes='2026-10'); go('mes nov',mes='2026-11')
    pl=go('nivel high',lvl='high'); chk('nivel high: medio y bajo en 0/0.0%',pl['vehiculos_medio']=='0' and pl['porcentaje_medio']=='0.0%' and pl['vehiculos_bajo']=='0' and pl['porcentaje_alto']=='100.0%',pl)
    go('nivel med',lvl='med'); go('nivel low',lvl='low')
    go('búsqueda PE250',q='PE250'); go('combinado',mes='2026-11',lvl='low'); go('3 filtros',mes='2026-09',lvl='low',q='PE2504')
    # autofill: el cuerpo enviado al worker incluye los seis campos
    pg.select_option('#utFilterMes',''); pg.select_option('#utFilterRange',''); pg.fill('#utSearch',''); pg.wait_for_timeout(500)
    body=pg.evaluate("""async()=>{let b=null;window.canvaWorkerFetch=async(u,o)=>{b=JSON.parse(o.body);return {ok:1}};
      await createCanvaDesign(buildReportPayload('uptime'),null,'t');return b}""")
    names={d['name']:d['text']['text'] for d in body['data']}
    chk('Autofill recibe los 6 campos como texto',all(k in names for k in SIX) and all(body['data'][i]['type']=='text' for i in range(len(body['data']))),names)
    pl=pg.evaluate("buildReportPayload('uptime')")
    chk('Autofill: valores = payload',all(names[k]==pl[k] for k in SIX))
    # vacío
    pg.fill('#utSearch','NOEXISTE'); pg.wait_for_timeout(500)
    m=pg.evaluate("(()=>{try{buildReportPayload('uptime');return 'ok'}catch(e){return e.message}})()")
    chk('vacío: error claro',m.startswith('No hay registros'),m)
    chk('sin errores de página',not errs,errs); b.close()
print(f'{sum(res)}/{len(res)} PASS'); sys.exit(0 if all(res) else 1)
