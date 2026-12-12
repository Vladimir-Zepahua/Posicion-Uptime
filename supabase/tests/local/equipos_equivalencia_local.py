"""Prueba LOCAL de equivalencia (no es para Supabase): Equipos e IMEI en el servidor vs. el navegador.
Genera conjuntos de datos aleatorios con los casos de las reglas de relación (SERIE↔Dispositivo de rastreo
principal, SERIE↔Número de serie satelital, IMEI↔IMEI Cámara, TELEFONO↔Teléfono; valores de relleno «0» y
«N/A» por campo, teléfonos con separadores, mayúsculas y espacios, vacíos, coincidencias múltiples,
registros sin relación, valores repetidos, acentos y números para el orden). Para cada conjunto:
  1. calcula los datos derivados con el código de index.html (tests/equipos_derivados.js);
  2. los envía con las RPC reales (derivados_iniciar / agregar / finalizar) como Administrador;
  3. recorre TODAS las páginas de posicion_uptime_equipos_buscar para los 8 campos de orden en ambas
     direcciones y varios textos, y compara la lista completa (equipo, unidad), el número de cada
     resultado y el total con el oráculo (relate + filtro + eqSortedOrder del navegador).
Requiere PostgreSQL local con las migraciones aplicadas (run_local_equipos_servidor.sh), node y psycopg2.
Uso: PGHOST=/tmp PGPORT=54329 PGUSER=postgres python3 supabase/tests/local/equipos_equivalencia_local.py [base] [conjuntos] [semilla]"""
import sys, os, json, random, subprocess, tempfile, psycopg2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
DB = sys.argv[1] if len(sys.argv) > 1 else 'pu_perf'
SETS = int(sys.argv[2]) if len(sys.argv) > 2 else 12
SEED = int(sys.argv[3]) if len(sys.argv) > 3 else 20261215
ORD = ['t.serie', 't.imei', 't.modelo', 'u.cliente', 'u.economico', 'u.placas', 'u.vin', 'u.producto']
TF = ['serie', 'imei', 'modelo', 'telefono', 'iccid']
UF = ['economico', 'cliente', 'dispositivo_rastreo', 'producto', 'placas', 'vin', 'telefono', 'serie_satelital', 'imei_camara']

def dataset(rng, nT, nU):
    series = [f'SR-{i}' for i in range(nT // 2 + 3)] + ['0', 'N/A', 'sr-1 ', ' SR-2', 'Ñandú']
    imeis = [f'35{i:06d}' for i in range(nT // 2 + 3)] + ['0', '0', ' 0 ']
    tels = [f'55 {i:04d}', f'(55)-{i:04d}', f'+52{i:04d}', 'N/A', 'n/a', ''] if False else None
    def tel(i):
        return rng.choice([f'55 {i:04d}', f'(55)-{i:04d}', f'+55{i:04d}', f'55{i:04d}', 'N/A', 'n/a ', '', f'55-{i:04d}'])
    def val(pool, p_empty=0.2):
        return '' if rng.random() < p_empty else rng.choice(pool)
    models = ['VT-10', 'vt-9', 'VT-100', 'Ácido 2', 'acido 10', 'MODELO', '']
    tech = []
    for i in range(nT):
        t = {'serie': val(series, 0.15), 'imei': val(imeis, 0.2), 'modelo': val(models, 0.1),
             'telefono': tel(rng.randint(0, 12)) if rng.random() < 0.6 else '', 'iccid': f'ICC{rng.randint(1, 9)}' if rng.random() < 0.5 else ''}
        if not any(v.strip() for v in t.values()): t['iccid'] = f'ICC-{i}'
        tech.append(t)
    clientes = ['Cliente Ñu', 'cliente a', 'Cliente B', 'CLIENTE b', 'Álamo 3', 'alamo 20', '']
    units = []
    for j in range(nU):
        u = {'economico': val([f'EC-{k}' for k in range(1, 15)] + ['ec-002', 'EC-10'], 0.15), 'cliente': val(clientes, 0.1),
             'dispositivo_rastreo': val(series, 0.4), 'producto': val(['GPS', 'gps', 'Cámara', 'camara', 'MDVR'], 0.2),
             'placas': val([f'PL{k}' for k in range(8)], 0.35), 'vin': val([f'VIN{k:03d}' for k in range(10)], 0.4),
             'telefono': tel(rng.randint(0, 12)) if rng.random() < 0.6 else '',
             'serie_satelital': val(series, 0.7), 'imei_camara': val(imeis, 0.5)}
        if not any(v.strip() for v in u.values()): u['economico'] = f'EC-solo-{j}'
        units.append(u)
    return tech, units

def node(*args):
    r = subprocess.run(['node', os.path.join(ROOT, 'tests', 'equipos_derivados.js')] + list(args), capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr)
    return r.stdout

def main():
    rng = random.Random(SEED)
    cn = psycopg2.connect(dbname=DB, host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'))
    cn.autocommit = True; cur = cn.cursor()
    cur.execute("select auth_user_id from public.app_users where role in ('admin','superadmin') and is_active order by role limit 1")
    adm = cur.fetchone()[0]
    fails = 0; checks = 0; tmp = tempfile.mkdtemp()
    for s in range(SETS):
        nT, nU = rng.choice([(1, 1), (3, 2), (12, 9), (40, 30), (60, 80), (120, 90)])
        tech, units = dataset(rng, nT, nU)
        dpath = os.path.join(tmp, 'd.json'); json.dump({'tech': tech, 'units': units}, open(dpath, 'w'))
        out = os.path.join(tmp, f's{s}'); node('derive', dpath, out)
        cur.execute("reset role; delete from public.posicion_uptime_equipos_lotes")
        cur.execute("""insert into public.posicion_uptime_equipos_lotes (estado, archivo_tecnico, registros_tecnico, archivo_unidades,
                       registros_unidades, cargado_por, cargado_por_email, publicado_en)
                       values ('publicado', 't.xlsx', %s, 'u.xlsx', %s, %s, 'equiv@tecnomotum.com', now()) returning id""", (nT, nU, adm))
        lote = cur.fetchone()[0]
        cur.executemany("insert into public.posicion_uptime_equipos_tecnico (lote_id, fila, serie, imei, modelo, telefono, iccid) values (%s,%s,%s,%s,%s,%s,%s)",
                        [(lote, i + 1, *[t[k] for k in TF]) for i, t in enumerate(tech)])
        cur.executemany("insert into public.posicion_uptime_equipos_unidades (lote_id, fila, " + ','.join(UF) + ") values (%s,%s" + ',%s' * 9 + ")",
                        [(lote, j + 1, *[u[k] for k in UF]) for j, u in enumerate(units)])
        cur.execute("select set_config('request.jwt.claims', %s, false); set role authenticated", (json.dumps({'sub': str(adm), 'role': 'authenticated'}),))
        cur.execute("select public.posicion_uptime_equipos_derivados_iniciar(%s)", (lote,))
        for kind in ('tecnico', 'unidades'):
            rows = [l for l in open(os.path.join(out, kind + '.ndjson')) if l.strip()]
            for i in range(0, len(rows), 25):
                cur.execute("select public.posicion_uptime_equipos_derivados_agregar(%s, %s, %s::jsonb)", (lote, kind, '[' + ','.join(rows[i:i + 25]) + ']'))
        cur.execute("select public.posicion_uptime_equipos_derivados_finalizar(%s)", (lote,))
        fin = cur.fetchone()[0]; resumen = json.load(open(os.path.join(out, 'resumen.json')))
        checks += 1
        if not fin.get('ok') or fin.get('total_resultados') != resumen['total']:
            fails += 1; print('FALLO finalizar', s, fin, resumen); continue
        qs = ['', 'sr-1', 'ec-1', 'cliente b', '0', 'n/a', '55', 'ácido', 'ñ', 'zz-no', 'gps', '%', '_', 'pl1', '\u0001', 'c']
        cons = [{'q': q, 'orden': o, 'dir': d} for q in qs for o in ORD for d in (1, -1)]
        cpath = os.path.join(tmp, 'c.json'); json.dump(cons, open(cpath, 'w'))
        exp = json.loads(node('oracle', dpath, cpath))
        for e in exp:
            c = e['c']; want = [tuple(p) for p in e['pares']]; got = []; page = 1; size = rng.choice([7, 20, 3])
            while True:
                cur.execute("select public.posicion_uptime_equipos_buscar(%s, %s, %s, %s, %s)", (c['q'], c['orden'], c['dir'], page, size))
                r = cur.fetchone()[0]
                if r.get('total') != len(want) or r.get('total_general') != resumen['total']:
                    got = None; break
                regs = r['registros']
                for k, x in enumerate(regs):
                    if x['n'] != (page - 1) * size + k + 1: got = None; break
                    got.append(((x['t'] or {}).get('fila'), (x['u'] or {}).get('fila')))
                if got is None or len(regs) < size or len(got) >= len(want): break
                page += 1
            checks += 1
            if got != want:
                fails += 1
                if fails <= 8:
                    print('FALLO', 'conjunto', s, c, 'tamaño', size, 'esperado', len(want), want[:6], 'obtenido', None if got is None else (len(got), got[:6]), 'total', r.get('total'))
        cur.execute("reset role")
        print(f'conjunto {s}: {nT} equipos × {nU} unidades, {resumen["total"]} resultados, {len(exp)} consultas')
    print(f'EQUIVALENCIA: {checks} comprobaciones, {fails} diferencias')
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()
