-- SOLO LOCAL (réplica). Casos que el proyecto real no permite construir con datos de prueba:
-- dos cuentas de auth.users con el mismo correo (Supabase lo impide con un índice único parcial).
begin;
reset role;
do $$ declare a uuid := gen_random_uuid(); b uuid := gen_random_uuid(); begin
  insert into auth.users (id, aud, role, email) values (a,'authenticated','authenticated','doble.pr17@tecnomotum.com'),
                                                       (b,'authenticated','authenticated','DOBLE.pr17@tecnomotum.com ');
  insert into auth.identities (provider_id, user_id, identity_data, provider) values
    ('d1', a, '{"email":"doble.pr17@tecnomotum.com"}', 'google'), ('d2', b, '{"email":"doble.pr17@tecnomotum.com"}', 'google');
  -- una cuenta eliminada (soft delete) con el mismo correo que una cuenta nueva no se toma en cuenta
  insert into auth.users (id, aud, role, email, deleted_at) values (gen_random_uuid(),'authenticated','authenticated','borrada.pr17@tecnomotum.com', now());
end $$;
select set_config('request.jwt.claims', json_build_object('sub', u.auth_user_id::text, 'role','authenticated')::text, true)
  from public.app_users u where u.role = 'superadmin';
set local role authenticated;
do $$ declare r record; begin
  begin perform public.posicion_uptime_admin_authorize_user('doble.pr17@tecnomotum.com', 'user');
        raise exception 'FALLO X1: vinculó con cuentas ambiguas';
  exception when others then if sqlerrm <> 'PU_LINK_CONFLICT' then raise; end if; end;
  if exists (select 1 from public.app_users u where u.email = 'doble.pr17@tecnomotum.com') then raise exception 'FALLO X1: insertó'; end if;
  raise notice 'OK X1: varias cuentas de Auth con el mismo correo → conflicto, sin insertar';
  select * into r from public.posicion_uptime_admin_authorize_user('borrada.pr17@tecnomotum.com', 'user');
  if r.linked then raise exception 'FALLO X2: vinculó una cuenta eliminada'; end if;
  raise notice 'OK X2: cuenta eliminada ignorada (queda pendiente de primer inicio)';
end $$;
rollback;
