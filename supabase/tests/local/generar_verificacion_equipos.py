"""Genera supabase/tests/20261215_equipos_consulta_servidor_verificacion.sql (para el SQL Editor de Supabase).
El script incluye un conjunto sintético (sin datos de clientes) con los casos de las reglas de relación, sus datos
derivados calculados con el código de index.html (tests/equipos_derivados.js) y los resultados esperados (oráculo del
navegador: relate + filtro + eqSortedOrder) para búsquedas, órdenes y páginas. Así, en el proyecto real se compara
la RPC del servidor con lo que mostraría el navegador.
Uso: python3 supabase/tests/local/generar_verificacion_equipos.py"""
import os, json, subprocess, tempfile, random
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
OUT = os.path.join(ROOT, 'supabase', 'tests', '20261215_equipos_consulta_servidor_verificacion.sql')
TF = ['serie', 'imei', 'modelo', 'telefono', 'iccid']
UF = ['economico', 'cliente', 'dispositivo_rastreo', 'producto', 'placas', 'vin', 'telefono', 'serie_satelital', 'imei_camara']
ORD = ['t.serie', 't.imei', 't.modelo', 'u.cliente', 'u.economico', 'u.placas', 'u.vin', 'u.producto']

def dataset():
    T = [  # SERIE, IMEI, MODELO, TELEFONO, ICCID
        ['SR-001', '350000000000001', 'VT-10', '55 1000 0001', 'ICC1'],
        ['sr-002 ', '0', 'VT-9', 'N/A', ''],            # relleno en IMEI y TELEFONO
        ['SR-003', '350000000000003', 'Ácido 2', '(55)-1000-0003', ''],
        ['SR-004', '350000000000004', 'acido 10', '', 'ICC4'],
        ['SR-005', '', 'VT-100', '+5510000005', ''],
        ['0', '350000000000006', 'MODELO', '', ''],     # «0» en SERIE sí relaciona
        ['N/A', '', '', 'n/a', 'ICC7'],                 # «N/A» en SERIE sí relaciona; en TELEFONO no
        ['SR-008', '350000000000008', 'VT-10', '55-1000-0008', ''],
        ['SR-008', '350000000000009', 'VT-10', '', 'DUP'],   # SERIE repetida
        ['SR-010', '350000000000010', '', '', ''],
        ['', '', 'SIN-ID', '', 'ICC11'],                # sin identificadores: sin relación
        ['SR-012', '350000000000012', 'Ñandú', '5510000012', ''],
        ['SR-013', '', 'vt-9', '', ''],
        ['SR-014', '350000000000014', 'VT-10', '', ''],
        ['COMP-1', 'IM-COMPARTIDO', 'VT-2', '', ''],
        ['COMP-2', 'IM-COMPARTIDO', 'VT-2', '', ''],
    ]
    U = [  # Económico, Cliente, Dispositivo, Producto, Placas, VIN, Teléfono, Serie satelital, IMEI Cámara
        ['EC-1', 'Cliente Ñu', 'sr-001', 'GPS', 'PL1', 'VIN001', '', '', ''],
        ['EC-2', 'cliente a', 'SR-002', 'GPS', '', '', 'N/A', '', '0'],
        ['EC-10', 'Cliente B', '', 'Cámara', 'PL3', '', '', '', '350000000000003'],
        ['EC-3', 'CLIENTE b', '', 'MDVR', '', 'VIN004', '5510000003', '', ''],
        ['ec-002', 'Álamo 3', 'SR-005', 'GPS', 'PL5', '', '55 1000 0005', 'SR-005', ''],   # misma unidad por tres vías
        ['EC-20', 'alamo 20', '0', 'gps', '', '', '', '', ''],
        ['EC-7', '', '', 'camara', '', 'VIN007', '', 'N/A', ''],
        ['EC-8', 'Cliente B', 'SR-008', 'GPS', 'PL8', '', '', '', ''],                      # dos equipos con la misma SERIE
        ['EC-9', 'Cliente Ñu', 'SR-099', 'GPS', 'PL9', '', '', '', ''],                     # sin equipo
        ['EC-11', 'cliente a', 'sr-01', 'GPS', '', '', '', '', ''],                          # prefijo: no relaciona
        ['', 'Solo Cliente', '', '', '', '', '', '', ''],
        ['EC-12', 'Cliente Ñu', '', 'GPS', 'PL12', '', '55 1000 0012', '', ''],
        ['EC-13', 'Cliente C', 'SR-013', '', '', '', '', '', ''],
        ['EC-14', 'Cliente C', 'SR-014', 'GPS', 'PL14', 'VIN014', '', '', ''],
        ['EC-15', 'Cliente C', 'SR-014', 'GPS', '', '', '', '', ''],                         # dos unidades por la misma SERIE
        ['EC-16', 'Masivo', '', 'GPS', 'PL16', '', '', '', 'IM-COMPARTIDO'],
        ['EC-17', 'Masivo', '', 'GPS', 'PL17', '', '', '', 'IM-COMPARTIDO'],
        ['EC-18', 'Masivo', '', 'GPS', '', '', '', '', 'IM-COMPARTIDO'],
    ]
    return [dict(zip(TF, r)) for r in T], [dict(zip(UF, r)) for r in U]

def node(*a):
    return subprocess.run(['node', os.path.join(ROOT, 'tests', 'equipos_derivados.js')] + list(a), capture_output=True, text=True, check=True).stdout

def q(s): return "'" + s.replace("'", "''") + "'"

def main():
    tech, units = dataset(); tmp = tempfile.mkdtemp(); d = os.path.join(tmp, 'd.json'); json.dump({'tech': tech, 'units': units}, open(d, 'w'))
    out = os.path.join(tmp, 'o'); node('derive', d, out)
    der_t = [json.loads(l) for l in open(os.path.join(out, 'tecnico.ndjson')) if l.strip()]
    der_u = [json.loads(l) for l in open(os.path.join(out, 'unidades.ndjson')) if l.strip()]
    total = json.load(open(os.path.join(out, 'resumen.json')))['total']
    textos = ['', 'sr-00', 'cliente b', 'ñ', 'gps', 'n/a', '0', 'im-compartido', 'zz-no-existe', '%', '_']
    cons = [{'q': t, 'orden': o, 'dir': dd} for t in textos for o in ORD for dd in (1, -1)]
    cp = os.path.join(tmp, 'c.json'); json.dump(cons, open(cp, 'w'))
    exp = json.loads(node('oracle', d, cp))
    base_t = json.dumps([dict({'n': i + 1}, **t) for i, t in enumerate(tech)], ensure_ascii=False)
    base_u = json.dumps([dict({'n': j + 1}, **u) for j, u in enumerate(units)], ensure_ascii=False)
    casos = json.dumps([{'q': e['c']['q'], 'o': e['c']['orden'], 'd': e['c']['dir'], 'p': e['pares']} for e in exp], ensure_ascii=False)
    sql = open(os.path.join(HERE, 'verificacion_equipos_plantilla.sql'), encoding='utf-8').read()
    sql = (sql.replace('{{BASE_T}}', q(base_t)).replace('{{BASE_U}}', q(base_u))
              .replace('{{DER_T}}', q(json.dumps(der_t, ensure_ascii=False))).replace('{{DER_U}}', q(json.dumps(der_u, ensure_ascii=False)))
              .replace('{{CASOS}}', q(casos)).replace('{{TOTAL}}', str(total))
              .replace('{{NT}}', str(len(tech))).replace('{{NU}}', str(len(units))).replace('{{NCASOS}}', str(len(exp))))
    open(OUT, 'w', encoding='utf-8').write(sql)
    print(f'{OUT}: {len(tech)} equipos × {len(units)} unidades, {total} resultados, {len(exp)} consultas esperadas')

if __name__ == '__main__':
    main()
