"""Mejora 11 — Excel completo de Uptime del Día (4 hojas).
Datos 100 % sintéticos y deterministas (fechas relativas al día de ejecución), generados aquí.
Uso: TZ=UTC python tests/dia_xlsx_test.py [ruta_index.html] [ruta_index_main_para_compatibilidad]"""
import sys,os,re,datetime,zipfile,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
res=[]; skips=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
def skip(n,why): skips.append(n); print(f'SKIP {n} — {why}')
TODAY=datetime.datetime.combine(datetime.date.today(),datetime.time(8,30))
OLD=TODAY-datetime.timedelta(days=3); OLDER=TODAY-datetime.timedelta(days=40)
SHEETS=['Resumen ejecutivo','Detalle completo','Sin Posicion GPS','Sin Posicion Camara']
ST={'ok':'Posicionando','old':'Sin posicion','dash':'Sin reporte','na':'Sin equipo'}
VAL={'ok':TODAY,'old':OLD,'older':OLDER,'dash':'-','na':'N/A'}
# Posiciones: (ECO, gps, cam) usando claves de VAL
POS=[('T-01','ok','ok'),('T-02','ok','old'),('T-03','old','ok'),('T-04','dash','na'),('T-05','na','dash'),
     ('T-06','older','older'),('T-07','na','na'),('T-08','ok','dash'),('T-02','old','old'),   # T-02 duplicado
     ('CAJA-1','ok','ok'),('T-09','dash','dash'),('T-10','old','ok')]
UNI=[('T-01','Tractocamión'),('T-02','Tractocamion'),('T-03','Tractocamiones'),('T-04','Tractocamión'),('T-05','Tractocamión'),
     ('T-06','Tractocamión'),('T-07','Tractocamión'),('T-08','Tractocamión'),('T-09','Tractocamión'),('T-10','Tractocamión'),
     ('T-11','Tractocamión'),('CAJA-1','Remolque')]          # T-11 sin posiciones -> Sin reporte en ambos
def st_key(k): return 'old' if k=='older' else k
def expected(mode):
    out={};order=[]
    for e,g,c in POS:
        if mode=='doble' and e=='CAJA-1': continue
        if e.lower() in out: continue
        out[e.lower()]=(e,ST[st_key(g)],VAL[g] if g in ('ok','old','older') else None,ST[st_key(c)],VAL[c] if c in ('ok','old','older') else None); order.append(e.lower())
    if mode=='doble':
        out['t-11']=('T-11','Sin reporte',None,'Sin reporte',None); order.append('t-11')
    return [out[k] for k in order]
def fixtures():
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','Tipo'])
    for r in UNI: ws.append(list(r))
    wb.save(FIX+'dia_unidades.xlsx')
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','GPS Módem','DriverCoach'])
    for e,g,c in POS: ws.append([e,VAL[g],VAL[c]])
    wb.save(FIX+'dia_posiciones.xlsx')
def open_mode(p,html,mode,exceljs,cons=None):
    b,pg,errs=new_page(p,html,exceljs=exceljs,console=cons)
    pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(400)
    if mode=='doble':
        pg.set_input_files('#fileInputUnidades',FIX+'dia_unidades.xlsx'); pg.wait_for_timeout(800)
        pg.set_input_files('#fileInputPosiciones',FIX+'dia_posiciones.xlsx'); pg.wait_for_timeout(800)
        pg.evaluate("openModalDoble()"); pg.wait_for_timeout(800)
    else:
        pg.set_input_files('#fileInput',FIX+'dia_posiciones.xlsx'); pg.wait_for_timeout(1200)
    pg.evaluate("""()=>{document.getElementById('sEco').value='# Economico';document.getElementById('sGps').value='GPS Módem';document.getElementById('sCam').value='DriverCoach';document.getElementById('btnGo').click()}""")
    pg.wait_for_timeout(2000)
    return b,pg,errs
def page_state(pg):
    return pg.evaluate("""()=>{const t=id=>{const e=document.getElementById(id);return e?+e.textContent:null};
      return {units:lastUnits.map(u=>({eco:u.eco,gpsNA:u.gpsNA,gpsOk:u.gpsOk,gpsDash:u.gpsDash,camNA:u.camNA,camOk:u.camOk,camDash:u.camDash,
        g:u.gpsDate?[u.gpsDate.getFullYear(),u.gpsDate.getMonth()+1,u.gpsDate.getDate()]:null,c:u.camDate?[u.camDate.getFullYear(),u.camDate.getMonth()+1,u.camDate.getDate()]:null})),
        gN:t('gTotal'),gPos:t('gPosN'),gNeg:t('gNegN'),cN:t('cTotal'),cPos:t('cPosN'),cNeg:t('cNegN')}}""")
def export(pg,path):
    with pg.expect_download(timeout=30000) as dl: pg.evaluate("exportSinPosicionXlsx()")
    d=dl.value; d.save_as(path); return d.suggested_filename
def st_of(u,k): return 'Sin equipo' if u[k+'NA'] else 'Posicionando' if u[k+'Ok'] else 'Sin reporte' if u[k+'Dash'] else 'Sin posicion'
def rows_of(ws): return [[c.value for c in r] for r in ws.iter_rows()]
def as_date(v):
    return v.date() if isinstance(v,datetime.datetime) else None
def check(tag,path,fname,stt,mode,pro):
    wb=openpyxl.load_workbook(path)
    chk(f'{tag}: nombre de archivo sin cambios',re.fullmatch(r'Uptime_Dia_Unidades_Sin_Posicion_\d{4}-\d{2}-\d{2}\.xlsx',fname),fname)
    chk(f'{tag}: cuatro hojas en orden',wb.sheetnames==SHEETS,wb.sheetnames)
    D=rows_of(wb['Detalle completo']); R=rows_of(wb['Resumen ejecutivo'])
    chk(f'{tag}: encabezados del detalle',D[0]==['Económico','Estado GPS','Última posición GPS','Estado Cámara','Última posición Cámara'],D[0])
    body=D[1:]; ecos=[r[0] for r in body]
    # unidades procesadas (sin duplicar, primera aparición)
    seen=set(); uniq=[]
    for u in stt['units']:
        if u['eco'].lower() in seen: continue
        seen.add(u['eco'].lower()); uniq.append(u)
    chk(f'{tag}: todas las unidades procesadas aparecen ({len(uniq)})',ecos==[u['eco'] for u in uniq],(ecos,[u['eco'] for u in uniq]))
    chk(f'{tag}: sin ECO duplicados',len({e.lower() for e in ecos})==len(ecos))
    chk(f'{tag}: estados = datos del dashboard (lastUnits)',all(r[1]==st_of(u,'gps') and r[3]==st_of(u,'cam') for r,u in zip(body,uniq)),[(r,u) for r,u in zip(body,uniq) if r[1]!=st_of(u,'gps') or r[3]!=st_of(u,'cam')][:3])
    dok=all(((as_date(r[2])==datetime.date(*u['g'])) if u['g'] else r[2]=='-') and ((as_date(r[4])==datetime.date(*u['c'])) if u['c'] else r[4]=='-') for r,u in zip(body,uniq))
    chk(f'{tag}: fechas = fechas procesadas',dok,[(r,u['g'],u['c']) for r,u in zip(body,uniq)][:4])
    exp=expected(mode)
    chk(f'{tag}: detalle = oráculo independiente del archivo',[(r[0],r[1],as_date(r[2]),r[3],as_date(r[4])) for r in body]==[(e,g,gd.date() if gd else None,c,cd.date() if cd else None) for e,g,gd,c,cd in exp],
        [(r[0],r[1],r[3]) for r in body])
    # resumen
    chk(f'{tag}: encabezados del resumen',R[0]==['Indicador','Valor','% del total'],R[0])
    lab=[r[0] for r in R[1:]]
    chk(f'{tag}: indicadores del resumen',lab==['Fecha de generación','Total de unidades analizadas (ECO únicos)']+[f'{g} · {s}' for g in ('GPS','Cámara') for s in ('Posicionando','Sin posición','Sin reporte','Sin equipo')],lab)
    gen=R[1][1]
    chk(f'{tag}: fecha de generación (hoy)',isinstance(gen,datetime.datetime) and gen.date()==datetime.date.today(),gen)
    T=R[2][1]; chk(f'{tag}: total = ECO únicos del detalle',T==len(body),(T,len(body)))
    vals={r[0]:r[1] for r in R[1:]}; pcts={r[0]:r[2] for r in R[1:]}
    ok=True
    for g,col in (('GPS',1),('Cámara',3)):
        for s,raw in (('Posicionando','Posicionando'),('Sin posición','Sin posicion'),('Sin reporte','Sin reporte'),('Sin equipo','Sin equipo')):
            n=sum(1 for r in body if r[col]==raw)
            if vals[f'{g} · {s}']!=n or abs(pcts[f'{g} · {s}']-(n/T if T else 0))>1e-9: ok=False
    chk(f'{tag}: resumen = conteos del detalle (cantidad y %)',ok,R)
    chk(f'{tag}: cada distribución suma el total',sum(vals[f'GPS · {s}'] for s in ('Posicionando','Sin posición','Sin reporte','Sin equipo'))==T==sum(vals[f'Cámara · {s}'] for s in ('Posicionando','Sin posición','Sin reporte','Sin equipo')))
    # coherencia con KPIs del dashboard (sin duplicados en el archivo procesado = mismos totales)
    if mode=='doble':
        chk(f'{tag}: resumen = KPIs del dashboard',T-vals['GPS · Sin equipo']==stt['gN'] and vals['GPS · Posicionando']==stt['gPos'] and vals['GPS · Sin posición']+vals['GPS · Sin reporte']==stt['gNeg']
            and T-vals['Cámara · Sin equipo']==stt['cN'] and vals['Cámara · Posicionando']==stt['cPos'] and vals['Cámara · Sin posición']+vals['Cámara · Sin reporte']==stt['cNeg'],(vals,stt))
    # hojas existentes = lastUnits filtrado (misma regla que antes)
    for name,k in (('Sin Posicion GPS','gps'),('Sin Posicion Camara','cam')):
        rr=rows_of(wb[name]); e=[r[0] for r in rr[1:]]
        want=[]; s2=set()
        for u in stt['units']:
            if u[k+'NA'] or u[k+'Ok'] or u['eco'].lower() in s2: continue
            s2.add(u['eco'].lower()); want.append(u['eco'])
        chk(f'{tag}: {name} con sus unidades de siempre',e==(want or ['Sin registros']),(e,want))
    if pro:
        for name in SHEETS:
            ws=wb[name]; n=ws.max_row; nc=ws.max_column; L='ABCDEF'[nc-1]
            h=ws['A1']
            chk(f'{tag}: {name}: fila 1 congelada, autofiltro A1:{L}{n}, encabezado azul/blanco',ws.freeze_panes=='A2' and ws.auto_filter.ref==f'A1:{L}{n}' and h.fill.fgColor.rgb=='FF00338D' and h.font.bold and h.font.color.rgb=='FFFFFFFF',(ws.freeze_panes,ws.auto_filter.ref))
            chk(f'{tag}: {name}: filas alternas y bordes',ws['A2'].fill.fgColor.rgb in ('FFFFFFFF','FFDDF5E8','FFFDE3E6','FFFFF1D6','FFE6E8EC') and (n<3 or ws['A3'].fill.fgColor.rgb=='FFEAF3FF') and ws['A2'].border.left.style=='thin')
            z=zipfile.ZipFile(path); cx=re.search(r'<cols>(.*?)</cols>',z.read(f'xl/worksheets/sheet{SHEETS.index(name)+1}.xml').decode()).group(1)
            w=[float(m) for m in re.findall(r'width="([\d.]+)"',cx)]
            chk(f'{tag}: {name}: anchos ajustados',len(w)>=3 and all(x>=14 for x in w),w)
        ws=wb['Detalle completo']
        fills={ws.cell(r,c).value:ws.cell(r,c).fill.fgColor.rgb for r in range(2,ws.max_row+1) for c in (2,4)}
        chk(f'{tag}: estados diferenciados por color en el detalle',fills.get('Posicionando')=='FFDDF5E8' and fills.get('Sin posicion')=='FFFDE3E6' and fills.get('Sin reporte')=='FFFFF1D6' and fills.get('Sin equipo')=='FFE6E8EC',fills)
        chk(f'{tag}: formato de fecha y porcentaje',ws['C2'].number_format=='dd/mm/yyyy' and wb['Resumen ejecutivo']['C4'].number_format=='0.0%' and wb['Resumen ejecutivo']['B2'].number_format=='dd/mm/yyyy hh:mm')
    else:
        chk(f'{tag}: autofiltro en hojas nuevas',wb['Resumen ejecutivo'].auto_filter.ref and wb['Detalle completo'].auto_filter.ref==f'A1:E{len(body)+1}',wb['Detalle completo'].auto_filter.ref)
    return wb
with sync_playwright() as p:
    fixtures()
    for mode in ('doble','single'):
        for exceljs in ('load','abort'):
            tag=f'[{mode} · {"ExcelJS" if exceljs=="load" else "SheetJS"}]'
            cons=[]; b,pg,errs=open_mode(p,HTML,mode,exceljs,cons)
            stt=page_state(pg)
            chk(f'{tag}: análisis ejecutado',len(stt['units'])>0,stt)
            path=FIX+f'dia_{mode}_{exceljs}.xlsx'; fn=export(pg,path)
            check(tag,path,fn,stt,mode,exceljs=='load')
            if mode=='single': chk(f'{tag}: ECO duplicado en el archivo se reporta una vez',sum(1 for u in stt['units'] if u['eco']=='T-02')==2)
            chk(f'{tag}: sin errores de JavaScript ni de consola',not errs and not [c for c in cons if 'Failed to load resource' not in c],(errs,cons))
            b.close()
    # compatibilidad: las dos hojas existentes idénticas a main (valores y estilo de encabezado/estados)
    for mode in ('doble','single'):
        for exceljs in ('load','abort'):
            test=f'compatibilidad [{mode} · {"ExcelJS" if exceljs=="load" else "SheetJS"}]: hojas Sin Posicion GPS / Camara idénticas a main'
            if not BASE: skip(test,'falta el index.html de referencia de main (2.º argumento o UT_HTML_BASE)'); continue
            if not os.path.exists(BASE): skip(test,f'no existe {BASE}'); continue
            out=[]
            for h in (BASE,HTML):
                b,pg,_=open_mode(p,h,mode,exceljs); path=FIX+f'dia_cmp_{len(out)}.xlsx'; export(pg,path); b.close()
                wb=openpyxl.load_workbook(path)
                out.append({n:[[(c.value,c.fill.fgColor.rgb if exceljs=='load' else None,c.font.bold if exceljs=='load' else None) for c in r] for r in wb[n].iter_rows()] for n in ('Sin Posicion GPS','Sin Posicion Camara')})
            chk(test,out[0]==out[1],'diferencias')
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})')
for n in skips: print('  SKIP:',n)
sys.exit(1 if n_fail else 0)
