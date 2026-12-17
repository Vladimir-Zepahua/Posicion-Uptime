import sys,re,openpyxl,datetime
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
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
PREV=['titulo_reporte','fecha_generacion','fecha_larga','total_vehiculos','uptime_promedio','vehiculos_alto','vehiculos_bajo','meses_analizados','tipo_reporte']
SIX=['vehiculos_alto','vehiculos_medio','vehiculos_bajo','porcentaje_alto','porcentaje_medio','porcentaje_bajo']
PREV=[k for k in PREV if k not in SIX]+['registros_visibles','filtros_aplicados']   # PR #30
# PR #30: el Worker recibe estos valores y solo llena los campos reales de la plantilla (ver canva_test.py).
AUTOFILL="""()=>{const p=buildReportPayload('uptime');const r={};Object.keys(p).forEach(k=>{r[k]={type:'text',text:p[k]}});return r}"""
CAP="""async()=>{const rec=[];
 if(!window.__J){window.__J=window.jspdf.jsPDF;}
 const O=window.__J;
 window.jspdf.jsPDF=function(...a){const d=new O(...a);const t=d.text.bind(d);
   d.text=function(x,...r){rec.push(Array.isArray(x)?x.join(' '):String(x));return t(x,...r)};
   d.save=function(){rec.push('SAVE');return d};return d};
 window.jspdf.jsPDF.API=O.API;
 const img='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==';
 try{await triggerUtPdf(img,'motum')}catch(e){rec.push('ERR '+e.message)}
 return rec}"""
def collect(pg):
    pdf=pg.evaluate(CAP)
    pl=pg.evaluate("buildReportPayload('uptime')")
    exd=dict(pg.evaluate("_utExcelData().resumen"))   # por etiqueta (el resumen puede ganar filas de filtros)
    ex=[None,None,None,None,exd['Total de vehículos únicos'],exd['Uptime promedio de la flota (%)'],exd['Vehículos con uptime promedio < 70%']]
    dash=pg.evaluate("['utKpiVeh','utKpiAvg','utKpiBad','utGlobHigh','utGlobLow'].map(i=>document.getElementById(i).innerText.trim())")
    return pdf,pl,ex,dash
def check(tag,pg,exp):
    pdf,pl,ex,dash=collect(pg)
    T,A,H,M,L=exp['veh'],exp['avg'],exp['high'],exp['med'],exp['low']
    chk(f'{tag}: sin error PDF y guardado','SAVE' in pdf and not any(x.startswith('ERR') for x in pdf),[x for x in pdf if x.startswith('ERR')])
    chk(f'{tag}: Canva total/prom/alto/bajo',pl['total_vehiculos']==str(T) and pl['uptime_promedio']==f'{A:.1f}%' and pl['vehiculos_alto']==str(H) and pl['vehiculos_bajo']==str(L),pl)
    chk(f'{tag}: Canva campos previos + 6 de distribución',sorted(pl)==sorted(PREV+SIX),sorted(pl))
    chk(f'{tag}: Canva distribución Medio y porcentajes',pl['vehiculos_medio']==str(M) and [pl['porcentaje_alto'],pl['porcentaje_medio'],pl['porcentaje_bajo']]==[f'{n/T*100:.1f}%' for n in (H,M,L)],pl)
    af=pg.evaluate(AUTOFILL)
    chk(f'{tag}: valores para Canva: los 6 campos como texto con valores del payload',all(k in af and af[k]['type']=='text' and af[k]['text']==pl[k] for k in SIX),af)
    chk(f'{tag}: dashboard',int(dash[0])==T and abs(float(dash[1].rstrip('%'))-A)<0.06 and int(dash[2])==L and int(dash[3])==H and int(dash[4])==L,dash)
    chk(f'{tag}: Excel resumen',ex[4]==T and abs(ex[5]-A)<1e-6 and ex[6]==L,ex)
    txt=' | '.join(pdf)
    chk(f'{tag}: PDF total/prom/niveles',str(T) in pdf and f'{A:.1f}%' in txt and str(H) in pdf and str(M) in pdf and str(L) in pdf,[x for x in pdf][:40])
    pc=lambda n:f'{n/T*100:.1f}%'
    # PDF mensual rediseñado: el porcentaje puede ir solo («50.0%») o acompañado («50.0% del total»)
    chk(f'{tag}: PDF porcentajes vs vehículos únicos',all(any(x==pc(n) or x.startswith(pc(n)+' ') for x in pdf) for n in (H,M,L)),[x for x in pdf if '%' in x])
with sync_playwright() as p:
    b,pg,errs=new_page(p,HTML)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1500); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(1500)
    pg.set_input_files('#utFileInput',F+'UT_eco.xlsx'); pg.wait_for_timeout(2500)
    check('ECO obligatorio',pg,{'veh':2,'avg':75.0,'high':1,'med':0,'low':1})
    pdf=pg.evaluate(CAP); chk('ECO: no es promedio simple de 4 registros (62.5%)','62.5%' not in ' '.join(pdf))
    chk('ECO: 50.0% Alto y 50.0% Bajo en PDF',pdf.count('50.0%')>=2,[x for x in pdf if '%' in x])
    # 3 meses
    pg.set_input_files('#utFileInput',F+'UT_3meses.xlsx'); pg.wait_for_timeout(3000)
    recs,model=oracle(F+'UT_3meses.xlsx')
    def go(tag,mes='',lvl='',q=''):
        pg.select_option('#utFilterMes',mes); pg.select_option('#utFilterRange',lvl); pg.fill('#utSearch',q); pg.wait_for_timeout(600)
        f=apply(recs,mes,lvl,q); sm=summary(f,model); check(tag,pg,sm)
    go('sin filtros')
    go('mes oct',mes='2026-10'); go('mes nov',mes='2026-11')
    for l in ('high','med','low'): go('nivel '+l,lvl=l)
    go('búsqueda PE250',q='PE250'); go('mes+nivel',mes='2026-11',lvl='low'); go('3 filtros',mes='2026-09',lvl='low',q='PE2504')
    go('meses desiguales PE2506/PE2508',q='PE250')
    # vacío
    pg.fill('#utSearch','NOEXISTE'); pg.wait_for_timeout(600)
    r=pg.evaluate("(()=>{try{buildReportPayload('uptime');return 'ok'}catch(e){return e.message}})()")
    chk('vacío: Canva error claro',r.startswith('No hay registros'),r)
    pdf=pg.evaluate(CAP); chk('vacío: PDF no se genera','SAVE' not in pdf,pdf[:3])
    pg.click('#btnUtClear2'); pg.wait_for_timeout(500)
    sm=summary(recs,model); check('limpiar filtros',pg,sm)
    chk('sin errores de página',not errs,errs)
    b.close()
print(f'\n{sum(res)}/{len(res)} PASS'); sys.exit(0 if all(res) else 1)
