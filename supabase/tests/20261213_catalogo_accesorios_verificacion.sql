-- ════════════════════════════════════════════════════════════════════════════
-- Verificación de Identificar accesorios instalados (migración 20261213_catalogo_accesorios.sql)
-- Para ejecutar en Supabase → SQL Editor DESPUÉS de aplicar la migración.
--
-- · Todo corre en una transacción que termina en ROLLBACK: no deja usuarios, lotes ni cambios.
--   Si ya hay una versión publicada, las pruebas la reemplazan y la eliminan DENTRO de la
--   transacción; el ROLLBACK la restaura.
-- · Crea, dentro de la transacción, cuentas de prueba (admin, user, inactiva y un segundo admin).
-- · Cada comprobación emite NOTICE «OK …»; cualquier fallo aborta con «FALLO …». Si el script
--   termina sin un error en rojo, todas las comprobaciones pasaron.
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── A0. Preparación ─────────────────────────────────────────────────────────
reset role;
-- Registro de prueba: 17 textos.
create function pg_temp.ac(p_n integer, p_c text[]) returns jsonb language sql immutable as $$
  select jsonb_build_object('n', p_n, 'c', to_jsonb(p_c));
$$;
create function pg_temp.enc() returns jsonb language sql immutable as $$
  select jsonb_build_array('id_cliente','nombre_cliente','unidad_econÓmico','id_asset','position_enabled',
    'buzzer_sensor_main_device','buzzer_sensor_core','voice_kit_addon','paro_de_motor_sensor_main_device',
    'paro_de_motor_sensor_core','asistencia_sensor_main_device','asistencia_sensor_core','pánico_sensor_main_device',
    'pánico_sensor_core','antitamper_sensor_main_device','antitamper_sensor_core','satelital_addon');
$$;
-- Base sintética: 8 registros con económicos repetidos por cliente y valores reales del archivo.
create function pg_temp.base() returns jsonb language sql immutable as $$
  select jsonb_build_array(
    pg_temp.ac(1, array['308','CARGA FICTICIA (QUERÉTARO)','TR-501','744429','true','NOT FOUND SENSOR','NOT FOUND SENSOR','status: 1, Instalado','S1, status:1, Instalado','NOT FOUND SENSOR','E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:1, Instalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']),
    pg_temp.ac(2, array['64','MOLAR PRUEBA','TR-501','7685','true','NOT FOUND SENSOR','NOT FOUND SENSOR','status: 0, No instalado','S1, status:0, No aplica','NOT FOUND SENSOR','E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:0, Desinstalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','status: 1, Instalado']),
    pg_temp.ac(3, array['64','MOLAR PRUEBA','TR-501','7029','false','NOT FOUND SENSOR','NOT FOUND SENSOR','status: 1, Instalado','S1, status:0, Instalado','NOT FOUND SENSOR','E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:0, No Instalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']),
    pg_temp.ac(4, array['64','MOLAR PRUEBA','00123','7030','','NOT FOUND SENSOR','NOT FOUND SENSOR','status: 1, Instalado',', status:1, No instalado','NOT FOUND SENSOR','','NOT FOUND SENSOR','E2, status:1, Instalado','E9, status:1, Raro','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']),
    pg_temp.ac(5, array['900','TRANSPORTES ÁGUILA','A-1','5001','true','S2, status:1, No instalado','NOT FOUND SENSOR','status: 1, Instalado','S1, status:1, Instalado','NOT FOUND SENSOR','E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:1, Instalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']),
    pg_temp.ac(6, array['900','TRANSPORTES ÁGUILA','A-2','5002','false','S2, status:1, Instalado','NOT FOUND SENSOR','status: 1, Instalado','S1, status:1, Instalado','NOT FOUND SENSOR','E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:1, Instalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']),
    pg_temp.ac(7, array['901','100% LOGÍSTICA_SUR','B_7','5003','true','NOT FOUND SENSOR','NOT FOUND SENSOR','status: 1, Instalado','S1, status:1, Instalado','NOT FOUND SENSOR','E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:1, Instalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']),
    pg_temp.ac(8, array['64','MOLAR PRUEBA','TR-501','7031','true','NOT FOUND SENSOR','NOT FOUND SENSOR','status: 1, Instalado','S1, status:1, Instalado','NOT FOUND SENSOR','E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:1, Instalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']));
$$;
grant execute on function pg_temp.ac(integer, text[]) to authenticated;
grant execute on function pg_temp.enc() to authenticated;
grant execute on function pg_temp.base() to authenticated;
do $$
declare v_a uuid := gen_random_uuid(); v_a2 uuid := gen_random_uuid(); v_u uuid := gen_random_uuid(); v_off uuid := gen_random_uuid(); v_sa uuid;
begin
  select u.auth_user_id into v_sa from public.app_users u where u.role = 'superadmin' and u.auth_user_id is not null;
  if v_sa is null then raise exception 'FALLO A0: no hay SuperAdministrador vinculado'; end if;
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at) values
    ('00000000-0000-0000-0000-000000000000', v_a,   'authenticated','authenticated','prueba.acc.admin@tecnomotum.com',    '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_a2,  'authenticated','authenticated','prueba.acc.admin2@tecnomotum.com',   '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_u,   'authenticated','authenticated','prueba.acc.user@tecnomotum.com',     '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_off, 'authenticated','authenticated','prueba.acc.inactivo@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values
    ('prueba.acc.admin@tecnomotum.com', v_a, 'admin', true), ('prueba.acc.admin2@tecnomotum.com', v_a2, 'admin', true),
    ('prueba.acc.user@tecnomotum.com', v_u, 'user', true), ('prueba.acc.inactivo@tecnomotum.com', v_off, 'admin', false);
  perform set_config('pu.a', v_a::text, true); perform set_config('pu.a2', v_a2::text, true);
  perform set_config('pu.u', v_u::text, true); perform set_config('pu.off', v_off::text, true); perform set_config('pu.sa', v_sa::text, true);
  perform set_config('pu.base_lote', coalesce(public.posicion_uptime_accesorios_lote_publicado()::text, ''), true);
  perform set_config('pu.base_n', (select count(*) from public.posicion_uptime_accesorios_registros r
                                     where r.lote_id = public.posicion_uptime_accesorios_lote_publicado())::text, true);
  perform set_config('pu.otros', (select count(*) from public.posicion_uptime_imei_records)::text || '/' ||
                                 (select count(*) from public.posicion_uptime_equipos_lotes)::text || '/' ||
                                 (select count(*) from public.posicion_uptime_renovaciones_lotes)::text, true);
  raise notice 'OK A0: cuentas de prueba creadas (se revierten al final)';
end $$;

-- ── A1. Estructura, RLS y permisos ──────────────────────────────────────────
do $$
declare f text; t text;
begin
  foreach t in array array['public.posicion_uptime_accesorios_lotes', 'public.posicion_uptime_accesorios_registros'] loop
    if not (select c.relrowsecurity from pg_class c where c.oid = t::regclass) then raise exception 'FALLO A1: RLS no habilitado en %', t; end if;
    if (select count(*) from pg_policies p where p.schemaname || '.' || p.tablename = t) <> 0 then raise exception 'FALLO A1: hay políticas en %', t; end if;
    if has_table_privilege('anon', t, 'select') or has_table_privilege('authenticated', t, 'select') or has_table_privilege('authenticated', t, 'insert')
       or has_table_privilege('authenticated', t, 'update') or has_table_privilege('authenticated', t, 'delete') or has_table_privilege('authenticated', t, 'truncate') then
      raise exception 'FALLO A1: acceso directo permitido en %', t; end if;
  end loop;
  foreach f in array array[
    'public.posicion_uptime_accesorios_info()',
    'public.posicion_uptime_accesorios_buscar(text,text,text,text,text,text,integer,integer)',
    'public.posicion_uptime_accesorios_exportar(text,text,text,text,text,text,integer,integer)',
    'public.posicion_uptime_accesorios_iniciar(text,integer,jsonb,text)', 'public.posicion_uptime_accesorios_agregar(uuid,jsonb)',
    'public.posicion_uptime_accesorios_avance(uuid)', 'public.posicion_uptime_accesorios_publicar(uuid)',
    'public.posicion_uptime_accesorios_descartar(uuid)', 'public.posicion_uptime_accesorios_eliminar()'] loop
    if has_function_privilege('anon', f, 'execute') then raise exception 'FALLO A1: anon puede ejecutar %', f; end if;
    if not has_function_privilege('authenticated', f, 'execute') then raise exception 'FALLO A1: authenticated no puede ejecutar %', f; end if;
    if not (select p.prosecdef and p.proconfig @> array['search_path=""'] from pg_proc p where p.oid = f::regprocedure) then
      raise exception 'FALLO A1: % no es SECURITY DEFINER con search_path vacío', f; end if;
  end loop;
  foreach f in array array['public.posicion_uptime_accesorios_norm(text)', 'public.posicion_uptime_accesorios_clasificar(text)',
    'public.posicion_uptime_accesorios_lote_publicado()', 'public.posicion_uptime_accesorios_filtrar(uuid,text,text,text,text,text,text,integer)',
    'public.posicion_uptime_accesorios_mapa(uuid)', 'public.posicion_uptime_accesorios_clases(jsonb,jsonb)'] loop
    if has_function_privilege('anon', f, 'execute') or has_function_privilege('authenticated', f, 'execute') then
      raise exception 'FALLO A1: la función auxiliar % es ejecutable por clientes', f; end if;
    if not (select p.proconfig @> array['search_path=""'] from pg_proc p where p.oid = f::regprocedure) then raise exception 'FALLO A1: % sin search_path vacío', f; end if;
  end loop;
  if (select count(*) from pg_indexes where tablename = 'posicion_uptime_accesorios_registros' and indexdef like '%gin_trgm_ops%') <> 1 then
    raise exception 'FALLO A1: debe haber un solo índice trigram'; end if;
  raise notice 'OK A1: RLS sin políticas ni acceso directo, 9 RPC SECURITY DEFINER con search_path vacío solo para authenticated, auxiliares sin EXECUTE, un índice trigram';
end $$;

-- ── A2. Clasificación provisional centralizada ──────────────────────────────
do $$
declare r record; n int := 0;
begin
  for r in select * from (values
      ('NOT FOUND SENSOR', 'sin_informacion', 'sin_identificar'), ('NOT FOUND ADDON', 'sin_informacion', 'sin_identificar'),
      ('E2, status:1, Instalado', 'aplica', 'instalado'), ('S1, status:0, Instalado', 'aplica', 'instalado'),
      ('E2, status:1, No instalado', 'aplica', 'no_instalado'), ('E2, status:0, No Instalado', 'aplica', 'no_instalado'),
      (', status:1, No instalado', 'aplica', 'no_instalado'), ('status: 0, Desinstalado', 'aplica', 'desinstalado'),
      ('S1, status:0, No aplica', 'no_aplica', 'no_aplica'), ('', 'sin_informacion', 'por_clasificar'),
      ('E9, status:1, Raro', 'sin_informacion', 'por_clasificar')) t(v, a, i) loop
    if (select (c.aplicabilidad, c.instalacion) from public.posicion_uptime_accesorios_clasificar(r.v) c) is distinct from (r.a, r.i) then
      raise exception 'FALLO A2: «%» se clasificó distinto', r.v; end if;
    n := n + 1;
  end loop;
  raise notice 'OK A2: % valores clasificados según las reglas provisionales (status y códigos no se interpretan)', n;
end $$;

-- ── A3. anon, inactivo y user ───────────────────────────────────────────────
select set_config('request.jwt.claims', '{"role":"anon"}', true);
set local role anon;
do $$ begin
  begin perform public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 20); raise exception 'FALLO A3: anon consultó';
  exception when insufficient_privilege then null; end;
  begin perform 1 from public.posicion_uptime_accesorios_registros limit 1; raise exception 'FALLO A3: anon leyó la tabla';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.off'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 20); raise exception 'FALLO A3: inactivo consultó';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_accesorios_exportar('', 'todos', 'todos', 'todos', 'todos', 'todos', 0, 100); raise exception 'FALLO A3: inactivo exportó';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_accesorios_iniciar('x.xlsx', 1, pg_temp.enc(), null); raise exception 'FALLO A3: inactivo (rol admin) inició una carga';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.u'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  perform public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 20);
  begin perform public.posicion_uptime_accesorios_iniciar('x.xlsx', 1, pg_temp.enc(), null); raise exception 'FALLO A3: user inició una carga';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_accesorios_eliminar(); raise exception 'FALLO A3: user eliminó';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_accesorios_avance(null); raise exception 'FALLO A3: user consultó el avance';
  exception when insufficient_privilege then null; end;
  begin perform 1 from public.posicion_uptime_accesorios_registros limit 1; raise exception 'FALLO A3: user leyó la tabla';
  exception when insufficient_privilege then null; end;
  raise notice 'OK A3: anon e inactivo sin acceso; user consulta pero no carga, no elimina, no ve avances ni lee tablas';
end $$;
reset role;

-- ── A4. Carga idempotente, avance, huecos y publicación ─────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.a'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare v uuid; n int; a record; m record; r jsonb;
begin
  v := public.posicion_uptime_accesorios_iniciar('Reporte de dispositivos por unidad.xlsx', 8, pg_temp.enc(), repeat('ab', 32));
  perform set_config('pu.lote', v::text, true);
  n := public.posicion_uptime_accesorios_agregar(v, (select jsonb_agg(x) from jsonb_array_elements(pg_temp.base()) x where (x ->> 'n')::int <= 3));
  if n <> 3 then raise exception 'FALLO A4: bloque 1 insertó %', n; end if;
  n := public.posicion_uptime_accesorios_agregar(v, (select jsonb_agg(x) from jsonb_array_elements(pg_temp.base()) x where (x ->> 'n')::int <= 3));
  if n <> 0 then raise exception 'FALLO A4: el reenvío insertó %', n; end if;
  begin perform public.posicion_uptime_accesorios_agregar(v, jsonb_build_array(pg_temp.ac(2, array['64','OTRO','','','','','','','','','','','','','','',''])));
        raise exception 'FALLO A4: se aceptó contenido distinto';
  exception when invalid_parameter_value then if sqlerrm <> 'PU_ACCESORIOS_ROW_MISMATCH' then raise; end if; end;
  perform public.posicion_uptime_accesorios_agregar(v, (select jsonb_agg(x) from jsonb_array_elements(pg_temp.base()) x where (x ->> 'n')::int between 5 and 8));
  select * into a from public.posicion_uptime_accesorios_avance(null);
  if a.cargados <> 7 or a.primera_pendiente <> 4 or a.completo then raise exception 'FALLO A4: avance con hueco %', row_to_json(a); end if;
  begin perform public.posicion_uptime_accesorios_publicar(v); raise exception 'FALLO A4: se publicó con una fila faltante';
  exception when invalid_parameter_value then null; end;
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if current_setting('pu.base_lote') <> '' and (r ->> 'total')::int <> current_setting('pu.base_n')::int then raise exception 'FALLO A4: cambió la versión vigente'; end if;
  if current_setting('pu.base_lote') = '' and (r ->> 'publicado')::boolean then raise exception 'FALLO A4: se publicó un lote incompleto'; end if;
  perform public.posicion_uptime_accesorios_agregar(v, (select jsonb_agg(x) from jsonb_array_elements(pg_temp.base()) x where (x ->> 'n')::int between 4 and 5));
  select * into a from public.posicion_uptime_accesorios_avance(v);
  if not a.completo or a.cargados <> 8 then raise exception 'FALLO A4: avance al completar %', row_to_json(a); end if;
  select * into m from public.posicion_uptime_accesorios_publicar(v);
  if m.registros <> 8 or m.clientes <> 4 or m.pos_habilitada <> 5 or m.pos_deshabilitada <> 2 or m.publicado_por <> 'prueba.acc.admin@tecnomotum.com' then
    raise exception 'FALLO A4: metadatos %', row_to_json(m); end if;
  raise notice 'OK A4: carga idempotente (reenvío sin duplicar, contenido distinto rechazado), hueco detectado, publicación rechazada incompleta y completa con metadatos (8 registros, 4 clientes, 5/2 posición)';
end $$;
reset role;

-- ── A5. Búsqueda, filtros, paginación, valores originales y repetidos (user) ─
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.u'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare r jsonb; f text;
begin
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 8 or (r ->> 'clientes')::int <> 4 or (r ->> 'pos_habilitada')::int <> 5 or (r ->> 'pos_deshabilitada')::int <> 2 or (r ->> 'pos_sin_dato')::int <> 1 then
    raise exception 'FALLO A5: indicadores %', r - 'registros'; end if;
  -- Económico repetido por cliente: MOLAR PRUEBA TR-501 aparece 3 veces y se conservan las 3.
  r := public.posicion_uptime_accesorios_buscar('tr-501', 'economico', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 4 or (select count(*) from jsonb_array_elements(r -> 'registros') x where x -> 'campos' ->> 0 = '64') <> 3 then
    raise exception 'FALLO A5: económicos repetidos no conservados'; end if;
  -- Valores originales intactos y clasificación por accesorio.
  r := public.posicion_uptime_accesorios_buscar('7030', 'asset', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'campos' ->> 2 <> '00123' or r -> 'registros' -> 0 -> 'campos' ->> 13 <> 'E9, status:1, Raro'
     or r -> 'registros' -> 0 -> 'clases' -> 8 <> '["sin_informacion","por_clasificar"]'::jsonb or r -> 'registros' -> 0 -> 'clases' -> 3 <> '["aplica","no_instalado"]'::jsonb
     or jsonb_array_length(r -> 'registros' -> 0 -> 'clases') <> 12 or r -> 'registros' -> 0 -> 'coincide' <> '[3]'::jsonb then
    raise exception 'FALLO A5: valores originales o clasificación %', r -> 'registros' -> 0; end if;
  r := public.posicion_uptime_accesorios_buscar('queretaro', 'cliente', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO A5: cliente sin acentos'; end if;
  r := public.posicion_uptime_accesorios_buscar('  Águila ', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 2 then raise exception 'FALLO A5: búsqueda general con espacios exteriores y acentos'; end if;
  r := public.posicion_uptime_accesorios_buscar('64', 'id_cliente', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 4 then raise exception 'FALLO A5: ID cliente'; end if;
  r := public.posicion_uptime_accesorios_buscar('500', 'asset', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 3 then raise exception 'FALLO A5: ID Asset parcial'; end if;
  r := public.posicion_uptime_accesorios_buscar('64', 'economico', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 0 then raise exception 'FALLO A5: el campo elegido no restringe la búsqueda'; end if;
  r := public.posicion_uptime_accesorios_buscar('100%', 'cliente', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO A5: «%%» literal'; end if;
  r := public.posicion_uptime_accesorios_buscar('m_l', 'cliente', 'todos', 'todos', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 0 then raise exception 'FALLO A5: «_» actuó como comodín'; end if;
  -- Accesorio y estado.
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'paro_md', 'no_aplica', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 ->> 'fila' <> '2' then raise exception 'FALLO A5: Paro de motor MD = No aplica'; end if;
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'panico_md', 'desinstalado', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO A5: Pánico MD = Desinstalado'; end if;
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'panico_md', 'no_instalado', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 ->> 'fila' <> '3' then raise exception 'FALLO A5: «No Instalado» con mayúscula'; end if;
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'buzzer_md', 'instalado', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 ->> 'fila' <> '6' then raise exception 'FALLO A5: Buzzer MD instalado'; end if;
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'satelital', 'instalado', 'aplica', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO A5: Satelital instalado'; end if;
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'sin_identificar', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 8 then raise exception 'FALLO A5: sin identificar / por clasificar (cualquier accesorio)'; end if;
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'asistencia_md', 'sin_identificar', 'todos', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 ->> 'fila' <> '4' then raise exception 'FALLO A5: vacío = por clasificar'; end if;
  r := public.posicion_uptime_accesorios_buscar('molar', 'cliente', 'todos', 'todos', 'todos', 'deshabilitada', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO A5: filtro de posición combinado'; end if;
  -- Paginación.
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 2, 3);
  select string_agg(x ->> 'fila', ',' order by o) into f from jsonb_array_elements(r -> 'registros') with ordinality t(x, o);
  if f <> '4,5,6' then raise exception 'FALLO A5: paginación %', f; end if;
  begin perform public.posicion_uptime_accesorios_buscar('', 'otro', 'todos', 'todos', 'todos', 'todos', 1, 20); raise exception 'FALLO A5: campo inválido aceptado';
  exception when invalid_parameter_value then null; end;
  begin perform public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 101); raise exception 'FALLO A5: 101 por página aceptado';
  exception when invalid_parameter_value then null; end;
  raise notice 'OK A5: indicadores, económicos repetidos conservados, valores originales, búsqueda por cliente/ID/económico/asset, accesorio y estado, posición, comodines literales y paginación';
end $$;

-- ── A6. Exportación por bloques con los mismos filtros ──────────────────────
do $$
declare r jsonb; d int := 0; tot int := 0; filas text := ''; vueltas int := 0;
begin
  loop
    r := public.posicion_uptime_accesorios_exportar('molar', 'cliente', 'todos', 'todos', 'todos', 'todos', d, 2);
    exit when jsonb_array_length(r -> 'registros') = 0;
    tot := tot + jsonb_array_length(r -> 'registros'); d := (r ->> 'ultima_fila')::int; vueltas := vueltas + 1;
    filas := filas || (select string_agg(x ->> 'fila', ',' order by (x ->> 'fila')::int) from jsonb_array_elements(r -> 'registros') x) || ';';
  end loop;
  if tot <> 4 or filas <> '2,3;4,8;' or vueltas <> 2 then raise exception 'FALLO A6: exportación por bloques % / %', tot, filas; end if;
  r := public.posicion_uptime_accesorios_exportar('', 'todos', 'panico_core', 'no_instalado', 'todos', 'todos', 0, 5000);
  if jsonb_array_length(r -> 'registros') <> (public.posicion_uptime_accesorios_buscar('', 'todos', 'panico_core', 'no_instalado', 'todos', 'todos', 1, 1) ->> 'total')::int
     or jsonb_array_length(r -> 'registros' -> 0 -> 'clases') <> 12 or jsonb_array_length(r -> 'registros' -> 0 -> 'campos') <> 17 then
    raise exception 'FALLO A6: la exportación no coincide con la búsqueda'; end if;
  begin perform public.posicion_uptime_accesorios_exportar('', 'todos', 'todos', 'todos', 'todos', 'todos', 0, 5001); raise exception 'FALLO A6: bloque de 5001 aceptado';
  exception when invalid_parameter_value then null; end;
  raise notice 'OK A6: exportación por bloques en orden de fila, sin saltos ni repetidos, con los mismos filtros que la búsqueda (17 campos originales y 12 clasificaciones)';
end $$;
reset role;

-- ── A7. Aislamiento de cargas, reemplazo atómico y eliminación ──────────────
do $$
declare v uuid; v2 uuid; m record; r jsonb;
begin
  perform set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.a2'), 'role', 'authenticated')::text, true);
  set local role authenticated;
  v2 := public.posicion_uptime_accesorios_iniciar('ajeno.xlsx', 2, pg_temp.enc(), null);
  reset role;
  perform set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.a'), 'role', 'authenticated')::text, true);
  set local role authenticated;
  begin perform public.posicion_uptime_accesorios_agregar(v2, jsonb_build_array(pg_temp.ac(1, array['1','X','','','','','','','','','','','','','','',''])));
        raise exception 'FALLO A7: un admin escribió en un lote ajeno';
  exception when no_data_found then null; end;
  if (select count(*) from public.posicion_uptime_accesorios_avance(v2)) <> 0 then raise exception 'FALLO A7: un admin ve el avance de un lote ajeno'; end if;
  -- Reemplazo: nueva versión de 2,500 registros en bloques; la anterior sigue hasta publicar.
  v := public.posicion_uptime_accesorios_iniciar('nueva.xlsx', 2500, pg_temp.enc(), null);
  perform public.posicion_uptime_accesorios_agregar(v, (select jsonb_agg(pg_temp.ac(i, array[(i % 30)::text, 'CLIENTE ' || (i % 30), 'E-' || (i % 400), (10000 + i)::text,
            case when i % 9 = 0 then 'false' else 'true' end,'NOT FOUND SENSOR','NOT FOUND SENSOR','status: 1, Instalado','S1, status:1, Instalado','NOT FOUND SENSOR',
            'E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:1, Instalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']))
            from generate_series(1, 2000) i));
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 1);
  if (r ->> 'total')::int <> 8 then raise exception 'FALLO A7: la versión anterior cambió antes de publicar'; end if;
  perform public.posicion_uptime_accesorios_agregar(v, (select jsonb_agg(pg_temp.ac(i, array[(i % 30)::text, 'CLIENTE ' || (i % 30), 'E-' || (i % 400), (10000 + i)::text,
            'true','NOT FOUND SENSOR','NOT FOUND SENSOR','status: 1, Instalado','S1, status:1, Instalado','NOT FOUND SENSOR',
            'E4, status:1, Instalado','NOT FOUND SENSOR','E2, status:1, Instalado','E2, status:1, No instalado','E3, status:1, Instalado','NOT FOUND SENSOR','NOT FOUND ADDON']))
            from generate_series(2001, 2500) i));
  select * into m from public.posicion_uptime_accesorios_publicar(v);
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 1);
  if (r ->> 'total')::int <> 2500 or m.clientes <> 30 then raise exception 'FALLO A7: reemplazo incompleto'; end if;
  r := public.posicion_uptime_accesorios_buscar('molar', 'cliente', 'todos', 'todos', 'todos', 'todos', 1, 1);
  if (r ->> 'total')::int <> 0 then raise exception 'FALLO A7: quedaron registros de la versión anterior'; end if;
  if public.posicion_uptime_accesorios_eliminar() <> 2500 then raise exception 'FALLO A7: eliminar'; end if;
  r := public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 1);
  if (r ->> 'publicado')::boolean then raise exception 'FALLO A7: la versión sigue publicada'; end if;
  reset role;
  raise notice 'OK A7: cargas aisladas por administrador, versión anterior disponible hasta publicar, reemplazo atómico (2,500 registros) y eliminación';
end $$;
reset role;

-- ── A8. Otros módulos sin cambios ───────────────────────────────────────────
do $$ begin
  if (select count(*) from public.posicion_uptime_imei_records)::text || '/' || (select count(*) from public.posicion_uptime_equipos_lotes)::text || '/' ||
     (select count(*) from public.posicion_uptime_renovaciones_lotes)::text <> current_setting('pu.otros') then
    raise exception 'FALLO A8: cambiaron IMEI, equipos o renovaciones'; end if;
  raise notice 'OK A8: catálogos IMEI, equipos y renovaciones sin cambios';
end $$;

rollback;
