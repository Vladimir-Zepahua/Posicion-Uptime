-- ════════════════════════════════════════════════════════════════════════════
-- Verificación de la carga reanudable (migración 20261212_renovaciones_carga_reanudable.sql)
-- Para ejecutar en Supabase → SQL Editor DESPUÉS de aplicar la migración.
--
-- · Todo corre en una transacción que termina en ROLLBACK: no deja usuarios, lotes ni cambios.
--   La versión publicada y cualquier carga en preparación existentes quedan intactas.
-- · Crea, dentro de la transacción, dos administradores y un usuario de prueba.
-- · Cada comprobación emite NOTICE «OK …»; cualquier fallo aborta con «FALLO …». Si el script
--   termina sin error en rojo, todas las comprobaciones pasaron.
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── S0. Preparación (como postgres) ─────────────────────────────────────────
reset role;
create function pg_temp.rn(p_n integer, p_f text, p_kv jsonb) returns jsonb
language sql immutable as $$
  select jsonb_build_object('n', p_n, 'f', p_f, 'c',
    (select jsonb_agg(coalesce(p_kv ->> i::text, '') order by i) from generate_series(0, 61) i));
$$;
create function pg_temp.blk(p_desde integer, p_hasta integer) returns jsonb
language sql immutable as $$
  select jsonb_agg(pg_temp.rn(i, case when i % 10 <> 0 then '2027-01-01' end,
                              jsonb_build_object('0', 'RS-' || i, '4', 'Cliente ' || (i % 7), '32', lpad(i::text, 8, '0'))) order by i)
    from generate_series(p_desde, p_hasta) i;
$$;
create function pg_temp.enc() returns jsonb language sql immutable as $$
  select jsonb_agg('Encabezado ' || i order by i) from generate_series(1, 62) i;
$$;
grant execute on function pg_temp.rn(integer, text, jsonb) to authenticated;
grant execute on function pg_temp.blk(integer, integer) to authenticated;
grant execute on function pg_temp.enc() to authenticated;

do $$
declare v_a1 uuid := gen_random_uuid(); v_a2 uuid := gen_random_uuid(); v_u uuid := gen_random_uuid();
begin
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at) values
    ('00000000-0000-0000-0000-000000000000', v_a1, 'authenticated','authenticated','prueba.reanudar.a1@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_a2, 'authenticated','authenticated','prueba.reanudar.a2@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_u,  'authenticated','authenticated','prueba.reanudar.u@tecnomotum.com',  '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values
    ('prueba.reanudar.a1@tecnomotum.com', v_a1, 'admin', true),
    ('prueba.reanudar.a2@tecnomotum.com', v_a2, 'admin', true),
    ('prueba.reanudar.u@tecnomotum.com',  v_u,  'user',  true);
  perform set_config('pu.a1', v_a1::text, true);
  perform set_config('pu.a2', v_a2::text, true);
  perform set_config('pu.u',  v_u::text,  true);
  perform set_config('pu.base_lote', coalesce(public.posicion_uptime_renovaciones_lote_publicado()::text, ''), true);
  perform set_config('pu.base_n', (select count(*) from public.posicion_uptime_renovaciones_registros r
                                     where r.lote_id = public.posicion_uptime_renovaciones_lote_publicado())::text, true);
  perform set_config('pu.prep_n', (select count(*) from public.posicion_uptime_renovaciones_lotes where estado = 'preparacion')::text, true);
  raise notice 'OK S0: cuentas de prueba creadas (se revierten al final)';
end $$;

-- ── S1. Estructura y permisos ───────────────────────────────────────────────
do $$
declare f text;
begin
  if not exists (select 1 from information_schema.columns where table_schema = 'public'
                  and table_name = 'posicion_uptime_renovaciones_lotes' and column_name = 'huella')
     or not exists (select 1 from information_schema.columns where table_schema = 'public'
                  and table_name = 'posicion_uptime_renovaciones_lotes' and column_name = 'actualizado_en') then
    raise exception 'FALLO S1: faltan las columnas huella o actualizado_en'; end if;
  -- Un solo índice trigram de b_todo: en la tabla de registros (20261212) o, desde 20261214, en la tabla
  -- de búsqueda posicion_uptime_renovaciones_busqueda (y ninguno en la de registros).
  if not ((select count(*) from pg_indexes where schemaname = 'public' and tablename = 'posicion_uptime_renovaciones_registros'
             and indexdef like '%gin_trgm_ops%') = 1
          and exists (select 1 from pg_indexes where schemaname = 'public' and indexname = 'posicion_uptime_renovaciones_registros_b_todo'))
     and not (to_regclass('public.posicion_uptime_renovaciones_busqueda') is not null
          and (select count(*) from pg_indexes where schemaname = 'public' and tablename = 'posicion_uptime_renovaciones_registros' and indexdef like '%gin_trgm_ops%') = 0
          and (select count(*) from pg_indexes where schemaname = 'public' and tablename = 'posicion_uptime_renovaciones_busqueda' and indexdef like '%gin_trgm_ops%') = 1
          and exists (select 1 from pg_indexes where schemaname = 'public' and indexname = 'posicion_uptime_renovaciones_busqueda_b_todo')) then
    raise exception 'FALLO S1: debe quedar un solo índice trigram (b_todo)'; end if;
  foreach f in array array[
    'public.posicion_uptime_renovaciones_avance(uuid)',
    'public.posicion_uptime_renovaciones_iniciar(text,integer,integer,jsonb,text)',
    'public.posicion_uptime_renovaciones_iniciar(text,integer,integer,jsonb)',
    'public.posicion_uptime_renovaciones_agregar(uuid,jsonb)',
    'public.posicion_uptime_renovaciones_publicar(uuid)',
    'public.posicion_uptime_renovaciones_buscar(text,text,date,text,integer,integer)'] loop
    if has_function_privilege('anon', f, 'execute') then raise exception 'FALLO S1: anon puede ejecutar %', f; end if;
    if not has_function_privilege('authenticated', f, 'execute') then raise exception 'FALLO S1: authenticated no puede ejecutar %', f; end if;
    if not (select p.prosecdef and p.proconfig @> array['search_path=""'] from pg_proc p where p.oid = f::regprocedure) then
      raise exception 'FALLO S1: % no es SECURITY DEFINER con search_path vacío', f; end if;
  end loop;
  raise notice 'OK S1: columnas huella y actualizado_en, un solo índice trigram (b_todo), RPC nuevas y reemplazadas con los permisos correctos';
end $$;

-- ── S2. Escritura idempotente y avance ──────────────────────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.a1'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare v uuid; n int; a record; h text := repeat('ab', 32);
begin
  v := public.posicion_uptime_renovaciones_iniciar('reanudable.xlsx', 1000, 900, pg_temp.enc(), h);
  perform set_config('pu.lote', v::text, true);
  select * into a from public.posicion_uptime_renovaciones_avance(null);
  if a.lote_id <> v or a.cargados <> 0 or a.primera_pendiente <> 1 or a.completo or a.huella <> h then
    raise exception 'FALLO S2: avance inicial %', row_to_json(a); end if;
  n := public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(1, 200));
  if n <> 200 then raise exception 'FALLO S2: el bloque 1 insertó %', n; end if;
  -- Reenvío del mismo bloque (respuesta perdida o tiempo de espera ambiguo): no duplica.
  n := public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(1, 200));
  if n <> 0 then raise exception 'FALLO S2: el reenvío insertó % filas', n; end if;
  -- Bloque que se superpone (101..300): solo agrega las nuevas.
  n := public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(101, 300));
  if n <> 100 then raise exception 'FALLO S2: la superposición insertó %', n; end if;
  select * into a from public.posicion_uptime_renovaciones_avance(v);
  if a.cargados <> 300 or a.fechas_cargadas <> 270 or a.primera_pendiente <> 301 or a.completo then
    raise exception 'FALLO S2: avance tras 300 filas %', row_to_json(a); end if;
  -- Mismo número de fila con otro contenido: se rechaza y no cambia nada.
  begin
    perform public.posicion_uptime_renovaciones_agregar(v, jsonb_build_array(pg_temp.rn(150, null, '{"0":"OTRO"}')));
    raise exception 'FALLO S2: se aceptó una fila existente con otro contenido';
  exception when invalid_parameter_value then
    if sqlerrm <> 'PU_RENOVACIONES_ROW_MISMATCH' then raise; end if;
  end;
  select * into a from public.posicion_uptime_renovaciones_avance(v);
  if a.cargados <> 300 then raise exception 'FALLO S2: el rechazo cambió el avance'; end if;
  raise notice 'OK S2: reenvío sin duplicados, superposición solo agrega filas nuevas, contenido distinto rechazado (PU_RENOVACIONES_ROW_MISMATCH), avance correcto';
end $$;
reset role;

-- ── S3. Huecos: primer registro pendiente y publicación bloqueada ──────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.a1'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare v uuid := current_setting('pu.lote')::uuid; a record; r jsonb;
begin
  -- Se guarda el bloque 401..600 pero no el 301..400 (por ejemplo, un tiempo de espera).
  perform public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(401, 600));
  select * into a from public.posicion_uptime_renovaciones_avance(v);
  if a.cargados <> 500 or a.primera_pendiente <> 301 then raise exception 'FALLO S3: hueco no detectado %', row_to_json(a); end if;
  -- Completar 601..1000 y publicar con el hueco: se rechaza; la versión vigente no cambia.
  perform public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(601, 1000));
  begin perform public.posicion_uptime_renovaciones_publicar(v);
        raise exception 'FALLO S3: se publicó con filas faltantes';
  exception when invalid_parameter_value then null; end;
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 1);
  if current_setting('pu.base_lote') <> '' and (r ->> 'total')::int <> current_setting('pu.base_n')::int then
    raise exception 'FALLO S3: la versión vigente cambió'; end if;
  if current_setting('pu.base_lote') = '' and (r ->> 'publicado')::boolean then
    raise exception 'FALLO S3: apareció una versión publicada'; end if;
  -- Reanudar desde el primer pendiente: 301..400 y reenvío de 401..600 (ya guardado).
  perform public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(301, 400));
  perform public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(401, 600));
  select * into a from public.posicion_uptime_renovaciones_avance(v);
  if a.cargados <> 1000 or a.fechas_cargadas <> 900 or a.primera_pendiente is not null or not a.completo then
    raise exception 'FALLO S3: avance al completar %', row_to_json(a); end if;
  raise notice 'OK S3: hueco detectado (primer pendiente 301), publicación rechazada con filas faltantes, versión vigente intacta, reanudación completa sin duplicados';
end $$;
reset role;

-- ── S4. Aislamiento y permisos de avance ────────────────────────────────────
do $$
declare a record; n int;
begin
  perform set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.a2'), 'role', 'authenticated')::text, true);
  set local role authenticated;
  select count(*) into n from public.posicion_uptime_renovaciones_avance(current_setting('pu.lote')::uuid);
  if n <> 0 then raise exception 'FALLO S4: otro administrador ve el avance de un lote ajeno'; end if;
  begin perform public.posicion_uptime_renovaciones_agregar(current_setting('pu.lote')::uuid, pg_temp.blk(1, 1));
        raise exception 'FALLO S4: otro administrador escribió en un lote ajeno';
  exception when no_data_found then null; end;
  -- Iniciar su propia carga no borra la carga reciente del primer administrador.
  perform public.posicion_uptime_renovaciones_iniciar('otra.xlsx', 5, 0, pg_temp.enc(), null);
  reset role;
  if not exists (select 1 from public.posicion_uptime_renovaciones_lotes where id = current_setting('pu.lote')::uuid) then
    raise exception 'FALLO S4: una carga ajena borró un lote con actividad reciente'; end if;
  perform set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.u'), 'role', 'authenticated')::text, true);
  set local role authenticated;
  begin perform * from public.posicion_uptime_renovaciones_avance(null);
        raise exception 'FALLO S4: user consultó el avance';
  exception when insufficient_privilege then null; end;
  reset role;
  raise notice 'OK S4: avance solo del lote propio; otro administrador no lo ve ni lo modifica ni lo borra; user sin acceso';
end $$;

-- ── S5. Limpieza por inactividad (24 h sin actividad) ───────────────────────
do $$
begin
  update public.posicion_uptime_renovaciones_lotes set actualizado_en = now() - interval '25 hours', creado_en = now() - interval '26 hours'
   where id = current_setting('pu.lote')::uuid;
  perform set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.a2'), 'role', 'authenticated')::text, true);
  set local role authenticated;
  perform public.posicion_uptime_renovaciones_iniciar('otra2.xlsx', 5, 0, pg_temp.enc(), null);
  reset role;
  if exists (select 1 from public.posicion_uptime_renovaciones_lotes where id = current_setting('pu.lote')::uuid) then
    raise exception 'FALLO S5: no se limpió un lote con más de 24 h sin actividad'; end if;
  raise notice 'OK S5: un lote con más de 24 h sin actividad se limpia al iniciar otra carga';
end $$;

-- ── S6. Publicación completa por bloques reanudados ─────────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.a1'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare v uuid; m record; r jsonb; a record;
begin
  v := public.posicion_uptime_renovaciones_iniciar('completo.xlsx', 1000, 900, pg_temp.enc(), repeat('cd', 32));
  perform public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(1, 350));
  perform public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(301, 700));     -- superpuesto
  select * into a from public.posicion_uptime_renovaciones_avance(null);
  perform public.posicion_uptime_renovaciones_agregar(v, pg_temp.blk(a.primera_pendiente, 1000));
  select * into m from public.posicion_uptime_renovaciones_publicar(v);
  if m.registros <> 1000 or m.con_fecha <> 900 or m.sin_fecha <> 100 then raise exception 'FALLO S6: metadatos %', row_to_json(m); end if;
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 1);
  if (r ->> 'total')::int <> 1000 or (r ->> 'sin_fecha')::int <> 100 then raise exception 'FALLO S6: versión publicada %', r - 'registros'; end if;
  r := public.posicion_uptime_renovaciones_buscar('rs-15', 'ids', date '2026-12-10', 'todos', 1, 100);
  if (r ->> 'total')::int <> 11 then raise exception 'FALLO S6: búsqueda por campo (%)', r ->> 'total'; end if;
  r := public.posicion_uptime_renovaciones_buscar('00000150', 'serie', date '2026-12-10', 'todos', 1, 100);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'coincide' <> '[32]'::jsonb then raise exception 'FALLO S6: búsqueda por Serie'; end if;
  r := public.posicion_uptime_renovaciones_buscar('00000150', 'ids', date '2026-12-10', 'todos', 1, 100);
  if (r ->> 'total')::int <> 0 then raise exception 'FALLO S6: el campo elegido no restringe la búsqueda'; end if;
  reset role;
  if (select count(*) from public.posicion_uptime_renovaciones_registros where lote_id = v) <> 1000
     or (select count(distinct fila) from public.posicion_uptime_renovaciones_registros where lote_id = v) <> 1000 then
    raise exception 'FALLO S6: filas duplicadas o faltantes'; end if;
  raise notice 'OK S6: carga reanudada con superposición publicada completa (1,000 filas únicas, 900 fechas, 100 sin fecha); búsqueda por campo correcta';
end $$;
reset role;

-- ── S7. Estado previo intacto ───────────────────────────────────────────────
do $$ begin
  raise notice 'OK S7: todo se revierte con ROLLBACK (versión publicada y cargas en preparación previas: %)', current_setting('pu.prep_n');
end $$;

rollback;
