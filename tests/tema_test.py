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
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n, '' if c else str(d)[:700])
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
  const bgOf=el=>{const stack=[];let p=el;while(p&&p!==document.body){const cs=getComputedStyle(p);const c=parse(cs.backgroundColor);
      if(cs.backgroundImage!=='none'){if(!/gradient/.test(cs.backgroundImage))return null;
        const gc=cs.backgroundImage.match(/rgba?\([^)]*\)/g);if(gc){const lst=gc.map(parse).filter(x=>x.a>=.85);if(lst.length){
          // degradado opaco: se evalúa contra el color más desfavorable del degradado
          stack.push(lst.reduce((w,c)=>Math.abs(lum(c)-lum(parse(cs.color)))<Math.abs(lum(w)-lum(parse(cs.color)))?c:w));break}}}
      if(c&&c.a>0){stack.push(c);if(c.a>=.85)break}p=p.parentElement}
    if(!stack.length||stack[stack.length-1].a<.85)return null; let col=stack.pop();while(stack.length)col=over(stack.pop(),col);return col};
  const out=[];const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
  while(n=w.nextNode()){const t=n.textContent.trim();if(t.length<2)continue;const el=n.parentElement;const cs=getComputedStyle(el);
    if(el.closest('.sr-only,[aria-hidden="true"],.sk,.sk-card,option,canvas,svg'))continue;
    const r=el.getBoundingClientRect();if(!r.width||!r.height||r.bottom<0||r.top>innerHeight*3)continue;
    if(cs.visibility==='hidden'||+cs.opacity<.5)continue;let q=el,hid=false;while(q){if(+getComputedStyle(q).opacity<.5){hid=true;break}q=q.parentElement}if(hid)continue;
    if(el.closest('button:disabled,[disabled],.disabled'))continue;
    const fg=parse(cs.color);const bg=bgOf(el);if(!fg||!bg)continue;const f=over(fg,bg);
    const L1=lum(f),L2=lum(bg);const ratio=(Math.max(L1,L2)+.05)/(Math.min(L1,L2)+.05);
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
    rm = pg.evaluate("[...document.styleSheets].flatMap(s=>{try{return [...s.cssRules].map(r=>r.cssText)}catch(e){return[]}}).some(t=>/prefers-reduced-motion: reduce/.test(t)&&/theme-switching/.test(t))")
    chk('la transición se desactiva con prefers-reduced-motion', rm)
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
    pg.evaluate("authSignOut()"); pg.wait_for_timeout(1500)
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
        ZONAS = {'acceso': [(0, 120, 150, 820), (1216, 120, 1366, 820)], 'bienvenida': [(0, 120, 150, 820), (1216, 120, 1366, 820)],
                 'menu': [(0, 120, 150, 820), (1216, 120, 1366, 820)]}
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
    chk('modo claro: texto #081E43, secundario #102A50, botón principal #0056B8, tarjetas blancas',
        L['--txt'] == '#081e43' and L['--txt2'] == '#102a50' and L['--acc'] == '#0056b8' and L['--sur'] == '#ffffff', L)
    chk('modo oscuro: texto #F2F6FB, secundario #A6DBFF, botón principal #0056B8, activos #A6DBFF, tarjetas #102A50',
        D['--txt'] == '#f2f6fb' and D['--txt2'] == '#a6dbff' and D['--acc'] == '#0056b8' and D['--acc3'] == '#a6dbff' and 'rgba(16,42,80' in D['--sur'].replace(' ', ''), D)
    css = pg.evaluate("[...document.styleSheets].flatMap(s=>{try{return [...s.cssRules].map(r=>r.cssText)}catch(e){return []}}).join('\\n')")
    imp = open(HTML, encoding='utf-8').read(); imp = imp[:imp.index('</style>')].count('!important')
    chk(f'hoja de estilos sin acumulación de !important ({imp} restantes, intencionales)', imp <= 8, imp)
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
            sorted({(f['pantalla'], f['sel'][:50], f['t'][:25], f['ratio']) for f in fallos})[:25])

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
    fn = pg.evaluate("captureReportAsImage.toString()")
    chk('captura para Canva: html2canvas se ejecuta dentro de puConTemaExportacion', 'puConTemaExportacion' in fn and 'html2canvas' in fn)
    pdf = pg.evaluate("[triggerPosPdf,triggerUtPdf].map(f=>f.toString()).join('')")
    chk('PDF (Uptime del Día y Mensual): se dibujan con colores propios del reporte, sin leer el tema de la interfaz',
        'jsPDF' in pdf and not re.search(r'getComputedStyle|puTemaVar|data-theme|var\(--', pdf))
    chk('sin errores de JavaScript (navegación, gráficas y exportación)', not errs, errs)
    b.close()

ok = sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res) - ok}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})")
sys.exit(0 if ok == len(res) else 1)
