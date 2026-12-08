#!/usr/bin/env bash
# Prueba LOCAL de la migración del PR #17 en un PostgreSQL desechable (no toca Supabase).
# Uso: PGHOST=/tmp PGPORT=54329 PGUSER=postgres bash supabase/tests/local/run_local.sh
set -euo pipefail
cd "$(dirname "$0")/../../.."
P="psql -v ON_ERROR_STOP=1 -q"
$P -c "drop database if exists pu17_local" -c "create database pu17_local"
$P -d pu17_local -f supabase/tests/local/replica_esquema_local.sql
$P -d pu17_local -f supabase/migrations/20261208_gestion_usuarios_roles.sql
$P -d pu17_local -f supabase/tests/20261208_gestion_usuarios_roles_verificacion.sql 2>&1 | grep -E "OK |FALLO|ERROR"
$P -d pu17_local -f supabase/tests/local/casos_extra_local.sql 2>&1 | grep -E "OK |FALLO|ERROR"
