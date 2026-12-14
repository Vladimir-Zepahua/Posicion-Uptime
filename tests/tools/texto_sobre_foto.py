"""Diagnóstico (PR #29): textos visibles que se pintan directamente sobre la fotografía institucional
(sin una superficie de interfaz debajo) y su contraste. Uso: python3 tests/tools/texto_sobre_foto.py index.html [claro|oscuro]"""
import os, sys, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from playwright.sync_api import sync_playwright
from harness import auth_mock, route, FIX
HTML = sys.argv[1]; TEMA = {'claro': 'light', 'oscuro': 'dark'}[sys.argv[2] if len(sys.argv) > 2 else 'claro']
JS = r"""()=>{
  const out=[];const isOpaque=e=>{const cs=getComputedStyle(e);const m=cs.backgroundColor.match(/[\d.]+/g);const a=m?(m.length>3?+m[3]:1):0;
    return a>=0.5||(cs.backgroundImage!=='none'&&e!==document.body&&!e.classList.contains('home-bg'))};
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
  while(n=walker.nextNode()){const t=n.textContent.trim();if(!t)continue;const el=n.parentElement;if(!el)continue;
    const r=el.getBoundingClientRect();if(!r.width||!r.height)continue;const cs=getComputedStyle(el);if(cs.visibility==='hidden'||+cs.opacity===0)continue;
    if(!el.offsetParent&&cs.position!=='fixed')continue;
    let p=el,photo=true;while(p&&p!==document.body){if(isOpaque(p)){photo=false;break}p=p.parentElement}
    if(!photo)continue;
    const path=[];p=el;for(let i=0;i<3&&p&&p!==document.body;i++){path.unshift(p.tagName.toLowerCase()+(p.id?'#'+p.id:'')+(p.classList.length?'.'+[...p.classList].join('.'):''));p=p.parentElement}
    out.push({sel:path.join(' > '),txt:t.slice(0,50),color:cs.color});}
  return out}"""
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1366, 'height': 900})
    pg.route('**/*', lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(rnSintetico={'n': 60}, acSintetico={'n': 60}, equiposSintetico={'nT': 80, 'nU': 70, 'relleno': True}, eqServidor=True, eqDerivados=True)) + ';')
    pg.add_init_script("localStorage.setItem('pu-tema','%s')" % TEMA)
    pg.goto('file://' + os.path.abspath(HTML)); pg.wait_for_timeout(800); pg.wait_for_function("authState.ready")
    vistos = {}
    def scan(tag):
        for x in pg.evaluate(JS):
            vistos.setdefault(x['sel'], (tag, x['txt'], x['color']))
    scan('bienvenida'); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(700); scan('menu')
    def mod(m):
        if pg.evaluate("appRoot.classList.contains('show')"): pg.evaluate("homeReturn()")
        else: pg.evaluate("homeGoToMenu()")
        pg.wait_for_timeout(600); pg.evaluate(f"homeOpenModule('{m}')"); pg.wait_for_timeout(1500)
    for m in ('reno', 'acc', 'imei'): mod(m); scan(m)
    mod('pos'); scan('pos-vacio')
    pg.set_input_files('#fileInputUnidades', FIX + 'dia_unidades.xlsx'); pg.wait_for_timeout(700)
    pg.set_input_files('#fileInputPosiciones', FIX + 'dia_posiciones.xlsx'); pg.wait_for_timeout(1200)
    if pg.evaluate("!!document.getElementById('btnCalcular')"): pass
    scan('pos'); pg.evaluate("(document.querySelector('#dzBothReady button')||{click(){}}).click()"); pg.wait_for_timeout(2500); scan('pos-dash')
    mod('uptime'); scan('ut-vacio'); pg.set_input_files('#utFileInput', FIX + 'UT_40veh_sintetico.xlsx'); pg.wait_for_timeout(3000); scan('ut')
    mod('admin'); pg.wait_for_timeout(800); scan('admin')
    for k, v in vistos.items(): print(v[0].ljust(10), k[:110].ljust(110), '|', v[1], '|', v[2])
    b.close()
