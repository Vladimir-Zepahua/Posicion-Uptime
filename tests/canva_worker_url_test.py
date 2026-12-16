"""Configuración de la URL real del Worker de Canva y verificación de su disponibilidad.
Todas las respuestas del Worker son SIMULADAS con Playwright (no se contacta Cloudflare ni Canva):
se comprueba que el portal reconoce la URL, verifica /health antes de exportar y muestra los
requisitos pendientes o el error real, sin dar por buena una conexión no verificada.
Uso: TZ=UTC python tests/canva_worker_url_test.py [ruta_index.html]"""
import sys, os, re, json
from playwright.sync_api import sync_playwright
from harness import new_page, HTML_DEFAULT
HTML = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else HTML_DEFAULT)
URL = 'https://posicion-uptime-canva.vladimirzepahua.workers.dev'
res = []
def chk(n, c, d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + '[SIMULADO] ' + n, '' if c else str(d)[:500])

src = open(HTML, encoding='utf-8').read()
chk('index.html define exactamente la URL del Worker', src.count("var CANVA_WORKER_URL = '" + URL + "';") == 1)
chk('no quedan secretos ni tokens en index.html', not re.search(r'cnvca|CANVA_CLIENT_SECRET|service_role|sb_secret_|TOKEN_ENC_KEY', src))

ESTADO = "()=>({abierto:canvaInfoModal.classList.contains('show'), titulo:canvaInfoTitle.textContent, cuerpo:canvaInfoBody.textContent, ocupado:_canva.ocupado, estado:_canva.estado, toast:document.getElementById('toastTxt').textContent})"

with sync_playwright() as pw:
    b, pg, errs = new_page(pw, HTML)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(400); pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(300)
    info = pg.evaluate("({conf:canvaConfigurado(), base:canvaWorkerBase(), origin:canvaWorkerOrigin(), url:CANVA_WORKER_URL})")
    chk('canvaConfigurado() reconoce la URL del Worker', info['conf'] is True and info['base'] == URL and info['origin'] == URL, info)
    chk('variantes no válidas no se aceptan (http externo, texto, javascript:)', pg.evaluate("""(()=>{const o=CANVA_WORKER_URL; const r=['http://posicion-uptime-canva.vladimirzepahua.workers.dev','posicion-uptime-canva','javascript:alert(1)','https://a b.dev'].map(u=>{CANVA_WORKER_URL=u;return canvaConfigurado()}); CANVA_WORKER_URL=o; return r.every(x=>!x)})()"""))

    modo = {'v': 'abort'}; peticiones = []
    def worker(r):
        u = r.request.url; peticiones.append(r.request.method + ' ' + u.replace(URL, ''))
        cors = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-Asset-Name', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS'}
        if r.request.method == 'OPTIONS': return r.fulfill(status=204, headers=cors)
        m = modo['v']
        if m == 'abort': return r.abort()
        if u.endswith('/health'):
            if m == 'portal': return r.fulfill(status=200, headers=cors, content_type='text/html', body='<!doctype html><title>MOTUM CX</title><p>Continuar con Google</p>')
            if m == 'pendiente': return r.fulfill(status=200, headers=cors, content_type='application/json', body=json.dumps({'ok': False, 'falta_configurar': ['CANVA_CLIENT_ID', 'CANVA_CLIENT_SECRET', 'CANVA_RETURN_URL (página canva-retorno.html en un origen de ALLOWED_ORIGINS)'], 'plantilla': False}))
            return r.fulfill(status=200, headers=cors, content_type='application/json', body=json.dumps({'ok': True, 'falta_configurar': [], 'plantilla': False}))
        if u.endswith('/canva/status'):
            if m == 'status503': return r.fulfill(status=503, headers=cors, content_type='application/json', body=json.dumps({'error': 'worker_sin_configurar', 'message': 'El Worker de Canva no está configurado: falta OAUTH_TX (enlace de Durable Object).'}))
            return r.fulfill(status=200, headers=cors, content_type='application/json', body=json.dumps({'connected': False, 'plantilla': False}))
        if u.endswith('/canva/connect/start'):
            return r.fulfill(status=403, headers=cors, content_type='application/json', body=json.dumps({'error': 'usuario_no_autorizado', 'message': 'Tu cuenta no está autorizada para usar esta aplicación.'}))
        return r.fulfill(status=404, headers=cors, content_type='application/json', body='{"error":"no_encontrado"}')
    pg.route(URL + '/**', worker)
    pg.evaluate("()=>{ lastUnits=[{gpsNA:false,gpsOk:true,camNA:false,camOk:true},{gpsNA:false,gpsOk:false,camNA:true,camOk:false}]; _canva.estado='desconocido'; }")
    # Esta prueba verifica el Worker (/health, /canva/status, autorización); ningún escenario llega a la captura.
    # Se simula que la vista tiene las dos gráficas de distribución (la captura se prueba en canva_captura_test.py).
    pg.evaluate("()=>{ window.canvaGraficasDisponibles = function(){ return true; }; }")

    def exportar():
        pg.evaluate("()=>{ canvaInfoModal.classList.remove('show'); _canvaSalud={t:0,r:null}; }")
        with pg.context.expect_page(timeout=5000) as pop:
            pg.evaluate("exportToCanva('pos')")
        pg.wait_for_function("!_canva.ocupado", timeout=15000); pg.wait_for_timeout(300)
        return pop.value, pg.evaluate(ESTADO)

    # a) Worker no alcanzable (red, caído o CORS)
    modo['v'] = 'abort'; pop, e = exportar()
    chk('Worker no alcanzable: aviso con la URL y el origen a autorizar en ALLOWED_ORIGINS', e['abierto'] and e['titulo'] == 'No fue posible contactar el Worker de Canva' and URL in e['cuerpo'] and 'ALLOWED_ORIGINS' in e['cuerpo'], e)
    chk('Worker no alcanzable: se cierra la ventana emergente y no se marca como conectado', pop.is_closed() and not e['ocupado'] and e['estado'] != 'conectado', e)
    # b) La URL sirve otro contenido (por ejemplo el portal)
    modo['v'] = 'portal'; pop, e = exportar()
    chk('URL con otro contenido: indica que no responde como el Worker de Canva (carpeta canva-worker)', e['abierto'] and 'no como el Worker de Canva' in e['cuerpo'] and 'canva-worker' in e['cuerpo'] and pop.is_closed(), e)
    # c) Worker desplegado con configuración pendiente
    modo['v'] = 'pendiente'; pop, e = exportar()
    chk('configuración pendiente: lista exacta de lo que falta según /health', e['abierto'] and e['titulo'] == 'Integración con Canva: configuración pendiente' and all(x in e['cuerpo'] for x in ['CANVA_CLIENT_ID', 'CANVA_CLIENT_SECRET', 'CANVA_RETURN_URL']), e)
    chk('configuración pendiente: no inicia la autorización', not any('/canva/connect/start' in p for p in peticiones) and pop.is_closed(), peticiones)
    # d) /health correcto pero el Worker rechaza por configuración: se muestra el mensaje real
    modo['v'] = 'status503'; pop, e = exportar()
    chk('mensaje real del Worker (503) visible, sin ocultarlo', e['abierto'] and 'OAUTH_TX' in e['cuerpo'], e)
    # e) Errores legítimos de autorización no se enmascaran
    modo['v'] = 'ok'; pop, e = exportar()
    chk('usuario no autorizado: se muestra el error real del Worker y no queda conectado', 'no está autorizada' in e['toast'] and e['estado'] != 'conectado' and any('/canva/connect/start' in p for p in peticiones), e)
    chk('la verificación usa /health antes de cualquier otra llamada', [p for p in peticiones if not p.startswith('OPTIONS')][0] == 'GET /health', peticiones[:3])
    chk('todas las llamadas al Worker fueron interceptadas (sin red real)', all(p.split(' ')[1].startswith('/') for p in peticiones), peticiones)
    chk('sin errores de página', not errs, errs)
    b.close()

n = len(res); f = res.count(False)
print(f'\n{n-f}/{n} PASS · {f} FAIL · 0 SKIP  (respuestas del Worker SIMULADAS; sin conexión con Cloudflare ni Canva reales)')
sys.exit(1 if f else 0)
