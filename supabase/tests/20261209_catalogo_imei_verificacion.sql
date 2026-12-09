-- ════════════════════════════════════════════════════════════════════════════
-- Verificación del catálogo IMEI centralizado (migración 20261209_catalogo_imei.sql)
-- Para ejecutar en Supabase → SQL Editor DESPUÉS de aplicar la migración.
--
-- · Todo corre dentro de una transacción que termina en ROLLBACK: no deja usuarios,
--   cargas ni cambios. Si ya existe un catálogo publicado, las pruebas lo reemplazan
--   y lo eliminan DENTRO de la transacción; el ROLLBACK lo restaura.
-- · Crea, dentro de la transacción, tres cuentas de prueba en auth.users y
--   public.app_users (admin, user e inactiva) para probar los permisos por rol.
-- · Cada comprobación emite NOTICE «OK …»; cualquier fallo aborta con «FALLO …».
-- · Requiere que exista el SuperAdministrador vinculado en public.app_users.
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── V0. Preparación (como postgres) ─────────────────────────────────────────
reset role;
do $$
declare
  v_admin uuid := gen_random_uuid(); v_user uuid := gen_random_uuid(); v_off uuid := gen_random_uuid();
  v_sa uuid;
begin
  select u.auth_user_id into v_sa from public.app_users u where u.role = 'superadmin' and u.auth_user_id is not null;
  if v_sa is null then raise exception 'FALLO V0: no hay SuperAdministrador vinculado'; end if;

  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at) values
    ('00000000-0000-0000-0000-000000000000', v_admin, 'authenticated','authenticated','prueba.imei.admin@tecnomotum.com',    '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_user,  'authenticated','authenticated','prueba.imei.user@tecnomotum.com',     '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_off,   'authenticated','authenticated','prueba.imei.inactivo@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values
    ('prueba.imei.admin@tecnomotum.com',    v_admin, 'admin', true),
    ('prueba.imei.user@tecnomotum.com',     v_user,  'user',  true),
    ('prueba.imei.inactivo@tecnomotum.com', v_off,   'admin', false);

  perform set_config('pu.sa',    v_sa::text,    true);
  perform set_config('pu.admin', v_admin::text, true);
  perform set_config('pu.user',  v_user::text,  true);
  perform set_config('pu.off',   v_off::text,   true);
  perform set_config('pu.base',  (select count(*) from public.posicion_uptime_imei_records r
                                    where r.version_id = public.posicion_uptime_imei_published_version())::text, true);
  raise notice 'OK V0: cuentas de prueba creadas (se revierten al final)';
end $$;

-- ── V1. Estructura, RLS y permisos ──────────────────────────────────────────
do $$
declare f text;
begin
  if not (select c.relrowsecurity from pg_class c where c.oid = 'public.posicion_uptime_imei_versions'::regclass)
     or not (select c.relrowsecurity from pg_class c where c.oid = 'public.posicion_uptime_imei_records'::regclass) then
    raise exception 'FALLO V1: RLS no está habilitado';
  end if;
  if has_table_privilege('anon', 'public.posicion_uptime_imei_records', 'select')
     or has_table_privilege('anon', 'public.posicion_uptime_imei_versions', 'select') then
    raise exception 'FALLO V1: anon puede leer las tablas';
  end if;
  if has_table_privilege('authenticated', 'public.posicion_uptime_imei_records', 'insert')
     or has_table_privilege('authenticated', 'public.posicion_uptime_imei_records', 'update')
     or has_table_privilege('authenticated', 'public.posicion_uptime_imei_records', 'delete')
     or has_table_privilege('anon', 'public.posicion_uptime_imei_records', 'insert')
     or has_table_privilege('authenticated', 'public.posicion_uptime_imei_versions', 'select')
     or has_table_privilege('authenticated', 'public.posicion_uptime_imei_versions', 'insert')
     or has_table_privilege('authenticated', 'public.posicion_uptime_imei_versions', 'update')
     or has_table_privilege('authenticated', 'public.posicion_uptime_imei_versions', 'delete') then
    raise exception 'FALLO V1: existen permisos de escritura directa';
  end if;
  if not has_table_privilege('authenticated', 'public.posicion_uptime_imei_records', 'select') then
    raise exception 'FALLO V1: authenticated no puede leer registros (la política no tendría efecto)';
  end if;
  foreach f in array array[
    'public.posicion_uptime_current_role()', 'public.posicion_uptime_imei_published_version()',
    'public.posicion_uptime_imei_catalog_info()', 'public.posicion_uptime_imei_begin_upload(text,integer,text)',
    'public.posicion_uptime_imei_append_rows(uuid,jsonb)', 'public.posicion_uptime_imei_publish(uuid)',
    'public.posicion_uptime_imei_discard_upload(uuid)', 'public.posicion_uptime_imei_delete_catalog()'] loop
    if has_function_privilege('anon', f, 'execute') then raise exception 'FALLO V1: anon puede ejecutar %', f; end if;
    if not has_function_privilege('authenticated', f, 'execute') then raise exception 'FALLO V1: authenticated no puede ejecutar %', f; end if;
    if not (select p.prosecdef and p.proconfig @> array['search_path=""'] from pg_proc p where p.oid = f::regprocedure) then
      raise exception 'FALLO V1: % no es SECURITY DEFINER con search_path vacío', f;
    end if;
  end loop;
  raise notice 'OK V1: RLS habilitado, sin escritura directa, EXECUTE solo authenticated, SECURITY DEFINER + search_path vacío';
end $$;

-- ── V2. anon ────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims', '{"role":"anon"}', true);
set local role anon;
do $$ begin
  begin perform 1 from public.posicion_uptime_imei_records limit 1;
        raise exception 'FALLO V2: anon leyó registros';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_imei_catalog_info();
        raise exception 'FALLO V2: anon ejecutó catalog_info';
  exception when insufficient_privilege then if sqlerrm not like 'permission denied for function%' then raise; end if; end;
  begin perform public.posicion_uptime_imei_delete_catalog();
        raise exception 'FALLO V2: anon ejecutó delete_catalog';
  exception when insufficient_privilege then if sqlerrm not like 'permission denied for function%' then raise; end if; end;
  raise notice 'OK V2: anon sin lectura ni EXECUTE';
end $$;

-- ── V3. Usuario activo con rol user: solo lectura ──────────────────────────
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.user'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; begin
  perform public.posicion_uptime_imei_catalog_info();
  select count(*) into n from public.posicion_uptime_imei_records;
  if n <> current_setting('pu.base')::int then raise exception 'FALLO V3: user ve % registros (esperado %)', n, current_setting('pu.base'); end if;
  begin perform public.posicion_uptime_imei_begin_upload('x.xlsx', 1, 'excel');
        raise exception 'FALLO V3: user inició una carga';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin perform public.posicion_uptime_imei_delete_catalog();
        raise exception 'FALLO V3: user eliminó el catálogo';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin perform public.posicion_uptime_imei_publish(gen_random_uuid());
        raise exception 'FALLO V3: user publicó';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin insert into public.posicion_uptime_imei_records (version_id, row_num, imei) values (gen_random_uuid(), 1, 'x');
        raise exception 'FALLO V3: INSERT directo permitido';
  exception when insufficient_privilege then null; end;
  begin update public.posicion_uptime_imei_records set imei = 'x';
        raise exception 'FALLO V3: UPDATE directo permitido';
  exception when insufficient_privilege then null; end;
  begin delete from public.posicion_uptime_imei_records;
        raise exception 'FALLO V3: DELETE directo permitido';
  exception when insufficient_privilege then null; end;
  begin perform 1 from public.posicion_uptime_imei_versions limit 1;
        raise exception 'FALLO V3: lectura directa de versiones permitida';
  exception when insufficient_privilege then null; end;
  raise notice 'OK V3: user lee el catálogo publicado y no puede escribir, publicar ni eliminar';
end $$;

-- ── V4. Usuario inactivo (aunque su rol sea admin): sin acceso ─────────────
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.off'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; begin
  begin perform public.posicion_uptime_imei_catalog_info();
        raise exception 'FALLO V4: inactivo leyó metadatos';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin perform public.posicion_uptime_imei_begin_upload('x.xlsx', 1, 'excel');
        raise exception 'FALLO V4: inactivo inició una carga';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  select count(*) into n from public.posicion_uptime_imei_records;
  if n <> 0 then raise exception 'FALLO V4: inactivo ve % registros', n; end if;
  raise notice 'OK V4: usuario inactivo sin lectura ni escritura';
end $$;

-- ── V5. Admin: carga por etapas, duplicados conservados, publicación atómica ─
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare v uuid; n int; r record; begin
  v := public.posicion_uptime_imei_begin_upload('prueba_imei_v1.xlsx', 4, 'excel');
  n := public.posicion_uptime_imei_append_rows(v, '[{"n":1,"id":"U-01","modelo":"VT-1","imei":"352094081234567"},
                                                   {"n":2,"id":"U-01","modelo":"VT-1","imei":"352094081234567"}]');
  n := n + public.posicion_uptime_imei_append_rows(v, '[{"n":3,"id":"00045","modelo":"","imei":"0861230000000001"},
                                                        {"n":4,"id":"U-02","modelo":"VT-2","imei":"352094081234567"}]');
  if n <> 4 then raise exception 'FALLO V5: se insertaron % filas', n; end if;
  -- La carga en curso no es visible para la lectura.
  select count(*) into n from public.posicion_uptime_imei_records where version_id = v;
  if n <> 0 then raise exception 'FALLO V5: la versión en staging es visible'; end if;
  perform set_config('pu.v1', v::text, true);
  select * into r from public.posicion_uptime_imei_publish(v);
  if r.records <> 4 or r.file_name <> 'prueba_imei_v1.xlsx' or r.updated_by_email <> 'prueba.imei.admin@tecnomotum.com' or r.source <> 'excel' then
    raise exception 'FALLO V5: metadatos incorrectos %', row_to_json(r);
  end if;
  raise notice 'OK V5: carga por etapas publicada con metadatos (archivo, registros, fecha, administrador)';
end $$;

-- V5b. El usuario ve exactamente los 4 registros, con ID e IMEI repetidos y texto intacto
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.user'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; z text; i text; begin
  select count(*) into n from public.posicion_uptime_imei_records;
  if n <> 4 then raise exception 'FALLO V5b: user ve % registros', n; end if;
  if (select count(*) from public.posicion_uptime_imei_records where unit_id = 'U-01') <> 2
     or (select count(*) from public.posicion_uptime_imei_records where imei = '352094081234567') <> 3 then
    raise exception 'FALLO V5b: no se conservaron los duplicados';
  end if;
  select unit_id, imei into z, i from public.posicion_uptime_imei_records where row_num = 3;
  if z <> '00045' or i <> '0861230000000001' then raise exception 'FALLO V5b: valores no conservados como texto (%, %)', z, i; end if;
  if (select file_name from public.posicion_uptime_imei_catalog_info()) <> 'prueba_imei_v1.xlsx' then
    raise exception 'FALLO V5b: user no ve los metadatos'; end if;
  raise notice 'OK V5b: user consulta el catálogo central completo, con duplicados y ceros a la izquierda';
end $$;

-- V5c. Con un catálogo publicado, el usuario inactivo sigue sin ver registros ni metadatos
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.off'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; begin
  select count(*) into n from public.posicion_uptime_imei_records;
  if n <> 0 then raise exception 'FALLO V5c: inactivo ve % registros publicados', n; end if;
  begin perform public.posicion_uptime_imei_catalog_info();
        raise exception 'FALLO V5c: inactivo leyó metadatos';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  raise notice 'OK V5c: usuario inactivo no ve el catálogo publicado';
end $$;

-- V5d. Una sesión sin registro en app_users tampoco ve el catálogo
reset role;
select set_config('request.jwt.claims', json_build_object('sub', gen_random_uuid(), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; begin
  select count(*) into n from public.posicion_uptime_imei_records;
  if n <> 0 then raise exception 'FALLO V5d: sesión no autorizada ve % registros', n; end if;
  raise notice 'OK V5d: sesión sin autorización no ve el catálogo';
end $$;

-- ── V6. Errores durante la carga: el catálogo publicado se conserva íntegro ──
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare v uuid; n int; begin
  v := public.posicion_uptime_imei_begin_upload('incompleto.xlsx', 5, 'excel');
  perform public.posicion_uptime_imei_append_rows(v, '[{"n":1,"id":"X","modelo":"X","imei":"1"},{"n":2,"id":"Y","modelo":"Y","imei":"2"}]');
  begin perform public.posicion_uptime_imei_publish(v);
        raise exception 'FALLO V6: publicó una carga incompleta';
  exception when others then if sqlerrm <> 'PU_IMEI_INCOMPLETE' then raise; end if; end;
  begin perform public.posicion_uptime_imei_append_rows(v, '[{"n":3,"id":"","modelo":"","imei":""}]');
        raise exception 'FALLO V6: aceptó un registro vacío';
  exception when others then if sqlerrm <> 'PU_IMEI_INVALID_ROWS' then raise; end if; end;
  begin perform public.posicion_uptime_imei_append_rows(v, '[{"n":2,"id":"Z","modelo":"Z","imei":"9"}]');
        raise exception 'FALLO V6: aceptó un número de fila repetido';
  exception when others then if sqlerrm <> 'PU_IMEI_INVALID_ROWS' then raise; end if; end;
  begin perform public.posicion_uptime_imei_append_rows(v, '[{"n":6,"id":"Z","modelo":"Z","imei":"9"}]');
        raise exception 'FALLO V6: aceptó una fila fuera del total declarado';
  exception when others then if sqlerrm <> 'PU_IMEI_INVALID_ROWS' then raise; end if; end;
  begin perform public.posicion_uptime_imei_append_rows(v, '{"n":3}');
        raise exception 'FALLO V6: aceptó un bloque que no es arreglo';
  exception when others then if sqlerrm <> 'PU_IMEI_INVALID_ROWS' then raise; end if; end;
  if not public.posicion_uptime_imei_discard_upload(v) then raise exception 'FALLO V6: no descartó la carga'; end if;
  begin perform public.posicion_uptime_imei_append_rows(v, '[{"n":3,"id":"Z","modelo":"Z","imei":"9"}]');
        raise exception 'FALLO V6: la carga descartada sigue disponible';
  exception when others then if sqlerrm <> 'PU_IMEI_UPLOAD_NOT_FOUND' then raise; end if; end;
  select count(*) into n from public.posicion_uptime_imei_records;
  if n <> 4 or (select records from public.posicion_uptime_imei_catalog_info()) <> 4 then
    raise exception 'FALLO V6: el catálogo publicado cambió tras errores (% registros)', n;
  end if;
  raise notice 'OK V6: carga incompleta, filas inválidas y descarte no alteran el catálogo publicado';
end $$;

-- ── V7. Una carga en curso solo la puede continuar quien la inició ─────────
do $$ declare v uuid; begin
  v := public.posicion_uptime_imei_begin_upload('ajena.xlsx', 1, 'excel');
  perform set_config('pu.ajena', v::text, true);
end $$;
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.sa'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_imei_append_rows(current_setting('pu.ajena')::uuid, '[{"n":1,"id":"A","modelo":"B","imei":"C"}]');
        raise exception 'FALLO V7: agregó filas a una carga ajena';
  exception when others then if sqlerrm <> 'PU_IMEI_UPLOAD_NOT_FOUND' then raise; end if; end;
  begin perform public.posicion_uptime_imei_publish(current_setting('pu.ajena')::uuid);
        raise exception 'FALLO V7: publicó una carga ajena';
  exception when others then if sqlerrm <> 'PU_IMEI_UPLOAD_NOT_FOUND' then raise; end if; end;
  if public.posicion_uptime_imei_discard_upload(current_setting('pu.ajena')::uuid) then
    raise exception 'FALLO V7: descartó una carga ajena'; end if;
  raise notice 'OK V7: cargas en curso aisladas por administrador';
end $$;

-- ── V8. Reemplazo por el SuperAdministrador, migración local y volumen > 1,000 ─
do $$ declare v uuid; r record; n int; begin
  v := public.posicion_uptime_imei_begin_upload('catalogo_local.xlsx', 2500, 'migracion_local');
  for i in 0..2 loop
    perform public.posicion_uptime_imei_append_rows(v, (
      select jsonb_agg(jsonb_build_object('n', g, 'id', 'U-' || (g % 700), 'modelo', 'M-' || (g % 7), 'imei', (350000000000000 + g)::text) order by g)
        from generate_series(i * 1000 + 1, least((i + 1) * 1000, 2500)) g));
  end loop;
  select * into r from public.posicion_uptime_imei_publish(v);
  if r.records <> 2500 or r.source <> 'migracion_local' then raise exception 'FALLO V8: publicación %', row_to_json(r); end if;
  select count(*) into n from public.posicion_uptime_imei_records;
  if n <> 2500 then raise exception 'FALLO V8: % registros visibles', n; end if;
  raise notice 'OK V8: reemplazo atómico con 2,500 registros (origen migración local)';
end $$;
reset role;
do $$ begin
  if exists (select 1 from public.posicion_uptime_imei_records r where r.version_id = current_setting('pu.v1')::uuid) then
    raise exception 'FALLO V8: quedaron registros de la versión reemplazada'; end if;
  if (select count(*) from public.posicion_uptime_imei_versions where status = 'published') <> 1 then
    raise exception 'FALLO V8: más de una versión publicada'; end if;
  raise notice 'OK V8b: la versión anterior se eliminó y solo hay una versión publicada';
end $$;

-- ── V9. Eliminación protegida ──────────────────────────────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.user'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_imei_delete_catalog();
        raise exception 'FALLO V9: user eliminó el catálogo';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
end $$;
reset role;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ declare n int; begin
  n := public.posicion_uptime_imei_delete_catalog();
  if n <> 2500 then raise exception 'FALLO V9: delete_catalog devolvió %', n; end if;
  if exists (select 1 from public.posicion_uptime_imei_catalog_info()) then raise exception 'FALLO V9: siguen los metadatos'; end if;
  if exists (select 1 from public.posicion_uptime_imei_records) then raise exception 'FALLO V9: siguen registros visibles'; end if;
  if public.posicion_uptime_imei_delete_catalog() <> 0 then raise exception 'FALLO V9: segunda eliminación no devolvió 0'; end if;
  raise notice 'OK V9: solo admin/superadmin eliminan; catálogo vacío tras eliminar';
end $$;
reset role;

rollback;
