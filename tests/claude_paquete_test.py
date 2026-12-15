"""PR #30 — «Preparar para Claude»: paquete JSON ejecutivo y agregado (buildAIReportPackage).
Datos 100 % sintéticos generados aquí. Las pruebas se ejecutan en el navegador local: no se envía
información a Claude, Canva ni ningún otro servicio (se verifica que no haya peticiones de red).
Uso: TZ=UTC python tests/claude_paquete_test.py [ruta_index.html]"""
import sys, os, re, json, datetime, openpyxl
from playwright.sync_api import sync_playwright
from harness import route, auth_mock, HTML_DEFAULT, FIX
HTML = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else HTML_DEFAULT)
res = []
def chk(n, c, d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n, '' if c else str(d)[:700])

# ── Fixtures sintéticos ──────────────────────────────────────────────────
HOY = datetime.datetime.combine(datetime.date.today(), datetime.time(8, 30)); VIEJA = HOY - datetime.timedelta(days=5)
DU = FIX + 'cl_dia_u.xlsx'; DP = FIX + 'cl_dia_p.xlsx'
ECOS = [f'ZX9-{i:03d}' for i in range(1, 11)]
# Columnas sensibles adicionales (sintéticas) para comprobar que nunca llegan al paquete
wb = openpyxl.Workbook(); ws = wb.active; ws.append(['# Economico', 'Tipo', 'IMEI', 'ICCID', 'VIN', 'Operador', 'Teléfono', 'Correo'])
for i, e in enumerate(ECOS): ws.append([e, 'Tractocamión', f'35693209{i:07d}', f'8952140000{i:09d}', f'3AKJHHDR{i:09d}', f'Operador Sintético {i}', f'55{i:08d}', f'operador{i}@ejemplo-sintetico.mx'])
wb.save(DU)
gps = [HOY]*4 + [VIEJA]*2 + ['N/A']*2          # ZX9-001..008; 009 y 010 no aparecen en posiciones
cam = [HOY]*3 + [VIEJA]*2 + ['N/A']*3
wb = openpyxl.Workbook(); ws = wb.active; ws.append(['# Economico', 'GPS Módem', 'DriverCoach'])
for i in range(8): ws.append([ECOS[i], gps[i], cam[i]])
wb.save(DP)

UT = FIX + 'cl_ut.xlsx'
VEH = {'QWV-0001': ('Queclink', {9: 95, 10: 93}),   # 94   → alto
       'QWV-0002': ('Queclink', {9: 80, 10: 60}),   # 70   → medio (umbral exacto)
       'QWV-0003': ('Teltonika', {10: 90}),          # 90   → alto (umbral exacto)
       'QWV-0004': ('Teltonika', {9: 69.9}),         # 69.9 → bajo
       'QWV-0005': ('Ruptela', {9: 89.9})}           # 89.9 → medio
wb = openpyxl.Workbook(); ws = wb.active; ws.append(['Num vehiculo', 'last_date', '% Conectado', 'Modelo de equipo', 'IMEI', 'Operador', 'Correo'])
for k, (v, (mod, p)) in enumerate(VEH.items()):
    for m, t in p.items():
        for d in (1, 8, 15, 22): ws.append([v, datetime.datetime(2026, m, d, 6), t / 100, mod, f'86012304{k:07d}', f'Operador Sintético M{k}', f'm{k}@ejemplo-sintetico.mx'])
wb.save(UT)

PROHIBIDO = [r'ZX9-\d{3}', r'QWV-\d{4}', r'Operador Sint', r'ejemplo-sintetico', r'35693209|86012304|8952140000|3AKJHHDR', r'\b55\d{8}\b', r'[\w.+-]+@[\w-]+\.[\w.]+', r'\b\d{15}\b', r'\b89\d{17,19}\b', r'\b[A-HJ-NPR-Z0-9]{17}\b',
             r'access_token|refresh_token|Bearer|sb_publishable|service_role|apikey|password|secret', r'"mock"']
def privacidad(txt):
    return [p for p in PROHIBIDO if re.search(p, txt)]
CLAVES = ['schema_version', 'source', 'report_type', 'generated_at', 'timezone', 'report_date', 'filters', 'data_scope', 'metrics', 'monthly_trend', 'methodology', 'privacy']

def calcular(pg):
    pg.evaluate("openModalDoble()"); pg.wait_for_timeout(900)
    if pg.evaluate("document.getElementById('modalBg').classList.contains('show')"):
        pg.evaluate("()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';btnGo.click()}")
    pg.wait_for_timeout(1500)
DOM_UT = """()=>({veh:+utKpiVeh.textContent, avg:utKpiAvg.textContent, bajo:+utKpiBad.textContent, meses:+utKpiMeses.textContent,
  alto:+utGlobHigh.textContent, altoPct:utGlobHighPct.textContent, low:+utGlobLow.textContent, lowPct:utGlobLowPct.textContent})"""
def igual_dashboard(pg, p):
    d = pg.evaluate(DOM_UT); m = p['metrics']
    ok = (d['veh'] == m['unique_vehicles'] and d['avg'] == '%.1f%%' % m['avg_uptime_pct'] and d['bajo'] == m['levels']['low'] and d['meses'] == m['months_analyzed']
          and d['alto'] == m['levels']['high'] and d['altoPct'].startswith('%.1f%%' % m['levels_pct']['high']) and d['low'] == m['levels']['low'] and d['lowPct'].startswith('%.1f%%' % m['levels_pct']['low'])
          and m['levels']['medium'] == m['unique_vehicles'] - m['levels']['high'] - m['levels']['low'])
    return ok, (d, m)
def pkg(pg, tab): return pg.evaluate(f"JSON.parse(JSON.stringify(buildAIReportPackage('{tab}')))")
def toast(pg): return pg.evaluate("document.getElementById('toastTxt').textContent")

with sync_playwright() as pw:
    br = pw.chromium.launch()
    ctx = br.new_context(timezone_id='America/Mexico_City', accept_downloads=True)
    ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
    ctx.add_init_script('window.__SB_MOCK__=' + json.dumps(auth_mock()) + ';')
    externas = []
    def enrutar(r):
        u = r.request.url
        if u.startswith('https://'): return route(r, 'load')
        return r.continue_()
    ctx.route('**/*', enrutar)
    pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('file://' + HTML); pg.wait_for_function("window.authState && authState.ready", timeout=10000); pg.wait_for_timeout(500)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500)

    # ═══ Sin información cargada ═══
    pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(300)
    r = pg.evaluate("prepararParaClaude('pos')"); pg.wait_for_timeout(200)
    chk('sin datos (Día): no genera paquete y avisa', r == {'ok': False, 'error': 'sin_datos'} and 'No hay un reporte de Uptime del Día' in toast(pg), (r, toast(pg)))
    r = pg.evaluate("prepararParaClaude('uptime')")
    chk('sin datos (Mensual): no genera paquete y avisa', r == {'ok': False, 'error': 'sin_datos'}, r)

    # ═══ UPTIME DEL DÍA ═══
    pg.set_input_files('#fileInputUnidades', DU); pg.wait_for_timeout(700); pg.set_input_files('#fileInputPosiciones', DP); pg.wait_for_timeout(700)
    calcular(pg)
    bar = pg.evaluate("""()=>{const b=document.getElementById('btnClaudePos');const bar=b.parentElement;
      return {enBarra:bar.getAttribute('aria-label')==='Exportar reporte', ids:[...bar.querySelectorAll('button')].map(x=>x.id||x.textContent.trim().slice(0,14)), texto:b.textContent.trim(), visible:b.offsetParent!==null}}""")
    chk('Día: botón «Preparar para Claude» en la barra de acciones existente', bar['enBarra'] and bar['texto'] == 'Preparar para Claude' and bar['visible'] and bar['ids'][-1] == 'btnClaudePos', bar)
    d = pkg(pg, 'pos'); m = d['metrics']
    chk('Día: estructura con todas las claves requeridas', list(d.keys()) == CLAVES, list(d.keys()))
    chk('Día: tipo, zona horaria y fecha', d['report_type'] == 'uptime_del_dia' and d['timezone'] == 'America/Mexico_City' and re.match(r'^\d{4}-\d\d-\d\d$', d['report_date']) and re.match(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d-0[56]:00$', d['generated_at']), (d['report_date'], d['generated_at']))
    chk('Día: total de unidades analizadas = 10', m['total_units'] == 10, m)
    chk('Día: GPS con equipo 8, posicionando 4, sin posición 4, sin equipo 2, 50.0 %',
        m['gps'] == {'with_device': 8, 'positioning': 4, 'not_positioning': 4, 'without_device': 2, 'positioning_pct': 50.0, 'positioning_pct_denominator': 'unidades con equipo GPS'}, m['gps'])
    chk('Día: cámaras con equipo 7, posicionando 3, sin posición 4, sin equipo 3, 42.9 %',
        m['camera'] == {'with_device': 7, 'positioning': 3, 'not_positioning': 4, 'without_device': 3, 'positioning_pct': 42.9, 'positioning_pct_denominator': 'unidades con cámara'}, m['camera'])
    chk('Día: GPS y cámara posicionando simultáneamente = 3', m['gps_and_camera_positioning'] == 3, m)
    chk('Día: «sin equipo» y «sin posición» se distinguen y suman el total', m['gps']['with_device'] + m['gps']['without_device'] == 10 and m['camera']['with_device'] + m['camera']['without_device'] == 10 and 'Sin equipo' in d['methodology']['without_device'] and 'tiene dispositivo' in d['methodology']['not_positioning'])
    dom = pg.evaluate("({gT:+gTotal.textContent,gP:+gPosN.textContent,gN:+gNegN.textContent,cT:+cTotal.textContent,cP:+cPosN.textContent,cN:+cNegN.textContent,t:+tAll.textContent,gPct:gPosPct.textContent,cPct:cPosPct.textContent})")
    chk('Día: corresponde con los indicadores del reporte en pantalla',
        dom['gT'] == m['gps']['with_device'] and dom['gP'] == m['gps']['positioning'] and dom['gN'] == m['gps']['not_positioning'] and dom['cT'] == m['camera']['with_device'] and dom['cP'] == m['camera']['positioning'] and dom['cN'] == m['camera']['not_positioning'] and dom['t'] == m['total_units'] and dom['gPct'].startswith('%.1f%%' % m['gps']['positioning_pct']) and dom['cPct'].startswith('%.1f%%' % m['camera']['positioning_pct']), (dom, m))
    cv = pg.evaluate("buildReportPayload('pos')")
    chk('Día: coincide con los datos que ya usa la exportación a Canva', cv['total_tractocamiones'] == '10' and cv['gps_posicionando'] == '4 / 8' and cv['cam_posicionando'] == '3 / 7' and cv['pct_gps'] == '50.0%' and cv['pct_cam'] == '42.9%' and cv['ambos_posicionando'] == '3', cv)
    t = json.dumps(d, ensure_ascii=False)
    chk('Día: sin identificadores individuales ni datos personales', not privacidad(t), privacidad(t))
    chk('Día: declaración de privacidad agregada', d['privacy']['level'] == 'agregado' and d['privacy']['contains_individual_identifiers'] is False and d['privacy']['contains_source_rows'] is False)
    chk('Día: tendencia mensual vacía (no aplica)', d['monthly_trend'] == [])

    # Copia + descarga + sin peticiones de red
    reqs = []; pg.on('request', lambda q: reqs.append(q.url))
    with pg.expect_download(timeout=10000) as dl: pg.click('#btnClaudePos')
    pg.wait_for_timeout(400)
    ruta = FIX + 'cl_dia_paquete.json'; dl.value.save_as(ruta)
    archivo = open(ruta, encoding='utf-8').read(); portapapeles = pg.evaluate("navigator.clipboard.readText()")
    chk('Día: descarga un .json con nombre del reporte y fecha', re.match(r'^uptime-position-dia-\d{4}-\d\d-\d\d\.json$', dl.value.suggested_filename), dl.value.suggested_filename)
    jd = json.loads(archivo)
    chk('Día: el archivo es JSON legible (indentado) con el mismo contenido', archivo.startswith('{\n  "schema_version"') and {k: v for k, v in jd.items() if k != 'generated_at'} == {k: v for k, v in d.items() if k != 'generated_at'})
    chk('Día: el portapapeles contiene el mismo JSON', portapapeles.strip() == archivo.strip())
    chk('Día: notificación de listo para Claude', 'copiado al portapapeles y descargado' in toast(pg), toast(pg))
    chk('Día: no hubo peticiones de red al preparar el paquete', not [u for u in reqs if re.match(r'^(https?|wss?):', u)], reqs)

    # Portapapeles no disponible → descarga igualmente
    pg.evaluate("()=>{ window.__clip0=navigator.clipboard.writeText.bind(navigator.clipboard); navigator.clipboard.writeText=()=>Promise.reject(new Error('denegado')); }")
    with pg.expect_download(timeout=10000) as dl2: pg.click('#btnClaudePos')
    pg.wait_for_timeout(300)
    chk('sin portapapeles: descarga el archivo y lo informa', dl2.value.suggested_filename.endswith('.json') and 'No se pudo copiar al portapapeles' in toast(pg), toast(pg))
    pg.evaluate("()=>{ navigator.clipboard.writeText=window.__clip0; }")
    pg.evaluate("()=>{ window.__blob0=URL.createObjectURL; URL.createObjectURL=()=>{throw new Error('x')}; }")
    r = pg.evaluate("prepararParaClaude('pos')")
    chk('sin descarga: copia al portapapeles y lo informa', r == {'ok': True, 'copiado': True, 'descargado': False} and 'No se pudo descargar' in toast(pg), (r, toast(pg)))
    pg.evaluate("()=>{ URL.createObjectURL=window.__blob0; }")

    # Limpiar → ya no hay paquete del cliente anterior
    pg.evaluate("resetUptimeDia()")
    r = pg.evaluate("prepararParaClaude('pos')")
    chk('Día: tras «Limpiar archivos» no queda información del cliente anterior', r.get('error') == 'sin_datos', r)

    # ═══ UPTIME MENSUAL ═══
    pg.evaluate("homeReturn()"); pg.wait_for_timeout(300); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(300)
    pg.set_input_files('#utFileInput', UT); pg.wait_for_timeout(2500)
    ids = pg.evaluate("[...document.querySelectorAll('#utAcciones button')].map(b=>b.id)")
    chk('Mensual: botón en la barra de acciones superior junto a las exportaciones', ids == ['btnExportCanvaUt', 'btnExportXlsxUt', 'btnUtPdf', 'btnClaudeUt'], ids)
    p = pkg(pg, 'uptime'); m = p['metrics']
    chk('Mensual: estructura con todas las claves requeridas', list(p.keys()) == CLAVES, list(p.keys()))
    chk('Mensual: 5 vehículos únicos y uptime promedio 82.8 %', m['unique_vehicles'] == 5 and m['avg_uptime_pct'] == 82.8, m)
    chk('Mensual: umbrales (90 → alto, 70 → medio, 89.9 → medio, 69.9 → bajo)', m['levels'] == {'high': 2, 'medium': 2, 'low': 1}, m['levels'])
    chk('Mensual: porcentajes con vehículos únicos como denominador (40/40/20)', m['levels_pct'] == {'high': 40.0, 'medium': 40.0, 'low': 20.0} and abs(sum(m['levels_pct'].values()) - 100) < 0.2, m['levels_pct'])
    chk('Mensual: meses analizados y alcance de los datos', m['months_analyzed'] == 2 and p['data_scope']['records_included'] == 7 and p['data_scope']['records_total'] == 7 and p['data_scope']['vehicles_total'] == 5 and [x['month'] for x in p['data_scope']['months']] == ['2026-09', '2026-10'], p['data_scope'])
    tr = {x['month']: x for x in p['monthly_trend']}
    chk('Mensual: tendencia septiembre (4 vehículos, 83.7 %, 1/2/1)', tr['2026-09']['vehicles'] == 4 and tr['2026-09']['avg_uptime_pct'] == 83.7 and tr['2026-09']['levels'] == {'high': 1, 'medium': 2, 'low': 1} and tr['2026-09']['levels_pct'] == {'high': 25.0, 'medium': 50.0, 'low': 25.0}, tr['2026-09'])
    chk('Mensual: tendencia octubre (3 vehículos, 81.0 %, 2/0/1)', tr['2026-10']['vehicles'] == 3 and tr['2026-10']['avg_uptime_pct'] == 81.0 and tr['2026-10']['levels'] == {'high': 2, 'medium': 0, 'low': 1} and tr['2026-10']['levels_pct'] == {'high': 66.7, 'medium': 0.0, 'low': 33.3}, tr['2026-10'])
    cv = pg.evaluate("buildReportPayload('uptime')"); f = pg.evaluate("(()=>{const s=getUtFleetSummary(utFiltered);return {t:s.total,a:s.avgUptime,h:s.high,m:s.med,l:s.low}})()")
    chk('Mensual: coincide con getUtFleetSummary y con la exportación a Canva', m['unique_vehicles'] == f['t'] and m['avg_uptime_pct'] == round(f['a'], 1) and cv['total_vehiculos'] == '5' and cv['uptime_promedio'] == '82.8%' and cv['vehiculos_alto'] == '2' and cv['porcentaje_bajo'] == '20.0%', (cv, f))
    ok, det = igual_dashboard(pg, p)
    chk('Mensual sin filtros: coincide con los KPIs del dashboard (vehículos, promedio, alto, bajo, meses, %)', ok, det)
    chk('Mensual: sin filtros activos', p['filters']['any_active'] is False and p['filters']['month'] is None)

    # Filtros activos
    pg.select_option('#utFilterMes', '2026-10'); pg.wait_for_timeout(400)
    p = pkg(pg, 'uptime'); m = p['metrics']
    chk('Mensual con filtro de mes: solo octubre (3 vehículos, 3 de 7 registros)', m['unique_vehicles'] == 3 and p['data_scope']['records_included'] == 3 and p['data_scope']['records_total'] == 7 and p['filters']['month']['value'] == '2026-10' and p['filters']['any_active'], (m, p['filters']))
    chk('Mensual con filtro de mes: tendencia con un solo mes', [x['month'] for x in p['monthly_trend']] == ['2026-10'])
    ok, det = igual_dashboard(pg, p)
    chk('Mensual con filtro de mes: coincide con los KPIs del dashboard filtrado', ok, det)
    pg.select_option('#utFilterMes', '2026-09'); pg.select_option('#utFilterRange', 'med'); pg.wait_for_timeout(400)
    p = pkg(pg, 'uptime'); ok, det = igual_dashboard(pg, p)
    chk('Mensual con mes + nivel (sep, medio): 2 vehículos, paquete = dashboard filtrado y filtros declarados', ok and p['metrics']['unique_vehicles'] == 2 and p['filters']['level']['value'] == 'med' and p['filters']['month']['value'] == '2026-09' and p['data_scope']['records_included'] == pg.evaluate("utFiltered.length") == 2, (det, p['filters']))
    pg.select_option('#utFilterRange', '')
    pg.select_option('#utFilterMes', ''); pg.wait_for_timeout(300)
    mods = pg.evaluate("[...utFilterModelo.options].map(o=>o.value)")
    pg.select_option('#utFilterModelo', [v for v in mods if 'Teltonika' in v][0]); pg.wait_for_timeout(400)
    pg.fill('#utSearch', 'QWV-0003'); pg.wait_for_timeout(500)
    p = pkg(pg, 'uptime'); t = json.dumps(p, ensure_ascii=False)
    chk('Mensual con modelo + búsqueda: indicadores del subconjunto (1 vehículo, 90 %, alto)', p['metrics']['unique_vehicles'] == 1 and p['metrics']['avg_uptime_pct'] == 90.0 and p['metrics']['levels']['high'] == 1, p['metrics'])
    ok, det = igual_dashboard(pg, p)
    chk('Mensual con modelo + búsqueda: coincide con los KPIs del dashboard filtrado', ok, det)
    chk('Mensual: la búsqueda se declara pero su texto (posible identificador) no se incluye', p['filters']['search_applied'] is True and 'QWV-0003' not in t and 'Teltonika' in p['filters']['equipment_model']['label'])
    pg.fill('#utSearch', 'no-existe-xyz'); pg.wait_for_timeout(500)
    r = pg.evaluate("prepararParaClaude('uptime')")
    chk('Mensual: sin registros con los filtros → no genera y el botón queda deshabilitado', r.get('error') == 'sin_registros' and pg.evaluate("btnClaudeUt.disabled"), r)
    pg.click('#btnUtClear'); pg.wait_for_timeout(400)
    p = pkg(pg, 'uptime'); t = json.dumps(p, ensure_ascii=False)
    chk('Mensual: sin identificadores individuales ni datos personales', not privacidad(t), privacidad(t))
    chk('Mensual: metodología con umbrales y denominador', p['methodology']['levels'] == {'high': 'uptime >= 90%', 'medium': 'uptime >= 70% y < 90%', 'low': 'uptime < 70%'} and 'vehículos únicos' in p['methodology']['distribution_denominator'])

    # Agregación mensual por vehículo único: dos registros del mismo vehículo en el mismo mes cuentan una vez
    agg = pg.evaluate("""()=>{ const d0=utData, f0=utFiltered;
      const rows=[{vehiculo:'A',monthKey:'2026-11',uptime:100},{vehiculo:'A',monthKey:'2026-11',uptime:60},{vehiculo:'B',monthKey:'2026-11',uptime:95}];
      utData=rows.slice(); utFiltered=rows.slice();
      try { const p=buildAIReportPackage('uptime'); return {m:p.metrics, t:p.monthly_trend, s:p.data_scope}; } finally { utData=d0; utFiltered=f0; } }""")
    chk('agregación: el mismo vehículo en el mismo mes cuenta una vez (promedio 80 → medio)', agg['t'][0]['vehicles'] == 2 and agg['t'][0]['records'] == 3 and agg['t'][0]['levels'] == {'high': 1, 'medium': 1, 'low': 0} and agg['t'][0]['avg_uptime_pct'] == 87.5 and agg['t'][0]['levels_pct'] == {'high': 50.0, 'medium': 50.0, 'low': 0.0}, agg)
    chk('agregación: el resumen de flota usa vehículos únicos (2, no 3 registros)', agg['m']['unique_vehicles'] == 2 and agg['s']['records_included'] == 3, agg['m'])

    # Copia y descarga (Mensual)
    reqs2 = []; pg.on('request', lambda q: reqs2.append(q.url))
    with pg.expect_download(timeout=10000) as dl: pg.click('#btnClaudeUt')
    pg.wait_for_timeout(400)
    ruta = FIX + 'cl_ut_paquete.json'; dl.value.save_as(ruta); archivo = open(ruta, encoding='utf-8').read()
    chk('Mensual: descarga y copia el mismo JSON', re.match(r'^uptime-position-mensual-\d{4}-\d\d-\d\d\.json$', dl.value.suggested_filename) and pg.evaluate("navigator.clipboard.readText()").strip() == archivo.strip() and json.loads(archivo)['report_type'] == 'uptime_mensual', dl.value.suggested_filename)
    chk('Mensual: no hubo peticiones de red al preparar el paquete', not [u for u in reqs2 if re.match(r'^(https?|wss?):', u)], reqs2)
    json.dump(json.loads(archivo), open(FIX + 'ejemplo_paquete_mensual.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    json.dump(jd, open(FIX + 'ejemplo_paquete_dia.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    # Los cálculos y exportaciones existentes no cambian
    chk('existentes: «Limpiar archivos» sigue reiniciando el módulo', pg.evaluate("resetUptimeMensual(), utData.length===0 && prepararParaClaude && btnLimpiarMensual.disabled"))
    # Móvil y temas
    pg.set_input_files('#utFileInput', UT); pg.wait_for_timeout(2500)
    for tema in ('light', 'dark'):
        pg.evaluate(f"puTema.aplicar('{tema}')"); pg.wait_for_timeout(200)
        c = pg.evaluate("(()=>{const s=getComputedStyle(btnClaudeUt);return [s.color,s.backgroundColor,s.borderTopColor]})()")
        chk(f'tema {tema}: botón con colores del tema', c[0] != c[1], c)
    pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(300)
    mv = pg.evaluate("(()=>{const r=btnClaudeUt.getBoundingClientRect();return {l:r.left,r:r.right,w:innerWidth,sw:document.documentElement.scrollWidth}})()")
    chk('móvil: el botón cabe sin desbordar la pantalla', mv['l'] >= 0 and mv['r'] <= mv['w'] + 1 and mv['sw'] <= mv['w'] + 1, mv)
    chk('sin errores de página', not errs, errs)
    br.close()

n = len(res); f = res.count(False)
print(f'\n{n-f}/{n} PASS · {f} FAIL · 0 SKIP  (datos sintéticos; sin envíos a servicios externos)')
sys.exit(1 if f else 0)
