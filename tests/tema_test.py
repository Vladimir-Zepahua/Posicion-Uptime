"""PR #29 — Temas claro/oscuro, selector global e identidad Tecnomotum, con los fondos institucionales intactos.
Datos 100 % sintéticos (Supabase simulado). Requiere la versión de main para comparar los fondos.
Uso: UT_LIBS=... TZ=UTC python3 tests/tema_test.py [index.html] [index_main.html]   (o UT_HTML_BASE)"""
import os, re, sys, json, io
from playwright.sync_api import sync_playwright
from harness import HTML_DEFAULT, FIX, auth_mock, route
from PIL import Image, ImageChops

HTML = sys.argv[1] if len(sys.argv) > 1 else HTML_DEFAULT
BASE = sys.argv[2] if len(sys.argv) > 2 else os.environ.get('UT_HTML_BASE', '')
res = []; skips = []
def chk(n, c, d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n, '' if c else str(d)[:4000])
def skip(n, why): skips.append(n); print(f'SKIP {n} — {why}')

DESK = {'width': 1366, 'height': 900}; TAB = {'width': 820, 'height': 1180}; MOB = {'width': 390, 'height': 844}
DATOS = dict(rnSintetico={'n': 60}, acSintetico={'n': 60}, equiposSintetico={'nT': 80, 'nU': 70, 'relleno': True}, eqServidor=True, eqDerivados=True)
PALETA = {'#081e43', '#0056b8', '#a6dbff', '#f2f6fb', '#102a50'}

def page(p, vp=DESK, sesion=True, tema=None, esquema='no-preference', html=None):
    b = p.chromium.launch()
    pg = b.new_page(viewport=vp, timezone_id='America/Mexico_City', color_scheme=esquema)
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.route('**/*', lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(**DATOS) if sesion else auth_mock(session_user=None)) + ';')
    if tema: pg.add_init_script("if(!sessionStorage.getItem('__t')){localStorage.setItem('pu-tema','%s');sessionStorage.setItem('__t','1')}" % tema)
    pg.goto('file://' + os.path.abspath(html or HTML)); pg.wait_for_timeout(700)
    pg.wait_for_function("window.authState && authState.ready", timeout=8000); pg.wait_for_timeout(300)
    return b, pg, errs

def tema(pg): return pg.evaluate("document.documentElement.getAttribute('data-theme')")
def to_menu(pg):
    if pg.evaluate("document.getElementById('appRoot').classList.contains('show')"): pg.evaluate("homeReturn()")
    else: pg.evaluate("homeGoToMenu()")
    pg.wait_for_timeout(650)
def modulo(pg, m): to_menu(pg); pg.evaluate(f"homeOpenModule('{m}')"); pg.wait_for_timeout(1300)
def toggle_visible(pg):
    return pg.evaluate("""(()=>{const t=[...document.querySelectorAll('.theme-toggle')].filter(b=>{const r=b.getBoundingClientRect();
      return r.width>0&&r.height>0&&getComputedStyle(b).visibility!=='hidden'&&r.right<=innerWidth+1&&r.left>=-1&&r.top>=-1&&r.bottom<=innerHeight+1&&
      document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('.theme-toggle')===b});return t.length?t[0].getBoundingClientRect().toJSON():null})()""")
def click_toggle(pg):
    pg.evaluate("""(()=>{const t=[...document.querySelectorAll('.theme-toggle')].find(b=>b.getBoundingClientRect().width>0);t.click()})()""")
    pg.wait_for_timeout(450)

FONDO_JS = """(()=>{const g=(e,ps)=>{if(!e)return null;const c=getComputedStyle(e);return ps.map(p=>c.getPropertyValue(p)).join(' | ')};
  const ps=['background-image','background-size','background-position','background-repeat','background-attachment','background-color','background-clip','background-origin','opacity','filter','mix-blend-mode'];
  const b=getComputedStyle(document.body,'::before');
  return {root:getComputedStyle(document.documentElement).getPropertyValue('--app-bg-img').trim().length+':'+getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(),
    body:g(document.body,ps), before:ps.map(p=>b.getPropertyValue(p)).join(' | ')+' | '+b.position+' | '+b.zIndex,
    home:[...document.querySelectorAll('.home-bg')].map(e=>g(e,ps)).join(' || '),
    glow:[...document.querySelectorAll('.home-btn-glow')].map(e=>g(e,['background-image','width','height','left','bottom','transform','opacity'])).join(' || ')}})()"""

CONTRASTE_JS = r"""(()=>{
  const parse=c=>{const m=c.match(/[\d.]+/g);if(!m)return null;return {r:+m[0],g:+m[1],b:+m[2],a:m.length>3?+m[3]:1}};
  const lum=c=>{const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return .2126*f(c.r)+.7152*f(c.g)+.0722*f(c.b)};
  const over=(top,bot)=>({r:top.r*top.a+bot.r*(1-top.a),g:top.g*top.a+bot.g*(1-top.a),b:top.b*top.a+bot.b*(1-top.a),a:1});
  // Fondo efectivo: capas translúcidas compuestas hasta una superficie opaca; si se llega a la fotografía,
  // se compone sobre su tono más oscuro y su tono más claro (después del velo) y se usa el peor caso.
  // Tonos medidos de la fotografía tras el velo y el desenfoque: mínimo rgb(7,10,21) y máximo rgb(33,62,116);
  // la referencia clara se toma con margen (rgb(60,80,130)).
  const FOTO=[{r:7,g:10,b:21,a:1},{r:60,g:80,b:130,a:1}];
  const bgOf=el=>{const stack=[];let p=el,base=null;while(p&&p!==document.body){const cs=getComputedStyle(p);const c=parse(cs.backgroundColor);
      if(cs.backgroundImage!=='none'&&!p.classList.contains('home-bg')){if(!/gradient/.test(cs.backgroundImage))return null;
        const gc=cs.backgroundImage.match(/rgba?\([^)]*\)/g);if(gc){const lst=gc.map(parse).filter(x=>x.a>=.85);if(lst.length){
          base=[lst.reduce((w,c)=>Math.abs(lum(c)-lum(parse(cs.color)))<Math.abs(lum(w)-lum(parse(cs.color)))?c:w)];break}}}
      if(c&&c.a>0){if(c.a>=.97){base=[c];break}stack.push(c)}p=p.parentElement}
    if(!base){if(!stack.length)return null;base=FOTO}
    return base.map(b0=>{let col=b0;for(let i=stack.length-1;i>=0;i--)col=over(stack[i],col);return col})};
  const out=[];const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
  while(n=w.nextNode()){const t=n.textContent.trim();if(t.length<2)continue;const el=n.parentElement;const cs=getComputedStyle(el);
    if(el.closest('.sr-only,[aria-hidden="true"],.sk,.sk-card,option,canvas,svg'))continue;
    const r=el.getBoundingClientRect();if(!r.width||!r.height||r.bottom<0||r.top>innerHeight*3)continue;
    if(cs.visibility==='hidden'||+cs.opacity<.5)continue;let q=el,hid=false;while(q){if(+getComputedStyle(q).opacity<.5){hid=true;break}q=q.parentElement}if(hid)continue;
    if(el.closest('button:disabled,[disabled],.disabled'))continue;
    const fg=parse(cs.color);const bgs=bgOf(el);if(!fg||!bgs)continue;
    const ratio=Math.min(...bgs.map(bg=>{const f=over(fg,bg);const L1=lum(f),L2=lum(bg);return (Math.max(L1,L2)+.05)/(Math.min(L1,L2)+.05)}));
    const size=parseFloat(cs.fontSize),bold=+cs.fontWeight>=700;const need=(size>=24||(size>=18.6&&bold))?3:4.5;
    if(ratio<need)out.push({t:t.slice(0,40),sel:el.tagName.toLowerCase()+'.'+[...el.classList].join('.')+(el.id?'#'+el.id:''),ratio:+ratio.toFixed(2),need,fg:cs.color})}
  return out})()"""

with sync_playwright() as p:
    # ── 1. Tema inicial: preferencia del dispositivo y modo claro como alternativa ──
    for esquema, esperado in (('light', 'light'), ('dark', 'dark'), ('no-preference', 'light')):
        b, pg, errs = page(p, sesion=False, esquema=esquema)
        chk(f'primera visita · dispositivo «{esquema}» → tema {esperado}', tema(pg) == esperado and pg.evaluate("localStorage.getItem('pu-tema')") is None, tema(pg))
        b.close()
    b, pg, errs = page(p, sesion=False)
    head = pg.evaluate("document.documentElement.outerHTML.indexOf('pu-tema')<document.documentElement.outerHTML.indexOf('<style')")
    chk('el tema se aplica antes de pintar (script en <head> antes de los estilos)', head)
    b.close()

    # ── 2. Selector: alternancia real, ARIA, teclado, sin recargar, transición ──
    b, pg, errs = page(p, sesion=False, esquema='light')
    pg.evaluate("window.__marca=42")
    t = toggle_visible(pg); chk('acceso: selector de tema visible y accesible', bool(t), t)
    a0 = pg.evaluate("[...document.querySelectorAll('.theme-toggle')].every(b=>b.tagName==='BUTTON'&&b.getAttribute('aria-label')==='Modo oscuro'&&b.getAttribute('aria-pressed')==='false')")
    chk('ARIA: botón con aria-label «Modo oscuro» y aria-pressed=false en modo claro', a0)
    ic = pg.evaluate("(()=>{const b=document.querySelector('#authScreen .theme-toggle');return [getComputedStyle(b.querySelector('.ic-sun')).display,getComputedStyle(b.querySelector('.ic-moon')).display]})()")
    chk('icono de sol en modo claro', ic == ['block', 'none'], ic)
    card0 = pg.evaluate("getComputedStyle(document.querySelector('.auth-card')).backgroundColor")
    pg.focus('#authScreen .theme-toggle'); pg.keyboard.press('Enter'); pg.wait_for_timeout(100)
    sw = pg.evaluate("document.documentElement.classList.contains('theme-switching')"); pg.wait_for_timeout(450)
    card1 = pg.evaluate("getComputedStyle(document.querySelector('.auth-card')).backgroundColor")
    chk('teclado (Enter): cambia a modo oscuro de inmediato, sin recargar', tema(pg) == 'dark' and pg.evaluate("window.__marca") == 42 and card0 != card1, (tema(pg), card0, card1))
    chk('transición suave durante el cambio (clase temporal) y retirada después', sw and not pg.evaluate("document.documentElement.classList.contains('theme-switching')"))
    a1 = pg.evaluate("[...document.querySelectorAll('.theme-toggle')].every(b=>b.getAttribute('aria-pressed')==='true')")
    ic = pg.evaluate("(()=>{const b=document.querySelector('#authScreen .theme-toggle');return [getComputedStyle(b.querySelector('.ic-sun')).display,getComputedStyle(b.querySelector('.ic-moon')).display]})()")
    chk('ARIA: aria-pressed=true en todos los selectores · icono de luna en modo oscuro', a1 and ic == ['none', 'block'], ic)
    pg.keyboard.press('Space'); pg.wait_for_timeout(450)
    chk('teclado (Espacio): vuelve a modo claro', tema(pg) == 'light')
    chk('preferencia guardada en localStorage', pg.evaluate("localStorage.getItem('pu-tema')") == 'light')
    rm = pg.evaluate("[...document.styleSheets].flatMap(s=>{try{return [...s.cssRules].map(r=>r.cssText)}catch(e){return[]}}).some(t=>/prefers-reduced-motion: reduce/.test(t)&&/transition-duration: 0s/.test(t))")
    chk('la transición del cambio de tema se desactiva con prefers-reduced-motion (regla global)', rm)
    foc = pg.evaluate("[...document.styleSheets].flatMap(s=>{try{return [...s.cssRules].map(r=>r.cssText)}catch(e){return[]}}).some(t=>/\\.theme-toggle:focus-visible/.test(t))")
    chk('indicador de foco visible en el selector', foc)
    chk('sin errores de JavaScript (acceso)', not errs, errs)
    b.close()

    # ── 3. Persistencia: recarga, cierre de sesión, preferencia guardada sobre la del dispositivo ──
    b, pg, errs = page(p, tema='dark', esquema='light')
    chk('preferencia guardada (oscuro) por encima de la del dispositivo (claro)', tema(pg) == 'dark')
    pg.reload(); pg.wait_for_timeout(700); pg.wait_for_function("authState.ready")
    chk('recarga: se conserva el tema elegido', tema(pg) == 'dark')
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(600); click_toggle(pg)
    pg.evaluate("()=>{window.__antesDeSalir=1;authSignOut();}")   # cerrar sesión recarga la página
    pg.wait_for_function("!window.__antesDeSalir && window.authState && authState.ready", timeout=10000); pg.wait_for_timeout(500)
    chk('cerrar sesión: vuelve al acceso con el tema elegido (claro) y la preferencia guardada',
        pg.evaluate("document.getElementById('authScreen').classList.contains('active')") and tema(pg) == 'light' and pg.evaluate("localStorage.getItem('pu-tema')") == 'light')
    pg.reload(); pg.wait_for_timeout(700); pg.wait_for_function("authState.ready")
    chk('recarga tras cerrar sesión: se conserva el tema', tema(pg) == 'light')
    chk('sin errores de JavaScript (persistencia)', not errs, errs)
    b.close()

    # ── 4. Selector disponible y funcional en todas las pantallas, en ambos temas ──
    for inicial in ('light', 'dark'):
        b, pg, errs = page(p, tema=inicial)
        etiquetas = [('bienvenida', None), ('menú principal', 'menu'), ('Uptime del Día', 'pos'), ('Uptime Mensual', 'uptime'),
                     ('Equipos e IMEI', 'imei'), ('Renovaciones', 'reno'), ('Accesorios', 'acc'), ('Panel de Administración', 'admin')]
        for nombre, m in etiquetas:
            if m == 'menu': to_menu(pg)
            elif m: modulo(pg, m)
            t = toggle_visible(pg); antes = tema(pg)
            if t: click_toggle(pg)
            despues = tema(pg); click_toggle(pg) if t else None
            chk(f'[{inicial}] {nombre}: selector visible, alterna el tema y lo restaura', bool(t) and despues != antes and tema(pg) == antes, (t, antes, despues))
        chk(f'[{inicial}] sin errores de JavaScript al recorrer todas las pantallas', not errs, errs)
        b.close()

    # ── 5. Fondos institucionales: idénticos a main en declaraciones, estilos calculados y píxeles ──
    src = open(HTML, encoding='utf-8').read()
    if BASE and os.path.exists(BASE):
        main = open(BASE, encoding='utf-8').read()
        PATS = {'--app-bg-img (imagen embebida)': r'--app-bg-img:url\([^)]*\);', '--bg': r'  --bg:[^;]*;',
                'body (imagen, velo, tamaño, posición, repetición, fijación)': r'\nbody\{[^}]*\}', 'body::before (retícula)': r'\nbody::before\{[^}]*\}',
                '.home-bg (velo y fotografía de inicio)': r'  /\* Fondo de oficina.*?\n  \}\n', '.home-btn-glow (resplandor)': r'  /\* Blue glow.*?\n  \}\n',
                '.home-screen (contenedor)': r'  \.home-screen \{.*?\n  \}\n'}
        for n, pat in PATS.items():
            a = re.search(pat, main, re.S); bb = re.search(pat, src, re.S)
            chk(f'fondo: declaración {n} idéntica byte a byte a main', a and bb and a.group(0) == bb.group(0))
        chk('fondo: la imagen embebida aparece una sola vez y no se cargó otra imagen de fondo', src.count('--app-bg-img:url(') == 1 and main.count('--app-bg-img:url(') == 1)
        fondos = {}
        for etiqueta, html in (('main', BASE), ('claro', HTML), ('oscuro', HTML)):
            b, pg, errs = page(p, html=html, tema={'claro': 'light', 'oscuro': 'dark'}.get(etiqueta))
            f = {'bienvenida': pg.evaluate(FONDO_JS)}
            img = {'bienvenida': pg.screenshot()}
            pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(800); f['menu'] = pg.evaluate(FONDO_JS); img['menu'] = pg.screenshot()
            pg.evaluate("homeOpenModule('reno')"); pg.wait_for_timeout(1500); f['modulo'] = pg.evaluate(FONDO_JS)
            pg.evaluate("homeReturn()"); pg.wait_for_timeout(700); pg.evaluate("homeOpenModule('admin')"); pg.wait_for_timeout(1500); f['admin'] = pg.evaluate(FONDO_JS)
            b.close()
            b, pg, errs = page(p, html=html, sesion=False, tema={'claro': 'light', 'oscuro': 'dark'}.get(etiqueta))
            f['acceso'] = pg.evaluate(FONDO_JS); img['acceso'] = pg.screenshot(); b.close()
            fondos[etiqueta] = (f, img)
        for pantalla in ('acceso', 'bienvenida', 'menu', 'modulo', 'admin'):
            m0 = fondos['main'][0][pantalla]
            for t in ('claro', 'oscuro'):
                chk(f'fondo [{t}] {pantalla}: estilos calculados del fondo idénticos a main (imagen, velo, retícula, tamaño, posición, repetición, fijación)',
                    fondos[t][0][pantalla] == m0, {k: (m0[k][:80], fondos[t][0][pantalla][k][:80]) for k in m0 if m0[k] != fondos[t][0][pantalla][k]})
        # Píxeles de zonas donde solo se ve la fotografía (márgenes laterales sin componentes)
        # Márgenes laterales sin componentes (por encima del pie, donde ahora está la cuenta con su sombra)
        ZONAS = {'acceso': [(0, 120, 150, 760), (1216, 120, 1366, 760)], 'bienvenida': [(0, 120, 150, 760), (1216, 120, 1366, 760)],
                 'menu': [(0, 120, 150, 760), (1216, 120, 1366, 760)]}
        for pantalla, zonas in ZONAS.items():
            ref = Image.open(io.BytesIO(fondos['main'][1][pantalla])).convert('RGB')
            for t in ('claro', 'oscuro'):
                im = Image.open(io.BytesIO(fondos[t][1][pantalla])).convert('RGB'); mx = 0
                for z in zonas:
                    d = ImageChops.difference(ref.crop(z), im.crop(z)); mx = max(mx, max(e[1] for e in d.getextrema()))
                chk(f'fondo [{t}] {pantalla}: píxeles de la fotografía idénticos a main (diferencia máxima {mx})', mx == 0, mx)
    else:
        skip('fondos idénticos a main', 'falta la versión de referencia (UT_HTML_BASE)')

    # ── 6. Paleta oficial y tokens ──
    b, pg, errs = page(p, sesion=False)
    tok = pg.evaluate("""(()=>{const r=getComputedStyle(document.documentElement),g=n=>r.getPropertyValue(n).trim().toLowerCase();
      const o={light:{},dark:{}};for(const t of ['light','dark']){document.documentElement.setAttribute('data-theme',t);
        for(const n of ['--txt','--txt2','--acc','--acc3','--sur','--sur2','--glass','--th-bg']) o[t][n]=getComputedStyle(document.documentElement).getPropertyValue(n).trim().toLowerCase()}
      document.documentElement.setAttribute('data-theme','light');return o})()""")
    L, D = tok['light'], tok['dark']
    chk('modo claro: texto #081E43, secundario #102A50, botón principal #0056B8, tarjetas de vidrio blanco',
        L['--txt'] == '#081e43' and L['--txt2'] == '#102a50' and L['--acc'] == '#0056b8' and L['--sur'].replace(' ', '').startswith('rgba(255,255,255,'), L)
    chk('modo oscuro: texto #F2F6FB, secundario #A6DBFF, botón principal #0056B8, activos #A6DBFF, tarjetas #102A50',
        D['--txt'] == '#f2f6fb' and D['--txt2'] == '#a6dbff' and D['--acc'] == '#0056b8' and D['--acc3'] == '#a6dbff' and 'rgba(16,42,80' in D['--sur'].replace(' ', ''), D)
    css = pg.evaluate("[...document.styleSheets].flatMap(s=>{try{return [...s.cssRules].map(r=>r.cssText)}catch(e){return []}}).join('\\n')")
    imp = open(HTML, encoding='utf-8').read(); imp = imp[:imp.index('</style>')].count('!important')
    chk(f'hoja de estilos sin acumulación de !important ({imp} restantes, intencionales: movimiento reducido global, cambio de tema, sr-only, skeleton, resaltado, arrastre)', imp <= 10, imp)
    b.close()

    # ── 7. Legibilidad (contraste WCAG AA) en todas las pantallas y ambos temas ──
    for t in ('light', 'dark'):
        b, pg, errs = page(p, tema=t); fallos = []
        def scan(n): fallos.extend([dict(x, pantalla=n) for x in pg.evaluate(CONTRASTE_JS)])
        scan('bienvenida'); to_menu(pg); scan('menú')
        for m in ('reno', 'acc', 'imei'): modulo(pg, m); scan(m)
        modulo(pg, 'pos'); pg.set_input_files('#fileInputUnidades', FIX + 'dia_unidades.xlsx'); pg.wait_for_timeout(700)
        pg.set_input_files('#fileInputPosiciones', FIX + 'dia_posiciones.xlsx'); pg.wait_for_timeout(1200); scan('uptime del día')
        modulo(pg, 'uptime'); pg.set_input_files('#utFileInput', FIX + 'UT_40veh_sintetico.xlsx'); pg.wait_for_timeout(3000); scan('uptime mensual')
        modulo(pg, 'admin'); scan('administración')
        pg.evaluate("()=>{umConfirm('Publicar nueva versión','Texto de prueba','Publicar');}"); pg.wait_for_timeout(400); scan('confirmación')
        b.close()
        b, pg, errs = page(p, tema=t, sesion=False); scan('acceso')
        pg.evaluate("(()=>{const m=document.getElementById('authMsg');m.textContent='Tu cuenta no está autorizada.';m.className='auth-msg show'})()"); scan('acceso (error)')
        pg.evaluate("(()=>{const m=document.getElementById('authMsg');m.className='auth-msg show info'})()"); scan('acceso (aviso)')
        b.close()
        chk(f'[{t}] contraste WCAG AA de textos sobre componentes (tarjetas, botones, tablas, formularios, modales)', not fallos,
            sorted({(f['pantalla'], f['sel'][:40], f['t'][:20], f['ratio']) for f in fallos})[:60])

    # ── 8. Responsive: escritorio, tableta y móvil en ambos temas ──
    for t in ('light', 'dark'):
        for vp, vn in ((DESK, 'escritorio'), (TAB, 'tableta'), (MOB, 'móvil')):
            b, pg, errs = page(p, vp=vp, tema=t); malos = []
            def ver(n):
                r = pg.evaluate("""(()=>{const tg=[...document.querySelectorAll('.theme-toggle')].find(b=>b.getBoundingClientRect().width>0);
                  const tr=tg&&tg.getBoundingClientRect();let solape=false;
                  if(tr){for(const o of document.querySelectorAll('.home-screen.active button, .home-screen.active .auth-user.visible, .module-header button')){
                    if(o===tg||!o.getBoundingClientRect().width)continue;const r=o.getBoundingClientRect();
                    if(!(r.right<=tr.left||tr.right<=r.left||r.bottom<=tr.top||tr.bottom<=r.top))solape=true}}
                  return {over:document.documentElement.scrollWidth>innerWidth+1,tg:!!tr&&tr.right<=innerWidth+1&&tr.left>=0,solape}})()""")
                if r['over'] or not r['tg'] or r['solape']: malos.append((n, r))
            ver('bienvenida'); to_menu(pg); ver('menú')
            for m in ('reno', 'imei', 'acc', 'uptime', 'pos', 'admin'): modulo(pg, m); ver(m)
            b.close()
            b, pg, errs = page(p, vp=vp, tema=t, sesion=False); ver('acceso'); b.close()
            chk(f'[{t}] {vn}: sin desbordamiento horizontal; selector visible y sin encimarse con otros controles', not malos, malos)

    # ── 9. Navegación, autenticación, gráficas y exportaciones independientes del tema ──
    b, pg, errs = page(p, tema='light')
    to_menu(pg)
    navs = []
    for m, tab in (('pos', 'tab-pos'), ('uptime', 'tab-uptime'), ('imei', 'tab-imei'), ('reno', 'tab-reno'), ('acc', 'tab-acc'), ('admin', 'tab-admin')):
        modulo(pg, m); navs.append(pg.evaluate(f"document.getElementById('{tab}').classList.contains('active')"))
    chk('navegación: los seis destinos del menú se abren igual que antes', all(navs), navs)
    modulo(pg, 'uptime'); pg.set_input_files('#utFileInput', FIX + 'UT_40veh_sintetico.xlsx'); pg.wait_for_timeout(3000)
    g0 = pg.evaluate("Object.values(Chart.instances).map(c=>Object.values(c.options.scales||{}).map(s=>s.ticks&&s.ticks.color).join(','))")
    m0 = pg.evaluate("puTemaVar('--mut')")
    click_toggle(pg)
    g1 = pg.evaluate("Object.values(Chart.instances).map(c=>Object.values(c.options.scales||{}).map(s=>s.ticks&&s.ticks.color).join(','))")
    m1 = pg.evaluate("puTemaVar('--mut')")
    chk('gráficas: textos de los ejes siguen el tema al cambiarlo (sin recrear la gráfica)', g0 != g1 and all(m1 in x for x in g1 if x) and any(m0 in x for x in g0 if x), (g0[:2], g1[:2]))
    ds = pg.evaluate("Object.values(Chart.instances).map(c=>JSON.stringify(c.data.datasets.map(d=>d.backgroundColor)))")
    click_toggle(pg)
    ds2 = pg.evaluate("Object.values(Chart.instances).map(c=>JSON.stringify(c.data.datasets.map(d=>d.backgroundColor)))")
    chk('gráficas: los colores de los datos no cambian con el tema', ds == ds2)
    r = pg.evaluate("""async()=>{const t0=puTema.actual();let dentro=null;await puConTemaExportacion(async()=>{dentro=document.documentElement.getAttribute('data-theme')});return [t0,dentro,puTema.actual()]}""")
    chk('captura para Canva: siempre con el tema de referencia (oscuro) y se restaura el tema elegido', r == ['light', 'dark', 'light'], r)
    fn = pg.evaluate("captureCanvaDistribucion.toString()")
    chk('captura para Canva: html2canvas se ejecuta dentro de puConTemaExportacion', 'puConTemaExportacion' in fn and 'html2canvas' in fn)
    pdf = pg.evaluate("[triggerPosPdf,triggerUtPdf].map(f=>f.toString()).join('')")
    chk('PDF (Uptime del Día y Mensual): se dibujan con colores propios del reporte, sin leer el tema de la interfaz',
        'jsPDF' in pdf and not re.search(r'getComputedStyle|puTemaVar|data-theme|var\(--', pdf))
    chk('sin errores de JavaScript (navegación, gráficas y exportación)', not errs, errs)
    b.close()


    # ══ 10. Ajustes finales: favicon, cuenta, vidrio, microinteracciones, fecha de vigencia y bloques eliminados ══
    import base64 as _b64, urllib.parse as _up, threading, http.server, socketserver, functools, tempfile, shutil
    from PIL import Image as _Im
    FOTO_PNG = os.path.join(FIX, 'tema_foto_test.png'); _Im.new('RGB', (64, 64), (40, 120, 200)).save(FOTO_PNG)
    G = {'provider': 'google', 'providers': ['google']}
    CON_FOTO = {'id': '00000000-0000-0000-0000-000000000001', 'email': 'vladimirzepahua@tecnomotum.com', 'app_metadata': G,
                'user_metadata': {'full_name': 'Vladimir Zepahua Luna', 'avatar_url': 'https://lh3.googleusercontent.com/a/vz-foto'}}
    SIN_FOTO = dict(CON_FOTO, user_metadata={'full_name': 'Vladimir Zepahua Luna'})
    def page_u(p, user, vp=DESK, tema=None, movimiento='no-preference'):
        b = p.chromium.launch(); pg = b.new_page(viewport=vp, timezone_id='America/Mexico_City', reduced_motion=movimiento)
        errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        def rt(r):
            u = r.request.url
            if u.startswith('https://lh3.googleusercontent.com/'): return r.fulfill(path=FOTO_PNG, content_type='image/png')
            if u.startswith('https://'): return route(r)
            return r.continue_()
        pg.route('**/*', rt)
        pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(session_user=user, **DATOS)) + ';')
        if tema: pg.add_init_script("if(!sessionStorage.getItem('__t')){localStorage.setItem('pu-tema','%s');sessionStorage.setItem('__t','1')}" % tema)
        pg.goto('file://' + os.path.abspath(HTML)); pg.wait_for_timeout(800); pg.wait_for_function("window.authState && authState.ready", timeout=8000); pg.wait_for_timeout(700)
        return b, pg, errs

    # ── 10.1 Favicon institucional ──
    b, pg, errs = page(p, sesion=False)
    fav = pg.evaluate("""async()=>{const ls=[...document.querySelectorAll('link[rel~="icon"],link[rel="apple-touch-icon"]')];
      const load=h=>new Promise(r=>{const i=new Image();i.onload=()=>r([i.naturalWidth,i.naturalHeight]);i.onerror=()=>r(null);i.src=h});
      const out=[];for(const l of ls)out.push({rel:l.rel,type:l.type,sizes:l.getAttribute('sizes'),data:l.getAttribute('href').startsWith('data:'),dim:await load(l.href)});return out}""")
    svg = [f for f in fav if f['type'] == 'image/svg+xml']
    chk('favicon: SVG integrado (data:) que se decodifica, con respaldo PNG 32×32 e icono de 180×180', len(svg) == 1 and svg[0]['dim'] and
        any(f['sizes'] == '32x32' and f['dim'] == [32, 32] for f in fav) and any(f['rel'] == 'apple-touch-icon' and f['dim'] == [180, 180] for f in fav) and all(f['data'] for f in fav), fav)
    href = pg.evaluate("document.querySelector('link[rel~=\"icon\"][type=\"image/svg+xml\"]').getAttribute('href')")
    svgtxt = _up.unquote(href.split(',', 1)[1]).upper()
    chk('favicon: usa la paleta oficial (#081E43, #0056B8, #A6DBFF) y el isotipo MOTUM (arco y pilar)', all(c in svgtxt for c in ('#081E43', '#0056B8', '#A6DBFF')) and svgtxt.count('<PATH') >= 2 and '#' not in href.split(',', 1)[1], svgtxt[:120])
    b.close()
    # Servido como en GitHub Pages bajo /Posicion-Uptime/
    tmp = tempfile.mkdtemp(); os.makedirs(os.path.join(tmp, 'Posicion-Uptime'))
    shutil.copy(HTML, os.path.join(tmp, 'Posicion-Uptime', 'index.html'))
    class _Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = socketserver.TCPServer(('127.0.0.1', 0), functools.partial(_Q, directory=tmp)); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = p.chromium.launch(); pg = b.new_page(); reqs = []
    pg.on('response', lambda r: reqs.append((r.url, r.status)) if r.url.startswith('http://127.0.0.1') else None)
    pg.route('**/*', lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(session_user=None)) + ';')
    pg.goto(f'http://127.0.0.1:{port}/Posicion-Uptime/'); pg.wait_for_timeout(1500)
    ok_ico = pg.evaluate("""async()=>{const l=document.querySelector('link[rel~="icon"]');return await new Promise(r=>{const i=new Image();i.onload=()=>r(i.naturalWidth>0);i.onerror=()=>r(false);i.src=l.href})}""")
    malos = [u for u, st in reqs if st >= 400]
    chk(f'favicon bajo /Posicion-Uptime/ (como GitHub Pages): carga sin rutas absolutas y sin solicitudes fallidas', ok_ico and not malos, (ok_ico, malos))
    b.close(); srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)

    # ── 10.2 Cuenta en la esquina inferior izquierda ──
    for t in ('light', 'dark'):
        for vp, vn in ((DESK, 'escritorio'), (TAB, 'tableta'), (MOB, 'móvil')):
            b, pg, errs = page_u(p, CON_FOTO, vp=vp, tema=t)
            for scr in ('homeWelcome', 'homeMenu'):
                if scr == 'homeMenu': pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(900)
                if scr == 'homeWelcome':   # PR #30: la tarjeta de cuenta ya no está en la bienvenida
                    w = pg.evaluate("""(()=>({card:!!document.querySelector('#homeWelcome .auth-user'),avatar:getComputedStyle(document.getElementById('welcomeAvatar')).display!=='none',
                       titulo:document.getElementById('welcomeTitle').textContent,cta:!!document.querySelector('#homeWelcome .home-cta'),
                       copy:(()=>{const e=document.querySelector('#homeWelcome .home-footer-copy');const r=e.getBoundingClientRect();return r.width>0&&r.bottom<=innerHeight&&/Tecnomotum/.test(e.textContent)})(),
                       over:document.documentElement.scrollWidth>innerWidth+1}))()""")
                    chk(f'[{t}] {vn} · bienvenida: sin tarjeta de cuenta; avatar, saludo, botón y pie institucional visibles', not w['card'] and w['avatar'] and w['titulo'].startswith('Bienvenido') and w['cta'] and w['copy'] and not w['over'], w)
                    continue
                r = pg.evaluate(f"""(()=>{{const c=document.querySelector('#{scr} .auth-user.visible');if(!c)return null;const rc=c.getBoundingClientRect(),cs=getComputedStyle(c);
                  const img=c.querySelector('.cuenta-img');
                  const hc=document.querySelector('#{scr} .home-content').getBoundingClientRect();
                  const otros=[...document.querySelectorAll('#{scr} .home-content button, #{scr} .home-content section, #{scr} .home-top button, #{scr} .home-footer-copy')]
                    .filter(o=>o.getBoundingClientRect().width).filter(o=>{{let r=o.getBoundingClientRect();
                      if(o.closest('.home-content'))r={{left:r.left,right:r.right,top:Math.max(r.top,hc.top),bottom:Math.min(r.bottom,hc.bottom)}};   // recortado por el área desplazable
                      if(r.bottom<=r.top)return false;return !(r.right<=rc.left||rc.right<=r.left||r.bottom<=rc.top||rc.bottom<=r.top)}}).map(o=>o.className||o.tagName);
                  return {{l:rc.left,b:innerHeight-rc.bottom,w:rc.width,vw:innerWidth,foto:img.style.display!=='none'&&img.complete&&img.naturalWidth>0&&img.getAttribute('src'),
                    radius:getComputedStyle(c.querySelector('.cuenta-foto')).borderRadius,mail:c.querySelector('.auth-user-mail').textContent,role:c.querySelector('.auth-user-role').textContent,
                    nom:c.querySelector('.cuenta-nom').textContent,logout:c.querySelector('.auth-logout').getAttribute('aria-label'),blur:cs.backdropFilter,anim:cs.animationName,solape:otros,
                    over:document.documentElement.scrollWidth>innerWidth+1}}}})()""")
                ok = (r and r['l'] <= 24 and r['b'] <= 30 and r['foto'] == 'https://lh3.googleusercontent.com/a/vz-foto' and r['radius'] == '50%' and
                      r['mail'] == 'vladimirzepahua@tecnomotum.com' and r['role'] == 'SuperAdministrador' and r['nom'] == 'Vladimir Zepahua Luna' and
                      r['logout'] == 'Cerrar sesión' and 'blur' in r['blur'] and r['anim'] == 'cuentaEntrada' and not r['solape'] and not r['over'])
                chk(f'[{t}] {vn} · {"bienvenida" if scr == "homeWelcome" else "menú"}: cuenta abajo a la izquierda con fotografía de Google, nombre, correo, rol y cerrar sesión; vidrio y entrada animada; sin cubrir controles', ok, r)
            b.close()
    b, pg, errs = page_u(p, SIN_FOTO)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(800)
    r = pg.evaluate("(()=>{const c=document.querySelector('#homeMenu .auth-user');return [getComputedStyle(c.querySelector('.cuenta-img')).display,c.querySelector('.cuenta-ini').textContent,getComputedStyle(c.querySelector('.cuenta-ini')).display]})()")
    chk('cuenta sin fotografía: se muestran las iniciales', r == ['none', 'VL', 'inline'] or (r[0] == 'none' and r[1] == 'VL' and r[2] != 'none'), r)
    pg.focus('#homeMenu .auth-logout'); pg.keyboard.press('Enter'); pg.wait_for_timeout(1800)
    chk('cuenta: cerrar sesión con teclado vuelve al acceso (autenticación sin cambios)', pg.evaluate("document.getElementById('authScreen').classList.contains('active') && !authState.user"))
    chk('cuenta: sin errores de JavaScript', not errs, errs)
    b.close()
    b, pg, errs = page_u(p, CON_FOTO, movimiento='reduce')
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(800)
    chk('cuenta: sin animación con prefers-reduced-motion', pg.evaluate("getComputedStyle(document.querySelector('#homeMenu .auth-user')).animationName") == 'none')
    b.close()

    # ── 10.3 Glassmorphism por niveles, legible en ambos temas ──
    for t in ('light', 'dark'):
        b, pg, errs = page(p, tema=t)
        modulo(pg, 'reno'); pg.wait_for_timeout(500)
        g = pg.evaluate("""(()=>{const a=c=>{const m=c.match(/[\\d.]+/g);return m&&m.length>3?+m[3]:1};const q=s=>document.querySelector(s);const cs=s=>getComputedStyle(q(s));
          return {card:[a(cs('#rnResults .rn-card').backgroundColor),cs('#rnResults .rn-card').backdropFilter],head:[a(cs('#tab-reno .module-header').backgroundColor),cs('#tab-reno .module-header').backdropFilter],
            campo:[a(cs('#rnSearch').backgroundColor),cs('#rnSearch').backdropFilter],interior:a(cs('#rnResults .rn-card .rn-vig, #rnResults .rn-card [class*="vig"]').backgroundColor)}})()""")
        chk(f'[{t}] vidrio: tarjetas y encabezado translúcidos con desenfoque medio; campos con desenfoque ligero; niveles distintos',
            0.5 < g['card'][0] < 0.95 and 'blur(14px)' in g['card'][1] and 'blur(14px)' in g['head'][1] and 'blur(6px)' in g['campo'][1] and g['campo'][0] != g['card'][0], g)
        modulo(pg, 'pos'); pg.set_input_files('#fileInputUnidades', FIX + 'dia_unidades.xlsx'); pg.wait_for_timeout(700)
        pg.set_input_files('#fileInputPosiciones', FIX + 'dia_posiciones.xlsx'); pg.wait_for_timeout(1200)
        pg.evaluate("openModalDoble()"); pg.wait_for_timeout(700); pg.evaluate("(document.querySelector('#modalBg .btn-go')||{click(){}}).click()"); pg.wait_for_timeout(2500)
        st = pg.evaluate("(()=>{const c=document.querySelector('#cmBody td.cm-eco'),h=document.querySelector('#cmCard thead th');if(!c)return null;const a=x=>{const m=x.match(/[\\d.]+/g);return m&&m.length>3?+m[3]:1};return [a(getComputedStyle(c).backgroundColor),a(getComputedStyle(h).backgroundColor)]})()")
        chk(f'[{t}] vidrio: columnas y encabezados fijos (sticky) con fondo opaco (sin texto superpuesto al desplazar)', st == [1, 1], st)
        b.close()
    b = p.chromium.launch(); pg = b.new_page(viewport=DESK)
    cdp = pg.context.new_cdp_session(pg)
    cdp.send('Emulation.setEmulatedMedia', {'features': [{'name': 'prefers-reduced-transparency', 'value': 'reduce'}]})
    pg.route('**/*', lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(**DATOS)) + ';')
    pg.goto('file://' + os.path.abspath(HTML)); pg.wait_for_timeout(800); pg.wait_for_function("authState.ready")
    chk('«reducir transparencia»: superficies sólidas', pg.evaluate("[puTemaVar('--sur'),puTemaVar('--sur-solid')].map(x=>x.toLowerCase())").count('#ffffff') == 2)
    b.close()

    # ── 10.4 Microinteracciones (sin afectar acciones) ──
    b, pg, errs = page(p, tema='light')
    modulo(pg, 'reno')
    mi = pg.evaluate("""(()=>{const d=e=>parseFloat(getComputedStyle(e).transitionDuration)||0;
      return {boton:d(document.querySelector('#tab-reno .btn-back-home')),tarjeta:d(document.querySelector('#rnResults .rn-card')),campo:d(document.getElementById('rnSearch')),
        kpi:getComputedStyle(document.querySelector('.rn-kpi.active'),'::after').transform,anim:getComputedStyle(document.querySelector('#rnResults .rn-card')).animationName}})()""")
    pg.hover('#rnResults .rn-card'); pg.wait_for_timeout(350)
    lift = pg.evaluate("getComputedStyle(document.querySelector('#rnResults .rn-card:hover')).transform")
    pg.focus('#rnSearch'); foco = pg.evaluate("getComputedStyle(document.getElementById('rnSearch')).boxShadow")
    chk('microinteracciones: transición en botones, tarjetas y búsqueda; indicador del filtro activo; tarjetas que entran al paginar; elevación al pasar el cursor; foco visible en la búsqueda',
        mi['boton'] > 0 and mi['tarjeta'] > 0 and mi['campo'] > 0 and mi['kpi'] not in ('none', '') and mi['anim'] == 'puAparece' and lift not in ('none', '') and 'rgba' in foco, (mi, lift, foco))
    n0 = pg.evaluate("document.querySelectorAll('#rnResults .rn-card:not(.sk-card)').length")
    pg.click('.rn-kpi.vencida'); pg.wait_for_timeout(1200)
    n1 = pg.evaluate("[document.querySelector('.rn-kpi.vencida').classList.contains('active'),document.querySelectorAll('#rnResults .rn-card:not(.sk-card)').length]")
    chk('microinteracciones: los filtros siguen filtrando (Vencidas)', n1[0] and 0 < n1[1] <= n0, (n0, n1))
    pg.evaluate("()=>{umConfirm('Título','Texto','Aceptar');}"); pg.wait_for_timeout(450)
    o1 = pg.evaluate("[getComputedStyle(umConfirmBg).opacity,getComputedStyle(umConfirmBg).display]"); pg.click('#umConfirmNo'); pg.wait_for_timeout(450)
    o2 = pg.evaluate("getComputedStyle(umConfirmBg).display")
    chk('modales: aparición suave y cierre que termina oculto (display:none), sin bloquear la acción', o1 == ['1', 'flex'] and o2 == 'none', (o1, o2))
    chk('microinteracciones: sin errores de JavaScript', not errs, errs)
    b.close()
    b, pg, errs = page_u(p, SIN_FOTO, movimiento='reduce'); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(700); modulo(pg, 'reno')
    rm = pg.evaluate("[getComputedStyle(document.querySelector('#rnResults .rn-card')).animationName,getComputedStyle(document.querySelector('#rnResults .rn-card')).transitionDuration,getComputedStyle(document.querySelector('#tab-reno .btn-back-home')).transitionDuration]")
    chk('prefers-reduced-motion: sin animaciones ni transiciones de las microinteracciones', rm[0] == 'none' and rm[1] == '0s' and rm[2] == '0s', rm)
    b.close()

    # ── 10.5 Renovaciones: fecha de vigencia como subtítulo, dinámica e igual a la del cálculo ──
    for tz, ahora in (('America/Mexico_City', None), ('Asia/Tokyo', '2026-12-10T00:15:00+09:00')):
        b = p.chromium.launch(); pg = b.new_page(viewport=DESK, timezone_id=tz); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        if ahora:
            import datetime as _dt
            pg.clock.install(time=_dt.datetime.fromisoformat(ahora))
        pg.route('**/*', lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
        pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(**DATOS)) + ';')
        pg.goto('file://' + os.path.abspath(HTML)); pg.wait_for_timeout(800); pg.wait_for_function("authState.ready")
        modulo(pg, 'reno')
        r = pg.evaluate("""(()=>{const d=new Date(),p=n=>String(n).padStart(2,'0');
          const larga=d.toLocaleDateString('es-MX',{weekday:'long',day:'numeric',month:'long',year:'numeric'});
          const num=p(d.getDate())+'/'+p(d.getMonth()+1)+'/'+d.getFullYear(), iso=d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate());
          const sub=document.getElementById('rnHoyLinea');const calls=__sbCalls.filter(c=>c.fn==='rpc'&&/renovaciones_buscar/.test(c.name));
          const tab=document.getElementById('tab-reno');const vis=[...tab.querySelectorAll('*')].filter(e=>e.getClientRects().length&&[...e.childNodes].some(n=>n.nodeType===3&&/Vigencia calculada con la fecha local/.test(n.textContent)));
          return {txt:sub.textContent.replace(/\\s+/g,' ').trim(),enHeader:!!sub.closest('.module-header'),num,larga,iso,p_hoy:calls.length?calls[calls.length-1].params.p_hoy:null,
            veces:vis.length,barra:!!tab.querySelector('.rn-hoy-bar')}})()""")
        exp = f"Vigencia calculada con la fecha local de este equipo: {r['larga']} ({r['num']})"
        chk(f'Renovaciones [{tz}]: subtítulo en el encabezado con la fecha local generada dinámicamente (día de la semana, día, mes, año y DD/MM/AAAA)',
            r['enHeader'] and r['txt'] == exp and re.match(r'^Vigencia calculada con la fecha local de este equipo: [a-záéíóú]+, \d{1,2} de [a-z]+ de \d{4} \(\d{2}/\d{2}/\d{4}\)$', r['txt']), r)
        chk(f'Renovaciones [{tz}]: la fecha mostrada es la misma con la que se calcula la vigencia (p_hoy de la consulta)', r['p_hoy'] == r['iso'], (r['p_hoy'], r['iso']))
        chk(f'Renovaciones [{tz}]: sin la tarjeta independiente y sin repetir la fecha', not r['barra'] and r['veces'] == 1, r)
        if ahora: chk('Renovaciones en Tokio 00:15 (aún 9 dic. en UTC): usa el día local 10/12/2026', r['num'] == '10/12/2026' and r['p_hoy'] == '2026-12-10', r)
        chk(f'Renovaciones [{tz}]: búsqueda funcionando y sin errores de JavaScript', pg.evaluate("document.querySelectorAll('#rnResults .rn-card:not(.sk-card)').length") > 0 and not errs, errs)
        b.close()

    # ── 10.6 Equipos e IMEI y Accesorios: bloques informativos eliminados de la interfaz ──
    b, pg, errs = page(p, tema='light')
    modulo(pg, 'imei')
    r = pg.evaluate("""(()=>{const t=document.getElementById('tab-imei');const vis=t.innerText;
      return {archivos:/tecnico_volumen\\.xlsx|unidades_volumen\\.xlsx/.test(vis),actualizado:/Actualizado \\d{2}\\/\\d{2}\\/\\d{4}/.test(vis),
        interno:document.getElementById('imeiFInfo').textContent,barra:document.getElementById('imeiFileBar').getClientRects().length,
        cards:t.querySelectorAll('#eqResults .eq-res:not(.sk-card)').length}})()""")
    chk('Equipos e IMEI: sin el renglón de archivos ni «Actualizado … por …» en pantalla', not r['archivos'] and not r['actualizado'] and r['barra'] == 0, r)
    pg.fill('#imeiSearch', 'Cliente 1'); pg.wait_for_timeout(1400)
    n = pg.evaluate("document.querySelectorAll('#eqResults .eq-res:not(.sk-card)').length")
    chk('Equipos e IMEI: identificación y búsqueda siguen funcionando (estado de la versión publicada intacto)', r['cards'] > 0 and n > 0 and 'Actualizado' in r['interno'], (r, n))
    modulo(pg, 'acc')
    r = pg.evaluate("""(()=>{const t=document.getElementById('tab-acc');const vis=t.innerText;
      return {rep:/Reporte de dispositivos por unidad:/.test(vis),prov:/Clasificación de estados provisional/.test(vis),interno:document.getElementById('acFileInfo').textContent,
        cards:t.querySelectorAll('#acResults .eq-res:not(.sk-card)').length}})()""")
    chk('Accesorios: sin «Reporte de dispositivos por unidad: …» ni «Clasificación de estados provisional» en pantalla', not r['rep'] and not r['prov'], r)
    chk('Accesorios: consulta funcionando (estado de la versión publicada intacto)', r['cards'] > 0 and 'registros' in r['interno'], r)
    chk('Equipos y Accesorios: sin errores de JavaScript', not errs, errs)
    b.close()

ok = sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res) - ok}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})")
sys.exit(0 if ok == len(res) else 1)
