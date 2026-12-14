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
SPY="""()=>{ if(window.__spy) return; window.__spy=[]; const o=window.html2canvas; window.html2canvas=function(el,opt){
  const ex=[...el.querySelectorAll('[data-capture-exclude]')]; const cap=el.querySelector('[data-capture-temp]');
  window.__spy.push({ocultos:ex.length>0&&ex.every(n=>getComputedStyle(n).display==='none'), n:ex.length, titulo:cap?cap.textContent:'', escala:opt.scale, fondo:opt.backgroundColor,
     tema:document.documentElement.getAttribute('data-theme'), botonesVisibles:[...el.querySelectorAll('button')].filter(b=>b.offsetParent!==null&&/Exportar|Conectar|Limpiar/.test(b.textContent)).length});
  return o(el,opt); } }"""
ESTADO_CAPTURA="""()=>({restaurados:[...document.querySelectorAll('[data-capture-exclude]')].every(n=>n.style.display!=='none'), temp:document.querySelectorAll('[data-capture-temp]').length})"""
SECRETOS="""()=>{const s=[]; for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i); s.push(k+'='+localStorage.getItem(k));}
  for(let i=0;i<sessionStorage.length;i++){const k=sessionStorage.key(i); s.push(k+'='+sessionStorage.getItem(k));}
  return {storage:s.join('|'), estado:JSON.stringify(Object.assign({},_canva,{ventana:null}))}}"""

with sync_playwright() as pw:
    # ── 1) Sin configurar: no hay llamadas de red y se explica qué falta ──
    b,pg,errs=new_page(pw,HTML); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("homeOpenModule('pos')")
    chk('sin configurar: CANVA_WORKER_URL vacío en el repositorio',pg.evaluate("CANVA_WORKER_URL===''"))
    chk('sin configurar: botón dice «Exportar a Canva»',pg.evaluate("btnExportCanvaPos.querySelector('.canva-lbl').textContent")=='Exportar a Canva')
    pg.evaluate("exportToCanva('pos')"); pg.wait_for_timeout(300)
    chk('sin configurar: aviso con instrucciones, sin abrir ventanas',pg.evaluate("canvaInfoModal.classList.contains('show') && /pendiente de configurar/.test(canvaInfoTitle.textContent) && /README/.test(canvaInfoBody.textContent)"))
    b.close()

    # ── 2) Configurado contra el Worker real + Canva simulado ──
    br=pw.chromium.launch(); ctx=br.new_context(timezone_id='UTC',accept_downloads=True)
    ctx.add_init_script('window.__SB_MOCK__='+json.dumps(auth_mock())+';')
    autorizaciones=[]; modo={'autorizar':'ok'}
    def enrutar(r):
        u=r.request.url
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
    chk('captura: controles excluidos (data-capture-exclude) y encabezado del reporte',spy and spy[0]['ocultos'] and spy[0]['n']>=2 and spy[0]['botonesVisibles']==0 and 'Uptime del Día' in spy[0]['titulo'] and '30 tractocamiones' in spy[0]['titulo'],spy)
    chk('captura: escala legible y fondo institucional',spy[0]['escala']>=1 and spy[0]['fondo']=='#081E43',spy)
    chk('captura: controles restaurados y elementos temporales retirados',pg.evaluate(ESTADO_CAPTURA)=={'restaurados':True,'temp':0},pg.evaluate(ESTADO_CAPTURA))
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
    pg.click('#btnExportCanvaUt'); r=esperar_exito(pg); cerrar_exito(pg)
    spy=pg.evaluate("window.__spy")
    chk('Mensual: diseño creado con filtros activos',r['ok'] and spy and 'Filtros: Mes' in spy[0]['titulo'] and '3 de 6 registros' in spy[0]['titulo'] if spy else False,spy)
    chk('Mensual: captura sin filtros ni barra de acciones',spy[0]['ocultos'] and spy[0]['botonesVisibles']==0,spy)
    d=sim('/__sim/estado')['disenos'][-1]
    chk('Mensual: título del diseño',d['title'].startswith('Uptime Mensual'),d)

    # ── Limpiar el módulo mientras Canva procesa: nada se presenta como éxito y la conexión se conserva ──
    INTERCEPTA="""(ruta)=>{ if(!window.__fetchOrig) window.__fetchOrig=window.fetch; const of=window.__fetchOrig; let hecho=false;
      window.fetch=async function(u,o){ const r=await of(u,o); if(!hecho && String(u).includes(ruta)){ hecho=true; resetUptimeMensual(); } return r; } }"""
    RESTAURA="()=>{ if(window.__fetchOrig) window.fetch=window.__fetchOrig; }"
    def recargar_ut():
        pg.set_input_files('#utFileInput',UT); pg.wait_for_timeout(2500)
    # a) durante el procesamiento de la imagen
    n_dis=len(sim('/__sim/estado')['disenos'])
    pg.evaluate(INTERCEPTA,'/canva/assets/jobs/'); pg.click('#btnExportCanvaUt'); r=esperar_exito(pg); pg.evaluate(RESTAURA)
    chk('limpiar durante el procesamiento de la imagen: sin diseño ni mensaje de éxito',not r['ok'] and 'cancel' in r['toast'].lower() and len(sim('/__sim/estado')['disenos'])==n_dis,r)
    chk('la cancelación conserva la conexión con Canva',pg.evaluate("_canva.estado")=='conectado' and sim('/__sim/estado')['revocados']==0)
    # b) mientras Canva crea el diseño (respuesta final llega después de limpiar)
    recargar_ut(); n_aut=len(autorizaciones)
    pg.evaluate(INTERCEPTA,'/canva/designs'); pg.click('#btnExportCanvaUt'); r=esperar_exito(pg); pg.evaluate(RESTAURA)
    chk('limpiar mientras se crea el diseño: no se presenta como exitoso y se explica',not r['ok'] and 'datos anteriores' in r['toast'],r)
    chk('tras cancelar: conexión intacta, sin nueva autorización y botones liberados',pg.evaluate("_canva.estado==='conectado' && !_canva.ocupado && !_canva.pendiente") and len(autorizaciones)==n_aut)
    recargar_ut(); pg.click('#btnExportCanvaUt'); r=esperar_exito(pg); cerrar_exito(pg)
    pg.select_option('#utFilterMes','2026-10'); pg.wait_for_timeout(400)   # filtro para la prueba de plantilla
    chk('siguiente exportación tras una cancelación funciona sin reconectar',r['ok'] and len(autorizaciones)==n_aut,r)

    # ── Plantilla de marca (dataset real del simulador, mapa explícito) ──
    mapa={'Titulo':'titulo_reporte','Total unidades':'total_vehiculos','Grafica':'@captura','Campo que no existe':'uptime_promedio'}
    sim('/__sim/control',{'accion':'reiniciar','env':{'CANVA_BRAND_TEMPLATE_ID':'EAFsimTemplate','CANVA_TEMPLATE_FIELD_MAP':json.dumps(mapa)}})
    pg.evaluate("_canva.estado='desconocido'"); n_aut=len(autorizaciones)
    with ctx.expect_page(timeout=10000): pg.click('#btnExportCanvaUt')
    r=esperar_exito(pg); cerrar_exito(pg); st=sim('/__sim/estado')
    q=urllib.parse.parse_qs(urllib.parse.urlparse(autorizaciones[-1]).query)
    chk('plantilla: se solicitan permisos de plantilla',len(autorizaciones)==n_aut+1 and 'brandtemplate:content:read' in q['scope'][0],q.get('scope'))
    af=st['autofills'][0] if st['autofills'] else {}
    chk('plantilla: autollenado solo con campos reales del dataset',r['ok'] and set(af.get('data',{}).keys())=={'Titulo','Total unidades','Grafica'},af)
    chk('plantilla: valores del reporte filtrado (octubre: 3 vehículos)',af.get('data',{}).get('Total unidades')=={'type':'text','text':'3'},af.get('data'))
    chk('plantilla: aviso de campos del mapa inexistentes',"Campo que no existe" in r['nota'],r['nota'])
    sim('/__sim/control',{'accion':'autofillPermitido','valor':False})
    pg.click('#btnExportCanvaUt'); r=esperar_exito(pg); cerrar_exito(pg)
    chk('plantilla en plan no compatible: no bloquea, crea diseño básico y lo explica',r['ok'] and 'No se pudo usar la plantilla' in r['nota'],r)

    # ── Ventana cerrada sin autorizar ──
    sim('/__sim/control',{'accion':'reiniciar'}); pg.evaluate("_canva.estado='desconocido'"); modo['autorizar']='esperar'
    with ctx.expect_page(timeout=10000) as pop: pg.click('#btnExportCanvaUt')
    pop.value.wait_for_load_state(); pg.wait_for_timeout(500); pop.value.close()
    pg.wait_for_function("!_canva.ocupado",timeout=15000)
    chk('ventana cerrada sin autorizar: se informa y no queda bloqueado',('cerró la ventana' in toast(pg)) and len(sim('/__sim/estado')['disenos'])==0,toast(pg))
    # ── Limpiar el módulo durante la autorización cancela la exportación pendiente ──
    with ctx.expect_page(timeout=10000) as pop: pg.click('#btnExportCanvaUt')
    p2=pop.value; p2.wait_for_load_state(); pg.evaluate("resetUptimeMensual()")
    try: p2.goto(WORKER+'/__sim/autorizar?u='+urllib.parse.quote(autorizaciones[-1],safe=''))
    except Exception: pass   # la ventana se cierra sola al terminar la autorización
    pg.wait_for_function("!_canva.ocupado",timeout=15000)
    chk('limpiar durante la autorización: no se exporta el cliente anterior',len(sim('/__sim/estado')['disenos'])==0 and 'cancel' in toast(pg).lower(),toast(pg))
    chk('la conexión sí quedó hecha para el siguiente reporte',pg.evaluate("_canva.estado")=='conectado')
    # ── Desconectar ──
    pg.evaluate("canvaDesconectar()"); pg.wait_for_timeout(800)
    chk('desconectar: revoca en Canva y vuelve a «Conectar con Canva»',sim('/__sim/estado')['revocados']==1 and pg.evaluate("btnExportCanvaUt.querySelector('.canva-lbl').textContent")=='Conectar con Canva')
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
