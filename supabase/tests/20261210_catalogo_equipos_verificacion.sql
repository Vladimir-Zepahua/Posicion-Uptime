-- ════════════════════════════════════════════════════════════════════════════
-- Verificación del catálogo de equipos (migración 20261210_catalogo_equipos.sql)
-- Para ejecutar en Supabase → SQL Editor DESPUÉS de aplicar la migración.
--
-- · Todo corre en una transacción que termina en ROLLBACK: no deja usuarios, lotes ni
--   cambios. Si ya hay un lote publicado, las pruebas lo reemplazan y lo eliminan
--   DENTRO de la transacción; el ROLLBACK lo restaura.
-- · Crea, dentro de la transacción, tres cuentas de prueba en auth.users y
--   public.app_users (admin, user e inactiva) para probar los permisos por rol.
-- · Comprueba además que el catálogo IMEI anterior (PR #19) no cambia.
-- · Cada comprobación emite NOTICE «OK …»; cualquier fallo aborta con «FALLO …».
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── E0. Preparación (como postgres) ─────────────────────────────────────────
reset role;
do $$
declare
  v_admin uuid := gen_random_uuid(); v_user uuid := gen_random_uuid(); v_off uuid := gen_random_uuid();
  v_sa uuid;
begin
  select u.auth_user_id into v_sa from public.app_users u where u.role = 'superadmin' and u.auth_user_id is not null;
  if v_sa is null then raise exception 'FALLO E0: no hay SuperAdministrador vinculado'; end if;
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at) values
    ('00000000-0000-0000-0000-000000000000', v_admin, 'authenticated','authenticated','prueba.equipos.admin@tecnomotum.com',    '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_user,  'authenticated','authenticated','prueba.equipos.user@tecnomotum.com',     '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_off,   'authenticated','authenticated','prueba.equipos.inactivo@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values
    ('prueba.equipos.admin@tecnomotum.com',    v_admin, 'admin', true),
    ('prueba.equipos.user@tecnomotum.com',     v_user,  'user',  true),
    ('prueba.equipos.inactivo@tecnomotum.com', v_off,   'admin', false);
  perform set_config('pu.sa',    v_sa::text,    true);
  perform set_config('pu.admin', v_admin::text, true);
  perform set_config('pu.user',  v_user::text,  true);
  perform set_config('pu.off',   v_off::text,   true);
  perform set_config('pu.base_t', (select count(*) from public.posicion_uptime_equipos_tecnico t
                                     where t.lote_id = public.posicion_uptime_equipos_lote_publicado())::text, true);
  perform set_config('pu.imei_v', (select count(*) from public.posicion_uptime_imei_versions)::text, true);
  perform set_config('pu.imei_r', (select count(*) from public.posicion_uptime_imei_records)::text, true);
  raise notice 'OK E0: cuentas de prueba creadas (se revierten al final)';
end $$;

-- ── E1. Estructura, RLS y permisos ──────────────────────────────────────────
do $$
declare f text; t text;
begin
  foreach t in array array['public.posicion_uptime_equipos_lotes', 'public.posicion_uptime_equipos_tecnico',
                           'public.posicion_uptime_equipos_unidades'] loop
    if not (select c.relrowsecurity from pg_class c where c.oid = t::regclass) then
      raise exception 'FALLO E1: RLS no está habilitado en %', t; end if;
    if has_table_privilege('anon', t, 'select') or has_table_privilege('anon', t, 'insert') then
      raise exception 'FALLO E1: anon tiene acceso a %', t; end if;
    if has_table_privilege('authenticated', t, 'insert') or has_table_privilege('authenticated', t, 'update')
       or has_table_privilege('authenticated', t, 'delete') or has_table_privilege('authenticated', t, 'truncate') then
      raise exception 'FALLO E1: escritura directa permitida en %', t; end if;
  end loop;
  if has_table_privilege('authenticated', 'public.posicion_uptime_equipos_lotes', 'select') then
    raise exception 'FALLO E1: lectura directa de lotes permitida'; end if;
  if not has_table_privilege('authenticated', 'public.posicion_uptime_equipos_tecnico', 'select')
     or not has_table_privilege('authenticated', 'public.posicion_uptime_equipos_unidades', 'select') then
    raise exception 'FALLO E1: authenticated no puede leer los registros'; end if;
  foreach f in array array[
    'public.posicion_uptime_equipos_lote_publicado()', 'public.posicion_uptime_equipos_info()',
    'public.posicion_uptime_equipos_iniciar(text,integer,text,integer)', 'public.posicion_uptime_equipos_agregar(uuid,text,jsonb)',
    'public.posicion_uptime_equipos_publicar(uuid)', 'public.posicion_uptime_equipos_descartar(uuid)',
    'public.posicion_uptime_equipos_eliminar()'] loop
    if has_function_privilege('anon', f, 'execute') then raise exception 'FALLO E1: anon puede ejecutar %', f; end if;
    if not has_function_privilege('authenticated', f, 'execute') then raise exception 'FALLO E1: authenticated no puede ejecutar %', f; end if;
    if not (select p.prosecdef and p.proconfig @> array['search_path=""'] from pg_proc p where p.oid = f::regprocedure) then
      raise exception 'FALLO E1: % no es SECURITY DEFINER con search_path vacío', f; end if;
  end loop;
  raise notice 'OK E1: RLS en las 3 tablas, sin escritura directa, EXECUTE solo authenticated, SECURITY DEFINER + search_path vacío';
end $$;

-- ── E2. anon ────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims', '{"role":"anon"}', true);
set local role anon;
do $$ begin
  begin perform 1 from public.posicion_uptime_equipos_tecnico limit 1;
        raise exception 'FALLO E2: anon leyó el catálogo técnico';
  exception when insufficient_privilege then null; end;
  begin perform 1 from public.posicion_uptime_equipos_unidades limit 1;
        raise exception 'FALLO E2: anon leyó las unidades';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_equipos_info();
        raise exception 'FALLO E2: anon ejecutó info';
  exception when insufficient_privilege then if sqlerrm not like 'permission denied for function%' then raise; end if; end;
  raise notice 'OK E2: anon sin lectura ni EXECUTE';
end $$;

-- ── E3. user: solo lectura ──────────────────────────────────────────────────
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.user'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; begin
  perform public.posicion_uptime_equipos_info();
  select count(*) into n from public.posicion_uptime_equipos_tecnico;
  if n <> current_setting('pu.base_t')::int then raise exception 'FALLO E3: user ve % registros técnicos', n; end if;
  begin perform public.posicion_uptime_equipos_iniciar('a.xlsx', 1, 'b.xlsx', 1);
        raise exception 'FALLO E3: user inició una carga';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_publicar(gen_random_uuid());
        raise exception 'FALLO E3: user publicó';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_eliminar();
        raise exception 'FALLO E3: user eliminó';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin insert into public.posicion_uptime_equipos_unidades (lote_id, fila, cliente) values (gen_random_uuid(), 1, 'x');
        raise exception 'FALLO E3: INSERT directo permitido';
  exception when insufficient_privilege then null; end;
  begin update public.posicion_uptime_equipos_tecnico set serie = 'x';
        raise exception 'FALLO E3: UPDATE directo permitido';
  exception when insufficient_privilege then null; end;
  begin delete from public.posicion_uptime_equipos_unidades;
        raise exception 'FALLO E3: DELETE directo permitido';
  exception when insufficient_privilege then null; end;
  begin perform 1 from public.posicion_uptime_equipos_lotes limit 1;
        raise exception 'FALLO E3: lectura directa de lotes permitida';
  exception when insufficient_privilege then null; end;
  raise notice 'OK E3: user lee y no puede cargar, publicar, eliminar ni escribir directamente';
end $$;

-- ── E4. Admin: lote con ambos archivos, valores originales y publicación ────
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare l uuid; r record; n int; begin
  l := public.posicion_uptime_equipos_iniciar('tecnico_v1.xlsx', 3, 'unidades_v1.xlsx', 3);
  n := public.posicion_uptime_equipos_agregar(l, 'tecnico', '[
     {"n":1,"serie":"000123456","imei":"352094081234567","modelo":"VT-1","telefono":"5512345678","iccid":"8952140061234567890F"},
     {"n":2,"serie":"000123456","imei":"352094081234567","modelo":"VT-1","telefono":"5512345678","iccid":"8952140061234567890F"},
     {"n":3,"serie":" ABC-9 ","imei":"","modelo":"","telefono":"","iccid":""}]');
  n := n + public.posicion_uptime_equipos_agregar(l, 'unidades', '[
     {"n":1,"economico":"TH-205","cliente":"Transportes Sintéticos A","dispositivo_rastreo":"000123456","producto":"GPS","placas":"XX-1234","vin":"3ABC456789XYZ1234","telefono":"","serie_satelital":"","imei_camara":""},
     {"n":2,"economico":"TH-236","cliente":"Transportes Sintéticos B","dispositivo_rastreo":"","producto":"","placas":"","vin":"","telefono":"","serie_satelital":"000123456","imei_camara":""},
     {"n":3,"economico":"X-1","cliente":"Cliente C","dispositivo_rastreo":"","producto":"","placas":"","vin":"","telefono":"","serie_satelital":"","imei_camara":""}]');
  if n <> 6 then raise exception 'FALLO E4: se insertaron % filas', n; end if;
  select count(*) into n from public.posicion_uptime_equipos_tecnico where lote_id = l;
  if n <> 0 then raise exception 'FALLO E4: el lote en preparación es visible'; end if;
  perform set_config('pu.l1', l::text, true);
  select * into r from public.posicion_uptime_equipos_publicar(l);
  if r.registros_tecnico <> 3 or r.registros_unidades <> 3 or r.archivo_tecnico <> 'tecnico_v1.xlsx'
     or r.archivo_unidades <> 'unidades_v1.xlsx' or r.publicado_por <> 'prueba.equipos.admin@tecnomotum.com' or r.publicado_en is null then
    raise exception 'FALLO E4: metadatos incorrectos %', row_to_json(r); end if;
  raise notice 'OK E4: lote con ambos archivos publicado con metadatos (archivos, registros, fecha, administrador)';
end $$;

-- E4b. user ve el lote completo, duplicados y valores originales (espacios, ceros, mayúsculas)
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.user'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; s text; begin
  if (select count(*) from public.posicion_uptime_equipos_tecnico) <> 3
     or (select count(*) from public.posicion_uptime_equipos_unidades) <> 3 then
    raise exception 'FALLO E4b: user no ve el lote completo'; end if;
  if (select count(*) from public.posicion_uptime_equipos_tecnico where serie = '000123456') <> 2 then
    raise exception 'FALLO E4b: no se conservaron los duplicados'; end if;
  select serie into s from public.posicion_uptime_equipos_tecnico where fila = 3;
  if s <> ' ABC-9 ' then raise exception 'FALLO E4b: el valor original cambió (%)', s; end if;
  if (select iccid from public.posicion_uptime_equipos_tecnico where fila = 1) <> '8952140061234567890F' then
    raise exception 'FALLO E4b: ICCID alterado'; end if;
  if (select archivo_unidades from public.posicion_uptime_equipos_info()) <> 'unidades_v1.xlsx' then
    raise exception 'FALLO E4b: user no ve los metadatos'; end if;
  raise notice 'OK E4b: user consulta ambos archivos completos con sus valores originales';
end $$;

-- E4c. inactivo y sesión sin autorización: sin acceso aun con un lote publicado
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.off'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  if exists (select 1 from public.posicion_uptime_equipos_tecnico) or exists (select 1 from public.posicion_uptime_equipos_unidades) then
    raise exception 'FALLO E4c: inactivo ve registros'; end if;
  begin perform public.posicion_uptime_equipos_info();
        raise exception 'FALLO E4c: inactivo leyó metadatos';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_iniciar('a.xlsx', 1, 'b.xlsx', 1);
        raise exception 'FALLO E4c: inactivo (rol admin) inició una carga';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
end $$;
reset role;
select set_config('request.jwt.claims', json_build_object('sub', gen_random_uuid(), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  if exists (select 1 from public.posicion_uptime_equipos_unidades) then raise exception 'FALLO E4c: sesión no autorizada ve unidades'; end if;
  raise notice 'OK E4c: usuario inactivo y sesión sin autorización sin acceso';
end $$;

-- ── E5. Errores: el lote publicado se conserva íntegro ─────────────────────
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare l uuid; begin
  -- Solo llega el archivo técnico: no se puede publicar.
  l := public.posicion_uptime_equipos_iniciar('t.xlsx', 1, 'u.xlsx', 2);
  perform public.posicion_uptime_equipos_agregar(l, 'tecnico', '[{"n":1,"serie":"S1"}]');
  perform public.posicion_uptime_equipos_agregar(l, 'unidades', '[{"n":1,"cliente":"C1"}]');
  begin perform public.posicion_uptime_equipos_publicar(l);
        raise exception 'FALLO E5: publicó un lote con un archivo incompleto';
  exception when others then if sqlerrm <> 'PU_EQUIPOS_INCOMPLETE' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_agregar(l, 'unidades', '[{"n":2,"cliente":"  "}]');
        raise exception 'FALLO E5: aceptó un registro vacío';
  exception when others then if sqlerrm <> 'PU_EQUIPOS_INVALID_ROWS' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_agregar(l, 'unidades', '[{"n":1,"cliente":"repetida"}]');
        raise exception 'FALLO E5: aceptó una fila repetida';
  -- Con 20261215 la carga es idempotente: una fila repetida con otro contenido se rechaza como PU_EQUIPOS_ROW_MISMATCH.
  exception when others then if sqlerrm not in ('PU_EQUIPOS_INVALID_ROWS', 'PU_EQUIPOS_ROW_MISMATCH') then raise; end if; end;
  begin perform public.posicion_uptime_equipos_agregar(l, 'unidades', '[{"n":3,"cliente":"fuera"}]');
        raise exception 'FALLO E5: aceptó una fila fuera del total';
  exception when others then if sqlerrm <> 'PU_EQUIPOS_INVALID_ROWS' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_agregar(l, 'otro', '[{"n":2,"cliente":"x"}]');
        raise exception 'FALLO E5: aceptó un tipo de archivo desconocido';
  exception when others then if sqlerrm <> 'PU_EQUIPOS_INVALID_ROWS' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_agregar(l, 'tecnico', jsonb_build_array(jsonb_build_object('n', 1, 'serie', repeat('9', 501))));
        raise exception 'FALLO E5: aceptó un valor de más de 500 caracteres';
  exception when others then if sqlerrm <> 'PU_EQUIPOS_INVALID_ROWS' then raise; end if; end;
  if not public.posicion_uptime_equipos_descartar(l) then raise exception 'FALLO E5: no descartó el lote'; end if;
  if (select registros_tecnico from public.posicion_uptime_equipos_info()) <> 3
     or (select count(*) from public.posicion_uptime_equipos_unidades) <> 3 then
    raise exception 'FALLO E5: el lote publicado cambió tras errores'; end if;
  raise notice 'OK E5: archivo incompleto, registros inválidos y descarte no alteran el lote publicado';
end $$;

-- ── E6. Lotes en preparación aislados por administrador ────────────────────
do $$ begin
  perform set_config('pu.ajeno', public.posicion_uptime_equipos_iniciar('t.xlsx', 1, 'u.xlsx', 1)::text, true);
end $$;
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.sa'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_equipos_agregar(current_setting('pu.ajeno')::uuid, 'tecnico', '[{"n":1,"serie":"S"}]');
        raise exception 'FALLO E6: agregó a un lote ajeno';
  exception when others then if sqlerrm <> 'PU_EQUIPOS_UPLOAD_NOT_FOUND' then raise; end if; end;
  begin perform public.posicion_uptime_equipos_publicar(current_setting('pu.ajeno')::uuid);
        raise exception 'FALLO E6: publicó un lote ajeno';
  exception when others then if sqlerrm <> 'PU_EQUIPOS_UPLOAD_NOT_FOUND' then raise; end if; end;
  if public.posicion_uptime_equipos_descartar(current_setting('pu.ajeno')::uuid) then raise exception 'FALLO E6: descartó un lote ajeno'; end if;
  raise notice 'OK E6: lotes en preparación aislados por administrador';
end $$;

-- ── E7. Reemplazo por el SuperAdministrador con más de 1,000 registros ─────
do $$ declare l uuid; r record; begin
  l := public.posicion_uptime_equipos_iniciar('tecnico_v2.xlsx', 2500, 'unidades_v2.xlsx', 1500);
  for i in 0..2 loop
    perform public.posicion_uptime_equipos_agregar(l, 'tecnico', (
      select jsonb_agg(jsonb_build_object('n', g, 'serie', 'S' || g, 'imei', (350000000000000 + g)::text) order by g)
        from generate_series(i * 1000 + 1, least((i + 1) * 1000, 2500)) g));
  end loop;
  for i in 0..1 loop
    perform public.posicion_uptime_equipos_agregar(l, 'unidades', (
      select jsonb_agg(jsonb_build_object('n', g, 'cliente', 'Cliente ' || (g % 40), 'dispositivo_rastreo', 'S' || g) order by g)
        from generate_series(i * 1000 + 1, least((i + 1) * 1000, 1500)) g));
  end loop;
  select * into r from public.posicion_uptime_equipos_publicar(l);
  if r.registros_tecnico <> 2500 or r.registros_unidades <> 1500 then raise exception 'FALLO E7: %', row_to_json(r); end if;
  if (select count(*) from public.posicion_uptime_equipos_tecnico) <> 2500
     or (select count(*) from public.posicion_uptime_equipos_unidades) <> 1500 then
    raise exception 'FALLO E7: registros visibles incorrectos'; end if;
  raise notice 'OK E7: reemplazo atómico de ambos archivos (2,500 + 1,500)';
end $$;
reset role;
do $$ begin
  if exists (select 1 from public.posicion_uptime_equipos_tecnico t where t.lote_id = current_setting('pu.l1')::uuid)
     or exists (select 1 from public.posicion_uptime_equipos_unidades u where u.lote_id = current_setting('pu.l1')::uuid) then
    raise exception 'FALLO E7b: quedaron registros del lote reemplazado'; end if;
  if (select count(*) from public.posicion_uptime_equipos_lotes where estado = 'publicado') <> 1 then
    raise exception 'FALLO E7b: más de un lote publicado'; end if;
  raise notice 'OK E7b: el lote anterior se eliminó completo y solo hay un lote publicado';
end $$;

-- ── E8. Eliminación protegida ──────────────────────────────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; begin
  n := public.posicion_uptime_equipos_eliminar();
  if n <> 4000 then raise exception 'FALLO E8: eliminar devolvió %', n; end if;
  if exists (select 1 from public.posicion_uptime_equipos_info()) or exists (select 1 from public.posicion_uptime_equipos_tecnico) then
    raise exception 'FALLO E8: el catálogo no quedó vacío'; end if;
  if public.posicion_uptime_equipos_eliminar() <> 0 then raise exception 'FALLO E8: segunda eliminación no devolvió 0'; end if;
  raise notice 'OK E8: admin elimina el lote publicado; el catálogo queda vacío';
end $$;
reset role;

-- ── E9. El catálogo IMEI anterior (PR #19) no cambió ──────────────────────
do $$ begin
  if (select count(*) from public.posicion_uptime_imei_versions) <> current_setting('pu.imei_v')::int
     or (select count(*) from public.posicion_uptime_imei_records) <> current_setting('pu.imei_r')::int then
    raise exception 'FALLO E9: cambió el catálogo IMEI anterior'; end if;
  raise notice 'OK E9: las tablas del catálogo IMEI anterior se conservan sin cambios';
end $$;

rollback;
