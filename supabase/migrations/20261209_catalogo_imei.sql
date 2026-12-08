-- ════════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · Catálogo centralizado «Identificar IMEI de las Unidades»
-- Migración para ejecutar MANUALMENTE en Supabase → SQL Editor (no se ejecuta sola).
--
-- Objetos nuevos (no modifica app_users, sus triggers, políticas, restricciones
-- ni las funciones existentes de autenticación o gestión de usuarios):
--   Tablas
--     public.posicion_uptime_imei_versions  metadatos de cada carga (staging / published)
--     public.posicion_uptime_imei_records   registros ID · Modelo · IMEI de cada carga
--   Funciones auxiliares (SECURITY DEFINER, usadas por la política RLS)
--     public.posicion_uptime_current_role()            rol del usuario activo que llama
--     public.posicion_uptime_imei_published_version()  id de la versión publicada
--   RPC
--     public.posicion_uptime_imei_catalog_info()                         metadatos (superadmin/admin/user)
--     public.posicion_uptime_imei_begin_upload(file, expected, source)   inicia carga (admin/superadmin)
--     public.posicion_uptime_imei_append_rows(version, rows jsonb)       agrega un bloque (admin/superadmin)
--     public.posicion_uptime_imei_publish(version)                       publica de forma atómica (admin/superadmin)
--     public.posicion_uptime_imei_discard_upload(version)                descarta una carga (admin/superadmin)
--     public.posicion_uptime_imei_delete_catalog()                       elimina el catálogo (admin/superadmin)
--
-- Modelo de actualización (carga por etapas + publicación atómica):
--   1. begin_upload crea una versión «staging» (invisible para la lectura).
--   2. append_rows inserta los registros por bloques en esa versión.
--   3. publish, en UNA transacción: comprueba que la versión tenga exactamente los
--      registros declarados, elimina la versión publicada anterior y publica la nueva.
--   Si cualquier paso falla, la versión publicada anterior queda intacta.
--   ID e IMEI NO se consideran únicos: la clave es (version_id, row_num).
--
-- Seguridad:
--   · RLS habilitado en ambas tablas. Lectura de registros solo de la versión publicada
--     y solo para usuarios activos con rol superadmin, admin o user.
--   · Sin permisos de escritura directa para PUBLIC, anon ni authenticated.
--   · Toda escritura pasa por las RPC: SECURITY DEFINER, SET search_path TO '',
--     validación del rol en el servidor y EXECUTE solo para authenticated.
--   · No requiere ni usa service_role.
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── 1. Tablas ───────────────────────────────────────────────────────────────
create table public.posicion_uptime_imei_versions (
  id                uuid        primary key default gen_random_uuid(),
  status            text        not null default 'staging',
  source            text        not null default 'excel',
  file_name         text        not null,
  expected_records  integer     not null,
  uploaded_by       uuid        not null,
  uploaded_by_email text        not null,
  created_at        timestamptz not null default now(),
  published_at      timestamptz,
  constraint posicion_uptime_imei_versions_status_check   check (status in ('staging', 'published')),
  constraint posicion_uptime_imei_versions_source_check   check (source in ('excel', 'migracion_local')),
  constraint posicion_uptime_imei_versions_file_check     check (length(btrim(file_name)) between 1 and 255),
  constraint posicion_uptime_imei_versions_expected_check check (expected_records between 1 and 200000)
);
-- Como máximo una versión publicada.
create unique index posicion_uptime_imei_versions_one_published
  on public.posicion_uptime_imei_versions (status) where status = 'published';

create table public.posicion_uptime_imei_records (
  version_id uuid    not null references public.posicion_uptime_imei_versions (id) on delete cascade,
  row_num    integer not null,
  unit_id    text    not null default '',
  modelo     text    not null default '',
  imei       text    not null default '',
  constraint posicion_uptime_imei_records_pkey primary key (version_id, row_num),
  constraint posicion_uptime_imei_records_row_check  check (row_num >= 1),
  constraint posicion_uptime_imei_records_len_check  check (length(unit_id) <= 255 and length(modelo) <= 255 and length(imei) <= 255),
  constraint posicion_uptime_imei_records_data_check check (unit_id <> '' or modelo <> '' or imei <> '')
);

comment on table public.posicion_uptime_imei_versions is
  'Posicion-Uptime: cargas del catálogo IMEI. Solo una con status published es la vigente; staging = carga en curso.';
comment on table public.posicion_uptime_imei_records is
  'Posicion-Uptime: registros ID/Modelo/IMEI por versión, como texto. ID e IMEI pueden repetirse.';

-- ── 2. Funciones auxiliares ─────────────────────────────────────────────────
create or replace function public.posicion_uptime_current_role()
returns text
language sql
stable
security definer
set search_path to ''
as $$
  select u.role
    from public.app_users u
   where u.auth_user_id = auth.uid()
     and u.is_active
   limit 1;
$$;
comment on function public.posicion_uptime_current_role() is
  'Posicion-Uptime: rol (superadmin/admin/user) del usuario activo que llama; NULL si no está autorizado o está inactivo.';

create or replace function public.posicion_uptime_imei_published_version()
returns uuid
language sql
stable
security definer
set search_path to ''
as $$
  select v.id
    from public.posicion_uptime_imei_versions v
   where v.status = 'published'
   limit 1;
$$;
comment on function public.posicion_uptime_imei_published_version() is
  'Posicion-Uptime: id de la versión publicada del catálogo IMEI (NULL si está vacío).';

-- ── 3. RLS y permisos de tablas ─────────────────────────────────────────────
alter table public.posicion_uptime_imei_versions enable row level security;
alter table public.posicion_uptime_imei_records  enable row level security;

revoke all on table public.posicion_uptime_imei_versions from public, anon, authenticated;
revoke all on table public.posicion_uptime_imei_records  from public, anon, authenticated;
-- Única operación directa: lectura de registros (filtrada por la política).
grant select on table public.posicion_uptime_imei_records to authenticated;

create policy posicion_uptime_imei_records_read
  on public.posicion_uptime_imei_records
  for select
  to authenticated
  using (
    version_id = (select public.posicion_uptime_imei_published_version())
    and (select public.posicion_uptime_current_role()) in ('superadmin', 'admin', 'user')
  );
-- posicion_uptime_imei_versions no tiene políticas: sin acceso directo (metadatos por RPC).

-- ── 4. RPC ──────────────────────────────────────────────────────────────────
create or replace function public.posicion_uptime_imei_catalog_info()
returns table (version_id uuid, file_name text, records integer,
               updated_at timestamptz, updated_by_email text, source text)
language plpgsql
stable
security definer
set search_path to ''
as $$
#variable_conflict use_column
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin', 'user') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  return query
    select v.id, v.file_name, v.expected_records, v.published_at, v.uploaded_by_email, v.source
      from public.posicion_uptime_imei_versions v
     where v.status = 'published';
end;
$$;

create or replace function public.posicion_uptime_imei_begin_upload(
  p_file_name text, p_expected_records integer, p_source text default 'excel')
returns uuid
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_uid   uuid := auth.uid();
  v_email text;
  v_file  text := btrim(coalesce(p_file_name, ''));
  v_src   text := lower(btrim(coalesce(p_source, 'excel')));
  v_id    uuid;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if length(v_file) not between 1 and 255
     or p_expected_records is null or p_expected_records not between 1 and 200000
     or v_src not in ('excel', 'migracion_local') then
    raise exception 'PU_IMEI_INVALID_UPLOAD' using errcode = '22023';
  end if;
  select u.email into v_email from public.app_users u where u.auth_user_id = v_uid;

  -- Limpieza: cargas abandonadas de este usuario y cargas de cualquiera con más de 24 h.
  -- Nunca toca la versión publicada.
  delete from public.posicion_uptime_imei_versions v
   where v.status = 'staging'
     and (v.uploaded_by = v_uid or v.created_at < now() - interval '24 hours');

  insert into public.posicion_uptime_imei_versions
         (status, source, file_name, expected_records, uploaded_by, uploaded_by_email)
  values ('staging', v_src, v_file, p_expected_records, v_uid, v_email)
  returning id into v_id;
  return v_id;
end;
$$;

create or replace function public.posicion_uptime_imei_append_rows(p_version_id uuid, p_rows jsonb)
returns integer
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_expected integer;
  v_count    integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  select v.expected_records into v_expected
    from public.posicion_uptime_imei_versions v
   where v.id = p_version_id and v.status = 'staging' and v.uploaded_by = auth.uid()
   for update;
  if not found then
    raise exception 'PU_IMEI_UPLOAD_NOT_FOUND' using errcode = 'P0002';
  end if;
  if p_rows is null or jsonb_typeof(p_rows) <> 'array'
     or jsonb_array_length(p_rows) not between 1 and 2000 then
    raise exception 'PU_IMEI_INVALID_ROWS' using errcode = '22023';
  end if;

  begin
    insert into public.posicion_uptime_imei_records (version_id, row_num, unit_id, modelo, imei)
    select p_version_id,
           (e ->> 'n')::integer,
           btrim(coalesce(e ->> 'id', '')),
           btrim(coalesce(e ->> 'modelo', '')),
           btrim(coalesce(e ->> 'imei', ''))
      from jsonb_array_elements(p_rows) as e;
    get diagnostics v_count = row_count;
  exception
    when unique_violation or check_violation or not_null_violation
      or invalid_text_representation or numeric_value_out_of_range then
      raise exception 'PU_IMEI_INVALID_ROWS' using errcode = '22023';
  end;

  if exists (select 1 from public.posicion_uptime_imei_records r
              where r.version_id = p_version_id and r.row_num > v_expected) then
    raise exception 'PU_IMEI_INVALID_ROWS' using errcode = '22023';
  end if;
  return v_count;
end;
$$;

create or replace function public.posicion_uptime_imei_publish(p_version_id uuid)
returns table (version_id uuid, file_name text, records integer,
               updated_at timestamptz, updated_by_email text, source text)
language plpgsql
volatile
security definer
set search_path to ''
as $$
#variable_conflict use_column
declare
  v_expected integer;
  v_count    integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  -- Serializa publicaciones y eliminaciones del catálogo.
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_imei_catalog'));

  select v.expected_records into v_expected
    from public.posicion_uptime_imei_versions v
   where v.id = p_version_id and v.status = 'staging' and v.uploaded_by = auth.uid()
   for update;
  if not found then
    raise exception 'PU_IMEI_UPLOAD_NOT_FOUND' using errcode = 'P0002';
  end if;
  select count(*) into v_count
    from public.posicion_uptime_imei_records r where r.version_id = p_version_id;
  if v_count <> v_expected then
    raise exception 'PU_IMEI_INCOMPLETE' using errcode = '22023';
  end if;

  -- Reemplazo atómico: la versión anterior (y sus registros, en cascada) se elimina
  -- en la misma transacción en la que se publica la nueva.
  delete from public.posicion_uptime_imei_versions v where v.status = 'published';
  update public.posicion_uptime_imei_versions v
     set status = 'published', published_at = now()
   where v.id = p_version_id;

  return query
    select v.id, v.file_name, v.expected_records, v.published_at, v.uploaded_by_email, v.source
      from public.posicion_uptime_imei_versions v
     where v.id = p_version_id;
end;
$$;

create or replace function public.posicion_uptime_imei_discard_upload(p_version_id uuid)
returns boolean
language plpgsql
volatile
security definer
set search_path to ''
as $$
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  delete from public.posicion_uptime_imei_versions v
   where v.id = p_version_id and v.status = 'staging' and v.uploaded_by = auth.uid();
  return found;
end;
$$;

create or replace function public.posicion_uptime_imei_delete_catalog()
returns integer
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_records integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_imei_catalog'));
  delete from public.posicion_uptime_imei_versions v
   where v.status = 'published'
  returning v.expected_records into v_records;
  return coalesce(v_records, 0);
end;
$$;

-- ── 5. Permisos de ejecución: solo authenticated ───────────────────────────
revoke all on function public.posicion_uptime_current_role()                         from public, anon;
revoke all on function public.posicion_uptime_imei_published_version()              from public, anon;
revoke all on function public.posicion_uptime_imei_catalog_info()                   from public, anon;
revoke all on function public.posicion_uptime_imei_begin_upload(text, integer, text) from public, anon;
revoke all on function public.posicion_uptime_imei_append_rows(uuid, jsonb)        from public, anon;
revoke all on function public.posicion_uptime_imei_publish(uuid)                   from public, anon;
revoke all on function public.posicion_uptime_imei_discard_upload(uuid)            from public, anon;
revoke all on function public.posicion_uptime_imei_delete_catalog()                from public, anon;

grant execute on function public.posicion_uptime_current_role()                         to authenticated;
grant execute on function public.posicion_uptime_imei_published_version()              to authenticated;
grant execute on function public.posicion_uptime_imei_catalog_info()                   to authenticated;
grant execute on function public.posicion_uptime_imei_begin_upload(text, integer, text) to authenticated;
grant execute on function public.posicion_uptime_imei_append_rows(uuid, jsonb)        to authenticated;
grant execute on function public.posicion_uptime_imei_publish(uuid)                   to authenticated;
grant execute on function public.posicion_uptime_imei_discard_upload(uuid)            to authenticated;
grant execute on function public.posicion_uptime_imei_delete_catalog()                to authenticated;

commit;
