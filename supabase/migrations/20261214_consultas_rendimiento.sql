-- ════════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · Rendimiento de consultas: Identificar renovaciones e Identificar accesorios
-- Migración INCREMENTAL para ejecutar MANUALMENTE en Supabase → SQL Editor, DESPUÉS de
-- 20261211, 20261212 y 20261213. No elimina tablas, columnas ni registros: las versiones
-- publicadas y las cargas en preparación se conservan y se completan los datos auxiliares nuevos.
--
-- Diagnóstico (PostgreSQL 16, 106,015 renovaciones y 80,181 accesorios reales; EXPLAIN BUFFERS):
--   · Renovaciones: cada búsqueda sin texto (o con un texto muy común) leía TODA la tabla de
--     registros (≈ 20,650 páginas, 161 MB), porque los indicadores y el orden necesitan la fecha de
--     cada fila y la fila guarda además los 62 campos originales (≈ 1.4 KB, sin TOAST). En una
--     instancia pequeña con caché fría esa lectura supera el statement_timeout (57014).
--   · Accesorios: sin filtros, los indicadores y la página se recalculaban recorriendo los 80,181
--     registros aunque ya se guardan al publicar.
--
-- Cambios (los resultados funcionales no cambian; la verificación los compara con el cálculo anterior)
--   Renovaciones
--   1. Tabla estrecha de búsqueda posicion_uptime_renovaciones_busqueda (lote, fila, fecha y las
--      mismas columnas b_* normalizadas, ≈ 410 B por fila): la búsqueda y los indicadores leen esta
--      tabla (≈ 3.7 veces menos páginas); los 62 campos se leen solo para los 20 registros de la página.
--      agregar() escribe en ambas tablas de forma idempotente; publicar() exige que estén completas.
--   2. Índices: trigram de b_todo e índice (lote, fecha, fila) en la tabla estrecha; se retiran de la
--      tabla de registros el trigram de b_todo y el índice (lote, fecha), que dejan de usarse (la
--      escritura de cada bloque mantiene así los mismos índices que antes).
--   3. Histograma de fechas por lote (lotes.fechas): sin texto, los indicadores (vencidas, vencen hoy,
--      vigentes, sin fecha) se calculan con la fecha local recibida sin leer registros, y la página se
--      ubica por fecha (acceso directo también a las últimas páginas).
--   Accesorios
--   4. Sin texto ni filtros: indicadores guardados al publicar y página por rango de fila (llave).
--
-- Seguridad: mismas reglas (RLS sin políticas ni acceso directo, RPC SECURITY DEFINER con search_path
-- vacío, rol validado en el servidor, EXECUTE solo authenticated; la tabla nueva no tiene privilegios
-- para anon, authenticated ni PUBLIC).
-- Reversión: ver supabase/tests/20261214_consultas_rendimiento_verificacion.sql (sección «Reversión»).
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── 1. Renovaciones: tabla estrecha de búsqueda ─────────────────────────────
create table if not exists public.posicion_uptime_renovaciones_busqueda (
  lote_id           uuid    not null references public.posicion_uptime_renovaciones_lotes (id) on delete cascade,
  fila              integer not null,
  fecha_vencimiento date,
  b_serie           text    not null default '',
  b_cliente         text    not null default '',
  b_economico       text    not null default '',
  b_placas          text    not null default '',
  b_vin             text    not null default '',
  b_ids             text    not null default '',
  b_todo            text    not null default '',
  constraint posicion_uptime_renovaciones_busqueda_pkey primary key (lote_id, fila)
);
comment on table public.posicion_uptime_renovaciones_busqueda is
  'Posicion-Uptime: datos de búsqueda de renovaciones (copia exacta de fecha y b_* de registros) para leer menos páginas.';
alter table public.posicion_uptime_renovaciones_busqueda enable row level security;
revoke all on table public.posicion_uptime_renovaciones_busqueda from public, anon, authenticated;

-- Copia de los lotes existentes (publicado y en preparación). Idempotente.
insert into public.posicion_uptime_renovaciones_busqueda
       (lote_id, fila, fecha_vencimiento, b_serie, b_cliente, b_economico, b_placas, b_vin, b_ids, b_todo)
select r.lote_id, r.fila, r.fecha_vencimiento, r.b_serie, r.b_cliente, r.b_economico, r.b_placas, r.b_vin, r.b_ids, r.b_todo
  from public.posicion_uptime_renovaciones_registros r
on conflict (lote_id, fila) do nothing;

create index if not exists posicion_uptime_renovaciones_busqueda_fecha
  on public.posicion_uptime_renovaciones_busqueda (lote_id, fecha_vencimiento, fila);
do $$
declare v_ns text;
begin
  select n.nspname into v_ns from pg_catalog.pg_opclass c join pg_catalog.pg_namespace n on n.oid = c.opcnamespace
   where c.opcname = 'gin_trgm_ops' limit 1;
  if v_ns is null then raise exception 'pg_trgm no está disponible'; end if;
  if to_regclass('public.posicion_uptime_renovaciones_busqueda_b_todo') is null then
    execute format('create index posicion_uptime_renovaciones_busqueda_b_todo on public.posicion_uptime_renovaciones_busqueda using gin (b_todo %I.gin_trgm_ops)', v_ns);
  end if;
end $$;
drop index if exists public.posicion_uptime_renovaciones_registros_b_todo;
drop index if exists public.posicion_uptime_renovaciones_registros_fecha;

-- ── 2. Histograma de fechas por lote ────────────────────────────────────────
alter table public.posicion_uptime_renovaciones_lotes add column if not exists fechas jsonb;
create or replace function public.posicion_uptime_renovaciones_histograma(p_lote uuid)
returns jsonb
language sql
stable
set search_path to ''
as $$
  select coalesce(jsonb_object_agg(x.f, x.n), '{}'::jsonb)
    from (select b.fecha_vencimiento::text as f, count(*) as n
            from public.posicion_uptime_renovaciones_busqueda b
           where b.lote_id = p_lote and b.fecha_vencimiento is not null
           group by b.fecha_vencimiento) x;
$$;
update public.posicion_uptime_renovaciones_lotes l
   set fechas = public.posicion_uptime_renovaciones_histograma(l.id)
 where l.estado = 'publicado';

-- ── 3. Renovaciones: búsqueda ───────────────────────────────────────────────
-- Mismo contrato y mismos resultados: indicadores sobre los registros que coinciden con el texto,
-- orden por grupo (1 vencidas: fecha desc · 2 vencen hoy · 3 vigentes: fecha asc · 4 sin fecha),
-- desempate por fila, 'coincide' con los índices de los campos que contienen el texto.
create or replace function public.posicion_uptime_renovaciones_buscar(
  p_texto text, p_campo text, p_hoy date, p_estado text, p_pagina integer, p_por_pagina integer)
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
as $$
declare
  v_lote   uuid;
  v_q      text;
  v_pat    text;
  v_col    text;
  v_idx    integer[];
  v_estado integer;
  v_c      bigint[] := array[0, 0, 0, 0]::bigint[];   -- vencidas, hoy, vigentes, sin fecha
  v_total  bigint;
  v_filas  integer[] := '{}';
  v_off    bigint;
  v_lim    integer;
  v_g      integer;
  v_cum    bigint;
  v_d      date;
  v_skip   bigint;
  v_part   integer[];
  v_n      integer;
  v_cf     integer;
  v_fechas jsonb;
  v_res    jsonb;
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

  select l.id, l.registros, l.con_fecha, l.fechas into v_lote, v_n, v_cf, v_fechas
    from public.posicion_uptime_renovaciones_lotes l where l.estado = 'publicado' limit 1;
  if v_lote is null then
    return jsonb_build_object('publicado', false);
  end if;

  v_q   := public.posicion_uptime_renovaciones_norm(p_texto);
  v_pat := '%' || replace(replace(replace(v_q, '\', '\\'), '%', '\%'), '_', '\_') || '%';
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
  v_off := (p_pagina - 1)::bigint * p_por_pagina;
  v_lim := p_por_pagina;

  if v_q = '' then
    -- Sin texto: indicadores con el histograma del lote (sin leer registros).
    if v_fechas is null then
      v_fechas := public.posicion_uptime_renovaciones_histograma(v_lote);
    end if;
    select array[coalesce(sum(x.n) filter (where x.f < p_hoy), 0), coalesce(sum(x.n) filter (where x.f = p_hoy), 0),
                 coalesce(sum(x.n) filter (where x.f > p_hoy), 0), (v_n - v_cf)::bigint]
      into v_c
      from (select e.key::date as f, e.value::bigint as n from jsonb_each_text(v_fechas) e) x;
    v_total := v_n;
    -- Página: se recorren los grupos en orden y, dentro de vencidas y vigentes, el histograma indica
    -- desde qué fecha empieza la página (solo se leen las entradas de índice necesarias).
    for v_g in 1..4 loop
      exit when v_lim <= 0;
      continue when v_estado <> 0 and v_g <> v_estado;
      if v_off >= v_c[v_g] then v_off := v_off - v_c[v_g]; continue; end if;
      v_part := null;
      if v_g = 1 then
        select x.f, x.cum - x.n into v_d, v_skip from (
          select e.key::date as f, e.value::bigint as n,
                 sum(e.value::bigint) over (order by e.key::date desc) as cum
            from jsonb_each_text(v_fechas) e where e.key::date < p_hoy) x
         where x.cum > v_off order by x.f desc limit 1;
        select array_agg(b.fila order by b.fecha_vencimiento desc, b.fila) into v_part
          from (select b.fila, b.fecha_vencimiento from public.posicion_uptime_renovaciones_busqueda b
                 where b.lote_id = v_lote and b.fecha_vencimiento <= v_d
                 order by b.fecha_vencimiento desc, b.fila limit v_lim offset (v_off - v_skip)) b;
      elsif v_g = 3 then
        select x.f, x.cum - x.n into v_d, v_skip from (
          select e.key::date as f, e.value::bigint as n,
                 sum(e.value::bigint) over (order by e.key::date) as cum
            from jsonb_each_text(v_fechas) e where e.key::date > p_hoy) x
         where x.cum > v_off order by x.f limit 1;
        select array_agg(b.fila order by b.fecha_vencimiento, b.fila) into v_part
          from (select b.fila, b.fecha_vencimiento from public.posicion_uptime_renovaciones_busqueda b
                 where b.lote_id = v_lote and b.fecha_vencimiento >= v_d
                 order by b.fecha_vencimiento, b.fila limit v_lim offset (v_off - v_skip)) b;
      elsif v_g = 2 then
        select array_agg(b.fila order by b.fila) into v_part
          from (select b.fila from public.posicion_uptime_renovaciones_busqueda b
                 where b.lote_id = v_lote and b.fecha_vencimiento = p_hoy
                 order by b.fila limit v_lim offset v_off) b;
      else
        select array_agg(b.fila order by b.fila) into v_part
          from (select b.fila from public.posicion_uptime_renovaciones_busqueda b
                 where b.lote_id = v_lote and b.fecha_vencimiento is null
                 order by b.fila limit v_lim offset v_off) b;
      end if;
      v_part := coalesce(v_part, '{}');
      v_filas := v_filas || v_part;
      v_lim := v_lim - coalesce(array_length(v_part, 1), 0);
      v_off := 0;
    end loop;
  else
    -- Con texto: una sola lectura de la tabla estrecha (índice trigram de b_todo y confirmación en
    -- la columna del campo elegido); indicadores y página sobre las filas que coinciden.
    execute format($q$
      with m as materialized (
        select b.fila, b.fecha_vencimiento as f,
               case when b.fecha_vencimiento is null then 4 when b.fecha_vencimiento < $2 then 1
                    when b.fecha_vencimiento = $2 then 2 else 3 end as g
          from public.posicion_uptime_renovaciones_busqueda b
         where b.lote_id = $1 and b.b_todo like $3 and b.%I like $3
      )
      select array[count(*) filter (where g = 1), count(*) filter (where g = 2),
                   count(*) filter (where g = 3), count(*) filter (where g = 4)]::bigint[],
             count(*),
             (select coalesce(array_agg(p.fila order by p.g, p.o1 desc, p.o3, p.fila), '{}') from (
                select m.fila, m.g, case when m.g = 1 then m.f end as o1, case when m.g = 3 then m.f end as o3
                  from m where $4 = 0 or m.g = $4
                 order by m.g, case when m.g = 1 then m.f end desc, case when m.g = 3 then m.f end, m.fila
                 limit $5 offset $6) p)
        from m
    $q$, v_col)
    into v_c, v_total, v_filas
    using v_lote, p_hoy, v_pat, v_estado, p_por_pagina, v_off;
  end if;

  select jsonb_build_object(
           'publicado', true,
           'total', v_total, 'vencidas', v_c[1], 'hoy', v_c[2], 'vigentes', v_c[3], 'sin_fecha', v_c[4],
           'filtrados', case v_estado when 0 then v_total else v_c[v_estado] end,
           'registros', coalesce((
             select jsonb_agg(jsonb_build_object(
                      'fila', r.fila, 'fecha', r.fecha_vencimiento, 'campos', r.campos,
                      'coincide', case when v_q = '' then '[]'::jsonb else coalesce((
                        select jsonb_agg(i order by o)
                          from unnest(v_idx) with ordinality as x(i, o)
                         where public.posicion_uptime_renovaciones_norm(r.campos ->> i) like v_pat), '[]'::jsonb) end)
                    order by k.o)
               from unnest(v_filas) with ordinality as k(fila, o)
               join public.posicion_uptime_renovaciones_registros r on r.lote_id = v_lote and r.fila = k.fila), '[]'::jsonb))
    into v_res;
  return v_res;
end;
$$;

-- ── 4. Renovaciones: escritura en ambas tablas (idempotente) ────────────────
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
      ) x
    on conflict (lote_id, fila) do nothing;
    get diagnostics v_count = row_count;
  exception
    when check_violation or not_null_violation
      or invalid_text_representation or numeric_value_out_of_range
      or invalid_datetime_format or datetime_field_overflow then
      raise exception 'PU_RENOVACIONES_INVALID_ROWS' using errcode = '22023';
  end;

  if exists (select 1 from public.posicion_uptime_renovaciones_registros r
              where r.lote_id = p_lote_id and r.fila > v_max) then
    raise exception 'PU_RENOVACIONES_INVALID_ROWS' using errcode = '22023';
  end if;
  if v_count < jsonb_array_length(p_registros) and exists (select 1 from jsonb_array_elements(p_registros) e
               join public.posicion_uptime_renovaciones_registros r
                 on r.lote_id = p_lote_id and r.fila = (e ->> 'n')::integer
              where r.campos <> e -> 'c' or r.fecha_vencimiento is distinct from (e ->> 'f')::date) then
    raise exception 'PU_RENOVACIONES_ROW_MISMATCH' using errcode = '22023';
  end if;
  -- Datos de búsqueda: copia exacta de las filas enviadas (también las que ya existían, por si un
  -- envío anterior a esta migración guardó solo la tabla de registros).
  insert into public.posicion_uptime_renovaciones_busqueda
         (lote_id, fila, fecha_vencimiento, b_serie, b_cliente, b_economico, b_placas, b_vin, b_ids, b_todo)
  select r.lote_id, r.fila, r.fecha_vencimiento, r.b_serie, r.b_cliente, r.b_economico, r.b_placas, r.b_vin, r.b_ids, r.b_todo
    from public.posicion_uptime_renovaciones_registros r
   where r.lote_id = p_lote_id
     and r.fila in (select (e ->> 'n')::integer from jsonb_array_elements(p_registros) e)
  on conflict (lote_id, fila) do nothing;

  update public.posicion_uptime_renovaciones_lotes l set actualizado_en = now() where l.id = p_lote_id;
  return v_count;
end;
$$;

-- ── 5. Renovaciones: publicación (completa en ambas tablas) + histograma ────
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
  v_n integer; v_f integer; c_n integer; c_f integer; c_min integer; c_max integer; b_n integer; b_f integer;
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
  select count(*), count(r.fecha_vencimiento), min(r.fila), max(r.fila) into c_n, c_f, c_min, c_max
    from public.posicion_uptime_renovaciones_registros r where r.lote_id = p_lote_id;
  if c_n <> v_n or c_min is distinct from 1 or c_max is distinct from v_n or c_f <> v_f then
    raise exception 'PU_RENOVACIONES_INCOMPLETE' using errcode = '22023';
  end if;
  -- Datos de búsqueda completos (misma cantidad de filas y de fechas).
  select count(*), count(b.fecha_vencimiento) into b_n, b_f
    from public.posicion_uptime_renovaciones_busqueda b where b.lote_id = p_lote_id;
  if b_n <> v_n or b_f <> v_f then
    raise exception 'PU_RENOVACIONES_INCOMPLETE' using errcode = '22023';
  end if;

  delete from public.posicion_uptime_renovaciones_lotes l where l.estado = 'publicado';
  update public.posicion_uptime_renovaciones_lotes l
     set estado = 'publicado', publicado_en = now(), actualizado_en = now(),
         fechas = public.posicion_uptime_renovaciones_histograma(p_lote_id)
   where l.id = p_lote_id;

  return query
    select l.id, l.archivo, l.registros, l.con_fecha, l.registros - l.con_fecha, l.encabezados,
           l.publicado_en, l.cargado_por_email
      from public.posicion_uptime_renovaciones_lotes l
     where l.id = p_lote_id;
end;
$$;

-- ── 6. Accesorios: catálogo completo sin recorrer registros ─────────────────
create or replace function public.posicion_uptime_accesorios_buscar(
  p_texto text, p_campo text, p_accesorio text, p_estado text, p_aplicabilidad text, p_posicion text,
  p_pagina integer, p_por_pagina integer)
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
as $$
declare
  v_lote uuid;
  v_l    public.posicion_uptime_accesorios_lotes%rowtype;
  v_q    text := public.posicion_uptime_accesorios_norm(p_texto);
  v_pat  text;
  v_idx  integer[];
  v_mapa jsonb;
  v_res  jsonb;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin', 'user') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if p_pagina is null or p_pagina < 1 or p_pagina > 100000 or p_por_pagina is null or p_por_pagina not between 1 and 100 then
    raise exception 'PU_ACCESORIOS_INVALID_QUERY' using errcode = '22023';
  end if;
  select * into v_l from public.posicion_uptime_accesorios_lotes l where l.estado = 'publicado' limit 1;
  if not found then return jsonb_build_object('publicado', false); end if;
  v_lote := v_l.id;
  v_mapa := public.posicion_uptime_accesorios_mapa(v_lote);
  v_pat := '%' || replace(replace(replace(v_q, '\', '\\'), '%', '\%'), '_', '\_') || '%';
  v_idx := case p_campo when 'cliente' then array[1] when 'id_cliente' then array[0] when 'economico' then array[2]
                        when 'asset' then array[3] else array[1, 0, 2, 3] end;

  if v_q = '' and p_campo = 'todos' and p_accesorio = 'todos' and p_estado = 'todos'
     and p_aplicabilidad = 'todos' and p_posicion = 'todos' and v_l.clientes is not null then
    -- Catálogo completo: indicadores calculados al publicar; filas 1..registros continuas, así que
    -- la página es un rango de la llave.
    select jsonb_build_object('publicado', true, 'total', v_l.registros, 'clientes', v_l.clientes,
             'pos_habilitada', v_l.pos_habilitada, 'pos_deshabilitada', v_l.pos_deshabilitada,
             'pos_sin_dato', v_l.registros - v_l.pos_habilitada - v_l.pos_deshabilitada,
             'registros', coalesce((
               select jsonb_agg(jsonb_build_object('fila', r.fila, 'campos', r.campos,
                        'clases', public.posicion_uptime_accesorios_clases(r.campos, v_mapa), 'coincide', '[]'::jsonb)
                      order by r.fila)
                 from public.posicion_uptime_accesorios_registros r
                where r.lote_id = v_lote
                  and r.fila between (p_pagina - 1) * p_por_pagina + 1 and p_pagina * p_por_pagina), '[]'::jsonb))
      into v_res;
    return v_res;
  end if;

  with m as (
    select * from public.posicion_uptime_accesorios_filtrar(v_lote, p_texto, p_campo, p_accesorio, p_estado, p_aplicabilidad, p_posicion)
  ),
  cnt as (
    select count(*) as total, count(distinct m.id_cliente) as clientes,
           count(*) filter (where m.posicion = 'habilitada') as hab,
           count(*) filter (where m.posicion = 'deshabilitada') as des,
           count(*) filter (where m.posicion = 'sin_dato') as sin
      from m
  ),
  pag as (select m.fila from m order by m.fila limit p_por_pagina offset (p_pagina - 1) * p_por_pagina)
  select jsonb_build_object('publicado', true, 'total', c.total, 'clientes', c.clientes,
           'pos_habilitada', c.hab, 'pos_deshabilitada', c.des, 'pos_sin_dato', c.sin,
           'registros', coalesce((
             select jsonb_agg(jsonb_build_object('fila', r.fila, 'campos', r.campos,
                      'clases', public.posicion_uptime_accesorios_clases(r.campos, v_mapa),
                      'coincide', case when v_q = '' then '[]'::jsonb else coalesce((
                        select jsonb_agg(i order by o) from unnest(v_idx) with ordinality x(i, o)
                         where public.posicion_uptime_accesorios_norm(r.campos ->> i) like v_pat), '[]'::jsonb) end)
                    order by r.fila)
               from pag p join public.posicion_uptime_accesorios_registros r on r.lote_id = v_lote and r.fila = p.fila), '[]'::jsonb))
    into v_res
    from cnt c;
  return v_res;
end;
$$;

-- ── 7. Permisos (las funciones reemplazadas conservan los suyos; se reafirman) ──
revoke all on function public.posicion_uptime_renovaciones_histograma(uuid) from public, anon, authenticated;
revoke all on function public.posicion_uptime_renovaciones_buscar(text, text, date, text, integer, integer) from public, anon;
revoke all on function public.posicion_uptime_renovaciones_agregar(uuid, jsonb) from public, anon;
revoke all on function public.posicion_uptime_renovaciones_publicar(uuid) from public, anon;
revoke all on function public.posicion_uptime_accesorios_buscar(text, text, text, text, text, text, integer, integer) from public, anon;
grant execute on function public.posicion_uptime_renovaciones_buscar(text, text, date, text, integer, integer) to authenticated;
grant execute on function public.posicion_uptime_renovaciones_agregar(uuid, jsonb) to authenticated;
grant execute on function public.posicion_uptime_renovaciones_publicar(uuid) to authenticated;
grant execute on function public.posicion_uptime_accesorios_buscar(text, text, text, text, text, text, integer, integer) to authenticated;

commit;
analyze public.posicion_uptime_renovaciones_busqueda;
