-- ═══════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · PR #17 · Gestión de usuarios y roles
-- Migración para REVISIÓN. Ejecutar manualmente en el SQL Editor de Supabase.
--
-- Esquema real confirmado (public.app_users):
--   email text PK · auth_user_id uuid UNIQUE NULL (FK auth.users ON DELETE CASCADE)
--   role text NOT NULL default 'user' · is_active boolean NOT NULL default true
--   created_at / updated_at timestamptz NOT NULL default now()
--   Restricciones: app_users_email_domain, app_users_role_check,
--   app_users_protected_superadmin, app_users_auth_user_id_key, app_users_pkey.
--   RLS: app_users_read_own_or_superadmin (solo SELECT).
--
-- Esta migración SOLO agrega 3 funciones RPC nuevas. NO crea ni modifica tablas,
-- restricciones, políticas RLS, triggers ni las funciones existentes
-- (is_posicion_uptime_superadmin, link_posicion_uptime_auth_user,
--  protect_posicion_uptime_superadmin*, hook_authorize_posicion_uptime_user).
--
-- Seguridad de cada función:
--   · SECURITY DEFINER con search_path vacío y referencias calificadas.
--   · Valida en el servidor que quien llama sea el SuperAdministrador activo:
--     public.is_posicion_uptime_superadmin() (auth.uid() + app_users).
--   · Solo roles 'user' y 'admin'; nunca crea ni asigna 'superadmin'.
--   · La cuenta SuperAdministrador no se puede modificar.
--   · EXECUTE solo para authenticated (se revoca a PUBLIC y anon).
-- Errores: mensajes 'PU_*' que la interfaz traduce al español.
-- ═══════════════════════════════════════════════════════════════════════════
begin;

-- ── 1. Listado de usuarios (solo SuperAdministrador) ───────────────────────
create or replace function public.posicion_uptime_admin_list_users()
returns table (email text, role text, is_active boolean, linked boolean,
               created_at timestamptz, updated_at timestamptz)
language plpgsql
stable
security definer
set search_path to ''
as $$
#variable_conflict use_column
begin
  if not coalesce(public.is_posicion_uptime_superadmin(), false) then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  return query
    select u.email, u.role, u.is_active, (u.auth_user_id is not null),
           u.created_at, u.updated_at
      from public.app_users u
     order by (u.role = 'superadmin') desc, u.email;
end;
$$;

-- ── 2. Autorizar un correo corporativo (queda pendiente de vincular) ───────
create or replace function public.posicion_uptime_admin_authorize_user(p_email text, p_role text)
returns table (email text, role text, is_active boolean, linked boolean,
               created_at timestamptz, updated_at timestamptz)
language plpgsql
volatile
security definer
set search_path to ''
as $$
#variable_conflict use_column
declare
  v_email text := lower(btrim(coalesce(p_email, '')));
  v_role  text := lower(btrim(coalesce(p_role,  '')));
begin
  if not coalesce(public.is_posicion_uptime_superadmin(), false) then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if v_email !~ '^[a-z0-9._%+-]+@tecnomotum\.com$' then
    raise exception 'PU_INVALID_EMAIL' using errcode = '22023';
  end if;
  if v_role not in ('user', 'admin') then
    raise exception 'PU_INVALID_ROLE' using errcode = '22023';
  end if;
  if v_email = 'vladimirzepahua@tecnomotum.com' then
    raise exception 'PU_PROTECTED' using errcode = '42501';
  end if;
  if exists (select 1 from public.app_users u where u.email = v_email) then
    raise exception 'PU_DUPLICATE' using errcode = '23505';
  end if;
  begin
    -- auth_user_id queda NULL: lo asigna el trigger existente
    -- trg_link_posicion_uptime_auth_user en el primer inicio de sesión con Google.
    insert into public.app_users (email, role, is_active, auth_user_id)
    values (v_email, v_role, true, null);
  exception
    when unique_violation then raise exception 'PU_DUPLICATE' using errcode = '23505';
    when check_violation  then raise exception 'PU_INVALID_EMAIL' using errcode = '22023';
  end;
  return query
    select u.email, u.role, u.is_active, (u.auth_user_id is not null),
           u.created_at, u.updated_at
      from public.app_users u
     where u.email = v_email;
end;
$$;

-- ── 3. Cambiar rol (user/admin) y activar o desactivar ────────────────────
create or replace function public.posicion_uptime_admin_update_user(p_email text, p_role text, p_is_active boolean)
returns table (email text, role text, is_active boolean, linked boolean,
               created_at timestamptz, updated_at timestamptz)
language plpgsql
volatile
security definer
set search_path to ''
as $$
#variable_conflict use_column
declare
  v_email   text := lower(btrim(coalesce(p_email, '')));
  v_role    text := lower(btrim(coalesce(p_role,  '')));
  v_current text;
begin
  if not coalesce(public.is_posicion_uptime_superadmin(), false) then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if v_role not in ('user', 'admin') then
    raise exception 'PU_INVALID_ROLE' using errcode = '22023';
  end if;
  if p_is_active is null then
    raise exception 'PU_INVALID_STATE' using errcode = '22023';
  end if;
  select u.role into v_current
    from public.app_users u
   where u.email = v_email
     for update;
  if not found then
    raise exception 'PU_NOT_FOUND' using errcode = 'P0002';
  end if;
  if v_current = 'superadmin' or v_email = 'vladimirzepahua@tecnomotum.com' then
    raise exception 'PU_PROTECTED' using errcode = '42501';
  end if;
  -- auth_user_id no se toca: la vinculación existente se conserva.
  update public.app_users u
     set role = v_role, is_active = p_is_active, updated_at = now()
   where u.email = v_email;
  return query
    select u.email, u.role, u.is_active, (u.auth_user_id is not null),
           u.created_at, u.updated_at
      from public.app_users u
     where u.email = v_email;
end;
$$;

-- ── 4. Permisos de ejecución ───────────────────────────────────────────────
revoke all on function public.posicion_uptime_admin_list_users()                       from public, anon;
revoke all on function public.posicion_uptime_admin_authorize_user(text, text)          from public, anon;
revoke all on function public.posicion_uptime_admin_update_user(text, text, boolean)    from public, anon;
grant execute on function public.posicion_uptime_admin_list_users()                    to authenticated;
grant execute on function public.posicion_uptime_admin_authorize_user(text, text)       to authenticated;
grant execute on function public.posicion_uptime_admin_update_user(text, text, boolean) to authenticated;

comment on function public.posicion_uptime_admin_list_users()                    is 'Posicion-Uptime: listado de usuarios autorizados (solo SuperAdministrador activo).';
comment on function public.posicion_uptime_admin_authorize_user(text, text)       is 'Posicion-Uptime: autoriza un correo @tecnomotum.com con rol user/admin (solo SuperAdministrador activo).';
comment on function public.posicion_uptime_admin_update_user(text, text, boolean) is 'Posicion-Uptime: cambia rol user/admin y estado activo (solo SuperAdministrador activo; protege al SuperAdministrador).';

commit;
