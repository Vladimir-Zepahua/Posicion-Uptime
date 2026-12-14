"""Instantánea de estilos calculados de todas las pantallas (PR #29) para verificar refactorizaciones de CSS.
Uso: python3 tests/tools/snapshot_estilos.py index.html salida.json claro|oscuro
     python3 tests/tools/snapshot_estilos.py --diff a.json b.json"""
import os, sys, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
if sys.argv[1] == '--diff':
    A = json.load(open(sys.argv[2])); B = json.load(open(sys.argv[3])); n = 0
    for scr in A:
        a, b = A[scr], B.get(scr, {})
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                n += 1
                if n <= 60:
                    da, db = a.get(k) or {}, b.get(k) or {}
                    print(scr, k[:100], {p: (da.get(p), db.get(p)) for p in set(da) | set(db) if da.get(p) != db.get(p)})
    print('DIFERENCIAS', n); sys.exit(1 if n else 0)
from playwright.sync_api import sync_playwright
from harness import auth_mock, route, FIX
HTML, OUT, TEMA = sys.argv[1], sys.argv[2], {'claro': 'light', 'oscuro': 'dark'}[sys.argv[3]]
PROPS = ['color', 'background-color', 'background-image', 'border-top-color', 'border-bottom-color', 'border-left-color', 'border-right-color',
         'border-top-width', 'border-left-width', 'border-top-style', 'border-radius', 'box-shadow', 'font-size', 'font-weight', 'letter-spacing', 'text-transform',
         'padding-top', 'padding-left', 'padding-bottom', 'padding-right', 'margin-top', 'margin-bottom', 'margin-left', 'display', 'gap', 'grid-template-columns',
         'align-items', 'justify-content', 'text-align', 'line-height', 'height', 'max-height', 'min-width', 'overflow-y', 'position', 'opacity', 'outline-color']
JS = """(props)=>{const r={};const all=document.querySelectorAll('body *');let i=0;
  for(const e of all){i++;if(e.closest('svg')&&e.tagName.toLowerCase()!=='svg')continue;const cs=getComputedStyle(e);if(cs.display==='none')continue;
    if(!e.getClientRects().length && cs.position!=='fixed')continue;
    let k=e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+(e.classList.length?'.'+[...e.classList].filter(c=>!/^(active|show|visible|leaving)$/.test(c)).join('.'):'');
    let p=e.parentElement,d=0;while(p&&p!==document.body&&d<3){k=(p.id?'#'+p.id:p.tagName.toLowerCase()+(p.classList.length?'.'+p.classList[0]:''))+'>'+k;p=p.parentElement;d++}
    const idx=[...e.parentElement.children].indexOf(e);k+=':'+idx;
    if(r[k])continue;const o={};for(const q of props)o[q]=cs.getPropertyValue(q).replace(/\\s+/g,' ');r[k]=o}return r}"""
res = {}
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1366, 'height': 900}, timezone_id='America/Mexico_City')
    pg.route('**/*', lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(rnSintetico={'n': 40}, acSintetico={'n': 40}, equiposSintetico={'nT': 60, 'nU': 50, 'relleno': True}, eqServidor=True, eqDerivados=True)) + ';')
    pg.add_init_script("localStorage.setItem('pu-tema','%s');window.__noAnim=1;" % TEMA)
    pg.add_init_script("document.addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');s.textContent='*,*::before,*::after{animation:none!important;transition:none!important}';document.head.appendChild(s)})")
    pg.goto('file://' + os.path.abspath(HTML)); pg.wait_for_timeout(800); pg.wait_for_function("authState.ready")
    def snap(tag): pg.wait_for_timeout(300); res[tag] = pg.evaluate(JS, PROPS)
    snap('bienvenida'); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(700); snap('menu')
    def mod(m):
        if pg.evaluate("appRoot.classList.contains('show')"): pg.evaluate("homeReturn()")
        else: pg.evaluate("homeGoToMenu()")
        pg.wait_for_timeout(600); pg.evaluate(f"homeOpenModule('{m}')"); pg.wait_for_timeout(1500)
    for m in ('reno', 'acc', 'imei'): mod(m); snap(m)
    mod('pos'); pg.set_input_files('#fileInputUnidades', FIX + 'dia_unidades.xlsx'); pg.wait_for_timeout(700)
    pg.set_input_files('#fileInputPosiciones', FIX + 'dia_posiciones.xlsx'); pg.wait_for_timeout(1200)
    pg.evaluate("(document.querySelector('#dzBothReady button')||{click(){}}).click()"); pg.wait_for_timeout(2500); snap('pos')
    mod('uptime'); pg.set_input_files('#utFileInput', FIX + 'UT_40veh_sintetico.xlsx'); pg.wait_for_timeout(3000); snap('ut')
    mod('admin'); pg.wait_for_timeout(800); snap('admin')
    pg.evaluate("()=>{umConfirm('Título','Texto','Aceptar');}"); snap('confirm')
    b.close()
json.dump(res, open(OUT, 'w'))
print('ok', {k: len(v) for k, v in res.items()})
