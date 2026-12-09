#!/usr/bin/env bash
# Prueba LOCAL de la migración del catálogo IMEI en un PostgreSQL desechable (no toca Supabase).
# Uso: PGHOST=/tmp PGPORT=54329 PGUSER=postgres bash supabase/tests/local/run_local_imei.sh [migracion.sql]
# Usa la réplica aproximada del esquema (replica_esquema_local.sql). Como en Supabase, las tablas
# nuevas del esquema public reciben por defecto todos los privilegios para anon/authenticated,
# de modo que la verificación comprueba que la migración los revoca.
set -euo pipefail
cd "$(dirname "$0")/../../.."
MIG="${1:-supabase/migrations/20261209_catalogo_imei.sql}"
P="psql -v ON_ERROR_STOP=1 -q"
$P -c "drop database if exists pu_imei_local" -c "create database pu_imei_local"
$P -d pu_imei_local -f supabase/tests/local/replica_esquema_local.sql
$P -d pu_imei_local -c "alter default privileges in schema public grant all on tables to anon, authenticated, service_role"
$P -d pu_imei_local -f supabase/migrations/20261208_gestion_usuarios_roles.sql
$P -d pu_imei_local -f "$MIG"
$P -d pu_imei_local -f supabase/tests/20261209_catalogo_imei_verificacion.sql 2>&1 | grep -E "OK |FALLO|ERROR"
# Segunda pasada: con un catálogo ya publicado (como podría ocurrir en el proyecto real)
$P -d pu_imei_local -f supabase/tests/local/casos_extra_local_imei.sql
$P -d pu_imei_local -f supabase/tests/20261209_catalogo_imei_verificacion.sql 2>&1 | grep -E "FALLO|ERROR|OK V9"
$P -d pu_imei_local -f supabase/tests/local/casos_extra_local_imei_post.sql 2>&1 | grep -E "OK |FALLO|ERROR"
