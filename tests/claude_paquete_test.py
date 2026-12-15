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
MODAL = """()=>{const m=document.getElementById('claudeModal'), ta=document.getElementById('claudeJson'), av=document.getElementById('claudeAviso');
  return {abierto:m.classList.contains('show'), visible:getComputedStyle(m).display!=='none', titulo:claudeModalTitulo.textContent, desc:claudeModalDesc.textContent,
    meta:[...claudeModalMeta.children].map(x=>x.textContent), texto:ta.value, readonly:ta.readOnly, aviso:av.textContent, avisoClase:av.className,
    botones:[...m.querySelectorAll('.claude-modal-acciones button')].map(b=>b.textContent.trim()), foco:document.activeElement&&document.activeElement.id}}"""
def modal(pg): return pg.evaluate(MODAL)
def sin_gen(x): return {k: v for k, v in x.items() if k != 'generated_at'}
def descargas_en(pg, accion, ms=1200):
    """Ejecuta la acción y devuelve las descargas que el navegador haya iniciado en ese lapso."""
    lst = []; h = lambda d: lst.append(d); pg.on('download', h)
    accion(); pg.wait_for_timeout(ms); pg.remove_listener('download', h); return lst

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

    # ── Ventana «Tu reporte está listo para Claude» (Día) ──
    reqs = []; pg.on('request', lambda q: reqs.append(q.url))
    pg.evaluate("navigator.clipboard.writeText('contenido-previo')")
    dls = descargas_en(pg, lambda: pg.click('#btnClaudePos'))
    v = modal(pg)
    chk('Día: al pulsar el botón se abre la ventana con el título indicado', v['abierto'] and v['visible'] and v['titulo'] == 'Tu reporte está listo para Claude', v['titulo'])
    chk('Día: descripción breve del contenido generado', 'Uptime del Día' in v['desc'] and '10 unidades' in v['desc'] and 'sin dispositivo' in v['desc'], v['desc'])
    chk('Día: botones Cerrar, Descargar JSON y Copiar JSON; foco en «Copiar JSON»', v['botones'] == ['Cerrar', 'Descargar JSON', 'Copiar JSON'] and v['foco'] == 'claudeCopiarBtn', (v['botones'], v['foco']))
    jd = json.loads(v['texto'])
    chk('Día: el área de texto es de solo lectura y muestra el JSON íntegro e indentado', v['readonly'] and v['texto'].startswith('{\n  "schema_version"') and sin_gen(jd) == sin_gen(d) and list(jd.keys()) == CLAVES)
    chk('Día: el JSON visible no contiene identificadores ni datos personales', not privacidad(v['texto']), privacidad(v['texto']))
    chk('Día: no se descarga ni se copia nada automáticamente', not dls and pg.evaluate("navigator.clipboard.readText()") == 'contenido-previo', [x.suggested_filename for x in dls])
    pg.click('#claudeCopiarBtn'); pg.wait_for_timeout(300)
    v = modal(pg)
    chk('Día: «Copiar JSON» copia exactamente el JSON mostrado', pg.evaluate("navigator.clipboard.readText()") == v['texto'] and 'copiado' in v['aviso'] and 'ok' in v['avisoClase'], v['aviso'])
    # Descarga solo a petición, sin afirmar éxito no confirmado
    with pg.expect_download(timeout=10000) as dl: pg.click('#claudeDescargarBtn')
    pg.wait_for_timeout(300)
    ruta = FIX + 'cl_dia_paquete.json'; dl.value.save_as(ruta); archivo = open(ruta, encoding='utf-8').read()
    v = modal(pg)
    chk('Día: «Descargar JSON» descarga el mismo JSON con nombre del reporte y fecha', re.match(r'^uptime-position-dia-\d{4}-\d\d-\d\d\.json$', dl.value.suggested_filename) and archivo.strip() == v['texto'].strip(), dl.value.suggested_filename)
    chk('Día: tras la descarga el aviso no afirma un éxito que el navegador no confirma', 'Se solicitó la descarga' in v['aviso'] and not re.search(r'descargado|guardado', v['aviso'], re.I) and v['abierto'], v['aviso'])
    chk('Día: no hubo peticiones de red al generar, copiar o descargar', not [u for u in reqs if re.match(r'^(https?|wss?):', u)], reqs)

    # Portapapeles bloqueado → contenido seleccionado para copia manual (Ctrl + C)
    pg.evaluate("()=>{ window.__clip0=navigator.clipboard.writeText.bind(navigator.clipboard); navigator.clipboard.writeText=()=>Promise.reject(new Error('denegado')); window.__exec0=document.execCommand; document.execCommand=()=>false; }")
    r = pg.evaluate("copiarJsonClaude()"); pg.wait_for_timeout(200)
    sel = pg.evaluate("(()=>{const t=claudeJson;return {foco:document.activeElement===t, ini:t.selectionStart, fin:t.selectionEnd, total:t.value.length, sel:String(t.value.substring(t.selectionStart,t.selectionEnd)).length}})()")
    v = modal(pg)
    chk('portapapeles bloqueado: selecciona todo el JSON e indica Ctrl + C', r == {'ok': False, 'via': 'manual'} and sel['foco'] and sel['ini'] == 0 and sel['fin'] == sel['total'] and 'Ctrl + C' in v['aviso'] and 'warn' in v['avisoClase'], (r, sel, v['aviso']))
    pg.evaluate("()=>{ Object.defineProperty(navigator,'clipboard',{value:undefined,configurable:true}); }")
    r = pg.evaluate("copiarJsonClaude()")
    chk('sin Clipboard API: misma alternativa de selección manual', r == {'ok': False, 'via': 'manual'} and 'Ctrl + C' in modal(pg)['aviso'], r)
    pg.evaluate("()=>{ document.execCommand=()=>true; }")
    r = pg.evaluate("copiarJsonClaude()")
    chk('sin Clipboard API pero con copia del documento: se informa copiado', r == {'ok': True, 'via': 'execCommand'}, r)
    pg.evaluate("()=>{ delete navigator.clipboard; document.execCommand=window.__exec0; navigator.clipboard.writeText=window.__clip0; }")
    chk('se restablece el portapapeles real para las siguientes pruebas', pg.evaluate("typeof navigator.clipboard.writeText==='function'"))

    # Descarga bloqueada (falla al crear el archivo) → aviso y JSON visible
    pg.evaluate("()=>{ window.__blob0=URL.createObjectURL; URL.createObjectURL=()=>{throw new Error('bloqueado')}; }")
    r = pg.evaluate("descargarJsonClaude()"); v = modal(pg)
    chk('descarga bloqueada: aviso dentro de la plataforma y JSON visible', r == {'ok': False, 'via': 'error'} and 'No se pudo iniciar la descarga' in v['aviso'] and v['abierto'] and json.loads(v['texto'])['report_type'] == 'uptime_del_dia', (r, v['aviso']))
    pg.evaluate("()=>{ URL.createObjectURL=window.__blob0; }")
    # Entorno de artefactos sin capacidad de descargas → no intenta el enlace (evita el aviso del entorno)
    pg.evaluate("()=>{ window.claude={ use: async (n)=>null }; }")
    dls = descargas_en(pg, lambda: pg.evaluate("descargarJsonClaude().then(r=>window.__r=r)"))
    v = modal(pg)
    chk('artefacto sin descargas: no dispara la descarga y avisa que copie el JSON', not dls and pg.evaluate("window.__r") == {'ok': False, 'via': 'no_disponible'} and 'no están disponibles' in v['aviso'] and v['abierto'] and len(v['texto']) > 500, (v['aviso'], len(dls)))
    pg.evaluate("()=>{ window.claude={ use: async (n)=>n==='downloads'?{save: async ()=>{ throw Object.assign(new Error('declined'),{code:'declined'}); }}:null }; }")
    r = pg.evaluate("descargarJsonClaude()")
    chk('artefacto: descarga rechazada o cancelada → aviso y JSON visible', r == {'ok': False, 'via': 'artefacto_rechazada'} and 'no se completó' in modal(pg)['aviso'], r)
    pg.evaluate("()=>{ window.__guardado=null; window.claude={ use: async (n)=>n==='downloads'?{save: async (o)=>{ window.__guardado=o; }}:null }; }")
    r = pg.evaluate("descargarJsonClaude()")
    g = pg.evaluate("window.__guardado")
    chk('artefacto con descargas: guarda el mismo JSON con su nombre y lo confirma', r == {'ok': True, 'via': 'artefacto'} and g['filename'].startswith('uptime-position-dia-') and g['data'].strip() == modal(pg)['texto'].strip() and 'guardado' in modal(pg)['aviso'], r)
    pg.evaluate("()=>{ delete window.claude; }")
    # Cerrar: Esc y botón; el foco vuelve al botón que la abrió
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    chk('Esc cierra la ventana y devuelve el foco al botón', not modal(pg)['abierto'] and pg.evaluate("document.activeElement && document.activeElement.id") == 'btnClaudePos', pg.evaluate("document.activeElement && document.activeElement.id"))
    pg.click('#btnClaudePos'); pg.wait_for_timeout(200); pg.click('#claudeCerrarBtn'); pg.wait_for_timeout(300)
    chk('el botón «Cerrar» cierra la ventana', not modal(pg)['abierto'])
    pg.click('#btnClaudePos'); pg.wait_for_timeout(200); pg.click('#claudeCerrarX'); pg.wait_for_timeout(300)
    chk('el botón × cierra la ventana', not modal(pg)['abierto'])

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

    # Ventana, copia y descarga (Mensual) con filtros activos
    pg.select_option('#utFilterMes', '2026-10'); pg.wait_for_timeout(400)
    esperado = pkg(pg, 'uptime')
    reqs2 = []; pg.on('request', lambda q: reqs2.append(q.url))
    dls = descargas_en(pg, lambda: pg.click('#btnClaudeUt'))
    v = modal(pg); jm = json.loads(v['texto'])
    chk('Mensual: la ventana muestra el JSON íntegro con los filtros vigentes', v['abierto'] and not dls and sin_gen(jm) == sin_gen(esperado) and jm['filters']['month']['value'] == '2026-10' and jm['metrics']['unique_vehicles'] == 3, jm['filters'])
    chk('Mensual: descripción y etiquetas del alcance (filtros y registros)', 'Uptime Mensual' in v['desc'] and '3 vehículos únicos' in v['desc'] and 'Con filtros activos' in v['meta'] and '3 de 7 registros' in v['meta'], (v['desc'], v['meta']))
    ok, det = igual_dashboard(pg, jm)
    chk('Mensual: el JSON de la ventana coincide con el dashboard filtrado', ok, det)
    pg.click('#claudeCopiarBtn'); pg.wait_for_timeout(300)
    chk('Mensual: «Copiar JSON» copia el JSON mostrado', pg.evaluate("navigator.clipboard.readText()") == v['texto'])
    with pg.expect_download(timeout=10000) as dl: pg.click('#claudeDescargarBtn')
    pg.wait_for_timeout(300)
    ruta = FIX + 'cl_ut_paquete.json'; dl.value.save_as(ruta); archivo = open(ruta, encoding='utf-8').read()
    chk('Mensual: «Descargar JSON» descarga el mismo JSON', re.match(r'^uptime-position-mensual-\d{4}-\d\d-\d\d\.json$', dl.value.suggested_filename) and archivo.strip() == v['texto'].strip(), dl.value.suggested_filename)
    chk('Mensual: no hubo peticiones de red', not [u for u in reqs2 if re.match(r'^(https?|wss?):', u)], reqs2)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    chk('Mensual: los filtros siguen activos tras cerrar la ventana', pg.evaluate("utFilterMes.value") == '2026-10' and pg.evaluate("utFiltered.length") == 3)
    json.dump(json.loads(archivo), open(FIX + 'ejemplo_paquete_mensual.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    json.dump(jd, open(FIX + 'ejemplo_paquete_dia.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    pg.select_option('#utFilterMes', ''); pg.wait_for_timeout(300)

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
    COLORES = """(()=>{const b=document.querySelector('#claudeModal .claude-modal-box'), t=claudeJson, h=claudeModalTitulo, p=claudeCopiarBtn;
      const c=x=>getComputedStyle(x); return {fondo:c(b).backgroundColor, titulo:c(h).color, taFondo:c(t).backgroundColor, taTexto:c(t).color, prim:c(p).backgroundColor, primTxt:c(p).color}})()"""
    def lum(c):
        v = [int(x) for x in re.findall(r'[\d.]+', c)[:3]]
        f = lambda x: (x/255)/12.92 if x/255 <= 0.03928 else ((x/255+0.055)/1.055)**2.4
        return 0.2126*f(v[0]) + 0.7152*f(v[1]) + 0.0722*f(v[2])
    def contraste(a, b):
        la, lb = lum(a), lum(b); return (max(la, lb)+0.05)/(min(la, lb)+0.05)
    for vp, nombre in (({'width': 1366, 'height': 900}, 'escritorio'), ({'width': 390, 'height': 844}, 'móvil')):
        pg.set_viewport_size(vp); pg.wait_for_timeout(200)
        col = {}
        for tema in ('light', 'dark'):
            pg.evaluate(f"puTema.aplicar('{tema}')"); pg.wait_for_timeout(150)
            pg.click('#btnClaudeUt'); pg.wait_for_timeout(350)
            g = pg.evaluate("""(()=>{const b=document.querySelector('#claudeModal .claude-modal-box').getBoundingClientRect(), t=claudeJson.getBoundingClientRect();
              const bs=[...document.querySelectorAll('#claudeModal .claude-modal-acciones button')].map(x=>x.getBoundingClientRect());
              return {b:[b.left,b.top,b.right,b.bottom], w:innerWidth, h:innerHeight, taH:t.height, ta_scroll:claudeJson.scrollHeight>claudeJson.clientHeight,
                botones:bs.every(r=>r.width>0&&r.left>=-1&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1), sw:document.documentElement.scrollWidth}})()""")
            col[tema] = pg.evaluate(COLORES)
            chk(f'{nombre} · tema {tema}: la ventana cabe en pantalla con el JSON desplazable y los botones visibles',
                g['b'][0] >= -1 and g['b'][1] >= -1 and g['b'][2] <= g['w'] + 1 and g['b'][3] <= g['h'] + 1 and g['taH'] >= 150 and g['ta_scroll'] and g['botones'] and g['sw'] <= g['w'] + 1, g)
            cc = col[tema]
            chk(f'{nombre} · tema {tema}: contraste legible (texto del JSON y botón principal ≥ 4.5:1)', contraste(cc['taTexto'], cc['taFondo']) >= 4.5 and contraste(cc['primTxt'], cc['prim']) >= 4.5, cc)
            pg.keyboard.press('Escape'); pg.wait_for_timeout(250)
        chk(f'{nombre}: la ventana cambia con el tema claro/oscuro', col['light']['taFondo'] != col['dark']['taFondo'] and col['light']['titulo'] != col['dark']['titulo'], col)
    chk('sin errores de página', not errs, errs)
    br.close()

n = len(res); f = res.count(False)
print(f'\n{n-f}/{n} PASS · {f} FAIL · 0 SKIP  (datos sintéticos; sin envíos a servicios externos)')
sys.exit(1 if f else 0)
