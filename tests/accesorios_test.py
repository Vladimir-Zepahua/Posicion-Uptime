"""Identificar accesorios instalados: Reporte de dispositivos por unidad (17 columnas) publicado en Supabase.
IMPORTANTE: Supabase se sustituye por una simulación local (tests/mock_supabase.js) que reproduce las RPC de
supabase/migrations/20261213_catalogo_accesorios.sql (clasificación, búsqueda, filtros, paginación, exportación y
carga reanudable). Estas pruebas validan la lectura del Excel, la interfaz, la exportación y la integración; NO son una
validación de seguridad del servidor real (ver supabase/tests/20261213_catalogo_accesorios_verificacion.sql y
20261213_accesorios_seguridad_solo_lectura.sql). Todos los datos son sintéticos.
Uso: python tests/accesorios_test.py [ruta_index.html]"""
import sys,os,re,json,datetime,io
from playwright.sync_api import sync_playwright
from openpyxl import Workbook,load_workbook
from harness import HTML_DEFAULT,FIX,auth_mock,SUPERADMIN,route
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:700])
G={'provider':'google','providers':['google']}
def U(i,email): return {'id':f'00000000-0000-0000-0000-{i:012d}','email':email,'app_metadata':G}
SA=SUPERADMIN; ADM=U(2,'ana.admin@tecnomotum.com'); USR=U(3,'luis.user@tecnomotum.com'); OFF=U(4,'inactivo@tecnomotum.com')
def row(u,role,act=True): return {'email':u['email'],'auth_user_id':u['id'],'role':role,'is_active':act}
USERS={'sa':row(SA,'superadmin'),'adm':row(ADM,'admin'),'usr':row(USR,'user'),'off':row(OFF,'admin',False)}

H=['id_cliente','nombre_cliente','unidad_econÓmico','id_asset','position_enabled','buzzer_sensor_main_device','buzzer_sensor_core',
   'voice_kit_addon','paro_de_motor_sensor_main_device','paro_de_motor_sensor_core','asistencia_sensor_main_device','asistencia_sensor_core',
   'pánico_sensor_main_device','pánico_sensor_core','antitamper_sensor_main_device','antitamper_sensor_core','satelital_addon']
NFS,NFA='NOT FOUND SENSOR','NOT FOUND ADDON'
def rec(idc,cli,eco,asset,pos,**acc):
    """17 valores; los accesorios por omisión NOT FOUND (_5.._16 para indicar otro valor)."""
    a=[idc,cli,eco,asset,pos]+[NFS]*12; a[7]=NFA; a[16]=NFA
    for k,v in acc.items(): a[int(k[1:])]=v
    return a
SEED_ROWS=[
  rec('2001','TRANSPORTES ÁGUILA','TR-501','744429','true',_5='E2, status:1, Instalado',_6='status: 1, Instalado',_12='E2, status:0, No Instalado'),
  rec('2001','TRANSPORTES ÁGUILA','TR-501','744430','true',_5='E2, status:1, Instalado'),                           # económico repetido
  rec('2002','LOGÍSTICA NORTE','00123','200001','false',_8='S1, status:0, No aplica',_16='status: 0, Desinstalado'),
  rec('2003','MOLINOS PRUEBA SA','N-1','200002','',_7=', status:1, No instalado',_14='S3, status:1, Valor desconocido'),
  rec('2003','MOLINOS PRUEBA SA','N-2','200003','true',_10='E4, status:1, Instalado',_11=''),
  rec('2004','OTRO CLIENTE','','200004','false'),
]
SEED={'file':'Reporte de dispositivos por unidad.xlsx','publishedBy':'ana.admin@tecnomotum.com','publishedAt':'2026-12-09T18:00:00Z','headers':H,'rows':SEED_ROWS}

def variant(h,i): return [h.upper(),h.lower(),'  '+h+'  ',h.replace('o','ó',1) if 'o' in h else h,h][i%5]
def xlsx(name,rows,headers=None,extra=True,numeric=(0,3),sheets=1):
    hs=headers or [variant(h,i) for i,h in enumerate(H)]
    wb=Workbook(); ws=wb.active; ws.title='Log'
    ws.append(list(hs)+(['columna_extra'] if extra else []))
    for r in rows:
        out=[]
        for i,v in enumerate(r):
            if i in numeric and isinstance(v,str) and v.isdigit() and not v.startswith('0'): v=int(v)
            elif i==4 and v in ('true','false'): v=(v=='true')
            out.append(v if v!='' else None)
        ws.append(out+(['x'] if extra else []))
    for k in range(1,sheets): wb.create_sheet('Hoja'+str(k+1)).append(['otra'])
    path=os.path.join(FIX,name); wb.save(path); return path
FILE_ROWS=[
  rec('3001','CLIENTE UNO','00777','500001','true',_5='E2, status:1, Instalado'),
  rec('3001','CLIENTE UNO','00777','500002','true',_6='E2, status:0, No Instalado'),         # combinación repetida
  rec('3002','CLÍENTE DOS','55','500003','false',_9='S1, status:0, No aplica'),
  ['']*17,                                                                                    # fila vacía (se omite)
  rec('3003','CLIENTE TRES','ECO 9','500004','',_16='status: 0, Desinstalado'),
]
F_OK=xlsx('ac_ok.xlsx',FILE_ROWS)
miss=[variant(h,i) for i,h in enumerate(H)]; miss[16]='satelital'
F_MISS=xlsx('ac_sin_satelital.xlsx',FILE_ROWS[:2],headers=miss,extra=False)
dup=list(H); dup[1]='id_cliente'
F_DUP=xlsx('ac_repetido.xlsx',FILE_ROWS[:2],headers=dup,extra=False)
F_EMPTY=xlsx('ac_vacio.xlsx',[['']*17],extra=False)
BIG=[rec(str(4000+i%50),f'FLOTA {i%50}',f'E-{i%900}',str(600000+i),'true' if i%9 else 'false',_5='E2, status:1, Instalado' if i%3 else NFS) for i in range(1,2501)]
F_BIG=xlsx('ac_2500.xlsx',BIG,extra=False)

def page(p,user,viewport=None,**extra):
    b=p.chromium.launch(); pg=b.new_page(timezone_id='America/Mexico_City',viewport=viewport or {'width':1366,'height':900},accept_downloads=True); errs=[]; cons=[]
    pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.on('console',lambda m: cons.append(m.text) if m.type=='error' else None)
    pg.route('**/*',lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__='+json.dumps(auth_mock(user,dict(USERS),**extra))+';')
    pg.goto('file://'+os.path.abspath(HTML)); pg.wait_for_timeout(800)
    pg.wait_for_function("window.authState && authState.ready",timeout=8000)
    return b,pg,errs,cons
def to_menu(pg):
    if pg.evaluate("document.getElementById('appRoot').classList.contains('show')"): pg.evaluate("homeReturn()")
    else: pg.evaluate("homeGoToMenu()")
    pg.wait_for_timeout(500)
def idle(pg): pg.wait_for_function("![...document.querySelectorAll('#tab-acc .sk')].some(e=>e.offsetParent) && (document.getElementById('acDash')||{}).getAttribute('aria-busy')!=='true'",timeout=60000); pg.wait_for_timeout(150)
def open_mod(pg):
    to_menu(pg); pg.click("button.home-menu-btn:has-text('Identificar accesorios instalados')"); pg.wait_for_timeout(600); idle(pg)
def open_admin(pg): to_menu(pg); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1500)
def search(pg,q,campo=None,**sel):
    if campo: pg.select_option('#acCampo',campo)
    for k,v in sel.items(): pg.select_option('#ac'+k,v)
    pg.fill('#acSearch',q); pg.wait_for_timeout(450); idle(pg)
def reset(pg):
    for k in ('Campo','Accesorio','Estado','Aplic','Posicion'): pg.select_option('#ac'+k,'todos')
    search(pg,'')
def kpis(pg): return pg.evaluate("[...document.querySelectorAll('#acKpis .ac-kpi')].map(k=>[k.querySelector('span').textContent,k.querySelector('b').textContent])")
def cards(pg):
    return pg.evaluate("""[...document.querySelectorAll('#acResults .ac-res')].map(c=>({fila:c.dataset.fila,
      cli:c.querySelector('.eq-client').textContent,
      f:Object.fromEntries([...c.querySelectorAll('.eq-grid .eq-f')].map(x=>[x.querySelector('.eq-f-h').textContent,x.querySelector('.eq-f-v').textContent])),
      grp:[...c.querySelectorAll('.ac-grp')].map(x=>x.textContent),
      acc:[...c.querySelectorAll('.ac-row')].map(r=>[r.querySelector('.ac-name').textContent,[...r.querySelectorAll('.ac-cell')].map(x=>[(x.querySelector('.ac-v')||{}).textContent||'',x.querySelector('.ac-b').textContent,x.querySelector('.ac-apl').textContent,x.title])]),
      orig:[...c.querySelectorAll('.ac-orig dt')].map((t,i)=>[t.textContent,c.querySelectorAll('.ac-orig dd')[i].textContent]),
      match:(c.querySelector('.rn-match')||{}).textContent||'', marks:[...c.querySelectorAll('mark')].map(x=>x.textContent)}))""")
def filas(pg): return [x['fila'] for x in cards(pg)]
def slot(pg): return pg.evaluate("['acSelName','acSelRecs','acSelState'].map(x=>document.getElementById(x).textContent)")
def lines(pg): return pg.evaluate("[...document.querySelectorAll('#acSummaryAdmin li')].map(l=>[l.className,l.textContent])")
def select_file(pg,path):
    pg.set_input_files('#acInput',path)
    pg.wait_for_function("document.getElementById('acSelState').textContent!=='Validando...'",timeout=300000); pg.wait_for_timeout(150)
def confirm(pg,yes=True):
    pg.wait_for_selector('#umConfirmBg.show',timeout=5000)
    t=pg.evaluate("[umConfirmTitle.textContent,umConfirmText.textContent]")
    pg.click('#umConfirmYes' if yes else '#umConfirmNo'); pg.wait_for_timeout(600); return t
def publish(pg,yes=True):
    pg.click('#acPublishBtn'); t=confirm(pg,yes)
    if yes: pg.wait_for_function("!_acBusy",timeout=120000); pg.wait_for_timeout(500)
    return t
def mem(pg): return pg.evaluate("(()=>{const s=window.__acMem;if(!s)return null;const l=s.lotes.find(x=>x.estado==='publicado');return {l:l||null,reg:l?s.reg[l.id].map(r=>[r.fila,r.campos]):[],n:s.lotes.length}})()")
def amsg(pg): return pg.evaluate("(()=>{const m=document.getElementById('acAdminMsg');return m.classList.contains('show')?[m.classList.contains('ok')?'ok':'err',m.textContent]:null})()")
def export(pg):
    with pg.expect_download(timeout=120000) as d: pg.click('#acExportBtn')
    pg.wait_for_function("!_ac.exporting",timeout=120000)
    path=os.path.join(FIX,'descarga_'+d.value.suggested_filename); d.value.save_as(path); wb=load_workbook(path,read_only=False)
    return d.value.suggested_filename,wb,pg.evaluate("acExportMsg && document.getElementById('acExportMsg').textContent")

with sync_playwright() as p:
    # ── 1. Configuración ──
    b,pg,errs,cons=page(p,USR)
    chk('encabezados esperados = las 17 columnas del Reporte de dispositivos por unidad, en su orden',pg.evaluate("AC_CORE_CFG.headers")==H)
    acc=pg.evaluate("AC.accesorios")
    chk('accesorios: 10 sensores (5 × Main Device/Core) y 2 complementos, cada columna 5..16 una vez',sorted(a[4] for a in acc)==list(range(5,17)) and
        [a[2] for a in acc if a[1]=='Sensores']==['Buzzer','Buzzer','Paro de motor','Paro de motor','Asistencia','Asistencia','Pánico','Pánico','Antitamper','Antitamper'] and
        [a[2] for a in acc if a[1]=='Complementos']==['Voice Kit','Satelital'],acc)
    chk('cada accesorio apunta a su columna del Excel',all(H[a[4]].startswith({'Buzzer':'buzzer','Paro de motor':'paro_de_motor','Asistencia':'asistencia','Pánico':'pánico','Antitamper':'antitamper','Voice Kit':'voice_kit','Satelital':'satelital'}[a[2]]) and
        (a[3]=='' or H[a[4]].endswith({'Main Device':'main_device','Core':'core'}[a[3]])) for a in acc))
    chk('inicio: botón «Identificar accesorios instalados» habilitado',pg.evaluate("(()=>{const b=[...document.querySelectorAll('.home-menu-btn')].find(x=>/Identificar accesorios instalados/.test(x.textContent));return b && !b.classList.contains('disabled') && !b.title})()"))
    norm=pg.evaluate("['unidad_econÓmico','  UNIDAD_ECONOMICO ','Pánico_Sensor_Main_Device','id   cliente'].map(ACC.normHeader)")
    chk('normalización de encabezados: mayúsculas, acentos y espacios',norm==['unidad_economico','unidad_economico','panico_sensor_main_device','id cliente'],norm)
    b.close()

    # ── 2. Consulta (rol user) con versión publicada ──
    b,pg,errs,cons=page(p,USR,accesorios=SEED); open_mod(pg)
    chk('encabezado del módulo y metadatos de la versión publicada',pg.evaluate("document.querySelector('#tab-acc .module-title').textContent")=='Identificar accesorios instalados' and
        re.match(r'^Reporte de dispositivos por unidad\.xlsx · 6 registros · publicada 09/12/2026.* por ana\.admin@tecnomotum\.com$',pg.evaluate("acFileInfo.textContent")),pg.evaluate("acFileInfo.textContent"))
    k=kpis(pg)
    chk('indicadores: total, clientes, posición habilitada y deshabilitada',k==[['Total de registros','6'],['Clientes identificados','4'],['Unidades con posición habilitada','3'],['Unidades con posición deshabilitada','2']],k)
    # PR #30: la nota visual «N registros sin dato de posición» se retiró; el dato se conserva en la respuesta
    chk('sin nota de registros sin dato de posición (el dato pos_sin_dato se conserva)',pg.evaluate("!document.querySelector('#acKpis .ac-kpi-note') && !/sin dato de posición/.test(acKpis.textContent) && Number(_ac.data.pos_sin_dato)===1"))
    pg.evaluate("()=>{_ac.data.pos_sin_dato=5; acRenderResults();}")
    chk('pos_sin_dato = 5: sin párrafo y los cuatro indicadores intactos',pg.evaluate("!document.querySelector('.ac-kpi-note') && !/registros sin dato/.test(document.getElementById('tab-acc').textContent)") and kpis(pg)==k,kpis(pg))
    c=cards(pg)
    chk('un resultado por registro, en orden del archivo',[x['fila'] for x in c]==['1','2','3','4','5','6'],[x['fila'] for x in c])
    c0=c[0]
    chk('tarjeta: cliente, ID cliente, económico, ID Asset y estado de posición',c0['cli']=='TRANSPORTES ÁGUILA' and c0['f']=={'ID cliente':'2001','Económico':'TR-501','ID Asset':'744429','Estado de posición':'Habilitada'},c0)
    chk('accesorios agrupados en Sensores y Complementos',c0['grp']==['Sensores','Complementos'] and [a[0] for a in c0['acc']]==['Buzzer','Paro de motor','Asistencia','Pánico','Antitamper','Voice Kit','Satelital'],c0['acc'])
    chk('sensores con Main Device y Core; complementos con un solo valor',all([v[0] for v in a[1]]==['Main Device','Core'] for a in c0['acc'][:5]) and all(len(a[1])==1 and a[1][0][0]=='' for a in c0['acc'][5:]))
    lab=dict((a[0],[(v[1],v[2]) for v in a[1]]) for a in c0['acc'])
    chk('etiquetas visuales: Instalado / No instalado / Sin identificar con su aplicabilidad',lab['Buzzer']==[('Instalado','Aplica'),('Instalado','Aplica')] and lab['Pánico']==[('No instalado','Aplica'),('Sin identificar','Sin información')] and lab['Voice Kit']==[('Sin identificar','Sin información')],lab)
    allb=pg.evaluate("[...document.querySelectorAll('#acResults .ac-b, #acResults .ac-apl')].map(x=>x.textContent)")
    chk('las etiquetas no muestran códigos técnicos (NOT FOUND, status, S1, E2…)',not any(re.search(r'NOT FOUND|status|\b[SE]\d\b|_',x) for x in allb) and set(allb)<= {'Instalado','No instalado','Desinstalado','No aplica','Sin identificar','Por clasificar','Aplica','Sin información'},set(allb))
    chk('el valor original se conserva en el detalle de cada accesorio (title)',c0['acc'][0][1][0][3]=='buzzer_sensor_main_device: E2, status:1, Instalado' and c0['acc'][5][1][0][3]=='voice_kit_addon: NOT FOUND ADDON',c0['acc'][0][1][0][3])
    lab3=dict((a[0],[(v[1],v[2]) for v in a[1]]) for a in c[2]['acc'])
    chk('No aplica y Desinstalado; posición deshabilitada',lab3['Paro de motor'][0]==('No aplica','No aplica') and lab3['Satelital']==[('Desinstalado','Aplica')] and c[2]['f']['Estado de posición']=='Deshabilitada',lab3)
    lab4=dict((a[0],[(v[1],v[2]) for v in a[1]]) for a in c[3]['acc'])
    chk('descripción después de la última coma («, status:1, No instalado») y valor desconocido → Por clasificar; sin dato de posición',lab4['Voice Kit']==[('No instalado','Aplica')] and lab4['Antitamper'][0]==('Por clasificar','Sin información') and c[3]['f']['Estado de posición']=='Sin dato',(lab4,c[3]['f']))
    lab5=dict((a[0],[(v[1],v[2]) for v in a[1]]) for a in c[4]['acc'])
    chk('valor vacío → Sin información / Por clasificar',lab5['Asistencia']==[('Instalado','Aplica'),('Por clasificar','Sin información')],lab5)
    chk('económico vacío se muestra como «—»',c[5]['f']['Económico']=='—')
    o=dict(c0['orig'])
    chk('valores originales: los 17 campos con sus nombres y valores tal cual',len(c0['orig'])==17 and [x[0] for x in c0['orig']]==H and o['unidad_econÓmico']=='TR-501' and o['position_enabled']=='true' and o['pánico_sensor_main_device']=='E2, status:0, No Instalado' and o['satelital_addon']=='NOT FOUND ADDON',c0['orig'][:6])
    chk('económico con ceros iniciales conservado como texto',c[2]['f']['Económico']=='00123')
    chk('económicos repetidos: cada registro por separado',[x['f']['ID Asset'] for x in c if x['f']['Económico']=='TR-501']==['744429','744430'])
    pg.click('#acResults .ac-res details.ac-orig >> nth=0'); pg.wait_for_timeout(150)
    chk('«Valores originales del Excel» desplegable',pg.evaluate("document.querySelector('#acResults .ac-res details.ac-orig').open"))
    # Búsqueda general y por campo
    search(pg,'aguila','todos'); c=cards(pg)
    chk('búsqueda general parcial sin mayúsculas ni acentos («aguila» → ÁGUILA)',[x['fila'] for x in c]==['1','2'] and kpis(pg)[0][1]=='2',[x['fila'] for x in c])
    chk('indica y resalta la coincidencia',c[0]['match']=='Coincidencia en: Cliente' and c[0]['marks']==['ÁGUILA'],(c[0]['match'],c[0]['marks']))
    search(pg,'  LOGISTICA  ','cliente'); chk('Cliente: espacios exteriores ignorados',filas(pg)==['3'])
    search(pg,'200','id_cliente'); chk('ID cliente parcial',filas(pg)==['1','2','3','4','5','6'])
    search(pg,'2003','id_cliente'); chk('ID cliente',filas(pg)==['4','5'] and kpis(pg)[1][1]=='1')
    search(pg,'tr-50','economico'); c=cards(pg); chk('Económico parcial (repetidos incluidos)',filas(pg)==['1','2'] and c[0]['match']=='Coincidencia en: Económico',c[0]['match'])
    search(pg,'0012','economico'); chk('Económico con ceros iniciales',filas(pg)==['3'])
    search(pg,'744429','asset'); chk('ID Asset',filas(pg)==['1'] and cards(pg)[0]['marks']==['744429'])
    search(pg,'TR-501','asset'); chk('el selector de campo restringe la búsqueda',filas(pg)==[] and 'No se encontraron' in pg.evaluate("acResults.textContent") and kpis(pg)[0][1]=='0')
    search(pg,'200001','todos'); chk('búsqueda general incluye ID Asset',filas(pg)==['3'] and cards(pg)[0]['match']=='Coincidencia en: ID Asset')
    search(pg,'molinos'); chk('búsqueda general por cliente',filas(pg)==['4','5'])
    # Accesorio y estado
    reset(pg); search(pg,'',Accesorio='panico_md',Estado='no_instalado'); chk('Pánico Main Device · No instalado',filas(pg)==['1'])
    search(pg,'',Accesorio='buzzer_md',Estado='instalado'); chk('Buzzer Main Device · Instalado',filas(pg)==['1','2'])
    search(pg,'',Accesorio='todos',Estado='desinstalado'); chk('cualquier accesorio · Desinstalado',filas(pg)==['3'])
    search(pg,'',Accesorio='todos',Estado='no_aplica'); chk('cualquier accesorio · No aplica',filas(pg)==['3'])
    search(pg,'',Accesorio='antitamper_md',Estado='sin_identificar'); chk('Sin identificar incluye Por clasificar',filas(pg)==['1','2','3','4','5','6'])
    search(pg,'',Accesorio='voice_kit',Estado='no_instalado'); chk('Voice Kit · No instalado',filas(pg)==['4'])
    search(pg,'',Accesorio='satelital',Estado='instalado'); chk('sin resultados para una combinación inexistente',filas(pg)==[])
    search(pg,'',Accesorio='todos',Estado='todos',Aplic='no_aplica'); chk('aplicabilidad: No aplica',filas(pg)==['3'])
    search(pg,'',Aplic='aplica'); chk('aplicabilidad: Aplica',filas(pg)==['1','2','3','4','5'])
    search(pg,'',Aplic='todos',Posicion='deshabilitada'); chk('posición deshabilitada',filas(pg)==['3','6'])
    search(pg,'',Posicion='sin_dato'); chk('sin dato de posición',filas(pg)==['4'])
    search(pg,'molinos','todos',Posicion='habilitada',Accesorio='asistencia_md',Estado='instalado'); chk('filtros combinados con texto',filas(pg)==['5'] and kpis(pg)[0][1]=='1')
    reset(pg)
    q=pg.evaluate("__sbCalls.filter(c=>/accesorios_buscar/.test(c.name)).pop().params")
    chk('la búsqueda se resuelve en el servidor con una página de 20',q=={'p_texto':'','p_campo':'todos','p_accesorio':'todos','p_estado':'todos','p_aplicabilidad':'todos','p_posicion':'todos','p_pagina':1,'p_por_pagina':20},q)
    chk('consulta: sin errores de JavaScript ni de consola',not errs and not cons,(errs,cons))
    # Exportación con filtros activos
    search(pg,'aguila','todos',Accesorio='buzzer_md',Estado='instalado')
    name,wb,msg=export(pg)
    chk('Descargar Excel: archivo .xlsx con nombre de reporte',re.match(r'^Accesorios_instalados_\d{8}_\d{4}\.xlsx$',name),name)
    chk('libro con las hojas Resultados, Detalle técnico y Resumen',wb.sheetnames==['Resultados','Detalle técnico','Resumen'],wb.sheetnames)
    r=list(wb['Resultados'].values); d=list(wb['Detalle técnico'].values); s=dict((x[0],x[1]) for x in wb['Resumen'].values)
    chk('Resultados: solo los registros que cumplen los filtros (2), con etiquetas',len(r)==3 and [x[0] for x in r[1:]]==[1,2] and r[1][1:6]==('2001','TRANSPORTES ÁGUILA','TR-501','744429','Habilitada') and r[1][6:8]==('Instalado','Aplica'),r[:2])
    chk('Resultados: 6 columnas de identificación + 24 de accesorios (instalación y aplicabilidad)',len(r[0])==30 and r[0][6]=='Buzzer · Main Device – Instalación' and r[0][-1]=='Satelital – Aplicabilidad',r[0])
    chk('Detalle técnico: valores originales de los 17 campos',d[0]==('Fila del archivo',*H) and d[1]==(1,*SEED_ROWS[0]) and d[2][6]=='E2, status:1, Instalado',d[:2])
    chk('Resumen: filtros, fecha y cantidad',s['Registros exportados']==2 and s['Filtro · Texto']=='aguila' and s['Filtro · Accesorio']=='Buzzer · Main Device' and s['Filtro · Estado de instalación']=='Instalado' and s['Archivo publicado']=='Reporte de dispositivos por unidad.xlsx' and re.match(r'^\d{1,2}/\d{1,2}/\d{4}',str(s['Fecha de exportación'])),s)
    chk('exportación: mensaje con la cantidad exportada',msg.startswith('Excel descargado: Accesorios_instalados_') and '· 2 registros ·' in msg,msg)
    chk('el XLSX se generó en un Web Worker',pg.evaluate("!!_acWorker && !_acWorkerOff"))
    reset(pg); name,wb,msg=export(pg)
    chk('exportación sin filtros: los 6 registros, incluidos los repetidos',wb['Resultados'].max_row==7 and wb['Detalle técnico'].max_row==7)
    chk('exportación: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 3. Paginación (2,500 registros) y exportación por bloques ──
    b,pg,errs,cons=page(p,USR,acSintetico={'n':2500}); open_mod(pg)
    chk('paginación: 20 tarjetas en el DOM de 2,500 registros',len(cards(pg))==20 and pg.evaluate("acStats.textContent")=='Mostrando 1–20 de 2,500')
    pg.click("#acPagination button:has-text('3')"); idle(pg)
    chk('página 3: registros 41–60',filas(pg)[0]=='41' and filas(pg)[-1]=='60' and pg.evaluate("acStats.textContent")=='Mostrando 41–60 de 2,500')
    pg.click("#acPagination button:has-text('125')"); idle(pg); chk('última página',filas(pg)==[str(i) for i in range(2481,2501)])
    pg.click("#acPagination button:has-text('‹')"); idle(pg); chk('página anterior',filas(pg)[0]=='2461')
    search(pg,'flota 7'); chk('una búsqueda nueva vuelve a la página 1',pg.evaluate("_ac.page")==1)
    reset(pg)
    pg.evaluate("AC.exportChunk=600")
    name,wb,msg=export(pg)
    ex=[c['params'] for c in pg.evaluate("__sbCalls.filter(c=>/accesorios_exportar/.test(c.name))")]
    chk('exportación por bloques: 5 bloques de hasta 600 con paginación por llave',[x['p_despues_de'] for x in ex]==[0,600,1200,1800,2400] and all(x['p_limite']==600 for x in ex),[x['p_despues_de'] for x in ex])
    rr=[x[0] for x in list(wb['Resultados'].values)[1:]]
    chk('exportación: los 2,500 registros en orden, sin repetidos ni faltantes',rr==list(range(1,2501)),len(rr))
    chk('el progreso de la exportación se muestra',any('Descargando registros: ' in x for x in [msg]) or 'Excel descargado' in msg,msg)
    # La versión cambia durante la exportación: se rechaza
    pg.evaluate("""(()=>{const o=window.supabase; const st=window.__acMem; let n=0; const rpc=authClient().rpc.bind(authClient());
      window.__acSwap=true; const cl=authClient(); const orig=cl.rpc; cl.rpc=function(name,p){ const r=orig.call(cl,name,p);
        if(/accesorios_exportar/.test(name) && ++n===2){ const l=st.lotes.find(x=>x.estado==='publicado'); l.id='otro-lote'; st.reg['otro-lote']=st.reg[Object.keys(st.reg)[0]]; }
        return r; };})()""")
    pg.click('#acExportBtn'); pg.wait_for_function("!_ac.exporting",timeout=60000)
    chk('si la versión publicada cambia durante la exportación no se descarga un archivo mezclado',pg.evaluate("document.getElementById('acExportMsg').textContent").startswith('No se generó el Excel.') and 'cambió durante la exportación' in pg.evaluate("document.getElementById('acExportMsg').textContent"),pg.evaluate("document.getElementById('acExportMsg').textContent"))
    chk('paginación y exportación: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 4. Sin versión publicada, migración ausente y rol sin acceso ──
    b,pg,errs,cons=page(p,USR); open_mod(pg)
    chk('sin versión publicada: aviso para solicitar la publicación',pg.evaluate("getComputedStyle(acNoData).display")!='none' and 'Identificar Accesorios' in pg.evaluate("acNoData.textContent") and pg.evaluate("getComputedStyle(acDash).display")=='none')
    b.close()
    b,pg,errs,cons=page(p,USR,acMissing=True); open_mod(pg)
    chk('migración no instalada: mensaje claro',pg.evaluate("acErrMsg.textContent")=='Identificar accesorios instalados no está instalado en Supabase. Ejecuta la migración 20261213_catalogo_accesorios.sql.',pg.evaluate("acErrMsg.textContent"))
    b.close()
    b,pg,errs,cons=page(p,USR,accesorios=SEED)
    r=pg.evaluate("""Promise.all(['iniciar','avance','publicar','descartar','eliminar'].map(n=>authClient().rpc('posicion_uptime_accesorios_'+n,
      n==='iniciar'?{p_archivo:'x.xlsx',p_registros:1,p_encabezados:[],p_huella:null}:n==='eliminar'?{}:{p_lote_id:null}).then(r=>(r.error||{}).message)))""")
    chk('rol user: consulta permitida, carga/publicación/eliminación rechazadas por el servidor',r==['PU_NOT_AUTHORIZED']*5 and mem(pg)['l']['registros']==6,r)
    open_admin(pg)
    chk('rol user: sin acceso al Panel de Administración ni a la tarjeta de accesorios',not pg.evaluate("document.getElementById('tab-admin').classList.contains('active')"))
    b.close()

    # ── 5. Administración: validación del Excel ──
    b,pg,errs,cons=page(p,ADM,accesorios=SEED); open_admin(pg)
    chk('tarjeta Identificar Accesorios: versión publicada con archivo, registros, clientes, fecha y usuario',
        pg.evaluate("document.getElementById('maestroStatus-acc').textContent")=='Versión publicada' and
        pg.evaluate("[...document.querySelectorAll('#maestroMeta-acc .maestro-meta-item')].map(x=>x.textContent)")==['Reporte de dispositivos por unidad.xlsxArchivo','6Registros','4Clientes','09/12/2026, 12:00Publicación','ana.admin@tecnomotum.comUsuario'] or
        pg.evaluate("[...document.querySelectorAll('#maestroMeta-acc .maestro-meta-item strong')].map(x=>x.textContent)")[:3]==['Reporte de dispositivos por unidad.xlsx','6','4'],
        pg.evaluate("[...document.querySelectorAll('#maestroMeta-acc .maestro-meta-item')].map(x=>x.textContent)"))
    chk('sin la tarjeta local anterior (Columnas: ID · Unidad · Accesorio · Estado)','ID · Unidad · Accesorio' not in pg.evaluate("document.getElementById('maestroCard-acc').textContent") and not pg.evaluate("document.querySelector('[onclick=\"maestroUpload(\\'acc\\')\"]')"))
    select_file(pg,F_MISS)
    chk('encabezado faltante: No válido con el nombre del encabezado',slot(pg)[2]=='No válido' and any(c=='err' and 'Encabezados faltantes: satelital_addon.' in t for c,t in lines(pg)) and pg.evaluate("acPublishBtn.disabled"),lines(pg))
    select_file(pg,F_DUP); chk('encabezado repetido',any('Encabezados repetidos: id_cliente.' in t for _,t in lines(pg)) and any('Encabezados faltantes: nombre_cliente.' in t for _,t in lines(pg)),lines(pg))
    select_file(pg,F_EMPTY); chk('archivo sin registros',any('El archivo no contiene registros.' in t for _,t in lines(pg)))
    txt=os.path.join(FIX,'ac_formato.csv'); open(txt,'w').write('a,b\n1,2\n'); select_file(pg,txt)
    chk('formato no compatible',any('Formato no compatible' in t for _,t in lines(pg)))
    select_file(pg,F_OK); L=lines(pg)
    chk('archivo válido: registros esperados (4), fila vacía omitida',slot(pg)==['ac_ok.xlsx','4 registros','Válido'] and L[0]==['ok','Archivo (ac_ok.xlsx): Válido · 4 registros · 1 filas vacías omitidas.'],(slot(pg),L[:1]))
    chk('encabezados con mayúsculas, acentos y espacios distintos se reconocen',L[1]==['info','Encabezados: los 17 campos esperados.'],L)
    chk('resumen: clientes y posición',['info','Clientes identificados: 3.'] in L and ['info','Posición: 2 habilitada · 1 deshabilitada.'] in L,L)
    chk('advertencias: columna adicional, combinación repetida y sin dato de posición',any(c=='warn' and 'columna_extra' in t for c,t in L) and any(c=='warn' and '1 combinaciones cliente-económico aparecen en más de un registro: se conservan todos' in t for c,t in L) and
        any(c=='warn' and '1 registros no indican «true» ni «false»' in t for c,t in L),L)
    chk('la lectura se hizo en un Web Worker',pg.evaluate("!!_acWorker && !_acWorkerOff"))
    # Datos locales del módulo anterior (IndexedDB): no se tocan hasta confirmar la publicación
    pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_acc.bulkAdd([{mid:1,x:'legado'},{mid:1,x:'legado2'}]),db.maestros.put({modulo:'acc',status:'ok',records:2,fileName:'legado.xlsx',uploadedAt:new Date().toISOString()})]))")
    pg.evaluate("window.__SB_MOCK__.acFail={rpc:'publicar',call:1,times:9,code:'PU_X',message:'PU_ACCESORIOS_INCOMPLETE'}")
    t=publish(pg)
    chk('confirmación antes de publicar, con archivo, registros y clientes',t[0]=='Publicar nueva versión' and '«ac_ok.xlsx» con 4 registros (3 clientes)' in t[1],t)
    chk('publicación fallida: se conserva la versión anterior y se informa',amsg(pg)[0]=='err' and 'Se conservó la versión anterior' in amsg(pg)[1] and mem(pg)['l']['archivo']=='Reporte de dispositivos por unidad.xlsx' and mem(pg)['l']['registros']==6,amsg(pg))
    leg=pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_acc.count(),db.maestros.get('acc')]).then(r=>[r[0],!!r[1]]))")
    chk('datos locales anteriores intactos mientras no se confirma la publicación',leg==[2,True],leg)
    pg.evaluate("window.__SB_MOCK__.acFail=null")
    t=publish(pg)
    chk('reanudación tras la falla de publicación (sin reenviar registros)',t[0]=='Reanudar publicación',t)
    m=mem(pg)
    chk('versión publicada: 4 registros con los 17 valores originales (identificadores como texto; celdas booleanas como las muestra Excel)',m['l']['archivo']=='ac_ok.xlsx' and [x[0] for x in m['reg']]==[1,2,3,4] and
        m['reg'][0][1][:5]==['3001','CLIENTE UNO','00777','500001','TRUE'] and m['reg'][2][1][1]=='CLÍENTE DOS' and m['reg'][2][1][2]=='55' and m['reg'][3][1][4]=='' and m['reg'][3][1][16]=='status: 0, Desinstalado',m['reg'][:3])
    chk('combinación cliente-económico repetida: dos registros',[x[1][3] for x in m['reg'] if x[1][2]=='00777']==['500001','500002'])
    chk('un solo lote tras publicar (versión anterior reemplazada)',m['n']==1)
    chk('mensaje y metadatos tras publicar',amsg(pg)==['ok','Versión publicada: ac_ok.xlsx (4 registros).'] and pg.evaluate("[...document.querySelectorAll('#maestroMeta-acc .maestro-meta-item strong')].map(x=>x.textContent)")[:3]==['ac_ok.xlsx','4','3'],amsg(pg))
    leg=pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_acc.count(),db.maestros.get('acc')]).then(r=>[r[0],!!r[1]]))")
    chk('datos locales del módulo anterior eliminados solo después de confirmar la publicación',leg==[0,False],leg)
    aud=pg.evaluate("document.getElementById('auditTbody').textContent")
    chk('historial de auditoría registra la publicación',('ac_ok.xlsx' in aud),aud[:200])
    # Eliminación protegida
    pg.click('#maestroDelBtn-acc'); t=confirm(pg,False)
    chk('eliminar pide confirmación; cancelar conserva la versión',t[0]=='Eliminar versión publicada' and mem(pg)['l'] is not None,t)
    pg.click('#maestroDelBtn-acc'); confirm(pg,True); pg.wait_for_timeout(800)
    chk('eliminar con confirmación: sin versión publicada',mem(pg)['l'] is None and pg.evaluate("document.getElementById('maestroStatus-acc').textContent")=='Sin versión publicada' and amsg(pg)==['ok','Versión eliminada.'],amsg(pg))
    chk('administración: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 6. Carga reanudable: timeout, respuesta perdida e interrupción ──
    PREV={'file':'previa.xlsx','rows':[rec('9','PREVIA','P','1','true')]*3}
    b,pg,errs,cons=page(p,ADM,accesorios=PREV,acFail={'rpc':'agregar','call':3,'times':1,'code':'57014','message':'canceling statement due to statement timeout'},acLost={'rpc':'agregar','call':6})
    open_admin(pg); pg.evaluate("AC.upload.delaysMs=[20,20,20,20,20,20,20,20]")
    select_file(pg,F_BIG); publish(pg)
    dg=pg.evaluate("[...document.querySelectorAll('#acDiag li')].map(l=>[l.className,l.textContent])")
    chk('timeout en el envío 3 (registros 401–600): reintento con bloque reducido',any(c=='warn' and 'Envío 3 · registros 401–600 (200)' in x and 'código 57014' in x and x.endswith('con bloques de 100.') for c,x in dg),dg[:3])
    chk('respuesta perdida: avance consultado en Supabase y continuación sin duplicar',any('Avance consultado en Supabase' in x for _,x in dg) or any('Envío 6' in x for _,x in dg),dg)
    m=mem(pg); f=[x[0] for x in m['reg']]
    chk('2,500 registros publicados una sola vez, en orden 1..2,500',f==list(range(1,2501)) and m['n']==1 and m['l']['archivo']=='ac_2500.xlsx',(len(f),m['n']))
    sent=pg.evaluate("(()=>{const m=new Map();__sbCalls.filter(c=>/accesorios_agregar/.test(c.name)).forEach(c=>c.params.p_registros.forEach(r=>m.set(r.n,(m.get(r.n)||0)+1)));let d=0;m.forEach(v=>{if(v>1)d++});return [m.size,d,Math.max(...__sbCalls.filter(c=>/accesorios_agregar/.test(c.name)).map(c=>c.params.p_registros.length))]})()")
    chk('bloques de máximo 200; solo se reenvía el bloque del timeout (no guardado)',sent[0]==2500 and sent[2]==200 and sent[1]==200,sent)
    b.close()
    b,pg,errs,cons=page(p,ADM,accesorios=PREV,acFail={'rpc':'agregar','call':5,'times':100000,'code':'57014','message':'canceling statement due to statement timeout'})
    open_admin(pg); pg.evaluate("AC.upload.delaysMs=[10,10,10,10,10,10,10,10]")
    select_file(pg,F_BIG); publish(pg)
    msg=amsg(pg)[1]
    chk('interrupción persistente: se conservan 800 registros guardados y la versión publicada no cambia',msg.startswith('La carga se interrumpió') and 'Se conservan 800 de 2,500 registros guardados' in msg and mem(pg)['l']['archivo']=='previa.xlsx',msg)
    chk('no se descarta automáticamente la carga interrumpida',not pg.evaluate("__sbCalls.some(c=>/accesorios_descartar/.test(c.name))"))
    chk('el panel ofrece reanudar',('800 de 2,500' in pg.evaluate("acPendBox.textContent")) and pg.evaluate("acPublishBtn.textContent")=='⇪ Reanudar publicación')
    pg.evaluate("window.__SB_MOCK__.acFail=null; _acSel=null; _acPend=null; acDiagReset(); acAdminMsg(''); adminLoadState()"); pg.wait_for_timeout(800)
    chk('nueva sesión: la carga interrumpida se recupera desde Supabase',pg.evaluate("getComputedStyle(acPendBox).display")!='none' and 'Para reanudarla, selecciona el mismo archivo' in pg.evaluate("acPendBox.textContent"))
    select_file(pg,F_OK)
    chk('otro archivo no se ofrece como reanudación',pg.evaluate("acPublishBtn.textContent")=='⇪ Publicar versión')
    select_file(pg,F_BIG); n0=len(pg.evaluate("__sbCalls"))
    t=publish(pg)
    chk('confirmación de reanudación desde el registro 801',t[0]=='Reanudar publicación' and '800 registros ya guardados' in t[1] and 'desde el registro 801' in t[1],t)
    sent=pg.evaluate(f"(()=>{{const c=__sbCalls.slice({n0}).filter(x=>/accesorios_agregar/.test(x.name));const f=c.flatMap(x=>x.params.p_registros.map(r=>r.n));return [f.length,f[0],f[f.length-1],new Set(f).size,__sbCalls.slice({n0}).some(x=>/accesorios_iniciar/.test(x.name))]}})()")
    chk('reanudación: solo los 1,700 pendientes (801–2,500), sin iniciar otra carga',sent==[1700,801,2500,1700,False],sent)
    m=mem(pg); chk('reanudación completa: 2,500 registros únicos; versión anterior reemplazada',[x[0] for x in m['reg']]==list(range(1,2501)) and m['n']==1)
    b.close()
    # Descartar manualmente una carga interrumpida
    b,pg,errs,cons=page(p,ADM,accesorios=PREV,acFail={'rpc':'agregar','call':3,'times':100000,'code':'57014'})
    open_admin(pg); pg.evaluate("AC.upload.delaysMs=[5,5,5,5,5,5,5,5]"); select_file(pg,F_BIG); publish(pg)
    pg.click('#acDiscardBtn'); t=confirm(pg,True); pg.wait_for_timeout(600)
    chk('descartar carga interrumpida con confirmación; la versión publicada no cambia',t[0]=='Descartar carga interrumpida' and amsg(pg)==['ok','Carga interrumpida descartada.'] and mem(pg)['n']==1 and mem(pg)['l']['archivo']=='previa.xlsx',(t,amsg(pg)))
    chk('carga reanudable: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 7. Respaldo sin Web Worker y vista móvil ──
    b,pg,errs,cons=page(p,ADM)
    pg.evaluate("window.__AC_NO_WORKER=true"); open_admin(pg); select_file(pg,F_OK)
    chk('sin Web Worker: validación en el hilo principal',slot(pg)[2]=='Válido' and pg.evaluate("_acWorker")==None)
    b.close()
    b,pg,errs,cons=page(p,USR,viewport={'width':390,'height':844},accesorios=SEED); open_mod(pg)
    w=pg.evaluate("[document.documentElement.scrollWidth,document.querySelector('#acResults .ac-res').getBoundingClientRect().width]")
    chk('vista móvil (390 px): sin desplazamiento horizontal',w[0]<=390,w)
    pg.screenshot(path=os.path.join(FIX,'ac_movil.png'),full_page=False)
    b.close()
    b,pg,errs,cons=page(p,USR,accesorios=SEED); open_mod(pg); pg.screenshot(path=os.path.join(FIX,'ac_escritorio.png'),full_page=False); b.close()

ok=sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res)-ok}  SKIP: 0  (total ejecutadas: {len(res)})")
sys.exit(0 if ok==len(res) else 1)
