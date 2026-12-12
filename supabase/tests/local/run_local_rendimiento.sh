#!/usr/bin/env bash
# Prueba LOCAL del PR #28 (no toca Supabase) en un PostgreSQL desechable con pg_trgm.
# Uso: PGHOST=/tmp PGPORT=54329 PGUSER=postgres bash supabase/tests/local/run_local_rendimiento.sh [mig_20261214.sql] [mig_20261215.sql] [--volumen]
# 1. Aplica la réplica aproximada de Supabase y TODAS las migraciones (20261208 … 20261215).
# 2. Ejecuta las verificaciones nuevas (20261214, 20261215) con los catálogos vacíos y con versiones publicadas.
# 3. Vuelve a ejecutar las verificaciones de los módulos anteriores (usuarios, IMEI, equipos, renovaciones,
#    accesorios) después de las migraciones nuevas: no deben cambiar.
# 4. Comprobación de seguridad de solo lectura (24 OK).
# 5. Con --volumen: equivalencia aleatoria servidor vs. navegador y rendimiento de Equipos (requiere node y psycopg2).
set -euo pipefail
cd "$(dirname "$0")/../../.."
M14="${1:-supabase/migrations/20261214_consultas_rendimiento.sql}"
M15="${2:-supabase/migrations/20261215_equipos_consulta_servidor.sql}"
DB=pu_rendimiento_local
P="psql -v ON_ERROR_STOP=1 -q"
$P -c "drop database if exists $DB" -c "create database $DB" 2>/dev/null
$P -d $DB -f supabase/tests/local/replica_esquema_local.sql
$P -d $DB -c "alter default privileges in schema public grant all on tables to anon, authenticated, service_role"
for m in 20261208_gestion_usuarios_roles 20261209_catalogo_imei 20261210_catalogo_equipos 20261211_catalogo_renovaciones \
         20261212_renovaciones_carga_reanudable 20261213_catalogo_accesorios; do
  $P -d $DB -f supabase/migrations/$m.sql 2>&1 | grep -v NOTICE || true
done
$P -d $DB -f "$M14" 2>&1 | grep -v NOTICE || true
$P -d $DB -f "$M15" 2>&1 | grep -v NOTICE || true
run(){ psql -q -d $DB -f "$1" 2>&1 | grep -E "OK [A-Z][0-9]|FALLO|ERROR" | sed 's/.*NOTICE:  //' | cut -c1-170; }
echo "── Verificaciones nuevas con los catálogos vacíos"
run supabase/tests/20261214_consultas_rendimiento_verificacion.sql
run supabase/tests/20261215_equipos_consulta_servidor_verificacion.sql
echo "── Verificaciones de los módulos anteriores después de las migraciones nuevas"
for v in 20261208_gestion_usuarios_roles_verificacion 20261209_catalogo_imei_verificacion 20261210_catalogo_equipos_verificacion \
         20261211_catalogo_renovaciones_verificacion 20261212_renovaciones_carga_reanudable_verificacion 20261213_catalogo_accesorios_verificacion; do
  out=$(psql -q -d $DB -f supabase/tests/$v.sql 2>&1 || true)
  ok=$(echo "$out" | grep -c "OK " || true); bad=$(echo "$out" | grep -E "FALLO|ERROR" | head -2 | sed 's/.*NOTICE:  //' | cut -c1-200 || true)
  if [ -z "$bad" ]; then echo "OK $v: $ok comprobaciones"; else echo "FALLO $v: $bad"; fi
done
echo "── Con versiones publicadas (renovaciones, accesorios y equipos con datos derivados)"
psql -q -d $DB <<'SQL' >/dev/null
do $$ declare a uuid := gen_random_uuid(); v uuid; regs jsonb; begin
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
  values ('00000000-0000-0000-0000-000000000000', a, 'authenticated', 'authenticated', 'semilla.rend@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values ('semilla.rend@tecnomotum.com', a, 'admin', true);
  perform set_config('request.jwt.claims', json_build_object('sub', a, 'role', 'authenticated')::text, true);
  select jsonb_agg(jsonb_build_object('n', i, 'f', case when i % 5 = 0 then null else to_char(current_date + i - 30, 'YYYY-MM-DD') end,
         'c', (select jsonb_agg(case k when 4 then 'FLOTA ' || (i % 3) else 'v' || k || '-' || i end order by k) from generate_series(0, 61) k))) into regs from generate_series(1, 60) i;
  v := public.posicion_uptime_renovaciones_iniciar('semilla.xlsx', 60, 48, (select jsonb_agg('E' || i) from generate_series(1, 62) i), null);
  perform public.posicion_uptime_renovaciones_agregar(v, regs); perform public.posicion_uptime_renovaciones_publicar(v);
  select jsonb_agg(jsonb_build_object('n', i, 'c', (select jsonb_agg(case k when 0 then (i % 4)::text when 4 then 'true' else 'NOT FOUND SENSOR' end order by k) from generate_series(0, 16) k))) into regs from generate_series(1, 30) i;
  v := public.posicion_uptime_accesorios_iniciar('semilla.xlsx', 30, (select jsonb_agg('h' || i) from generate_series(1, 17) i), null);
  perform public.posicion_uptime_accesorios_agregar(v, regs); perform public.posicion_uptime_accesorios_publicar(v);
  v := public.posicion_uptime_equipos_iniciar('semilla_t.xlsx', 2, 'semilla_u.xlsx', 2);
  perform public.posicion_uptime_equipos_agregar(v, 'tecnico', '[{"n":1,"serie":"A"},{"n":2,"serie":"B"}]');
  perform public.posicion_uptime_equipos_agregar(v, 'unidades', '[{"n":1,"dispositivo_rastreo":"a"},{"n":2,"cliente":"X"}]');
  perform public.posicion_uptime_equipos_derivados_iniciar(v);
  perform public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', '[{"n":1,"rel":[1],"r":[0,null,null],"x":"a\u0001\u0001\u0001\u0001"},{"n":2,"rel":[],"r":[1,null,null],"x":"b\u0001\u0001\u0001\u0001"}]');
  perform public.posicion_uptime_equipos_derivados_agregar(v, 'unidades', '[{"n":1,"rel":[1],"r":[null,null,null,null,null],"x":"\u0001\u0001a\u0001\u0001\u0001\u0001\u0001\u0001"},{"n":2,"rel":[],"r":[0,null,null,null,null],"x":"\u0001x\u0001\u0001\u0001\u0001\u0001\u0001\u0001"}]');
  perform public.posicion_uptime_equipos_derivados_finalizar(v); perform public.posicion_uptime_equipos_publicar(v);
end $$;
SQL
run supabase/tests/20261214_consultas_rendimiento_verificacion.sql | grep -E "P2|P3|FALLO|ERROR"
run supabase/tests/20261215_equipos_consulta_servidor_verificacion.sql | grep -E "E2:|E7|FALLO|ERROR"
psql -q -d $DB -Atc "select case when (select count(*) from public.posicion_uptime_renovaciones_lotes where estado='publicado' and archivo='semilla.xlsx') = 1
  and (select count(*) from public.posicion_uptime_equipos_lotes where estado='publicado' and archivo_tecnico='semilla_t.xlsx' and derivados_listos) = 1
  then 'OK post: versiones publicadas intactas tras las verificaciones (ROLLBACK)' else 'FALLO post: cambiaron las versiones publicadas' end"
echo "── Comprobación de seguridad (solo lectura)"
psql -q -d $DB -Atc "\i supabase/tests/20261214_20261215_seguridad_solo_lectura.sql" | tail -1
if [ "${3:-}" = "--volumen" ]; then
  echo "── Equivalencia aleatoria (servidor vs. navegador) y rendimiento de Equipos"
  python3 supabase/tests/local/equipos_equivalencia_local.py $DB 10 | tail -1
  python3 supabase/tests/local/equipos_rendimiento_local.py $DB todos | grep -E "──|verificación|peor|envío"
fi
