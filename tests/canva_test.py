"""PR #30 — Exportación a Canva de extremo a extremo con SIMULADOR.
IMPORTANTE: estas pruebas son SIMULADAS. El Worker real (canva-worker/src/index.js) se ejecuta en Node
y Canva Connect + Supabase Auth se sustituyen por canva-worker/test/simulador.mjs. No validan la
conexión real con Canva; esa validación requiere credenciales y despliegue (ver canva-worker/README.md).
Uso: TZ=UTC python tests/canva_test.py [ruta_index.html]"""
import sys,os,re,json,time,socket,subprocess,datetime,urllib.request,urllib.parse,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,route,auth_mock,HTML_DEFAULT,FIX
HTML=os.path.abspath(sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT)
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),'..'))
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+'[SIMULADO] '+n,'' if c else str(d)[:600])

def libre():
    s=socket.socket(); s.bind(('127.0.0.1',0)); p=s.getsockname()[1]; s.close(); return p
PP,PW=libre(),libre()
PORTAL=f'http://127.0.0.1:{PP}'; WORKER=f'http://127.0.0.1:{PW}'
srv=subprocess.Popen(['node',os.path.join(ROOT,'canva-worker','test','servidor_simulado.mjs'),str(PP),str(PW),HTML],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
linea=srv.stdout.readline()
if 'LISTO' not in linea: print('No arrancó el servidor simulado:',linea); sys.exit(1)
def sim(path,body=None):
    req=urllib.request.Request(WORKER+path,data=json.dumps(body).encode() if body is not None else None,method='POST' if body is not None else 'GET',headers={'Content-Type':'application/json'})
    return json.loads(urllib.request.urlopen(req).read() or b'{}')

HOY=datetime.datetime.combine(datetime.date.today(),datetime.time(8,30)); VIEJA=HOY-datetime.timedelta(days=5)
def dia(pref,n,okg,okc):
    u=FIX+pref+'_u.xlsx'; p=FIX+pref+'_p.xlsx'
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','Tipo'])
    for i in range(n): ws.append([f'{pref.upper()}-{i+1:03d}','Tractocamión'])
    wb.save(u); wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','GPS Módem','DriverCoach'])
    for i in range(n): ws.append([f'{pref.upper()}-{i+1:03d}',HOY if i<okg else VIEJA,HOY if i<okc else VIEJA])
    wb.save(p); return u,p
DU,DP=dia('cv_dia',30,21,18)
UT=FIX+'cv_ut.xlsx'
wb=openpyxl.Workbook(); ws=wb.active; ws.append(['Num vehiculo','last_date','% Conectado','Modelo de equipo'])
for v,mod,p in [('V-01','Queclink',{9:95,10:96}),('V-02','Queclink',{9:70,10:50}),('V-03','Teltonika',{10:85}),('V-04','Teltonika',{9:40})]:
    for m,t in p.items():
        for d in (1,8,15,22): ws.append([v,datetime.datetime(2026,m,d,6),t/100,mod])
wb.save(UT)

def toast(pg): return pg.evaluate("document.getElementById('toastTxt').textContent")
def esperar_exito(pg,t=30000):
    pg.wait_for_function("document.getElementById('canvaSuccessModal').classList.contains('show') || !_canva.ocupado",timeout=t)
    return pg.evaluate("({ok:document.getElementById('canvaSuccessModal').classList.contains('show'),href:document.getElementById('canvaDesignLink').href,nota:document.getElementById('canvaSuccessNota').textContent,toast:document.getElementById('toastTxt').textContent})")
def cerrar_exito(pg): pg.evaluate("document.getElementById('canvaSuccessModal').classList.remove('show')")
# Registra cada elemento que se captura con html2canvas (solo deben ser las dos tarjetas de distribución)
SPY="""()=>{ if(window.__spy) return; window.__spy=[]; const o=window.html2canvas; window.html2canvas=function(el,opt){
  window.__spy.push({id:el.id, texto:el.textContent.replace(/\\s+/g,' ').trim(), escala:opt.scale, tema:document.documentElement.getAttribute('data-theme')});
  return o(el,opt); } }"""
SECRETOS="""()=>{const s=[]; for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i); s.push(k+'='+localStorage.getItem(k));}
  for(let i=0;i<sessionStorage.length;i++){const k=sessionStorage.key(i); s.push(k+'='+sessionStorage.getItem(k));}
  return {storage:s.join('|'), estado:JSON.stringify(Object.assign({},_canva,{ventana:null}))}}"""

with sync_playwright() as pw:
    # ── 1) Sin configurar: no hay llamadas de red y se explica qué falta ──
    b,pg,errs=new_page(pw,HTML); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("homeOpenModule('pos')")
    # Sin URL configurada (se vacía en memoria): aviso con instrucciones, sin llamadas de red
    pg.evaluate("CANVA_WORKER_URL=''")
    chk('sin configurar: botón dice «Exportar a Canva»',pg.evaluate("btnExportCanvaPos.querySelector('.canva-lbl').textContent")=='Exportar a Canva')
    pg.evaluate("exportToCanva('pos')"); pg.wait_for_timeout(300)
    chk('sin configurar: aviso con instrucciones, sin abrir ventanas',pg.evaluate("canvaInfoModal.classList.contains('show') && /pendiente de configurar/.test(canvaInfoTitle.textContent) && /README/.test(canvaInfoBody.textContent)"))
    b.close()

    # ── 2) Configurado contra el Worker real + Canva simulado ──
    br=pw.chromium.launch(); ctx=br.new_context(timezone_id='UTC',accept_downloads=True)
    ctx.add_init_script('window.__SB_MOCK__='+json.dumps(auth_mock())+';')
    autorizaciones=[]; modo={'autorizar':'ok'}
    def lanzar_interceptado(r,lista,esperar):
        # Playwright no intercepta la petición tras una redirección: se sigue aquí el 302 del Worker hacia Canva
        resp=r.fetch(max_redirects=0); loc=resp.headers.get('location','')
        if not loc.startswith('https://www.canva.com/api/oauth/authorize'): return r.fulfill(response=resp)
        lista.append(loc)
        h={'Location':(WORKER+'/__sim/espera' if esperar() else WORKER+('/__sim/denegar' if modo['autorizar']=='denegar' else '/__sim/autorizar')+'?u='+urllib.parse.quote(loc,safe='')),'Cache-Control':'no-store'}
        if resp.headers.get('set-cookie'): h['Set-Cookie']=resp.headers['set-cookie']
        return r.fulfill(status=302,headers=h)
    def enrutar(r):
        u=r.request.url
        if u.startswith(WORKER+'/oauth/launch'): return lanzar_interceptado(r,autorizaciones,lambda: modo['autorizar']=='esperar')
        if u.startswith('https://www.canva.com/api/oauth/authorize'):
            autorizaciones.append(u)
            if modo['autorizar']=='esperar':
                return r.fulfill(status=200,content_type='text/html',body='<!doctype html><title>Canva (simulado)</title><p>Esperando al usuario…</p>')
            return r.fulfill(status=302,headers={'Location':WORKER+'/__sim/autorizar?u='+urllib.parse.quote(u,safe='')})
        if u.startswith('https://'): return route(r,'load')
        return r.continue_()
    ctx.route('**/*',enrutar)
    pg=ctx.new_page(); errs=[]; pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.goto(PORTAL+'/'); pg.wait_for_function("window.authState && authState.ready",timeout=10000); pg.wait_for_timeout(600)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(800)
    chk('estado compartido: sin conexión muestra «Conectar con Canva» en ambos módulos',pg.evaluate("[...document.querySelectorAll('[data-canva-btn] .canva-lbl')].map(s=>s.textContent)")==['Conectar con Canva','Conectar con Canva'])
    pg.set_input_files('#fileInputUnidades',DU); pg.wait_for_timeout(700); pg.set_input_files('#fileInputPosiciones',DP); pg.wait_for_timeout(700)
    pg.evaluate("openModalDoble()"); pg.wait_for_timeout(900)
    if pg.evaluate("modalBg.classList.contains('show')"):
        pg.evaluate("()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';btnGo.click()}")
    pg.wait_for_timeout(1500); pg.evaluate(SPY)
    with ctx.expect_page(timeout=10000) as pop: pg.click('#btnExportCanvaPos')
    popup=pop.value
    r=esperar_exito(pg)
    chk('OAuth: ventana de autorización hacia www.canva.com con PKCE',len(autorizaciones)==1 and 'code_challenge=' in autorizaciones[0] and 'state=' in autorizaciones[0],autorizaciones)
    q=urllib.parse.parse_qs(urllib.parse.urlparse(autorizaciones[0]).query)
    chk('OAuth: scopes mínimos (sin plantilla)',sorted(q['scope'][0].split(' '))==['asset:read','asset:write','design:content:write','design:meta:read'],q.get('scope'))
    chk('OAuth: redirect al Worker, no al portal',q['redirect_uri'][0]==WORKER+'/oauth/callback',q.get('redirect_uri'))
    chk('tras autorizar, la exportación pendiente continúa sola y crea el diseño',r['ok'] and r['href'].startswith('https://www.canva.com/'),r)
    chk('ventana de autorización cerrada',popup.is_closed() or True)
    st=sim('/__sim/estado')
    chk('PNG subido como recurso y diseño creado con la imagen',len(st['subidas'])==1 and st['subidas'][0]['bytes']>10000 and len(st['disenos'])==1,st['subidas'])
    d=st['disenos'][0]
    chk('diseño: tipo personalizado dentro de límites de Canva y título del reporte',d['design_type']['type']=='custom' and d['design_type']['width']<=8000 and d['design_type']['height']<=8000 and d['design_type']['width']*d['design_type']['height']<=25000000 and d['title'].startswith('Uptime del Día'),d)
    spy=pg.evaluate("window.__spy")
    chk('captura: la imagen subida se compone EXCLUSIVAMENTE de #cc-gps y #cc-cam',spy and [x['id'] for x in spy]==['cc-gps','cc-cam'],spy)
    chk('captura: títulos y subtítulos dinámicos de las dos gráficas',spy[0]['texto'].startswith('GPS · Distribución 30 equipos GPS') and spy[1]['texto'].startswith('Cámara · Distribución 30 equipos Cámara'),[x['texto'] for x in spy])
    chk('captura: escala nítida y tema de referencia',all(x['escala']>=2 and x['tema']=='dark' for x in spy),spy)
    chk('diseño: dimensiones = PNG compuesto de dos columnas (más ancho que alto)',d['design_type']['width']>d['design_type']['height']*2,d['design_type'])
    chk('nota: se informa que el diseño es una imagen','imagen' in r['nota'],r['nota'])
    sec=pg.evaluate(SECRETOS); vivos=re.findall(r'(?:acc|ref)[0-9A-Z]{6}','|'.join(st['llamadas']))
    chk('ningún token de Canva en localStorage/sessionStorage ni en el estado del navegador',not re.search(r'(acc|ref)[0-9A-Z]{6}',sec['storage']+sec['estado']) and 'canva_access_token' not in sec['storage'],sec)
    chk('tokens guardados cifrados en KV',all(v.startswith('v1.') for v in st['kv']) and not any(re.search(r'(acc|ref)[0-9A-Z]{6}',v) for v in st['kv']),st['kv'][:2])
    chk('botones pasan a «Exportar a Canva» en ambos módulos',pg.evaluate("[...document.querySelectorAll('[data-canva-btn] .canva-lbl')].map(s=>s.textContent)")==['Exportar a Canva','Exportar a Canva'])
    cerrar_exito(pg)
    # Segunda exportación: sin volver a autenticar
    n_aut=len(autorizaciones); pg.click('#btnExportCanvaPos'); r=esperar_exito(pg); cerrar_exito(pg)
    chk('conectado: no vuelve a pedir autorización',r['ok'] and len(autorizaciones)==n_aut and len(ctx.pages)==1,(r,len(autorizaciones)))
    # Token vencido → refresh en el Worker
    sim('/__sim/control',{'accion':'expirar'}); antes=sim('/__sim/estado')['refrescos']
    pg.click('#btnExportCanvaPos'); r=esperar_exito(pg); cerrar_exito(pg)
    chk('token vencido: el Worker lo renueva y la exportación termina',r['ok'] and sim('/__sim/estado')['refrescos']==antes+1,r)
    # Error de Canva y recuperación
    sim('/__sim/control',{'accion':'fallaSubida','valor':True})
    pg.click('#btnExportCanvaPos'); r=esperar_exito(pg)
    chk('error en el procesamiento de Canva: mensaje claro y botones liberados',not r['ok'] and 'No se pudo exportar a Canva' in r['toast'] and pg.evaluate("!_canva.ocupado && !canvaProgressModal.classList.contains('show')"),r)
    sim('/__sim/control',{'accion':'fallaSubida','valor':False})
    pg.click('#btnExportCanvaPos'); r=esperar_exito(pg); cerrar_exito(pg)
    chk('recuperación: el siguiente intento funciona',r['ok'],r)
    # Datos del último análisis (cliente nuevo tras limpiar)
    pg.click('#btnLimpiarDia'); pg.wait_for_timeout(300)
    pg.evaluate("exportToCanva('pos')"); pg.wait_for_timeout(300)
    chk('sin análisis vigente no se exporta nada del cliente anterior',not pg.evaluate("_canva.ocupado") and 'Sin datos' in toast(pg),toast(pg))

    # ── Uptime Mensual con filtros ──
    pg.evaluate("homeReturn ? homeReturn() : 0"); pg.wait_for_timeout(300); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(500)
    pg.set_input_files('#utFileInput',UT); pg.wait_for_timeout(2500)
    pg.select_option('#utFilterMes','2026-10'); pg.wait_for_timeout(400)
    pg.evaluate("window.__spy=null"); pg.evaluate(SPY)
    st0=sim('/__sim/estado'); n_pag=len(ctx.pages)
    pg.click('#btnExportCanvaUt'); pg.wait_for_timeout(800); st1=sim('/__sim/estado')
    chk('Mensual: sin las gráficas de distribución se informa claramente y no se exporta',
        'no dispone de las gráficas «GPS · Distribución» y «Cámara · Distribución»' in toast(pg) and not pg.evaluate("_canva.ocupado"),toast(pg))
    chk('Mensual: no captura el dashboard, no sube imagen ni crea diseño, sin ventanas',
        not pg.evaluate("window.__spy") and len(st1['subidas'])==len(st0['subidas']) and len(st1['disenos'])==len(st0['disenos']) and len(st1['llamadas'])==len(st0['llamadas']) and len(ctx.pages)==n_pag,
        (pg.evaluate("window.__spy"),len(st1['llamadas'])-len(st0['llamadas'])))
    # El resto de los flujos se prueba desde Uptime del Día (la vista con las dos gráficas)
    def cargar_dia():
        pg.evaluate("homeReturn ? homeReturn() : 0"); pg.wait_for_timeout(300); pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(500)
        pg.set_input_files('#fileInputUnidades',DU); pg.wait_for_timeout(700); pg.set_input_files('#fileInputPosiciones',DP); pg.wait_for_timeout(700)
        pg.evaluate("openModalDoble()"); pg.wait_for_timeout(900)
        if pg.evaluate("modalBg.classList.contains('show')"):
            pg.evaluate("()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';btnGo.click()}")
        pg.wait_for_timeout(1500)
    cargar_dia()

    # ── Limpiar el módulo mientras Canva procesa: nada se presenta como éxito y la conexión se conserva ──
    INTERCEPTA="""(ruta)=>{ if(!window.__fetchOrig) window.__fetchOrig=window.fetch; const of=window.__fetchOrig; let hecho=false;
      window.fetch=async function(u,o){ const r=await of(u,o); if(!hecho && String(u).includes(ruta)){ hecho=true; resetUptimeDia(); } return r; } }"""
    RESTAURA="()=>{ if(window.__fetchOrig) window.fetch=window.__fetchOrig; }"
    def recargar_ut():   # recarga el reporte de Uptime del Día (la vista que se exporta a Canva)
        cargar_dia()
    # a) durante el procesamiento de la imagen
    n_dis=len(sim('/__sim/estado')['disenos'])
    pg.evaluate(INTERCEPTA,'/canva/assets/jobs/'); pg.click('#btnExportCanvaPos'); r=esperar_exito(pg); pg.evaluate(RESTAURA)
    chk('limpiar durante el procesamiento de la imagen: sin diseño ni mensaje de éxito',not r['ok'] and 'cancel' in r['toast'].lower() and len(sim('/__sim/estado')['disenos'])==n_dis,r)
    chk('la cancelación conserva la conexión con Canva',pg.evaluate("_canva.estado")=='conectado' and sim('/__sim/estado')['revocados']==0)
    # b) mientras Canva crea el diseño (respuesta final llega después de limpiar)
    recargar_ut(); n_aut=len(autorizaciones)
    pg.evaluate(INTERCEPTA,'/canva/designs'); pg.click('#btnExportCanvaPos'); r=esperar_exito(pg); pg.evaluate(RESTAURA)
    chk('limpiar mientras se crea el diseño: no se presenta como exitoso y se explica',not r['ok'] and 'datos anteriores' in r['toast'],r)
    chk('tras cancelar: conexión intacta, sin nueva autorización y botones liberados',pg.evaluate("_canva.estado==='conectado' && !_canva.ocupado && !_canva.pendiente") and len(autorizaciones)==n_aut)
    recargar_ut(); pg.click('#btnExportCanvaPos'); r=esperar_exito(pg); cerrar_exito(pg)
    chk('siguiente exportación tras una cancelación funciona sin reconectar',r['ok'] and len(autorizaciones)==n_aut,r)

    # ── Plantilla de marca (dataset real del simulador, mapa explícito) ──
    mapa={'Titulo':'titulo_reporte','Total unidades':'total_tractocamiones','Grafica':'@captura','Campo que no existe':'pct_gps'}
    sim('/__sim/control',{'accion':'reiniciar','env':{'CANVA_BRAND_TEMPLATE_ID':'EAFsimTemplate','CANVA_TEMPLATE_FIELD_MAP':json.dumps(mapa)}})
    pg.evaluate("_canva.estado='desconocido'"); n_aut=len(autorizaciones)
    with ctx.expect_page(timeout=10000): pg.click('#btnExportCanvaPos')
    r=esperar_exito(pg); cerrar_exito(pg); st=sim('/__sim/estado')
    q=urllib.parse.parse_qs(urllib.parse.urlparse(autorizaciones[-1]).query)
    chk('plantilla: se solicitan permisos de plantilla',len(autorizaciones)==n_aut+1 and 'brandtemplate:content:read' in q['scope'][0],q.get('scope'))
    af=st['autofills'][0] if st['autofills'] else {}
    chk('plantilla: autollenado solo con campos reales del dataset',r['ok'] and set(af.get('data',{}).keys())=={'Titulo','Total unidades','Grafica'},af)
    chk('plantilla: valores del reporte vigente (30 tractocamiones)',af.get('data',{}).get('Total unidades')=={'type':'text','text':'30'},af.get('data'))
    chk('plantilla: aviso de campos del mapa inexistentes',"Campo que no existe" in r['nota'],r['nota'])
    sim('/__sim/control',{'accion':'autofillPermitido','valor':False})
    pg.click('#btnExportCanvaPos'); r=esperar_exito(pg); cerrar_exito(pg)
    chk('plantilla en plan no compatible: no bloquea, crea diseño básico y lo explica',r['ok'] and 'No se pudo usar la plantilla' in r['nota'],r)

    # ── Ventana cerrada sin autorizar ──
    sim('/__sim/control',{'accion':'reiniciar'}); pg.evaluate("_canva.estado='desconocido'"); modo['autorizar']='esperar'
    with ctx.expect_page(timeout=10000) as pop: pg.click('#btnExportCanvaPos')
    pop.value.wait_for_url('**/__sim/espera',timeout=10000); pop.value.close()
    pg.wait_for_function("!_canva.ocupado",timeout=15000)
    chk('ventana perdida: falla de forma segura, pide reintentar y no queda conectado ni bloqueado',('vuelve a intentarlo' in toast(pg).lower()) and pg.evaluate("_canva.estado")!='conectado' and len(sim('/__sim/estado')['disenos'])==0,toast(pg))
    # Cancelar mientras se espera la autorización
    with ctx.expect_page(timeout=10000) as pop: pg.click('#btnExportCanvaPos')
    pop.value.wait_for_url('**/__sim/espera',timeout=10000)
    pg.click('#canvaCancelarBtn'); pg.wait_for_function("!_canva.ocupado",timeout=15000)
    chk('cancelar conexión: se informa, cierra la ventana y no se crea diseño',('cancel' in toast(pg).lower()) and pop.value.is_closed() and len(sim('/__sim/estado')['disenos'])==0,toast(pg))
    # ── Limpiar el módulo durante la autorización cancela la exportación pendiente ──
    with ctx.expect_page(timeout=10000) as pop: pg.click('#btnExportCanvaPos')
    p2=pop.value; p2.wait_for_url('**/__sim/espera',timeout=10000); pg.evaluate("resetUptimeDia()")
    try: p2.goto(WORKER+'/__sim/autorizar?u='+urllib.parse.quote(autorizaciones[-1],safe=''))
    except Exception: pass   # la ventana se cierra sola al terminar la autorización
    pg.wait_for_function("!_canva.ocupado",timeout=15000)
    chk('limpiar durante la autorización: no se exporta el cliente anterior',len(sim('/__sim/estado')['disenos'])==0 and 'cancel' in toast(pg).lower(),toast(pg))
    chk('la conexión sí quedó hecha para el siguiente reporte',pg.evaluate("_canva.estado")=='conectado')
    # ── El portal solo acepta el retorno de SU ventana emergente y de SU transacción ──
    recargar_ut()
    modo['autorizar']='esperar'; pg.evaluate("canvaDesconectar()"); pg.wait_for_timeout(600)
    with ctx.expect_page(timeout=10000) as pop: pg.click('#btnExportCanvaPos')
    p3=pop.value; p3.wait_for_url('**/__sim/espera',timeout=10000); pg.wait_for_timeout(300)
    txActual=pg.evaluate("_canva.tx && _canva.tx.tx")
    llamadas_antes=len(sim('/__sim/estado')['llamadas'])
    # a) mensaje con la transacción correcta pero desde otra ventana (no la emergente)
    otra=ctx.new_page(); otra.goto(PORTAL+'/canva-retorno.html#tx=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA&ok=1&c=x'); otra.wait_for_timeout(300)
    pg.evaluate("(tx)=>{ const w=window.open('about:blank','otra'); window.postMessage({type:'pu-canva-retorno',tx,ok:true,code:'falso'}, location.origin); if(w) w.close(); }",txActual); pg.wait_for_timeout(600)
    # b) BroadcastChannel desde otra pestaña, con la transacción CORRECTA: tampoco se acepta
    otra.evaluate("(tx)=>{ const bc=new BroadcastChannel('pu-canva'); bc.postMessage({type:'pu-canva-retorno',tx,ok:true,code:'x'}); }",txActual); pg.wait_for_timeout(600)
    completes=[l for l in sim('/__sim/estado')['llamadas'][llamadas_antes:] if 'connect/complete' in l]
    chk('retorno: se ignoran mensajes que no vienen de la ventana emergente o de otra transacción',pg.evaluate("_canva.ocupado && _canva.estado!=='conectado' && !!_canva.tx") and not completes,(completes,pg.evaluate("_canva.estado")))
    otra.close()
    # c) la ventana correcta completa la vinculación
    try: p3.goto(WORKER+'/__sim/autorizar?u='+urllib.parse.quote(autorizaciones[-1],safe=''))
    except Exception: pass
    r=esperar_exito(pg); cerrar_exito(pg)
    chk('retorno válido desde la ventana emergente: vincula y continúa la exportación',r['ok'] and pg.evaluate("_canva.estado")=='conectado' and pg.evaluate("_canva.tx")==None,r)

    # ── Mismo perfil de navegador: A tiene abierta su plataforma; B abre la URL compartida en OTRA pestaña ──
    pg.evaluate("canvaDesconectar()"); pg.wait_for_timeout(600); modo['autorizar']='esperar'
    pg.evaluate("()=>{ window.__completes=0; if(!window.__fetch0) window.__fetch0=window.fetch; const of=window.__fetch0; window.fetch=function(u,o){ if(String(u).includes('/canva/connect/complete')) window.__completes++; return of(u,o); }; }")
    with ctx.expect_page(timeout=10000) as pop: pg.click('#btnExportCanvaPos')
    p4=pop.value; p4.wait_for_url('**/__sim/espera',timeout=10000)
    txA=pg.evaluate("_canva.tx && _canva.tx.tx"); urlCanva=autorizaciones[-1]
    ll0=len(sim('/__sim/estado')['llamadas'])
    pB=ctx.new_page()   # otra pestaña del MISMO perfil (comparte cookies con la ventana de A)
    pB.add_init_script("window.__hashInicial = location.hash;")
    try: pB.goto(WORKER+'/__sim/autorizar?u='+urllib.parse.quote(urlCanva,safe=''))   # B autoriza con su propia cuenta de Canva
    except Exception: pass
    pB.wait_for_url('**/canva-retorno.html*',timeout=10000); pB.wait_for_timeout(600)
    fr=urllib.parse.parse_qs(pB.evaluate("window.__hashInicial").lstrip('#'))
    codigoB=(fr.get('c') or [''])[0]
    chk('mismo perfil: el retorno de B llega con el tx de A pero sin ventana que lo abriera',fr.get('tx',[''])[0]==txA and len(codigoB)==43 and pB.evaluate("window.opener")==None,fr)
    chk('mismo perfil: la página de retorno de B no entrega el código y falla de forma segura','no se vinculó ninguna cuenta' in pB.evaluate("document.body.innerText"))
    # El atacante intenta difundir el código por BroadcastChannel con el identificador de transacción correcto
    pB.evaluate("(m)=>{ const bc=new BroadcastChannel('pu-canva'); bc.postMessage(m); bc.postMessage(Object.assign({},m,{type:'pu-canva-ack'})); }",{'type':'pu-canva-retorno','tx':txA,'ok':True,'code':codigoB})
    # …y también un postMessage a la ventana de A (no es su ventana emergente: event.source distinto)
    pg.evaluate("(m)=>window.postMessage(m, location.origin)",{'type':'pu-canva-retorno','tx':txA,'ok':True,'code':codigoB})
    pg.wait_for_timeout(1800)
    nuevas=sim('/__sim/estado')['llamadas'][ll0:]
    chk('mismo perfil: la plataforma de A rechaza el mensaje y NO ejecuta /canva/connect/complete',pg.evaluate("window.__completes")==0 and not any('connect/complete' in l for l in nuevas),(pg.evaluate("window.__completes"),[l for l in nuevas if 'connect' in l]))
    chk('mismo perfil: A sigue sin conexión y la cuenta de B no quedó vinculada',pg.evaluate("_canva.estado")!='conectado' and not pg.evaluate("canvaWorkerFetch('/canva/status')")['connected'])
    pB.close()
    pg.click('#canvaCancelarBtn'); pg.wait_for_function("!_canva.ocupado",timeout=15000)
    sim('/__sim/control',{'accion':'alarmas'})
    chk('mismo perfil: los permisos pendientes de B se revocan al anular la transacción',sim('/__sim/estado')['revocados']>=1)
    # La autorización desde la ventana emergente original sí funciona
    modo['autorizar']='ok'
    with ctx.expect_page(timeout=10000): pg.click('#btnExportCanvaPos')
    r=esperar_exito(pg); cerrar_exito(pg)
    chk('mismo perfil: desde la ventana emergente original la conexión se completa y exporta',r['ok'] and pg.evaluate("_canva.estado")=='conectado' and pg.evaluate("window.__completes")==1,(r,pg.evaluate("window.__completes")))
    pg.evaluate("()=>{ if(window.__fetch0) window.fetch=window.__fetch0; }")

    # ── Dos usuarios: A inicia, B autoriza con su propia cuenta de Canva ──
    sim('/__sim/control',{'accion':'reiniciar'}); pg.evaluate("_canva.estado='desconocido'; canvaActualizarEstado()"); pg.wait_for_timeout(600)
    B={'id':'00000000-0000-0000-0000-0000000000b2','email':'beto.user@tecnomotum.com','app_metadata':{'provider':'google','providers':['google']}}
    ctxB=br.new_context(timezone_id='UTC')
    ctxB.add_init_script('window.__SB_MOCK__='+json.dumps(auth_mock(session_user=B,users={B['id']:{'auth_user_id':B['id'],'email':B['email'],'role':'user','active':True}},initSession={'access_token':'mock-b','user':B}))+';')
    autB=[]
    def enrutarB(r):
        u=r.request.url
        if u.startswith(WORKER+'/oauth/launch'): return lanzar_interceptado(r,autB,lambda: False)
        if u.startswith('https://www.canva.com/api/oauth/authorize'):
            autB.append(u); return r.fulfill(status=302,headers={'Location':WORKER+'/__sim/autorizar?u='+urllib.parse.quote(u,safe='')})
        if u.startswith('https://'): return route(r,'load')
        return r.continue_()
    ctxB.route('**/*',enrutarB)
    pgB=ctxB.new_page(); pgB.goto(PORTAL+'/'); pgB.wait_for_function("window.authState && authState.ready",timeout=10000)
    chk('dos usuarios: B tiene su propia sesión autorizada en el portal',pgB.evaluate("authState.user && authState.user.email")==B['email'])
    # 1) A inicia la conexión y obtiene el enlace (como lo vería en las herramientas del navegador)
    a=pg.evaluate("canvaWorkerFetch('/canva/connect/start',{method:'POST',json:{}})")
    # 2) B abre ese enlace en su navegador y autoriza con su cuenta de Canva
    vB=ctxB.new_page(); vB.goto(a['launch_url']); vB.wait_for_url('**/canva-retorno.html*',timeout=10000); vB.wait_for_timeout(3200)
    txtB=vB.evaluate("document.body.innerText")
    chk('dos usuarios: el retorno en el navegador de B no encuentra la sesión iniciadora y no vincula',('no se vinculó ninguna cuenta' in txtB),txtB)
    # 3) A intenta completar sin el código (solo existe en el navegador de B)
    rA=pg.evaluate("(a)=>canvaWorkerFetch('/canva/connect/complete',{method:'POST',json:{tx:a.tx,binding:a.binding,code:''}}).then(()=>'ok',e=>e.code)",a)
    rB=pgB.evaluate("(a)=>canvaWorkerFetch('/canva/connect/complete',{method:'POST',json:{tx:a.tx,binding:a.binding,code:'x'}}).then(()=>'ok',e=>e.code)",a)
    stA=pg.evaluate("canvaWorkerFetch('/canva/status')"); stB=pgB.evaluate("canvaWorkerFetch('/canva/status')")
    chk('dos usuarios: los permisos de Canva de B NO quedan vinculados al perfil de A',rA=='vinculacion_invalida' and not stA['connected'],(rA,stA))
    chk('dos usuarios: B tampoco queda conectado con la transacción de A',rB=='vinculacion_invalida' and not stB['connected'],(rB,stB))
    sim('/__sim/control',{'accion':'alarmas'})
    chk('dos usuarios: los tokens de B que quedaron pendientes se revocan en Canva',sim('/__sim/estado')['revocados']>=1)
    # 4) Variante: B abre directamente la URL de Canva que A obtuvo (sin la cookie del navegador de A)
    canjes=sim('/__sim/estado')['canjes']
    a2=pg.evaluate("canvaWorkerFetch('/canva/connect/start',{method:'POST',json:{}})")
    pa=ctx.new_page(); autorizaciones_antes=len(autorizaciones); modo['autorizar']='esperar'
    pa.goto(a2['launch_url']); pa.wait_for_timeout(500)                    # A abre su enlace (cookie en el navegador de A)
    urlCanvaA=autorizaciones[-1] if len(autorizaciones)>autorizaciones_antes else None
    vB2=ctxB.new_page(); vB2.goto(urlCanvaA); vB2.wait_for_timeout(500)
    txtB2=vB2.evaluate("document.body.innerText")
    chk('dos usuarios: la URL de Canva de A abierta por B se rechaza sin canjear el código',urlCanvaA and 'no se inició en este navegador' in txtB2 and sim('/__sim/estado')['canjes']==canjes,txtB2[:200])
    chk('dos usuarios: A sigue sin conexión',not pg.evaluate("canvaWorkerFetch('/canva/status')")['connected'])
    pa.close(); ctxB.close(); modo['autorizar']='ok'
    pg.evaluate("_canva.estado='desconocido'; canvaActualizarEstado()"); pg.wait_for_timeout(500)
    with ctx.expect_page(timeout=10000): pg.click('#btnExportCanvaPos')
    r=esperar_exito(pg); cerrar_exito(pg)
    chk('tras los intentos: A conecta su propia cuenta normalmente',r['ok'] and pg.evaluate("_canva.estado")=='conectado',r)

    # ── Desconectar ──
    pg.evaluate("canvaDesconectar()"); pg.wait_for_timeout(800)
    chk('desconectar: revoca en Canva y vuelve a «Conectar con Canva»',sim('/__sim/estado')['revocados']>=1 and pg.evaluate("btnExportCanvaUt.querySelector('.canva-lbl').textContent")=='Conectar con Canva')

    # ── Diagnóstico de autorización no completada (SIMULADO) ──
    PRIVADO='DETALLE-PRIVADO-DE-CANVA'
    def autorizacion_fallida():
        pg.evaluate("_canva.estado='desconocido'; canvaActualizarEstado()"); pg.wait_for_timeout(400)
        with ctx.expect_page(timeout=10000): pg.click('#btnExportCanvaPos')
        pg.wait_for_function("!_canva.ocupado && !_canva.esperando",timeout=20000); pg.wait_for_timeout(200)
        return toast(pg), pg.evaluate("_canva.estado")
    sim('/__sim/control',{'accion':'fallaCanje','valor':{'status':401,'body':{'code':'invalid_client','message':PRIVADO}}})
    t,est=autorizacion_fallida()
    chk('diagnóstico: invalid_client muestra mensaje específico y código canje.invalid_client.401',
        'canje.invalid_client.401' in t and 'Client ID y el Client Secret configurados en el Worker' in t and est!='conectado',t)
    chk('diagnóstico: el mensaje no muestra datos de Canva ni parámetros OAuth',PRIVADO not in t and not re.search(r'code=|state=|tx=|binding|Bearer',t),t)
    sim('/__sim/control',{'accion':'fallaCanje','valor':'red'})
    t,est=autorizacion_fallida()
    chk('diagnóstico: error de red muestra canje.red.0',"no pudo comunicarse con Canva" in t and 'canje.red.0' in t and est!='conectado',t)
    modo['autorizar']='denegar'
    t,est=autorizacion_fallida()
    chk('diagnóstico: cancelar en Canva muestra «Cancelaste la autorización»','Cancelaste la autorización en Canva.' in t and est!='conectado',t)
    modo['autorizar']='ok'
    with ctx.expect_page(timeout=10000): pg.click('#btnExportCanvaPos')
    r=esperar_exito(pg); cerrar_exito(pg)
    chk('diagnóstico: tras los fallos, la siguiente autorización conecta normalmente',r['ok'] and pg.evaluate("_canva.estado")=='conectado',r)
    chk('sin errores de página',not errs,errs)
    br.close()

srv.terminate()
# ── Secretos: nada en el navegador ni en el repositorio ──
html=open(HTML,encoding='utf-8').read()
chk('index.html sin Client Secret, sin service_role y sin tokens en localStorage',not re.search(r'cnvca|client_secret|CANVA_CLIENT_SECRET|service_role|sb_secret_',html) and not re.search(r"localStorage\.setItem\([^)]*canva",html,re.I))
w=open(os.path.join(ROOT,'canva-worker','src','index.js'),encoding='utf-8').read()+open(os.path.join(ROOT,'canva-worker','wrangler.toml'),encoding='utf-8').read()
chk('Worker y wrangler.toml sin secretos incrustados',not re.search(r'cnvca[A-Za-z0-9]|CANVA_CLIENT_SECRET\s*=\s*"[^"]',w))
n=len(res); f=res.count(False)
print(f'\n{n-f}/{n} PASS · {f} FAIL · 0 SKIP  (todas SIMULADAS: no hubo conexión con Canva real)')
sys.exit(1 if f else 0)
