"""Mejora 9 — Reporte descargable de registros descartados por % Conectado inválido (Uptime Mensual).
Datos 100 % sintéticos y deterministas, generados aquí.
Uso: TZ=UTC python tests/desc_test.py [ruta_index.html] [ruta_index_main_para_compatibilidad]"""
import sys,os,re,datetime,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
from ut_fixture import make
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
res=[]; skips=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:400])
def skip(n,why): skips.append(n); print(f'SKIP {n} — {why}')
D=lambda m,d,h=0:datetime.datetime(2026,m,d,h)
HDR=['Num vehiculo','last_date','% Conectado','Modelo de equipo']
# Etiquetas del reporte integral de omisiones (Mejora 10)
LBL={'vacio':'% Conectado vacío','no_numerico':'% Conectado no numérico','negativo':'% Conectado negativo','mayor_100':'% Conectado mayor a 100',
     'sin_vehiculo':'Sin vehículo','fecha_vacia':'Fecha vacía','fecha_no_valida':'Fecha no válida','fecha_fuera_rango':'Fecha fuera de rango'}
def write_rows(path,rows):
    """rows: lista de (fila_en_archivo, [valores]); permite huecos (filas en blanco)."""
    wb=openpyxl.Workbook(); ws=wb.active
    for c,h in enumerate(HDR,1): ws.cell(row=1,column=c,value=h)
    for r,vals in rows:
        for c,v in enumerate(vals,1):
            if v is not None: ws.cell(row=r,column=c,value=v)
    wb.save(path)
# Archivo con inválidos: (fila, vehículo, fecha, valor, motivo esperado o None si es válido)
MIX=[(2,'V-ALFA',D(9,1,8),0.95,None),(3,'V-ALFA',D(9,2,8),-1,'negativo'),(4,'V-ALFA',D(9,3,8),101,'mayor_100'),
     (5,'V-BETA',D(9,1,9),'95%',None),(6,'V-BETA',D(9,2,9),None,'vacio'),
     # fila 7 en blanco (hueco) y fila 8 sin vehículo (no evalúa % -> no es descarte de % Conectado)
     (8,None,D(9,4),'abc',None),
     (9,'V-GAMMA',D(10,5,7),'sin dato','no_numerico'),(10,'V-GAMMA',D(10,6,7),'101%','mayor_100'),(11,'V-GAMMA',D(10,7,7),'-5%','negativo'),
     (12,'V-DELTA',D(10,1,6),'0,8',None),(13,'V-DELTA',D(10,2,6),'95abc','no_numerico'),(14,'V-DELTA',D(11,3,6),'   ','vacio')]
EXP=[(r,v,f,val,m) for r,v,f,val,m in MIX if m]          # utDiscarded: solo % Conectado (Mejora 9)
# Reporte integral (Mejora 10): además la fila 8 sin vehículo
EXP_OMIT=[(r,v or '',f,val,m or 'sin_vehiculo') for r,v,f,val,m in MIX if m or v is None]
def fx(name):
    f=FIX+name
    if name=='desc_mixto.xlsx': write_rows(f,[(r,[v,dt,val,'Concox']) for r,v,dt,val,_ in MIX])
    elif name=='desc_limpio.xlsx': make(f)
    elif name=='desc_todo_invalido.xlsx': write_rows(f,[(2,['T-1',D(9,1),'x','C']),(3,['T-1',D(9,2),-2,'C']),(4,['T-2',D(9,3),150,'C'])])
    elif name=='desc_otro.xlsx': write_rows(f,[(2,['O-1',D(11,1),0.9,'C']),(3,['O-1',D(11,2),'n/d','C'])])
    elif name=='desc_mixto.csv':
        with open(f,'w') as h:
            h.write(','.join(HDR)+'\n')
            h.write('C-1,2026-09-01 08:00,0.9,C\nC-1,2026-09-02 08:00,abc,C\nC-2,2026-09-01 08:00,"-3",C\nC-2,2026-09-02 08:00,"101,5%",C\nC-2,2026-09-03 08:00,,C\n')
    return f
def open_ut(p,html,exceljs='load',cons=None):
    b,pg,errs=new_page(p,html,exceljs=exceljs,console=cons)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1200); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(1200)
    return b,pg,errs
def load(pg,path,wait=2500):
    pg.set_input_files('#utFileInput',path); pg.wait_for_timeout(wait)
def ui(pg):
    return pg.evaluate("""()=>{const q=document.getElementById('utQuality');const b=document.getElementById('btnUtDescartados');
      return {vis:getComputedStyle(q).display!=='none',btnVis:!!(b&&b.offsetParent),total:document.getElementById('utQTotal').innerText,
        chips:[...document.querySelectorAll('#utQMotivos tr')].map(tr=>[...tr.cells].map(td=>td.textContent.trim())),
        font:getComputedStyle(q).fontFamily,dash:getComputedStyle(document.getElementById('utDash')).display,
        err:getComputedStyle(document.getElementById('utErrBox')).display==='flex'?document.getElementById('utErrMsg').innerText:'',
        data:utDiscarded.map(d=>[d.registro,d.vehiculo,d.fecha,d.valor===undefined?null:d.valor,d.motivo])}}""")
def download(pg,path):
    with pg.expect_download(timeout=30000) as dl: pg.click('#btnUtDescartados')
    d=dl.value; d.save_as(path); return d.suggested_filename
def xl_rows(path):
    wb=openpyxl.load_workbook(path); return wb.sheetnames,[[c.value for c in r] for r in wb.active.iter_rows()]
def same_date(a,b): return isinstance(a,datetime.datetime) and abs((a-b).total_seconds())<1
def empty(v): return v in (None,'') or (isinstance(v,str) and v.strip()=='')
def check_excel(tag,path,fname,exp):
    names,rows=xl_rows(path)
    chk(f'{tag}: nombre de archivo',re.fullmatch(r'Uptime_Mensual_Registros_Omitidos_\d{4}-\d{2}-\d{2}\.xlsx',fname),fname)
    chk(f'{tag}: hoja "Registros omitidos"',names==['Registros omitidos'],names)
    chk(f'{tag}: encabezados',rows[0]==['Registro (fila original)','Vehículo','Fecha original','% Conectado original','Motivo de omisión'],rows[0])
    body=rows[1:]
    chk(f'{tag}: {len(exp)} filas (solo omitidos)',len(body)==len(exp),len(body))
    ok=True; bad=[]
    for got,(r,v,f,val,m) in zip(body,exp):
        g_ok=(got[0]==r and (got[1]==v or (empty(got[1]) and empty(v))) and same_date(got[2],f) and got[4]==LBL[m] and
              ((empty(got[3]) and empty(val)) or got[3]==val))
        if not g_ok: ok=False; bad.append((got,(r,v,f,val,m)))
    chk(f'{tag}: registro, vehículo, fecha, valor original y motivo',ok,bad)
with sync_playwright() as p:
    cons=[]
    b,pg,errs=open_ut(p,HTML,'load',cons)
    # 1) archivo sin inválidos -> oculto
    load(pg,fx('desc_limpio.xlsx'),3000); u=ui(pg)
    chk('sin inválidos: apartado y botón ocultos',not u['vis'] and not u['btnVis'] and u['data']==[],u)
    # 2) con inválidos -> visible y datos exactos
    load(pg,fx('desc_mixto.xlsx')); u=ui(pg)
    chk('con inválidos: apartado y botón visibles',u['vis'] and u['btnVis'] and u['dash']!='none',u)
    chk('total de omitidos = 9 (8 por % Conectado + 1 sin vehículo)',u['total']=='9',u['total'])
    chk('resumen de motivos (tabla de 8 motivos + total)',[r[:2] for r in u['chips']]==[['Sin vehículo','1'],['Fecha vacía','0'],['Fecha no válida','0'],['Fecha fuera de rango','0'],
        ['% Conectado vacío','2'],['% Conectado no numérico','2'],['% Conectado negativo','2'],['% Conectado mayor a 100','2'],['Total de registros omitidos','9']],u['chips'])
    chk('estructura: registro (fila del archivo), vehículo, valor y motivo',
        [(d[0],d[1],d[4]) for d in u['data']]==[(r,v,m) for r,v,_,_,m in EXP] and
        all((empty(d[3]) and empty(e[3])) or d[3]==e[3] for d,e in zip(u['data'],EXP)),(u['data'],EXP))
    chk('fila sin vehículo no se cuenta como descarte de % Conectado',all(d[0]!=8 for d in u['data']))
    chk('sin mensaje redundante "Se procesaron…" ni icono de advertencia',u['err']=='' and 'Se procesaron' not in pg.evaluate("document.body.innerText"),u['err'])
    st=pg.evaluate("utPctStats")
    chk('utPctStats se conserva (evaluados 11, procesados 3, descartados 8)',st['evaluados']==11 and st['procesados']==3 and st['descartados']==8 and st['motivos']=={'vacio':2,'no_numerico':2,'negativo':2,'mayor_100':2},st)
    chk('diseño: Montserrat',"Montserrat" in u['font'],u['font'])
    # 3) descarga ExcelJS
    fn=download(pg,FIX+'out_desc_pro.xlsx'); check_excel('Excel (ExcelJS)',FIX+'out_desc_pro.xlsx',fn,EXP_OMIT)
    # 4) independiente de filtros
    pg.select_option('#utFilterMes','2026-09'); pg.fill('#utSearch','ALFA'); pg.wait_for_timeout(600)
    u2=ui(pg); fn=download(pg,FIX+'out_desc_filtro.xlsx')
    chk('filtros activos: apartado sin cambios',u2['total']=='9' and u2['data']==u['data'],u2)
    check_excel('Excel con filtros activos',FIX+'out_desc_filtro.xlsx',fn,EXP_OMIT)
    pg.click('#btnUtClear'); pg.wait_for_timeout(400)
    # 5) archivo nuevo -> se regenera / se limpia
    load(pg,fx('desc_otro.xlsx')); u=ui(pg)
    chk('archivo nuevo: reporte regenerado (1 descarte)',u['vis'] and u['total']=='1' and u['data']==[[3,'O-1',u['data'][0][2],'n/d','no_numerico']],u)
    load(pg,fx('desc_limpio.xlsx'),3000); u=ui(pg)
    chk('archivo nuevo sin inválidos: reporte limpiado y oculto',not u['vis'] and u['data']==[],u)
    # 6) todos inválidos: sin dashboard, con reporte y descarga
    load(pg,fx('desc_todo_invalido.xlsx')); u=ui(pg)
    chk('todo inválido: error y apartado visible',u['vis'] and 'No se encontraron registros válidos' in u['err'] and u['total']=='3',u)
    exp_all=[(2,'T-1',D(9,1),'x','no_numerico'),(3,'T-1',D(9,2),-2,'negativo'),(4,'T-2',D(9,3),150,'mayor_100')]
    fn=download(pg,FIX+'out_desc_todo.xlsx'); check_excel('Excel todo inválido',FIX+'out_desc_todo.xlsx',fn,exp_all)
    # 6b) errores reales de carga siguen funcionando
    bad=FIX+'desc_formato.txt'; open(bad,'w').write('x')
    load(pg,bad,800); u=ui(pg)
    chk('error real: formato no soportado',u['err'].startswith('Formato no soportado'),u['err'])
    vac=FIX+'desc_vacio.xlsx'; openpyxl.Workbook().save(vac)
    load(pg,vac,1500); u=ui(pg)
    chk('error real: archivo vacío',u['err']=='Error al leer: El archivo está vacío.' and not u['vis'],u['err'])
    load(pg,fx('desc_mixto.xlsx')); u=ui(pg)
    chk('carga válida posterior limpia el error y muestra el apartado',u['err']=='' and u['vis'],u)
    load(pg,fx('desc_todo_invalido.xlsx')); u=ui(pg)
    chk('error real: todo inválido sigue apareciendo',u['err']=='Error al leer: No se encontraron registros válidos. Verifica columnas: Num vehiculo, last_date, % Conectado (3 registros descartados por % Conectado inválido)',u['err'])
    # 7) Cambiar archivo -> limpia
    pg.click('#btnUtReset'); pg.wait_for_timeout(400); u=ui(pg)
    chk('Cambiar archivo: reporte limpio y oculto',not u['vis'] and u['data']==[],u)
    load(pg,fx('desc_mixto.xlsx')); pg.click('#btnUtReset'); pg.wait_for_timeout(400); u=ui(pg)
    chk('Cambiar archivo (con dashboard): reporte limpio y oculto',not u['vis'] and u['data']==[],u)
    # 8) CSV: valor original como texto
    load(pg,fx('desc_mixto.csv')); u=ui(pg)
    chk('CSV: descartes con valor original de texto',[(d[0],d[1],d[3],d[4]) for d in u['data']]==[(3,'C-1','abc','no_numerico'),(4,'C-2','-3','negativo'),(5,'C-2','101,5%','mayor_100'),(6,'C-2','','vacio')],u['data'])
    fn=download(pg,FIX+'out_desc_csv.xlsx'); names,rows=xl_rows(FIX+'out_desc_csv.xlsx')
    chk('CSV: Excel con valores originales',[r[3] for r in rows[1:]][:3]==['abc','-3','101,5%'] and [r[4] for r in rows[1:]]==['% Conectado no numérico','% Conectado negativo','% Conectado mayor a 100','% Conectado vacío'],rows)
    chk('sin errores de página',not errs,errs)
    chk('sin errores en consola',not cons,cons)
    b.close()
    # 9) respaldo SheetJS (ExcelJS no disponible): mismo contenido
    cons2=[]; b,pg,errs=open_ut(p,HTML,'abort',cons2)
    load(pg,fx('desc_mixto.xlsx')); fn=download(pg,FIX+'out_desc_basic.xlsx')
    check_excel('Excel respaldo SheetJS',FIX+'out_desc_basic.xlsx',fn,EXP_OMIT)
    chk('respaldo: sin errores de página',not errs,errs)
    b.close()
    # 10) compatibilidad: con inválidos, datos e indicadores idénticos a main
    test='compatibilidad desc_mixto.xlsx: utData/KPIs idénticos a main'
    if not BASE: skip(test,'falta el index.html de referencia de main (2.º argumento o UT_HTML_BASE)')
    elif not os.path.exists(BASE): skip(test,f'no existe el archivo de referencia {BASE}')
    else:
        outs=[]
        for h in (BASE,HTML):
            bb,pp,_=open_ut(p,h); load(pp,fx('desc_mixto.xlsx'))
            outs.append(pp.evaluate("[utData.map(r=>[r.vehiculo,r.monthKey,r.uptime,r.level,r.dias]),utPctStats,document.getElementById('utKpiVeh').innerText,document.getElementById('utKpiAvg').innerText]")); bb.close()
        chk(test,outs[0]==outs[1],outs)
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})')
for n in skips: print('  SKIP:',n)
sys.exit(1 if n_fail else 0)
