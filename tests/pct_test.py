"""Mejora 8 — Normalización y validación de % Conectado en Uptime Mensual.
Uso: TZ=UTC python tests/pct_test.py [ruta_index.html] [ruta_index_main_para_compatibilidad]"""
import sys,os,datetime,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
from ut_fixture import make
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
res=[]; skips=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:400])
def skip(n,why):
    skips.append(n); print(f'SKIP {n} — {why}')
def near(a,b,t=1e-9): return abs(a-b)<=t
# ── casos unitarios de normalizeUtPct: (entrada, esperado: valor o motivo) ──
CASES=[
 (0.95,0.95),('0.95',0.95),(95,0.95),('95',0.95),('95%',0.95),('0,95',0.95),('95,5%',0.955),('95.5%',0.955),
 (0,0.0),('0',0.0),('0%',0.0),(1,1.0),('1',1.0),(1.0,1.0),('1%',0.01),(70,0.70),('70%',0.70),(90,0.90),('90%',0.90),
 (100,1.0),('100',1.0),('100%',1.0),(0.7,0.7),(0.9,0.9),(' 95 % ',0.95),('0.5%',0.005),(1.5,0.015),(99.99,0.9999),
 (-1,'negativo'),('-1','negativo'),('-5%','negativo'),(-0.01,'negativo'),(101,'mayor_100'),('101','mayor_100'),('101%','mayor_100'),(100.01,'mayor_100'),
 ('','vacio'),('   ','vacio'),(None,'vacio'),('abc','no_numerico'),('N/A','no_numerico'),('95abc','no_numerico'),('9 5','no_numerico'),
 ('%','no_numerico'),('95%%','no_numerico'),('1,234,5','no_numerico'),(float('nan'),'no_numerico'),(True,'no_numerico'),
]
def make_file(path,rows):
    wb=openpyxl.Workbook();ws=wb.active;ws.append(['Num vehiculo','last_date','% Conectado','Modelo de equipo'])
    for r in rows: ws.append(list(r))
    wb.save(path)
def norm_py(v):
    if isinstance(v,(int,float)) and not isinstance(v,bool): n,p=float(v),False
    else:
        t=str(v).strip(); p=t.endswith('%'); n=float(t.rstrip('%').strip().replace(',','.'))
    return n/100 if (p or n>1) else n
def oracle(rows):
    day={}
    for v,d,pct,_ in rows: day.setdefault((v,d.strftime('%Y-%m'),d.date()),[]).append(norm_py(pct))
    vm={}
    for (v,mk,_),vals in day.items(): vm.setdefault((v,mk),[]).append(sum(vals)/len(vals))
    return {(v,mk):sum(x)/len(x)*100 for (v,mk),x in vm.items()}
def load(pg,path,wait=2500):
    pg.evaluate("clrUtErr()")
    pg.set_input_files('#utFileInput',path); pg.wait_for_timeout(wait)
    return pg.evaluate("""()=>({data:utData.map(r=>[r.vehiculo,r.monthKey,r.uptime,r.level,r.dias]),stats:(typeof utPctStats!=="undefined"?utPctStats:null),
      err:getComputedStyle(document.getElementById('utErrBox')).display==='flex'?document.getElementById('utErrMsg').innerText:'',
      veh:document.getElementById('utKpiVeh').innerText,avg:document.getElementById('utKpiAvg').innerText})""")
def open_ut(p,html):
    b,pg,errs=new_page(p,html)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1200); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(1200)
    return b,pg,errs
D=lambda m,d:datetime.datetime(2026,m,d)
COMPAT=('UT_3meses.xlsx','UT_eco.xlsx','UT_40veh_sintetico.xlsx','UT_3meses.csv')
def compat_fixture(name):
    """Genera (si falta) el fixture sintético y determinista de compatibilidad y devuelve su ruta."""
    f=FIX+name
    if os.path.exists(f): return f
    if name=='UT_3meses.xlsx': make(f)
    elif name=='UT_eco.xlsx':   # caso ECO: ECO 1 = 100% en 1 mes; ECO 2 = 50% en 3 meses
        make_file(f,[('ECO 1',D(9,dd),1.0,'Queclink') for dd in (1,2)]+[('ECO 2',D(m,dd),0.5,'Queclink') for m in (9,10,11) for dd in (1,2)])
    elif name=='UT_40veh_sintetico.xlsx': # 40 vehículos sintéticos, semilla fija
        import random; rnd=random.Random(40)
        vs={f'SIN{i:03d}':(rnd.choice(['Queclink','Teltonika','Concox','']),{m:round(rnd.uniform(30,100),1) for m in (9,10,11) if rnd.random()>0.15}) for i in range(1,41)}
        make(f,{k:v for k,v in vs.items() if v[1]})
    elif name=='UT_3meses.csv':
        import csv; src=compat_fixture('UT_3meses.xlsx')
        with open(f,'w',newline='') as fh:
            w=csv.writer(fh)
            for r in openpyxl.load_workbook(src).active.iter_rows(values_only=True):
                w.writerow([x.strftime('%Y-%m-%d %H:%M') if hasattr(x,'strftime') else x for x in r])
    else: raise ValueError('fixture desconocido '+name)
    return f
with sync_playwright() as p:
    b,pg,errs=open_ut(p,HTML)
    # 1) unitarias
    for raw,exp in CASES:
        js='NaN' if isinstance(raw,float) and raw!=raw else ('null' if raw is None else ('true' if raw is True else repr(raw) if isinstance(raw,str) else str(raw)))
        r=pg.evaluate(f"normalizeUtPct({js})")
        ok=(r['ok'] and near(r['value'],exp)) if isinstance(exp,float) else (not r['ok'] and r['reason']==exp)
        chk(f'normalizeUtPct({raw!r}) -> {exp}',ok,r)
    # 2) cada formato, individualmente, desde archivo -> uptime del mes
    for i,(raw,exp) in enumerate([(0.95,95),(95,95),('95%',95),('0,95',95),('95,5%',95.5),(0,0),(1,100),(70,70),(90,90),(100,100)]):
        f=FIX+f'pct_single_{i}.xlsx'; make_file(f,[('V1',D(9,1),raw,'Concox')])
        st=load(pg,f,1500); u=st['data'][0][2] if st['data'] else None
        lvl='high' if exp>=90 else 'med' if exp>=70 else 'low'
        chk(f'archivo con {raw!r}: uptime {exp}% nivel {lvl}',u is not None and near(u,exp,1e-9) and st['data'][0][3]==lvl and st['stats']['descartados']==0 and st['err']=='',st)
    # 3) inválidos en archivo: se descartan y se cuentan, sin ajustar a 0/100
    rows=[('V1',D(9,1),0.8,'Concox'),('V1',D(9,2),-1,'Concox'),('V1',D(9,3),101,'Concox'),('V1',D(9,4),'','Concox'),
          ('V1',D(9,5),'sin dato','Concox'),('V1',D(9,6),'101%','Concox'),('V1',D(9,7),'-5%','Concox'),('V2',D(9,1),'90%','Concox')]
    f=FIX+'pct_invalidos.xlsx'; make_file(f,rows); st=load(pg,f)
    s=st['stats']
    chk('inválidos: 2 procesados, 6 descartados',s['procesados']==2 and s['descartados']==6 and s['evaluados']==8,s)
    chk('inválidos: motivos (vacío 1, no numérico 1, negativo 2, >100 2)',s['motivos']=={'vacio':1,'no_numerico':1,'negativo':2,'mayor_100':2},s['motivos'])
    d={(v,m):u for v,m,u,_,_ in st['data']}
    chk('inválidos: no se ajustan a 0/100 (V1 = 80%, 1 día)',near(d[('V1','2026-09')],80) and [x[4] for x in st['data'] if x[0]=='V1']==[1],st['data'])
    chk('inválidos: sin mensaje redundante de procesamiento (recuadro oculto)',st['err']=='' and 'Se procesaron' not in pg.evaluate("document.getElementById('utErrMsg').innerText"),st['err'])
    # 4) todo inválido -> error claro con conteo
    f=FIX+'pct_todo_invalido.xlsx'; make_file(f,[('V1',D(9,1),'x','C'),('V1',D(9,2),-3,'C')]); st=load(pg,f,1500)
    chk('todo inválido: error con conteo de descartados','No se encontraron registros válidos' in st['err'] and '2 registros descartados' in st['err'],st['err'])
    # 5) archivo mixto decimal/entero/texto: promedio diario y mensual exactos
    import random; random.seed(3); rows=[]
    for v in ('M1','M2','M3','M4'):
        for m in (9,10):
            for dd in (1,2,3):
                for k in range(3):
                    x=round(random.uniform(40,100),1); fmt=random.choice(['dec','int','pct','coma','pctcoma'])
                    val={'dec':x/100,'int':x,'pct':f'{x}%','coma':str(round(x/100,4)).replace('.',','),'pctcoma':f'{x}%'.replace('.',',')}[fmt]
                    rows.append((v,D(m,dd)+datetime.timedelta(hours=k*3),val,'Queclink'))
    f=FIX+'pct_mixto.xlsx'; make_file(f,rows); st=load(pg,f); exp=oracle(rows)
    got={(v,m):u for v,m,u,_,_ in st['data']}
    chk('mixto: misma clave vehículo-mes',set(got)==set(exp),(sorted(got),sorted(exp)))
    chk('mixto: uptime = promedio de promedios diarios (oráculo)',all(near(got[k],exp[k],1e-9) for k in exp),[(k,got.get(k),exp[k]) for k in exp][:4])
    chk('mixto: niveles por umbral 90/70',all(l==('high' if u>=90 else 'med' if u>=70 else 'low') for _,_,u,l,_ in st['data']))
    chk('mixto: sin descartes',st['stats']['descartados']==0 and st['stats']['procesados']==len(rows),st['stats'])
    # 6) mismo archivo en enteros vs decimales -> resultados idénticos
    base=[(v,D(9,dd),u,'C') for v,u0 in (('A',95),('B',72.5),('C',50)) for dd,u in ((1,u0),(2,u0-2))]
    fi=FIX+'pct_enteros.xlsx'; fd=FIX+'pct_decimales.xlsx'; fp=FIX+'pct_texto.xlsx'
    make_file(fi,base); make_file(fd,[(v,d,u/100,m) for v,d,u,m in base]); make_file(fp,[(v,d,f'{u}%'.replace('.',','),m) for v,d,u,m in base])
    a=load(pg,fi)['data']; c=load(pg,fd)['data']; t=load(pg,fp)['data']
    chk('enteros = decimales = texto con %',all(x[0]==y[0]==z[0] and x[3]==y[3]==z[3] and near(x[2],y[2],1e-9) and near(x[2],z[2],1e-9) for x,y,z in zip(a,c,t)) and len(a)==len(c)==len(t)==3,(a,c,t))
    # 7) CSV con coma decimal y %
    csv=FIX+'pct_csv.csv'
    open(csv,'w').write('Num vehiculo,last_date,% Conectado,Modelo de equipo\nV1,2026-09-01,"0,95",C\nV1,2026-09-02,95%,C\nV2,2026-09-01,"95,5%",C\nV2,2026-09-02,95,C\nV3,2026-09-01,abc,C\n')
    st=load(pg,csv); d={(v,m):u for v,m,u,_,_ in st['data']}
    chk('CSV: "0,95" / 95% / "95,5%" / 95 normalizados',near(d.get(('V1','2026-09'),0),95,1e-9) and near(d.get(('V2','2026-09'),0),95.25,1e-9),st)
    chk('CSV: texto descartado y contado',st['stats']['descartados']==1 and st['stats']['motivos']['no_numerico']==1,st['stats'])
    # 8) "Cambiar" limpia el error real (archivo con todo inválido)
    st=load(pg,FIX+'pct_todo_invalido.xlsx',1500)
    chk('error real visible antes de Cambiar','No se encontraron registros válidos' in st['err'],st['err'])
    pg.click('#btnUtReset'); pg.wait_for_timeout(400)
    chk('Cambiar archivo limpia el error',pg.evaluate("getComputedStyle(document.getElementById('utErrBox')).display")=='none')
    chk('sin errores de página',not errs,errs); b.close()
    # 9) compatibilidad con archivos actuales: resultados idénticos a main.
    #    Todos los archivos son sintéticos y deterministas (se generan aquí; no hay datos de clientes).
    #    Requieren la versión de referencia de main (2.º argumento o UT_HTML_BASE); sin ella se reportan como SKIP.
    for name in COMPAT:
        test=f'compatibilidad {name}: utData/KPIs idénticos a main'
        if not BASE: skip(test,'falta el index.html de referencia de main (2.º argumento o UT_HTML_BASE)'); continue
        if not os.path.exists(BASE): skip(test,f'no existe el archivo de referencia {BASE}'); continue
        try: f=compat_fixture(name)
        except Exception as e: skip(test,f'no se pudo generar el fixture: {e}'); continue
        outs=[]
        for h in (BASE,HTML):
            bb,pp,ee=open_ut(p,h); st=load(pp,f,3000); outs.append((st['data'],st['veh'],st['avg'])); bb.close()
        chk(test,outs[0]==outs[1],(outs[0][1:],outs[1][1:]))
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})')
for n in skips: print('  SKIP:',n)
sys.exit(1 if n_fail else 0)
