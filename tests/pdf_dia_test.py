"""PDF de Uptime del Día — «Reporte de Posicionamiento» (diseño editorial MOTUM).
Genera el PDF real (jsPDF en Chromium) para 7 escenarios con datos sintéticos y lo verifica leyendo el archivo
descargado con pdfplumber: porcentajes y totales frente a los datos de origen y al dashboard, unidades de cada
tabla (sin duplicados ni pérdidas, estado real), numeración, paginación, límites de página y fuentes.
Uso: TZ=UTC python tests/pdf_dia_test.py [ruta_index.html]
Variable opcional PDF_DIA_DIR: carpeta donde guardar los PDF generados para revisión visual."""
import sys, os, re, time, datetime, collections, openpyxl, pdfplumber
from playwright.sync_api import sync_playwright
from harness import new_page, HTML_DEFAULT, FIX
HTML = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else HTML_DEFAULT)
OUT = os.environ.get('PDF_DIA_DIR') or os.path.join(FIX, 'pdf_dia')
os.makedirs(OUT, exist_ok=True)
res = []
def chk(n, c, d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n, '' if c else str(d)[:700])

HOY = datetime.datetime.combine(datetime.date.today(), datetime.time(8, 30))
MM = 72 / 25.4                     # puntos por milímetro
W_PT, H_PT = 210 * MM, 297 * MM    # A4

# ── Escenarios: unidades (eco, gps, cam). Valores: 'ok' (hoy), entero n (hace n días), 'NA', '-', '' (vacío),
#    o 'ausente' (la unidad está en Unidades pero no en Posiciones: el módulo la trata como «-») ──
def esc_normal():
    return [(f'T-{1000+i}', 'ok' if i < 25 else 3 + i % 4, 'ok' if i < 22 else 2 + i % 5) for i in range(30)]
def esc_varias():
    return [(f'T-{2000+i}', 'ok' if i % 5 < 3 else (i % 9) + 1, 'ok' if i % 4 < 2 else (i % 7) + 1) for i in range(72)]
def esc_tres_paginas():
    return [(f'FTMEX-{3000+i}', 'ok' if i % 5 == 0 else (i % 30) + 1, 'NA' if i % 7 == 0 else ('ok' if i % 3 == 0 else (i % 20) + 1)) for i in range(420)]
def esc_todo_ok():
    return [(f'T-{4000+i}', 'ok', 'NA' if i % 6 == 0 else 'ok') for i in range(24)]
def esc_sin_camaras():
    return [(f'T-{5000+i}', 'ok' if i < 14 else (i % 5) + 1, 'NA') for i in range(20)]
def esc_eco_largos():
    nombres = ['FTMEX-TRACTOCAMION-ESPECIAL-000123-NORTE', 'TRANSPORTES DEL GOLFO UNIDAD 4471', 'T-1', 'ECO_9999999999999999',
               'UNIDAD-REFRIGERADA-JALISCO-PLANTA-2-0045', 'X', 'TC-ÁREA-NOROESTE-Ñ-07', 'FTMEX-1225']
    return [(n, 4 if i % 2 == 0 else 'ok', 6 if i % 3 != 0 else 'ok') for i, n in enumerate(nombres)] + \
           [(f'L-{i:03d}', (i % 6) + 1, (i % 4) + 1) for i in range(30)]
def esc_tiempo_faltante():
    base = [('T-7001', '-', '-'), ('T-7002', '', ''), ('T-7003', 'ausente', 'ausente'), ('T-7004', 'ok', '-'),
            ('T-7005', '-', 'ok'), ('T-7006', 5, ''), ('T-7007', 'ok', 'ok'), ('T-7008', 'ausente', 'ausente')]
    return base + [(f'T-71{i:02d}', 'ok' if i % 2 else 3, 'ok') for i in range(10)]

def esc_eco_extremo():
    # 1507 caracteres sin separadores: a 6 pt no cabe en una página de la tabla GPS → se reduce la letra (sin truncar)
    largo = 'EXTREMO' + ''.join(str(i % 10) for i in range(1500))
    guiones = '-'.join(f'SEG{i:03d}' for i in range(150))            # 1049 caracteres con separadores
    return [(f'E-{i:03d}', (i % 5) + 1, (i % 3) + 1) for i in range(40)] + [(largo, 2, 3), (guiones, 'ok', 4)] + \
           [(f'Z-{i:03d}', (i % 4) + 1, 'ok') for i in range(25)]
ECO_IMPOSIBLE = 'IMPOSIBLE' + 'X' * 20000                             # no cabe en una página ni a 4 pt

ESCENARIOS = [('1_posicionando', esc_normal), ('2_varias_sin_posicion', esc_varias), ('3_mas_de_dos_paginas', esc_tres_paginas),
              ('4_sin_pendientes', esc_todo_ok), ('5_sin_camaras_aplicables', esc_sin_camaras), ('6_eco_largos', esc_eco_largos),
              ('7_tiempo_faltante', esc_tiempo_faltante), ('8_eco_extremo', esc_eco_extremo)]

def fecha(v):
    return HOY if v == 'ok' else HOY - datetime.timedelta(days=v)
def celda(v):
    return fecha(v) if (v == 'ok' or isinstance(v, int)) else v
def archivos(nombre, unidades):
    u = os.path.join(FIX, f'pdf_{nombre}_u.xlsx'); p = os.path.join(FIX, f'pdf_{nombre}_p.xlsx')
    wb = openpyxl.Workbook(); ws = wb.active; ws.append(['# Economico', 'Tipo'])
    for eco, _, _ in unidades: ws.append([eco, 'Tractocamión'])
    ws.append(['AUTO-NO-TRACTO', 'Automóvil'])            # otro tipo de vehículo: no se analiza
    wb.save(u)
    wb = openpyxl.Workbook(); ws = wb.active; ws.append(['# Economico', 'GPS Módem', 'DriverCoach'])
    for eco, g, c in unidades:
        if g == 'ausente': continue
        ws.append([eco, celda(g), celda(c)])
    ws.append(['AUTO-NO-TRACTO', HOY, HOY])
    wb.save(p); return u, p

def esperado(unidades):
    """Cálculo independiente (Python) a partir de los datos de origen."""
    def estado(v):
        if isinstance(v, int): return 'Últ. pos ' + fecha(v).strftime('%d/%m/%Y')
        return 'Sin reporte' if v in ('-', 'ausente') else 'Sin registro'
    g = [(e, v) for e, v, _ in unidades if v != 'NA']
    c = [(e, (v if gg != 'ausente' else 'ausente')) for e, gg, v in unidades if v != 'NA']
    gp = sum(1 for _, v in g if v == 'ok'); cp = sum(1 for _, v in c if v == 'ok')
    gpct = gp / len(g) * 100 if g else 0; cpct = cp / len(c) * 100 if c else 0
    health = (gpct * .6 + cpct * .4) if (g and c) else (gpct if g else (cpct if c else None))
    clas = None if health is None else 'EXCELENTE' if health >= 90 else 'ATENCIÓN' if health >= 70 else 'RIESGO'
    return {'n': len(unidades), 'gN': len(g), 'gPos': gp, 'cN': len(c), 'cPos': cp, 'health': health, 'clas': clas,
            'gpct': f'{gpct:.0f}%' if g else '—', 'cpct': f'{cpct:.0f}%' if c else '—',
            'gpsSin': collections.Counter((e, estado(v)) for e, v in g if v != 'ok'),
            'camSin': collections.Counter((e, estado(v)) for e, v in c if v != 'ok')}

def leer_pdf(ruta):
    """Extrae, por página, el texto y las filas de cada sección (ECO rearmado si ocupa varias líneas)."""
    pags = []
    with pdfplumber.open(ruta) as pdf:
        for pg in pdf.pages:
            words = pg.extract_words(extra_attrs=['fontname', 'non_stroking_color', 'size'], keep_blank_chars=True, x_tolerance=1.5)
            texto = pg.extract_text() or ''
            col = lambda w: tuple(round(float(v), 3) for v in (w['non_stroking_color'] or []))
            titulos = sorted([(w['top'], 'GPS' if '(GPS)' in w['text'] else 'CAM') for w in words if 'Unidades sin posición' in w['text']])
            rojos = [w for w in words if col(w) == (0.639, 0.122, 0.18)]       # ESTADO (rojo #A31F2E)
            azules = [w for w in words if 'MontserratB' in w['fontname'] and col(w) == (0.0, 0.337, 0.722) and w['size'] < 9]   # ECO
            filas = {'GPS': [], 'CAM': []}
            for r in rojos:
                sec = [s for t, s in titulos if t < r['top']]
                sec = sec[-1] if sec else '?'
                # ECO de la misma fila: palabras azules en la misma columna, desde la línea del estado hasta antes de la siguiente fila
                # (la fila siguiente de la misma columna o, en la última, el siguiente título de sección; filas de cualquier alto)
                sig = min([o['top'] for o in rojos if o['top'] > r['top'] + 0.5 and abs(o['x0'] - r['x0']) < 1] + [t for t, _ in titulos if t > r['top']] + [1e9])
                eco = [w for w in azules if r['x0'] - 115 < w['x0'] < r['x0'] and r['top'] - 2 <= w['top'] < sig - 1]
                eco.sort(key=lambda w: (round(w['top']), w['x0']))
                filas.setdefault(sec, []).append(({'eco': ''.join(w['text'] for w in eco), 'estado': r['text'].strip()}, r))
            fuera = [ch for ch in pg.chars if ch['x0'] < 13 * MM or ch['x1'] > W_PT - 13 * MM or ch['bottom'] > H_PT - 13 * MM]
            encabezados = [w for w in words if w['text'] == 'ECO' and col(w) == (1.0, 1.0, 1.0)]
            huerfanos = [h for h in encabezados if not any(abs(r['x0'] - h['x0']) < 30 * MM and 0 < r['top'] - h['top'] < 12 for r in rojos)]
            pags.append({'texto': texto, 'filas': filas, 'fuera': len(fuera), 'huerfanos': len(huerfanos), 'imagenes': len(pg.images),
                         'tam_eco': sorted({round(w['size'], 1) for w in azules}),
                         'fuentes': sorted({c['fontname'].split('+')[-1] for c in pg.chars}), 'n_filas': len(rojos)})
    return pags

resumen_paginas = {}
with sync_playwright() as pw:
    b, pg, errs = new_page(pw, HTML)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(600)
    for nombre, gen in ESCENARIOS:
        unidades = gen(); E = esperado(unidades); u, p = archivos(nombre, unidades)
        if pg.evaluate("lastUnits.length") > 0:
            pg.click('#btnLimpiarDia'); pg.wait_for_timeout(400)
        pg.set_input_files('#fileInputUnidades', u); pg.wait_for_timeout(700)
        pg.set_input_files('#fileInputPosiciones', p); pg.wait_for_timeout(700)
        pg.evaluate("openModalDoble()"); pg.wait_for_timeout(900)
        if pg.evaluate("modalBg.classList.contains('show')"):
            pg.evaluate("()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';btnGo.click()}")
        pg.wait_for_timeout(1500)
        chk(f'[{nombre}] el módulo analizó {E["n"]} tractocamiones', pg.evaluate("lastUnits.length") == E['n'], pg.evaluate("lastUnits.length"))
        # Flujo real: botón PDF → marca MOTUM (Telematics) → Confirmar → descarga
        pg.click('#btnPdf'); pg.wait_for_timeout(250)
        pg.evaluate("selectBrand('telematics')")
        with pg.expect_download(timeout=30000) as dl:
            pg.click('#btnBrandConfirm')
        ruta = os.path.join(OUT, f'{nombre}.pdf'); dl.value.save_as(ruta)
        chk(f'[{nombre}] nombre de archivo conservado', re.fullmatch(r'Posicionamiento_\d\d_\d\d_\d{4}_Telematics \(C\)\.pdf', dl.value.suggested_filename), dl.value.suggested_filename)
        dash = pg.evaluate("[...document.querySelectorAll('#dash *')].filter(e=>e.children.length===0).map(e=>e.textContent.trim())")
        P = leer_pdf(ruta); N = len(P); resumen_paginas[nombre] = N
        todo = '\n'.join(x['texto'] for x in P)
        # Encabezado y numeración en cada página
        chk(f'[{nombre}] {N} página(s): título, «Página i de {N}» y fecha de generación en cada una',
            all('REPORTE DE POSICIONAMIENTO' in x['texto'] and f'Página {i+1} de {N}' in x['texto'] and re.search(r'Generado: \d\d/\d\d/\d{4} \d\d:\d\d', x['texto']) for i, x in enumerate(P)))
        chk(f'[{nombre}] logotipo oficial en cada página', all(x['imagenes'] >= 1 for x in P), [x['imagenes'] for x in P])
        chk(f'[{nombre}] texto seleccionable con Montserrat incrustada (acentos correctos)',
            all(any('Montserrat' in f for f in x['fuentes']) for x in P) and 'Unidades sin posición' in todo and 'Fecha analizada' in todo, P[0]['fuentes'])
        # Resumen y gráficas
        chk(f'[{nombre}] unidades analizadas = {E["n"]}', re.search(r'Unidades analizadas\s*(?:Fecha analizada\s*)?.*?\b' + str(E['n']) + r'\b', P[0]['texto'], re.S) is not None and f'GPS {E["gN"]} · Cámaras {E["cN"]}' in P[0]['texto'], P[0]['texto'][:400])
        if E['health'] is None:
            chk(f'[{nombre}] sin equipos evaluables: no se inventa un indicador', 'Sin equipos evaluables' in P[0]['texto'])
        else:
            chk(f'[{nombre}] Health Score {E["health"]:.1f}% · {E["clas"]} (criterio del proyecto)', f'{E["health"]:.1f}%' in P[0]['texto'] and E['clas'] in P[0]['texto'], re.findall(r'\d+\.\d%|EXCELENTE|ATENCIÓN|RIESGO', P[0]['texto']))
        chk(f'[{nombre}] donas: GPS Online {E["gpct"]} · Cámara Online {E["cpct"]}',
            re.search(re.escape(E['gpct']) + r'.*GPS Online', P[0]['texto'], re.S) and re.search(re.escape(E['cpct']) + r'.*Cámara Online', P[0]['texto'], re.S), P[0]['texto'][:600])
        if E['gN']:
            chk(f'[{nombre}] porcentajes iguales a «GPS Online» y «Cám Online» del dashboard', E['gpct'] in dash and (E['cpct'] in dash or not E['cN']), [d for d in dash if d.endswith('%')][:8])
        seg = re.search(r'GPS posicionando.*?\n(\d+)\s+(\d+)\s+(\d+)\s+(\d+)', P[0]['texto'], re.S)
        chk(f'[{nombre}] franja: {E["gPos"]} / {E["gN"]-E["gPos"]} / {E["cPos"]} / {E["cN"]-E["cPos"]}',
            seg and [int(x) for x in seg.groups()] == [E['gPos'], E['gN'] - E['gPos'], E['cPos'], E['cN'] - E['cPos']], seg.groups() if seg else P[0]['texto'][:700])
        # Tablas: mismas unidades que los indicadores, sin duplicados ni pérdidas, con su estado real
        for sec, clave, etiqueta in (('GPS', 'gpsSin', 'GPS'), ('CAM', 'camSin', 'Cámaras')):
            filas = [f for x in P for f, _ in x['filas'].get(sec, [])]
            sin_esp = lambda c: collections.Counter({(re.sub(r'\s+', '', e), st): n for (e, st), n in c.items()})
            obt = sin_esp(collections.Counter((f['eco'], f['estado']) for f in filas)); E[clave] = sin_esp(E[clave])
            chk(f'[{nombre}] tabla {etiqueta}: {sum(E[clave].values())} unidades = indicador, sin duplicar ni perder, estado real',
                obt == E[clave], (sorted((obt - E[clave]).items())[:5], sorted((E[clave] - obt).items())[:5]))
            if not E[clave]:
                chk(f'[{nombre}] sección {etiqueta} vacía: mensaje discreto en lugar de tabla',
                    re.search(r'Unidades sin posición \(' + etiqueta + r'\)\s*\n\s*(Todas las unidades|No hay unidades)', todo) is not None, todo[-600:])
        chk(f'[{nombre}] sin texto fuera de los márgenes ni cortado al pie', all(x['fuera'] == 0 for x in P), [x['fuera'] for x in P])
        chk(f'[{nombre}] ningún encabezado de tabla queda sin registros debajo', all(x['huerfanos'] == 0 for x in P), [x['huerfanos'] for x in P])
        chk(f'[{nombre}] sin páginas en blanco (toda continuación tiene registros)', all(x['n_filas'] > 0 for x in P[1:]), [x['n_filas'] for x in P])
        chk(f'[{nombre}] ningún valor estático de la plantilla', not re.search(r'1345|1155|819|Vladimir Zepahua|Febrero-abril|24/03/2025|05/11/2025', todo))
    # Escenario 8: el ECO de 1507 caracteres se conserva completo con letra reducida (entre 4 y 6 pt)
    P8 = leer_pdf(os.path.join(OUT, '8_eco_extremo.pdf'))
    chk('8: ECO extremo conservado con letra reducida (4–6 pt) en lugar de truncarse', any(4 <= t < 6 for x in P8 for t in x['tam_eco']), [x['tam_eco'] for x in P8])
    chk('8: las filas normales conservan su tamaño (≥ 6 pt)', any(t >= 7.5 for x in P8 for t in x['tam_eco']))
    # Escenario 9: un ECO imposible de acomodar termina con un error controlado, sin ciclo infinito ni descarga
    E9 = [(f'N-{i:03d}', 2, 'ok') for i in range(10)] + [(ECO_IMPOSIBLE, 3, 'ok')]
    u9, p9 = archivos('9_eco_imposible', E9)
    pg.click('#btnLimpiarDia'); pg.wait_for_timeout(400)
    pg.set_input_files('#fileInputUnidades', u9); pg.wait_for_timeout(700)
    pg.set_input_files('#fileInputPosiciones', p9); pg.wait_for_timeout(900)
    pg.evaluate("openModalDoble()"); pg.wait_for_timeout(900)
    if pg.evaluate("modalBg.classList.contains('show')"):
        pg.evaluate("()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';btnGo.click()}")
    pg.wait_for_timeout(2500)
    chk('9: el módulo cargó la unidad con ECO de 20 009 caracteres', pg.evaluate("lastUnits.some(u=>u.eco.length>20000)"))
    descargas = []; pg.on('download', lambda d: descargas.append(d.suggested_filename))
    pg.evaluate("errBox.classList.remove('show'); errMsg.textContent=''")
    pg.click('#btnPdf'); pg.wait_for_timeout(250); pg.evaluate("selectBrand('telematics')")
    t0 = time.time(); pg.click('#btnBrandConfirm')
    pg.wait_for_function("errBox.classList.contains('show')", timeout=20000); dt = time.time() - t0
    msg = pg.evaluate("errMsg.textContent")
    chk(f'9: error controlado y entendible en {dt:.1f} s (sin ciclo infinito)', dt < 15 and 'Error al generar PDF' in msg and 'no cabe en una página' in msg and '20,009 caracteres' in msg, (dt, msg))
    chk('9: el mensaje no reproduce el ECO completo (solo su inicio)', len(msg) < 400 and 'IMPOSIBLEXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX…' in msg, len(msg))
    pg.wait_for_timeout(800)
    chk('9: no se descarga un PDF incompleto', not descargas, descargas)
    chk('9: el navegador sigue respondiendo y el botón PDF queda habilitado', pg.evaluate("1+1") == 2 and pg.evaluate("!btnPdf.disabled"))
    # Tras corregir el dato, la exportación vuelve a funcionar
    pg.evaluate("lastUnits = lastUnits.filter(u=>u.eco.length<1000)")
    pg.click('#btnPdf'); pg.wait_for_timeout(250); pg.evaluate("selectBrand('telematics')")
    with pg.expect_download(timeout=30000) as dl:
        pg.click('#btnBrandConfirm')
    r9 = os.path.join(OUT, '9_tras_corregir.pdf'); dl.value.save_as(r9)
    with pdfplumber.open(r9) as d:
        chk('9: tras retirar el dato imposible, el PDF se genera con su numeración', len(d.pages) == 1 and 'Página 1 de 1' in d.pages[0].extract_text())
    # Escenario 3: más de dos páginas y las secciones continúan con su título
    chk('3 o más páginas con 420 unidades', resumen_paginas['3_mas_de_dos_paginas'] >= 3, resumen_paginas)
    chk('escenarios sin pendientes o con pocas unidades caben en una página',
        resumen_paginas['4_sin_pendientes'] == 1 and resumen_paginas['1_posicionando'] == 1 and resumen_paginas['5_sin_camaras_aplicables'] == 1, resumen_paginas)
    # Marca Enlace: no existe logotipo de Enlace en el proyecto; el reporte se genera sin el de MOTUM
    pg.click('#btnPdf'); pg.wait_for_timeout(250); pg.evaluate("selectBrand('enlace')")
    with pg.expect_download(timeout=30000) as dl:
        pg.click('#btnBrandConfirm')
    ruta = os.path.join(OUT, 'marca_enlace.pdf'); dl.value.save_as(ruta)
    with pdfplumber.open(ruta) as d:
        chk('marca Enlace: mismo reporte, sin logotipo de MOTUM y con sufijo _Enlace',
            dl.value.suggested_filename.endswith('_Enlace (C).pdf') and len(d.pages[0].images) == 0 and 'REPORTE DE POSICIONAMIENTO' in d.pages[0].extract_text())
    chk('sin errores de JavaScript', not errs, errs)
    b.close()

print('\nPáginas por escenario:', resumen_paginas)
n = len(res); f = res.count(False)
print(f'{n-f}/{n} PASS · {f} FAIL · 0 SKIP  (PDF real generado en Chromium y leído con pdfplumber; datos sintéticos)')
sys.exit(1 if f else 0)
