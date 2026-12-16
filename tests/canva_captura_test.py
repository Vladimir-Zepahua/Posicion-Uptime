"""Exportación a Canva: la imagen contiene EXCLUSIVAMENTE «GPS · Distribución» y «Cámara · Distribución»,
y «Preparar para Claude» ya no existe en el portal.
Las pruebas ejecutan la captura real (html2canvas + Chart.js) en Chromium con datos sintéticos; no se conecta
con Canva (la subida y el diseño se prueban con el simulador en canva_test.py).
Uso: TZ=UTC python tests/canva_captura_test.py [ruta_index.html]
Variable opcional CANVA_PNG_DIR: carpeta donde guardar los PNG compuestos para revisión visual."""
import sys, os, re, json, base64, datetime, openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page, HTML_DEFAULT, FIX
HTML = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else HTML_DEFAULT)
PNG_DIR = os.environ.get('CANVA_PNG_DIR', '')
res = []
def chk(n, c, d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n, '' if c else str(d)[:600])

HOY = datetime.datetime.combine(datetime.date.today(), datetime.time(8, 30)); VIEJA = HOY - datetime.timedelta(days=5)
def dia(pref, filas):
    """filas: lista de (gps, cam) con 'ok' | 'viejo' | 'NA'."""
    u = FIX + pref + '_u.xlsx'; p = FIX + pref + '_p.xlsx'
    wb = openpyxl.Workbook(); ws = wb.active; ws.append(['# Economico', 'Tipo'])
    for i in range(len(filas)): ws.append([f'{pref.upper()}-{i+1:03d}', 'Tractocamión'])
    wb.save(u); wb = openpyxl.Workbook(); ws = wb.active; ws.append(['# Economico', 'GPS Módem', 'DriverCoach'])
    v = lambda x: HOY if x == 'ok' else (VIEJA if x == 'viejo' else 'NA')
    for i, (g, c) in enumerate(filas): ws.append([f'{pref.upper()}-{i+1:03d}', v(g), v(c)])
    wb.save(p); return u, p
# A) 30 unidades: GPS 21 posicionan · 9 sin posición; Cámara 18 · 12; sin NA
A = dia('cap_a', [('ok' if i < 21 else 'viejo', 'ok' if i < 18 else 'viejo') for i in range(30)])
# B) 12 unidades con equipos NA: GPS 3 NA (5 ok, 4 sin posición); Cámara 5 NA (2 ok, 5 sin posición)
B = dia('cap_b', [('NA' if i < 3 else ('ok' if i < 8 else 'viejo'), 'NA' if i < 5 else ('ok' if i < 7 else 'viejo')) for i in range(12)])
UT = FIX + 'cap_ut.xlsx'
wb = openpyxl.Workbook(); ws = wb.active; ws.append(['Num vehiculo', 'last_date', '% Conectado', 'Modelo de equipo'])
for vh, mod, t in [('V-01', 'Queclink', .95), ('V-02', 'Teltonika', .60)]:
    for d in (1, 8, 15): ws.append([vh, datetime.datetime(2026, 10, d, 6), t, mod])
wb.save(UT)

def cargar_dia(pg, files):
    pg.set_input_files('#fileInputUnidades', files[0]); pg.wait_for_timeout(700)
    pg.set_input_files('#fileInputPosiciones', files[1]); pg.wait_for_timeout(700)
    pg.evaluate("openModalDoble()"); pg.wait_for_timeout(900)
    if pg.evaluate("modalBg.classList.contains('show')"):
        pg.evaluate("()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';btnGo.click()}")
    pg.wait_for_timeout(1800)

# Registra cada llamada a html2canvas: elemento capturado, su texto y el tema activo durante la captura
SPY = """()=>{ window.__h2c=[]; if(window.__h2cOrig) return; window.__h2cOrig=window.html2canvas;
  window.html2canvas=function(el,opt){ window.__h2c.push({id:el.id, texto:el.textContent.replace(/\\s+/g,' ').trim(), escala:opt.scale,
    fondo:opt.backgroundColor, tema:document.documentElement.getAttribute('data-theme'), botones:el.querySelectorAll('button,input,select').length});
    return window.__h2cOrig(el,opt); } }"""
# Huella del tablero original: instancias, datos y píxeles de las dos gráficas + DOM de #dash
HUELLA = """()=>{ const px=id=>{const c=document.getElementById(id); const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data; let h=0; for(let i=0;i<d.length;i+=7) h=(h*31+d[i])|0; return c.width+'x'+c.height+':'+h;};
  if(!window.__ref) window.__ref={gps:gpsDonutCh, cam:camDonutCh};
  return {mismas:window.__ref.gps===gpsDonutCh && window.__ref.cam===camDonutCh, ids:[gpsDonutCh.id,camDonutCh.id],
    datos:JSON.stringify([gpsDonutCh.data,camDonutCh.data]), px:[px('gpsDonut'),px('camDonut')],
    dom:document.getElementById('dash').innerHTML.length, tema:document.documentElement.getAttribute('data-theme'),
    subs:[gpsChartSub.textContent,camChartSub.textContent], cm:(document.getElementById('cmSearch')||{}).value} }"""
# Analiza el PNG compuesto: tamaño, geometría, fondo fuera de las tarjetas y colores de las series en cada columna
ANALIZA = """async(tabId)=>{
  const cv=await captureCanvaDistribucion(tabId); const g=cv._puDistribucion; const W=cv.width,H=cv.height;
  const d=cv.getContext('2d').getImageData(0,0,W,H).data;
  const fondo=[8,30,67]; const esFondo=(i)=>Math.abs(d[i]-fondo[0])<=2&&Math.abs(d[i+1]-fondo[1])<=2&&Math.abs(d[i+2]-fondo[2])<=2&&d[i+3]===255;
  const rects=[0,1].map(k=>({x0:g.margen+k*(g.columna+g.separacion), y0:g.margen, x1:g.margen+k*(g.columna+g.separacion)+g.columna, y1:g.margen+g.altos[k]}));
  const dentro=(x,y)=>rects.some(r=>x>=r.x0-1&&x<r.x1+1&&y>=r.y0-1&&y<r.y1+1);
  let fuera=0, fueraNoFondo=0;
  for(let y=0;y<H;y+=3) for(let x=0;x<W;x+=3){ if(dentro(x,y)) continue; fuera++; if(!esFondo((y*W+x)*4)) fueraNoFondo++; }
  const cerca=(i,c)=>Math.abs(d[i]-c[0])<12&&Math.abs(d[i+1]-c[1])<12&&Math.abs(d[i+2]-c[2])<12;
  const contar=(r,c)=>{let n=0; for(let y=r.y0;y<r.y1;y+=2) for(let x=r.x0;x<r.x1;x+=2) if(cerca((y*W+x)*4,c)) n++; return n;};
  const AZ1=[0,91,187], AZ2=[0,51,141], ROJO=[224,62,82], GRIS=[58,63,75];
  return {W,H,geo:g,fuera,fueraNoFondo,
    col:[{az1:contar(rects[0],AZ1), az2:contar(rects[0],AZ2), rojo:contar(rects[0],ROJO), gris:contar(rects[0],GRIS)},
         {az1:contar(rects[1],AZ1), az2:contar(rects[1],AZ2), rojo:contar(rects[1],ROJO), gris:contar(rects[1],GRIS)}],
    png: PNG_DIR ? cv.toDataURL('image/png') : ''};
}""".replace('PNG_DIR', 'true' if PNG_DIR else 'false')

def guardar_png(data_url, nombre):
    if PNG_DIR and data_url:
        os.makedirs(PNG_DIR, exist_ok=True)
        open(os.path.join(PNG_DIR, nombre), 'wb').write(base64.b64decode(data_url.split(',', 1)[1]))

with sync_playwright() as pw:
    b, pg, errs = new_page(pw, HTML); pg.set_viewport_size({'width': 1366, 'height': 900})
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(600)

    # ══ 1. «Preparar para Claude» eliminado ══
    chk('Claude: no existen #btnClaudePos, #btnClaudeUt ni #claudeModal',
        pg.evaluate("['btnClaudePos','btnClaudeUt','claudeModal','claudeJson'].every(id=>!document.getElementById(id))"))
    chk('Claude: no hay estilos .btn-claude ni .claude-* en las hojas de estilo',
        not pg.evaluate("[...document.styleSheets].some(s=>{try{return [...s.cssRules].some(r=>/\\.(btn-)?claude/.test(r.cssText))}catch(e){return false}})"))
    chk('Claude: funciones y variables del flujo retiradas',
        pg.evaluate("['prepararParaClaude','buildAIReportPackage','copiarJsonClaude','descargarJsonClaude','cerrarModalClaude','_claude','AI_PKG_SCHEMA'].every(n=>typeof window[n]==='undefined')"))
    src = open(HTML, encoding='utf-8').read()
    chk('Claude: index.html no contiene «Preparar para Claude» ni referencias a Claude', not re.search(r'claude', src, re.I))
    # Ningún manejador inline apunta a una función inexistente (referencias rotas tras eliminar código)
    rotas = pg.evaluate("""()=>{ const out=[]; document.querySelectorAll('*').forEach(el=>{ for(const a of el.attributes){ if(!/^on/.test(a.name)) continue;
        (a.value.match(/(?<![.\\w$])[A-Za-z_$][\\w$]*(?=\\s*\\()/g)||[]).forEach(f=>{ if(['if','return','function','typeof','new'].includes(f)) return;
          if(typeof window[f]==='undefined' && !(f in el)) out.push((el.id||el.tagName)+':'+a.name+':'+f); }); } }); return out; }""")
    chk('sin referencias JavaScript rotas en los manejadores de la interfaz', not rotas, rotas)

    # ══ 2. Captura en Uptime del Día (tema oscuro) ══
    cargar_dia(pg, A)
    pg.evaluate("puTema.aplicar ? puTema.aplicar('dark') : document.documentElement.setAttribute('data-theme','dark')"); pg.wait_for_timeout(300)
    chk('Claude: «Preparar para Claude» no aparece en Uptime del Día', 'Preparar para Claude' not in pg.evaluate("document.body.innerText"))
    chk('barra de Uptime del Día: Canva, XLSX y PDF', pg.evaluate("[...document.querySelectorAll('#dash > div:first-child > button')].map(b=>b.id||b.textContent.trim().slice(0,14))")[0] == 'btnExportCanvaPos' and
        pg.evaluate("document.querySelectorAll('#dash > div:first-child > button').length") == 3)
    h0 = pg.evaluate(HUELLA)
    chk('datos A: subtítulos dinámicos del reporte', h0['subs'] == ['30 equipos GPS · 0 sin equipo (NA)', '30 equipos Cámara · 0 sin equipo (NA)'], h0['subs'])
    pg.evaluate(SPY)
    a = pg.evaluate(ANALIZA, 'pos'); spy = pg.evaluate("window.__h2c")
    guardar_png(a['png'], 'canva_distribucion_A_oscuro.png')
    chk('captura: html2canvas solo sobre #cc-gps y #cc-cam (nunca el dashboard)', [s['id'] for s in spy] == ['cc-gps', 'cc-cam'], [s['id'] for s in spy])
    chk('captura: cada tarjeta lleva su título y su subtítulo dinámico',
        spy[0]['texto'] == 'GPS · Distribución ' + h0['subs'][0] and spy[1]['texto'] == 'Cámara · Distribución ' + h0['subs'][1], [s['texto'] for s in spy])
    chk('captura: las tarjetas no contienen botones, filtros ni buscadores', all(s['botones'] == 0 for s in spy), spy)
    chk('captura: tema de referencia oscuro y escala nítida (≥ 2×)', all(s['tema'] == 'dark' and s['escala'] >= 2 for s in spy), spy)
    chk('PNG: una sola imagen a dos columnas de igual ancho', a['geo']['columna'] > 0 and a['W'] == 2 * a['geo']['margen'] + 2 * a['geo']['columna'] + a['geo']['separacion'], a['geo'])
    chk('PNG: resolución suficiente y dentro de los límites de Canva', a['W'] >= 1800 and a['W'] <= 8000 and a['H'] <= 8000 and a['W'] * a['H'] <= 25000000, (a['W'], a['H']))
    chk('PNG: fuera de las dos tarjetas solo hay fondo institucional (#081E43)', a['fuera'] > 1000 and a['fueraNoFondo'] == 0, (a['fuera'], a['fueraNoFondo']))
    c0, c1 = a['col']
    chk('PNG: columna izquierda = gráfica GPS dibujada (azul GPS y rojo), sin la gráfica de Cámara', c0['az1'] > 300 and c0['rojo'] > 100 and c0['az2'] < 50, c0)
    chk('PNG: columna derecha = gráfica de Cámara dibujada (azul Cámara y rojo), sin la gráfica GPS', c1['az2'] > 300 and c1['rojo'] > 100 and c1['az1'] < 50, c1)
    chk('PNG: proporción de las rebanadas acorde a los datos (GPS 21/9 · Cámara 18/12)',
        0.45 < c0['rojo'] / max(1, c0['az1']) / (9 / 21) < 2.2 and 0.45 < c1['rojo'] / max(1, c1['az2']) / (12 / 18) < 2.2, (c0, c1))
    h1 = pg.evaluate(HUELLA)
    chk('dashboard intacto: mismas instancias, datos, píxeles y DOM tras capturar (tema oscuro)', h1 == h0, (h0, h1))

    # ══ 3. Tema claro y filtro activo de la matriz ══
    pg.evaluate("puTema.aplicar ? puTema.aplicar('light') : document.documentElement.setAttribute('data-theme','light')"); pg.wait_for_timeout(300)
    pg.fill('#cmSearch', 'CAP_A-00'); pg.wait_for_timeout(300)
    hL0 = pg.evaluate(HUELLA); pg.evaluate(SPY)
    aL = pg.evaluate(ANALIZA, 'pos'); spyL = pg.evaluate("window.__h2c")
    guardar_png(aL['png'], 'canva_distribucion_A_desde_tema_claro.png')
    hL1 = pg.evaluate(HUELLA)
    chk('tema claro: la captura usa el tema de referencia y vuelve al tema claro', all(s['tema'] == 'dark' for s in spyL) and hL1['tema'] == 'light', (spyL, hL1['tema']))
    chk('tema claro + filtro activo: mismo contenido exclusivo y sin errores', [s['id'] for s in spyL] == ['cc-gps', 'cc-cam'] and aL['fueraNoFondo'] == 0 and aL['col'][0]['az1'] > 300 and aL['col'][1]['az2'] > 300, aL['col'])
    chk('dashboard intacto en tema claro: instancias, datos, píxeles, DOM y filtro conservados', hL1 == hL0 and hL1['cm'] == 'CAP_A-00', (hL0, hL1))
    pg.fill('#cmSearch', ''); pg.wait_for_timeout(200)

    # ══ 4. Otro reporte (B, con equipos NA): subtítulos y colores provienen de los datos ══
    pg.click('#btnLimpiarDia'); pg.wait_for_timeout(400)
    chk('sin reporte: no hay gráficas disponibles para exportar', not pg.evaluate("canvaGraficasDisponibles('pos')"))
    pg.evaluate("window.__ref=null"); cargar_dia(pg, B)
    hB = pg.evaluate(HUELLA)
    chk('datos B: subtítulos dinámicos (12 unidades: 9 GPS + 3 NA · 7 Cámara + 5 NA)', hB['subs'] == ['9 equipos GPS · 3 sin equipo (NA)', '7 equipos Cámara · 5 sin equipo (NA)'], hB['subs'])
    pg.evaluate(SPY); aB = pg.evaluate(ANALIZA, 'pos'); spyB = pg.evaluate("window.__h2c")
    guardar_png(aB['png'], 'canva_distribucion_B_con_NA.png')
    chk('datos B: la captura lleva los subtítulos del reporte vigente', spyB[0]['texto'].endswith(hB['subs'][0]) and spyB[1]['texto'].endswith(hB['subs'][1]), [s['texto'] for s in spyB])
    chk('datos B: la serie «sin equipo (NA)» aparece en gris en ambas gráficas', aB['col'][0]['gris'] > 100 and aB['col'][1]['gris'] > 100, aB['col'])
    chk('datos B: valores de la gráfica = datos del reporte', pg.evaluate("JSON.stringify([gpsDonutCh.data.datasets[0].data, camDonutCh.data.datasets[0].data])") == json.dumps([[5, 4, 3], [2, 5, 5]], separators=(',', ':')))
    chk('gráfica en blanco: se detecta antes de exportar', pg.evaluate("(()=>{const c=document.createElement('canvas');c.width=50;c.height=50;return _canvaCanvasDibujado(c)===false})()"))

    # ══ 5. Uptime Mensual: no tiene las gráficas → se informa y no se captura el dashboard ══
    pg.evaluate("homeReturn ? homeReturn() : 0"); pg.wait_for_timeout(300); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(500)
    pg.set_input_files('#utFileInput', UT); pg.wait_for_timeout(2500)
    chk('Claude: «Preparar para Claude» no aparece en Uptime Mensual', 'Preparar para Claude' not in pg.evaluate("document.body.innerText"))
    chk('barra de Uptime Mensual: Canva, Excel y PDF', pg.evaluate("[...utAcciones.querySelectorAll('button')].map(b=>b.id)") == ['btnExportCanvaUt', 'btnExportXlsxUt', 'btnUtPdf'])
    chk('Mensual: la vista no dispone de las dos gráficas', pg.evaluate("canvaGraficasDisponibles('uptime')") is False)
    cap = pg.evaluate("captureCanvaDistribucion('uptime').then(()=>'capturó',e=>e.code)")
    chk('Mensual: la captura se rechaza (no recurre al dashboard completo)', cap == 'sin_graficas', cap)
    pg.evaluate(SPY)
    pg.evaluate("""()=>{ window.__red=[]; if(!window.__fetchO) window.__fetchO=window.fetch; window.fetch=function(u,o){ window.__red.push(String(u)); return window.__fetchO(u,o); }; }""")
    paginas = len(b.contexts[0].pages)
    pg.click('#btnExportCanvaUt'); pg.wait_for_timeout(600)
    t = pg.evaluate("document.getElementById('toastTxt').textContent")
    chk('Mensual: «Exportar a Canva» informa claramente que la vista no tiene las gráficas',
        'no dispone de las gráficas «GPS · Distribución» y «Cámara · Distribución»' in t and 'Uptime del Día' in t, t)
    chk('Mensual: sin captura, sin llamadas al Worker, sin ventanas y sin bloquear los botones',
        pg.evaluate("window.__h2c.length") == 0 and not [u for u in pg.evaluate("window.__red") if 'workers.dev' in u or '/canva/' in u]
        and len(b.contexts[0].pages) == paginas and not pg.evaluate("_canva.ocupado"), (pg.evaluate("window.__h2c"), pg.evaluate("window.__red")))

    # ══ 6. PDF y Excel siguen disponibles ══
    chk('PDF y Excel: funciones de exportación intactas', pg.evaluate("['openBrandModal','triggerPosPdf','triggerUtPdf','exportUptimeMensualXlsx','exportSinPosicionXlsx'].every(n=>typeof window[n]==='function')"))
    chk('sin errores de página', not errs, errs)
    b.close()

n = len(res); f = res.count(False)
print(f'\n{n-f}/{n} PASS · {f} FAIL · 0 SKIP  (captura real en Chromium con datos sintéticos; sin conexión con Canva)')
sys.exit(1 if f else 0)
