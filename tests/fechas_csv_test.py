"""Mejora 15 — Fechas de CSV sin desfase en Uptime Mensual (texto original del CSV).
Datos 100 % sintéticos, generados aquí. Se ejecuta con el navegador en UTC y en America/Mexico_City.
Uso: TZ=UTC python tests/fechas_csv_test.py [ruta_index.html] [ruta_index_main_para_compatibilidad]"""
import sys,os,datetime,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
ZONAS=['UTC','America/Mexico_City']
res=[]; skips=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:600])
def skip(n,why): skips.append(n); print(f'SKIP {n} — {why}')
# (vehículo, fecha tal como viene en el CSV, % conectado tal como viene) — fila del archivo = índice + 2
ROWS=[('V-SEP','2026-09-01','0.95'),
      ('V-NOV','2026-11-01','"0,95"'),('V-NOV','2026-11-30','95%'),('V-NOV','2026-11-15','abc'),     # % inválido: no suma día
      ('V-DDMM','01/11/2026','0.80'),('V-DDMM','30/11/2026','"0,80"'),
      ('V-DIC','2026-12-01','0.60'),('V-DIC','2026-12-31 23:59','0.60'),('V-DIC','2027-01-01','0.60'),
      ('V-HORA','2026-11-01 00:00','0.90'),('V-HORA','2026-11-30 23:30','0.90'),
      ('V-SERIAL','46327','0.85'),('V-SERIAL','46357','0.85'),                       # serial 46327 = 01/11/2026, 46357 = 01/12/2026
      ('V-US','11/30/2026','0.70'),                                                   # no es dd/mm válido -> respaldo (SheetJS)
      ('V-INV','mañana','0.9'),('V-INV','','0.9'),('V-INV','1999-05-01','0.9'),('V-INV','2026-13-01','0.9')]
EXP_DATE={'2026-09-01':(2026,9,1),'2026-11-01':(2026,11,1),'2026-11-30':(2026,11,30),'2026-11-15':(2026,11,15),'01/11/2026':(2026,11,1),'30/11/2026':(2026,11,30),
          '2026-12-01':(2026,12,1),'2026-12-31 23:59':(2026,12,31),'2027-01-01':(2027,1,1),'2026-11-01 00:00':(2026,11,1),'2026-11-30 23:30':(2026,11,30),
          '46327':(2026,11,1),'46357':(2026,12,1),'11/30/2026':(2026,11,30)}
EXP_DATA={('V-SEP','2026-09'):(1,95.0,'high'),('V-NOV','2026-11'):(2,95.0,'high'),('V-DDMM','2026-11'):(2,80.0,'med'),
          ('V-DIC','2026-12'):(2,60.0,'low'),('V-DIC','2027-01'):(1,60.0,'low'),('V-HORA','2026-11'):(2,90.0,'high'),
          ('V-SERIAL','2026-11'):(1,85.0,'med'),('V-SERIAL','2026-12'):(1,85.0,'med'),('V-US','2026-11'):(1,70.0,'med'),
          ('V-INV','2027-01'):(1,90.0,'high')}   # 2026-13-01: no es fecha válida -> respaldo; parseDate la desborda a 01/2027 (comportamiento previo, sin cambios)
CSV=FIX+'fc_fechas.csv'
open(CSV,'w').write('Num vehiculo,last_date,% Conectado,Modelo de equipo\n'+''.join(f'{v},{f},{p},Queclink\n' for v,f,p in ROWS))
def open_ut(p,html,tz):
    os.environ['TZ_TEST']=tz
    b,pg,errs=new_page(p,html)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1000); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(1000)
    return b,pg,errs
def load(pg,path,w=2500): pg.set_input_files('#utFileInput',path); pg.wait_for_timeout(w)
def snap(pg):
    return pg.evaluate("""()=>({data:utData.map(r=>[r.vehiculo,r.monthKey,r.dias,Math.round(r.uptime*1e6)/1e6,r.level]),
      omit:(typeof utOmitted!=='undefined'?utOmitted:[]).map(o=>[o.registro,o.vehiculo,o.fecha,o.valor,o.motivo]),
      disc:utDiscarded.map(o=>[o.registro,o.vehiculo,o.fecha,o.valor,o.motivo]),q:utQualityStats,
      meses:[...document.querySelectorAll('#utFilterMes option')].map(o=>o.value)})""")
with sync_playwright() as p:
    ref={}
    for tz in ZONAS:
        T=f'[{tz}]'
        b,pg,errs=open_ut(p,HTML,tz)
        # 0) revisión: el texto original se conserva en __txt y SheetJS convierte las fechas a serial
        rev=pg.evaluate("""csv=>{const raw=XLSX.utils.sheet_to_json(XLSX.read(csv,{type:'string',cellDates:false}).Sheets.Sheet1,{defval:'',raw:true});
          const txt=XLSX.utils.sheet_to_json(XLSX.read(csv,{type:'string',raw:true}).Sheets.Sheet1,{defval:'',raw:true});
          return raw.map((r,i)=>[txt[i].last_date,typeof r.last_date])}""",open(CSV).read())
        chk(f'{T} revisión: el texto original de la fecha se conserva (lectura raw:true) y SheetJS lo convierte a número',[r[0] for r in rev]==[f for _,f,_ in ROWS] and rev[0][1]=='number',rev[:3])
        # 1) día, mes y año = texto original del CSV (misma expresión que processUptime)
        got=pg.evaluate("""csv=>{const raw=XLSX.utils.sheet_to_json(XLSX.read(csv,{type:'string',cellDates:false}).Sheets.Sheet1,{defval:'',raw:true});
          const txt=XLSX.utils.sheet_to_json(XLSX.read(csv,{type:'string',raw:true}).Sheets.Sheet1,{defval:'',raw:true});
          return raw.map((r,i)=>{const t=utCsvDateText(txt[i].last_date);const d=parseUtDate(t!==null?t:r.last_date);return [txt[i].last_date,d?[d.getFullYear(),d.getMonth()+1,d.getDate()]:null]})}""",open(CSV).read())
        bad=[(t,g,EXP_DATE[t]) for t,g in got if t in EXP_DATE and tuple(g or ())!=EXP_DATE[t]]
        chk(f'{T} día, mes y año = valor original del CSV (ISO, dd/mm/aaaa, con hora, serial, cambio de mes y de año)',not bad,bad)
        # 2) archivo completo
        load(pg,CSV); s=snap(pg); d={(v,m):(n,u,l) for v,m,n,u,l in s['data']}
        chk(f'{T} meses y días por unidad (cambios de mes y de año sin desplazamiento)',d==EXP_DATA,sorted(d.items()))
        chk(f'{T} meses del filtro',s['meses']==['','2026-09','2026-11','2026-12','2027-01'],s['meses'])
        chk(f'{T} 01/11/2026 y 2026-11-01 del mismo día no duplican días; % inválido no suma día',d[('V-NOV','2026-11')][0]==2 and d[('V-DDMM','2026-11')][0]==2)
        chk(f'{T} porcentajes con coma decimal y % siguen interpretándose ("0,95" / 95% / "0,80")',d[('V-NOV','2026-11')][1]==95.0 and d[('V-DDMM','2026-11')][1]==80.0)
        om={o[0]:o for o in s['omit']}
        chk(f'{T} calidad de datos: fechas inválidas y vacías con su valor original',
            om.get(16,[None]*5)[2]=='mañana' and om[16][4]=='fecha_no_valida' and om.get(17,[None]*5)[4]=='fecha_vacia' and om[17][2]=='' and
            om.get(18,[None]*5)[2]=='1999-05-01' and om[18][4]=='fecha_fuera_rango' and om.get(5,[None]*5)[4]=='no_numerico' and om[5][2]=='2026-11-15',s['omit'])
        chk(f'{T} fecha imposible 2026-13-01: usa el respaldo (no se toma el texto)',pg.evaluate("utCsvDateText('2026-13-01')===null && utCsvDateText('31/11/2026')===null && utCsvDateText('11/30/2026')===null && utCsvDateText('2026-11-30')==='2026-11-30'"))
        chk(f'{T} totales de calidad de datos (leídos = procesados + omitidos)',s['q']['leidos']==len(ROWS) and s['q']['procesados']+s['q']['omitidos']==len(ROWS) and s['q']['omitidos']==4,s['q'])
        chk(f'{T} sin errores de JavaScript',not errs,errs)
        ref[tz]=s; b.close()
    chk('mismos resultados en UTC y America/Mexico_City (CSV)',ref['UTC']['data']==ref['America/Mexico_City']['data'] and ref['UTC']['omit']==ref['America/Mexico_City']['omit'])
    # 3) compatibilidad con main
    for tz in ZONAS:
        T=f'[{tz}]'
        if not BASE: skip(f'{T} compatibilidad con main','falta el index.html de referencia de main'); continue
        out={}
        for k,h in (('main',BASE),('rama',HTML)):
            b,pg,_=open_ut(p,h,tz); o={}
            load(pg,CSV); o['csv']=snap(pg)
            from ut_fixture import make
            if not os.path.exists(FIX+'UT_3meses.xlsx'): make(FIX+'UT_3meses.xlsx')
            load(pg,FIX+'UT_3meses.xlsx'); o['xlsx']=snap(pg)
            # Uptime del Día
            pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(300)
            wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','GPS Módem','DriverCoach'])
            hoy=datetime.datetime.combine(datetime.date.today(),datetime.time(0,0))
            for i,(g,c) in enumerate([(hoy,hoy),(hoy-datetime.timedelta(days=1),'-'),('N/A',hoy),(hoy.replace(hour=23,minute=59),hoy-datetime.timedelta(days=30))]): ws.append([f'D-{i}',g,c])
            wb.save(FIX+'fc_dia.xlsx')
            pg.set_input_files('#fileInput',FIX+'fc_dia.xlsx'); pg.wait_for_timeout(1000)
            pg.evaluate("()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';btnGo.click()}"); pg.wait_for_timeout(1500)
            o['dia']=pg.evaluate("""()=>({u:lastUnits.map(u=>[u.eco,u.gpsOk,u.camOk,u.gpsNA,u.camNA,u.gpsDash,u.camDash,u.gpsDate&&u.gpsDate.getTime(),u.camDate&&u.camDate.getTime()]),
              k:['gTotal','gPosN','gNegN','cTotal','cPosN','cNegN'].map(i=>document.getElementById(i).textContent),m:document.getElementById('cmBody').innerText})""")
            if k=='main': o['fixed']=pg.evaluate("typeof utCsvDateText==='function'")   # main ya incluye la Mejora 15
            out[k]=o; b.close()
        chk(f'{T} Uptime del Día idéntico a main',out['main']['dia']==out['rama']['dia'])
        chk(f'{T} XLSX: resultados idénticos a main (Mejora 14)',out['main']['xlsx']==out['rama']['xlsx'])
        m={(v,mk):x for v,mk,*x in out['main']['csv']['data']}; r={(v,mk):x for v,mk,*x in out['rama']['csv']['data']}
        if out['main']['fixed']:
            chk(f'{T} CSV: resultados idénticos a main (main ya incluye la Mejora 15)',out['main']['csv']==out['rama']['csv'])
            skip(f'{T} comparación con el comportamiento previo a la Mejora 15','la referencia ya incluye la corrección (usar git show 27aa735:index.html)')
        elif tz=='UTC':
            dif={k for k in set(m)|set(r) if m.get(k)!=r.get(k)}
            chk(f'{T} CSV: única diferencia con main = 01/11/2026 leído como dd/mm (nov) en lugar de mm/dd (ene)',dif=={('V-DDMM','2026-01'),('V-DDMM','2026-11')} and m.get(('V-DDMM','2026-01'))==[1,80.0,'med'],(sorted(dif),m.get(('V-DDMM','2026-01'))))
            chk(f'{T} CSV: calidad de datos idéntica a main',out['main']['csv']['omit']==out['rama']['csv']['omit'] and out['main']['csv']['disc']==out['rama']['csv']['disc'])
        else:
            chk(f'{T} reproducción: main desplazaba las fechas ISO sin hora (p. ej. 2026-09-01 en agosto)',('V-SEP','2026-08') in m and ('V-SEP','2026-09') not in m,sorted(m))
            chk(f'{T} CSV: la rama da el mismo resultado que en UTC',out['rama']['csv']['data']==ref['UTC']['data'])
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})')
for n in skips: print('  SKIP:',n)
sys.exit(1 if n_fail else 0)
