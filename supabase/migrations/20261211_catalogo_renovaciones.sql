-- ════════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · Identificar renovaciones (Base de Suscripciones)
-- Migración INCREMENTAL para ejecutar MANUALMENTE en Supabase → SQL Editor.
-- Requiere la migración 20261209_catalogo_imei.sql (reutiliza, sin modificarla,
-- la función public.posicion_uptime_current_role()).
--
-- No modifica migraciones anteriores ni objetos de otros módulos (app_users, triggers,
-- autenticación, catálogo IMEI, catálogo de equipos).
--
-- Objetos nuevos
--   Extensión  pg_trgm (si no existe; índices para búsqueda parcial)
--   Tablas
--     public.posicion_uptime_renovaciones_lotes      lote (versión): archivo, registros, fechas y encabezados
--     public.posicion_uptime_renovaciones_registros  una fila por suscripción: los 62 campos originales
--                                                    (jsonb, en el orden de los encabezados esperados),
--                                                    fecha de vencimiento interpretada y campos de búsqueda
--   Funciones auxiliares (sin EXECUTE para clientes)
--     public.posicion_uptime_renovaciones_norm(text)        normalización de búsqueda (minúsculas, sin acentos)
--     public.posicion_uptime_renovaciones_lote_publicado()  id del lote publicado
--   RPC (EXECUTE solo authenticated)
--     posicion_uptime_renovaciones_info()                                 metadatos del lote vigente (superadmin/admin/user)
--     posicion_uptime_renovaciones_buscar(texto, campo, hoy, estado, pagina, por_pagina)
--                                                                         búsqueda paginada en el servidor (superadmin/admin/user)
--     posicion_uptime_renovaciones_iniciar(archivo, registros, con_fecha, encabezados)   crea un lote en preparación (admin/superadmin)
--     posicion_uptime_renovaciones_agregar(lote, registros jsonb)          agrega un bloque de registros
--     posicion_uptime_renovaciones_publicar(lote)                          publicación ATÓMICA
--     posicion_uptime_renovaciones_descartar(lote)                         descarta un lote en preparación propio
--     posicion_uptime_renovaciones_eliminar()                              elimina el lote publicado
--
-- Valores originales: cada registro guarda los 62 campos como texto, tal como vienen del
-- Excel, en un arreglo jsonb ordenado según los encabezados esperados (los encabezados
-- reales del archivo se guardan en el lote). No hay clave única: (lote_id, fila).
-- Los campos b_* son auxiliares de búsqueda calculados EN EL SERVIDOR a partir de esos
-- valores; no sustituyen ni modifican los originales.
--
-- Vigencia: el servidor no usa su fecha. buscar() recibe la fecha LOCAL del navegador
-- (p_hoy) solo para contar, filtrar y ordenar; el estado de cada tarjeta se calcula en el
-- navegador con la misma fecha. «Estado de Vencimiento (Formula)» no se usa.
--
-- Seguridad: RLS activado y sin políticas (sin acceso directo a las tablas); toda lectura
-- y escritura pasa por RPC SECURITY DEFINER con search_path vacío y validación del rol
-- en el servidor; usuarios inactivos o no autorizados no obtienen rol y son rechazados.
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── 0. Extensión para búsqueda parcial ──────────────────────────────────────
create schema if not exists extensions;
create extension if not exists pg_trgm with schema extensions;

-- ── 1. Tablas ───────────────────────────────────────────────────────────────
create table public.posicion_uptime_renovaciones_lotes (
  id                uuid        primary key default gen_random_uuid(),
  estado            text        not null default 'preparacion',
  archivo           text        not null,
  registros         integer     not null,
  con_fecha         integer     not null,
  encabezados       jsonb       not null,
  cargado_por       uuid        not null,
  cargado_por_email text        not null,
  creado_en         timestamptz not null default now(),
  publicado_en      timestamptz,
  constraint posicion_uptime_renovaciones_lotes_estado_check check (estado in ('preparacion', 'publicado')),
  constraint posicion_uptime_renovaciones_lotes_archivo_check check (length(btrim(archivo)) between 1 and 255),
  constraint posicion_uptime_renovaciones_lotes_registros_check check (
    registros between 1 and 300000 and con_fecha between 0 and registros),
  constraint posicion_uptime_renovaciones_lotes_encabezados_check check (
    jsonb_typeof(encabezados) = 'array' and jsonb_array_length(encabezados) = 62)
);
create unique index posicion_uptime_renovaciones_lotes_un_publicado
  on public.posicion_uptime_renovaciones_lotes (estado) where estado = 'publicado';

create table public.posicion_uptime_renovaciones_registros (
  lote_id           uuid    not null references public.posicion_uptime_renovaciones_lotes (id) on delete cascade,
  fila              integer not null,
  campos            jsonb   not null,
  fecha_vencimiento date,
  b_serie           text    not null default '',
  b_cliente         text    not null default '',
  b_economico       text    not null default '',
  b_placas          text    not null default '',
  b_vin             text    not null default '',
  b_ids             text    not null default '',
  b_todo            text    not null default '',
  constraint posicion_uptime_renovaciones_registros_pkey primary key (lote_id, fila),
  constraint posicion_uptime_renovaciones_registros_fila_check check (fila >= 1),
  constraint posicion_uptime_renovaciones_registros_campos_check check (
    jsonb_typeof(campos) = 'array' and jsonb_array_length(campos) = 62),
  constraint posicion_uptime_renovaciones_registros_fecha_check check (
    fecha_vencimiento is null or fecha_vencimiento between date '1900-01-01' and date '2200-12-31')
);
create index posicion_uptime_renovaciones_registros_fecha
  on public.posicion_uptime_renovaciones_registros (lote_id, fecha_vencimiento);

-- Índices trigram (búsqueda parcial). La clase de operadores se busca en el esquema donde
-- esté instalada pg_trgm (en Supabase normalmente «extensions»).
do $$
declare
  v_ns  text;
  v_col text;
begin
  select n.nspname into v_ns
    from pg_catalog.pg_opclass c join pg_catalog.pg_namespace n on n.oid = c.opcnamespace
   where c.opcname = 'gin_trgm_ops' limit 1;
  if v_ns is null then
    raise exception 'pg_trgm no está disponible';
  end if;
  foreach v_col in array array['b_todo', 'b_serie', 'b_cliente', 'b_economico', 'b_placas', 'b_vin', 'b_ids'] loop
    execute format('create index %I on public.posicion_uptime_renovaciones_registros using gin (%I %I.gin_trgm_ops)',
                   'posicion_uptime_renovaciones_registros_' || v_col, v_col, v_ns);
  end loop;
end;
$$;

comment on table public.posicion_uptime_renovaciones_lotes is
  'Posicion-Uptime: lotes (versiones) de la Base de Suscripciones para Identificar renovaciones. Solo uno publicado.';
comment on table public.posicion_uptime_renovaciones_registros is
  'Posicion-Uptime: suscripciones por lote; campos = 62 valores originales del Excel; b_* = auxiliares de búsqueda.';

-- ── 2. Funciones auxiliares ────────────────────────────────────────────────
-- Normalización de búsqueda: sin espacios exteriores, sin acentos y en minúsculas.
create or replace function public.posicion_uptime_renovaciones_norm(p text)
returns text
language sql
immutable
parallel safe
set search_path to ''
as $$
  select pg_catalog.lower(pg_catalog.translate(pg_catalog.btrim(coalesce(p, '')),
    'ÁÀÄÂÃÉÈËÊÍÌÏÎÓÒÖÔÕÚÙÜÛÑÇáàäâãéèëêíìïîóòöôõúùüûñç',
    'AAAAAEEEEIIIIOOOOOUUUUNCaaaaaeeeeiiiiooooouuuunc'));
$$;

create or replace function public.posicion_uptime_renovaciones_lote_publicado()
returns uuid
language sql
stable
security definer
set search_path to ''
as $$
  select l.id from public.posicion_uptime_renovaciones_lotes l where l.estado = 'publicado' limit 1;
$$;

-- ── 3. RLS y permisos de tablas: sin acceso directo ─────────────────────────
alter table public.posicion_uptime_renovaciones_lotes     enable row level security;
alter table public.posicion_uptime_renovaciones_registros enable row level security;
revoke all on table public.posicion_uptime_renovaciones_lotes     from public, anon, authenticated;
revoke all on table public.posicion_uptime_renovaciones_registros from public, anon, authenticated;
-- Sin políticas: la lectura es solo por RPC (paginada en el servidor).

-- ── 4. RPC ──────────────────────────────────────────────────────────────────
create or replace function public.posicion_uptime_renovaciones_info()
returns table (lote_id uuid, archivo text, registros integer, con_fecha integer, sin_fecha integer,
               encabezados jsonb, publicado_en timestamptz, publicado_por text)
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
    select l.id, l.archivo, l.registros, l.con_fecha, l.registros - l.con_fecha, l.encabezados,
           l.publicado_en, l.cargado_por_email
      from public.posicion_uptime_renovaciones_lotes l
     where l.estado = 'publicado';
end;
$$;

-- Búsqueda paginada. p_campo: todos | serie | cliente | economico | placas | vin | ids.
-- p_estado: todos | vencida | hoy | vigente | sin_fecha. p_hoy: fecha LOCAL del navegador.
-- Orden: vencidas (vencimiento más reciente primero), vencen hoy, vigentes (más próximas
-- primero), sin fecha; a igualdad, por fila del Excel.
create or replace function public.posicion_uptime_renovaciones_buscar(
  p_texto text, p_campo text, p_hoy date, p_estado text, p_pagina integer, p_por_pagina integer)
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
as $$
declare
  v_lote  uuid;
  v_q     text;
  v_pat   text;
  v_col   text;
  v_idx   integer[];
  v_res   jsonb;
  v_estado integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin', 'user') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if p_campo is null or p_campo not in ('todos', 'serie', 'cliente', 'economico', 'placas', 'vin', 'ids')
     or p_estado is null or p_estado not in ('todos', 'vencida', 'hoy', 'vigente', 'sin_fecha')
     or p_hoy is null or p_hoy not between date '1900-01-01' and date '2200-12-31'
     or p_pagina is null or p_pagina < 1 or p_pagina > 100000
     or p_por_pagina is null or p_por_pagina not between 1 and 100
     or length(coalesce(p_texto, '')) > 200 then
    raise exception 'PU_RENOVACIONES_INVALID_QUERY' using errcode = '22023';
  end if;

  v_lote := public.posicion_uptime_renovaciones_lote_publicado();
  if v_lote is null then
    return jsonb_build_object('publicado', false);
  end if;

  v_q   := public.posicion_uptime_renovaciones_norm(p_texto);
  v_pat := '%' || replace(replace(replace(v_q, '\', '\\'), '%', '\%'), '_', '\_') || '%';
  -- Columna de búsqueda e índices (base 0) de los campos que la componen.
  v_col := case p_campo when 'todos' then 'b_todo' when 'serie' then 'b_serie' when 'cliente' then 'b_cliente'
                        when 'economico' then 'b_economico' when 'placas' then 'b_placas' when 'vin' then 'b_vin'
                        else 'b_ids' end;
  v_idx := case p_campo
             when 'serie'     then array[32, 33, 34]
             when 'cliente'   then array[4, 5, 9, 6]
             when 'economico' then array[44]
             when 'placas'    then array[55]
             when 'vin'       then array[54]
             when 'ids'       then array[0, 2, 1, 7, 8, 43]
             else array[32, 33, 34, 4, 5, 9, 6, 44, 55, 54, 0, 2, 1, 7, 8, 43] end;
  v_estado := case p_estado when 'vencida' then 1 when 'hoy' then 2 when 'vigente' then 3 when 'sin_fecha' then 4 else 0 end;

  execute format($q$
    with m as (
      select r.fila, r.fecha_vencimiento as f,
             case when r.fecha_vencimiento is null then 4
                  when r.fecha_vencimiento < $2 then 1
                  when r.fecha_vencimiento = $2 then 2
                  else 3 end as g
        from public.posicion_uptime_renovaciones_registros r
       where r.lote_id = $1 and ($3 = '' or r.%I like $4)
    ),
    cnt as (
      select count(*) as total,
             count(*) filter (where g = 1) as vencidas, count(*) filter (where g = 2) as hoy,
             count(*) filter (where g = 3) as vigentes, count(*) filter (where g = 4) as sin_fecha,
             count(*) filter (where $5 = 0 or g = $5) as filtrados
        from m
    ),
    pag as (
      select m.fila, m.f, m.g
        from m
       where $5 = 0 or m.g = $5
       order by m.g, case when m.g = 1 then m.f end desc, case when m.g = 3 then m.f end asc, m.fila
       limit $6 offset ($7 - 1) * $6
    )
    select jsonb_build_object(
      'publicado', true,
      'total', c.total, 'vencidas', c.vencidas, 'hoy', c.hoy, 'vigentes', c.vigentes, 'sin_fecha', c.sin_fecha,
      'filtrados', c.filtrados,
      'registros', coalesce((
        select jsonb_agg(jsonb_build_object(
                 'fila', p.fila, 'fecha', p.f, 'campos', r.campos,
                 'coincide', case when $3 = '' then '[]'::jsonb else coalesce((
                   select jsonb_agg(i order by o)
                     from unnest($8::integer[]) with ordinality as x(i, o)
                    where public.posicion_uptime_renovaciones_norm(r.campos ->> i) like $4), '[]'::jsonb) end)
               order by p.g, case when p.g = 1 then p.f end desc, case when p.g = 3 then p.f end asc, p.fila)
          from pag p
          join public.posicion_uptime_renovaciones_registros r on r.lote_id = $1 and r.fila = p.fila), '[]'::jsonb))
      from cnt c
  $q$, v_col)
  into v_res
  using v_lote, p_hoy, v_q, v_pat, v_estado, p_por_pagina, p_pagina, v_idx;
  return v_res;
end;
$$;

create or replace function public.posicion_uptime_renovaciones_iniciar(
  p_archivo text, p_registros integer, p_con_fecha integer, p_encabezados jsonb)
returns uuid
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_uid   uuid := auth.uid();
  v_email text;
  v_f     text := btrim(coalesce(p_archivo, ''));
  v_id    uuid;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if length(v_f) not between 1 and 255
     or p_registros is null or p_registros not between 1 and 300000
     or p_con_fecha is null or p_con_fecha not between 0 and p_registros
     or p_encabezados is null or jsonb_typeof(p_encabezados) <> 'array' or jsonb_array_length(p_encabezados) <> 62
     or exists (select 1 from jsonb_array_elements(p_encabezados) e
                 where jsonb_typeof(e) <> 'string' or length(e #>> '{}') > 255) then
    raise exception 'PU_RENOVACIONES_INVALID_UPLOAD' using errcode = '22023';
  end if;
  select u.email into v_email from public.app_users u where u.auth_user_id = v_uid;

  -- Limpieza: lotes en preparación abandonados de este usuario o con más de 24 h.
  delete from public.posicion_uptime_renovaciones_lotes l
   where l.estado = 'preparacion'
     and (l.cargado_por = v_uid or l.creado_en < now() - interval '24 hours');

  insert into public.posicion_uptime_renovaciones_lotes
         (estado, archivo, registros, con_fecha, encabezados, cargado_por, cargado_por_email)
  values ('preparacion', v_f, p_registros, p_con_fecha, p_encabezados, v_uid, v_email)
  returning id into v_id;
  return v_id;
end;
$$;

-- p_registros: [{ "n": fila (1..registros), "c": [62 textos], "f": "AAAA-MM-DD" | null }, ...] (1..2000)
create or replace function public.posicion_uptime_renovaciones_agregar(p_lote_id uuid, p_registros jsonb)
returns integer
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_max   integer;
  v_count integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  select l.registros into v_max
    from public.posicion_uptime_renovaciones_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid()
   for update;
  if not found then
    raise exception 'PU_RENOVACIONES_UPLOAD_NOT_FOUND' using errcode = 'P0002';
  end if;
  if p_registros is null or jsonb_typeof(p_registros) <> 'array'
     or jsonb_array_length(p_registros) not between 1 and 2000
     or exists (
       select 1 from jsonb_array_elements(p_registros) e
        where jsonb_typeof(e) <> 'object'
           or jsonb_typeof(e -> 'n') <> 'number'
           or jsonb_typeof(e -> 'c') is distinct from 'array'
           or jsonb_array_length(e -> 'c') <> 62
           or (e ? 'f' and jsonb_typeof(e -> 'f') not in ('string', 'null'))
           or exists (select 1 from jsonb_array_elements(e -> 'c') v
                       where jsonb_typeof(v) <> 'string' or length(v #>> '{}') > 4000)
           or not exists (select 1 from jsonb_array_elements_text(e -> 'c') v where btrim(v) <> '')) then
    raise exception 'PU_RENOVACIONES_INVALID_ROWS' using errcode = '22023';
  end if;

  begin
    insert into public.posicion_uptime_renovaciones_registros
           (lote_id, fila, campos, fecha_vencimiento,
            b_serie, b_cliente, b_economico, b_placas, b_vin, b_ids, b_todo)
    select p_lote_id, x.n, x.c, x.f,
           x.serie, x.cliente, x.economico, x.placas, x.vin, x.ids,
           concat_ws(chr(31), x.serie, x.cliente, x.economico, x.placas, x.vin, x.ids)
      from (
        select (e ->> 'n')::integer as n, e -> 'c' as c, (e ->> 'f')::date as f,
               concat_ws(chr(31), public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 32),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 33),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 34)) as serie,
               concat_ws(chr(31), public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 4),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 5),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 9),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 6)) as cliente,
               public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 44) as economico,
               public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 55) as placas,
               public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 54) as vin,
               concat_ws(chr(31), public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 0),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 2),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 1),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 7),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 8),
                                  public.posicion_uptime_renovaciones_norm(e -> 'c' ->> 43)) as ids
          from jsonb_array_elements(p_registros) as e
      ) x;
    get diagnostics v_count = row_count;
  exception
    when unique_violation or check_violation or not_null_violation
      or invalid_text_representation or numeric_value_out_of_range
      or invalid_datetime_format or datetime_field_overflow then
      raise exception 'PU_RENOVACIONES_INVALID_ROWS' using errcode = '22023';
  end;

  if exists (select 1 from public.posicion_uptime_renovaciones_registros r
              where r.lote_id = p_lote_id and r.fila > v_max) then
    raise exception 'PU_RENOVACIONES_INVALID_ROWS' using errcode = '22023';
  end if;
  return v_count;
end;
$$;

create or replace function public.posicion_uptime_renovaciones_publicar(p_lote_id uuid)
returns table (lote_id uuid, archivo text, registros integer, con_fecha integer, sin_fecha integer,
               encabezados jsonb, publicado_en timestamptz, publicado_por text)
language plpgsql
volatile
security definer
set search_path to ''
as $$
#variable_conflict use_column
declare
  v_n integer; v_f integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_renovaciones_catalogo'));

  select l.registros, l.con_fecha into v_n, v_f
    from public.posicion_uptime_renovaciones_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid()
   for update;
  if not found then
    raise exception 'PU_RENOVACIONES_UPLOAD_NOT_FOUND' using errcode = 'P0002';
  end if;
  -- Archivo completo: todos los registros declarados y la misma cantidad de fechas.
  if (select count(*) from public.posicion_uptime_renovaciones_registros r where r.lote_id = p_lote_id) <> v_n
     or (select count(*) from public.posicion_uptime_renovaciones_registros r
          where r.lote_id = p_lote_id and r.fecha_vencimiento is not null) <> v_f then
    raise exception 'PU_RENOVACIONES_INCOMPLETE' using errcode = '22023';
  end if;

  delete from public.posicion_uptime_renovaciones_lotes l where l.estado = 'publicado';
  update public.posicion_uptime_renovaciones_lotes l
     set estado = 'publicado', publicado_en = now()
   where l.id = p_lote_id;

  return query
    select l.id, l.archivo, l.registros, l.con_fecha, l.registros - l.con_fecha, l.encabezados,
           l.publicado_en, l.cargado_por_email
      from public.posicion_uptime_renovaciones_lotes l
     where l.id = p_lote_id;
end;
$$;

create or replace function public.posicion_uptime_renovaciones_descartar(p_lote_id uuid)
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
  delete from public.posicion_uptime_renovaciones_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid();
  return found;
end;
$$;

create or replace function public.posicion_uptime_renovaciones_eliminar()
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
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_renovaciones_catalogo'));
  delete from public.posicion_uptime_renovaciones_lotes l
   where l.estado = 'publicado'
  returning l.registros into v_total;
  return coalesce(v_total, 0);
end;
$$;

-- ── 5. Permisos de ejecución ────────────────────────────────────────────────
-- Auxiliares: sin EXECUTE para clientes (solo las usan las RPC, que corren como propietario).
revoke all on function public.posicion_uptime_renovaciones_norm(text)                             from public, anon, authenticated;
revoke all on function public.posicion_uptime_renovaciones_lote_publicado()                       from public, anon, authenticated;
-- RPC: solo authenticated (el rol se valida dentro de cada función).
revoke all on function public.posicion_uptime_renovaciones_info()                                 from public, anon;
revoke all on function public.posicion_uptime_renovaciones_buscar(text, text, date, text, integer, integer) from public, anon;
revoke all on function public.posicion_uptime_renovaciones_iniciar(text, integer, integer, jsonb) from public, anon;
revoke all on function public.posicion_uptime_renovaciones_agregar(uuid, jsonb)                   from public, anon;
revoke all on function public.posicion_uptime_renovaciones_publicar(uuid)                         from public, anon;
revoke all on function public.posicion_uptime_renovaciones_descartar(uuid)                        from public, anon;
revoke all on function public.posicion_uptime_renovaciones_eliminar()                             from public, anon;

grant execute on function public.posicion_uptime_renovaciones_info()                                 to authenticated;
grant execute on function public.posicion_uptime_renovaciones_buscar(text, text, date, text, integer, integer) to authenticated;
grant execute on function public.posicion_uptime_renovaciones_iniciar(text, integer, integer, jsonb) to authenticated;
grant execute on function public.posicion_uptime_renovaciones_agregar(uuid, jsonb)                   to authenticated;
grant execute on function public.posicion_uptime_renovaciones_publicar(uuid)                         to authenticated;
grant execute on function public.posicion_uptime_renovaciones_descartar(uuid)                        to authenticated;
grant execute on function public.posicion_uptime_renovaciones_eliminar()                             to authenticated;

commit;
