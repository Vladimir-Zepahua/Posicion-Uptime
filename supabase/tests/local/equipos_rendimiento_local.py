"""Prueba LOCAL de rendimiento (no es para Supabase): Equipos e IMEI con consulta en el servidor.
Escenarios (los mismos de tests/equipos_volumen_test.py):
  real    · 93,895 equipos × 80,003 unidades, valores de relleno («0», «N/A») en un tercio;
  masivo  · 2,000 equipos × 1,100 unidades con un IMEI compartido: 2,200,000 relaciones legítimas.
Para cada uno: registros originales y datos derivados (código de index.html) enviados COMPLETOS por las
RPC reales, comprobación del avance (reenvío exacto, bloque solapado, interrupción y reanudación:
procesados = registros realmente insertados ≤ total), verificación (derivados_finalizar), publicación,
y tiempos (mejor de 3) de búsquedas, órdenes y páginas profundas con statement_timeout = 8 s, como en
Supabase. Con --planes imprime los planes (EXPLAIN ANALYZE, BUFFERS) de las consultas principales.
Uso: PGHOST=/tmp PGPORT=54329 PGUSER=postgres python3 supabase/tests/local/equipos_rendimiento_local.py [base] [real|masivo|todos] [--planes]"""
import sys, os, json, random, subprocess, tempfile, time, io, hashlib, psycopg2
RESULT = {'fallos': []}
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
DB = sys.argv[1] if len(sys.argv) > 1 else 'pu_perf'
WHICH = sys.argv[2] if len(sys.argv) > 2 else 'todos'
PLANES = '--planes' in sys.argv
TF = ['serie', 'imei', 'modelo', 'telefono', 'iccid']
UF = ['economico', 'cliente', 'dispositivo_rastreo', 'producto', 'placas', 'vin', 'telefono', 'serie_satelital', 'imei_camara']

def tech_rows(n, relleno):
    for i in range(1, n + 1):
        imei = str(350000000000000 + i); tel = '55' + str(10000000 + i)
        if relleno and i % 3 == 0: imei = '0'; tel = 'N/A'
        yield [f'S{i:07d}', imei, f'VT-{i % 9}', tel, '8952' + str(1000000000000000 + i)]
def unit_rows(n, ntech, relleno, seed=7):
    rnd = random.Random(seed)
    for j in range(1, n + 1):
        t = rnd.randint(1, ntech)
        dev = f'S{t:07d}' if j % 4 else ''; sat = f'S{t:07d}' if j % 4 == 0 else ''
        cam = str(350000000000000 + t) if j % 5 == 0 else ''; tel = '55' + str(10000000 + t) if j % 7 == 0 else ''
        if relleno and j % 3 == 0: cam = '0'; tel = 'N/A'
        yield [f'E-{j:06d}', f'Cliente {j % 850}', dev, 'GPS', f'P{j:06d}', f'VIN{j:014d}', tel, sat, cam]
def masivo():
    BT = [[f'SB-{i:05d}', 'IM-COMPARTIDO', f'MD-{i % 5}', '', f'ICC-{i:05d}'] for i in range(1, 2001)]
    BU = [[f'EC-{j:05d}', f'Cliente Masivo {j % 11}', '', 'GPS', f'PL-{j:05d}', f'VINM{j:013d}', '', '', 'IM-COMPARTIDO'] for j in range(1, 1101)]
    return BT, BU

def copy(cur, table, cols, rows):
    buf = io.StringIO()
    for r in rows:
        buf.write('\t'.join(str(v).replace('\\', '\\\\').replace('\t', '\\t').replace('\n', '\\n') if v is not None else '\\N' for v in r) + '\n')
    buf.seek(0); cur.copy_expert(f"copy {table} ({','.join(cols)}) from stdin", buf)

def best(cur, sql, args, n=3):
    t = None; r = None
    for _ in range(n):
        t0 = time.time(); cur.execute(sql, args); r = cur.fetchone()[0]; d = time.time() - t0
        t = d if t is None or d < t else t
    return t, r

def run(cur, adm, name, tech, units):
    tmp = tempfile.mkdtemp(); d = os.path.join(tmp, 'd.json')
    json.dump({'tech': [dict(zip(TF, r)) for r in tech], 'units': [dict(zip(UF, r)) for r in units]}, open(d, 'w'))
    t0 = time.time()
    out = os.path.join(tmp, 'o'); subprocess.run(['node', '--max-old-space-size=4096', os.path.join(ROOT, 'tests', 'equipos_derivados.js'), 'derive', d, out], check=True, capture_output=True)
    res = json.load(open(os.path.join(out, 'resumen.json')))
    print(f'── {name}: {len(tech):,} equipos × {len(units):,} unidades → {res["total"]:,} resultados (derivados en Node: {time.time() - t0:.1f} s)')
    cur.execute("reset role; delete from public.posicion_uptime_equipos_lotes")
    rowsT = [l for l in open(os.path.join(out, 'tecnico.ndjson')) if l.strip()]
    rowsU = [l for l in open(os.path.join(out, 'unidades.ndjson')) if l.strip()]
    auth = lambda: cur.execute("select set_config('request.jwt.claims', %s, false); set role authenticated; set statement_timeout = '8s'", (json.dumps({'sub': str(adm), 'role': 'authenticated'}),))
    q1 = lambda sql, args=(): (cur.execute(sql, args), cur.fetchone()[0])[1]
    fallos = []
    def ok(nombre, cond, info=''):
        print(f'   {"OK   " if cond else "FALLO"} {nombre}' + (f' · {info}' if info and not cond else ''))
        if not cond: fallos.append(nombre)
    trabajo = lambda: (cur.execute("reset role"), cur.execute("select total, procesados, estado from public.posicion_uptime_trabajos where tipo = 'equipos_derivados' and lote_id = %s", (lote,)), cur.fetchone(), auth())[2]
    # 1) Registros originales por la RPC real (idempotente), como el navegador: bloques de 1,000.
    auth()
    huella = hashlib.sha256(f'{name}:{len(tech)}:{len(units)}'.encode()).hexdigest()
    lote = q1("select public.posicion_uptime_equipos_iniciar('t.xlsx', %s, 'u.xlsx', %s, %s)", (len(tech), len(units), huella))
    tb = time.time(); nb = 0; agregados = 0
    for kind, rows, cols in (('tecnico', tech, TF), ('unidades', units, UF)):
        for i in range(0, len(rows), 1000):
            blk = [dict(zip(cols, r), n=i + k + 1) for k, r in enumerate(rows[i:i + 1000])]
            agregados += q1("select public.posicion_uptime_equipos_agregar(%s, %s, %s::jsonb)", (lote, kind, json.dumps(blk))); nb += 1
    print(f'   registros originales por RPC: {nb} bloques en {time.time() - tb:.1f} s')
    ok('originales: cada registro se insertó una vez', agregados == len(tech) + len(units), agregados)
    blk = [dict(zip(TF, r), n=k + 1) for k, r in enumerate(tech[:1000])]
    ok('originales: reenviar un bloque ya guardado no inserta nada', q1("select public.posicion_uptime_equipos_agregar(%s, 'tecnico', %s::jsonb)", (lote, json.dumps(blk))) == 0)
    blk[0]['modelo'] = 'OTRO'
    try:
        cur.execute("select public.posicion_uptime_equipos_agregar(%s, 'tecnico', %s::jsonb)", (lote, json.dumps(blk))); ok('originales: un registro con otro contenido se rechaza', False)
    except psycopg2.Error as e:
        ok('originales: un registro con otro contenido se rechaza (PU_EQUIPOS_ROW_MISMATCH)', 'PU_EQUIPOS_ROW_MISMATCH' in str(e)); auth()
    av = q1("select public.posicion_uptime_equipos_avance(null)")
    ok('avance: originales completos y sin pendientes; huella guardada', av['lote_id'] == str(lote) and av['tecnico'] == len(tech) and av['unidades'] == len(units) and
       av['pendiente_tecnico'] is None and av['pendiente_unidades'] is None and av['huella'] == huella, {k: av[k] for k in ('tecnico', 'unidades', 'pendiente_tecnico', 'pendiente_unidades')})
    # 2) Datos derivados: TODOS por la RPC real (bloques de hasta 1,000 registros y 300,000 relaciones).
    q1("select public.posicion_uptime_equipos_derivados_iniciar(%s)", (lote,))
    total = len(rowsT) + len(rowsU)
    def blocks(rows):
        i = 0
        while i < len(rows):
            j = i; rel = 0
            while j < len(rows) and j - i < 1000:
                k = len(json.loads(rows[j])['rel'])
                if j > i and rel + k > 300000: break
                rel += k; j += 1
            yield rows[i:j]; i = j
    send = lambda kind, b: q1("select public.posicion_uptime_equipos_derivados_agregar(%s, %s, %s::jsonb)", (lote, kind, '[' + ','.join(b) + ']'))
    times = []; sumados = 0; cortado = False; reenvio = solape = None
    for kind, rows in (('tecnico', rowsT), ('unidades', rowsU)):
        bl = list(blocks(rows))
        for bi, b in enumerate(bl):
            t1 = time.time(); sumados += send(kind, b); times.append(time.time() - t1)
            if kind == 'tecnico' and bi == 2 and len(bl) > 4:
                # Reenvío exacto (respuesta perdida) y bloque que se solapa con lo ya guardado.
                antes = trabajo()[1]; r0 = send(kind, b); reenvio = (antes, trabajo()[1], r0)
                nxt = bl[bi + 1]; mix = b[len(b) // 2:] + nxt[:len(nxt) // 2]
                antes = trabajo()[1]; r1 = send(kind, mix); solape = (antes, trabajo()[1], r1, len(nxt[:len(nxt) // 2]))
                sumados += r1
            if kind == 'tecnico' and bi == 4 and not cortado:
                # Interrupción y reanudación: derivados_iniciar recalcula el avance exacto.
                cortado = True; antes = trabajo()[1]
                q1("select public.posicion_uptime_equipos_derivados_error(%s, 'ENVIO_INTERRUMPIDO')", (lote,))
                q1("select public.posicion_uptime_equipos_derivados_iniciar(%s)", (lote,))
                ok('reanudación: derivados_iniciar conserva el avance exacto', trabajo()[1] == antes, (antes, trabajo()))
            if bi == 4 and kind == 'tecnico':
                tj = trabajo(); ok('avance: procesados nunca supera el total', tj[1] <= tj[0], tj)
    print(f'   datos derivados por RPC: {len(times)} bloques · promedio {sum(times) / len(times) * 1000:.0f} ms · máximo {max(times) * 1000:.0f} ms')
    if reenvio:
        ok('avance: reenviar un bloque ya guardado no incrementa procesados', reenvio[0] == reenvio[1] and reenvio[2] == 0, reenvio)
        ok('avance: un bloque solapado incrementa solo por los registros nuevos', solape[1] - solape[0] == solape[3] == solape[2], solape)
    tj = trabajo()
    ok('avance: procesados = total = registros realmente insertados', tj[0] == tj[1] == total == sumados, (tj, total, sumados))
    t1 = time.time(); fin = q1("select public.posicion_uptime_equipos_derivados_finalizar(%s)", (lote,))
    print(f'   verificación (finalizar): {time.time() - t1:.2f} s → {fin}')
    ok('verificación: datos derivados correctos', fin.get('ok') is True, fin)
    t1 = time.time(); cur.execute("select lote_id from public.posicion_uptime_equipos_publicar(%s)", (lote,)); cur.fetchone()
    print(f'   publicación atómica: {(time.time() - t1) * 1000:.0f} ms')
    ok('avance tras publicar: sin publicación interrumpida', q1("select public.posicion_uptime_equipos_avance(null)") is None)
    pg = q1("select jsonb_array_length(public.posicion_uptime_equipos_registros(%s, 'unidades', 0, 5000))", (lote,))
    ok('registros: lectura por páginas de la versión publicada', pg == min(5000, len(units)), pg)
    cur.execute("reset role; reset statement_timeout; analyze public.posicion_uptime_equipos_der_tecnico; analyze public.posicion_uptime_equipos_der_unidades")
    RESULT['fallos'] += fallos
    cur.execute("reset role")
    for t in ('der_tecnico', 'der_unidades'):
        cur.execute(f"select pg_size_pretty(pg_total_relation_size('public.posicion_uptime_equipos_{t}')), pg_size_pretty(pg_relation_size('public.posicion_uptime_equipos_{t}'))")
        print(f'   tamaño {t}: total {cur.fetchone()}')
    cur.execute("select set_config('request.jwt.claims', %s, false); set role authenticated; set statement_timeout = '8s'", (json.dumps({'sub': str(adm), 'role': 'authenticated'}),))
    sql = "select public.posicion_uptime_equipos_buscar(%s, %s, %s, %s, 20)"
    total = res['total']; last = (total + 19) // 20
    casos = [('', 'u.cliente', 1, 1), ('', 'u.cliente', 1, last), ('', 'u.cliente', -1, last // 2), ('', 't.serie', 1, 1), ('', 't.serie', -1, last),
             ('', 'u.economico', -1, 1), ('', 'u.placas', 1, last), ('', 't.modelo', 1, last // 3)]
    qs = ['s0000777', 'e-000777', 'cliente 8', '55', 'n/a', 'gps', 'zz-no', 'a'] if name == 'real' else \
         ['ec-00777', 'sb-01999', 'icc-00005', 'md-3', 'cliente masivo 10', 'pl-00001', 'im-compartido', 'a']
    for q in qs:
        casos += [(q, 'u.cliente', 1, 1), (q, 't.serie', -1, 1), (q, 'u.economico', 1, 3)]
    peor = 0
    for q, o, dd, p in casos:
        try:
            t, r = best(cur, sql, (q, o, dd, p))
            peor = max(peor, t)
            print(f'   buscar «{q}» {o} {"↑" if dd == 1 else "↓"} pág {p:,}: {r["total"]:,} resultados · {len(r["registros"])} en la página · {t * 1000:.0f} ms')
        except Exception as e:
            cn = cur.connection; cn.rollback() if not cn.autocommit else None
            print(f'   FALLO buscar «{q}» {o} pág {p}: {str(e).splitlines()[0]}'); peor = 99
    print(f'   peor tiempo de consulta: {peor * 1000:.0f} ms')
    if PLANES:
        cur.execute("reset role; reset statement_timeout; load 'auto_explain'; set auto_explain.log_min_duration=0; set auto_explain.log_analyze=on; set auto_explain.log_buffers=on; set auto_explain.log_nested_statements=on; set auto_explain.log_timing=off; set auto_explain.log_level=notice")
        cur.execute("select set_config('request.jwt.claims', %s, false)", (json.dumps({'sub': str(adm), 'role': 'authenticated'}),))
        for q, o, dd, p in [('', 'u.cliente', 1, last), ('', 't.serie', -1, last), (qs[0], 'u.cliente', 1, 1)]:
            cur.connection.notices.clear(); cur.execute(sql, (q, o, dd, p)); cur.fetchone()
            print(f'   ── plan «{q}» {o} pág {p}:')
            for n in cur.connection.notices:
                for line in n.splitlines():
                    if 'Scan' in line or 'Buffers' in line or 'Sort' in line: print('      ' + line.strip()[:150])
        cur.execute("reset all")
    cur.execute("reset role; reset statement_timeout")
    return peor

def main():
    cn = psycopg2.connect(dbname=DB, host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'))
    cn.autocommit = True; cur = cn.cursor()
    cur.execute("select auth_user_id from public.app_users where role in ('admin','superadmin') and is_active order by role limit 1")
    adm = cur.fetchone()[0]
    if WHICH in ('real', 'todos'): run(cur, adm, 'real', list(tech_rows(93895, True)), list(unit_rows(80003, 93895, True)))
    if WHICH in ('masivo', 'todos'):
        BT, BU = masivo(); run(cur, adm, 'masivo', BT, BU)
    print('AVANCE E IDEMPOTENCIA: ' + ('TODO CORRECTO' if not RESULT['fallos'] else 'FALLOS: ' + '; '.join(RESULT['fallos'])))
    sys.exit(1 if RESULT['fallos'] else 0)

if __name__ == '__main__':
    main()
