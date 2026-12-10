#!/usr/bin/env bash
# Prueba LOCAL de la migración de Identificar renovaciones en un PostgreSQL desechable (no toca Supabase).
# Uso: PGHOST=/tmp PGPORT=54329 PGUSER=postgres bash supabase/tests/local/run_local_renovaciones.sh [migracion.sql] [migracion_reanudable.sql]
# Aplica la réplica aproximada, privilegios por defecto como en Supabase, las migraciones previas
# y las de renovaciones (20261211 y 20261212); ejecuta las verificaciones R (catálogo) y S (carga
# reanudable) con el catálogo vacío y con una versión ya publicada (que debe quedar intacta tras el
# ROLLBACK). Requiere pg_trgm.
set -euo pipefail
cd "$(dirname "$0")/../../.."
MIG="${1:-supabase/migrations/20261211_catalogo_renovaciones.sql}"
MIG2="${2:-supabase/migrations/20261212_renovaciones_carga_reanudable.sql}"
P="psql -v ON_ERROR_STOP=1 -q"
$P -c "drop database if exists pu_renovaciones_local" -c "create database pu_renovaciones_local"
$P -d pu_renovaciones_local -f supabase/tests/local/replica_esquema_local.sql
$P -d pu_renovaciones_local -c "alter default privileges in schema public grant all on tables to anon, authenticated, service_role"
$P -d pu_renovaciones_local -f supabase/migrations/20261208_gestion_usuarios_roles.sql
$P -d pu_renovaciones_local -f supabase/migrations/20261209_catalogo_imei.sql
$P -d pu_renovaciones_local -f supabase/migrations/20261210_catalogo_equipos.sql
$P -d pu_renovaciones_local -f "$MIG"
$P -d pu_renovaciones_local -f "$MIG2" 2>&1 | grep -v NOTICE || true
V=supabase/tests/20261211_catalogo_renovaciones_verificacion.sql
V2=supabase/tests/20261212_renovaciones_carga_reanudable_verificacion.sql
echo "── Verificación con el catálogo vacío"
$P -d pu_renovaciones_local -f "$V" 2>&1 | grep -E "OK R|FALLO|ERROR" | sed 's/.*NOTICE:  //'
$P -d pu_renovaciones_local -f "$V2" 2>&1 | grep -E "OK S|FALLO|ERROR" | sed 's/.*NOTICE:  //'
$P -d pu_renovaciones_local -f supabase/tests/local/casos_extra_local_renovaciones.sql
echo "── Verificación con una versión ya publicada"
$P -d pu_renovaciones_local -f "$V" 2>&1 | grep -E "OK R3|OK R11|FALLO|ERROR" | sed 's/.*NOTICE:  //'
$P -d pu_renovaciones_local -f "$V2" 2>&1 | grep -E "OK S3|OK S7|FALLO|ERROR" | sed 's/.*NOTICE:  //'
$P -d pu_renovaciones_local -f supabase/tests/local/casos_extra_local_renovaciones_post.sql 2>&1 | grep -E "OK |FALLO|ERROR" | sed 's/.*NOTICE:  //'
