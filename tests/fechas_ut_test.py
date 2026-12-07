"""Mejora 14 — Fechas seriales de Excel sin desfase en Uptime Mensual (parseUtDate).
Datos 100 % sintéticos y deterministas, generados aquí. Se ejecuta en varias zonas horarias del navegador.
Uso: TZ=UTC python tests/fechas_ut_test.py [ruta_index.html] [ruta_index_main_para_compatibilidad]"""
import sys,os,datetime,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
ZONAS=['UTC','America/Mexico_City','Pacific/Pago_Pago','Asia/Tokyo','Pacific/Kiritimati']   # obligatorias: UTC y Ciudad de México
res=[]; skips=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
def skip(n,why): skips.append(n); print(f'SKIP {n} — {why}')
EPOCH=datetime.datetime(1899,12,30)
def serial(dt): return (dt-EPOCH).total_seconds()/86400
D=datetime.datetime
CASOS=[D(2026,11,1),D(2026,11,5),D(2026,11,30),D(2026,12,1),D(2026,12,31),D(2027,1,1),D(2028,2,29),D(2026,10,31)]
HORAS=[0,0.25,0.5,0.75,0.999]          # fracción de día
# Archivo: todos los registros de NOV-01, NOV-05 y NOV-30 (00:00, 06:00, 23:59) + uno de DIC-01 + filas inválidas
def fixture(path):
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['Num vehiculo','last_date','% Conectado','Modelo de equipo'])
    for v,base in (('ECO-1',0.95),('ECO-2',0.60)):
        for day in (1,5,30):
            for h,mi in ((0,0),(6,0),(23,59)): ws.append([v,D(2026,11,day,h,mi),base,'Queclink'])
    ws.append(['ECO-3',D(2026,12,1,0,0),0.8,'Concox'])           # cambio de mes
    ws.append(['ECO-3',D(2026,11,30,23,59),0.7,'Concox'])
    ws.append(['ECO-1',D(2026,11,12,0,0),'abc','Queclink'])      # % inválido: no suma día
    ws.append(['ECO-1',D(2026,11,13,0,0),-1,'Queclink'])         # % inválido: no suma día
    ws.append(['ECO-2',D(1999,11,14,0,0),0.9,'Queclink'])         # fuera de rango: no suma día
    wb.save(path)
FX=FIX+'fu_noviembre.xlsx'; fixture(FX)
CSV=FIX+'fu_fechas.csv'
open(CSV,'w').write('Num vehiculo,last_date,% Conectado,Modelo de equipo\n'
    'C-1,2026-11-01 00:00,0.9,C\nC-1,2026-11-05 23:30,0.9,C\nC-1,2026-11-30 00:00,0.9,C\nC-1,2026-12-01 00:00,0.9,C\n'
    'C-2,2026-11-05,0.8,C\nC-2,05/11/2026,0.8,C\nC-2,2026/11/30,0.8,C\n')
def open_ut(p,html,tz):
    os.environ['TZ_TEST']=tz
    b,pg,errs=new_page(p,html)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1000); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(1000)
    return b,pg,errs
def load(pg,path): pg.set_input_files('#utFileInput',path); pg.wait_for_timeout(2500)
def snap(pg):
    return pg.evaluate("""()=>({data:utData.map(r=>[r.vehiculo,r.monthKey,r.dias,Math.round(r.uptime*1e6)/1e6,r.level]),
      meses:[...document.querySelectorAll('#utFilterMes option')].map(o=>o.value),
      q:(typeof utQualityStats!=='undefined')?utQualityStats:null,pct:utPctStats,
      kpi:['utKpiVeh','utKpiAvg','utKpiBad','utKpiMeses'].map(i=>document.getElementById(i).textContent)})""")
F=lambda d:f'{d.year}-{d.month}-{d.day}'
utc_ref={}
with sync_playwright() as p:
    for tz in ZONAS:
        T=f'[{tz}]'
        b,pg,errs=open_ut(p,HTML,tz)
        # 1) conversión de seriales: día, mes y año de Excel, con y sin fracción
        vals=[serial(c)+h for c in CASOS for h in HORAS]
        got=pg.evaluate("vs=>vs.map(v=>{const d=parseUtDate(v);return d?[d.getFullYear(),d.getMonth()+1,d.getDate(),d.getHours(),d.getMinutes()]:null})",vals)
        exp=[[c.year,c.month,c.day,0,0] for c in CASOS for h in HORAS]
        chk(f'{T} seriales 01/11, 05/11, 30/11, 01/12/2026 (+ fin de año, bisiesto) con fracciones de día = día de Excel',got==exp,[(v,g,e) for v,g,e in zip(vals,got,exp) if g!=e][:4])
        for c in CASOS[:4]:
            g=pg.evaluate("v=>{const d=parseUtDate(v);return [d.getFullYear(),d.getMonth()+1,d.getDate()]}",serial(c))
            chk(f'{T} serial {serial(c):.0f} = {c:%d/%m/%Y}',g==[c.year,c.month,c.day],g)
        # 2) otros tipos de entrada: idéntico a parseDate
        same=pg.evaluate("""()=>{const ins=['2026-11-01','2026/11/30','01/11/2026','5-11-26','2026-11-30 23:59','Nov 1, 2026','',null,undefined,'   ','abc',new Date(2026,10,1,23,59),NaN,Infinity];
          const f=d=>d===null?null:(d instanceof Date?d.getTime():'x');return ins.map(x=>[String(x),f(parseDate(x)),f(parseUtDate(x))])}""")
        chk(f'{T} texto, vacío, Date y otros: igual que parseDate',all(a==b_ for _,a,b_ in same[:12]) and same[12][2] is None and same[13][2] is None,same)
        # 3) archivo XLSX de noviembre
        load(pg,FX); s=snap(pg)
        rows={(v,m):(d,u,l) for v,m,d,u,l in s['data']}
        chk(f'{T} registros de noviembre permanecen en noviembre de 2026',rows.get(('ECO-1','2026-11'),(0,))[0]==3 and rows.get(('ECO-2','2026-11'),(0,))[0]==3 and not any(m=='2026-10' for _,m,*_ in s['data']),s['data'])
        chk(f'{T} cambio de mes: 01/12/2026 en diciembre y 30/11 en noviembre',rows.get(('ECO-3','2026-12'),(0,))[0]==1 and rows.get(('ECO-3','2026-11'),(0,))[0]==1,s['data'])
        chk(f'{T} meses del filtro = noviembre y diciembre',s['meses']==['','2026-11','2026-12'],s['meses'])
        chk(f'{T} días por unidad: solo registros válidos (3 días; inválidos y fuera de rango no cuentan)',rows[('ECO-1','2026-11')][0]==3 and rows[('ECO-2','2026-11')][0]==3,rows)
        chk(f'{T} uptime y nivel (fórmula intacta)',abs(rows[('ECO-1','2026-11')][1]-95)<1e-6 and rows[('ECO-1','2026-11')][2]=='high' and abs(rows[('ECO-2','2026-11')][1]-60)<1e-6 and rows[('ECO-2','2026-11')][2]=='low',rows)
        chk(f'{T} calidad de datos: 2 % inválidos y 1 fecha fuera de rango',s['q']['motivos']['no_numerico']==1 and s['q']['motivos']['negativo']==1 and s['q']['motivos']['fecha_fuera_rango']==1 and s['pct']['descartados']==2,s['q'])
        # 4) CSV
        load(pg,CSV); s=snap(pg); c={(v,m):d for v,m,d,*_ in s['data']}
        chk(f'{T} CSV con fecha y hora: noviembre (3 días) y diciembre (1)',c.get(('C-1','2026-11'))==3 and c.get(('C-1','2026-12'))==1,s['data'])
        chk(f'{T} CSV sin hora (2026-11-05, 05/11/2026, 2026/11/30): noviembre, 2 días (Mejora 15)',c.get(('C-2','2026-11'))==2 and not any(v=='C-2' and m!='2026-11' for v,m in c),s['data'])
        chk(f'{T} sin errores de JavaScript',not errs,errs)
        b.close()
        # 5) compatibilidad con main en esta zona horaria
        if not BASE: skip(f'{T} compatibilidad con main','falta el index.html de referencia de main (2.º argumento o UT_HTML_BASE)'); continue
        if not os.path.exists(BASE): skip(f'{T} compatibilidad con main',f'no existe {BASE}'); continue
        out={}
        for k,h in (('main',BASE),('rama',HTML)):
            b,pg,_=open_ut(p,h,tz); o={}
            for name in ('UT_3meses.xlsx',os.path.basename(FX),os.path.basename(CSV)):
                path=FIX+name
                if name=='UT_3meses.xlsx' and not os.path.exists(path):
                    from ut_fixture import make; make(path)
                load(pg,path); o[name]=snap(pg)
            # Uptime del Día: mismo archivo en ambos modos de cálculo de fechas
            pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(300)
            wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','GPS Módem','DriverCoach'])
            hoy=datetime.datetime.combine(datetime.date.today(),datetime.time(0,0))
            for i,(g,cm) in enumerate([(hoy,hoy),(hoy-datetime.timedelta(days=1),'-'),('N/A',hoy),(hoy.replace(hour=23,minute=59),hoy-datetime.timedelta(days=30))]): ws.append([f'D-{i}',g,cm])
            wb.save(FIX+'fu_dia.xlsx')
            pg.set_input_files('#fileInput',FIX+'fu_dia.xlsx'); pg.wait_for_timeout(1000)
            pg.evaluate("()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';btnGo.click()}"); pg.wait_for_timeout(1500)
            o['dia']=pg.evaluate("""()=>({u:lastUnits.map(u=>[u.eco,u.gpsOk,u.camOk,u.gpsNA,u.camNA,u.gpsDash,u.camDash,u.gpsDate&&u.gpsDate.getTime(),u.camDate&&u.camDate.getTime()]),
              k:['gTotal','gPosN','gNegN','cTotal','cPosN','cNegN'].map(i=>document.getElementById(i).textContent),m:document.getElementById('cmBody').innerText})""")
            if k=='main': o['fixed']=pg.evaluate("typeof parseUtDate==='function'")   # main ya incluye la Mejora 14
            out[k]=o; b.close()
        chk(f'{T} Uptime del Día idéntico a main',out['main']['dia']==out['rama']['dia'],(out['main']['dia'],out['rama']['dia']))
        if tz=='UTC':
            utc_ref.update(out['rama'])
            chk(f'{T} sin desfase en UTC: resultados XLSX idénticos a main',all(out['main'][n]==out['rama'][n] for n in ('UT_3meses.xlsx',os.path.basename(FX))),'diferencias')
            cm={(v,m):d for v,m,d,*_ in out['main'][os.path.basename(CSV)]['data'] if v=='C-1'}; cr={(v,m):d for v,m,d,*_ in out['rama'][os.path.basename(CSV)]['data'] if v=='C-1'}
            chk(f'{T} CSV con fecha y hora: idéntico a main',cm==cr,(cm,cr))
        else:
            for n in ('UT_3meses.xlsx',os.path.basename(FX)):
                chk(f'{T} {n}: resultados de la rama = resultados en UTC (sin desfase por zona horaria)',out['rama'][n]==utc_ref[n],(out['rama'][n]['data'][:4],utc_ref[n]['data'][:4]))
            mx=out['main'][os.path.basename(FX)]['data']
            if out['main']['fixed']: skip(f'{T} reproducción del defecto en main','la referencia ya incluye la corrección de la Mejora 14')
            else: chk(f'{T} reproducción del defecto: main sí desplazaba los registros de este archivo',mx!=utc_ref[os.path.basename(FX)]['data'],mx)
            # CSV: desde la Mejora 15 las fechas sin hora (texto del CSV) tampoco se desplazan: mismo resultado que en UTC
            cu={(v,m):d for v,m,d,*_ in utc_ref[os.path.basename(CSV)]['data']}; cr={(v,m):d for v,m,d,*_ in out['rama'][os.path.basename(CSV)]['data']}
            chk(f'{T} CSV (con y sin hora): mismo resultado que en UTC',cu==cr,(cu,cr))
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})')
for n in skips: print('  SKIP:',n)
sys.exit(1 if n_fail else 0)
