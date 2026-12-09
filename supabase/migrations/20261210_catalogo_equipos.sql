-- ════════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · Identificación de Equipos e IMEI (dos archivos)
-- Migración INCREMENTAL para ejecutar MANUALMENTE en Supabase → SQL Editor.
-- Requiere la migración 20261209_catalogo_imei.sql (reutiliza, sin modificarla,
-- la función public.posicion_uptime_current_role()).
--
-- No elimina ni modifica las tablas del catálogo IMEI anterior
-- (posicion_uptime_imei_versions / posicion_uptime_imei_records), ni app_users,
-- sus triggers, políticas o funciones de autenticación y gestión de usuarios.
--
-- Objetos nuevos
--   Tablas
--     public.posicion_uptime_equipos_lotes     lote (versión) con los metadatos de AMBOS archivos
--     public.posicion_uptime_equipos_tecnico   Archivo 1 · catálogo técnico: SERIE, IMEI, MODELO, TELEFONO, ICCID
--     public.posicion_uptime_equipos_unidades  Archivo 2 · relación de unidades y clientes:
--                                              # Económico, Cliente, Dispositivo de rastreo principal, Producto,
--                                              Placas, VIN, Teléfono, Número de serie satelital, IMEI Cámara
--   Función auxiliar (SECURITY DEFINER, usada por las políticas RLS)
--     public.posicion_uptime_equipos_lote_publicado()
--   RPC
--     posicion_uptime_equipos_info()                                     metadatos del lote vigente (superadmin/admin/user)
--     posicion_uptime_equipos_iniciar(arch1, n1, arch2, n2)              crea un lote en preparación (admin/superadmin)
--     posicion_uptime_equipos_agregar(lote, tipo, registros jsonb)       agrega un bloque a uno de los dos archivos
--     posicion_uptime_equipos_publicar(lote)                             publicación ATÓMICA de ambos archivos
--     posicion_uptime_equipos_descartar(lote)                            descarta un lote en preparación propio
--     posicion_uptime_equipos_eliminar()                                 elimina el lote publicado
--
-- Publicación atómica: un lote en preparación es invisible para la lectura. publicar()
-- comprueba en UNA transacción que AMBOS archivos tengan exactamente los registros
-- declarados, elimina el lote anterior y publica el nuevo. Si cualquier archivo o paso
-- falla, el lote publicado anterior queda íntegro.
--
-- Los valores se guardan como texto, tal como vienen del Excel (sin recortar ni cambiar
-- mayúsculas). Ningún campo se considera único: la clave es (lote_id, fila).
-- La relación entre archivos se calcula al consultar (comparación exacta tras recortar
-- espacios exteriores y sin distinguir mayúsculas); no se almacena ni se modifica.
--
-- Seguridad: RLS en las tres tablas; lectura solo del lote publicado y solo para usuarios
-- activos superadmin/admin/user; sin escritura directa; RPC SECURITY DEFINER con
-- search_path vacío y validación del rol en el servidor; EXECUTE solo para authenticated.
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── 1. Tablas ───────────────────────────────────────────────────────────────
create table public.posicion_uptime_equipos_lotes (
  id                 uuid        primary key default gen_random_uuid(),
  estado             text        not null default 'preparacion',
  archivo_tecnico    text        not null,
  registros_tecnico  integer     not null,
  archivo_unidades   text        not null,
  registros_unidades integer     not null,
  cargado_por        uuid        not null,
  cargado_por_email  text        not null,
  creado_en          timestamptz not null default now(),
  publicado_en       timestamptz,
  constraint posicion_uptime_equipos_lotes_estado_check check (estado in ('preparacion', 'publicado')),
  constraint posicion_uptime_equipos_lotes_archivos_check check (
    length(btrim(archivo_tecnico)) between 1 and 255 and length(btrim(archivo_unidades)) between 1 and 255),
  constraint posicion_uptime_equipos_lotes_registros_check check (
    registros_tecnico between 1 and 200000 and registros_unidades between 1 and 200000)
);
create unique index posicion_uptime_equipos_lotes_un_publicado
  on public.posicion_uptime_equipos_lotes (estado) where estado = 'publicado';

create table public.posicion_uptime_equipos_tecnico (
  lote_id  uuid    not null references public.posicion_uptime_equipos_lotes (id) on delete cascade,
  fila     integer not null,
  serie    text    not null default '',
  imei     text    not null default '',
  modelo   text    not null default '',
  telefono text    not null default '',
  iccid    text    not null default '',
  constraint posicion_uptime_equipos_tecnico_pkey primary key (lote_id, fila),
  constraint posicion_uptime_equipos_tecnico_fila_check check (fila >= 1),
  constraint posicion_uptime_equipos_tecnico_len_check check (
    length(serie) <= 500 and length(imei) <= 500 and length(modelo) <= 500
    and length(telefono) <= 500 and length(iccid) <= 500),
  constraint posicion_uptime_equipos_tecnico_datos_check check (
    btrim(serie) <> '' or btrim(imei) <> '' or btrim(modelo) <> '' or btrim(telefono) <> '' or btrim(iccid) <> '')
);

create table public.posicion_uptime_equipos_unidades (
  lote_id             uuid    not null references public.posicion_uptime_equipos_lotes (id) on delete cascade,
  fila                integer not null,
  economico           text    not null default '',
  cliente             text    not null default '',
  dispositivo_rastreo text    not null default '',
  producto            text    not null default '',
  placas              text    not null default '',
  vin                 text    not null default '',
  telefono            text    not null default '',
  serie_satelital     text    not null default '',
  imei_camara         text    not null default '',
  constraint posicion_uptime_equipos_unidades_pkey primary key (lote_id, fila),
  constraint posicion_uptime_equipos_unidades_fila_check check (fila >= 1),
  constraint posicion_uptime_equipos_unidades_len_check check (
    length(economico) <= 500 and length(cliente) <= 500 and length(dispositivo_rastreo) <= 500
    and length(producto) <= 500 and length(placas) <= 500 and length(vin) <= 500
    and length(telefono) <= 500 and length(serie_satelital) <= 500 and length(imei_camara) <= 500),
  constraint posicion_uptime_equipos_unidades_datos_check check (
    btrim(economico) <> '' or btrim(cliente) <> '' or btrim(dispositivo_rastreo) <> '' or btrim(producto) <> ''
    or btrim(placas) <> '' or btrim(vin) <> '' or btrim(telefono) <> '' or btrim(serie_satelital) <> ''
    or btrim(imei_camara) <> '')
);

comment on table public.posicion_uptime_equipos_lotes is
  'Posicion-Uptime: lotes del catálogo de equipos (archivo técnico + relación de unidades). Solo uno publicado.';
comment on table public.posicion_uptime_equipos_tecnico is
  'Posicion-Uptime: Archivo 1 (SERIE, IMEI, MODELO, TELEFONO, ICCID) como texto original, por lote.';
comment on table public.posicion_uptime_equipos_unidades is
  'Posicion-Uptime: Archivo 2 (unidades y clientes) como texto original, por lote.';

-- ── 2. Función auxiliar ────────────────────────────────────────────────────
create or replace function public.posicion_uptime_equipos_lote_publicado()
returns uuid
language sql
stable
security definer
set search_path to ''
as $$
  select l.id from public.posicion_uptime_equipos_lotes l where l.estado = 'publicado' limit 1;
$$;
comment on function public.posicion_uptime_equipos_lote_publicado() is
  'Posicion-Uptime: id del lote publicado del catálogo de equipos (NULL si está vacío).';

-- ── 3. RLS y permisos de tablas ─────────────────────────────────────────────
alter table public.posicion_uptime_equipos_lotes    enable row level security;
alter table public.posicion_uptime_equipos_tecnico  enable row level security;
alter table public.posicion_uptime_equipos_unidades enable row level security;

revoke all on table public.posicion_uptime_equipos_lotes    from public, anon, authenticated;
revoke all on table public.posicion_uptime_equipos_tecnico  from public, anon, authenticated;
revoke all on table public.posicion_uptime_equipos_unidades from public, anon, authenticated;
grant select on table public.posicion_uptime_equipos_tecnico  to authenticated;
grant select on table public.posicion_uptime_equipos_unidades to authenticated;

create policy posicion_uptime_equipos_tecnico_lectura
  on public.posicion_uptime_equipos_tecnico for select to authenticated
  using (
    lote_id = (select public.posicion_uptime_equipos_lote_publicado())
    and (select public.posicion_uptime_current_role()) in ('superadmin', 'admin', 'user')
  );
create policy posicion_uptime_equipos_unidades_lectura
  on public.posicion_uptime_equipos_unidades for select to authenticated
  using (
    lote_id = (select public.posicion_uptime_equipos_lote_publicado())
    and (select public.posicion_uptime_current_role()) in ('superadmin', 'admin', 'user')
  );
-- posicion_uptime_equipos_lotes no tiene políticas: metadatos solo por RPC.

-- ── 4. RPC ──────────────────────────────────────────────────────────────────
create or replace function public.posicion_uptime_equipos_info()
returns table (lote_id uuid, archivo_tecnico text, registros_tecnico integer,
               archivo_unidades text, registros_unidades integer,
               publicado_en timestamptz, publicado_por text)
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
    select l.id, l.archivo_tecnico, l.registros_tecnico, l.archivo_unidades, l.registros_unidades,
           l.publicado_en, l.cargado_por_email
      from public.posicion_uptime_equipos_lotes l
     where l.estado = 'publicado';
end;
$$;

create or replace function public.posicion_uptime_equipos_iniciar(
  p_archivo_tecnico text, p_registros_tecnico integer,
  p_archivo_unidades text, p_registros_unidades integer)
returns uuid
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_uid   uuid := auth.uid();
  v_email text;
  v_f1    text := btrim(coalesce(p_archivo_tecnico, ''));
  v_f2    text := btrim(coalesce(p_archivo_unidades, ''));
  v_id    uuid;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if length(v_f1) not between 1 and 255 or length(v_f2) not between 1 and 255
     or p_registros_tecnico is null or p_registros_tecnico not between 1 and 200000
     or p_registros_unidades is null or p_registros_unidades not between 1 and 200000 then
    raise exception 'PU_EQUIPOS_INVALID_UPLOAD' using errcode = '22023';
  end if;
  select u.email into v_email from public.app_users u where u.auth_user_id = v_uid;

  -- Limpieza: lotes en preparación abandonados de este usuario o con más de 24 h.
  delete from public.posicion_uptime_equipos_lotes l
   where l.estado = 'preparacion'
     and (l.cargado_por = v_uid or l.creado_en < now() - interval '24 hours');

  insert into public.posicion_uptime_equipos_lotes
         (estado, archivo_tecnico, registros_tecnico, archivo_unidades, registros_unidades, cargado_por, cargado_por_email)
  values ('preparacion', v_f1, p_registros_tecnico, v_f2, p_registros_unidades, v_uid, v_email)
  returning id into v_id;
  return v_id;
end;
$$;

create or replace function public.posicion_uptime_equipos_agregar(p_lote_id uuid, p_tipo text, p_registros jsonb)
returns integer
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_n1 integer; v_n2 integer; v_max integer; v_count integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  select l.registros_tecnico, l.registros_unidades into v_n1, v_n2
    from public.posicion_uptime_equipos_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid()
   for update;
  if not found then
    raise exception 'PU_EQUIPOS_UPLOAD_NOT_FOUND' using errcode = 'P0002';
  end if;
  if p_tipo is null or p_tipo not in ('tecnico', 'unidades')
     or p_registros is null or jsonb_typeof(p_registros) <> 'array'
     or jsonb_array_length(p_registros) not between 1 and 2000 then
    raise exception 'PU_EQUIPOS_INVALID_ROWS' using errcode = '22023';
  end if;

  begin
    if p_tipo = 'tecnico' then
      v_max := v_n1;
      insert into public.posicion_uptime_equipos_tecnico (lote_id, fila, serie, imei, modelo, telefono, iccid)
      select p_lote_id, (e ->> 'n')::integer,
             coalesce(e ->> 'serie', ''), coalesce(e ->> 'imei', ''), coalesce(e ->> 'modelo', ''),
             coalesce(e ->> 'telefono', ''), coalesce(e ->> 'iccid', '')
        from jsonb_array_elements(p_registros) as e;
    else
      v_max := v_n2;
      insert into public.posicion_uptime_equipos_unidades
             (lote_id, fila, economico, cliente, dispositivo_rastreo, producto, placas, vin, telefono, serie_satelital, imei_camara)
      select p_lote_id, (e ->> 'n')::integer,
             coalesce(e ->> 'economico', ''), coalesce(e ->> 'cliente', ''), coalesce(e ->> 'dispositivo_rastreo', ''),
             coalesce(e ->> 'producto', ''), coalesce(e ->> 'placas', ''), coalesce(e ->> 'vin', ''),
             coalesce(e ->> 'telefono', ''), coalesce(e ->> 'serie_satelital', ''), coalesce(e ->> 'imei_camara', '')
        from jsonb_array_elements(p_registros) as e;
    end if;
    get diagnostics v_count = row_count;
  exception
    when unique_violation or check_violation or not_null_violation
      or invalid_text_representation or numeric_value_out_of_range then
      raise exception 'PU_EQUIPOS_INVALID_ROWS' using errcode = '22023';
  end;

  if (p_tipo = 'tecnico' and exists (select 1 from public.posicion_uptime_equipos_tecnico t
                                       where t.lote_id = p_lote_id and t.fila > v_max))
     or (p_tipo = 'unidades' and exists (select 1 from public.posicion_uptime_equipos_unidades u
                                       where u.lote_id = p_lote_id and u.fila > v_max)) then
    raise exception 'PU_EQUIPOS_INVALID_ROWS' using errcode = '22023';
  end if;
  return v_count;
end;
$$;

create or replace function public.posicion_uptime_equipos_publicar(p_lote_id uuid)
returns table (lote_id uuid, archivo_tecnico text, registros_tecnico integer,
               archivo_unidades text, registros_unidades integer,
               publicado_en timestamptz, publicado_por text)
language plpgsql
volatile
security definer
set search_path to ''
as $$
#variable_conflict use_column
declare
  v_n1 integer; v_n2 integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_equipos_catalogo'));

  select l.registros_tecnico, l.registros_unidades into v_n1, v_n2
    from public.posicion_uptime_equipos_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid()
   for update;
  if not found then
    raise exception 'PU_EQUIPOS_UPLOAD_NOT_FOUND' using errcode = 'P0002';
  end if;
  -- Ambos archivos completos; si falta cualquiera, no se publica nada.
  if (select count(*) from public.posicion_uptime_equipos_tecnico t where t.lote_id = p_lote_id) <> v_n1
     or (select count(*) from public.posicion_uptime_equipos_unidades u where u.lote_id = p_lote_id) <> v_n2 then
    raise exception 'PU_EQUIPOS_INCOMPLETE' using errcode = '22023';
  end if;

  delete from public.posicion_uptime_equipos_lotes l where l.estado = 'publicado';
  update public.posicion_uptime_equipos_lotes l
     set estado = 'publicado', publicado_en = now()
   where l.id = p_lote_id;

  return query
    select l.id, l.archivo_tecnico, l.registros_tecnico, l.archivo_unidades, l.registros_unidades,
           l.publicado_en, l.cargado_por_email
      from public.posicion_uptime_equipos_lotes l
     where l.id = p_lote_id;
end;
$$;

create or replace function public.posicion_uptime_equipos_descartar(p_lote_id uuid)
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
  delete from public.posicion_uptime_equipos_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid();
  return found;
end;
$$;

create or replace function public.posicion_uptime_equipos_eliminar()
returns integer
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_total integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_equipos_catalogo'));
  delete from public.posicion_uptime_equipos_lotes l
   where l.estado = 'publicado'
  returning l.registros_tecnico + l.registros_unidades into v_total;
  return coalesce(v_total, 0);
end;
$$;

-- ── 5. Permisos de ejecución: solo authenticated ───────────────────────────
revoke all on function public.posicion_uptime_equipos_lote_publicado()                       from public, anon;
revoke all on function public.posicion_uptime_equipos_info()                                 from public, anon;
revoke all on function public.posicion_uptime_equipos_iniciar(text, integer, text, integer)  from public, anon;
revoke all on function public.posicion_uptime_equipos_agregar(uuid, text, jsonb)             from public, anon;
revoke all on function public.posicion_uptime_equipos_publicar(uuid)                         from public, anon;
revoke all on function public.posicion_uptime_equipos_descartar(uuid)                        from public, anon;
revoke all on function public.posicion_uptime_equipos_eliminar()                             from public, anon;

grant execute on function public.posicion_uptime_equipos_lote_publicado()                       to authenticated;
grant execute on function public.posicion_uptime_equipos_info()                                 to authenticated;
grant execute on function public.posicion_uptime_equipos_iniciar(text, integer, text, integer)  to authenticated;
grant execute on function public.posicion_uptime_equipos_agregar(uuid, text, jsonb)             to authenticated;
grant execute on function public.posicion_uptime_equipos_publicar(uuid)                         to authenticated;
grant execute on function public.posicion_uptime_equipos_descartar(uuid)                        to authenticated;
grant execute on function public.posicion_uptime_equipos_eliminar()                             to authenticated;

commit;
