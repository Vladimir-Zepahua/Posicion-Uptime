"""Mejora 10 — Calidad de datos integral de Uptime Mensual: todos los registros omitidos.
Datos 100 % sintéticos y deterministas, generados aquí.
Uso: TZ=UTC python tests/calidad_test.py [ruta_index.html] [ruta_index_main_para_compatibilidad]"""
import sys,os,re,datetime,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
from ut_fixture import make
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
res=[]; skips=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
def skip(n,why): skips.append(n); print(f'SKIP {n} — {why}')
D=lambda y,m,d,h=0:datetime.datetime(y,m,d,h)
HDR=['Num vehiculo','last_date','% Conectado','Modelo de equipo']
MOT=['sin_vehiculo','fecha_vacia','fecha_no_valida','fecha_fuera_rango','vacio','no_numerico','negativo','mayor_100']
LBL={'sin_vehiculo':'Sin vehículo','fecha_vacia':'Fecha vacía','fecha_no_valida':'Fecha no válida','fecha_fuera_rango':'Fecha fuera de rango',
     'vacio':'% Conectado vacío','no_numerico':'% Conectado no numérico','negativo':'% Conectado negativo','mayor_100':'% Conectado mayor a 100'}
PCT={'vacio','no_numerico','negativo','mayor_100'}
# (fila, vehículo, fecha, % conectado, motivo esperado | None = procesado | 'ignorado' = encabezado repetido)
# Varias filas tienen más de un problema: solo cuenta el de mayor prioridad.
INTEGRAL=[
 (2,'V-1',D(2026,9,1,8),0.9,None),
 (3,'Num vehiculo','last_date','% Conectado','ignorado'),
 # fila 4 en blanco
 (5,None,None,'abc','sin_vehiculo'),              # sin vehículo + fecha vacía + % inválido
 (6,'V-2',None,'abc','fecha_vacia'),              # fecha vacía + % inválido
 (7,'V-2','   ',0.8,'fecha_vacia'),
 (8,'V-2','no es fecha',-1,'fecha_no_valida'),    # fecha no válida + % negativo
 (9,'V-2','31/x/2026',0.8,'fecha_no_valida'),
 (10,'V-3',D(1999,12,31),150,'fecha_fuera_rango'),# fuera de rango + % > 100
 (11,'V-3','2101-01-01',0.8,'fecha_fuera_rango'),
 (12,'V-3',5,0.8,'fecha_fuera_rango'),            # serial de Excel 5 = 1900
 (13,'V-3',D(2026,9,2,8),'','vacio'),
 (14,'V-3',D(2026,9,3,8),'abc','no_numerico'),
 # filas 15 y 16 en blanco
 (17,'V-3',D(2026,9,4,8),-1,'negativo'),
 (18,'V-3',D(2026,9,5,8),101,'mayor_100'),
 (19,'V-4',D(2026,10,1,8),'95%',None),
 (20,'V-4',D(2026,10,2,8),0.75,None),
 (21,'   ',D(2026,10,3,8),0.8,'sin_vehiculo'),
 (22,'V-5',D(2026,10,1,8),1,None),
]
def write_rows(path,rows):
    wb=openpyxl.Workbook(); ws=wb.active
    for c,h in enumerate(HDR,1): ws.cell(row=1,column=c,value=h)
    for r,vals in rows:
        for c,v in enumerate(vals,1):
            if v is not None: ws.cell(row=r,column=c,value=v)
    wb.save(path)
def fx(name):
    f=FIX+name
    if name=='cal_integral.xlsx': write_rows(f,[(r,[v,dt,p,'Concox']) for r,v,dt,p,_ in INTEGRAL])
    elif name=='cal_limpio.xlsx': make(f)
    elif name=='cal_todo_omitido.xlsx':
        write_rows(f,[(2,[None,D(2026,9,1),0.8,'C']),(3,['T-1',None,0.8,'C']),(4,['T-1','xx',0.8,'C']),(5,['T-1',D(1990,1,1),0.8,'C']),(6,['T-2',D(2026,9,1),'n/d','C'])])
    elif name=='cal_otro.xlsx': write_rows(f,[(2,['O-1',D(2026,11,1),0.9,'C']),(3,['O-1','sin fecha',0.9,'C'])])
    elif name=='cal_mixto.csv':
        with open(f,'w') as h:
            h.write(','.join(HDR)+'\n')
            h.write('C-1,2026-09-01 08:00,0.9,C\n,2026-09-02 08:00,0.9,C\nC-1,,0.9,C\nC-1,mañana,0.9,C\nC-1,1999-05-01,0.9,C\nC-2,2026-09-02 08:00,"101,5%",C\n')
    return f
EXP=[x for x in INTEGRAL if x[4] not in (None,'ignorado')]
def open_ut(p,html,exceljs='load',cons=None):
    b,pg,errs=new_page(p,html,exceljs=exceljs,console=cons)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1200); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(1200)
    return b,pg,errs
def load(pg,path,wait=2500): pg.set_input_files('#utFileInput',path); pg.wait_for_timeout(wait)
def state(pg):
    return pg.evaluate("""()=>{const q=document.getElementById('utQuality');const b=document.getElementById('btnUtDescartados');
      const g=x=>x===undefined?null:x;
      return {vis:getComputedStyle(q).display!=='none',btnVis:!!(b&&b.offsetParent),title:q.querySelector('.ut-q-title').innerText,
        proc:document.getElementById('utQProc').innerText,omit:document.getElementById('utQTotal').innerText,
        chips:[...document.querySelectorAll('#utQMotivos tr')].map(tr=>[...tr.cells].map(td=>td.textContent.trim())),head:[...document.querySelectorAll('.ut-q-table thead th')].map(th=>th.textContent.trim()),
        font:getComputedStyle(q).fontFamily,body:document.body.innerText,
        err:getComputedStyle(document.getElementById('utErrBox')).display==='flex'?document.getElementById('utErrMsg').innerText:'',
        q:utQualityStats,pct:utPctStats,
        omitted:utOmitted.map(d=>[d.registro,d.vehiculo,g(d.fecha),g(d.valor),d.motivo]),
        disc:utDiscarded.map(d=>[d.registro,d.vehiculo,g(d.fecha),g(d.valor),d.motivo])}}""")
def check_table(tag,st,exp_m):
    rows=st['chips']; tot=sum(exp_m.values())
    chk(f'tabla {tag}: encabezados Motivo | Cantidad | Porcentaje',st['head']==['Motivo','Cantidad','Porcentaje'],st['head'])
    chk(f'tabla {tag}: siempre las 8 categorías en orden + fila total',[r[0] for r in rows]==[LBL[m] for m in MOT]+['Total de registros omitidos'],[r[0] for r in rows])
    body=rows[:8]
    chk(f'tabla {tag}: cantidades reales por motivo',[int(r[1]) for r in body]==[exp_m[m] for m in MOT],body)
    chk(f'tabla {tag}: motivos en cero muestran 0 y 0.0%',all(r[2]=='0.0%' for r,m in zip(body,MOT) if exp_m[m]==0) and all(r[1]=='0' for r,m in zip(body,MOT) if exp_m[m]==0),body)
    shown=[float(r[2].rstrip('%')) for r in body]
    chk(f'tabla {tag}: porcentajes con 1 decimal, a menos de 0.1 del valor exacto',all(re.fullmatch(r'\d+\.\d%',r[2]) for r in body) and all(abs(v-exp_m[m]*100/tot)<0.1+1e-9 for v,m in zip(shown,MOT)),list(zip(shown,[exp_m[m]*100/tot for m in MOT])))
    chk(f'tabla {tag}: suma de cantidades = total omitido',sum(int(r[1]) for r in body)==int(rows[8][1])==tot==int(st['omit']),rows[8])
    chk(f'tabla {tag}: suma de porcentajes = 100%',round(sum(shown),1)==100.0 and rows[8][2]=='100%',(sum(shown),rows[8]))
def download(pg,path):
    with pg.expect_download(timeout=30000) as dl: pg.click('#btnUtDescartados')
    d=dl.value; d.save_as(path); return d.suggested_filename
def empty(v): return v in (None,'') or (isinstance(v,str) and v.strip()=='')
def same_val(got,exp):
    if empty(exp): return empty(got)
    if isinstance(exp,datetime.datetime): return isinstance(got,datetime.datetime) and abs((got-exp).total_seconds())<1
    if exp==5: return got==datetime.datetime(1900,1,5)        # serial con formato de fecha
    return got==exp
def check_excel(tag,path,fname,exp,ws_check=True):
    wb=openpyxl.load_workbook(path); ws=wb.active; rows=[[c.value for c in r] for r in ws.iter_rows()]
    chk(f'{tag}: nombre Uptime_Mensual_Registros_Omitidos_YYYY-MM-DD.xlsx',re.fullmatch(r'Uptime_Mensual_Registros_Omitidos_\d{4}-\d{2}-\d{2}\.xlsx',fname),fname)
    chk(f'{tag}: hoja "Registros omitidos"',wb.sheetnames==['Registros omitidos'],wb.sheetnames)
    chk(f'{tag}: encabezados',rows[0]==['Registro (fila original)','Vehículo','Fecha original','% Conectado original','Motivo de omisión'],rows[0])
    chk(f'{tag}: autofiltro A1:E{len(exp)+1}',ws.auto_filter.ref==f'A1:E{len(exp)+1}',ws.auto_filter.ref)
    if ws_check:
        chk(f'{tag}: encabezado fijo y formato (azul, negritas, fecha dd/mm/yyyy hh:mm)',ws.freeze_panes=='A2' and ws['A1'].font.b and ws['A1'].fill.fgColor.rgb=='FF00338D'
            and all(ws.cell(row=i+2,column=3).number_format=='dd/mm/yyyy hh:mm' for i,e in enumerate(exp) if isinstance(e[2],(datetime.datetime,int)) and not isinstance(e[2],bool)),
            (ws.freeze_panes,ws['A1'].fill.fgColor.rgb))
    body=rows[1:]
    chk(f'{tag}: {len(exp)} filas, en el orden del archivo',len(body)==len(exp) and [b[0] for b in body]==[e[0] for e in exp],[b[0] for b in body])
    bad=[(b,e) for b,e in zip(body,exp) if not (b[0]==e[0] and same_val(b[1],e[1]) and same_val(b[2],e[2]) and same_val(b[3],e[3]) and b[4]==LBL[e[4]])]
    chk(f'{tag}: fila, vehículo, fecha y % originales, motivo',not bad,bad)
with sync_playwright() as p:
    cons=[]; b,pg,errs=open_ut(p,HTML,'load',cons)
    # 1) archivo sin omisiones -> oculto
    load(pg,fx('cal_limpio.xlsx'),3000); st=state(pg)
    chk('sin omisiones: apartado y botón ocultos',not st['vis'] and not st['btnVis'] and st['omitted']==[] and st['q']['omitidos']==0,st['q'])
    chk('sin omisiones: procesados = leídos',st['q']['procesados']==st['q']['leidos']>0,st['q'])
    # 2) archivo integral
    load(pg,fx('cal_integral.xlsx')); st=state(pg); q=st['q']
    exp_m={m:sum(1 for e in EXP if e[4]==m) for m in MOT}
    chk('ocho motivos detectados con sus conteos',q['motivos']==exp_m,(q['motivos'],exp_m))
    chk('cada motivo tiene al menos un caso',all(v>0 for v in exp_m.values()))
    n_proc=sum(1 for x in INTEGRAL if x[4] is None)
    chk('encabezado repetido ignorado (no se cuenta)',q['leidos']==len(INTEGRAL)-1 and all(o[0]!=3 for o in st['omitted']),q)
    chk('sin doble conteo: procesados + omitidos = leídos',q['procesados']+q['omitidos']==q['leidos'] and q['procesados']==n_proc and q['omitidos']==len(EXP)==len(st['omitted']),q)
    chk('sin doble conteo: cada fila aparece una sola vez',len({o[0] for o in st['omitted']})==len(st['omitted']))
    chk('prioridad de clasificación y fila original (con filas en blanco)',[(o[0],o[4]) for o in st['omitted']]==[(e[0],e[4]) for e in EXP],[(o[0],o[4]) for o in st['omitted']])
    chk('vehículo y valores originales conservados',all((o[1]==(e[1] or '').strip()) and same_val(o[3],e[3]) for o,e in zip(st['omitted'],EXP)),st['omitted'])
    chk('fechas originales: texto tal cual',[o[2] for o in st['omitted'] if isinstance(o[2],str) and o[2]!='']==['   ','no es fecha','31/x/2026','2101-01-01'],st['omitted'])
    chk('fecha vacía conservada vacía',all(empty(o[2]) for o in st['omitted'] if o[0] in (5,6)))
    # compatibilidad de estructuras existentes
    pe=[e for e in EXP if e[4] in PCT]
    chk('utPctStats: estructura y valores',set(st['pct'])=={'evaluados','procesados','descartados','motivos'} and set(st['pct']['motivos'])=={'vacio','no_numerico','negativo','mayor_100'}
        and st['pct']['procesados']==n_proc and st['pct']['descartados']==len(pe) and st['pct']['evaluados']==n_proc+len(pe),st['pct'])
    chk('utDiscarded: solo % Conectado, mismos registros',[(d[0],d[4]) for d in st['disc']]==[(e[0],e[4]) for e in pe] and all(len(d)==5 for d in st['disc']),st['disc'])
    # interfaz
    chk('interfaz: título "Calidad de datos · Uptime Mensual"',st['title'].lower()=='calidad de datos · uptime mensual',st['title'])
    leg=pg.evaluate("(()=>{const h=document.querySelector('#utQuality .ut-q-head');return {txt:h.innerText.trim(),sub:document.querySelectorAll('#utQuality .ut-q-sub').length,body:document.body.innerText}})()")
    chk('sin leyenda descriptiva: el encabezado solo contiene el título',leg['txt'].lower()=='calidad de datos · uptime mensual' and leg['sub']==0
        and 'se omitieron al procesar' not in leg['body'] and 'sin importar los filtros' not in leg['body'] and 'número de fila en el archivo original' not in leg['body'],leg['txt'])
    chk('interfaz: procesados y omitidos',st['vis'] and st['btnVis'] and st['proc']==str(n_proc) and st['omit']==str(len(EXP)),(st['proc'],st['omit']))
    check_table('integral',st,exp_m)
    chk('interfaz: Montserrat',"Montserrat" in st['font'],st['font'])
    sty=pg.evaluate("""()=>{const q=document.getElementById('utQuality'),c=e=>getComputedStyle(e);
      const th=q.querySelector('.ut-q-table thead th'),td=q.querySelector('.ut-q-table tbody td'),tr=q.querySelector('.ut-q-table tbody tr'),tot=q.querySelector('.ut-q-table tr.total');
      return {head:c(q.querySelector('.ut-q-head')).backgroundImage,thBg:c(th).backgroundColor,thC:c(th).color,trBg:c(tr).backgroundColor,tdC:c(td).color,
        totBg:c(tot).backgroundColor,chips:q.querySelectorAll('.ut-q-chip').length,font:c(th).fontFamily}}""")
    chk('diseño: encabezado azul, tabla con encabezado azul/texto blanco, filas blancas, total azul claro, sin chips',
        # PR #29: mismo diseño con la paleta oficial Tecnomotum (modo claro): encabezado #0056B8 con texto blanco,
        # filas blancas, texto #081E43 y total azul claro.
        # Ajustes PR #29 (vidrio): filas de vidrio blanco (≥ 85 % de opacidad) y total azul claro translúcido.
        'gradient' in sty['head'] and sty['thBg']=='rgb(0, 86, 184)' and sty['thC']=='rgb(255, 255, 255)'
        and re.match(r'rgba?\(255, 255, 255(, 0\.(8[5-9]|9\d*))?\)$',sty['trBg'])
        and sty['tdC']=='rgb(8, 30, 67)' and (lambda c:c[2]>c[0] and c[0]>=200)([int(float(x)) for x in re.findall(r'[\d.]+',sty['totBg'])[:3]])
        and sty['chips']==0 and 'Montserrat' in sty['font'],sty)
    chk('sin notificación redundante ni aviso',st['err']=='' and 'Se procesaron' not in st['body'],st['err'])
    # 3) Excel ExcelJS
    fn=download(pg,FIX+'cal_pro.xlsx'); check_excel('ExcelJS',FIX+'cal_pro.xlsx',fn,EXP)
    # 4) independencia de filtros
    pg.select_option('#utFilterMes','2026-10'); pg.select_option('#utFilterRange','high'); pg.fill('#utSearch','V-4'); pg.wait_for_timeout(600)
    st2=state(pg); fn=download(pg,FIX+'cal_filtros.xlsx')
    chk('filtros activos: reporte sin cambios',st2['omitted']==st['omitted'] and st2['q']==st['q'] and st2['omit']==st['omit'],st2['q'])
    check_excel('ExcelJS con filtros',FIX+'cal_filtros.xlsx',fn,EXP)
    pg.click('#btnUtClear'); pg.wait_for_timeout(400)
    # 5) otro archivo -> se regenera
    load(pg,fx('cal_otro.xlsx')); st=state(pg)
    check_table('un solo motivo',st,{m:(1 if m=='fecha_no_valida' else 0) for m in MOT})
    chk('otro archivo: reporte regenerado',st['omitted']==[[3,'O-1','sin fecha',0.9,'fecha_no_valida']] and st['q']['procesados']==1 and st['disc']==[],st)
    load(pg,fx('cal_limpio.xlsx'),3000); st=state(pg)
    chk('otro archivo sin omisiones: reporte limpio',not st['vis'] and st['omitted']==[] and st['disc']==[],st['q'])
    # 6) todo omitido
    load(pg,fx('cal_todo_omitido.xlsx')); st=state(pg)
    check_table('todo omitido (con ceros y tercios)',st,{'sin_vehiculo':1,'fecha_vacia':1,'fecha_no_valida':1,'fecha_fuera_rango':1,'vacio':0,'no_numerico':1,'negativo':0,'mayor_100':0})
    exp_all=[(2,'',D(2026,9,1),0.8,'sin_vehiculo'),(3,'T-1',None,0.8,'fecha_vacia'),(4,'T-1','xx',0.8,'fecha_no_valida'),(5,'T-1',D(1990,1,1),0.8,'fecha_fuera_rango'),(6,'T-2',D(2026,9,1),'n/d','no_numerico')]
    chk('todo omitido: error real y apartado visible',st['vis'] and 'No se encontraron registros válidos' in st['err'] and st['proc']=='0' and st['omit']=='5',(st['err'],st['proc'],st['omit']))
    fn=download(pg,FIX+'cal_todo.xlsx'); check_excel('ExcelJS todo omitido',FIX+'cal_todo.xlsx',fn,exp_all)
    # 7) Cambiar archivo
    pg.click('#btnUtReset'); pg.wait_for_timeout(400); st=state(pg)
    chk('Cambiar: todo limpio',not st['vis'] and st['omitted']==[] and st['disc']==[] and st['q']['leidos']==0 and st['q']['omitidos']==0,st['q'])
    # 8) CSV: fechas originales como texto
    load(pg,fx('cal_mixto.csv')); st=state(pg)
    chk('CSV: motivos y fechas originales de texto',[(o[0],o[2],o[4]) for o in st['omitted']]==[(3,'2026-09-02 08:00','sin_vehiculo'),(4,'','fecha_vacia'),(5,'mañana','fecha_no_valida'),(6,'1999-05-01','fecha_fuera_rango'),(7,'2026-09-02 08:00','mayor_100')],st['omitted'])
    fn=download(pg,FIX+'cal_csv.xlsx'); rows=[[c.value for c in r] for r in openpyxl.load_workbook(FIX+'cal_csv.xlsx').active.iter_rows()]
    chk('CSV: Excel con texto original',[None if empty(r[2]) else r[2] for r in rows[1:]]==['2026-09-02 08:00',None,'mañana','1999-05-01','2026-09-02 08:00'] and rows[5][3]=='101,5%',rows)
    # 8b) redondeo: 3 motivos con 1 registro cada uno (33.3 + 33.3 + 33.4 = 100.0)
    tf=FIX+'cal_tercios.xlsx'; write_rows(tf,[(2,['R-1',D(2026,9,1),0.9,'C']),(3,[None,D(2026,9,2),0.9,'C']),(4,['R-1','zz',0.9,'C']),(5,['R-1',D(2026,9,3),-1,'C'])])
    load(pg,tf); st=state(pg)
    check_table('tercios',st,{m:(1 if m in ('sin_vehiculo','fecha_no_valida','negativo') else 0) for m in MOT})
    # 8c) pantalla pequeña (390 px): sin desbordes, tabla de ancho completo, indicadores lado a lado
    pg.set_viewport_size({'width':390,'height':844}); load(pg,fx('cal_integral.xlsx')); pg.wait_for_timeout(400)
    m=pg.evaluate("""()=>{const q=document.getElementById('utQuality'),w=q.querySelector('.ut-q-table-wrap'),t=q.querySelector('.ut-q-table'),
      st=[...q.querySelectorAll('.ut-q-stat')].map(e=>e.getBoundingClientRect()),b=document.getElementById('btnUtDescartados').getBoundingClientRect(),qr=q.getBoundingClientRect();
      return {doc:document.documentElement.scrollWidth,vw:innerWidth,qw:qr.width,wrapW:w.clientWidth,wrapSW:w.scrollWidth,tw:t.getBoundingClientRect().width,
        sameRow:Math.abs(st[0].top-st[1].top)<1,btnW:b.width,bodyW:qr.width}}""")
    chk('móvil: sin desbordamiento horizontal',m['doc']<=m['vw'] and m['wrapSW']<=m['wrapW']+1,m)
    chk('móvil: tabla de ancho completo e indicadores lado a lado',abs(m['tw']-m['wrapW'])<=2 and m['sameRow'],m)
    chk('móvil: botón de descarga a todo el ancho',m['btnW']>=m['bodyW']-40,m)
    pg.set_viewport_size({'width':1300,'height':900})
    chk('sin errores de JavaScript',not errs,errs)
    chk('sin errores de consola',not cons,cons)
    b.close()
    # 9) respaldo SheetJS
    cons2=[]; b,pg,errs=open_ut(p,HTML,'abort',cons2)
    load(pg,fx('cal_integral.xlsx')); fn=download(pg,FIX+'cal_basic.xlsx')
    check_excel('SheetJS',FIX+'cal_basic.xlsx',fn,EXP,ws_check=False)
    chk('SheetJS: sin errores de JavaScript',not errs,errs)
    b.close()
    # 10) compatibilidad con main: resultados, KPIs, utPctStats y utDiscarded idénticos
    for name in ('cal_integral.xlsx','cal_limpio.xlsx','cal_mixto.csv'):
        test=f'compatibilidad {name}: utData, KPIs, utPctStats y utDiscarded idénticos a main'
        if not BASE: skip(test,'falta el index.html de referencia de main (2.º argumento o UT_HTML_BASE)'); continue
        if not os.path.exists(BASE): skip(test,f'no existe el archivo de referencia {BASE}'); continue
        outs=[]
        for h in (BASE,HTML):
            bb,pp,_=open_ut(p,h); load(pp,fx(name),3000)
            outs.append(pp.evaluate("""[utData.map(r=>[r.vehiculo,r.monthKey,r.uptime,r.level,r.dias,r.pctAvg]),utPctStats,
              utDiscarded.map(d=>[d.registro,d.vehiculo,d.fecha,d.valor,d.motivo]),
              ['utKpiVeh','utKpiAvg','utKpiBad','utKpiMeses','utGlobHigh','utGlobLow'].map(i=>{const e=document.getElementById(i);return e?e.innerText:null})]""")); bb.close()
        chk(test,outs[0]==outs[1],outs)
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})')
for n in skips: print('  SKIP:',n)
sys.exit(1 if n_fail else 0)
