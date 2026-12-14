"""Capturas de todas las pantallas en modo claro y oscuro (revisión visual y vista previa del PR #29).
Datos 100 % sintéticos (Supabase simulado). No forma parte de la regresión: genera imágenes PNG.
Uso: UT_LIBS=... python3 tests/capturas_tema.py [index.html] [carpeta_salida] [temas: claro,oscuro|actual] [anchos: escritorio,tableta,movil]"""
import os, sys, json
from playwright.sync_api import sync_playwright
from harness import HTML_DEFAULT, FIX, auth_mock, route

HTML = sys.argv[1] if len(sys.argv) > 1 else HTML_DEFAULT
OUT = sys.argv[2] if len(sys.argv) > 2 else '/tmp/capturas_tema'
TEMAS = (sys.argv[3] if len(sys.argv) > 3 else 'claro,oscuro').split(',')
ANCHOS = (sys.argv[4] if len(sys.argv) > 4 else 'escritorio,tableta,movil').split(',')
SOLO = set((sys.argv[5] if len(sys.argv) > 5 else '').split(',')) - {''}
def quiero(n): return not SOLO or any(x in n for x in SOLO)
VP = {'escritorio': {'width': 1366, 'height': 900}, 'tableta': {'width': 820, 'height': 1180}, 'movil': {'width': 390, 'height': 844}}
TEMA_LS = {'claro': 'light', 'oscuro': 'dark'}
DATOS = dict(rnSintetico={'n': 120}, acSintetico={'n': 120}, equiposSintetico={'nT': 200, 'nU': 180, 'relleno': True},
             eqServidor=True, eqDerivados=True)
os.makedirs(OUT, exist_ok=True)


def abrir(p, vp, tema, sesion=True):
    b = p.chromium.launch()
    pg = b.new_page(viewport=vp, timezone_id='America/Mexico_City')
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.route('**/*', lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    cfg = auth_mock(**DATOS) if sesion else auth_mock(session_user=None)
    pg.add_init_script('window.__SB_MOCK__=' + json.dumps(cfg) + ';')
    if tema in TEMA_LS:
        pg.add_init_script("try{localStorage.setItem('pu-tema','%s')}catch(e){}" % TEMA_LS[tema])
    pg.goto('file://' + os.path.abspath(HTML))
    pg.wait_for_timeout(700)
    pg.wait_for_function("window.authState && authState.ready", timeout=8000)
    pg.wait_for_timeout(500)
    return b, pg, errs


def foto(pg, nombre, completa=False):
    if not quiero(nombre): return
    pg.wait_for_timeout(450)
    pg.screenshot(path=os.path.join(OUT, nombre + '.png'), full_page=completa)


def modulo(pg, m):
    if pg.evaluate("document.getElementById('appRoot').classList.contains('show')"): pg.evaluate("homeReturn()")
    else: pg.evaluate("homeGoToMenu()")
    pg.wait_for_timeout(600)
    pg.evaluate(f"homeOpenModule('{m}')"); pg.wait_for_timeout(1600)


with sync_playwright() as p:
    for tema in TEMAS:
        for an in ANCHOS:
            vp = VP[an]; pre = f'{tema}_{an}_'
            b, pg, errs = abrir(p, vp, tema, sesion=False)
            pg.wait_for_selector('#authGoogleBtn', state='visible', timeout=8000)
            foto(pg, pre + '01_acceso')
            pg.evaluate("(()=>{const m=document.getElementById('authMsg');m.textContent='Tu cuenta no está autorizada para acceder al portal. Solicita acceso a un administrador.';m.className='auth-msg show'})()")
            foto(pg, pre + '01b_acceso_error'); b.close()

            b, pg, errs = abrir(p, vp, tema)
            foto(pg, pre + '02_bienvenida')
            pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(700)
            foto(pg, pre + '03_menu')
            for m, n in (('reno', '06_renovaciones'), ('acc', '07_accesorios'), ('imei', '08_equipos')):
                modulo(pg, m); pg.wait_for_timeout(900); foto(pg, pre + n, completa=(an != 'escritorio'))
            modulo(pg, 'pos')
            pg.set_input_files('#fileInputUnidades', FIX + 'dia_unidades.xlsx'); pg.wait_for_timeout(700)
            pg.set_input_files('#fileInputPosiciones', FIX + 'dia_posiciones.xlsx'); pg.wait_for_timeout(1500)
            foto(pg, pre + '04_uptime_dia', completa=True)
            modulo(pg, 'uptime')
            pg.set_input_files('#utFileInput', FIX + 'UT_40veh_sintetico.xlsx'); pg.wait_for_timeout(2500)
            foto(pg, pre + '05_uptime_mensual', completa=True)
            pg.evaluate("homeReturn()"); pg.wait_for_timeout(700)
            pg.evaluate("homeOpenModule('admin')"); pg.wait_for_timeout(1800)
            foto(pg, pre + '09_admin', completa=True)
            pg.evaluate("()=>{umConfirm('Publicar nueva versión','Se publicarán juntos los dos archivos seleccionados. La versión vigente no cambia hasta completar la verificación.','Publicar');}")
            pg.wait_for_timeout(400); foto(pg, pre + '10_confirmacion')
            if errs: print('ERRORES JS', tema, an, errs[:3])
            b.close()
            print('ok', tema, an)
