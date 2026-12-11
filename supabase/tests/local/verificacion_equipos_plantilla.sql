-- ════════════════════════════════════════════════════════════════════════════
-- Verificación de Equipos e IMEI con consulta en el servidor (migración 20261215_equipos_consulta_servidor.sql)
-- Para ejecutar en Supabase → SQL Editor DESPUÉS de aplicar la migración (y la 20261214).
-- Archivo GENERADO por supabase/tests/local/generar_verificacion_equipos.py: no editar a mano.
--
-- · Todo corre en una transacción que termina en ROLLBACK: no deja usuarios, lotes, trabajos ni cambios. Si
--   ya hay una versión publicada, las pruebas la reemplazan DENTRO de la transacción; el ROLLBACK la restaura.
-- · Conjunto sintético ({{NT}} equipos × {{NU}} unidades, sin datos de clientes) con los casos de las reglas de
--   relación; sus datos derivados y los {{NCASOS}} resultados esperados se calcularon con el código de index.html
--   (el mismo que usa el navegador), así que se compara el servidor real con lo que mostraría el navegador.
-- · Cada comprobación emite NOTICE «OK …»; cualquier fallo aborta con «FALLO …».
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── E0. Preparación ─────────────────────────────────────────────────────────
reset role;
create function pg_temp.base_t() returns jsonb language sql immutable as $$ select {{BASE_T}}::jsonb $$;
create function pg_temp.base_u() returns jsonb language sql immutable as $$ select {{BASE_U}}::jsonb $$;
create function pg_temp.der_t() returns jsonb language sql immutable as $$ select {{DER_T}}::jsonb $$;
create function pg_temp.der_u() returns jsonb language sql immutable as $$ select {{DER_U}}::jsonb $$;
create function pg_temp.casos() returns jsonb language sql immutable as $$ select {{CASOS}}::jsonb $$;
-- Elementos [desde, hasta] (base 1) de un arreglo JSON.
create function pg_temp.tramo(p jsonb, a integer, b integer) returns jsonb language sql immutable as $$
  select coalesce(jsonb_agg(e order by o), '[]') from jsonb_array_elements(p) with ordinality x(e, o) where o between a and b $$;
create function pg_temp.como(p_uid uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_uid, 'role', 'authenticated')::text, true) $$;
grant execute on function pg_temp.base_t(), pg_temp.base_u(), pg_temp.der_t(), pg_temp.der_u(), pg_temp.casos(),
  pg_temp.tramo(jsonb, integer, integer), pg_temp.como(uuid) to authenticated, anon;
do $$
declare v_a uuid := gen_random_uuid(); v_u uuid := gen_random_uuid(); v_off uuid := gen_random_uuid();
begin
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at) values
    ('00000000-0000-0000-0000-000000000000', v_a,   'authenticated','authenticated','prueba.eqs.admin@tecnomotum.com',    '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_u,   'authenticated','authenticated','prueba.eqs.user@tecnomotum.com',     '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_off, 'authenticated','authenticated','prueba.eqs.inactivo@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values
    ('prueba.eqs.admin@tecnomotum.com', v_a, 'admin', true), ('prueba.eqs.user@tecnomotum.com', v_u, 'user', true),
    ('prueba.eqs.inactivo@tecnomotum.com', v_off, 'admin', false);
  perform set_config('pu.a', v_a::text, true); perform set_config('pu.u', v_u::text, true); perform set_config('pu.off', v_off::text, true);
  perform set_config('pu.base_lote', coalesce(public.posicion_uptime_equipos_lote_publicado()::text, ''), true);
  perform set_config('pu.otros', (select count(*) from public.posicion_uptime_imei_records)::text || '/' ||
                                 (select count(*) from public.posicion_uptime_renovaciones_lotes)::text || '/' ||
                                 (select count(*) from public.posicion_uptime_accesorios_lotes)::text, true);
  raise notice 'OK E0: cuentas de prueba creadas (se revierten al final)';
end $$;

-- ── E1. Estructura, RLS y permisos ──────────────────────────────────────────
do $$
declare t text; f text;
begin
  foreach t in array array['public.posicion_uptime_equipos_der_tecnico', 'public.posicion_uptime_equipos_der_unidades', 'public.posicion_uptime_trabajos'] loop
    if to_regclass(t) is null then raise exception 'FALLO E1: falta la tabla %', t; end if;
    if not (select c.relrowsecurity from pg_class c where c.oid = t::regclass) then raise exception 'FALLO E1: RLS no habilitado en %', t; end if;
    if (select count(*) from pg_policies p where p.schemaname || '.' || p.tablename = t) <> 0 then raise exception 'FALLO E1: hay políticas en %', t; end if;
    if has_table_privilege('anon', t, 'select') or has_table_privilege('authenticated', t, 'select') or has_table_privilege('authenticated', t, 'insert')
       or has_table_privilege('authenticated', t, 'update') or has_table_privilege('authenticated', t, 'delete') then
      raise exception 'FALLO E1: acceso directo permitido en %', t; end if;
  end loop;
  foreach f in array array['public.posicion_uptime_equipos_buscar(text,text,integer,integer,integer)',
      'public.posicion_uptime_equipos_derivados_iniciar(uuid)', 'public.posicion_uptime_equipos_derivados_agregar(uuid,text,jsonb)',
      'public.posicion_uptime_equipos_derivados_avance(uuid)', 'public.posicion_uptime_equipos_derivados_error(uuid,text)',
      'public.posicion_uptime_equipos_derivados_finalizar(uuid)', 'public.posicion_uptime_equipos_publicar(uuid)',
      'public.posicion_uptime_equipos_iniciar(text,integer,text,integer,text)', 'public.posicion_uptime_equipos_agregar(uuid,text,jsonb)',
      'public.posicion_uptime_equipos_avance(uuid)', 'public.posicion_uptime_equipos_registros(uuid,text,integer,integer)'] loop
    if not (select p.prosecdef and p.proconfig @> array['search_path=""'] from pg_proc p where p.oid = f::regprocedure) then
      raise exception 'FALLO E1: % sin SECURITY DEFINER o sin search_path vacío', f; end if;
    if has_function_privilege('anon', f, 'execute') or not has_function_privilege('authenticated', f, 'execute')
       or exists (select 1 from pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a where p.oid = f::regprocedure and a.grantee = 0) then
      raise exception 'FALLO E1: permisos EXECUTE incorrectos en %', f; end if;
  end loop;
  foreach f in array array['public.posicion_uptime_equipos_lote_preparable(uuid)', 'public.posicion_uptime_equipos_lote_eliminado()',
      'public.posicion_uptime_equipos_pendiente(uuid,text,integer)'] loop
    if has_function_privilege('anon', f, 'execute') or has_function_privilege('authenticated', f, 'execute') then
      raise exception 'FALLO E1: la función auxiliar % es ejecutable por clientes', f; end if;
  end loop;
  if (select count(*) from pg_indexes i where i.tablename in ('posicion_uptime_equipos_der_tecnico', 'posicion_uptime_equipos_der_unidades') and i.indexdef like '%gin_trgm_ops%') <> 2 then
    raise exception 'FALLO E1: faltan los índices trigram del texto de búsqueda'; end if;
  if not exists (select 1 from pg_trigger g where g.tgname = 'posicion_uptime_equipos_lote_eliminado') then raise exception 'FALLO E1: falta el disparador de limpieza de trabajos'; end if;
  raise notice 'OK E1: RLS sin políticas ni acceso directo, RPC SECURITY DEFINER con search_path vacío solo para authenticated, auxiliares sin EXECUTE, índices y disparador';
end $$;

-- ── E2. Carga, datos derivados, publicación atómica y resultados ───────────
select pg_temp.como(current_setting('pu.a')::uuid);
set local role authenticated;
do $$
declare v uuid; r jsonb; n integer; ok boolean; c jsonb; got jsonb; pg integer; res jsonb; k integer := 0; half integer;
begin
  v := public.posicion_uptime_equipos_iniciar('verificacion_t.xlsx', {{NT}}, 'verificacion_u.xlsx', {{NU}}, repeat('ab', 32));
  -- Registros originales: carga idempotente y reanudable (publicación interrumpida)
  n := public.posicion_uptime_equipos_agregar(v, 'tecnico', pg_temp.base_t());
  if n <> {{NT}} then raise exception 'FALLO E2: se guardaron % de % equipos', n, {{NT}}; end if;
  n := public.posicion_uptime_equipos_agregar(v, 'unidades', pg_temp.tramo(pg_temp.base_u(), 1, {{NU}} / 2));
  r := public.posicion_uptime_equipos_avance(null);
  if r ->> 'lote_id' <> v::text or r ->> 'huella' <> repeat('ab', 32) or r ->> 'pendiente_tecnico' is not null
     or (r ->> 'pendiente_unidades')::integer <> {{NU}} / 2 + 1 or (r ->> 'unidades')::integer <> {{NU}} / 2 then
    raise exception 'FALLO E2: avance de la publicación interrumpida incorrecto %', r; end if;
  n := public.posicion_uptime_equipos_agregar(v, 'tecnico', pg_temp.base_t());
  if n <> 0 then raise exception 'FALLO E2: el reenvío de registros originales duplicó % filas', n; end if;
  begin perform public.posicion_uptime_equipos_agregar(v, 'tecnico', jsonb_build_array(jsonb_set(pg_temp.base_t() -> 0, '{modelo}', '"OTRO MODELO"')));
        raise exception 'FALLO E2: aceptó otro contenido para un registro original ya guardado'; exception when others then if sqlerrm not like 'PU_EQUIPOS_ROW_MISMATCH%' then raise; end if; end;
  n := public.posicion_uptime_equipos_agregar(v, 'unidades', pg_temp.base_u());
  if n <> {{NU}} - {{NU}} / 2 then raise exception 'FALLO E2: la reanudación de originales insertó % (esperado %)', n, {{NU}} - {{NU}} / 2; end if;
  r := public.posicion_uptime_equipos_avance(v);
  if r ->> 'pendiente_tecnico' is not null or r ->> 'pendiente_unidades' is not null or (r ->> 'unidades')::integer <> {{NU}} then
    raise exception 'FALLO E2: originales incompletos tras reanudar %', r; end if;
  if jsonb_array_length(public.posicion_uptime_equipos_registros(v, 'unidades', 0, 5000)) <> {{NU}}
     or (public.posicion_uptime_equipos_registros(v, 'tecnico', 1, 1) -> 0 ->> 'fila')::integer <> 2 then
    raise exception 'FALLO E2: lectura de registros originales incorrecta'; end if;
  r := public.posicion_uptime_equipos_derivados_iniciar(v);
  if r ->> 'estado' <> 'procesando' then raise exception 'FALLO E2: trabajo no inició (%)', r; end if;
  -- Validación de los datos derivados recibidos
  begin perform public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', jsonb_build_array(jsonb_build_object('n', 1, 'rel', jsonb_build_array(2, 1), 'r', jsonb_build_array(0, 0, 0), 'x', 'a')));
        raise exception 'FALLO E2: aceptó relaciones desordenadas'; exception when others then if sqlerrm not like 'PU_EQUIPOS_INVALID_DERIVED%' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', jsonb_build_array(jsonb_build_object('n', {{NT}} + 1, 'rel', '[]'::jsonb, 'r', jsonb_build_array(0, 0, 0), 'x', 'a')));
        raise exception 'FALLO E2: aceptó una fila fuera del archivo'; exception when others then if sqlerrm not like 'PU_EQUIPOS_INVALID_DERIVED%' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_derivados_agregar(v, 'unidades', jsonb_build_array(jsonb_build_object('n', 1, 'rel', jsonb_build_array({{NT}} + 1), 'r', jsonb_build_array(0, 0, 0, 0, 0), 'x', 'a')));
        raise exception 'FALLO E2: aceptó una relación con una fila inexistente'; exception when others then if sqlerrm not like 'PU_EQUIPOS_INVALID_DERIVED%' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', jsonb_build_array(jsonb_build_object('n', 1, 'rel', '[]'::jsonb, 'r', jsonb_build_array(0, 0), 'x', 'a')));
        raise exception 'FALLO E2: aceptó rangos incompletos'; exception when others then if sqlerrm not like 'PU_EQUIPOS_INVALID_DERIVED%' then raise; end if; end;
  -- Envío parcial: equipos completos, la mitad de las unidades
  half := {{NU}} / 2;
  n := public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', pg_temp.der_t());
  if n <> {{NT}} then raise exception 'FALLO E2: se guardaron % de % equipos derivados', n, {{NT}}; end if;
  n := public.posicion_uptime_equipos_derivados_agregar(v, 'unidades', pg_temp.tramo(pg_temp.der_u(), 1, half));
  n := public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', pg_temp.der_t());
  if n <> 0 then raise exception 'FALLO E2: el reenvío duplicó % registros derivados', n; end if;
  begin perform public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico',
          jsonb_build_array(jsonb_set(pg_temp.der_t() -> 0, '{x}', '"otro texto"')));
        raise exception 'FALLO E2: aceptó contenido distinto para una fila ya guardada'; exception when others then if sqlerrm not like 'PU_EQUIPOS_DERIVED_MISMATCH%' then raise; end if; end;
  r := public.posicion_uptime_equipos_derivados_avance(v);
  if (r ->> 'pendiente_unidades')::integer <> half + 1 or r ->> 'pendiente_tecnico' is not null then raise exception 'FALLO E2: avance incorrecto %', r; end if;
  -- Contador de avance incremental: solo cuentan inserciones reales; nunca supera el total
  if (r -> 'trabajo' ->> 'procesados')::integer <> {{NT}} + half then raise exception 'FALLO E2: procesados % (esperado %)', r -> 'trabajo' ->> 'procesados', {{NT}} + half; end if;
  n := public.posicion_uptime_equipos_derivados_agregar(v, 'unidades', pg_temp.tramo(pg_temp.der_u(), half - 1, half + 2));
  if n <> 2 then raise exception 'FALLO E2: un bloque solapado insertó % (esperado 2)', n; end if;
  r := public.posicion_uptime_equipos_derivados_avance(v);
  if (r -> 'trabajo' ->> 'procesados')::integer <> {{NT}} + half + 2 then raise exception 'FALLO E2: el bloque solapado contó % (esperado %)', r -> 'trabajo' ->> 'procesados', {{NT}} + half + 2; end if;
  half := half + 2;
  r := public.posicion_uptime_equipos_derivados_iniciar(v);
  if (r ->> 'procesados')::integer <> {{NT}} + half then raise exception 'FALLO E2: la reanudación alteró el avance %', r; end if;
  -- Publicar con datos derivados incompletos: se rechaza y la versión anterior sigue publicada
  begin perform public.posicion_uptime_equipos_publicar(v); raise exception 'FALLO E2: publicó con datos derivados incompletos';
  exception when others then if sqlerrm not like 'PU_EQUIPOS_DERIVED_INCOMPLETE%' then raise; end if; end;
  if coalesce(public.posicion_uptime_equipos_lote_publicado()::text, '') <> current_setting('pu.base_lote') then raise exception 'FALLO E2: cambió la versión publicada'; end if;
  -- Verificación con datos incompletos: el trabajo queda en error con código; luego se reanuda
  r := public.posicion_uptime_equipos_derivados_finalizar(v);
  if (r ->> 'ok')::boolean or r ->> 'codigo' <> 'DERIVADOS_INCOMPLETOS' then raise exception 'FALLO E2: verificación incompleta no detectada %', r; end if;
  r := public.posicion_uptime_equipos_derivados_avance(v);
  if r -> 'trabajo' ->> 'estado' <> 'error' or r -> 'trabajo' ->> 'error_codigo' <> 'DERIVADOS_INCOMPLETOS' then raise exception 'FALLO E2: trabajo sin estado de error %', r; end if;
  r := public.posicion_uptime_equipos_derivados_iniciar(v);
  if r ->> 'estado' <> 'procesando' or (r ->> 'intentos')::integer < 1 then raise exception 'FALLO E2: la reanudación no registró el intento %', r; end if;
  n := public.posicion_uptime_equipos_derivados_agregar(v, 'unidades', pg_temp.tramo(pg_temp.der_u(), half + 1, {{NU}}));
  r := public.posicion_uptime_equipos_derivados_finalizar(v);
  if not (r ->> 'ok')::boolean or (r ->> 'total_resultados')::integer <> {{TOTAL}} then raise exception 'FALLO E2: verificación final %', r; end if;
  r := public.posicion_uptime_equipos_derivados_avance(v);
  if r -> 'trabajo' ->> 'estado' <> 'completado' or (r -> 'trabajo' ->> 'finalizado_en') is null or not (r ->> 'listos')::boolean then raise exception 'FALLO E2: trabajo no completado %', r; end if;
  begin perform public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', pg_temp.tramo(pg_temp.der_t(), 1, 1));
        raise exception 'FALLO E2: aceptó cambios tras la verificación'; exception when others then if sqlerrm not like 'PU_EQUIPOS_DERIVED_LOCKED%' then raise; end if; end;
  perform public.posicion_uptime_equipos_publicar(v);
  if public.posicion_uptime_equipos_lote_publicado() <> v then raise exception 'FALLO E2: no se publicó'; end if;
  raise notice 'OK E2: validación de datos derivados, envío idempotente, reanudación con registro de intentos, verificación y publicación atómica';

  -- Resultados: todas las páginas (de 7) de cada consulta contra el resultado del navegador
  for c in select e from jsonb_array_elements(pg_temp.casos()) e loop
    got := '[]'; pg := 1;
    loop
      res := public.posicion_uptime_equipos_buscar(c ->> 'q', c ->> 'o', (c ->> 'd')::integer, pg, 7);
      if not (res ->> 'servidor')::boolean or (res ->> 'total_general')::integer <> {{TOTAL}} or (res ->> 'total')::integer <> jsonb_array_length(c -> 'p') then
        raise exception 'FALLO E2: consulta «%» % %: total % (esperado %)', c ->> 'q', c ->> 'o', c ->> 'd', res ->> 'total', jsonb_array_length(c -> 'p'); end if;
      select got || coalesce(jsonb_agg(jsonb_build_array((x.e -> 't' ->> 'fila')::integer, (x.e -> 'u' ->> 'fila')::integer) order by o), '[]'),
             bool_and((x.e ->> 'n')::integer = (pg - 1) * 7 + o)
        into got, ok from jsonb_array_elements(res -> 'registros') with ordinality x(e, o);
      if ok is false then raise exception 'FALLO E2: numeración de resultados incorrecta en «%» página %', c ->> 'q', pg; end if;
      exit when jsonb_array_length(res -> 'registros') < 7 or jsonb_array_length(got) >= jsonb_array_length(c -> 'p');
      pg := pg + 1;
    end loop;
    if got <> c -> 'p' then raise exception 'FALLO E2: resultados distintos al navegador en «%» % %: % vs %', c ->> 'q', c ->> 'o', c ->> 'd', got, c -> 'p'; end if;
    k := k + 1;
  end loop;
  -- Una página contiene todos los campos originales del Excel
  res := public.posicion_uptime_equipos_buscar('', 't.serie', 1, 1, 1);
  if (res -> 'registros' -> 0 -> 't') - 'fila' <> (pg_temp.base_t() -> (((res -> 'registros' -> 0 -> 't' ->> 'fila')::integer) - 1)) - 'n' then
    raise exception 'FALLO E2: los campos del equipo no coinciden con el Excel %', res; end if;
  begin perform public.posicion_uptime_equipos_buscar(repeat('x', 201), 'u.cliente', 1, 1, 20); raise exception 'FALLO E2: aceptó un texto de más de 200 caracteres';
  exception when others then if sqlerrm not like 'PU_EQUIPOS_INVALID_QUERY%' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_buscar('', 'u.otro', 1, 1, 20); raise exception 'FALLO E2: aceptó un orden inexistente';
  exception when others then if sqlerrm not like 'PU_EQUIPOS_INVALID_QUERY%' then raise; end if; end;
  raise notice 'OK E2: % consultas (8 órdenes × 2 direcciones × textos, todas las páginas) idénticas al navegador, con todos los campos originales', k;
end $$;

-- ── E3. Datos derivados inconsistentes: se detectan y no se publican ───────
do $$
declare v uuid; r jsonb; pub uuid := public.posicion_uptime_equipos_lote_publicado(); u jsonb;
begin
  v := public.posicion_uptime_equipos_iniciar('inconsistente_t.xlsx', {{NT}}, 'inconsistente_u.xlsx', {{NU}});
  perform public.posicion_uptime_equipos_agregar(v, 'tecnico', pg_temp.base_t());
  perform public.posicion_uptime_equipos_agregar(v, 'unidades', pg_temp.base_u());
  perform public.posicion_uptime_equipos_derivados_iniciar(v);
  perform public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', pg_temp.der_t());
  -- Una unidad relacionada pierde uno de sus equipos (relación no simétrica)
  select jsonb_agg(case when x.o = (select min(y.o2) from jsonb_array_elements(pg_temp.der_u()) with ordinality y(e2, o2) where jsonb_array_length(y.e2 -> 'rel') > 0)
                        then jsonb_set(x.e, '{rel}', (x.e -> 'rel') - 0) else x.e end order by x.o)
    into u from jsonb_array_elements(pg_temp.der_u()) with ordinality x(e, o);
  perform public.posicion_uptime_equipos_derivados_agregar(v, 'unidades', u);
  r := public.posicion_uptime_equipos_derivados_finalizar(v);
  if (r ->> 'ok')::boolean or r ->> 'codigo' <> 'RELACIONES_INCONSISTENTES' then raise exception 'FALLO E3: inconsistencia no detectada %', r; end if;
  begin perform public.posicion_uptime_equipos_publicar(v); raise exception 'FALLO E3: publicó datos inconsistentes';
  exception when others then if sqlerrm not like 'PU_EQUIPOS_DERIVED_INCOMPLETE%' then raise; end if; end;
  if public.posicion_uptime_equipos_lote_publicado() <> pub then raise exception 'FALLO E3: cambió la versión publicada'; end if;
  perform public.posicion_uptime_equipos_derivados_error(v, 'ENVIO_INTERRUMPIDO');
  r := public.posicion_uptime_equipos_derivados_avance(v);
  if r -> 'trabajo' ->> 'error_codigo' <> 'ENVIO_INTERRUMPIDO' then raise exception 'FALLO E3: código de error no registrado %', r; end if;
  begin perform public.posicion_uptime_equipos_derivados_error(v, 'texto con datos: cliente'); raise exception 'FALLO E3: aceptó un código de error libre';
  exception when others then if sqlerrm not like 'PU_EQUIPOS_INVALID_DERIVED%' then raise; end if; end;
  if not public.posicion_uptime_equipos_descartar(v) then raise exception 'FALLO E3: no se descartó'; end if;
  raise notice 'OK E3: relaciones no simétricas detectadas, sin publicar, versión anterior conservada, códigos de error controlados';
end $$;
reset role;
do $$ begin
  if exists (select 1 from public.posicion_uptime_trabajos t where not exists (select 1 from public.posicion_uptime_equipos_lotes l where l.id = t.lote_id)) then
    raise exception 'FALLO E3: quedaron trabajos de lotes eliminados'; end if;
  raise notice 'OK E3: los trabajos de un lote descartado se eliminan con él';
end $$;

-- ── E4. Permisos por rol ────────────────────────────────────────────────────
select pg_temp.como(current_setting('pu.u')::uuid);
set local role authenticated;
do $$
declare r jsonb; v uuid := public.posicion_uptime_equipos_lote_publicado();
begin
  r := public.posicion_uptime_equipos_buscar('', 'u.cliente', 1, 1, 20);
  if (r ->> 'total')::integer <> {{TOTAL}} then raise exception 'FALLO E4: el usuario no consulta %', r; end if;
  begin perform public.posicion_uptime_equipos_derivados_iniciar(v); raise exception 'FALLO E4: el usuario preparó datos derivados';
  exception when others then if sqlerrm not like 'PU_NOT_AUTHORIZED%' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_derivados_avance(v); raise exception 'FALLO E4: el usuario consultó el avance';
  exception when others then if sqlerrm not like 'PU_NOT_AUTHORIZED%' then raise; end if; end;
  begin perform 1 from public.posicion_uptime_equipos_der_tecnico limit 1; raise exception 'FALLO E4: el usuario leyó la tabla derivada';
  exception when insufficient_privilege then null; end;
  begin perform 1 from public.posicion_uptime_trabajos limit 1; raise exception 'FALLO E4: el usuario leyó los trabajos';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
select pg_temp.como(current_setting('pu.off')::uuid);
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_equipos_buscar('', 'u.cliente', 1, 1, 20); raise exception 'FALLO E4: una cuenta inactiva consultó';
  exception when others then if sqlerrm not like 'PU_NOT_AUTHORIZED%' then raise; end if; end;
end $$;
reset role;
set local role anon;
do $$ begin
  begin perform public.posicion_uptime_equipos_buscar('', 'u.cliente', 1, 1, 20); raise exception 'FALLO E4: anon consultó';
  exception when insufficient_privilege then null; end;
  raise notice 'OK E4: user consulta pero no prepara ni lee tablas; cuenta inactiva y anon sin acceso';
end $$;
reset role;

-- ── E5. Modo compatible: versión publicada sin datos derivados ─────────────
select pg_temp.como(current_setting('pu.a')::uuid);
set local role authenticated;
do $$
declare v uuid; r jsonb;
begin
  v := public.posicion_uptime_equipos_iniciar('sin_derivados_t.xlsx', {{NT}}, 'sin_derivados_u.xlsx', {{NU}});
  perform public.posicion_uptime_equipos_agregar(v, 'tecnico', pg_temp.base_t());
  perform public.posicion_uptime_equipos_agregar(v, 'unidades', pg_temp.base_u());
  perform public.posicion_uptime_equipos_publicar(v);
  r := public.posicion_uptime_equipos_buscar('', 'u.cliente', 1, 1, 20);
  if r <> '{"publicado": true, "servidor": false}'::jsonb then raise exception 'FALLO E5: %', r; end if;
  if (select count(*) from public.posicion_uptime_equipos_tecnico t where t.lote_id = v) <> {{NT}} then raise exception 'FALLO E5: lectura del modo compatible'; end if;
  -- Preparación posterior de la versión publicada (no la cambia)
  perform public.posicion_uptime_equipos_derivados_iniciar(v);
  perform public.posicion_uptime_equipos_derivados_agregar(v, 'tecnico', pg_temp.der_t());
  perform public.posicion_uptime_equipos_derivados_agregar(v, 'unidades', pg_temp.der_u());
  r := public.posicion_uptime_equipos_derivados_finalizar(v);
  if not (r ->> 'ok')::boolean or public.posicion_uptime_equipos_lote_publicado() <> v then raise exception 'FALLO E5: preparación posterior %', r; end if;
  r := public.posicion_uptime_equipos_buscar('', 'u.cliente', 1, 1, 20);
  if not (r ->> 'servidor')::boolean or (r ->> 'total')::integer <> {{TOTAL}} then raise exception 'FALLO E5: tras preparar %', r; end if;
  raise notice 'OK E5: versión sin datos derivados en modo compatible; preparación posterior sin cambiar la versión publicada';
  perform set_config('pu.v5', v::text, true);
  perform public.posicion_uptime_equipos_eliminar();
end $$;
reset role;
do $$ begin
  if exists (select 1 from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = current_setting('pu.v5')::uuid)
     or exists (select 1 from public.posicion_uptime_equipos_der_unidades d where d.lote_id = current_setting('pu.v5')::uuid)
     or exists (select 1 from public.posicion_uptime_trabajos t where t.lote_id = current_setting('pu.v5')::uuid) then
    raise exception 'FALLO E6: quedaron datos derivados o trabajos tras eliminar'; end if;
  raise notice 'OK E6: eliminar la versión elimina sus datos derivados y trabajos';
  if (select count(*) from public.posicion_uptime_imei_records)::text || '/' || (select count(*) from public.posicion_uptime_renovaciones_lotes)::text || '/' ||
     (select count(*) from public.posicion_uptime_accesorios_lotes)::text <> current_setting('pu.otros') then
    raise exception 'FALLO E7: cambiaron otros módulos'; end if;
  raise notice 'OK E7: catálogos IMEI, renovaciones y accesorios sin cambios';
end $$;

rollback;
