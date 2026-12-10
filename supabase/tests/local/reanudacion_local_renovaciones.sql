-- Prueba LOCAL (no es para Supabase): carga interrumpida y reanudada de 106,015 registros con las
-- RPC reales. Corre en modo autocommit, como PostgREST (cada llamada es su propia transacción).
--   1. Versión publicada previa (3 registros) que debe seguir disponible hasta el final.
--   2. Bloques 1..350 de 200 (70,000 registros).
--   3. Bloque 351 (70,001–70,200) con un statement timeout REAL (57014): no queda nada de ese bloque.
--   4. Respuesta perdida: el bloque 351 se guarda pero el cliente no recibe la respuesta; el avance
--      se recupera consultando a Supabase y el reenvío no duplica.
--   5. Reanudación desde el primer registro pendiente hasta 106,015 y publicación.
-- Uso: psql -d pu_renovaciones_local -f supabase/tests/local/reanudacion_local_renovaciones.sql
\set ON_ERROR_STOP on
reset role;
select set_config('request.jwt.claims', '', false);
delete from public.app_users where email = 'reanudar.local@tecnomotum.com';
delete from auth.users where email = 'reanudar.local@tecnomotum.com';
insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
values ('00000000-0000-0000-0000-000000000000', '22222222-2222-2222-2222-222222222222', 'authenticated', 'authenticated',
        'reanudar.local@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
insert into public.app_users (email, auth_user_id, role, is_active) values ('reanudar.local@tecnomotum.com', '22222222-2222-2222-2222-222222222222', 'admin', true);

drop table if exists public.perf_src_reanudar;
create table public.perf_src_reanudar as
select i as n,
  case when i <= 1300 then null else to_char(date '2024-01-01' + ((i * 37) % 1460), 'YYYY-MM-DD') end as f,
  (select jsonb_agg(case k
      when 0 then 'SUSADSHIS' || lpad(i::text, 6, '0') when 1 then 'ESUS' || i when 2 then i::text
      when 4 then 'FLOTA ' || (i % 3000) when 5 then 'RAZÓN SOCIAL ' || (i % 3000) || ' SA DE CV'
      when 9 then 'CLIENTE PADRE ' || (i % 900) when 6 then (i % 50) || ' EQUIPOS'
      when 11 then case when i % 4 = 0 then 'BAJA' else 'ACTIVA' end
      when 32 then case when i % 3 = 0 then (352094080000000 + i)::text else lpad(i::text, 8, '0') end
      when 43 then (100000 + i)::text when 44 then 'ECO-' || (i % 20000)
      when 54 then '3ALFCYCS' || lpad(i::text, 9, '0') when 55 then 'PL' || (i % 50000)
      when 45 then 'Comentario de seguimiento ' || i
      else 'VALOR ' || k || '-' || (i % 97) end order by k) from generate_series(0, 61) k) as c
  from generate_series(1, 106015) i;
create index on public.perf_src_reanudar (n);
grant select on public.perf_src_reanudar to authenticated;
create or replace function public.pu_tmp_blk(p_desde int, p_hasta int) returns jsonb language sql stable as $$
  select jsonb_agg(jsonb_build_object('n', n, 'f', f, 'c', c) order by n) from public.perf_src_reanudar where n between p_desde and p_hasta;
$$;
grant execute on function public.pu_tmp_blk(int, int) to authenticated;
create table if not exists public.pu_tmp_t (paso text, ms numeric);
truncate public.pu_tmp_t; grant all on public.pu_tmp_t to authenticated;

select set_config('request.jwt.claims', '{"sub":"22222222-2222-2222-2222-222222222222","role":"authenticated"}', false);
set role authenticated;
select (public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 1) ->> 'total') as "1. versión publicada previa (registros)";

-- 2. Bloques 1..350
select set_config('pu.lote', public.posicion_uptime_renovaciones_iniciar('ListadeBaseSuscripciones-091226.xlsx', 106015, 104715,
         (select jsonb_agg('E' || i) from generate_series(1, 62) i), repeat('ef', 32))::text, false) is not null as "2. lote iniciado";
do $$ declare b int; t0 timestamptz; j jsonb; begin
  for b in 0..349 loop
    j := public.pu_tmp_blk(b * 200 + 1, b * 200 + 200);
    t0 := clock_timestamp();
    perform public.posicion_uptime_renovaciones_agregar(current_setting('pu.lote')::uuid, j);
    insert into public.pu_tmp_t values ('bloque', extract(epoch from clock_timestamp() - t0) * 1000);
  end loop; end $$;
select cargados as "2. cargados", fechas_cargadas, primera_pendiente from public.posicion_uptime_renovaciones_avance(null);

-- 3. Bloque 351 con statement timeout real
\set ON_ERROR_STOP off
set statement_timeout = '1ms';
select public.posicion_uptime_renovaciones_agregar(current_setting('pu.lote')::uuid, public.pu_tmp_blk(70001, 70200));
reset statement_timeout;
\set ON_ERROR_STOP on
select cargados as "3. tras el timeout: cargados", primera_pendiente from public.posicion_uptime_renovaciones_avance(null);

-- 4. Respuesta perdida: el bloque se guarda; el cliente consulta el avance y reenvía sin duplicar
select public.posicion_uptime_renovaciones_agregar(current_setting('pu.lote')::uuid, public.pu_tmp_blk(70001, 70200)) as "4. guardado (respuesta perdida)";
select cargados as "4. avance consultado: cargados", primera_pendiente from public.posicion_uptime_renovaciones_avance(null);
select public.posicion_uptime_renovaciones_agregar(current_setting('pu.lote')::uuid, public.pu_tmp_blk(70001, 70200)) as "4. reenvío: filas nuevas";
select (public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 1) ->> 'total') as "4. versión vigente sigue disponible";

-- 5. Reanudar desde el primer pendiente hasta el final y publicar
do $$ declare p int; t0 timestamptz; j jsonb; begin
  select primera_pendiente into p from public.posicion_uptime_renovaciones_avance(null);
  while p <= 106015 loop
    j := public.pu_tmp_blk(p, least(p + 199, 106015));
    t0 := clock_timestamp();
    perform public.posicion_uptime_renovaciones_agregar(current_setting('pu.lote')::uuid, j);
    insert into public.pu_tmp_t values ('bloque', extract(epoch from clock_timestamp() - t0) * 1000);
    p := p + 200;
  end loop; end $$;
select cargados as "5. cargados", fechas_cargadas, primera_pendiente, completo from public.posicion_uptime_renovaciones_avance(null);
select registros as "5. publicado: registros", con_fecha, sin_fecha from public.posicion_uptime_renovaciones_publicar(current_setting('pu.lote')::uuid);
reset role;
select count(*) as "5. filas", count(distinct fila) as filas_unicas, min(fila), max(fila),
       count(fecha_vencimiento) as fechas, count(*) - count(fecha_vencimiento) as sin_fecha
  from public.posicion_uptime_renovaciones_registros where lote_id = current_setting('pu.lote')::uuid;
select count(*) as "5. lotes publicados", (select count(*) from public.posicion_uptime_renovaciones_lotes where estado = 'preparacion') as en_preparacion
  from public.posicion_uptime_renovaciones_lotes where estado = 'publicado';
select count(*) as "bloques medidos (solo la RPC agregar)", round(avg(ms)) as prom_ms, round(percentile_cont(0.99) within group (order by ms)::numeric) as p99_ms, round(max(ms)) as max_ms
  from public.pu_tmp_t;
select pg_size_pretty(sum(pg_relation_size(('public.' || indexname)::regclass))) as "índices trigram (tamaño)"
  from pg_indexes where tablename = 'posicion_uptime_renovaciones_registros' and indexdef like '%gin_trgm_ops%';
-- Limpieza de objetos auxiliares de la prueba (la versión publicada queda como resultado)
drop function public.pu_tmp_blk(int, int); drop table public.perf_src_reanudar; drop table public.pu_tmp_t;
