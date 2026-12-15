"""PR #28 · Experiencia de consulta y procesamiento: Identificar renovaciones, Identificación de Equipos e IMEI e
Identificar accesorios instalados, en escritorio (1366 px) y móvil (390 px).
IMPORTANTE: Supabase se sustituye por la simulación local (tests/mock_supabase.js). Las funciones SQL y la
seguridad se validan con los scripts de supabase/tests (20261214_*, 20261215_*) y las pruebas locales con
PostgreSQL (supabase/tests/local); esta prueba NO es una validación de seguridad del servidor real.
Cubre: skeletons (carga inicial y búsqueda, con la estructura de cada módulo, aria-busy y anuncio accesible,
prefers-reduced-motion), espera de escritura unificada de 300 ms, respuestas fuera de orden, tiempos de espera
57014 con recuperación automática, conservación del último resultado válido y «Reintentar consulta», distinción
entre «sin versión publicada», «sin resultados» y error temporal, trazabilidad sin valores de búsqueda,
Equipos e IMEI en el servidor (mismos resultados que el modo compatible en búsqueda, orden y paginación;
sin descargar los catálogos), publicación atómica con datos derivados, preparación reanudable de la versión
publicada, modo compatible sin contadores «X / Y», roles superadmin, admin y user.
Uso: python tests/rendimiento_ux_test.py [ruta_index.html]"""
import sys, os, json, time
from playwright.sync_api import sync_playwright
from openpyxl import Workbook
from harness import HTML_DEFAULT, FIX, auth_mock, SUPERADMIN, route
HTML = sys.argv[1] if len(sys.argv) > 1 else HTML_DEFAULT
res = []
def chk(n, c, d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n, '' if c else str(d)[:600])
G = {'provider': 'google', 'providers': ['google']}
def U(i, email): return {'id': f'00000000-0000-0000-0000-{i:012d}', 'email': email, 'app_metadata': G}
SA = SUPERADMIN; ADM = U(2, 'ana.admin@tecnomotum.com'); USR = U(3, 'luis.user@tecnomotum.com')
def row(u, role): return {'email': u['email'], 'auth_user_id': u['id'], 'role': role, 'is_active': True}
USERS = {'sa': row(SA, 'superadmin'), 'adm': row(ADM, 'admin'), 'usr': row(USR, 'user')}
DESK = {'width': 1366, 'height': 900}; MOB = {'width': 390, 'height': 844}
EQ_SINT = {'nT': 400, 'nU': 360, 'relleno': True}
MOD = {'reno': ('Identificar renovaciones', 'tab-reno', 'rnDash', 'rnResults', 'rnSearch', '.rn-card', 'rnStats'),
       'acc': ('Identificar accesorios instalados', 'tab-acc', 'acDash', 'acResults', 'acSearch', '.eq-res', 'acStats'),
       'imei': ('Identificación de Equipos e IMEI', 'tab-imei', 'imeiDash', 'eqResults', 'imeiSearch', '.eq-res', 'imeiStats')}

def page(p, user, viewport=None, **extra):
    b = p.chromium.launch(); pg = b.new_page(timezone_id='America/Mexico_City', viewport=viewport or DESK, accept_downloads=True); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.route('**/*', lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(user, dict(USERS), **extra)) + ';')
    # Registro de skeletons visibles y de los textos del encabezado de Equipos (para comprobar que no hay contadores X / Y).
    pg.add_init_script("""window.__sk={};window.__eqInfo=[];document.addEventListener('DOMContentLoaded',()=>{
      new MutationObserver(()=>{['tab-reno','tab-acc','tab-imei'].forEach(t=>{const p=document.getElementById(t);
        if(p&&p.querySelector('.sk-card')) (window.__sk[t]=window.__sk[t]||{cards:0,kpis:0,pager:0,busy:0}),
          window.__sk[t].cards++, p.querySelector('.sk-kpi')&&window.__sk[t].kpis++, p.querySelector('.sk-pill')&&window.__sk[t].pager++,
          p.querySelector('[aria-busy="true"]')&&window.__sk[t].busy++;});
        const fi=document.getElementById('imeiFInfo'); if(fi&&fi.textContent) window.__eqInfo.push(fi.textContent);
      }).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['aria-busy']});});""")
    pg.goto('file://' + os.path.abspath(HTML)); pg.wait_for_timeout(700)
    pg.wait_for_function("window.authState && authState.ready", timeout=8000)
    return b, pg, errs
def to_menu(pg):
    if pg.evaluate("document.getElementById('appRoot').classList.contains('show')"): pg.evaluate("homeReturn()")
    else: pg.evaluate("homeGoToMenu()")
    pg.wait_for_timeout(700)
def idle(pg, mod):
    _, tab, dash, *_ = MOD[mod]
    pg.wait_for_function(f"![...document.querySelectorAll('#{tab} .sk')].some(e=>e.offsetParent) && (document.getElementById('{dash}')||{{}}).getAttribute('aria-busy')!=='true'", timeout=60000)
    pg.wait_for_timeout(120)
def open_mod(pg, mod, wait=True):
    to_menu(pg); pg.click(f"button.home-menu-btn:has-text('{MOD[mod][0]}')")
    pg.wait_for_function(f"document.getElementById('{MOD[mod][1]}').classList.contains('active')", timeout=5000); pg.wait_for_timeout(50)
    if wait: idle(pg, mod)
def cards(pg, mod):
    return pg.evaluate(f"document.querySelectorAll('#{MOD[mod][3]} {MOD[mod][5]}:not(.sk-card)').length")
def calls(pg, pat): return pg.evaluate(f"__sbCalls.filter(c=>c.fn==='rpc' && /{pat}/.test(c.name)).length")
def admin(pg): to_menu(pg); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1500)
def confirm(pg, yes=True):
    pg.wait_for_selector('#umConfirmBg.show', timeout=5000)
    t = pg.evaluate("[umConfirmTitle.textContent,umConfirmText.textContent]"); pg.click('#umConfirmYes' if yes else '#umConfirmNo'); pg.wait_for_timeout(400); return t
def eq_page_rows(pg): return pg.evaluate("[...document.querySelectorAll('#eqResults .eq-res:not(.sk-card)')].map(c=>c.textContent)")
def lag_probe(pg):
    pg.evaluate("()=>{window.__lag=0;let last=performance.now();clearInterval(window.__lagT);window.__lagT=setInterval(()=>{const n=performance.now();__lag=Math.max(__lag,n-last-50);last=n},50);}")
def xlsx(name, h, rows):
    path = os.path.join(FIX, name); wb = Workbook(); ws = wb.active; ws.append(h)
    for r in rows: ws.append(r)
    wb.save(path); return path
TECH_H = ['SERIE', 'IMEI', 'MODELO', 'TELEFONO', 'ICCID']
UNIT_H = ['# Económico', 'Cliente', 'Dispositivo de rastreo principal', 'Producto', 'Placas', 'VIN', 'Teléfono', 'Número de serie satelital', 'IMEI Cámara']

with sync_playwright() as p:
    # ── 1. Configuración común ──
    b, pg, errs = page(p, USR)
    chk('espera de escritura unificada: 300 ms en los tres módulos', pg.evaluate("QRY.debounceMs") == 300 and 'QRY.debounceMs' in pg.evaluate("rnOnInput.toString()+acOnInput.toString()+imeiFilter.toString()"))
    chk('IMEI: sin la espera condicional de 150 ms (> 5,000 resultados)', '150' not in pg.evaluate("imeiFilter.toString()") and '5000' not in pg.evaluate("imeiFilter.toString()"))
    chk('reintentos: 3, con esperas progresivas 1 s · 2 s · 4 s', pg.evaluate("[QRY.retries,QRY.delaysMs]") == [3, [1000, 2000, 4000]])
    chk('transitorio: 57014, statement timeout y red; no lo son permisos, validación ni función ausente',
        pg.evaluate("""[{code:'57014',message:'canceling statement due to statement timeout'},{message:'TypeError: Failed to fetch',code:''},{code:'503',message:'x'}].every(qryIsTransient)
          && ![{code:'42501',message:'PU_NOT_AUTHORIZED'},{code:'22023',message:'PU_RENOVACIONES_INVALID_QUERY'},{code:'PGRST202',message:'Could not find the function'}].some(qryIsTransient)"""))
    css = pg.evaluate("[...document.styleSheets].flatMap(s=>{try{return [...s.cssRules].map(r=>r.cssText)}catch(e){return []}}).join('\\n')")
    chk('animación shimmer discreta y desactivada con prefers-reduced-motion', '@keyframes skShimmer' in css and 'prefers-reduced-motion: reduce' in css and '.sk::after' in css)
    b.close()

    # ── 2. Skeletons, aria-busy y anuncios en los tres módulos (escritorio y móvil) ──
    for vp, vn in ((DESK, 'escritorio'), (MOB, 'móvil')):
        b, pg, errs = page(p, USR, viewport=vp, rnSintetico={'n': 300}, acSintetico={'n': 300}, equiposSintetico=EQ_SINT,
                           eqServidor=True, eqDerivados=True, rnDelay=400, acDelay=400, eqDelay=400)
        for mod in ('reno', 'acc', 'imei'):
            name, tab, dash, box, inp, cls, stats = MOD[mod]
            open_mod(pg, mod, wait=False); pg.wait_for_timeout(200)
            sk = pg.evaluate(f"""(()=>{{const t=document.getElementById('{tab}');return {{cards:t.querySelectorAll('.sk-card').length,
              kpis:t.querySelectorAll('.sk-kpi').length,pager:t.querySelectorAll('.sk-pill').length,inline:t.querySelectorAll('.sk-inline').length,
              busy:document.getElementById('{dash}').getAttribute('aria-busy'),hidden:[...t.querySelectorAll('.sk-card')].every(c=>c.getAttribute('aria-hidden')==='true'),
              cls:[...t.querySelectorAll('.sk-card')].every(c=>c.matches('{cls}'))}}}})()""")
            want_kpis = mod != 'imei'
            chk(f'{vn} · {name}: skeleton en la carga inicial (tarjetas con la clase real, {"indicadores, " if want_kpis else ""}paginación, aria-busy)',
                sk['cards'] >= 4 and sk['cls'] and sk['hidden'] and sk['pager'] >= 5 and sk['inline'] >= 1 and (sk['kpis'] >= 4 or not want_kpis) and sk['busy'] == 'true', sk)
            idle(pg, mod)
            live = {'reno': 'rnLive', 'acc': 'acLive', 'imei': 'imeiLive'}[mod]
            chk(f'{vn} · {name}: resultados reales, aria-busy=false y anuncio accesible', cards(pg, mod) > 0 and
                pg.evaluate(f"document.getElementById('{dash}').getAttribute('aria-busy')") == 'false' and
                pg.evaluate(f"/resultado/.test(document.getElementById('{live}').textContent) && document.getElementById('{live}').getAttribute('aria-live')==='polite'"))
            pg.fill('#' + inp, '1'); pg.wait_for_timeout(330 + 150)
            sk2 = pg.evaluate(f"document.querySelectorAll('#{box} .sk-card').length")
            chk(f'{vn} · {name}: skeleton durante la búsqueda', sk2 >= 4, sk2)
            idle(pg, mod); pg.fill('#' + inp, ''); pg.wait_for_timeout(450); idle(pg, mod)
            w = pg.evaluate("document.documentElement.scrollWidth")
            chk(f'{vn} · {name}: sin desplazamiento horizontal', w <= vp['width'] + 1, w)
            if vn == 'móvil': pg.screenshot(path=os.path.join(FIX, f'ux_{mod}_movil.png'))
            else: pg.screenshot(path=os.path.join(FIX, f'ux_{mod}_escritorio.png'))
        chk(f'{vn}: sin errores de JavaScript', not errs, errs)
        b.close()

    # ── 3. Espera de escritura y respuestas fuera de orden ──
    b, pg, errs = page(p, USR, rnSintetico={'n': 300}, acSintetico={'n': 300}, equiposSintetico=EQ_SINT, eqServidor=True, eqDerivados=True)
    for mod, rpc in (('reno', 'renovaciones_buscar'), ('acc', 'accesorios_buscar'), ('imei', 'equipos_buscar')):
        name, tab, dash, box, inp, cls, stats = MOD[mod]
        open_mod(pg, mod); n0 = calls(pg, rpc)
        pg.click('#' + inp)
        for ch in 'cliente 1': pg.keyboard.type(ch); pg.wait_for_timeout(80)
        pg.wait_for_timeout(200); n1 = calls(pg, rpc)
        pg.wait_for_timeout(300); idle(pg, mod); n2 = calls(pg, rpc)
        chk(f'{name}: escribir 9 caracteres seguidos genera una sola consulta (300 ms después de la última tecla)', n1 == n0 and n2 == n0 + 1, (n0, n1, n2))
        last = pg.evaluate(f"__sbCalls.filter(c=>c.fn==='rpc' && /{rpc}/.test(c.name)).pop().params.p_texto")
        chk(f'{name}: la consulta usa el texto completo', last == 'cliente 1', last)
        # respuestas fuera de orden: la primera tarda 1.2 s y la segunda 50 ms
        pg.evaluate("""(()=>{const cl=authClient();if(cl.__orig)cl.rpc=cl.__orig;const o=cl.rpc.bind(cl);cl.__orig=cl.rpc;let n=0;
          cl.rpc=function(nm,pr){if(/_buscar$/.test(nm)){const k=++n;return new Promise(r=>setTimeout(()=>r(o(nm,pr)),k===1?1200:50));}return o(nm,pr);};})()""")
        pg.fill('#' + inp, 'zz-sin-resultados'); pg.wait_for_timeout(420); pg.fill('#' + inp, ''); pg.wait_for_timeout(2000); idle(pg, mod)
        chk(f'{name}: una respuesta antigua no reemplaza a la búsqueda más reciente', cards(pg, mod) > 0 and pg.evaluate(f"document.getElementById('{inp}').value") == '')
        pg.evaluate("(()=>{const cl=authClient();if(cl.__orig){cl.rpc=cl.__orig;delete cl.__orig;}})()")
        if mod == 'imei':
            n0 = calls(pg, rpc); pg.select_option('#eqSortSel', 'u.economico'); pg.wait_for_timeout(60); n1 = calls(pg, rpc)
            chk('Equipos: el cambio de orden responde de inmediato (sin espera de escritura)', n1 == n0 + 1, (n0, n1))
            idle(pg, mod)
    chk('espera y orden de respuestas: sin errores de JavaScript', not errs, errs)
    b.close()

    # ── 4. Tiempos de espera 57014: recuperación, conservación del último resultado y reintento ──
    T57 = {'code': '57014', 'message': 'canceling statement due to statement timeout'}
    for mod, failkey, rpcshort, rpc in (('reno', 'rnFail', 'buscar', 'renovaciones_buscar'), ('acc', 'acFail', 'buscar', 'accesorios_buscar'), ('imei', 'eqFail', 'buscar', 'equipos_buscar')):
        name, tab, dash, box, inp, cls, stats = MOD[mod]
        warn = {'reno': 'rnWarn', 'acc': 'acWarn', 'imei': 'eqWarn'}[mod]; errbox = {'reno': 'rnErrBox', 'acc': 'acErrBox', 'imei': 'imeiErrBox'}[mod]
        extra = dict(rnSintetico={'n': 300}, acSintetico={'n': 300}, equiposSintetico=EQ_SINT, eqServidor=True, eqDerivados=True)
        # a) un 57014 aislado en la primera búsqueda: se recupera solo
        b, pg, errs = page(p, USR, **dict(extra, **{failkey: dict(T57, rpc=rpcshort, call=1, times=1)}))
        t0 = time.time(); open_mod(pg, mod); dt = time.time() - t0
        tr = pg.evaluate(f"QRY.trace.filter(t=>/{rpc}/.test(t.rpc))")
        chk(f'{name}: un 57014 se reintenta (espera de 1 s) y muestra los resultados sin aviso de error',
            cards(pg, mod) > 0 and not pg.evaluate(f"document.getElementById('{warn}').classList.contains('show')") and
            pg.evaluate(f"getComputedStyle(document.getElementById('{errbox}')).display") == 'none' and
            [t['codigo'] for t in tr[:2]] == ['57014', 'ok'] and tr[1]['intento'] == 2 and dt >= 0.9, (tr[:2], round(dt, 2)))
        chk(f'{name}: trazabilidad con módulo, RPC, duración, código e intento; sin parámetros ni texto buscado',
            all(set(t) == {'t', 'modulo', 'rpc', 'ms', 'codigo', 'intento'} for t in tr) and tr[0]['modulo'] in ('renovaciones', 'accesorios', 'equipos'), tr[:1])
        # b) fallo persistente con un resultado previo: se conserva y se ofrece «Reintentar consulta»
        pg.evaluate("QRY.delaysMs=[30,30,30]")
        before = cards(pg, mod)
        pg.evaluate(f"(()=>{{const c=window.__SB_MOCK__;c['{failkey}']=Object.assign({{}},{json.dumps(T57)},{{rpc:'{rpcshort}',call:1,times:100000}});}})()")
        pg.fill('#' + inp, 'cliente'); pg.wait_for_selector(f'#{warn}.show', timeout=15000); pg.wait_for_timeout(150)
        wtxt = pg.evaluate(f"document.getElementById('{warn}').textContent")
        chk(f'{name}: tras 3 reintentos un tiempo de espera no se interpreta como «sin datos»: se conservan los resultados anteriores',
            cards(pg, mod) == before and before > 0 and 'tardó demasiado' in wtxt and 'últimos resultados' in wtxt and 'Excel' not in wtxt and
            pg.evaluate(f"getComputedStyle(document.getElementById('{errbox}')).display") == 'none', (before, cards(pg, mod), wtxt))
        tr = pg.evaluate(f"QRY.trace.filter(t=>/{rpc}/.test(t.rpc)).slice(-4).map(t=>[t.codigo,t.intento])")
        chk(f'{name}: 4 intentos registrados (1 + 3 reintentos)', tr == [['57014', 1], ['57014', 2], ['57014', 3], ['57014', 4]], tr)
        chk(f'{name}: botón «Reintentar consulta» visible', pg.evaluate(f"!!document.querySelector('#{warn} .qry-retry') && document.querySelector('#{warn} .qry-retry').textContent") == 'Reintentar consulta')
        pg.evaluate(f"window.__SB_MOCK__['{failkey}']=null")
        pg.click(f'#{warn} .qry-retry'); idle(pg, mod)
        chk(f'{name}: «Reintentar consulta» recupera la búsqueda actual y quita el aviso', not pg.evaluate(f"document.getElementById('{warn}').classList.contains('show')") and
            (cards(pg, mod) > 0 or pg.evaluate(f"/Sin resultados|No se encontraron/.test(document.getElementById('{box}').textContent)")) and
            pg.evaluate(f"__sbCalls.filter(c=>c.fn==='rpc' && /{rpc}/.test(c.name)).pop().params.p_texto") == 'cliente')
        b.close()
        # c) sin resultado previo y fallo persistente: error temporal (no «sin datos»), con reintento
        b, pg, errs = page(p, USR, **dict(extra, **{failkey: dict(T57, rpc=rpcshort, call=1, times=100000)}))
        open_mod(pg, mod, wait=False); pg.wait_for_function(f"getComputedStyle(document.getElementById('{errbox}')).display==='flex'", timeout=20000)
        etxt = pg.evaluate(f"document.getElementById('{errbox}').textContent")
        nod = {'reno': 'rnNoData', 'acc': 'acNoData', 'imei': 'imeiNoDataBanner'}[mod]
        chk(f'{name}: sin resultado previo, el error temporal se distingue de «sin versión publicada»',
            'tardó demasiado' in etxt and 'Reintentar consulta' in etxt and pg.evaluate(f"getComputedStyle(document.getElementById('{nod}')).display") == 'none', etxt)
        pg.evaluate(f"window.__SB_MOCK__['{failkey}']=null"); pg.click(f'#{errbox} .qry-retry'); idle(pg, mod)
        chk(f'{name}: «Reintentar consulta» desde el error carga los resultados', cards(pg, mod) > 0 and pg.evaluate(f"getComputedStyle(document.getElementById('{errbox}')).display") == 'none')
        chk(f'{name}: tiempos de espera sin errores de JavaScript', not errs, errs)
        b.close()

    # ── 5. Sin versión publicada vs. sin resultados ──
    b, pg, errs = page(p, USR, eqServidor=True)
    for mod in ('reno', 'acc', 'imei'):
        open_mod(pg, mod)
        nod = {'reno': 'rnNoData', 'acc': 'acNoData', 'imei': 'imeiNoDataBanner'}[mod]
        chk(f'{MOD[mod][0]}: sin versión publicada → «Sin datos disponibles»', pg.evaluate(f"getComputedStyle(document.getElementById('{nod}')).display") != 'none')
    b.close()
    b, pg, errs = page(p, USR, rnSintetico={'n': 50}, acSintetico={'n': 50}, equiposSintetico=EQ_SINT, eqServidor=True, eqDerivados=True)
    for mod in ('reno', 'acc', 'imei'):
        name, tab, dash, box, inp, cls, stats = MOD[mod]
        open_mod(pg, mod); pg.fill('#' + inp, 'zz-no-existe-zz'); pg.wait_for_timeout(450); idle(pg, mod)
        nod = {'reno': 'rnNoData', 'acc': 'acNoData', 'imei': 'imeiNoDataBanner'}[mod]
        chk(f'{name}: consulta vacía → mensaje de sin resultados (no «sin datos» ni error)', cards(pg, mod) == 0 and
            pg.evaluate(f"/Sin resultados|No se encontraron/.test(document.getElementById('{box}').textContent)") and pg.evaluate(f"getComputedStyle(document.getElementById('{nod}')).display") == 'none')
    b.close()

    # ── 6. Equipos e IMEI en el servidor: mismos resultados que el modo compatible ──
    b, pg, errs = page(p, USR, equiposSintetico=EQ_SINT, eqServidor=True, eqDerivados=True)
    lag_probe(pg); open_mod(pg, 'imei')
    chk('Equipos: consulta en el servidor (sin descargar los catálogos)', pg.evaluate("_eqMode") == 'servidor' and pg.evaluate("__sbCalls.filter(c=>c.fn==='eqSelect').length") == 0)
    chk('Equipos: sin contadores «Cargando información… X / Y» ni «Preparando resultados… X / Y»', not [t for t in pg.evaluate("__eqInfo") if '/' in t and ('Cargando' in t or 'Preparando' in t)], pg.evaluate("__eqInfo"))
    def collect(pg, q, orden, d, pages=3):
        pg.evaluate(f"document.getElementById('eqSortSel').value='{orden}'; _eqSortKey='{orden}'; _eqSortDir={d}")
        pg.fill('#imeiSearch', q); pg.evaluate("eqRefresh(true)"); idle(pg, 'imei')
        out = [pg.evaluate("imeiStats.textContent")]
        for k in range(1, pages + 1):
            pg.evaluate(f"imeiGoPage({k})"); idle(pg, 'imei') if pg.evaluate("_eqMode") == 'servidor' else pg.wait_for_timeout(80)
            out.append(eq_page_rows(pg))
        return out
    casos = [('', 'u.cliente', 1), ('', 't.serie', -1), ('s0000024', 'u.economico', 1), ('cliente 7', 't.imei', -1), ('n/a', 'u.placas', 1), ('gps', 't.modelo', 1)]
    srv = [collect(pg, *c) for c in casos]
    pg.evaluate("_eqMode='local'; _eqLast=null"); pg.evaluate("imeiLoadLegacy(_eqLoadSeq)"); pg.wait_for_function("_eqData && _eqMode==='local'", timeout=30000); pg.wait_for_timeout(300)
    loc = [collect(pg, *c) for c in casos]
    for c, a, z in zip(casos, srv, loc):
        chk(f'Equipos: «{c[0]}» orden {c[1]} {"↑" if c[2] == 1 else "↓"}: total y 3 páginas idénticos en el servidor y en el modo compatible', a == z, (a[0], z[0]))
    chk('Equipos: interfaz sin bloqueos durante la consulta (< 500 ms)', pg.evaluate("Math.round(__lag)") < 500, pg.evaluate("Math.round(__lag)"))
    chk('Equipos (servidor): sin errores de JavaScript', not errs, errs)
    b.close()

    # ── 7. Publicación atómica con datos derivados y preparación reanudable ──
    F1 = xlsx('ux_t.xlsx', TECH_H, [[f'S-{i}', f'35{i:06d}', f'VT-{i % 3}', f'55 {i:04d}', ''] for i in range(1, 41)])
    F2 = xlsx('ux_u.xlsx', UNIT_H, [[f'E-{j}', f'Cliente {j % 5}', f'S-{j % 45}', 'GPS', f'P{j}', '', '', '', ''] for j in range(1, 51)])
    def sel(pg, kind, f):
        pg.set_input_files(f'#eqInput-{kind}', f); pg.wait_for_function(f"document.getElementById('eqState-{kind}').textContent!=='Validando...'", timeout=60000)
    def store(pg): return pg.evaluate("(()=>{const s=window.__eqMem;const l=s.lotes.find(x=>x.estado==='publicado');const d=l&&s.der&&s.der[l.id];return {file:l&&l.archivo_tecnico,listos:!!(d&&d.listos),n:s.lotes.length,trabajo:d&&d.trabajo}})()")
    PREV = {'techFile': 'anterior_t.xlsx', 'unitsFile': 'anterior_u.xlsx', 'tech': [{'serie': 'A-1'}], 'units': [{'economico': 'U-1', 'dispositivo_rastreo': 'A-1'}]}
    # a) datos derivados que fallan (rechazo del servidor) → no se publica; la versión anterior sigue
    b, pg, errs = page(p, ADM, equipos=PREV, eqServidor=True, eqFail={'rpc': 'derivados_agregar', 'call': 1, 'times': 100, 'code': '22023', 'message': 'PU_EQUIPOS_INVALID_DERIVED'})
    admin(pg); sel(pg, 'tecnico', F1); sel(pg, 'unidades', F2); pg.wait_for_function("!/Analizando/.test(eqSummary.textContent)", timeout=60000)
    pg.click('#eqPublishBtn'); confirm(pg); pg.wait_for_function("!_eqBusy", timeout=60000); pg.wait_for_timeout(300)
    st = store(pg)
    c0 = pg.evaluate("__sbCalls.filter(c=>c.fn==='rpc'&&/equipos_descartar/.test(c.name)).length")
    chk('publicación atómica: si los datos derivados son rechazados no se publica, la versión anterior sigue publicada y el lote se conserva (sin descarte automático)',
        st['file'] == 'anterior_t.xlsx' and st['n'] == 2 and c0 == 0 and 'versión publicada no cambió' in pg.evaluate("document.getElementById('imeiAdminMsg').textContent"), (st, c0))
    b.close()
    # b) publicación correcta: base + datos derivados verificados + publicación
    b, pg, errs = page(p, ADM, equipos=PREV, eqServidor=True)
    admin(pg); sel(pg, 'tecnico', F1); sel(pg, 'unidades', F2); pg.wait_for_function("!/Analizando/.test(eqSummary.textContent)", timeout=60000)
    pg.click('#eqPublishBtn'); confirm(pg); pg.wait_for_function("!_eqBusy", timeout=60000); pg.wait_for_timeout(400)
    seq = pg.evaluate("__sbCalls.filter(c=>c.fn==='rpc'&&/equipos_/.test(c.name)).map(c=>c.name.replace('posicion_uptime_equipos_',''))")
    i0 = seq.index('iniciar'); core = [x for x in seq[i0:seq.index('publicar') + 1] if x not in ('derivados_avance', 'avance')]
    chk('publicación: base → datos derivados (iniciar, agregar, finalizar) → publicar', core[:3] == ['iniciar', 'agregar', 'agregar'] and core[-2:] == ['derivados_finalizar', 'publicar'] and 'derivados_agregar' in core, core)
    st = store(pg)
    chk('versión nueva publicada con datos derivados verificados', st['file'] == 'ux_t.xlsx' and st['listos'] and st['trabajo']['estado'] == 'completado', st)
    chk('panel: «Consulta en el servidor: activa»', 'activa' in pg.evaluate("eqSrvState.textContent") and pg.evaluate("getComputedStyle(eqPrepBtn).display") == 'none', pg.evaluate("eqSrvState.textContent"))
    pg.evaluate("homeReturn()"); open_mod(pg, 'imei')
    chk('la versión publicada se consulta en el servidor', pg.evaluate("_eqMode") == 'servidor' and pg.evaluate("_eqSrv.totalGeneral") > 0)
    chk('publicación: sin errores de JavaScript', not errs, errs)
    b.close()
    # c) versión ya publicada sin datos derivados: modo compatible y preparación reanudable
    b, pg, errs = page(p, ADM, equiposSintetico={'nT': 1500, 'nU': 1300, 'relleno': True}, eqServidor=True,
                       eqFail={'rpc': 'derivados_agregar', 'call': 2, 'times': 100, 'code': '57014', 'message': 'canceling statement due to statement timeout'})
    open_mod(pg, 'imei')
    chk('versión sin datos derivados: modo compatible', pg.evaluate("_eqMode") == 'local' and pg.evaluate("eqTotalResults()") > 0)
    admin(pg)
    chk('panel: consulta en el servidor pendiente y botón «Preparar consulta en el servidor»', 'pendiente' in pg.evaluate("eqSrvState.textContent") and pg.evaluate("getComputedStyle(eqPrepBtn).display") != 'none')
    pg.evaluate("EQ.derived.delaysMs=[10,10,10,10,10]; EQ.derived.maxRecords=500")
    pg.click('#eqPrepBtn'); confirm(pg); pg.wait_for_function("!_eqPrepBusy", timeout=120000); pg.wait_for_timeout(400)
    st = store(pg); msg = pg.evaluate("document.getElementById('imeiAdminMsg').textContent")
    chk('preparación interrumpida (57014 persistente): trabajo en error con código, intentos y avance; versión publicada intacta',
        st['trabajo']['estado'] == 'error' and st['trabajo']['error_codigo'] == 'ENVIO_INTERRUMPIDO' and st['trabajo']['procesados'] == 500 and not st['listos'] and 'reanudar' in msg, (st['trabajo'], msg))
    chk('panel: estado del trabajo con avance y reintentos', 'con error (ENVIO_INTERRUMPIDO)' in pg.evaluate("eqSrvState.textContent") and '500 de 2,800' in pg.evaluate("eqSrvState.textContent"), pg.evaluate("eqSrvState.textContent"))
    pg.evaluate("window.__SB_MOCK__.eqFail=null"); n0 = len(pg.evaluate("__sbCalls"))
    pg.click('#eqPrepBtn'); confirm(pg); pg.wait_for_function("!_eqPrepBusy", timeout=120000); pg.wait_for_timeout(400)
    sent = pg.evaluate(f"__sbCalls.slice({n0}).filter(c=>/derivados_agregar/.test(c.name)).map(c=>[c.params.p_tipo,c.params.p_registros[0].n,c.params.p_registros.length])")
    st = store(pg)
    chk('reanudación: solo lo pendiente (equipos desde el 501), sin duplicar', sent[0] == ['tecnico', 501, 500] and sum(x[2] for x in sent) == 2300 and st['listos'] and st['trabajo']['estado'] == 'completado' and st['trabajo']['intentos'] >= 1, (sent[:3], st))
    pg.evaluate("homeReturn()"); open_mod(pg, 'imei')
    chk('tras la preparación, la misma versión se consulta en el servidor', pg.evaluate("_eqMode") == 'servidor' and pg.evaluate("_eqMeta.techFile") == 'tecnico_volumen.xlsx')
    chk('preparación: sin errores de JavaScript', not errs, errs)
    b.close()

    # ── 7d. Publicación de una nueva versión interrumpida (57014 en los datos derivados) y recuperación
    #        desde el panel en una sesión nueva, SIN volver a seleccionar los Excel ──
    def eqcalls(pg, n0=0): return pg.evaluate(f"__sbCalls.slice({n0}).filter(c=>c.fn==='rpc'&&/equipos_/.test(c.name)).map(c=>[c.name.replace('posicion_uptime_equipos_',''),c.params])")
    def prep(pg): return pg.evaluate("""(()=>{const s=window.__eqMem||JSON.parse(localStorage.getItem('sb-mock-equipos'));const l=s.lotes.find(x=>x.estado==='preparacion');
        const pub=s.lotes.find(x=>x.estado==='publicado');const d=l&&s.der&&s.der[l.id];
        return {pub:pub&&pub.archivo_tecnico,lote:l&&l.id,huella:l&&l.huella,t:l?s.tecnico[l.id].length:null,u:l?s.unidades[l.id].length:null,
          dt:d?Object.keys(d.tecnico).length:0,du:d?Object.keys(d.unidades).length:0,trabajo:d&&d.trabajo}})()""")
    b, pg, errs = page(p, ADM, equipos=PREV, eqServidor=True,
                       eqFail={'rpc': 'derivados_agregar', 'call': 2, 'times': 100000, 'code': '57014', 'message': 'canceling statement due to statement timeout'})
    admin(pg); pg.evaluate("EQ.upload.delaysMs=[10,10,10,10,10,10]; EQ.derived.maxRecords=10")
    sel(pg, 'tecnico', F1); sel(pg, 'unidades', F2); pg.wait_for_function("!/Analizando/.test(eqSummary.textContent)", timeout=60000)
    pg.click('#eqPublishBtn'); confirm(pg); pg.wait_for_function("!_eqBusy", timeout=120000); pg.wait_for_timeout(400)
    st = prep(pg); c1 = eqcalls(pg)
    chk('interrupción: la versión anterior sigue publicada', st['pub'] == 'anterior_t.xlsx', st)
    chk('interrupción: el lote nuevo, sus 40 + 50 registros originales, los 10 datos derivados confirmados y el trabajo permanecen en Supabase',
        st['lote'] and st['t'] == 40 and st['u'] == 50 and st['dt'] + st['du'] == 10 and st['trabajo']['procesados'] == 10 and
        st['trabajo']['estado'] == 'error' and st['trabajo']['error_codigo'] == 'ENVIO_INTERRUMPIDO' and len(st['huella'] or '') == 64, st)
    chk('interrupción: no se descartó el lote automáticamente', not [x for x in c1 if x[0] == 'descartar'])
    chk('interrupción: tras cada 57014 se consultó el avance real antes de reintentar', sum(1 for x in c1 if x[0] == 'derivados_avance') >= 7, [x[0] for x in c1][-12:])
    chk('interrupción: mensaje claro y panel con la publicación interrumpida', 'se conserva en Supabase' in pg.evaluate("document.getElementById('imeiAdminMsg').textContent") and
        pg.evaluate("getComputedStyle(eqPendBox).display") != 'none' and 'Reanudar publicación' in pg.evaluate("eqPendBox.textContent") and 'No se necesitan los Excel' in pg.evaluate("eqPendBox.textContent"), pg.evaluate("eqPendBox.textContent"))
    lote1 = st['lote']
    # Sesión nueva: recarga de la página (sin archivos seleccionados)
    pg.reload(); pg.wait_for_timeout(700); pg.wait_for_function("window.authState && authState.ready", timeout=8000)
    pg.evaluate("window.__SB_MOCK__.eqFail=null"); admin(pg); pg.evaluate("EQ.upload.delaysMs=[10,10,10,10,10,10]; EQ.derived.maxRecords=10")
    chk('sesión nueva: sin archivos seleccionados y con la publicación interrumpida recuperada desde Supabase',
        pg.evaluate("!_eqSel.tecnico && !_eqSel.unidades") and pg.evaluate("_eqPend && _eqPend.lote_id") == lote1 and pg.evaluate("getComputedStyle(eqPendBox).display") != 'none')
    n0 = len(pg.evaluate("__sbCalls"))
    pg.click('#eqResumeBtn'); t = confirm(pg); pg.wait_for_function("!_eqBusy", timeout=120000); pg.wait_for_timeout(400)
    c2 = eqcalls(pg, n0); st = prep(pg)
    der_sent = [(x[1]['p_tipo'], x[1]['p_registros'][0]['n'], len(x[1]['p_registros'])) for x in c2 if x[0] == 'derivados_agregar']
    chk('reanudación: confirmación sin pedir los Excel', t[0] == 'Reanudar publicación' and 'no se necesitan los Excel' in t[1], t)
    chk('reanudación: no se reenvían registros originales; se leen del lote en Supabase', not [x for x in c2 if x[0] == 'agregar'] and [x for x in c2 if x[0] == 'registros'], [x[0] for x in c2])
    chk('reanudación: solo los datos derivados pendientes (equipos desde el 11; 80 registros en total)', der_sent[0] == ('tecnico', 11, 10) and sum(x[2] for x in der_sent) == 80, der_sent)
    pub = pg.evaluate("(()=>{const s=window.__eqMem;const l=s.lotes.find(x=>x.estado==='publicado');const d=s.der[l.id];return [l.id,l.archivo_tecnico,d.listos,d.trabajo.estado,d.trabajo.procesados,s.lotes.length]})()")
    chk('reanudación: verificación y publicación completas; la nueva versión queda publicada (mismo lote)', pub == [lote1, 'ux_t.xlsx', True, 'completado', 90, 1], pub)
    chk('reanudación: el panel ya no muestra publicación interrumpida', pg.evaluate("getComputedStyle(eqPendBox).display") == 'none' and 'Versión publicada' in pg.evaluate("document.getElementById('imeiAdminMsg').textContent"))
    chk('recuperación: sin errores de JavaScript', not errs, errs)
    b.close()

    # ── 7e. Escritura confirmada pero respuesta perdida (originales, datos derivados y publicación) ──
    b, pg, errs = page(p, ADM, equipos=PREV, eqServidor=True,
                       eqLost=[{'rpc': 'agregar', 'call': 1}, {'rpc': 'derivados_agregar', 'call': 2}, {'rpc': 'publicar', 'call': 1}])
    admin(pg); pg.evaluate("EQ.upload.delaysMs=[10,10,10,10,10,10]; EQ.derived.maxRecords=10")
    sel(pg, 'tecnico', F1); sel(pg, 'unidades', F2); pg.wait_for_function("!/Analizando/.test(eqSummary.textContent)", timeout=60000)
    n0 = len(pg.evaluate("__sbCalls"))
    pg.click('#eqPublishBtn'); confirm(pg); pg.wait_for_function("!_eqBusy", timeout=120000); pg.wait_for_timeout(400)
    c3 = eqcalls(pg, n0); names = [x[0] for x in c3]
    base_sent = [(x[1]['p_tipo'], x[1]['p_registros'][0]['n']) for x in c3 if x[0] == 'agregar']
    der_sent = [(x[1]['p_tipo'], x[1]['p_registros'][0]['n']) for x in c3 if x[0] == 'derivados_agregar']
    i_lost = names.index('derivados_agregar', names.index('derivados_agregar') + 1)
    chk('respuesta perdida en los originales: se consulta el avance y no se reenvía el bloque ya guardado', base_sent == [('tecnico', 1), ('unidades', 1)] and
        names[names.index('agregar') + 1] == 'avance', (base_sent, names[:8]))
    chk('respuesta perdida en los datos derivados: se consulta el avance real antes de continuar, sin reenviar (11 → 21)',
        der_sent[:3] == [('tecnico', 1), ('tecnico', 11), ('tecnico', 21)] and 'derivados_avance' in names[i_lost + 1:i_lost + 3], (der_sent[:4], names[i_lost:i_lost + 3]))
    pub = pg.evaluate("(()=>{const s=window.__eqMem;const l=s.lotes.find(x=>x.estado==='publicado');const d=s.der[l.id];return [l.archivo_tecnico,d.listos,d.trabajo.procesados,Object.keys(d.tecnico).length+Object.keys(d.unidades).length,s.tecnico[l.id].length,s.unidades[l.id].length,s.lotes.length]})()")
    chk('respuesta perdida al publicar: se confirma con la versión publicada real y se informa éxito (sin duplicados)',
        pub == ['ux_t.xlsx', True, 90, 90, 40, 50, 1] and 'Versión publicada' in pg.evaluate("document.getElementById('imeiAdminMsg').textContent") and names.count('publicar') == 1, (pub, names[-4:]))
    chk('respuestas perdidas: sin errores de JavaScript', not errs, errs)
    b.close()

    # ── 7f. Interrupción durante el envío de los registros originales ──
    b, pg, errs = page(p, ADM, equipos=PREV, eqServidor=True, eqFail={'rpc': 'agregar', 'call': 2, 'times': 100000, 'code': '57014', 'message': 'canceling statement due to statement timeout'})
    admin(pg); pg.evaluate("EQ.upload.delaysMs=[10,10,10,10,10,10]")
    sel(pg, 'tecnico', F1); sel(pg, 'unidades', F2); pg.wait_for_function("!/Analizando/.test(eqSummary.textContent)", timeout=60000)
    pg.click('#eqPublishBtn'); confirm(pg); pg.wait_for_function("!_eqBusy", timeout=120000); pg.wait_for_timeout(400)
    st = prep(pg)
    chk('interrupción en los originales: Archivo 1 guardado, Archivo 2 pendiente, versión anterior publicada, lote conservado', st['t'] == 40 and st['u'] == 0 and st['pub'] == 'anterior_t.xlsx', st)
    pg.reload(); pg.wait_for_timeout(700); pg.wait_for_function("window.authState && authState.ready", timeout=8000)
    pg.evaluate("window.__SB_MOCK__.eqFail=null"); admin(pg)
    chk('sesión nueva: el panel indica que faltan originales y que se deben seleccionar los mismos archivos', 'selecciona los mismos archivos' in pg.evaluate("eqPendBox.textContent"))
    pg.click('#eqResumeBtn'); pg.wait_for_timeout(300)
    chk('reanudar sin los archivos: no envía nada y lo explica', 'selecciona los mismos archivos' in pg.evaluate("document.getElementById('imeiAdminMsg').textContent").lower() or 'Selecciona los mismos archivos' in pg.evaluate("document.getElementById('imeiAdminMsg').textContent"))
    sel(pg, 'tecnico', F1); sel(pg, 'unidades', F2); pg.wait_for_function("!/Analizando/.test(eqSummary.textContent)", timeout=60000)
    n0 = len(pg.evaluate("__sbCalls"))
    pg.click('#eqPublishBtn'); t = confirm(pg); pg.wait_for_function("!_eqBusy", timeout=120000); pg.wait_for_timeout(400)
    c4 = eqcalls(pg, n0); base_sent = [(x[1]['p_tipo'], x[1]['p_registros'][0]['n']) for x in c4 if x[0] == 'agregar']
    chk('mismos archivos: se ofrece reanudar y solo se envía el Archivo 2 pendiente', t[0] == 'Reanudar publicación' and base_sent == [('unidades', 1)] and not [x for x in c4 if x[0] == 'iniciar'], (t[0], base_sent))
    pub = pg.evaluate("(()=>{const s=window.__eqMem;const l=s.lotes.find(x=>x.estado==='publicado');return [l.archivo_tecnico,s.tecnico[l.id].length,s.unidades[l.id].length,s.der[l.id].listos,s.lotes.length]})()")
    chk('publicación completada tras reanudar los originales', pub == ['ux_t.xlsx', 40, 50, True, 1], pub)
    b.close()

    # ── 7g. Descarte solo por acción explícita ──
    b, pg, errs = page(p, ADM, equipos=PREV, eqServidor=True, eqFail={'rpc': 'derivados_agregar', 'call': 1, 'times': 100000, 'code': '57014'})
    admin(pg); pg.evaluate("EQ.upload.delaysMs=[5,5,5,5,5,5]")
    sel(pg, 'tecnico', F1); sel(pg, 'unidades', F2); pg.wait_for_function("!/Analizando/.test(eqSummary.textContent)", timeout=60000)
    pg.click('#eqPublishBtn'); confirm(pg); pg.wait_for_function("!_eqBusy", timeout=120000); pg.wait_for_timeout(300)
    pg.click('#eqDiscardBtn'); t = confirm(pg, False)
    chk('descartar pide confirmación; al cancelar el lote se conserva', t[0] == 'Descartar publicación interrumpida' and prep(pg)['lote'] is not None, t)
    pg.click('#eqDiscardBtn'); confirm(pg, True); pg.wait_for_timeout(500)
    st = prep(pg)
    chk('descartar (confirmado): se elimina el lote interrumpido; la versión publicada no cambia', st['lote'] is None and st['pub'] == 'anterior_t.xlsx' and
        pg.evaluate("getComputedStyle(eqPendBox).display") == 'none', st)
    b.close()

    # ── 8. Roles ──
    for user, role in ((SA, 'superadmin'), (ADM, 'admin'), (USR, 'user')):
        b, pg, errs = page(p, user, rnSintetico={'n': 30}, acSintetico={'n': 30}, equiposSintetico=EQ_SINT, eqServidor=True, eqDerivados=True)
        ok = True
        for mod in ('reno', 'acc', 'imei'):
            open_mod(pg, mod); ok = ok and cards(pg, mod) > 0
        r = pg.evaluate("authClient().rpc('posicion_uptime_equipos_derivados_iniciar',{p_lote_id:(window.__eqMem.lotes.find(l=>l.estado==='publicado')||{}).id}).then(r=>r.error?r.error.message:'ok')")
        chk(f'rol {role}: consulta los tres módulos; preparación de datos derivados {"permitida" if role != "user" else "rechazada"}',
            ok and ((r == 'ok') if role != 'user' else (r == 'PU_NOT_AUTHORIZED')), (ok, r))
        b.close()

    # ── 9. Bibliotecas externas: versión única, integridad (SRI) y respaldo ──
    from harness import route as hroute
    def page_cdn(p, mode):
        b = p.chromium.launch(); pg = b.new_page(); errs = []; reqs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        def rt(r):
            u = r.request.url
            if not u.startswith('https://'): return r.continue_()
            reqs.append(u)
            if u.startswith('https://cdn.jsdelivr.net/') and mode == 'caido': return r.abort()
            if u.startswith('https://cdn.jsdelivr.net/') and mode == 'alterado' and u.endswith('xlsx.full.min.js'):
                return r.fulfill(status=200, body='window.XLSX={alterado:true};', content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'})
            return hroute(r)
        pg.route('**/*', rt)
        pg.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock(USR, dict(USERS))) + ';')
        pg.goto('file://' + os.path.abspath(HTML)); pg.wait_for_timeout(800)
        pg.wait_for_function("window.authState && authState.ready", timeout=10000)
        return b, pg, errs, reqs
    b, pg, errs, reqs = page_cdn(p, 'normal')
    tags = pg.evaluate("[...document.scripts].filter(s=>s.src).map(s=>({src:s.src,sri:s.integrity,co:s.crossOrigin}))")
    libs = ['xlsx@0.18.5', 'chart.js@4.4.1', 'html2canvas@1.4.1', 'jspdf@2.5.1', 'dexie@3.2.4', '@supabase/supabase-js@2.120.0']
    chk('CDN: una sola versión explícita de cada biblioteca, sin duplicados', [sum(1 for t in tags if l in t['src']) for l in libs] == [1] * 6 and len(tags) == 6, [t['src'] for t in tags])
    chk('CDN: integridad SHA-384 y crossorigin en las bibliotecas (Supabase simulado en pruebas)', all(t['sri'].startswith('sha384-') and t['co'] == 'anonymous' for t in tags if 'supabase' not in t['src']), tags)
    chk('CDN: las bibliotecas cargan y superan la integridad (sin respaldo)', pg.evaluate("[!!window.XLSX&&!!XLSX.read,!!window.Chart,!!window.html2canvas,!!window.jspdf,!!window.Dexie,!!window.supabase,__CDN.fallos.length]") == [True] * 6 + [0])
    WK = 'https://posicion-uptime-canva.vladimirzepahua.workers.dev/'   # Worker de Canva del portal (no es un CDN)
    chk('CDN: solo bibliotecas públicas (ningún archivo del portal ni dato se pide a un CDN)', all(('cdn.jsdelivr.net/npm/' in u or 'unpkg.com/' in u or 'drive.google.com' in u or u.startswith(WK)) for u in reqs), [u for u in reqs if 'npm/' not in u][:5])
    chk('Worker de Canva: al iniciar solo se consulta su disponibilidad (/health, sin datos)', all(u == WK + 'health' for u in reqs if u.startswith(WK)), [u for u in reqs if u.startswith(WK)])
    pg.wait_for_timeout(300)
    chk('CDN: el Web Worker usa la misma dirección versionada de SheetJS que la página verificó', pg.evaluate("cdnXlsxWorkerUrl()===document.querySelector('script[src*=\"xlsx@0.18.5\"]').src"))
    b.close()
    b, pg, errs, reqs = page_cdn(p, 'caido')
    chk('CDN principal caído: respaldo en unpkg con la misma integridad y la aplicación funciona',
        pg.evaluate("[!!window.XLSX&&!!XLSX.read,!!window.Chart,!!window.Dexie,!!window.supabase,__CDN.fallos.length]") == [True, True, True, True, 6] and
        len([u for u in reqs if u.startswith('https://unpkg.com/')]) >= 6 and not errs, (pg.evaluate("__CDN.fallos"), errs))
    b.close()
    b, pg, errs, reqs = page_cdn(p, 'alterado')
    chk('archivo alterado en el CDN principal: la integridad lo bloquea y se usa el respaldo verificado',
        pg.evaluate("!!window.XLSX && !XLSX.alterado && typeof XLSX.read==='function'") and pg.evaluate("__CDN.fallos") == ['xlsx@0.18.5/dist/xlsx.full.min.js'], pg.evaluate("__CDN.fallos"))
    b.close()

ok = sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res) - ok}  SKIP: 0  (total ejecutadas: {len(res)})")
sys.exit(0 if ok == len(res) else 1)
