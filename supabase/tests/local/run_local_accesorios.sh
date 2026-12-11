#!/usr/bin/env bash
# Prueba LOCAL de Identificar accesorios instalados en un PostgreSQL desechable (no toca Supabase).
# Uso: PGHOST=/tmp PGPORT=54329 PGUSER=postgres bash supabase/tests/local/run_local_accesorios.sh [migracion.sql] [real.ndjson]
# Aplica la réplica aproximada, las migraciones anteriores y la de accesorios; ejecuta la verificación
# (catálogo vacío y con una versión ya publicada, que debe quedar intacta tras el ROLLBACK) y la
# comprobación de seguridad de solo lectura. Con real.ndjson (tests/accesorios_xlsx_a_ndjson.js sobre el
# Excel real) ejecuta además la carga reanudable de los 80,181 registros reales. Requiere pg_trgm.
set -euo pipefail
cd "$(dirname "$0")/../../.."
MIG="${1:-supabase/migrations/20261213_catalogo_accesorios.sql}"
REAL="${2:-}"
P="psql -v ON_ERROR_STOP=1 -q"
$P -c "drop database if exists pu_accesorios_local" -c "create database pu_accesorios_local" 2>/dev/null
$P -d pu_accesorios_local -f supabase/tests/local/replica_esquema_local.sql
$P -d pu_accesorios_local -c "alter default privileges in schema public grant all on tables to anon, authenticated, service_role"
for m in 20261208_gestion_usuarios_roles 20261209_catalogo_imei 20261210_catalogo_equipos 20261211_catalogo_renovaciones 20261212_renovaciones_carga_reanudable; do
  $P -d pu_accesorios_local -f supabase/migrations/$m.sql 2>&1 | grep -v NOTICE || true
done
$P -d pu_accesorios_local -f "$MIG" 2>&1 | grep -v NOTICE || true
V=supabase/tests/20261213_catalogo_accesorios_verificacion.sql
echo "── Verificación con el catálogo vacío"
$P -d pu_accesorios_local -f "$V" 2>&1 | grep -E "OK A|FALLO|ERROR" | sed 's/.*NOTICE:  //'
echo "── Verificación con una versión ya publicada"
$P -d pu_accesorios_local <<'SQL'
insert into public.posicion_uptime_accesorios_lotes (id, estado, archivo, registros, encabezados, cargado_por, cargado_por_email, publicado_en, clientes)
values ('44444444-4444-4444-4444-444444444444', 'publicado', 'previa.xlsx', 2,
        (select jsonb_agg('h' || i) from generate_series(1, 17) i), gen_random_uuid(), 'previa@tecnomotum.com', now(), 1);
insert into public.posicion_uptime_accesorios_registros (lote_id, fila, campos, b_todo)
select '44444444-4444-4444-4444-444444444444', i, (select jsonb_agg(case when k = 0 then '1' else 'v' || i end order by k) from generate_series(0, 16) k), 'x'
  from generate_series(1, 2) i;
SQL
$P -d pu_accesorios_local -f "$V" 2>&1 | grep -E "OK A4|OK A8|FALLO|ERROR" | sed 's/.*NOTICE:  //'
$P -d pu_accesorios_local -Atc "select case when public.posicion_uptime_accesorios_lote_publicado() = '44444444-4444-4444-4444-444444444444'
  and (select count(*) from public.posicion_uptime_accesorios_registros) = 2 and (select count(*) from public.posicion_uptime_accesorios_lotes) = 1
  and not exists (select 1 from public.app_users where email like 'prueba.acc.%') then 'OK post: versión previa intacta, sin restos de la verificación'
  else 'FALLO post: la verificación dejó cambios' end"
echo "── Comprobación de seguridad (solo lectura)"
$P -d pu_accesorios_local -Atc "\i supabase/tests/20261213_accesorios_seguridad_solo_lectura.sql" | tail -1
if [ -n "$REAL" ]; then
  echo "── Excel real: carga reanudable de los registros"
  $P -d pu_accesorios_local -c "delete from public.posicion_uptime_accesorios_lotes"
  psql -q -d pu_accesorios_local -f supabase/tests/local/accesorios_real_local.sql < "$REAL" 2>&1 | grep -E "NOTICE:|ERROR:|FALLO|^Time:|^ *[0-9]+[a-z]?\. " | sed 's/.*NOTICE:  //' || true
fi
