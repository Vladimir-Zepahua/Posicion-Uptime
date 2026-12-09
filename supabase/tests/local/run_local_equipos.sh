#!/usr/bin/env bash
# Prueba LOCAL de la migración del catálogo de equipos en un PostgreSQL desechable (no toca Supabase).
# Uso: PGHOST=/tmp PGPORT=54329 PGUSER=postgres bash supabase/tests/local/run_local_equipos.sh [migracion.sql]
# Aplica la réplica aproximada, privilegios por defecto como en Supabase, las migraciones previas
# (usuarios y catálogo IMEI) y la del catálogo de equipos; ejecuta la verificación dos veces:
# con el catálogo vacío y con un lote ya publicado (que debe quedar intacto tras el ROLLBACK).
set -euo pipefail
cd "$(dirname "$0")/../../.."
MIG="${1:-supabase/migrations/20261210_catalogo_equipos.sql}"
P="psql -v ON_ERROR_STOP=1 -q"
$P -c "drop database if exists pu_equipos_local" -c "create database pu_equipos_local"
$P -d pu_equipos_local -f supabase/tests/local/replica_esquema_local.sql
$P -d pu_equipos_local -c "alter default privileges in schema public grant all on tables to anon, authenticated, service_role"
$P -d pu_equipos_local -f supabase/migrations/20261208_gestion_usuarios_roles.sql
$P -d pu_equipos_local -f supabase/migrations/20261209_catalogo_imei.sql
$P -d pu_equipos_local -f "$MIG"
$P -d pu_equipos_local -f supabase/tests/20261210_catalogo_equipos_verificacion.sql 2>&1 | grep -E "OK |FALLO|ERROR"
$P -d pu_equipos_local -f supabase/tests/local/casos_extra_local_equipos.sql
$P -d pu_equipos_local -f supabase/tests/20261210_catalogo_equipos_verificacion.sql 2>&1 | grep -E "FALLO|ERROR|OK E9"
$P -d pu_equipos_local -f supabase/tests/local/casos_extra_local_equipos_post.sql 2>&1 | grep -E "OK |FALLO|ERROR"
