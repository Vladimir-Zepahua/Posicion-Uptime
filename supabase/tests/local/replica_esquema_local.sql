-- ═══════════════════════════════════════════════════════════════════════════
-- SOLO PARA PRUEBAS LOCALES (PostgreSQL 16 desechable). NO EJECUTAR EN SUPABASE.
-- Réplica mínima del esquema confirmado de Posicion-Uptime para probar la migración
-- del PR #17. Las funciones existentes de Supabase (is_posicion_uptime_superadmin,
-- link_posicion_uptime_auth_user, protect_posicion_uptime_superadmin) se APROXIMAN
-- según su descripción: no son copias del código real.
-- ═══════════════════════════════════════════════════════════════════════════
do $$ begin
  if not exists (select 1 from pg_roles where rolname='anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin; end if;
  if not exists (select 1 from pg_roles where rolname='service_role') then create role service_role nologin; end if;
end $$;
-- Como en Supabase: las funciones nuevas de public quedan ejecutables por anon/authenticated salvo REVOKE.
alter default privileges in schema public grant execute on functions to anon, authenticated, service_role;
grant usage on schema public to anon, authenticated, service_role;

create schema auth;
grant usage on schema auth to anon, authenticated, service_role;
create table auth.users (
  instance_id uuid, id uuid primary key, aud text, role text, email text,
  raw_app_meta_data jsonb, raw_user_meta_data jsonb, created_at timestamptz, updated_at timestamptz,
  deleted_at timestamptz);
-- Como en Supabase: una fila por proveedor de inicio de sesión (google, email, ...).
create table auth.identities (
  id uuid primary key default gen_random_uuid(), provider_id text not null,
  user_id uuid not null references auth.users(id) on delete cascade, identity_data jsonb not null,
  provider text not null, last_sign_in_at timestamptz, created_at timestamptz, updated_at timestamptz,
  email text generated always as (lower(identity_data ->> 'email')) stored,
  constraint identities_provider_id_provider_unique unique (provider_id, provider));
create function auth.uid() returns uuid language sql stable as $$
  select nullif(coalesce(nullif(current_setting('request.jwt.claim.sub', true), ''),
                         (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')), '')::uuid $$;
grant execute on function auth.uid() to anon, authenticated, service_role;

create table public.app_users (
  email text not null,
  auth_user_id uuid,
  role text not null default 'user',
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint app_users_pkey primary key (email),
  constraint app_users_auth_user_id_key unique (auth_user_id),
  constraint app_users_auth_user_id_fkey foreign key (auth_user_id) references auth.users(id) on delete cascade,
  constraint app_users_email_domain check (email = lower(btrim(email)) and email ~ '^[^@[:space:]]+@tecnomotum\.com$'),
  constraint app_users_role_check check (role in ('superadmin','admin','user')),
  constraint app_users_protected_superadmin check (
    (role = 'superadmin') = (email = 'vladimirzepahua@tecnomotum.com') and (role <> 'superadmin' or is_active))
);
alter table public.app_users enable row level security;
grant all on public.app_users to anon, authenticated, service_role;   -- como Supabase; RLS restringe

create function public.is_posicion_uptime_superadmin() returns boolean
language sql stable security definer set search_path to '' as $$
  select exists (select 1 from public.app_users u
                  where u.auth_user_id = auth.uid() and u.email = 'vladimirzepahua@tecnomotum.com'
                    and u.role = 'superadmin' and u.is_active) $$;

create policy app_users_read_own_or_superadmin on public.app_users for select
  using (auth_user_id = auth.uid() or public.is_posicion_uptime_superadmin());

create function public.link_posicion_uptime_auth_user() returns trigger
language plpgsql security definer set search_path to '' as $$
begin
  update public.app_users u set auth_user_id = new.id, updated_at = now()
   where u.email = lower(new.email) and u.auth_user_id is null;
  return new;
end $$;
create trigger trg_link_posicion_uptime_auth_user after insert on auth.users
  for each row execute function public.link_posicion_uptime_auth_user();

create function public.protect_posicion_uptime_superadmin() returns trigger
language plpgsql set search_path to '' as $$
begin
  if old.role = 'superadmin' and (tg_op = 'DELETE' or new.role <> 'superadmin' or not new.is_active or new.email <> old.email) then
    raise exception 'superadmin protegido';
  end if;
  return coalesce(new, old);
end $$;
create trigger trg_protect_posicion_uptime_superadmin before update or delete on public.app_users
  for each row execute function public.protect_posicion_uptime_superadmin();

-- Datos de ejemplo
insert into auth.users (id, aud, role, email, raw_app_meta_data) values
  ('00000000-0000-0000-0000-000000000001','authenticated','authenticated','vladimirzepahua@tecnomotum.com','{"provider":"google"}'),
  ('00000000-0000-0000-0000-000000000002','authenticated','authenticated','ana.admin@tecnomotum.com','{"provider":"google"}');
insert into auth.identities (provider_id, user_id, identity_data, provider) values
  ('g-sa','00000000-0000-0000-0000-000000000001','{"email":"vladimirzepahua@tecnomotum.com"}','google'),
  ('g-ana','00000000-0000-0000-0000-000000000002','{"email":"ana.admin@tecnomotum.com"}','google');
insert into public.app_users (email, auth_user_id, role) values
  ('vladimirzepahua@tecnomotum.com','00000000-0000-0000-0000-000000000001','superadmin'),
  ('ana.admin@tecnomotum.com','00000000-0000-0000-0000-000000000002','admin'),
  ('luis.user@tecnomotum.com', null, 'user');
