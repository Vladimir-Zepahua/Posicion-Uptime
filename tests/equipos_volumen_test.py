"""Identificación de Equipos e IMEI: volumen real, cantidades independientes y rendimiento.
Supabase se sustituye por la simulación local (tests/mock_supabase.js); datos sintéticos.
Escenarios: Archivo 1 = 93,895 y Archivo 2 = 80,003 registros (también iguales y Archivo 2 mayor),
valores de relleno repetidos en ambos archivos («0», «N/A»), validación en Web Worker sin bloquear
la interfaz, resumen antes de terminar las relaciones, publicación con cantidades distintas y consulta
del catálogo publicado con el mismo volumen. Los tiempos se miden en este entorno (Chromium sin
interfaz); en otros equipos variarán, por eso los umbrales son amplios.
Uso: TZ=UTC python tests/equipos_volumen_test.py [ruta_index.html]"""
import sys,os,time,random
from playwright.sync_api import sync_playwright
from openpyxl import Workbook
from harness import new_page,HTML_DEFAULT,FIX,auth_mock,SUPERADMIN
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
G={'provider':'google','providers':['google']}
ADM={'id':'00000000-0000-0000-0000-000000000002','email':'ana.admin@tecnomotum.com','app_metadata':G}
USR={'id':'00000000-0000-0000-0000-000000000003','email':'luis.user@tecnomotum.com','app_metadata':G}
USERS={'sa':{'email':SUPERADMIN['email'],'auth_user_id':SUPERADMIN['id'],'role':'superadmin','is_active':True},
       'adm':{'email':ADM['email'],'auth_user_id':ADM['id'],'role':'admin','is_active':True},
       'usr':{'email':USR['email'],'auth_user_id':USR['id'],'role':'user','is_active':True}}
TECH_H=['SERIE','IMEI','MODELO','TELEFONO','ICCID']
UNIT_H=['# Económico','Cliente','Dispositivo de rastreo principal','Producto','Placas','VIN','Teléfono','Número de serie satelital','IMEI Cámara']

def save(name,h,rows):
    path=os.path.join(FIX,name)
    if os.path.exists(path): return path
    wb=Workbook(write_only=True); ws=wb.create_sheet(); ws.append(h)
    for r in rows: ws.append(r)
    wb.save(path); return path
def tech_rows(n,relleno):
    for i in range(1,n+1):
        imei=str(350000000000000+i); tel='55'+str(10000000+i)
        if relleno and i%3==0: imei='0'; tel='N/A'
        yield [f'S{i:07d}',imei,f'VT-{i%9}',tel,'8952'+str(1000000000000000+i)]
def unit_rows(n,ntech,relleno,seed=7):
    rnd=random.Random(seed)
    for j in range(1,n+1):
        t=rnd.randint(1,ntech)
        dev=f'S{t:07d}' if j%4 else ''; sat=f'S{t:07d}' if j%4==0 else ''
        cam=str(350000000000000+t) if j%5==0 else ''; tel='55'+str(10000000+t) if j%7==0 else ''
        if relleno and j%3==0: cam='0'; tel='N/A'
        yield [f'E-{j:06d}',f'Cliente {j%850}',dev,'GPS',f'P{j:06d}',f'VIN{j:014d}',tel,sat,cam]
SC={
  'real':  (save('vol_t_93895.xlsx',TECH_H,tech_rows(93895,True)), save('vol_u_80003.xlsx',UNIT_H,unit_rows(80003,93895,True)), 93895, 80003),
  'igual': (save('vol_t_50000.xlsx',TECH_H,tech_rows(50000,False)),save('vol_u_50000.xlsx',UNIT_H,unit_rows(50000,50000,False)),50000,50000),
  'mayor2':(save('vol_t_30000.xlsx',TECH_H,tech_rows(30000,False)),save('vol_u_60000.xlsx',UNIT_H,unit_rows(60000,30000,False)),30000,60000),
}
LONG=save('vol_u_largo.xlsx',UNIT_H,[['E-1','Cliente '+'x'*501,'S1','','','','','','']])

def page(p,user,**extra):
    cons=[]; b,pg,errs=new_page(p,HTML,auth=auth_mock(user,dict(USERS),**extra),console=cons); return b,pg,errs,cons
def to_menu(pg):
    if pg.evaluate("document.getElementById('appRoot').classList.contains('show')"): pg.evaluate("homeReturn()")
    else: pg.evaluate("homeGoToMenu()")
    pg.wait_for_timeout(500)
def open_admin(pg): to_menu(pg); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1500)
def open_mod(pg):
    to_menu(pg); pg.evaluate("window.__eqSeq0=_eqLoadSeq"); pg.evaluate("homeOpenModule('imei')")
    pg.wait_for_function("""(()=>_eqLoadSeq>window.__eqSeq0 && !/Cargando|Preparando/.test(imeiFInfo.textContent) && imeiDash.getAttribute('aria-busy')!=='true' && ![...document.querySelectorAll('#tab-imei .sk')].some(e=>e.offsetParent) &&
        (imeiDash.style.display==='block' || getComputedStyle(imeiNoDataBanner).display!=='none' || getComputedStyle(imeiErrBox).display!=='none'))()""",timeout=300000)
    pg.wait_for_timeout(300)
def lag_probe(pg):
    # Mide el mayor intervalo sin que el hilo principal responda (temporizador cada 50 ms) y guarda
    # cada estado del resumen de validación (MutationObserver).
    pg.evaluate("""()=>{window.__lag=0;let last=performance.now();clearInterval(window.__lagT);
      window.__lagT=setInterval(()=>{const n=performance.now();__lag=Math.max(__lag,n-last-50);last=n},50);
      window.__snaps=[];new MutationObserver(()=>__snaps.push([eqSummary.textContent,eqPublishBtn.disabled])).observe(eqSummary,{childList:true,subtree:true,characterData:true});}""")
def select(pg,kind,path):
    t0=time.time(); pg.set_input_files(f'#eqInput-{kind}',path)
    first=pg.evaluate(f"document.getElementById('eqState-{kind}').textContent")
    pg.wait_for_function(f"document.getElementById('eqState-{kind}').textContent!=='Validando...'",timeout=300000)
    return first,time.time()-t0
def wait_rel(pg): pg.wait_for_function("!/Analizando|Validando\\.\\.\\./.test(eqSummary.textContent)",timeout=300000); pg.wait_for_timeout(200)
def summary(pg): return [t for _,t in pg.evaluate("[...document.querySelectorAll('#eqSummary li')].map(l=>[l.className,l.textContent])")]
def li(pg): return pg.evaluate("[...document.querySelectorAll('#eqSummary li')].map(l=>[l.className,l.textContent])")
def slot(pg,k): return pg.evaluate(f"['eqName','eqRecs','eqState'].map(x=>document.getElementById(x+'-{k}').textContent)")
def store_counts(pg):
    return pg.evaluate("""(()=>{const st=window.__eqMem;if(!st)return null;const l=st.lotes.find(x=>x.estado==='publicado');
      return l?[l.registros_tecnico,l.registros_unidades,st.tecnico[l.id].length,st.unidades[l.id].length,st.lotes.length]:[0,0,0,0,st.lotes.length]})()""")
def fmt(n): return f'{n:,}'

with sync_playwright() as p:
    # ── A/E. Volumen real: 93,895 + 80,003 con valores de relleno repetidos ──
    b,pg,errs,cons=page(p,ADM); open_admin(pg); lag_probe(pg)
    t1,t,n1=SC['real'][0],SC['real'][1],SC['real'][2]
    st1,d1=select(pg,'tecnico',SC['real'][0])
    chk('Archivo 1 (93,895): estado «Validando...» inmediato y validación independiente',st1=='Validando...' and slot(pg,'tecnico')==['vol_t_93895.xlsx','93,895 registros','Válido'],(st1,slot(pg,'tecnico')))
    chk('con un solo archivo: publicar deshabilitado y resumen visible',pg.evaluate("eqPublishBtn.disabled") and any('Se requieren ambos archivos' in x for x in summary(pg)),summary(pg))
    st2,d2=select(pg,'unidades',SC['real'][1]); wait_rel(pg)
    print(f'   tiempos: Archivo 1 {d1:.1f} s, Archivo 2 {d2:.1f} s; mayor bloqueo del hilo principal {pg.evaluate("Math.round(__lag)")} ms')
    chk('Archivo 2 (80,003): «Validando...» inmediato y Válido',st2=='Validando...' and slot(pg,'unidades')==['vol_u_80003.xlsx','80,003 registros','Válido'],(st2,slot(pg,'unidades')))
    lag=pg.evaluate("Math.round(__lag)")
    chk('la interfaz no se bloquea: mayor pausa del hilo principal < 1,000 ms durante lectura, validación y relaciones',lag<1000,lag)
    snaps=pg.evaluate("__snaps")
    early=[s for s in snaps if 'Analizando coincidencias' in s[0] and 'Archivo 2 (vol_u_80003.xlsx): Válido · 80,003 registros.' in s[0]]
    chk('el resumen de cada archivo se muestra antes de terminar el análisis, con publicar ya habilitado',early and not any(s[1] for s in early),len(early))
    chk('nunca queda vacío: todos los estados del resumen tienen contenido',all(len(s[0])>len('Resumen de validación') for s in snaps if s[0]),[s[0][:60] for s in snaps][:5])
    sm=summary(pg)
    chk('cantidades distintas aceptadas: cada archivo Válido con su cantidad, sin errores',any(x.startswith('Archivo 1 (vol_t_93895.xlsx): Válido · 93,895 registros') for x in sm) and any(x.startswith('Archivo 2 (vol_u_80003.xlsx): Válido · 80,003 registros') for x in sm) and not [c for c,_ in li(pg) if c=='err'],sm)
    chk('coincidencias y equipos sin coincidencia: avisos informativos que conservan los registros',any(x.startswith('Coincidencias encontradas: ') for x in sm) and any(x.startswith('Equipos sin coincidencia: ') and x.endswith('(se conservan y podrán consultarse).') for x in sm) and all(c in ('ok','warn','info') for c,_ in li(pg)),sm)
    fl=[x for x in sm if 'valor de relleno' in x]
    exp=['Archivo 1: 31,298 registros tienen «0» en «IMEI»','Archivo 1: 31,298 registros tienen «N/A» en «TELEFONO»',
         'Archivo 2: 26,667 registros tienen «0» en «IMEI Cámara»','Archivo 2: 26,667 registros tienen «N/A» en «Teléfono»']
    chk('valores de relleno («0» en IMEI/IMEI Cámara, «N/A» en TELEFONO/Teléfono): aviso informativo con la cantidad y el motivo',len(fl)==4 and all(any(x.startswith(e) for x in fl) for e in exp) and all('no se usa para relacionar' in x for x in fl),fl)
    chk('sin límites de combinaciones: ningún valor legítimo se excluye',not any('combinaciones' in x for x in sm),sm)
    chk('ambos válidos con cantidades distintas: publicar habilitado',not pg.evaluate("eqPublishBtn.disabled"))
    vis=pg.evaluate("[...['eqState-tecnico','eqState-unidades'].map(id=>document.getElementById(id)),...document.querySelectorAll('#eqSummary li')].map(e=>e.getClientRects().length>0 && e.offsetHeight>0)")
    chk('93,895 / 80,003: estados «Válido» y todas las líneas del resumen visibles en pantalla',vis and all(vis),vis)
    pg.click('#eqPublishBtn'); pg.wait_for_selector('#umConfirmBg.show',timeout=5000); pg.click('#umConfirmYes')
    t0=time.time(); pg.wait_for_function("!_eqBusy",timeout=600000); pg.wait_for_timeout(800)
    sc=store_counts(pg)
    chk(f'publicación atómica con cantidades distintas: 93,895 + 80,003 en un solo lote ({time.time()-t0:.0f} s)',sc==[93895,80003,93895,80003,1],sc)
    m=pg.evaluate("document.getElementById('imeiAdminMsg').textContent")
    chk('resultado de la operación',m=='Versión publicada: vol_t_93895.xlsx (93,895 registros) y vol_u_80003.xlsx (80,003 registros).',m)
    lag_probe(pg); t0=time.time(); open_mod(pg); dt=time.time()-t0
    tot=pg.evaluate("eqTotalResults()"); lag=pg.evaluate("Math.round(__lag)")
    chk(f'consulta del lote publicado (93,895 + 80,003) en {dt:.1f} s sin bloquear (> 1,000 ms)',pg.evaluate("imeiDash.style.display")=='block' and lag<1000,(dt,lag))
    pg.evaluate("window.__all=eqViewItems(0)")
    alone=pg.evaluate("__all.filter(r=>r.t&&!r.u).length"); uonly=pg.evaluate("__all.filter(r=>!r.t&&r.u).length")
    techs=pg.evaluate("new Set(__all.filter(r=>r.t).map(r=>r.t.fila)).size"); units=pg.evaluate("new Set(__all.filter(r=>r.u).map(r=>r.u.fila)).size")
    chk('todos los registros del Archivo 1 (93,895) y del Archivo 2 (80,003) disponibles en la consulta',techs==93895 and units==80003,(techs,units))
    chk('equipos sin unidad como resultados independientes',alone>0 and pg.evaluate("__all.filter(r=>r.t&&!r.u).every(r=>r.u===null)"),alone)
    pg.evaluate("window.__all=null")
    pg.fill('#imeiSearch','S0000024'); pg.wait_for_timeout(600)   # equipo 24: IMEI «0» y TELEFONO «N/A»; 4 unidades lo citan por SERIE
    c=pg.evaluate("[...document.querySelectorAll('#eqResults .eq-res')].map(c=>[c.querySelector('.eq-client').textContent,[...c.querySelectorAll('.eq-f')].map(f=>[f.querySelector('.eq-f-h').textContent,f.querySelector('.eq-f-v').textContent])])")
    chk('equipo con relleno («0»/«N/A») sigue relacionado por SERIE con sus 4 unidades y muestra sus valores originales',len(c)==4 and all(x[0]!='—' and dict(x[1])['SERIE']=='S0000024' and dict(x[1])['IMEI']=='0' and dict(x[1])['TELEFONO']=='N/A' for x in c),c[:1])
    for q,label in (('VT-4','MODELO'),('89521000000000000077','ICCID'),('E-000123','# Económico'),('Cliente 849','Cliente'),('P000077','Placas'),('VIN00000000000555','VIN'),('350000000000013','IMEI')):
        pg.fill('#imeiSearch',q); pg.wait_for_timeout(500)
        chk(f'búsqueda en volumen por {label}',pg.evaluate("_eqViewLen")>0 and pg.evaluate(f"eqViewItems(0).every(r=>[r.t,r.u].some(x=>x&&Object.values(x).join('\\u0001').toLowerCase().indexOf({q.lower()!r})>=0))"),(q,pg.evaluate("imeiStats.textContent")))
    pg.fill('#imeiSearch','GPS'); pg.wait_for_timeout(500)
    chk('búsqueda por Producto en volumen',pg.evaluate("imeiStats.textContent").startswith('80,003 resultados'),pg.evaluate("imeiStats.textContent"))
    pg.fill('#imeiSearch',''); pg.wait_for_timeout(500)
    t0=time.time(); pg.select_option('#eqSortSel','u.placas'); pg.wait_for_timeout(100); ds=time.time()-t0
    first=pg.evaluate("eqViewItems(0,3).map(r=>r.u&&r.u.placas)")
    chk(f'ordenamiento en volumen por Placas ({ds*1000:.0f} ms) con vacíos al final',first==['P000001','P000002','P000003'] and pg.evaluate("eqViewItems(_eqViewLen-1)[0].u")==None,first)
    pg.evaluate("imeiGoPage(3)"); pg.wait_for_timeout(200)
    pi=pg.evaluate("document.querySelector('.imei-page-info').textContent")
    chk('paginación de 20 en volumen',pg.evaluate("document.querySelectorAll('#eqResults .eq-res').length")==20 and 'Resultados 41–60 de' in pi,pi)
    chk('volumen real: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── A. Cantidades iguales y Archivo 2 mayor que Archivo 1 ──
    for key,label in (('igual','cantidades iguales (50,000 y 50,000)'),('mayor2','Archivo 2 mayor que Archivo 1 (30,000 y 60,000)')):
        b,pg,errs,cons=page(p,ADM); open_admin(pg)
        f1,f2,a,c2=SC[key]
        select(pg,'tecnico',f1); select(pg,'unidades',f2); wait_rel(pg)
        ok=slot(pg,'tecnico')[1:]==[fmt(a)+' registros','Válido'] and slot(pg,'unidades')[1:]==[fmt(c2)+' registros','Válido'] and not pg.evaluate("eqPublishBtn.disabled")
        chk(f'{label}: ambos válidos y publicables',ok,(slot(pg,'tecnico'),slot(pg,'unidades'),summary(pg)[-4:]))
        pg.click('#eqPublishBtn'); pg.wait_for_selector('#umConfirmBg.show',timeout=5000); pg.click('#umConfirmYes')
        pg.wait_for_function("!_eqBusy",timeout=600000); pg.wait_for_timeout(500)
        chk(f'{label}: publicados todos los registros',store_counts(pg)==[a,c2,a,c2,1],store_counts(pg))
        b.close()

    # ── B. Valor de más de 500 caracteres ──
    b,pg,errs,cons=page(p,ADM); open_admin(pg)
    select(pg,'unidades',LONG); select(pg,'tecnico',SC['igual'][0]); wait_rel(pg)
    chk('valor de más de 500 caracteres: No válido y publicar deshabilitado',slot(pg,'unidades')[2]=='No válido' and any('1 valores superan 500 caracteres.' in x for x in summary(pg)) and pg.evaluate("eqPublishBtn.disabled"),summary(pg))
    b.close()

    # ── C. Teléfonos compartidos por varias unidades y relaciones múltiples ──
    T=[{'serie':'A-1','imei':'1','telefono':'55 1111 2222'},{'serie':'A-2','imei':'2','telefono':'5599990000'},{'serie':'A-3','imei':'3','telefono':''}]
    U=[{'economico':f'U-{i}','cliente':f'Cliente {i%3}','telefono':'(55) 1111-2222'} for i in range(1,41)]+[{'economico':'U-X','cliente':'Otro','dispositivo_rastreo':'A-2','telefono':'5599990000'}]
    b,pg,errs,cons=page(p,USR,equipos={'tech':T,'units':U,'techFile':'t.xlsx','unitsFile':'u.xlsx'}); open_mod(pg)
    pg.fill('#imeiSearch','A-1'); pg.wait_for_timeout(500)
    cl=pg.evaluate("eqViewItems(0).map(r=>r.u&&r.u.economico)")
    chk('teléfono compartido por 40 unidades: el equipo aparece con cada una por separado',len(cl)==40 and len(set(cl))==40,len(cl))
    pg.fill('#imeiSearch','U-X'); pg.wait_for_timeout(500)
    chk('relación por dos identificadores (SERIE y Teléfono) con la misma unidad: una sola vez',pg.evaluate("_eqViewLen")==1)
    pg.fill('#imeiSearch','A-3'); pg.wait_for_timeout(500)
    chk('equipo sin unidad consultable con «—» en los campos del Archivo 2',pg.evaluate("_eqViewLen")==1 and pg.evaluate("document.querySelector('.eq-client').textContent")=='—')
    b.close()

    # ── Valores de relleno según el campo (sin exclusión global) ──
    T=[{'serie':'F-1','imei':'0','telefono':'N/A'},{'serie':'0','imei':'IM-2'},{'serie':'N/A','imei':'IM-3'},{'serie':'F-4','imei':'IM-4','telefono':' n/a '}]
    U=[{'economico':'R-1','cliente':'Relleno IMEI','imei_camara':'0'},{'economico':'R-2','cliente':'Relleno Tel','telefono':'N/A'},
       {'economico':'R-3','cliente':'Serie cero','dispositivo_rastreo':'0'},{'economico':'R-4','cliente':'Serie N/A','serie_satelital':'n/a'},
       {'economico':'R-5','cliente':'Tel relleno minúsculas','telefono':'(n/a)'}]
    b,pg,errs,cons=page(p,USR,equipos={'tech':T,'units':U,'techFile':'t.xlsx','unitsFile':'u.xlsx'}); open_mod(pg)
    rel=pg.evaluate("eqViewItems(0).map(r=>[r.t&&r.t.serie,r.u&&r.u.economico])")
    def partners(sr): return sorted(u for t,u in rel if t==sr)
    chk('«0» en IMEI e IMEI Cámara no relaciona (el equipo F-1 y la unidad R-1 quedan sin relación)',partners('F-1')==[None] and [None,'R-1'] in rel,rel)
    chk('«N/A» en TELEFONO y Teléfono no relaciona, también con otras mayúsculas o separadores',partners('F-4')==[None] and [None,'R-2'] in rel and [None,'R-5'] in rel,rel)
    chk('«0» en SERIE sí relaciona con «0» en Dispositivo de rastreo principal (el relleno depende del campo)',partners('0')==['R-3'],rel)
    chk('«N/A» en SERIE sí relaciona con Número de serie satelital',partners('N/A')==['R-4'],rel)
    pg.fill('#imeiSearch','F-1'); pg.wait_for_timeout(500)
    v=pg.evaluate("[...document.querySelectorAll('#eqResults .eq-f')].map(f=>[f.querySelector('.eq-f-h').textContent,f.querySelector('.eq-f-v').textContent])")
    chk('los valores de relleno se muestran tal como vienen en el Excel',dict(v)['IMEI']=='0' and dict(v)['TELEFONO']=='N/A',v)
    b.close()

    # ── Identificador legítimo con más de 50,000 combinaciones (1,300 equipos × 40 unidades) ──
    T=[{'serie':'LOTE-1300','imei':f'IM-{i:05d}','modelo':'VT-L'} for i in range(1,1301)]+[{'serie':'OTRO-1','imei':'IM-OTRO'}]
    U=[{'economico':f'L-{j:02d}','cliente':f'Cliente Lote {j%4}','dispositivo_rastreo':'lote-1300 '} for j in range(1,41)]
    b,pg,errs,cons=page(p,USR,equipos={'tech':T,'units':U,'techFile':'t.xlsx','unitsFile':'u.xlsx'}); open_mod(pg)
    chk('las 52,000 relaciones legítimas se conservan (+1 equipo sin unidad)',pg.evaluate("eqTotalResults()")==52001 and pg.evaluate("imeiStats.textContent")=='52,001 resultados',pg.evaluate("imeiStats.textContent"))
    pg.fill('#imeiSearch','L-07'); pg.wait_for_timeout(600)
    chk('cada unidad aparece con sus 1,300 equipos, una vez por par',pg.evaluate("_eqViewLen")==1300 and pg.evaluate("new Set(eqViewItems(0).map(r=>r.t.imei)).size")==1300)
    pg.fill('#imeiSearch','IM-00777'); pg.wait_for_timeout(600)
    chk('cada equipo aparece con sus 40 unidades y clientes',pg.evaluate("_eqViewLen")==40 and pg.evaluate("new Set(eqViewItems(0).map(r=>r.u.economico)).size")==40)
    b.close()

    # ── Más de dos millones de relaciones legítimas: publicación y consulta completas ──
    BT=[[f'SB-{i:05d}','IM-COMPARTIDO',f'MD-{i%5}','',f'ICC-{i:05d}'] for i in range(1,2001)]
    BU=[[f'EC-{j:05d}',f'Cliente Masivo {j%11}','','GPS',f'PL-{j:05d}',f'VINM{j:013d}','','','IM-COMPARTIDO'] for j in range(1,1101)]
    F1M=save('vol_t_2000_comp.xlsx',TECH_H,BT); F2M=save('vol_u_1100_comp.xlsx',UNIT_H,BU)
    b,pg,errs,cons=page(p,ADM); open_admin(pg); lag_probe(pg)
    select(pg,'tecnico',F1M); select(pg,'unidades',F2M); wait_rel(pg)
    sm=summary(pg)
    chk('2,200,000 relaciones potenciales: resumen completo y publicar habilitado (sin rechazo por cantidad)',any(x=='Coincidencias encontradas: 2,200,000.' for x in sm) and not [c for c,_ in li(pg) if c=='err'] and not pg.evaluate("eqPublishBtn.disabled"),sm)
    pg.click('#eqPublishBtn'); pg.wait_for_selector('#umConfirmBg.show',timeout=5000); pg.click('#umConfirmYes')
    pg.wait_for_function("!_eqBusy",timeout=600000); pg.wait_for_timeout(500)
    chk('publicación de ambos archivos (2,000 + 1,100) con 2.2 millones de relaciones',store_counts(pg)==[2000,1100,2000,1100,1],store_counts(pg))
    chk('validación y análisis sin bloquear la interfaz (< 1,000 ms)',pg.evaluate("Math.round(__lag)")<1000,pg.evaluate("Math.round(__lag)"))
    b.close()
    TS=[dict(zip(['serie','imei','modelo','telefono','iccid'],r)) for r in BT]
    US=[dict(zip(['economico','cliente','dispositivo_rastreo','producto','placas','vin','telefono','serie_satelital','imei_camara'],r)) for r in BU]
    b,pg,errs,cons=page(p,USR,equipos={'tech':TS,'units':US,'techFile':'vol_t_2000_comp.xlsx','unitsFile':'vol_u_1100_comp.xlsx'})
    to_menu(pg); lag_probe(pg); t0=time.time(); open_mod(pg); dt=time.time()-t0
    chk(f'consulta como Usuario: 2,200,000 resultados disponibles en {dt:.1f} s sin bloquear (< 1,000 ms)',pg.evaluate("eqTotalResults()")==2200000 and pg.evaluate("imeiStats.textContent")=='2,200,000 resultados' and pg.evaluate("Math.round(__lag)")<1000,(pg.evaluate("imeiStats.textContent"),pg.evaluate("Math.round(__lag)")))
    pg.evaluate("imeiGoPage(110000)"); pg.wait_for_timeout(300)
    pi=pg.evaluate("document.querySelector('.imei-page-info').textContent")
    last=pg.evaluate("[...document.querySelectorAll('#eqResults .eq-res-n')].map(e=>e.textContent)")
    chk('paginación hasta la última página (110,000): resultados 2,199,981–2,200,000',pi.startswith('Pág. 110,000 / 110,000') or pi.startswith('Pág. 110000 / 110000'),pi)
    chk('última página con 20 tarjetas numeradas hasta 2,200,000',len(last)==20 and last[-1]=='Resultado 2,200,000',last[-2:])
    t0=time.time(); pg.fill('#imeiSearch','EC-00777'); pg.wait_for_function("imeiStats.textContent.startsWith('2,000 resultados de 2,200,000')",timeout=20000); ds=time.time()-t0
    chk(f'búsqueda por # Económico sobre 2.2 millones: sus 2,000 equipos ({ds*1000:.0f} ms con la espera de escritura)',pg.evaluate("new Set(eqViewItems(0).map(r=>r.t.serie)).size")==2000 and pg.evaluate("eqViewItems(0).every(r=>r.u.economico==='EC-00777')"))
    pg.fill('#imeiSearch','SB-01999'); pg.wait_for_function("imeiStats.textContent.startsWith('1,100 resultados')",timeout=20000)
    chk('búsqueda por SERIE: el equipo con sus 1,100 unidades',pg.evaluate("new Set(eqViewItems(0).map(r=>r.u.economico)).size")==1100)
    for q,exp in (('ICC-00005',1100),('MD-3',400*1100),('Cliente Masivo 10',100*2000),('PL-00001',2000),('VINM0000000001100',2000)):
        pg.fill('#imeiSearch',q); pg.wait_for_timeout(700)
        chk(f'búsqueda «{q}» sobre 2.2 millones: {exp:,} resultados',pg.evaluate("_eqViewLen")==exp,(q,pg.evaluate("_eqViewLen")))
    pg.fill('#imeiSearch',''); pg.wait_for_timeout(700)
    t0=time.time(); pg.select_option('#eqSortSel','u.economico'); pg.wait_for_timeout(50); pg.click('#eqSortDirBtn'); pg.wait_for_timeout(50); ds=time.time()-t0
    first=pg.evaluate("eqViewItems(0,2).map(r=>[r.u.economico,r.t.serie])")
    chk(f'ordenamiento por # Económico descendente sobre 2.2 millones ({ds*1000:.0f} ms), empates en el orden original',first==[['EC-01100','SB-00001'],['EC-01100','SB-00002']],first)
    pg.evaluate("imeiGoPage(110000)"); pg.wait_for_timeout(300)
    chk('última página tras ordenar: sin pérdida de resultados',pg.evaluate("eqViewItems(_eqViewLen-1)[0].u.economico")=='EC-00001' and pg.evaluate("_eqViewLen")==2200000)
    chk('interfaz con respuesta durante la consulta, búsqueda y orden (< 1,000 ms)',pg.evaluate("Math.round(__lag)")<1000,pg.evaluate("Math.round(__lag)"))
    chk('2.2 millones: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── E. Sin Web Worker: el procesamiento funciona en el hilo principal ──
    b,pg,errs,cons=page(p,ADM); pg.add_init_script("window.__EQ_NO_WORKER=true"); pg.reload(); pg.wait_for_function("authState.ready",timeout=15000)
    open_admin(pg)
    select(pg,'tecnico',SC['mayor2'][0]); select(pg,'unidades',SC['mayor2'][1]); wait_rel(pg)
    chk('sin Web Worker (alternativa en el hilo principal): validación y relaciones completas',slot(pg,'tecnico')[2]=='Válido' and slot(pg,'unidades')[2]=='Válido' and not pg.evaluate("eqPublishBtn.disabled") and pg.evaluate("_eqWorker")==None,summary(pg)[-3:])
    b.close()

ok=sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res)-ok}  SKIP: 0  (total ejecutadas: {len(res)})")
sys.exit(0 if ok==len(res) else 1)
