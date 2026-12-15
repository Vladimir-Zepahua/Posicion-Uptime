import json,glob,os
HERE=os.path.dirname(os.path.abspath(__file__))
HTML_DEFAULT=os.environ.get('UT_HTML',os.path.join(HERE,'..','index.html'))
FIX=os.environ.get('UT_FIXTURES',os.path.join(HERE,'fixtures'))+os.sep
os.makedirs(FIX,exist_ok=True)
from playwright.sync_api import sync_playwright
LIBS=os.environ.get('UT_LIBS','')  # carpeta node_modules local opcional; vacío = CDN
MAP={'xlsx.full.min.js':'xlsx/dist/xlsx.full.min.js','chart.umd.min.js':'chart.js/dist/chart.umd.js','chart.umd.js':'chart.js/dist/chart.umd.js','html2canvas.min.js':'html2canvas/dist/html2canvas.min.js','jspdf.umd.min.js':'jspdf/dist/jspdf.umd.min.js','dexie.min.js':'dexie/dist/dexie.min.js'}
EXCELJS=('exceljs.min.js','exceljs/dist/exceljs.min.js')
# Los CDN responden con CORS (las etiquetas usan crossorigin="anonymous" para la integridad SRI).
CORS={'Access-Control-Allow-Origin':'*'}
def _supabase(r):
    return r.fulfill(path=MOCK_JS,content_type='application/javascript',headers=CORS)
_CX_LOGO=None
def _cx_logo():
    # Logotipo del portal CX (Google Drive) sin red: el mismo archivo que index.html integra como respaldo.
    global _CX_LOGO
    if _CX_LOGO is None:
        import re,base64
        try:
            m=re.search(r"var CX_LOGO_RESPALDO = 'data:image/png;base64,([A-Za-z0-9+/=]+)'",open(HTML_DEFAULT,encoding='utf-8').read())
            _CX_LOGO=base64.b64decode(m.group(1)) if m else b''
        except Exception: _CX_LOGO=b''
    return _CX_LOGO
def route(r,exceljs='abort'):
    u=r.request.url
    if '@supabase/supabase-js' in u: return _supabase(r)   # Supabase simulado (sin red)
    if u.startswith('https://posicion-uptime-canva.vladimirzepahua.workers.dev/'):
        # Worker de Canva SIMULADO para las pruebas: nunca se contacta el Worker real. /health responde
        # «configuración pendiente» para que el portal no intente autorizar ni exportar.
        h={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'Authorization, Content-Type, X-Asset-Name','Access-Control-Allow-Methods':'GET, POST, OPTIONS'}
        if r.request.method=='OPTIONS': return r.fulfill(status=204,headers=h)
        if u.split('?')[0].endswith('/health'):
            return r.fulfill(status=200,headers=h,content_type='application/json',body='{"ok":false,"falta_configurar":["entorno de pruebas: Worker simulado"],"plantilla":false}')
        return r.fulfill(status=200,headers=h,content_type='application/json',body='{"connected":false,"plantilla":false}')
    if u.startswith('https://drive.google.com/uc?export=view&id='):   # logotipo del portal CX
        b=_cx_logo()
        return r.fulfill(status=200,body=b,content_type='image/png') if b else r.fulfill(status=404,body='')
    if u.endswith(EXCELJS[0]):   # ExcelJS se carga bajo demanda: 'abort' (respaldo SheetJS) o 'load'
        if exceljs=='abort': return r.abort()
        if LIBS: return r.fulfill(path=os.path.join(LIBS,EXCELJS[1]),content_type='application/javascript',headers=CORS)
        return r.continue_()
    for k,v in MAP.items():
        if LIBS and u.endswith(k): return r.fulfill(path=os.path.join(LIBS,v),content_type='application/javascript',headers=CORS)
    return r.continue_() if not LIBS else r.abort()
MOCK_JS=os.path.join(os.path.dirname(os.path.abspath(__file__)),'mock_supabase.js') if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)),'mock_supabase.js')) else '/home/claude/work/repo/tests/mock_supabase.js'
SUPERADMIN={'id':'00000000-0000-0000-0000-000000000001','email':'vladimirzepahua@tecnomotum.com','app_metadata':{'provider':'google','providers':['google']}}
def auth_mock(session_user=SUPERADMIN,users=None,**extra):
    """Configuración del Supabase simulado. Por defecto: sesión válida del SuperAdministrador."""
    u=users if users is not None else {SUPERADMIN['id']:{'auth_user_id':SUPERADMIN['id'],'email':SUPERADMIN['email'],'role':'superadmin','active':True}}
    cfg={'initSession':({'access_token':'mock','user':session_user} if session_user else None),'users':u}; cfg.update(extra); return cfg
def new_page(p,html,exceljs='abort',console=None,auth='default'):
    import os
    b=p.chromium.launch(); pg=b.new_page(timezone_id=os.environ.get('TZ_TEST','UTC'),accept_downloads=True); errs=[]
    pg.on('pageerror',lambda e:errs.append(str(e)))
    if console is not None: pg.on('console',lambda m: console.append(m.text) if m.type=='error' else None)
    pg.route('**/*',lambda r: route(r,exceljs) if r.request.url.startswith('https://') else r.continue_())
    if auth is not None:
        import json as _j
        cfg=auth_mock() if auth=='default' else auth
        pg.add_init_script('window.__SB_MOCK__='+_j.dumps(cfg)+';')
    pg.goto('file://'+os.path.abspath(html)); pg.wait_for_timeout(800)
    if auth is not None:
        try: pg.wait_for_function("window.authState && authState.ready", timeout=8000)
        except Exception: pass
    return b,pg,errs
if __name__=='__main__':
    with sync_playwright() as p:
        b,pg,errs=new_page(p,HTML_DEFAULT)
        print(errs)
        print(pg.evaluate("""()=>({u:!!document.getElementById('fileInputUnidades'),vis:getComputedStyle(document.getElementById('dzBothReady')).display,
         fns:['goTo','showPage','showModule','homeGoToMenu','navTo','showSection'].filter(f=>typeof window[f]==='function'),
         btns:[...document.querySelectorAll('[onclick]')].map(e=>e.getAttribute('onclick')).filter(o=>/show|go|nav|open/i.test(o)).slice(0,25)})"""))
        b.close()
