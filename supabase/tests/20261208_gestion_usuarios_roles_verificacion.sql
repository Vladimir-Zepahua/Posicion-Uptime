-- ═══════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · PR #17 · Verificación de seguridad en el proyecto REAL
-- Ejecutar en el SQL Editor de Supabase DESPUÉS de aplicar la migración
-- 20261208_gestion_usuarios_roles.sql.
--
-- Todo ocurre dentro de una transacción que termina en ROLLBACK: no deja datos.
-- Cada prueba imprime "OK ..." (pestaña de mensajes/notices) o se detiene con "FALLO ...".
-- Simula llamadas como los roles anon y authenticated con los claims del JWT.
-- ═══════════════════════════════════════════════════════════════════════════
begin;

-- Correo de prueba (no debe existir en app_users)
select set_config('pu.test_email', 'prueba.pr17.verificacion@tecnomotum.com', true);

-- ── A. Como SuperAdministrador ─────────────────────────────────────────────
select set_config('request.jwt.claims',
  json_build_object('sub', u.auth_user_id::text, 'email', u.email, 'role', 'authenticated',
                    'app_metadata', json_build_object('provider','google'))::text, true)
  from public.app_users u where u.role = 'superadmin';
set local role authenticated;

do $$ begin
  if public.is_posicion_uptime_superadmin() is not true then
    raise exception 'FALLO A0: la simulación no reconoce al SuperAdministrador (revisar claims)';
  end if;
  perform 1 from public.posicion_uptime_admin_list_users();
  raise notice 'OK A1: el SuperAdministrador obtiene el listado';
end $$;

do $$ declare r record; begin
  select * into r from public.posicion_uptime_admin_authorize_user(upper(current_setting('pu.test_email')), 'user');
  if r.email <> current_setting('pu.test_email') or r.role <> 'user' or r.is_active is not true or r.linked then
    raise exception 'FALLO A2: alta incorrecta %', row_to_json(r);
  end if;
  raise notice 'OK A2: autoriza correo normalizado, activo y pendiente de vincular';
end $$;

do $$ begin
  begin perform public.posicion_uptime_admin_authorize_user(current_setting('pu.test_email'), 'user');
        raise exception 'FALLO A3: aceptó un duplicado';
  exception when others then if sqlerrm <> 'PU_DUPLICATE' then raise; end if; end;
  begin perform public.posicion_uptime_admin_authorize_user('alguien@gmail.com', 'user');
        raise exception 'FALLO A4: aceptó otro dominio';
  exception when others then if sqlerrm <> 'PU_INVALID_EMAIL' then raise; end if; end;
  begin perform public.posicion_uptime_admin_authorize_user('otro.pr17@tecnomotum.com', 'superadmin');
        raise exception 'FALLO A5: aceptó el rol superadmin';
  exception when others then if sqlerrm <> 'PU_INVALID_ROLE' then raise; end if; end;
  begin perform public.posicion_uptime_admin_update_user(current_setting('pu.test_email'), 'superadmin', true);
        raise exception 'FALLO A6: asignó superadmin';
  exception when others then if sqlerrm <> 'PU_INVALID_ROLE' then raise; end if; end;
  raise notice 'OK A3-A6: duplicado, dominio y rol superadmin rechazados';
end $$;

do $$ declare r record; begin
  select * into r from public.posicion_uptime_admin_update_user(current_setting('pu.test_email'), 'admin', true);
  if r.role <> 'admin' then raise exception 'FALLO A7: no cambió a admin'; end if;
  select * into r from public.posicion_uptime_admin_update_user(current_setting('pu.test_email'), 'admin', false);
  if r.is_active then raise exception 'FALLO A8: no desactivó'; end if;
  select * into r from public.posicion_uptime_admin_update_user(current_setting('pu.test_email'), 'user', true);
  if r.role <> 'user' or not r.is_active then raise exception 'FALLO A9: no reactivó como user'; end if;
  raise notice 'OK A7-A9: cambio de rol, desactivación y activación';
end $$;

do $$ declare sa text; begin
  select u.email into sa from public.posicion_uptime_admin_list_users() u where u.role = 'superadmin';
  begin perform public.posicion_uptime_admin_update_user(sa, 'admin', true);
        raise exception 'FALLO A10: modificó al SuperAdministrador';
  exception when others then if sqlerrm <> 'PU_PROTECTED' then raise; end if; end;
  begin perform public.posicion_uptime_admin_update_user(sa, 'user', false);
        raise exception 'FALLO A11: desactivó al SuperAdministrador';
  exception when others then if sqlerrm <> 'PU_PROTECTED' then raise; end if; end;
  begin perform public.posicion_uptime_admin_update_user('no.existe.pr17@tecnomotum.com', 'user', true);
        raise exception 'FALLO A12: actualizó un correo inexistente';
  exception when others then if sqlerrm <> 'PU_NOT_FOUND' then raise; end if; end;
  raise notice 'OK A10-A12: SuperAdministrador protegido y correo inexistente rechazado';
end $$;

-- ── B. Como usuario autenticado que NO es SuperAdministrador ───────────────
reset role;
select set_config('request.jwt.claims',
  json_build_object('sub', gen_random_uuid()::text, 'email', 'otro.admin.pr17@tecnomotum.com', 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  begin perform 1 from public.posicion_uptime_admin_list_users(); raise exception 'FALLO B1: listado sin ser SuperAdministrador';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin perform public.posicion_uptime_admin_authorize_user('x.pr17@tecnomotum.com','user'); raise exception 'FALLO B2: alta sin ser SuperAdministrador';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  begin perform public.posicion_uptime_admin_update_user(current_setting('pu.test_email'),'admin',true); raise exception 'FALLO B3: cambio sin ser SuperAdministrador';
  exception when others then if sqlerrm <> 'PU_NOT_AUTHORIZED' then raise; end if; end;
  raise notice 'OK B1-B3: usuario no SuperAdministrador bloqueado en el servidor';
end $$;
-- Si existe un admin real vinculado, repetir B con su auth_user_id:
--   ... json_build_object('sub', (select auth_user_id::text from public.app_users where role='admin' and auth_user_id is not null limit 1), ...)

-- ── E. Escritura directa a la tabla bloqueada por RLS (sin políticas de escritura) ──
do $$ declare n int; begin
  begin insert into public.app_users (email, role) values ('directo.pr17@tecnomotum.com', 'admin');
        raise exception 'FALLO E1: INSERT directo permitido';
  exception when insufficient_privilege then null; end;
  update public.app_users set role = 'admin' where email = current_setting('pu.test_email');
  get diagnostics n = row_count;
  if n <> 0 then raise exception 'FALLO E2: UPDATE directo modificó % filas', n; end if;
  raise notice 'OK E1-E2: sin escrituras directas a app_users desde el cliente';
end $$;

-- ── C. Como anon (sin sesión) ───────────────────────────────────────────────
reset role;
select set_config('request.jwt.claims', json_build_object('role','anon')::text, true);
set local role anon;
do $$ begin
  begin perform 1 from public.posicion_uptime_admin_list_users(); raise exception 'FALLO C1: anon ejecutó el listado';
  exception when insufficient_privilege then
    if sqlerrm not like 'permission denied for function%' then raise exception 'FALLO C1: anon pudo ejecutar la función (%)', sqlerrm; end if; end;
  begin perform public.posicion_uptime_admin_authorize_user('x.pr17@tecnomotum.com','user'); raise exception 'FALLO C2: anon ejecutó el alta';
  exception when insufficient_privilege then
    if sqlerrm not like 'permission denied for function%' then raise exception 'FALLO C2: anon pudo ejecutar la función (%)', sqlerrm; end if; end;
  raise notice 'OK C1-C2: anon sin permiso de EXECUTE';
end $$;

-- ── D. Vinculación automática con el trigger existente (opcional) ──────────
-- Simula el primer inicio con Google del correo autorizado en A2 insertando un
-- usuario en auth.users (dentro de esta misma transacción, que se revierte).
-- Si la inserción falla por columnas obligatorias de auth.users en tu versión,
-- omite esta sección y valida la vinculación con un inicio de sesión real.
reset role;
do $$ declare v_id uuid := gen_random_uuid(); v_link uuid; begin
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
  values ('00000000-0000-0000-0000-000000000000', v_id, 'authenticated', 'authenticated', current_setting('pu.test_email'),
          '{"provider":"google","providers":["google"]}'::jsonb, '{}'::jsonb, now(), now());
  select u.auth_user_id into v_link from public.app_users u where u.email = current_setting('pu.test_email');
  if v_link is distinct from v_id then raise exception 'FALLO D1: no se vinculó (auth_user_id=%)', v_link; end if;
  -- un cambio de rol posterior conserva la vinculación
  perform set_config('request.jwt.claims',
    (select json_build_object('sub', u.auth_user_id::text, 'email', u.email, 'role','authenticated')::text from public.app_users u where u.role='superadmin'), true);
  execute 'set local role authenticated';
  perform public.posicion_uptime_admin_update_user(current_setting('pu.test_email'), 'admin', true);
  execute 'reset role';
  select u.auth_user_id into v_link from public.app_users u where u.email = current_setting('pu.test_email');
  if v_link is distinct from v_id then raise exception 'FALLO D2: se perdió la vinculación'; end if;
  if (select count(*) from public.app_users u where u.auth_user_id = v_id) <> 1 then raise exception 'FALLO D3: vinculación duplicada'; end if;
  raise notice 'OK D1-D3: vinculación automática, sin duplicar ni perder la asociación';
end $$;

rollback;
