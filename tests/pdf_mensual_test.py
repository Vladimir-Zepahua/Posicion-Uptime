"""PDF de Uptime Mensual — «Reporte Mensual de Uptime» (misma familia editorial que el PDF de Uptime del Día).
Genera el PDF real (jsPDF en Chromium) en varios escenarios con datos sintéticos y lo lee con pdfplumber.
Compara cada valor con un cálculo independiente en Python a partir de los datos de origen y con lo que muestra
la pantalla (indicadores y «Detalle global por vehículo»): periodo, indicadores, filas de la tabla (orden, días,
uptime y nivel), uptime por mes, paginación, márgenes, nombre de archivo y escenarios sin información.
Uso: TZ=UTC python tests/pdf_mensual_test.py [ruta_index.html]
Variable opcional PDF_MENSUAL_DIR: carpeta donde guardar los PDF para revisión visual."""
import sys, os, re, time, datetime, openpyxl, pdfplumber
from playwright.sync_api import sync_playwright
from harness import new_page, HTML_DEFAULT, FIX
HTML = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else HTML_DEFAULT)
OUT = os.environ.get('PDF_MENSUAL_DIR') or os.path.join(FIX, 'pdf_mensual')
os.makedirs(OUT, exist_ok=True)
res = []
def chk(n, c, d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n, '' if c else str(d)[:700])
MM = 72 / 25.4
MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']

# ── Datos: vehículo → {(año, mes): [pct diarios]}; cada vehículo con un uptime distinto (orden sin empates) ──
def flota(n, meses, dias, base=0.97, paso=0.0021, nombres=None, modelos=('Queclink', 'Teltonika')):
    datos = {}
    for i in range(n):
        v = nombres[i] if nombres and i < len(nombres) else f'V-{i+1:03d}'
        datos[v] = {'modelo': modelos[i % len(modelos)], 'meses': {}}
        for k, (a, m) in enumerate(meses):
            nd = dias - (i % 3)                                   # días con registro distintos por vehículo
            datos[v]['meses'][(a, m)] = [max(0.0, min(1.0, base - i * paso - k * 0.011 + (d % 4) * 0.0005 + 0.0000137 * (i + 1))) for d in range(nd)]
    return datos
def archivo(nombre, datos):
    ruta = os.path.join(FIX, f'utm_{nombre}.xlsx'); wb = openpyxl.Workbook(); ws = wb.active
    ws.append(['Num vehiculo', 'last_date', '% Conectado', 'Modelo de equipo'])
    for v, d in datos.items():
        for (a, m), pcts in d['meses'].items():
            for dd, p in enumerate(pcts):
                ws.append([v, datetime.datetime(a, m, dd + 1, 6), round(p, 6), d['modelo']])
    wb.save(ruta); return ruta
def esperado(datos, mes=None, nivel=None, modelo=None, busca=None):
    """Mismo criterio que el módulo, calculado aparte: uptime vehículo-mes = promedio diario ×100;
    vehículo = promedio de sus meses; flota = promedio de vehículos; niveles 90 / 70."""
    filas = []
    for v, d in datos.items():
        for (a, m), pcts in sorted(d['meses'].items()):
            r = {'v': v, 'mk': f'{a}-{m:02d}', 'up': sum(round(p, 6) for p in pcts) / len(pcts) * 100, 'dias': len(pcts), 'mod': d['modelo']}
            if mes and r['mk'] != mes: continue
            if modelo and r['mod'] != modelo: continue
            if nivel == 'low' and r['up'] >= 70: continue
            if busca and busca.lower() not in v.lower(): continue
            filas.append(r)
    veh = {}
    for r in filas: veh.setdefault(r['v'], []).append(r)
    vs = sorted(({'v': v, 'up': sum(x['up'] for x in rs) / len(rs), 'meses': len(rs), 'dias': sum(x['dias'] for x in rs)} for v, rs in veh.items()), key=lambda x: -x['up'])
    for x in vs: x['nivel'] = 'Alto' if x['up'] >= 90 else 'Medio' if x['up'] >= 70 else 'Bajo'
    tot = len(vs); avg = sum(x['up'] for x in vs) / tot if tot else 0
    mks = sorted({r['mk'] for r in filas})
    pm = []
    for mk in mks:
        vm = {}
        for r in filas:
            if r['mk'] == mk: vm.setdefault(r['v'], []).append(r['up'])
        a = [sum(u) / len(u) for u in vm.values()]; pm.append((mk, len(a), sum(a) / len(a)))
    lab = lambda mk: MESES[int(mk[5:]) - 1]
    if len(mks) == 1: per = f'{lab(mks[0])} {mks[0][:4]}'
    elif mks and mks[0][:4] == mks[-1][:4]: per = f'{lab(mks[0])} – {lab(mks[-1])} {mks[-1][:4]}'
    else: per = f'{lab(mks[0])} {mks[0][:4]} – {lab(mks[-1])} {mks[-1][:4]}' if mks else ''
    cnt = {k: sum(1 for x in vs if x['nivel'] == k) for k in ('Alto', 'Medio', 'Bajo')}
    return {'vehs': vs, 'total': tot, 'avg': avg, 'meses': mks, 'porMes': pm, 'periodo': per, 'cnt': cnt, 'registros': len(filas)}

def leer_pdf(ruta, varios):
    """Filas de «Análisis mensual de la flota» ancladas en la columna # (y el ECO de varias líneas reunido)."""
    xs = {'num': (14, 25.5), 'veh': (25, 96) if not varios else (25, 86), 'dias': (95, 126) if not varios else (99, 128), 'meses': (84, 101),
          'up': (124, 149), 'niv': (177, 197)}
    pags, filas = [], []
    with pdfplumber.open(ruta) as pdf:
        for pg in pdf.pages:
            ws = pg.extract_words(extra_attrs=['fontname', 'size', 'non_stroking_color'], keep_blank_chars=True, x_tolerance=1.5)
            texto = pg.extract_text() or ''
            enmm = lambda w: (w['x0'] / MM, w['x1'] / MM)
            titulos = [w['top'] for w in ws if 'Análisis mensual de la flota' in w['text'] or 'Uptime promedio por mes' in w['text'] or 'Interpretación' in w['text']]
            anclas = [w for w in ws if w['text'].isdigit() and 22.4 < enmm(w)[1] < 23.8 and w['size'] < 8 and w['top'] > min(titulos + [0])]
            anclas = [a for a in anclas if any(t < a['top'] for t in titulos)]
            anclas.sort(key=lambda w: w['top'])
            for k, a in enumerate(anclas):
                sig = anclas[k + 1]['top'] if k + 1 < len(anclas) else pg.height - 14 * MM
                en = lambda col, w: xs[col][0] <= enmm(w)[0] and enmm(w)[1] <= xs[col][1] + 0.5
                linea = [w for w in ws if abs(w['top'] - a['top']) < 1.2]
                veh = sorted([w for w in ws if en('veh', w) and a['top'] - 1.2 < w['top'] < sig - 0.5 and 'MontserratB' in w['fontname']], key=lambda w: (round(w['top']), w['x0']))
                g = lambda col: ' '.join(w['text'] for w in linea if en(col, w))
                filas.append({'n': int(a['text']), 'veh': ''.join(w['text'] for w in veh), 'dias': g('dias'), 'meses': g('meses') if varios else '',
                              'up': g('up'), 'niv': g('niv')})
            fuera = [c for c in pg.chars if c['x0'] < 13 * MM or c['x1'] > (210 - 13) * MM or c['bottom'] > (297 - 7) * MM]
            # Texto que empieza fuera del bloque amarillo y termina dentro (quedaría oculto o encimado)
            amarillo = [r for r in pg.rects if r.get('non_stroking_color') and tuple(round(float(v), 2) for v in r['non_stroking_color']) == (1.0, 0.84, 0.18)]
            encimado = [c['text'] for c in pg.chars for r in amarillo if c['x0'] < r['x0'] - 0.5 and c['x1'] > r['x0'] + 0.5 and r['top'] < c['top'] < r['bottom']]
            pags.append({'texto': texto, 'anclas': len(anclas), 'fuera': len(fuera), 'imagenes': len(pg.images), 'encimado': len(encimado), 'amarillo': len(amarillo),
                         'fuentes': {c['fontname'].split('+')[-1] for c in pg.chars}})
    return pags, filas

def cargar(pg, ruta):
    if pg.evaluate("utData.length") > 0:
        pg.evaluate("resetUptimeMensual()"); pg.wait_for_timeout(400)
    pg.set_input_files('#utFileInput', ruta); pg.wait_for_function("utData.length>0", timeout=60000); pg.wait_for_timeout(800)
def filtrar(pg, mes='', nivel='', modelo='', busca=''):
    pg.evaluate("""([m,n,mo,b])=>{utFilterMes.value=m;utFilterRange.value=n;utFilterModelo.value=mo;utSearch.value=b;applyUtFilters();}""", [mes, nivel, modelo, busca])
    pg.wait_for_timeout(500)
def exportar(pg, nombre, cliente='', marca='telematics'):
    pg.click('#btnUtPdf'); pg.wait_for_timeout(250)
    visible = pg.evaluate("!bcClienteWrap.hidden")
    pg.fill('#bcCliente', cliente); pg.evaluate(f"selectBrand('{marca}')")
    with pg.expect_download(timeout=60000) as dl:
        pg.click('#btnBrandConfirm')
    ruta = os.path.join(OUT, nombre + '.pdf'); dl.value.save_as(ruta)
    return ruta, dl.value.suggested_filename, visible

resumen = {}
def escenario(pg, nombre, datos, E, filtros, cliente='', marca='telematics', archivo_esp=None):
    ruta, fn, visible = exportar(pg, nombre, cliente, marca)
    varios = len(E['meses']) > 1
    P, F = leer_pdf(ruta, varios); N = len(P); resumen[nombre] = N
    todo = '\n'.join(p['texto'] for p in P)
    chk(f'[{nombre}] campo «Cliente (opcional)» visible al exportar Uptime Mensual', visible)
    if archivo_esp: chk(f'[{nombre}] nombre de archivo {archivo_esp}', fn == archivo_esp, fn)
    chk(f'[{nombre}] {N} página(s): título, «Generado», pie «Reporte Mensual de Uptime · {E["periodo"]}» y «Página i de {N}»',
        all('REPORTE MENSUAL DE UPTIME' in p['texto'] and re.search(r'Generado: \d\d/\d\d/\d{4} \d\d:\d\d', p['texto']) and
            f'Reporte Mensual de Uptime · {E["periodo"]}' in p['texto'] and f'Página {i+1} de {N}' in p['texto'] for i, p in enumerate(P)))
    chk(f'[{nombre}] logotipo en cada página ({"MOTUM" if marca != "enlace" else "sin logotipo: Enlace"})', all((p['imagenes'] >= 1) == (marca != 'enlace') for p in P))
    chk(f'[{nombre}] Montserrat incrustada y texto seleccionable', all(any('Montserrat' in f for f in p['fuentes']) for p in P) and 'Análisis mensual de posicionamiento' in todo)
    # Pantalla (mismos filtros) = cálculo independiente = PDF
    dom = pg.evaluate("""()=>({veh:utKpiVeh.textContent, avg:utKpiAvg.textContent, hi:utGlobHigh.textContent, lo:utGlobLow.textContent,
        hiP:utGlobHighPct.textContent, loP:utGlobLowPct.textContent, rows:[...document.querySelectorAll('#utGlobalTbody tr')].map(tr=>[...tr.cells].map(c=>c.innerText.trim()))})""")
    chk(f'[{nombre}] la pantalla coincide con el cálculo independiente (vehículos, promedio, alto, bajo)',
        dom['veh'] == str(E['total']) and dom['avg'] == f"{E['avg']:.1f}%" and dom['hi'] == str(E['cnt']['Alto']) and dom['lo'] == str(E['cnt']['Bajo']), (dom['veh'], dom['avg'], dom['hi'], dom['lo'], E['total'], E['avg'], E['cnt']))
    p1 = P[0]['texto']
    chk(f'[{nombre}] periodo «{E["periodo"]}» = filtro seleccionado', re.search(r'Periodo reportado\s*\n?\s*' + re.escape(E['periodo']), p1) is not None, p1[:300])
    chk(f'[{nombre}] uptime promedio {E["avg"]:.1f}% y nivel de la flota', f"{E['avg']:.1f}%" in p1 and ('NIVEL ' + ('ALTO' if E['avg'] >= 90 else 'MEDIO' if E['avg'] >= 70 else 'BAJO')) in p1)
    seg = re.search(r'Vehículos analizados\s+Uptime alto.*?\n(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*\n(.*?)\n', p1, re.S)
    pct = lambda k: f"{E['cnt'][k] / E['total'] * 100:.1f}%"
    chk(f'[{nombre}] indicadores: {E["total"]} · alto {E["cnt"]["Alto"]} · medio {E["cnt"]["Medio"]} · bajo {E["cnt"]["Bajo"]} (y % del total)',
        seg and [int(x) for x in seg.groups()[:4]] == [E['total'], E['cnt']['Alto'], E['cnt']['Medio'], E['cnt']['Bajo']] and all(pct(k) in seg.group(5) for k in ('Alto', 'Medio', 'Bajo'))
        and dom['hiP'] == pct('Alto') + ' del total', (seg.groups() if seg else p1[:900], dom['hiP']))
    chk(f'[{nombre}] registros vehículo-mes = {E["registros"]}', re.search(r'Registros vehículo-mes.*?\n.*?\b' + str(E['registros']) + r'\b', p1, re.S) is not None)
    if cliente:
        chk(f'[{nombre}] cliente en el resumen y en el pie', 'Cliente\n' + cliente in p1 or ('Cliente' in p1 and cliente in p1) and all(cliente[:20] in p['texto'] for p in P), p1[:300])
    else:
        chk(f'[{nombre}] sin cliente capturado: no se muestra ningún cliente', '\nCliente\n' not in p1 and not re.search(r'^Cliente$', p1, re.M))
    if filtros:
        chk(f'[{nombre}] filtros aplicados visibles: {filtros}', all(f in todo.replace('\n', ' ') for f in filtros), p1[:600])
    # Tabla: mismas filas, orden, días, uptime (2 decimales) y nivel que la pantalla y el cálculo
    esperadas = [[str(i + 1), x['v'], str(x['meses']), str(x['dias']), f"{x['up']:.2f}%", x['nivel']] for i, x in enumerate(E['vehs'])]
    pantalla = [[r[0], r[1], r[2], r[3], r[4].split('\n')[0], r[5]] for r in dom['rows']]
    pdf_f = [[str(f['n']), f['veh'], f['meses'] or str(E['vehs'][f['n'] - 1]['meses']), f['dias'], f['up'], f['niv']] for f in F]
    # Frente al cálculo independiente se admite ±0.01 en el uptime (el último decimal depende del orden de suma en cada lenguaje)
    def igual_calc(fila, esp):
        return len(fila) == len(esp) and all((abs(float(x.rstrip('%')) - float(y.rstrip('%'))) <= 0.0101) if j == 4 else x == y for j, (x, y) in enumerate(zip(fila, esp)))
    chk(f'[{nombre}] pantalla «Detalle global por vehículo» = cálculo independiente ({len(esperadas)} filas)',
        len(pantalla) == len(esperadas) and all(igual_calc(a, b) for a, b in zip(pantalla, esperadas)),
        [(a, b) for a, b in zip(pantalla, esperadas) if not igual_calc(a, b)][:3] or (len(pantalla), len(esperadas)))
    norm = lambda rows: [[c.replace(' ', '') if j == 1 else c for j, c in enumerate(r)] for r in rows]
    chk(f'[{nombre}] tabla del PDF = pantalla, carácter por carácter: todas las unidades, mismo orden, días, uptime y nivel', norm(pdf_f) == norm(pantalla),
        [(a, b) for a, b in zip(pdf_f, pantalla) if norm([a]) != norm([b])][:3] or (len(pdf_f), len(pantalla)))
    if varios:
        lab = lambda mk: f"{MESES[int(mk[5:]) - 1]} {mk[:4]}"
        chk(f'[{nombre}] uptime promedio por mes ({len(E["porMes"])} meses) como la gráfica del módulo',
            all(re.search(re.escape(lab(mk)) + r'\s+' + str(nv) + r'\s+' + re.escape(f'{u:.1f}%'), todo) for mk, nv, u in E['porMes']), [(lab(mk), nv, f'{u:.1f}%') for mk, nv, u in E['porMes']])
    else:
        chk(f'[{nombre}] un solo mes: sin sección por mes ni columna Meses', 'Uptime promedio por mes' not in todo)
    if E['total'] >= 2:
        n = min(5, E['total'] // 2)
        mejor = [x['v'] for x in E['vehs'][:n]]; peor = [x['v'] for x in list(reversed(E['vehs']))[:n]]
        chk(f'[{nombre}] interpretación: mayor y menor uptime ({n} de {E["total"]}, sin traslape)', 'Interpretación de resultados' in p1 and f'{n} de {E["total"]} vehículos' in p1
            and all(v[:12] in p1 for v in mejor + peor) and not set(mejor) & set(peor))
    else:
        chk(f'[{nombre}] un solo vehículo: se omite la interpretación', 'Interpretación de resultados' not in todo)
    chk(f'[{nombre}] sin texto fuera de márgenes ni encimado con el pie', all(p['fuera'] == 0 for p in P), [p['fuera'] for p in P])
    chk(f'[{nombre}] ningún texto del resumen queda bajo el bloque amarillo', P[0]['amarillo'] == 1 and P[0]['encimado'] == 0, (P[0]['amarillo'], P[0]['encimado']))
    chk(f'[{nombre}] sin páginas en blanco: cada continuación tiene filas', all(p['anclas'] > 0 for p in P[1:]), [p['anclas'] for p in P])
    if N > 1:
        chk(f'[{nombre}] la tabla continúa con título «(continuación)» y encabezado en cada página',
            all('Análisis mensual de la flota (continuación)' in p['texto'] and 'Días con registro' in p['texto'] for p in P[1:] if p['anclas']))
    return P

with sync_playwright() as pw:
    b, pg, errs = new_page(pw, HTML)
    consola = []; pg.on('console', lambda m: consola.append(m.text) if m.type == 'error' else None)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(800)

    # 1) Mes con información: archivo de septiembre y octubre, filtro Octubre 2026, con cliente
    D1 = flota(25, [(2026, 9), (2026, 10)], 12, base=0.985, paso=0.009)
    cargar(pg, archivo('mes', D1)); filtrar(pg, mes='2026-10')
    escenario(pg, '1_mes_octubre_con_cliente', D1, esperado(D1, mes='2026-10'), [], cliente='Transportes Ñandú & Cía., S.A. de C.V.',
              archivo_esp='Uptime_Mensual_Transportes_Nandu_Cia_S_A_de_C_V_Octubre_2026.pdf')
    # 2) Flota pequeña: 3 vehículos, un mes, sin cliente
    D2 = flota(3, [(2026, 11)], 8, base=0.96, paso=0.15)
    cargar(pg, archivo('pequena', D2)); filtrar(pg)
    escenario(pg, '2_flota_pequena_sin_cliente', D2, esperado(D2), [], archivo_esp='Uptime_Mensual_Noviembre_2026.pdf')
    # 3) Flota grande: 320 vehículos (dos nombres muy largos), filtro de un mes → varias páginas
    nombres = ['TRANSPORTES-REFRIGERADOS-DEL-NORTE-UNIDAD-0001-ESPECIAL', 'UNIDAD LOGISTICA PENINSULAR 4471 PLATAFORMA']
    D3 = flota(320, [(2026, 9), (2026, 10)], 10, base=0.999, paso=0.0011, nombres=nombres)
    cargar(pg, archivo('grande', D3)); filtrar(pg, mes='2026-09')
    P3 = escenario(pg, '3_flota_grande_septiembre', D3, esperado(D3, mes='2026-09'), [], cliente='Grupo Logístico Ejemplo')
    # 4) Varios meses (Todos los meses): columna Meses y uptime por mes
    D4 = flota(40, [(2026, 8), (2026, 9), (2026, 10)], 9, base=0.99, paso=0.006)
    cargar(pg, archivo('varios', D4)); filtrar(pg)
    escenario(pg, '4_tres_meses', D4, esperado(D4), [], archivo_esp='Uptime_Mensual_Agosto-Octubre_2026.pdf')
    # 5) Filtros del módulo (nivel bajo + modelo) sobre un mes: el PDF los respeta y los declara
    D5 = flota(30, [(2026, 10)], 10, base=0.95, paso=0.012)
    cargar(pg, archivo('filtros', D5)); filtrar(pg, nivel='low', modelo='Queclink')
    escenario(pg, '5_filtros_nivel_modelo', D5, esperado(D5, nivel='low', modelo='Queclink'), ['Nivel Bajo (< 70%)', 'Modelo Queclink'])
    # 6) Un solo vehículo con la búsqueda; marca Enlace
    filtrar(pg, busca='V-007')
    escenario(pg, '6_un_vehiculo_enlace', D5, esperado(D5, busca='V-007'), ['Búsqueda «V-007»'], marca='enlace')
    # 7) Cruce de año: diciembre 2025 – enero 2026
    D7 = flota(12, [(2025, 12), (2026, 1)], 7, base=0.93, paso=0.02)
    cargar(pg, archivo('cruce', D7)); filtrar(pg)
    escenario(pg, '7_cruce_de_anio', D7, esperado(D7), [], archivo_esp='Uptime_Mensual_Diciembre-2025-Enero_2026.pdf')
    # 8) Sin información con los filtros: mensaje claro y ninguna descarga
    filtrar(pg, busca='NO-EXISTE')
    desc = []; pg.on('download', lambda d: desc.append(d.suggested_filename))
    pg.evaluate("utErrBox.style.display='none'; utErrMsg.textContent=''")
    chk('8: sin registros con los filtros: el botón «Exportar PDF» queda deshabilitado con su motivo',
        pg.evaluate("btnUtPdf.disabled && /No hay registros con los filtros actuales/.test(btnUtPdf.title)"), pg.evaluate("[btnUtPdf.disabled, btnUtPdf.title]"))
    pg.evaluate("triggerUtPdf(LH_IMG,'telematics')"); pg.wait_for_timeout(1200)
    chk('8: aun invocado directamente, muestra un mensaje claro y no descarga', 'No hay registros con los filtros actuales' in pg.evaluate("utErrMsg.textContent") and not desc, (pg.evaluate("utErrMsg.textContent"), desc))
    filtrar(pg)
    # El cliente no se arrastra al limpiar el módulo; el campo no aparece en el PDF diario
    pg.click('#btnUtPdf'); pg.wait_for_timeout(200); pg.fill('#bcCliente', 'Cliente anterior'); pg.evaluate("closeBrandModal()")
    pg.evaluate("resetUptimeMensual()"); pg.wait_for_timeout(300)
    chk('al limpiar Uptime Mensual se borra el cliente capturado', pg.evaluate("bcCliente.value") == '')
    pg.evaluate("openBrandModal('pos')")
    chk('PDF diario: el campo «Cliente» no aparece en su modal', pg.evaluate("bcClienteWrap.hidden") is True)
    pg.evaluate("closeBrandModal()")
    chk('PDF diario intacto: mismas funciones y nombre de archivo', pg.evaluate("typeof triggerPosPdf==='function' && triggerPosPdf.toString().includes(\"'Posicionamiento_'\") && typeof datosReportePosicionamiento==='function'"))
    chk('sin errores de página ni de consola durante la generación', not errs and not consola, (errs, consola[:5]))
    b.close()

print('\nPáginas por escenario:', resumen)
n = len(res); f = res.count(False)
print(f'{n-f}/{n} PASS · {f} FAIL · 0 SKIP  (PDF real generado en Chromium y leído con pdfplumber; datos sintéticos)')
sys.exit(1 if f else 0)
