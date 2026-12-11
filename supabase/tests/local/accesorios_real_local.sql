-- Prueba LOCAL (no es para Supabase) con el Excel REAL «Reporte de dispositivos por unidad.xlsx» convertido
-- a NDJSON con la misma lectura del navegador (tests/accesorios_xlsx_a_ndjson.js). Uso:
--   psql -d pu_accesorios_local -f supabase/tests/local/accesorios_real_local.sql < /ruta/real.ndjson
-- Modo autocommit, como PostgREST (cada llamada es su propia transacción): versión previa publicada,
-- bloques de 200, statement timeout REAL en el bloque 351 (registros 70,001–70,200), respuesta perdida,
-- avance, reanudación sin duplicados, publicación, búsquedas, filtros y exportación completa por bloques.
\set ON_ERROR_STOP on
reset role;
select set_config('request.jwt.claims', '', false);
delete from public.posicion_uptime_accesorios_lotes;
delete from public.app_users where email = 'acc.real@tecnomotum.com';
delete from auth.users where email = 'acc.real@tecnomotum.com';
insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
values ('00000000-0000-0000-0000-000000000000', '33333333-3333-3333-3333-333333333333', 'authenticated', 'authenticated',
        'acc.real@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
insert into public.app_users (email, auth_user_id, role, is_active) values ('acc.real@tecnomotum.com', '33333333-3333-3333-3333-333333333333', 'admin', true);
drop table if exists public.pu_acc_src;
create table public.pu_acc_src (j jsonb);
\copy public.pu_acc_src (j) from pstdin with (format csv, quote e'\x01', delimiter e'\x02')
create index on public.pu_acc_src (((j ->> 'n')::int));
grant select on public.pu_acc_src to authenticated;
create or replace function public.pu_acc_blk(a int, b int) returns jsonb language sql stable as $$
  select jsonb_agg(j order by (j ->> 'n')::int) from public.pu_acc_src where (j ->> 'n')::int between a and b $$;
grant execute on function public.pu_acc_blk(int, int) to authenticated;
create table if not exists public.pu_acc_t (ms numeric); truncate public.pu_acc_t; grant all on public.pu_acc_t to authenticated;
select count(*) as "registros del Excel real" from public.pu_acc_src;

select set_config('request.jwt.claims', '{"sub":"33333333-3333-3333-3333-333333333333","role":"authenticated"}', false);
set role authenticated;
-- 1. Versión previa (3 registros)
select set_config('pu.lote', public.posicion_uptime_accesorios_iniciar('previa.xlsx', 3, '["id_cliente","nombre_cliente","unidad_econÓmico","id_asset","position_enabled","buzzer_sensor_main_device","buzzer_sensor_core","voice_kit_addon","paro_de_motor_sensor_main_device","paro_de_motor_sensor_core","asistencia_sensor_main_device","asistencia_sensor_core","pánico_sensor_main_device","pánico_sensor_core","antitamper_sensor_main_device","antitamper_sensor_core","satelital_addon"]'::jsonb, null)::text, false) is not null as "1. lote previo";
select public.posicion_uptime_accesorios_agregar(current_setting('pu.lote')::uuid, public.pu_acc_blk(1, 3));
select registros as "1. versión previa publicada" from public.posicion_uptime_accesorios_publicar(current_setting('pu.lote')::uuid);
-- 2. Carga real: bloques 1..350 de 200
select set_config('pu.lote', public.posicion_uptime_accesorios_iniciar('Reporte de dispositivos por unidad.xlsx', 80181,
         '["id_cliente","nombre_cliente","unidad_econÓmico","id_asset","position_enabled","buzzer_sensor_main_device","buzzer_sensor_core","voice_kit_addon","paro_de_motor_sensor_main_device","paro_de_motor_sensor_core","asistencia_sensor_main_device","asistencia_sensor_core","pánico_sensor_main_device","pánico_sensor_core","antitamper_sensor_main_device","antitamper_sensor_core","satelital_addon"]'::jsonb,
         repeat('cd', 32))::text, false) is not null as "2. lote iniciado";
do $$ declare b int; t0 timestamptz; j jsonb; begin
  for b in 0..349 loop
    j := public.pu_acc_blk(b * 200 + 1, b * 200 + 200); t0 := clock_timestamp();
    perform public.posicion_uptime_accesorios_agregar(current_setting('pu.lote')::uuid, j);
    insert into public.pu_acc_t values (extract(epoch from clock_timestamp() - t0) * 1000);
  end loop; end $$;
select cargados as "2. cargados", primera_pendiente from public.posicion_uptime_accesorios_avance(null);
-- 3. Bloque 351 con statement timeout real
\set ON_ERROR_STOP off
set statement_timeout = '1ms';
select public.posicion_uptime_accesorios_agregar(current_setting('pu.lote')::uuid, public.pu_acc_blk(70001, 70200));
reset statement_timeout;
\set ON_ERROR_STOP on
select cargados as "3. tras el timeout", primera_pendiente from public.posicion_uptime_accesorios_avance(null);
-- 4. Respuesta perdida y reenvío
select public.posicion_uptime_accesorios_agregar(current_setting('pu.lote')::uuid, public.pu_acc_blk(70001, 70200)) as "4. guardado (respuesta perdida)";
select cargados as "4. avance consultado", primera_pendiente from public.posicion_uptime_accesorios_avance(null);
select public.posicion_uptime_accesorios_agregar(current_setting('pu.lote')::uuid, public.pu_acc_blk(70001, 70200)) as "4. reenvío: filas nuevas";
select (public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 1) ->> 'total') as "4. versión previa sigue disponible";
-- 5. Reanudar hasta el final y publicar
do $$ declare p int; t0 timestamptz; j jsonb; begin
  select primera_pendiente into p from public.posicion_uptime_accesorios_avance(null);
  while p <= 80181 loop
    j := public.pu_acc_blk(p, least(p + 199, 80181)); t0 := clock_timestamp();
    perform public.posicion_uptime_accesorios_agregar(current_setting('pu.lote')::uuid, j);
    insert into public.pu_acc_t values (extract(epoch from clock_timestamp() - t0) * 1000);
    p := p + 200;
  end loop; end $$;
select cargados as "5. cargados", primera_pendiente, completo from public.posicion_uptime_accesorios_avance(null);
\timing on
select registros as "5. publicado", clientes, pos_habilitada, pos_deshabilitada from public.posicion_uptime_accesorios_publicar(current_setting('pu.lote')::uuid);
\timing off
reset role;
select count(*) as "6. filas", count(distinct fila) as unicas, min(fila), max(fila),
       (select count(*) from (select r.campos ->> 0, r.campos ->> 2 from public.posicion_uptime_accesorios_registros r
                               where r.lote_id = current_setting('pu.lote')::uuid group by 1, 2 having count(*) > 1) x) as "combinaciones cliente-económico repetidas",
       count(distinct campos ->> 3) as assets_distintos
  from public.posicion_uptime_accesorios_registros where lote_id = current_setting('pu.lote')::uuid;
select (select count(*) from public.pu_acc_src s join public.posicion_uptime_accesorios_registros r
          on r.lote_id = current_setting('pu.lote')::uuid and r.fila = (s.j ->> 'n')::int and r.campos = s.j -> 'c') as "6. registros idénticos al Excel";
select count(*) as "bloques medidos", round(avg(ms)) as prom_ms, round(percentile_cont(0.99) within group (order by ms)::numeric) as p99_ms, round(max(ms)) as max_ms from public.pu_acc_t;
-- 7. Clasificación de los 961,... valores (12 accesorios × 80,181)
select c.aplicabilidad, c.instalacion, count(*) as valores
  from public.posicion_uptime_accesorios_registros r, generate_series(5, 16) i, lateral public.posicion_uptime_accesorios_clasificar(r.campos ->> i) c
 where r.lote_id = current_setting('pu.lote')::uuid group by 1, 2 order by 3 desc;
-- 8. Búsquedas, filtros y exportación completa (como user autenticado)
-- Términos tomados de la fila 1 de los datos cargados (no se escriben datos de clientes en el repositorio).
select left(r.campos ->> 1, 5) as q_cli, r.campos ->> 2 as q_eco, r.campos ->> 3 as q_ast
  from public.posicion_uptime_accesorios_registros r where r.lote_id = current_setting('pu.lote')::uuid and r.fila = 1 \gset
set role authenticated;
\timing on
select (public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 20) - 'registros')::text as "8a. catálogo completo";
select (public.posicion_uptime_accesorios_buscar(:'q_cli', 'cliente', 'todos', 'todos', 'todos', 'todos', 1, 20) - 'registros')::text as "8b. cliente (5 primeros caracteres de la fila 1)";
select (public.posicion_uptime_accesorios_buscar(:'q_eco', 'economico', 'todos', 'todos', 'todos', 'todos', 1, 20) - 'registros')::text as "8c. económico de la fila 1";
select (public.posicion_uptime_accesorios_buscar(:'q_ast', 'asset', 'todos', 'todos', 'todos', 'todos', 1, 20) - 'registros')::text as "8d. ID Asset de la fila 1";
select (public.posicion_uptime_accesorios_buscar('', 'todos', 'panico_md', 'no_instalado', 'todos', 'todos', 1, 20) - 'registros')::text as "8e. Pánico MD no instalado";
select (public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'desinstalado', 'todos', 'todos', 1, 20) - 'registros')::text as "8f. algún accesorio desinstalado";
select (public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 4000, 20) - 'registros')::text as "8g. página 4,000";
\timing off
do $$ declare r jsonb; d int := 0; tot int := 0; n int := 0; t0 timestamptz := clock_timestamp(); exp_tot int; prev int := 0; ok bool := true; begin
  exp_tot := (public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'no_instalado', 'todos', 'todos', 1, 1) ->> 'total')::int;
  loop
    r := public.posicion_uptime_accesorios_exportar('', 'todos', 'todos', 'no_instalado', 'todos', 'todos', d, 5000);
    exit when jsonb_array_length(r -> 'registros') = 0;
    if ((r -> 'registros' -> 0 ->> 'fila')::int) <= prev then ok := false; end if;
    n := n + 1; tot := tot + jsonb_array_length(r -> 'registros'); d := (r ->> 'ultima_fila')::int; prev := d;
  end loop;
  raise notice '9. exportación «algún accesorio no instalado»: % registros en % bloques de hasta 5,000 (búsqueda: %; en orden: %) · %', tot, n, exp_tot, ok, clock_timestamp() - t0;
  d := 0; tot := 0; n := 0; t0 := clock_timestamp();
  loop
    r := public.posicion_uptime_accesorios_exportar('', 'todos', 'todos', 'todos', 'todos', 'todos', d, 5000);
    exit when jsonb_array_length(r -> 'registros') = 0;
    n := n + 1; tot := tot + jsonb_array_length(r -> 'registros'); d := (r ->> 'ultima_fila')::int;
  end loop;
  raise notice '9. exportación del catálogo completo: % registros en % bloques · %', tot, n, clock_timestamp() - t0;
end $$;
reset role;
select pg_size_pretty(pg_total_relation_size('public.posicion_uptime_accesorios_registros')) as "tabla + índices";
drop function public.pu_acc_blk(int, int); drop table public.pu_acc_src; drop table public.pu_acc_t;
