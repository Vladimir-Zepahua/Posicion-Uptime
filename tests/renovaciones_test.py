"""Identificar renovaciones: Base de Suscripciones (62 columnas) publicada en Supabase y buscador con vigencia.
IMPORTANTE: Supabase se sustituye por una simulación local (tests/mock_supabase.js) que reproduce las RPC de
supabase/migrations/20261211_catalogo_renovaciones.sql (búsqueda, conteos, orden, paginación y validaciones).
Estas pruebas validan la lectura del Excel, la interfaz y la integración; NO son una validación del servidor real
(ver supabase/tests/20261211_catalogo_renovaciones_verificacion.sql). Todos los datos son sintéticos.
Uso: python tests/renovaciones_test.py [ruta_index.html]"""
import sys,os,re,json,datetime,random
from playwright.sync_api import sync_playwright
from openpyxl import Workbook
from harness import HTML_DEFAULT,FIX,auth_mock,SUPERADMIN,route
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:700])
G={'provider':'google','providers':['google']}
def U(i,email): return {'id':f'00000000-0000-0000-0000-{i:012d}','email':email,'app_metadata':G}
SA=SUPERADMIN; ADM=U(2,'ana.admin@tecnomotum.com'); USR=U(3,'luis.user@tecnomotum.com'); OFF=U(4,'inactivo@tecnomotum.com')
def row(u,role,act=True): return {'email':u['email'],'auth_user_id':u['id'],'role':role,'is_active':act}
USERS={'sa':row(SA,'superadmin'),'adm':row(ADM,'admin'),'usr':row(USR,'user'),'off':row(OFF,'user',False)}

H=['ID externo','Nombre de la Suscripcion','ID BS','RFC Facturacion','Flota Plataforma','Razon Social Facturacion','Base Facturacion',
   'ID Cliente ERP','ID Cliente Plataforma','Cliente Padre','Tipo de Suscripcion','Estatus Suscripcion','Tipo de Baja','Fecha de Ejecucion',
   'Dias sin Instalar (PRUEBA)','Fecha de Activacion Plataforma','Fecha de Baja','Fecha de Renovacion','Fecha de Activacion CTS',
   'Fecha de Suspension','Fecha de Nueva Instalacion','Demos','Clasificacion Finanzas','Canal Cliente','Clasificacion','CTS',
   'Sensor de Temperatura','Plataforma','Clon','Meses Activo (Formula)','Homologacion Suscripcion','Articulo de Suscripcion',
   'Serial Dispositivo','Identificador Almacen','Serial Core','Precio','Porcentaje Descuento','Facturable','Estatus Direccion',
   'Pago Aseguradora (12 Meses)','Proxima Facturacion','Dashcam','Satelital','Asset ID','Economico','Comentarios','Contrato/Anexo',
   'Plazo','Control BS (Formula)','Meses del Plazo (Formula)','Fecha de Vencimiento (Formula)','Estado de Vencimiento (Formula)',
   'Fecha de Ultima Validacion','Dealer Asignado','VIN','Placas','Telefono','Tipo de Vehiculo','Marca de Vehiculo','Modelo de Vehiculo',
   'Año Modelo de Vehiculo','Orden de Venta (PRUEBA)']
assert len(H)==62
VENC=50
def rec(**kv):
    """Registro de 62 valores (texto) con los indicados por índice: rec(_0='SUS-1', _50='2026-12-01')."""
    a=['']*62
    for k,v in kv.items(): a[int(k[1:])]=v
    return a
# Fecha local de las pruebas: jueves 10 de diciembre de 2026 (America/Mexico_City).
HOY='2026-12-10'
SEED_ROWS=[
  (rec(_0='SUS-001',_1='ESUS1',_2='001',_4='TRANSPORTES ÁGUILA',_5='Águila SA de CV',_9='GRUPO AGUILA',_11='ACTIVA',_32='352094081234567',_44='ECO-0007',_54='3ALFCYCS3JDJR7465',_55='AB-12-CD',_50='12/1/26',_51='VIGENTE',_45='Comentario 1'),'2026-12-01'),
  (rec(_0='SUS-002',_1='ESUS2',_2='002',_4='TRANSPORTES ÁGUILA',_11='ACTIVA',_32='0001234',_44='ECO-0008',_50='12/10/26'),'2026-12-10'),
  (rec(_0='SUS-003',_1='ESUS3',_2='003',_4='LOGÍSTICA NORTE',_11='BAJA',_33='ALM-55',_44='N-1',_50='1/15/27'),'2027-01-15'),
  (rec(_0='SUS-004',_1='ESUS4',_2='004',_4='LOGÍSTICA NORTE',_11='ACTIVA',_34='CORE-9',_43='777'),None),
  (rec(_0='SUS-005',_1='ESUS5',_2='005',_4='OTRO',_11='BAJA',_7='ERP-9',_8='PLAT-3',_50='6/30/25'),'2025-06-30'),
  (rec(_0='SUS-006',_1='ESUS6',_2='006',_4='OTRO',_11='ACTIVA',_55='XYZ-999',_50='12/11/26'),'2026-12-11'),
  (rec(_0='SUS-007',_1='ESUS7',_2='007',_4='OTRO',_11='ACTIVA',_50='N/D'),None),
  (rec(_0='SUS-006',_1='ESUS6',_2='006',_4='OTRO',_11='ACTIVA',_55='XYZ-999',_50='12/11/26'),'2026-12-11'),
]
SEED={'file':'ListadeBaseSuscripciones-091226.xlsx','publishedBy':'ana.admin@tecnomotum.com','publishedAt':'2026-12-09T18:00:00Z',
      'headers':H,'rows':[{'c':c,'f':f} for c,f in SEED_ROWS]}

# ── Excel de prueba (encabezados reordenados y con variaciones; fechas como fechas de Excel) ──
def variant(h,i):
    v=[h.upper(),h.lower(),'  '+h+'  ',h.replace('a','á',1) if 'a' in h else h,h][i%5]
    return v
def xlsx(name,rows,headers=None,order=None,extra=True,date_cols=(VENC,15,16),numeric=None,sheets=1):
    """rows: listas de 62 valores; en date_cols un 'AAAA-MM-DD' se escribe como fecha de Excel."""
    hs=headers or [variant(h,i) for i,h in enumerate(H)]
    idx=order or list(range(62))
    wb=Workbook(); ws=wb.active; ws.title='ListadeBaseSuscripcionesV'
    ws.append([hs[i] for i in idx]+(['Columna Extra'] if extra else []))
    for r in rows:
        out=[]
        for i in idx:
            v=r[i]
            if i in date_cols and isinstance(v,str) and re.match(r'^\d{4}-\d{2}-\d{2}$',v): v=datetime.datetime.strptime(v,'%Y-%m-%d')
            elif numeric and i in numeric and isinstance(v,str) and v.isdigit(): v=int(v)
            out.append(v if v!='' else None)
        ws.append(out+(['x'] if extra else []))
    for c in ws[1]: pass
    for col in ws.iter_cols(min_row=2):
        for cell in col:
            if isinstance(cell.value,datetime.datetime): cell.number_format='dd/mm/yyyy'
    for k in range(1,sheets): wb.create_sheet('Hoja'+str(k+1)).append(['otra'])
    path=os.path.join(FIX,name); wb.save(path); return path

ORDER=list(range(62)); random.Random(7).shuffle(ORDER)
FILE_ROWS=[
  rec(_0='SUS-100',_1='ESUS100',_2='0100',_4='CLIENTE UNO',_11='ACTIVA',_32='000123',_43='00987',_44='ECO-1',_50='2027-03-01',_15='2024-03-01',_35='449',_45='Línea con acentos: Ñandú'),
  rec(_0='SUS-101',_1='ESUS101',_2='0101',_4='CLIENTE UNO',_11='BAJA',_32='352094081234568',_50='2026-12-10'),
  rec(_0='SUS-102',_1='ESUS102',_2='0102',_4='CLIENTE DOS',_11='ACTIVA',_50=''),
  rec(_0='SUS-102',_1='ESUS102',_2='0102',_4='CLIENTE DOS',_11='ACTIVA',_50=''),               # duplicado exacto
  rec(_0='SUS-103',_1='ESUS103',_2='0103',_4='CLIENTE TRES',_11='ACTIVA',_50='sin fecha capturada'),
  ['']*62,                                                                                       # fila vacía (se omite)
  rec(_0='SUS-104',_1='ESUS104',_2='0104',_4='CLIENTE TRES',_11='ACTIVA',_50='2020-01-31',_54='1HGCM82633A004352'),
]
F_OK=xlsx('rn_base_ok.xlsx',FILE_ROWS,order=ORDER,numeric={35})
miss=[variant(h,i) for i,h in enumerate(H)]; miss[54]='VIN anterior'
F_MISS=xlsx('rn_sin_vin.xlsx',FILE_ROWS[:2],headers=miss,extra=False)
dup=list(H); dup[44]='Placas'
F_DUP=xlsx('rn_encabezado_repetido.xlsx',FILE_ROWS[:2],headers=dup,extra=False)
F_EMPTY=xlsx('rn_vacio.xlsx',[['']*62],extra=False)
BIG=[rec(_0=f'B-{i:05d}',_1=f'EB{i}',_2=str(i),_4=f'FLOTA {i%40}',_11='ACTIVA',_50=('2027-01-01' if i%10 else '')) for i in range(1,2501)]
F_BIG=xlsx('rn_base_2500.xlsx',BIG,extra=False)

def page(p,user,tz='America/Mexico_City',now=datetime.datetime(2026,12,10,12,0,tzinfo=datetime.timezone(datetime.timedelta(hours=-6))),viewport=None,**extra):
    b=p.chromium.launch(); pg=b.new_page(timezone_id=tz,viewport=viewport or {'width':1366,'height':900}); errs=[]; cons=[]
    pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.on('console',lambda m: cons.append(m.text) if m.type=='error' else None)
    pg.route('**/*',lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__='+json.dumps(auth_mock(user,dict(USERS),**extra))+';')
    pg.clock.install(time=now)
    pg.goto('file://'+os.path.abspath(HTML)); pg.wait_for_timeout(800)
    pg.wait_for_function("window.authState && authState.ready",timeout=8000)
    return b,pg,errs,cons
def to_menu(pg):
    if pg.evaluate("document.getElementById('appRoot').classList.contains('show')"): pg.evaluate("homeReturn()")
    else: pg.evaluate("homeGoToMenu()")
    pg.wait_for_timeout(500)
def idle(pg): pg.wait_for_function("![...document.querySelectorAll('#tab-reno .sk')].some(e=>e.offsetParent) && (document.getElementById('rnDash')||{}).getAttribute('aria-busy')!=='true'",timeout=60000); pg.wait_for_timeout(150)
def open_mod(pg):
    to_menu(pg); pg.click("button.home-menu-btn:has-text('Identificar renovaciones')"); pg.wait_for_timeout(600); idle(pg)
def open_admin(pg): to_menu(pg); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1500)
def search(pg,q,campo=None):
    if campo: pg.select_option('#rnCampo',campo)
    pg.fill('#rnSearch',q); pg.wait_for_timeout(450); idle(pg)
def kpis(pg): return pg.evaluate("Object.fromEntries([...document.querySelectorAll('#rnSummary .rn-kpi')].map(b=>[b.dataset.estado,b.querySelector('b').textContent]))")
def cards(pg):
    return pg.evaluate("""[...document.querySelectorAll('#rnResults .rn-card')].map(c=>({fila:c.dataset.fila,
      title:c.querySelector('.rn-card-title').textContent, vig:c.querySelector('.rn-vig').textContent,
      dias:c.querySelector('.rn-dias').textContent, ids:c.querySelector('.rn-card-ids').textContent,
      row:[...c.querySelectorAll('.rn-vig-row b')].map(x=>x.textContent),
      f:Object.fromEntries([...c.querySelectorAll('.rn-f')].map(x=>[x.querySelector('span').textContent,x.querySelector('b').textContent])),
      idl:[...c.querySelectorAll('.rn-ids em')].map(x=>x.textContent), match:(c.querySelector('.rn-match')||{}).textContent||'',
      marks:[...c.querySelectorAll('mark.rn-hl')].map(x=>x.textContent)}))""")
def visible_lines(pg): return pg.evaluate("[...document.querySelectorAll('#rnSummaryAdmin li')].map(l=>[l.className,l.textContent,l.getClientRects().length>0 && l.offsetHeight>0])")
def slot(pg): return pg.evaluate("['rnSelName','rnSelRecs','rnSelState'].map(x=>document.getElementById(x).textContent)")
def select_file(pg,path):
    pg.set_input_files('#rnInput',path)
    pg.wait_for_function("document.getElementById('rnSelState').textContent!=='Validando...'",timeout=300000); pg.wait_for_timeout(150)
def confirm(pg,yes=True):
    pg.wait_for_selector('#umConfirmBg.show',timeout=5000)
    t=pg.evaluate("[umConfirmTitle.textContent,umConfirmText.textContent]")
    pg.click('#umConfirmYes' if yes else '#umConfirmNo'); pg.wait_for_timeout(600); return t
def publish(pg,yes=True):
    pg.click('#rnPublishBtn'); t=confirm(pg,yes)
    if yes: pg.wait_for_function("!_rnBusy",timeout=120000); pg.wait_for_timeout(500)
    return t
def rpcs(pg): return pg.evaluate("__sbCalls.filter(c=>c.fn==='rpc' && /renovaciones/.test(c.name)).map(c=>c.name.replace('posicion_uptime_renovaciones_',''))")
def mem(pg): return pg.evaluate("(()=>{const s=window.__rnMem;if(!s)return null;const l=s.lotes.find(x=>x.estado==='publicado');return l?{l:l,reg:s.reg[l.id],n:s.lotes.length}:{l:null,reg:[],n:s.lotes.length}})()")
def amsg(pg): return pg.evaluate("(()=>{const m=document.getElementById('rnAdminMsg');return m.classList.contains('show')?[m.classList.contains('ok')?'ok':'err',m.textContent]:null})()")

with sync_playwright() as p:
    # ── 1. Configuración: apartados con los 62 campos, una vez cada uno ──
    b,pg,errs,cons=page(p,USR)
    secs=pg.evaluate("RN.sections.map(s=>s[1])"); flat=[i for s in secs for i in s]
    chk('apartados: 5 apartados con los 62 campos, cada uno una sola vez',len(secs)==5 and sorted(flat)==list(range(62)),sorted(flat))
    chk('encabezados esperados = los 62 del Excel original, en su orden',pg.evaluate("RN_CORE_CFG.headers")==H)
    chk('inicio: botón «Identificar renovaciones» habilitado',pg.evaluate("(()=>{const b=[...document.querySelectorAll('.home-menu-btn')].find(x=>/Identificar renovaciones/.test(x.textContent));return b && !b.classList.contains('disabled')})()"))
    b.close()

    # ── 2. Consulta (rol user) con versión publicada ──
    b,pg,errs,cons=page(p,USR,renovaciones=SEED); open_mod(pg)
    chk('encabezado del módulo: título y fecha local usada para la vigencia',pg.evaluate("document.querySelector('#tab-reno .module-title').textContent")=='Identificar renovaciones' and pg.evaluate("rnHoy.textContent")=='jueves, 10 de diciembre de 2026 (10/12/2026)',pg.evaluate("rnHoy.textContent"))
    # PR #29: la tarjeta de la versión publicada ya no se muestra; el dato sigue disponible para la lógica.
    chk('metadatos de la versión publicada disponibles (sin mostrarse)',not pg.evaluate("rnFileInfo.getClientRects().length") and re.match(r'^ListadeBaseSuscripciones-091226\.xlsx · 8 suscripciones · publicada 09/12/2026',pg.evaluate("rnFileInfo.textContent")),pg.evaluate("rnFileInfo.textContent"))
    k=kpis(pg)
    chk('resumen: coincidencias, vencidas, vencen hoy, vigentes y sin fecha',k=={'todos':'8','vencida':'2','hoy':'1','vigente':'3','sin_fecha':'2'},k)
    chk('resumen sin contar dos veces: vencidas + hoy + vigentes + sin fecha = coincidencias',sum(int(k[x]) for x in ('vencida','hoy','vigente','sin_fecha'))==int(k['todos']))
    c=cards(pg)
    chk('orden: vencidas (más reciente primero), vence hoy, vigentes (más próxima primero), sin fecha',[x['fila'] for x in c]==['1','5','2','6','8','3','4','7'],[x['fila'] for x in c])
    chk('vencida: estado y días transcurridos',c[0]['vig']=='VENCIDA' and c[0]['dias']=='Venció hace 9 días' and c[1]['dias']=='Venció hace 528 días',(c[0]['dias'],c[1]['dias']))
    chk('vence hoy',c[2]['vig']=='VENCE HOY' and c[2]['dias']=='Vence hoy')
    chk('vigente: días restantes (singular y plural)',c[3]['vig']=='VIGENTE' and c[3]['dias']=='Faltan 1 día' and c[5]['dias']=='Faltan 36 días',(c[3]['dias'],c[5]['dias']))
    chk('sin fecha: vacía y no interpretable (se muestra el valor original)',c[6]['vig']=='SIN FECHA' and c[6]['row'][1]=='Sin fecha' and c[7]['vig']=='SIN FECHA' and c[7]['row'][1]=='N/D (no es una fecha)',(c[6]['row'],c[7]['row']))
    chk('fecha de vencimiento mostrada como fecha de calendario',c[0]['row'][1]=='01/12/2026' and c[2]['row'][1]=='10/12/2026')
    chk('Estatus Suscripcion independiente: BAJA con fecha futura es VIGENTE',[x for x in c if x['fila']=='3'][0]['vig']=='VIGENTE' and [x for x in c if x['fila']=='3'][0]['row'][2]=='BAJA')
    chk('Estatus Suscripcion independiente: ACTIVA con fecha pasada es VENCIDA',c[0]['vig']=='VENCIDA' and c[0]['row'][2]=='ACTIVA')
    c0=c[0]
    chk('tarjeta: nombre, ID externo, ID BS, clientes, económico, placas, VIN e identificadores',c0['title']=='ESUS1' and 'ID externo: SUS-001' in c0['ids'] and 'ID BS: 001' in c0['ids'] and
        c0['f']=={'Flota Plataforma':'TRANSPORTES ÁGUILA','Razon Social Facturacion':'Águila SA de CV','Cliente Padre':'GRUPO AGUILA','Economico':'ECO-0007','Placas':'AB-12-CD','VIN':'3ALFCYCS3JDJR7465'} and
        c0['idl']==['Serial Dispositivo (IMEI): 352094081234567'],c0)
    chk('cada suscripción es un resultado independiente (duplicados por separado)',len([x for x in c if x['title']=='ESUS6'])==2)
    # Información completa
    det=pg.evaluate("""(()=>{const c=document.querySelector('#rnResults .rn-card');return [...c.querySelectorAll('details.rn-sec')].map(d=>({s:d.querySelector('summary').textContent,
        kv:[...d.querySelectorAll('dt')].map((t,i)=>[t.textContent,d.querySelectorAll('dd')[i].textContent])}))})()""")
    allkv=[kv for d in det for kv in d['kv']]
    chk('información completa: 5 apartados desplegables',[d['s'].split(' (')[0] for d in det]==['Cliente y facturación','Suscripción y vigencia','Servicios y dispositivos','Condiciones comerciales y contrato','Vehículo y observaciones'],[d['s'] for d in det])
    chk('información completa: los 62 campos con sus nombres originales y valores (vacíos como «—»)',len(allkv)==62 and sorted(k for k,_ in allkv)==sorted(H) and dict(allkv)['Fecha de Vencimiento (Formula)']=='12/1/26' and dict(allkv)['Estado de Vencimiento (Formula)']=='VIGENTE' and dict(allkv)['Comentarios']=='Comentario 1' and dict(allkv)['Dealer Asignado']=='—',allkv[:8])
    pg.click('#rnResults .rn-card details.rn-sec >> nth=4'); pg.wait_for_timeout(200)
    chk('apartado desplegable se abre',pg.evaluate("document.querySelectorAll('#rnResults .rn-card')[0].querySelectorAll('details.rn-sec')[4].open"))
    # Búsquedas
    search(pg,'aguila','todos'); c=cards(pg)
    chk('búsqueda parcial sin mayúsculas ni acentos («aguila» → ÁGUILA)',[x['fila'] for x in c]==['1','2'] and kpis(pg)['todos']=='2',[x['fila'] for x in c])
    chk('muestra en qué campo se encontró la coincidencia',c[0]['match']=='Coincidencia en: Flota Plataforma, Razon Social Facturacion, Cliente Padre' and c[1]['match']=='Coincidencia en: Flota Plataforma',[x['match'] for x in c])
    chk('resalta el texto encontrado',c[0]['marks'][:3]==['ÁGUILA','Águila','AGUILA'],c[0]['marks'])
    search(pg,'081234','serie'); c=cards(pg)
    chk('IMEI de 15 dígitos en Serial Dispositivo: se encuentra con Serie/IMEI y se indica sin renombrar el dato',[x['fila'] for x in c]==['1'] and c[0]['match']=='Coincidencia en: Serial Dispositivo (IMEI)' and c[0]['idl']==['Serial Dispositivo (IMEI): 352094081234567'],c)
    search(pg,'0001234','serie'); c=cards(pg)
    chk('ceros iniciales conservados y buscables',[x['fila'] for x in c]==['2'] and c[0]['idl']==['Serial Dispositivo: 0001234'],c)
    search(pg,'alm-5','serie'); chk('Serie/IMEI busca en Identificador Almacen',[x['match'] for x in cards(pg)]==['Coincidencia en: Identificador Almacen'])
    search(pg,'core-9','serie'); chk('Serie/IMEI busca en Serial Core',[x['match'] for x in cards(pg)]==['Coincidencia en: Serial Core'])
    search(pg,'eco-000','economico'); chk('Económico: coincidencias múltiples',[x['fila'] for x in cards(pg)]==['1','2'])
    search(pg,'xyz','placas'); chk('Placas',[x['fila'] for x in cards(pg)]==['6','8'])
    search(pg,'jdjr','vin'); chk('VIN',[x['fila'] for x in cards(pg)]==['1'])
    for q,exp,lbl in [('erp-9','ID Cliente ERP','ID Cliente ERP'),('plat-3','ID Cliente Plataforma','ID Cliente Plataforma'),('777','Asset ID','Asset ID'),('esus4','Nombre de la Suscripcion','Nombre de la Suscripcion'),('sus-00','ID externo','ID externo')]:
        search(pg,q,'ids'); c=cards(pg)
        chk(f'IDs: {lbl}',c and all(exp in x['match'] for x in c),[x['match'] for x in c])
    search(pg,'ECO-0007','placas'); chk('el selector de campo restringe la búsqueda',not cards(pg) and kpis(pg)['todos']=='0' and 'No se encontraron' in pg.evaluate("rnResults.textContent"))
    search(pg,'','todos')
    # Filtro por estado
    pg.click('#rnSummary .rn-kpi.vigente'); idle(pg); c=cards(pg); k=kpis(pg)
    chk('filtro por estado de vigencia: solo vigentes, resumen de la búsqueda sin cambios',[x['fila'] for x in c]==['6','8','3'] and k['todos']=='8' and pg.evaluate("document.querySelector('#rnSummary .rn-kpi.vigente').classList.contains('active')"),([x['fila'] for x in c],k))
    pg.click('#rnSummary .rn-kpi.sin_fecha'); idle(pg); chk('filtro: sin fecha',[x['fila'] for x in cards(pg)]==['4','7'])
    pg.click('#rnSummary .rn-kpi.todos'); idle(pg); chk('filtro: todas',len(cards(pg))==8)
    # Cambio de día con la aplicación abierta
    pg.clock.set_system_time(datetime.datetime(2026,12,11,0,0,30,tzinfo=datetime.timezone(datetime.timedelta(hours=-6))))
    pg.clock.fast_forward(31000); pg.wait_for_timeout(300); idle(pg); c=cards(pg); k=kpis(pg)
    chk('cambio de día local: fecha actualizada y vigencia recalculada sin recargar',pg.evaluate("rnHoy.textContent").startswith('viernes, 11 de diciembre de 2026') and k=={'todos':'8','vencida':'3','hoy':'2','vigente':'1','sin_fecha':'2'} and
        [x['dias'] for x in c if x['fila']=='2']==['Venció hace 1 día'] and [x['vig'] for x in c if x['fila'] in ('6','8')]==['VENCE HOY','VENCE HOY'],(pg.evaluate("rnHoy.textContent"),k))
    chk('la consulta envía la fecha local al servidor',pg.evaluate("__sbCalls.filter(c=>/renovaciones_buscar/.test(c.name)).slice(-1)[0].params.p_hoy")=='2026-12-11')
    chk('consulta: sin errores de JavaScript',not errs and not cons,(errs,cons))
    b.close()

    # ── 3. Fecha local, no UTC: 23:30 en Ciudad de México (ya es 11 de dic. en UTC) ──
    b,pg,errs,cons=page(p,USR,now=datetime.datetime(2026,12,10,23,30,tzinfo=datetime.timezone(datetime.timedelta(hours=-6))),renovaciones=SEED); open_mod(pg)
    chk('23:30 hora local: usa el día local (10/12/2026), no el de UTC',pg.evaluate("rnHoy.textContent").endswith('(10/12/2026)') and kpis(pg)['hoy']=='1' and pg.evaluate("__sbCalls.filter(c=>/renovaciones_buscar/.test(c.name)).slice(-1)[0].params.p_hoy")=='2026-12-10')
    b.close()
    b,pg,errs,cons=page(p,USR,tz='Asia/Tokyo',now=datetime.datetime(2026,12,10,0,15,tzinfo=datetime.timezone(datetime.timedelta(hours=9))),renovaciones=SEED); open_mod(pg)
    chk('00:15 en Tokio (aún 9 de dic. en UTC): usa el día local 10/12/2026 y compara solo fechas',pg.evaluate("rnHoy.textContent").endswith('(10/12/2026)') and [x['dias'] for x in cards(pg) if x['fila']=='1']==['Venció hace 9 días'])
    b.close()

    # ── 4. Paginación de 20 desde el servidor y respuestas fuera de orden ──
    b,pg,errs,cons=page(p,USR,rnSintetico={'n':1000}); open_mod(pg)
    c=cards(pg)
    chk('20 resultados por página',len(c)==20 and pg.evaluate("rnStats.textContent")=='Mostrando 1–20 de 1,000',pg.evaluate("rnStats.textContent"))
    chk('la consulta pide 20 registros al servidor (no descarga el catálogo)',pg.evaluate("__sbCalls.filter(c=>/renovaciones_buscar/.test(c.name)).every(c=>c.params.p_por_pagina===20)"))
    pg.click("#rnPagination button:has-text('2')"); idle(pg)
    chk('página 2: resultados 21–40',pg.evaluate("rnStats.textContent")=='Mostrando 21–40 de 1,000' and cards(pg)[0]['fila']!=c[0]['fila'] and pg.evaluate("__sbCalls.filter(c=>/renovaciones_buscar/.test(c.name)).slice(-1)[0].params.p_pagina")==2)
    pg.click("#rnPagination button:has-text('50')"); idle(pg)
    chk('última página',pg.evaluate("rnStats.textContent")=='Mostrando 981–1,000 de 1,000' and len(cards(pg))==20)
    pg.evaluate("window.__SB_MOCK__.rnDelay=400"); pg.fill('#rnSearch','sus-1'); pg.wait_for_timeout(350); pg.evaluate("window.__SB_MOCK__.rnDelay=0"); pg.fill('#rnSearch','sus-999'); pg.wait_for_timeout(1200); idle(pg)
    chk('respuestas fuera de orden: se muestra la búsqueda más reciente',[x['ids'].split(' · ')[0] for x in cards(pg)]==['ID externo: SUS-999'],[x['ids'] for x in cards(pg)])
    chk('paginación: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 5. Estados del módulo y permisos ──
    b,pg,errs,cons=page(p,USR); open_mod(pg)
    chk('sin versión publicada: mensaje «Sin datos disponibles»',pg.evaluate("getComputedStyle(rnNoData).display")!='none' and pg.evaluate("getComputedStyle(rnDash).display")=='none')
    b.close()
    b,pg,errs,cons=page(p,USR,rnMissing=True); open_mod(pg)
    chk('migración no instalada: aviso claro',pg.evaluate("getComputedStyle(rnErrBox).display")=='flex' and 'Ejecuta la migración 20261211_catalogo_renovaciones.sql' in pg.evaluate("rnErrMsg.textContent"))
    b.close()
    b,pg,errs,cons=page(p,USR,renovaciones=SEED,rnFail={'rpc':'buscar','call':1}); open_mod(pg); pg.wait_for_timeout(1500)
    chk('error de conexión aislado en la búsqueda: se reintenta solo y muestra los resultados',pg.evaluate("getComputedStyle(rnErrBox).display")=='none' and pg.evaluate("document.querySelectorAll('#rnResults .rn-card:not(.sk-card)').length")>0)
    b.close()
    b,pg,errs,cons=page(p,USR,renovaciones=SEED,rnFail={'rpc':'buscar','call':1,'times':9}); open_mod(pg)
    pg.wait_for_function("getComputedStyle(rnErrBox).display==='flex'",timeout=20000)
    chk('error de conexión persistente: aviso claro tras los reintentos, sin pedir volver a subir el Excel',pg.evaluate("getComputedStyle(rnErrBox).display")=='flex' and 'No se pudo conectar con Supabase' in pg.evaluate("rnErrMsg.textContent") and 'Excel' not in pg.evaluate("rnErrMsg.textContent"),pg.evaluate("rnErrMsg.textContent"))
    b.close()
    b,pg,errs,cons=page(p,USR,renovaciones=SEED)
    r=pg.evaluate("authClient().rpc('posicion_uptime_renovaciones_iniciar',{p_archivo:'x.xlsx',p_registros:1,p_con_fecha:0,p_encabezados:RN_CORE_CFG.headers}).then(r=>r.error&&r.error.message)")
    chk('user: el servidor rechaza cargar',r=='PU_NOT_AUTHORIZED',r)
    r=pg.evaluate("authClient().rpc('posicion_uptime_renovaciones_eliminar').then(r=>r.error&&r.error.message)")
    chk('user: el servidor rechaza eliminar',r=='PU_NOT_AUTHORIZED',r)
    to_menu(pg); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(800)
    chk('user: sin acceso al Panel de Administrador',not pg.evaluate("document.getElementById('tab-admin').classList.contains('active')"))
    b.close()
    b,pg,errs,cons=page(p,OFF,renovaciones=SEED)
    r=pg.evaluate("authClient().rpc('posicion_uptime_renovaciones_buscar',{p_texto:'',p_campo:'todos',p_hoy:'2026-12-10',p_estado:'todos',p_pagina:1,p_por_pagina:20}).then(r=>r.error&&r.error.message)")
    chk('usuario inactivo: la consulta se rechaza (sesión no autorizada)',r in ('PU_NOT_AUTHORIZED','permission denied for function posicion_uptime_renovaciones_buscar'),r)
    to_menu(pg); pg.evaluate("homeOpenModule('reno')"); pg.wait_for_timeout(700)
    chk('usuario inactivo: no entra al módulo',not pg.evaluate("document.getElementById('tab-reno').classList.contains('active')"))
    b.close()

    # ── 6. Panel de Administrador: validación del Excel completo ──
    b,pg,errs,cons=page(p,ADM); open_admin(pg)
    chk('tarjeta «Identificar Renovaciones»: sin versión publicada y publicar deshabilitado',pg.evaluate("maestroStatus_reno=document.getElementById('maestroStatus-reno').textContent.trim()")=='Sin versión publicada' and pg.evaluate("rnPublishBtn.disabled"))
    chk('la tarjeta ya no pide el formato anterior (ID · Unidad · Fecha · Tipo)','ID · Unidad · Fecha · Tipo' not in pg.evaluate("document.getElementById('maestroCard-reno').textContent"))
    select_file(pg,F_MISS); vl=visible_lines(pg)
    chk('encabezado faltante: No válido, motivo exacto visible y publicar deshabilitado',slot(pg)[2]=='No válido' and any(c=='err' and t=='Error: Encabezados faltantes: VIN.' and v for c,t,v in vl) and pg.evaluate("rnPublishBtn.disabled"),vl)
    chk('estado «No válido» visible en pantalla',pg.evaluate("rnSelState.getClientRects().length>0 && rnSelState.offsetWidth>0"))
    select_file(pg,F_DUP); vl=visible_lines(pg)
    chk('encabezado repetido: No válido',slot(pg)[2]=='No válido' and any('Encabezados repetidos: Placas.' in t for _,t,_ in vl) and any('Encabezados faltantes: Economico.' in t for _,t,_ in vl),vl)
    select_file(pg,F_EMPTY)
    chk('archivo sin registros: No válido',slot(pg)[2]=='No válido' and any('El archivo no contiene registros.' in t for _,t,_ in visible_lines(pg)))
    pg.evaluate("()=>{ rnPublish(); }"); pg.wait_for_timeout(300)
    chk('con archivo no válido no se puede publicar (ni confirmación ni RPC)',not pg.evaluate("umConfirmBg.classList.contains('show')") and 'iniciar' not in rpcs(pg))
    select_file(pg,F_OK); vl=visible_lines(pg); tx=[t for _,t,_ in vl]
    chk('Excel completo con columnas reordenadas y encabezados con mayúsculas/acentos/espacios: Válido',slot(pg)==['rn_base_ok.xlsx','6 registros','Válido'],slot(pg))
    chk('resumen: estado, registros y fila vacía omitida',tx[0]=='Archivo (rn_base_ok.xlsx): Válido · 6 registros · 1 filas vacías omitidas.',tx)
    chk('resumen: fechas de vencimiento disponibles y registros sin fecha',tx[1]=='Fechas de vencimiento disponibles: 3.' and tx[2]=='Registros sin fecha de vencimiento: 3 (se publican y se muestran como SIN FECHA).',tx)
    chk('advertencias: columna adicional y fecha no interpretable (sin invalidar el archivo)',any(t=='Advertencia: Columnas adicionales que no forman parte de los 62 campos esperados (no se publican): Columna Extra.' for t in tx) and any(t.startswith('Advertencia: 1 registros tienen en «Fecha de Vencimiento (Formula)» un valor que no es una fecha') for t in tx),tx)
    chk('resumen: todas las líneas visibles',all(v for _,_,v in vl))
    chk('archivo válido: publicar habilitado',not pg.evaluate("rnPublishBtn.disabled"))
    t=publish(pg,yes=False)
    chk('confirmación de publicación con archivo y cantidades; cancelar no publica',t[0]=='Publicar nueva versión' and '«rn_base_ok.xlsx» con 6 suscripciones (3 con fecha de vencimiento y 3 sin fecha)' in t[1] and 'iniciar' not in rpcs(pg),t)
    pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_reno.add({mid:'reno',id:'1',unidad:'X'}),db.maestros.put({modulo:'reno',fileName:'reno_local.xlsx',records:1,status:'ok',uploadedAt:new Date().toISOString()})]))")
    publish(pg); st=mem(pg); cl=rpcs(pg)
    chk('publicación: iniciar (con huella) → agregar → avance (comprobación) → publicar',cl[cl.index('iniciar'):cl.index('publicar')+1]==['iniciar','agregar','avance','publicar'] and
        re.match(r'^[0-9a-f]{64}$',pg.evaluate("__sbCalls.filter(c=>/renovaciones_iniciar/.test(c.name)).slice(-1)[0].params.p_huella")),cl)
    l=st['l']; reg=st['reg']
    chk('versión publicada con metadatos (archivo, registros, fechas, encabezados reales, administrador)',l['archivo']=='rn_base_ok.xlsx' and l['registros']==6 and l['con_fecha']==3 and len(l['encabezados'])==62 and l['encabezados'][0]=='ID EXTERNO' and l['cargado_por_email']==ADM['email'],{k:l[k] for k in ('archivo','registros','con_fecha','cargado_por_email')})
    chk('62 campos por registro en el orden esperado, aunque el Excel tenga otro orden',all(len(r['campos'])==62 for r in reg) and reg[0]['campos'][0]=='SUS-100' and reg[0]['campos'][4]=='CLIENTE UNO' and reg[0]['campos'][45]=='Línea con acentos: Ñandú',reg[0]['campos'][:6])
    chk('identificadores y ceros iniciales conservados como texto',reg[0]['campos'][2]=='0100' and reg[0]['campos'][32]=='000123' and reg[0]['campos'][43]=='00987' and reg[1]['campos'][32]=='352094081234568',[reg[0]['campos'][i] for i in (2,32,43)])
    chk('fechas de Excel: fecha de vencimiento interpretada y texto original conservado',[r['f'] for r in reg]==['2027-03-01','2026-12-10',None,None,None,'2020-01-31'] and reg[0]['campos'][50]=='01/03/2027' and reg[0]['campos'][15]=='01/03/2024',([r['f'] for r in reg],reg[0]['campos'][50]))
    chk('fecha no interpretable: SIN FECHA con su valor original',reg[4]['f'] is None and reg[4]['campos'][50]=='sin fecha capturada')
    chk('registros duplicados conservados',[r['campos'][0] for r in reg].count('SUS-102')==2)
    chk('números sin alterar (Precio)',reg[0]['campos'][35]=='449')
    chk('tarjeta: metadatos de la versión publicada',pg.evaluate("document.getElementById('maestroStatus-reno').textContent.trim()")=='Versión publicada' and
        [x.strip() for x in pg.evaluate("[...document.querySelectorAll('#maestroMeta-reno strong')].map(s=>s.textContent)")][:4]==['rn_base_ok.xlsx','6','3','3'],pg.evaluate("document.getElementById('maestroMeta-reno').textContent"))
    chk('resultado y auditoría',amsg(pg)==['ok','Versión publicada: rn_base_ok.xlsx (6 registros).'] and pg.evaluate("[...document.querySelectorAll('#auditTbody tr')][0].textContent").find('Renovaciones')>=0,amsg(pg))
    loc=pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_reno.count(),db.maestros.get('reno')])).then(([a,b])=>[a,!!b])")
    chk('archivo de renovaciones anterior guardado solo en el navegador: eliminado tras confirmar la publicación',loc==[0,False],loc)
    chk('tras publicar: selección limpia y publicar deshabilitado',slot(pg)[2]=='Pendiente' and pg.evaluate("rnPublishBtn.disabled"))
    open_mod(pg); search(pg,'cliente uno','cliente')
    chk('la versión publicada se consulta en el módulo',[x['title'] for x in cards(pg)]==['ESUS101','ESUS100'],[x['title'] for x in cards(pg)])
    chk('panel: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 7. Carga reanudable: reintentos adaptativos, respuestas perdidas, interrupción y reanudación ──
    FAST="RN.upload.delaysMs=[15,15,15,15,15,15,15,15]"
    def agr(pg,n0): return pg.evaluate(f"__sbCalls.slice({n0}).filter(c=>/renovaciones_agregar/.test(c.name)).map(c=>c.params.p_registros.length)")
    def agr_filas(pg,n0): return pg.evaluate(f"__sbCalls.slice({n0}).filter(c=>/renovaciones_agregar/.test(c.name)).flatMap(c=>c.params.p_registros.map(r=>r.n))")
    def diag(pg): return pg.evaluate("[...document.querySelectorAll('#rnDiag li')].map(l=>[l.className,l.textContent.slice(l.querySelector('span').textContent.length+1)])")
    def pubmem(pg):
        st=mem(pg); reg=st['reg']; return (st['l']['archivo'] if st['l'] else None, len(reg), len({r['fila'] for r in reg}), len([r for r in reg if r['f']]), st['n'])
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED); open_admin(pg)
    chk('esperas progresivas configuradas entre reintentos (1, 2, 4, 8, 15, 30 s) y bloque de 200 a 5',pg.evaluate("[RN.upload.delaysMs.join(','),RN.upload.maxChunk,RN.upload.minChunk,RN.upload.maxRetries]")==['1000,2000,4000,8000,15000,30000,30000,30000',200,5,8])
    b.close()
    # a) Timeout (57014) en el 2.º envío: bloque reducido, reintento, avance consultado y publicación completa
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail={'rpc':'agregar','call':2,'times':1,'message':'canceling statement due to statement timeout','code':'57014'}); open_admin(pg); pg.evaluate(FAST)
    n0=len(pg.evaluate("__sbCalls")); select_file(pg,F_BIG); publish(pg); sz=agr(pg,n0); d=diag(pg)
    chk('timeout en el 2.º envío: se reduce el bloque (200 → 100) y vuelve a 200 tras 5 envíos correctos',sz[:9]==[200,200,100,100,100,100,100,200,200],sz)
    chk('diagnóstico del timeout: envío, rango, duración, código y mensaje de Supabase, reintento con espera',any(c=='warn' and re.search(r'^Envío 2 · registros 201–400 \(200\) · \d+ ms · código 57014 · canceling statement due to statement timeout · reintento 1 de 8 en 15 ms con bloques de 100\.$',t) for c,t in d),d)
    chk('tras el timeout se consulta el avance real en Supabase',pg.evaluate(f"__sbCalls.slice({n0}).map(c=>c.name.replace('posicion_uptime_renovaciones_','')).join(',')").count('agregar,agregar,avance,agregar')==1)
    chk('publicación completa sin duplicados: 2,500 filas únicas y 2,250 fechas',pubmem(pg)==('rn_base_2500.xlsx',2500,2500,2250,1),pubmem(pg))
    chk('mensaje final de éxito y diagnóstico de la versión publicada',amsg(pg)==['ok','Versión publicada: rn_base_2500.xlsx (2,500 registros).'] and d[-1][1].startswith('Versión publicada: 2,500 registros (2,250 con fecha y 250 sin fecha)'),(amsg(pg),d[-1:]))
    b.close()
    # b) Respuesta perdida: el 3.er envío se guarda pero la respuesta no llega
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnLost={'rpc':'agregar','call':3}); open_admin(pg); pg.evaluate(FAST)
    n0=len(pg.evaluate("__sbCalls")); select_file(pg,F_BIG); publish(pg); f=agr_filas(pg,n0); d=diag(pg)
    chk('respuesta perdida: el avance se recupera consultando Supabase (600 guardados, continúa en 601)',any(t=='Avance consultado en Supabase: 600 registros guardados; se continúa desde el registro 601.' for _,t in d),d)
    chk('respuesta perdida: no se reenvían los registros ya guardados (2,500 enviados una sola vez)',sorted(f)==list(range(1,2501)) and len(f)==2500,(len(f),len(set(f))))
    chk('respuesta perdida: publicación completa sin duplicados',pubmem(pg)==('rn_base_2500.xlsx',2500,2500,2250,1),pubmem(pg))
    b.close()
    # c) Interrupción persistente: se conserva el avance y la versión anterior; reanudación tras recargar
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail={'rpc':'agregar','call':4,'times':999,'message':'canceling statement due to statement timeout','code':'57014'}); open_admin(pg); pg.evaluate(FAST)
    select_file(pg,F_BIG); publish(pg); d=diag(pg); cl=rpcs(pg)
    chk('reintentos agotados: la carga se interrumpe sin descartar el lote',amsg(pg)[0]=='err' and 'La carga se interrumpió' in amsg(pg)[1] and 'Se conservan 600 de 2,500 registros guardados en Supabase y la versión publicada no cambió' in amsg(pg)[1] and 'descartar' not in cl,amsg(pg))
    chk('diagnóstico: 8 reintentos y aviso de reintentos agotados',len([1 for c,_ in d if c=='warn' and 'código 57014' in _])==8 and d[-1][0]=='err' and 'se agotaron los 8 reintentos' in d[-1][1],d[-3:])
    chk('bloque reducido progresivamente hasta el mínimo de 5',[x for x in agr(pg,0)][-3:]==[5,5,5],agr(pg,0)[-6:])
    chk('la versión anterior sigue publicada y consultable',pubmem(pg)[0]=='ListadeBaseSuscripciones-091226.xlsx' and pg.evaluate("authClient().rpc('posicion_uptime_renovaciones_buscar',{p_texto:'',p_campo:'todos',p_hoy:'2026-12-10',p_estado:'todos',p_pagina:1,p_por_pagina:20}).then(r=>r.data.total)")==8)
    chk('avance conservado visible: indica que se puede reanudar',pg.evaluate("getComputedStyle(rnPendBox).display")!='none' and 'Carga interrumpida en Supabase (se puede reanudar)' in pg.evaluate("rnPendBox.textContent") and '600 de 2,500 registros guardados' in pg.evaluate("rnPendBox.textContent"),pg.evaluate("rnPendBox.textContent"))
    pg.evaluate("window.__SB_MOCK__.rnFail=null; localStorage.setItem('__rnCfg','sin fallos')")
    pg.add_init_script("window.__SB_MOCK__ && (window.__SB_MOCK__.rnFail=null);")
    pg.reload(); pg.wait_for_timeout(800); pg.wait_for_function("window.authState && authState.ready",timeout=8000); open_admin(pg); pg.evaluate(FAST)
    chk('tras recargar la página: la carga interrumpida sigue en Supabase',pg.evaluate("getComputedStyle(rnPendBox).display")!='none' and '600 de 2,500' in pg.evaluate("rnPendBox.textContent"))
    select_file(pg,F_BIG)
    chk('mismo archivo seleccionado: botón «Reanudar publicación»',pg.evaluate("rnPublishBtn.textContent")=='⇪ Reanudar publicación' and 'El archivo seleccionado coincide' in pg.evaluate("rnPendBox.textContent"))
    n0=len(pg.evaluate("__sbCalls")); pg.click('#rnPublishBtn'); t=confirm(pg,True); pg.wait_for_function("!_rnBusy",timeout=120000); pg.wait_for_timeout(400)
    chk('confirmación de reanudación: registros guardados y punto de continuación',t[0]=='Reanudar publicación' and '600 registros ya guardados en Supabase' in t[1] and 'desde el registro 601' in t[1],t)
    f=agr_filas(pg,n0)
    chk('reanudación: solo se envían los 1,900 registros pendientes (601–2,500), sin iniciar otro lote',f==list(range(601,2501)) and 'iniciar' not in pg.evaluate(f"__sbCalls.slice({n0}).map(c=>c.name).join(',')"),(len(f),f[:2]))
    chk('reanudación: versión nueva completa sin duplicados (2,500 únicas, 2,250 fechas) y sin cargas pendientes',pubmem(pg)==('rn_base_2500.xlsx',2500,2500,2250,1) and pg.evaluate("getComputedStyle(rnPendBox).display")=='none',pubmem(pg))
    chk('carga reanudable: sin errores de JavaScript',not errs,errs)
    b.close()
    # d) Otro archivo con una carga pendiente y descarte manual
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail={'rpc':'agregar','call':2,'times':999,'code':'57014','message':'canceling statement due to statement timeout'}); open_admin(pg); pg.evaluate("RN.upload.delaysMs=[5,5,5,5,5,5,5,5]")
    select_file(pg,F_BIG); publish(pg)
    select_file(pg,F_OK)
    chk('otro archivo: no se ofrece reanudar y se indica cómo hacerlo',pg.evaluate("rnPublishBtn.textContent")=='⇪ Publicar versión' and 'selecciona el mismo archivo («rn_base_2500.xlsx»)' in pg.evaluate("rnPendBox.textContent"))
    pg.click('#rnPublishBtn'); t=confirm(pg,False)
    chk('otro archivo: la confirmación avisa que se reemplazará la carga interrumpida',t[0]=='Publicar nueva versión' and 'Se reemplazará la carga interrumpida de «rn_base_2500.xlsx» (200 de 2,500 registros).' in t[1],t)
    pg.click('#rnDiscardBtn'); t=confirm(pg,True); pg.wait_for_timeout(500)
    chk('descarte manual con confirmación: lote eliminado y versión publicada intacta',t[0]=='Descartar carga interrumpida' and 'descartar' in rpcs(pg) and mem(pg)['n']==1 and pubmem(pg)[0]=='ListadeBaseSuscripciones-091226.xlsx' and pg.evaluate("getComputedStyle(rnPendBox).display")=='none' and amsg(pg)==['ok','Carga interrumpida descartada.'],(t,amsg(pg)))
    b.close()
    # e) Publicación: respuesta perdida y timeout; error no reintentable; migración faltante
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnLost={'rpc':'publicar','call':1}); open_admin(pg); pg.evaluate(FAST)
    select_file(pg,F_OK); publish(pg)
    chk('publicación con respuesta perdida: se confirma consultando la versión publicada',amsg(pg)==['ok','Versión publicada: rn_base_ok.xlsx (6 registros).'] and any('La publicación se confirmó al consultar Supabase' in t for _,t in diag(pg)) and pubmem(pg)[0]=='rn_base_ok.xlsx',amsg(pg))
    b.close()
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail={'rpc':'publicar','call':1,'times':1,'code':'57014','message':'canceling statement due to statement timeout'}); open_admin(pg); pg.evaluate(FAST)
    select_file(pg,F_OK); publish(pg)
    chk('timeout al publicar: se reintenta y se publica (atómico)',amsg(pg)[0]=='ok' and pubmem(pg)[0]=='rn_base_ok.xlsx' and rpcs(pg).count('publicar')==2,rpcs(pg)[-6:])
    b.close()
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail={'rpc':'agregar','call':1,'times':99,'code':'22023','message':'PU_RENOVACIONES_INVALID_ROWS'}); open_admin(pg); pg.evaluate(FAST)
    select_file(pg,F_OK); publish(pg)
    chk('error de datos (no reintentable): un solo envío, sin descarte, avance conservado y versión anterior intacta',rpcs(pg).count('agregar')==1 and 'descartar' not in rpcs(pg) and amsg(pg)[0]=='err' and 'Supabase rechazó registros del archivo' in amsg(pg)[1] and pubmem(pg)[0]=='ListadeBaseSuscripciones-091226.xlsx' and mem(pg)['n']==2,(rpcs(pg)[-5:],amsg(pg)))
    chk('error de datos: diagnóstico indica que no se reintenta',diag(pg)[-1][0]=='err' and 'código 22023 · PU_RENOVACIONES_INVALID_ROWS · no se reintenta' in diag(pg)[-1][1],diag(pg)[-1:])
    b.close()
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnNoResume=True); open_admin(pg)
    select_file(pg,F_OK); pg.click('#rnPublishBtn'); pg.wait_for_timeout(500)
    chk('sin la migración 20261212: aviso claro y no se publica',amsg(pg) and 'Ejecuta 20261212_renovaciones_carga_reanudable.sql' in amsg(pg)[1] and 'iniciar' not in rpcs(pg),amsg(pg))
    b.close()
    # ── 7b. Finalizar una carga completa sin volver a seleccionar el Excel ──
    FALLA_PUB={'rpc':'publicar','call':1,'times':999,'code':'XX000','message':'internal error during publish'}   # no reintentable: no guarda nada
    def fin_ui(pg): return pg.evaluate("""({pend:getComputedStyle(rnPendBox).display!=='none', completa:rnPendBox.classList.contains('completa'), txt:rnPendBox.textContent,
        fin:getComputedStyle(rnFinishBtn).display!=='none', finDis:rnFinishBtn.disabled, pub:getComputedStyle(rnPublishBtn).display!=='none', pubTxt:rnPublishBtn.textContent,
        pubDis:rnPublishBtn.disabled, dis:getComputedStyle(rnDiscardBtn).display!=='none', disTxt:rnDiscardBtn.textContent,
        bar:(rnPendBox.querySelector('.rn-pend-bar')||{getAttribute:()=>null}).getAttribute('aria-valuenow')})""")
    def recargar(pg, limpiar=True):
        if limpiar:
            pg.evaluate("window.__SB_MOCK__.rnFail=null; window.__SB_MOCK__.rnLost=null")
            pg.add_init_script("window.__SB_MOCK__ && (window.__SB_MOCK__.rnFail=null, window.__SB_MOCK__.rnLost=null);")
        pg.reload(); pg.wait_for_timeout(800); pg.wait_for_function("window.authState && authState.ready",timeout=8000); open_admin(pg); pg.evaluate(FAST)
    def finalizar(pg, yes=True):
        pg.click('#rnFinishBtn'); t=confirm(pg,yes)
        if yes: pg.wait_for_function("!_rnBusy",timeout=120000); pg.wait_for_timeout(500)
        return t
    def calls_desde(pg,n0): return pg.evaluate(f"__sbCalls.slice({n0}).filter(c=>c.fn==='rpc' && /renovaciones/.test(c.name)).map(c=>c.name.replace('posicion_uptime_renovaciones_',''))")
    def auditoria(pg): return pg.evaluate("adminDbReady().then(db=>db.auditoria.toArray()).then(a=>a.slice(-1).map(x=>[x.modulo,x.fileName,x.records,x.result,x.error])[0])")
    # Prepara una carga completa (2,500 registros y 2,250 fechas en Supabase) cuya activación falló
    def carga_completa(pg):
        select_file(pg,F_BIG); publish(pg)
    # 1) Carga completa en Supabase y sin Excel seleccionado
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail=FALLA_PUB); open_admin(pg); pg.evaluate(FAST)
    carga_completa(pg); u=fin_ui(pg)
    chk('activación fallida tras subir todo: mensaje indica reintentar con «Finalizar publicación» sin el archivo y la versión anterior se conserva',
        amsg(pg)[0]=='err' and 'Los 2,500 registros siguen guardados en Supabase y la versión publicada no cambió' in amsg(pg)[1] and '«Finalizar publicación», sin seleccionar el archivo' in amsg(pg)[1]
        and pubmem(pg)[0]=='ListadeBaseSuscripciones-091226.xlsx',amsg(pg))
    chk('error registrado en la auditoría',auditoria(pg)[1:4]==['rn_base_2500.xlsx',0,'error'],auditoria(pg))
    chk('la carga completa queda visible con «Finalizar publicación»',u['pend'] and u['completa'] and u['fin'],u)
    recargar(pg); u=fin_ui(pg)
    chk('tras recargar, sin Excel: «Carga completa pendiente de publicación» con archivo, registros, fechas y 100 %',
        u['pend'] and u['completa'] and 'Carga completa pendiente de publicación' in u['txt'] and '«rn_base_2500.xlsx» · 2,500 de 2,500 registros guardados (100.0 %) · 2,250 de 2,250 fechas' in u['txt']
        and u['bar']=='100.0' and 'no es necesario seleccionar el archivo' in u['txt'],u)
    chk('sin Excel: «Finalizar publicación» habilitado; sin «Publicar versión» duplicado; descarte disponible',
        slot(pg)[0]=='Sin archivo seleccionado' and u['fin'] and not u['finDis'] and not u['pub'] and u['dis'] and u['disTxt']=='Descartar carga pendiente',u)
    pg.locator('#maestroCard-reno').screenshot(path=os.path.join(FIX,'rn_finalizar_completa.png'))
    pg.evaluate("puTema.aplicar('dark')"); pg.wait_for_timeout(300); pg.locator('#maestroCard-reno').screenshot(path=os.path.join(FIX,'rn_finalizar_completa_oscuro.png'))
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300); pg.locator('#maestroCard-reno').screenshot(path=os.path.join(FIX,'rn_finalizar_completa_movil.png'))
    chk('móvil: la tarjeta con la carga completa no desborda horizontalmente',pg.evaluate("(()=>{const r=document.getElementById('maestroCard-reno').getBoundingClientRect();return r.right<=innerWidth+1 && document.documentElement.scrollWidth<=innerWidth+1})()"))
    pg.set_viewport_size({'width':1366,'height':900}); pg.evaluate("puTema.aplicar('light')"); pg.wait_for_timeout(300)
    pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_reno.add({mid:'reno',id:'1',unidad:'X'}),db.maestros.put({modulo:'reno',fileName:'reno_local.xlsx',records:1,status:'ok',uploadedAt:new Date().toISOString()})]))")
    n0=len(pg.evaluate("__sbCalls")); t=finalizar(pg,yes=False)
    chk('confirmación con archivo y cantidades; cancelar no publica',t[0]=='Finalizar publicación' and '«rn_base_2500.xlsx» con 2,500 suscripciones (2,250 con fecha de vencimiento y 250 sin fecha)' in t[1]
        and 'No se volverá a enviar ningún registro' in t[1] and 'publicar' not in calls_desde(pg,n0) and pubmem(pg)[0]=='ListadeBaseSuscripciones-091226.xlsx',t)
    n0=len(pg.evaluate("__sbCalls")); finalizar(pg); cl=calls_desde(pg,n0)
    chk('finaliza sin enviar registros: avance (consulta fresca) → avance (rnFinish) → publicar; sin iniciar ni agregar',
        cl[:3]==['avance','avance','publicar'] and 'agregar' not in cl and 'iniciar' not in cl and cl.count('publicar')==1,cl)
    chk('versión nueva publicada completa (2,500 únicas, 2,250 fechas) y sin cargas pendientes',pubmem(pg)==('rn_base_2500.xlsx',2500,2500,2250,1),pubmem(pg))
    chk('mensaje de éxito y auditoría «ok» con el archivo y los registros',amsg(pg)==['ok','Versión publicada: rn_base_2500.xlsx (2,500 registros).'] and auditoria(pg)[1:5]==['rn_base_2500.xlsx',2500,'ok',''],(amsg(pg),auditoria(pg)))
    loc=pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_reno.count(),db.maestros.get('reno')])).then(([a,b])=>[a,!!b])")
    chk('copia local obsoleta de Renovaciones limpiada',loc==[0,False],loc)
    u=fin_ui(pg)
    chk('estado temporal limpio: sin recuadro pendiente ni «Finalizar», tarjeta con la nueva versión',not u['pend'] and not u['fin'] and not u['dis'] and pg.evaluate("_rnPend")is None
        and [x.strip() for x in pg.evaluate("[...document.querySelectorAll('#maestroMeta-reno strong')].map(s=>s.textContent)")][:2]==['rn_base_2500.xlsx','2,500'],u)
    chk('finalización: sin errores de JavaScript',not errs,errs)
    b.close()
    # 2) Carga incompleta: no se puede finalizar; se pide el mismo Excel
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail={'rpc':'agregar','call':4,'times':999,'code':'57014','message':'canceling statement due to statement timeout'}); open_admin(pg); pg.evaluate("RN.upload.delaysMs=[5,5,5,5,5,5,5,5]")
    select_file(pg,F_BIG); publish(pg); recargar(pg); u=fin_ui(pg)
    pg.locator('#maestroCard-reno').screenshot(path=os.path.join(FIX,'rn_finalizar_incompleta.png'))
    chk('incompleta: estado «se puede reanudar» (sin estilo de completa) y sin «Finalizar publicación»',u['pend'] and not u['completa'] and 'Carga interrumpida en Supabase (se puede reanudar)' in u['txt']
        and '600 de 2,500' in u['txt'] and u['bar']=='24.0' and not u['fin'] and u['disTxt']=='Descartar carga interrumpida',u)
    n0=len(pg.evaluate("__sbCalls")); pg.evaluate("rnFinalizarPendiente()"); pg.wait_for_timeout(600)
    chk('incompleta: aunque se invoque directamente, no publica y pide seleccionar el mismo archivo',
        'publicar' not in calls_desde(pg,n0) and amsg(pg)[0]=='err' and 'La carga aún no está completa (600 de 2,500 registros' in amsg(pg)[1] and 'selecciona el mismo archivo («rn_base_2500.xlsx»)' in amsg(pg)[1],amsg(pg))
    select_file(pg,F_BIG); u=fin_ui(pg)
    chk('incompleta: con el mismo Excel se ofrece «Reanudar publicación» (huella SHA-256)',u['pub'] and u['pubTxt']=='⇪ Reanudar publicación' and not u['fin'],u)
    n0=len(pg.evaluate("__sbCalls")); pg.click('#rnPublishBtn'); confirm(pg,True); pg.wait_for_function("!_rnBusy",timeout=120000); pg.wait_for_timeout(400)
    chk('incompleta: la reanudación continúa desde el registro 601 y publica',agr_filas(pg,n0)[:1]==[601] and pubmem(pg)==('rn_base_2500.xlsx',2500,2500,2250,1),agr_filas(pg,n0)[:2])
    b.close()
    # 3) Carga completa sin huella (iniciada sin SHA-256): se finaliza con las validaciones del servidor
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail=FALLA_PUB); open_admin(pg); pg.evaluate(FAST)
    carga_completa(pg)
    pg.evaluate("(()=>{const st=window.__rnMem; st.lotes.find(l=>l.estado==='preparacion').huella=null; localStorage.setItem('sb-mock-renov',JSON.stringify(st));})()")
    recargar(pg); u=fin_ui(pg)
    chk('sin huella pero completa: se ofrece «Finalizar publicación» (no «no se puede reanudar»)',u['completa'] and u['fin'] and 'no se puede reanudar' not in u['txt'] and pg.evaluate("_rnPend.huella") is None,u)
    finalizar(pg)
    chk('sin huella: publicada tras las validaciones del servidor',amsg(pg)[0]=='ok' and pubmem(pg)==('rn_base_2500.xlsx',2500,2500,2250,1),(amsg(pg),pubmem(pg)))
    b.close()
    # 4) Error durante la publicación: versión anterior intacta, carga visible y reintento posible
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail=FALLA_PUB); open_admin(pg); pg.evaluate(FAST)
    carga_completa(pg); recargar(pg, limpiar=False)
    n0=len(pg.evaluate("__sbCalls")); finalizar(pg); u=fin_ui(pg)
    chk('error al finalizar: un solo intento (no reintentable), versión anterior intacta y consultable',calls_desde(pg,n0).count('publicar')==1 and pubmem(pg)[0]=='ListadeBaseSuscripciones-091226.xlsx'
        and 'descartar' not in calls_desde(pg,n0),calls_desde(pg,n0))
    chk('error al finalizar: mensaje claro, carga completa aún visible y «Finalizar publicación» disponible para reintentar',
        amsg(pg)[0]=='err' and 'No se completó la publicación' in amsg(pg)[1] and u['pend'] and u['completa'] and u['fin'] and not u['finDis'],(amsg(pg),u))
    chk('error al finalizar: diagnóstico y auditoría de error',diag(pg)[-1][0]=='err' and 'la versión anterior se conserva' in diag(pg)[-1][1] and auditoria(pg)[1:4]==['rn_base_2500.xlsx',0,'error'],(diag(pg)[-1:],auditoria(pg)))
    pg.evaluate("window.__SB_MOCK__.rnFail=null"); finalizar(pg)
    chk('reintento tras el error: publicada',amsg(pg)[0]=='ok' and pubmem(pg)[0]=='rn_base_2500.xlsx',amsg(pg))
    b.close()
    # 5) Respuesta perdida después de publicar: se detecta la nueva versión sin duplicar ni informar un error falso
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail=FALLA_PUB); open_admin(pg); pg.evaluate(FAST)
    carga_completa(pg); recargar(pg)
    pg.evaluate("window.__SB_MOCK__.rnLost={rpc:'publicar',call:1}")   # el contador de la simulación se reinicia al recargar
    n0=len(pg.evaluate("__sbCalls")); finalizar(pg)
    chk('respuesta perdida: éxito confirmado consultando la versión publicada, una sola publicación',amsg(pg)==['ok','Versión publicada: rn_base_2500.xlsx (2,500 registros).'] and calls_desde(pg,n0).count('publicar')==1
        and any('La publicación se confirmó al consultar Supabase' in t for _,t in diag(pg)) and pubmem(pg)==('rn_base_2500.xlsx',2500,2500,2250,1),(amsg(pg),calls_desde(pg,n0)))
    b.close()
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail=FALLA_PUB); open_admin(pg); pg.evaluate(FAST)
    carga_completa(pg); recargar(pg)
    lote=pg.evaluate("_rnPend.loteId")
    pg.evaluate(f"authClient().rpc('posicion_uptime_renovaciones_publicar',{{p_lote_id:'{lote}'}})"); pg.wait_for_timeout(300)   # se publicó en otra sesión / intento anterior
    n0=len(pg.evaluate("__sbCalls")); pg.click('#rnFinishBtn'); pg.wait_for_timeout(800)
    chk('ya publicada en otra sesión: no pide confirmar ni vuelve a publicar; informa y muestra la versión vigente',
        not pg.evaluate("document.getElementById('umConfirmBg').classList.contains('show')") and 'publicar' not in calls_desde(pg,n0)
        and 'Ya no hay una carga pendiente de publicación' in pg.evaluate("document.getElementById('rnAdminMsg').textContent") and not fin_ui(pg)['fin']
        and pg.evaluate("document.getElementById('maestroMeta-reno').textContent").find('rn_base_2500.xlsx')>=0,(pg.evaluate("document.getElementById('rnAdminMsg').textContent"),calls_desde(pg,n0)))
    b.close()
    # Doble pulsación: una sola confirmación y una sola publicación
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED,rnFail=FALLA_PUB); open_admin(pg); pg.evaluate(FAST)
    carga_completa(pg); recargar(pg)
    n0=len(pg.evaluate("__sbCalls")); pg.evaluate("rnFinishBtn.click(); rnFinishBtn.click(); rnFinalizarPendiente();")
    confirm(pg,True); pg.wait_for_function("!_rnBusy",timeout=120000); pg.wait_for_timeout(600)
    chk('doble pulsación: una sola confirmación y una sola llamada a publicar',calls_desde(pg,n0).count('publicar')==1 and not pg.evaluate("document.getElementById('umConfirmBg').classList.contains('show')")
        and amsg(pg)[0]=='ok',calls_desde(pg,n0))
    b.close()
    # 6) Sin carga pendiente: la interfaz de publicación normal no cambia
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED); open_admin(pg); u=fin_ui(pg)
    chk('sin carga pendiente: sin recuadro, sin «Finalizar publicación» ni descarte; «Publicar versión» visible (deshabilitado sin archivo)',
        not u['pend'] and not u['fin'] and not u['dis'] and u['pub'] and u['pubDis'] and u['pubTxt']=='⇪ Publicar versión',u)
    select_file(pg,F_OK); publish(pg)
    chk('sin carga pendiente: la publicación normal sigue funcionando',amsg(pg)==['ok','Versión publicada: rn_base_ok.xlsx (6 registros).'] and not fin_ui(pg)['fin'],amsg(pg))
    b.close()
    # 7) Cuenta sin permisos suficientes (rol user): no puede finalizar publicaciones
    b,pg,errs,cons=page(p,USR,renovaciones=SEED)
    r=pg.evaluate("authClient().rpc('posicion_uptime_renovaciones_avance',{p_lote_id:null}).then(r=>r.error&&r.error.message)")
    r2=pg.evaluate("authClient().rpc('posicion_uptime_renovaciones_publicar',{p_lote_id:'rl-x'}).then(r=>r.error&&r.error.message)")
    n0=len(pg.evaluate("__sbCalls")); pg.evaluate("rnFinalizarPendiente()"); pg.wait_for_timeout(600)
    chk('user: el servidor rechaza consultar el avance y publicar; la finalización no llega a publicar',r=='PU_NOT_AUTHORIZED' and r2=='PU_NOT_AUTHORIZED' and 'publicar' not in calls_desde(pg,n0)
        and 'Tu cuenta no tiene permisos para esta operación' in pg.evaluate("document.getElementById('rnAdminMsg').textContent"),(r,r2,pg.evaluate("document.getElementById('rnAdminMsg').textContent")))
    b.close()
    # f) Eliminación y SuperAdministrador
    b,pg,errs,cons=page(p,ADM,renovaciones=SEED); open_admin(pg)
    pg.click('#maestroDelBtn-reno'); t=confirm(pg,False)
    chk('eliminar: confirmación; cancelar no elimina',t[0]=='Eliminar versión publicada' and mem(pg)['l'] is not None)
    pg.click('#maestroDelBtn-reno'); confirm(pg,True); pg.wait_for_timeout(500)
    chk('eliminar: versión eliminada y tarjeta sin versión publicada',mem(pg)['l'] is None and pg.evaluate("document.getElementById('maestroStatus-reno').textContent.trim()")=='Sin versión publicada' and amsg(pg)==['ok','Versión eliminada.'])
    open_mod(pg)
    chk('eliminar: el módulo muestra «Sin datos disponibles»',pg.evaluate("getComputedStyle(rnNoData).display")!='none')
    b.close()
    b,pg,errs,cons=page(p,SA,renovaciones=SEED); open_admin(pg)
    select_file(pg,F_OK); publish(pg)
    chk('SuperAdministrador publica',mem(pg)['l']['archivo']=='rn_base_ok.xlsx' and mem(pg)['l']['cargado_por_email']==SA['email'])
    b.close()

    # ── 8. Diseño adaptable y otros módulos ──
    b,pg,errs,cons=page(p,USR,renovaciones=SEED); open_mod(pg)
    pg.screenshot(path=os.path.join(FIX,'rn_modulo_escritorio.png'))
    chk('escritorio: tarjetas en varias columnas y 5 indicadores en una fila',pg.evaluate("new Set([...document.querySelectorAll('.rn-card')].map(e=>Math.round(e.getBoundingClientRect().left))).size>1") and pg.evaluate("new Set([...document.querySelectorAll('.rn-kpi')].map(e=>Math.round(e.getBoundingClientRect().top))).size")==1)
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300)
    chk('móvil: una columna sin desbordamiento horizontal',pg.evaluate("(()=>{const r=[...document.querySelectorAll('.rn-card')].map(x=>x.getBoundingClientRect());return new Set(r.map(x=>Math.round(x.left))).size===1 && r.every(x=>x.right<=innerWidth+1) && document.documentElement.scrollWidth<=innerWidth+1})()"),pg.evaluate("[document.documentElement.scrollWidth,innerWidth]"))
    pg.screenshot(path=os.path.join(FIX,'rn_modulo_movil.png'))
    to_menu(pg); pg.evaluate("homeOpenModule('imei')"); pg.wait_for_timeout(900)
    chk('otros módulos: Identificación de Equipos e IMEI sigue abriendo su pestaña',pg.evaluate("document.getElementById('tab-imei').classList.contains('active') && !document.getElementById('tab-reno').classList.contains('active')"))
    to_menu(pg); pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(600)
    chk('otros módulos: Uptime del Día sigue abriendo su pestaña',pg.evaluate("document.getElementById('tab-pos').classList.contains('active')"))
    chk('diseño y navegación: sin errores de JavaScript',not errs,errs)
    b.close()

ok=sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res)-ok}  SKIP: 0  (total ejecutadas: {len(res)})")
sys.exit(0 if ok==len(res) else 1)
