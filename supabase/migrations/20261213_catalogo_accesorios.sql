-- ════════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · Identificar accesorios instalados (Reporte de dispositivos por unidad)
-- Migración INCREMENTAL para ejecutar MANUALMENTE en Supabase → SQL Editor.
-- Requiere 20261209_catalogo_imei.sql (reutiliza, sin modificarla, la función
-- public.posicion_uptime_current_role()). No modifica objetos de otros módulos.
--
-- Fuente: Excel «Reporte de dispositivos por unidad.xlsx», 17 columnas:
--   0 id_cliente · 1 nombre_cliente · 2 unidad_econÓmico · 3 id_asset · 4 position_enabled
--   5 buzzer_sensor_main_device · 6 buzzer_sensor_core · 7 voice_kit_addon
--   8 paro_de_motor_sensor_main_device · 9 paro_de_motor_sensor_core
--   10 asistencia_sensor_main_device · 11 asistencia_sensor_core
--   12 pánico_sensor_main_device · 13 pánico_sensor_core
--   14 antitamper_sensor_main_device · 15 antitamper_sensor_core · 16 satelital_addon
--
-- Registros: cada fila del Excel es un registro (lote_id, fila). No hay clave por cliente ni
-- por económico: se conservan los económicos repetidos. Los 17 valores originales se guardan
-- como texto en un arreglo jsonb (campos); los b_* son auxiliares de búsqueda calculados en el
-- servidor.
--
-- Clasificación de estados (PROVISIONAL y centralizada): public.posicion_uptime_accesorios_clasificar
-- traduce cada valor original a (aplicabilidad, instalación). Se usa para la búsqueda, los
-- filtros, las fichas y la exportación. Para cambiar las reglas basta reemplazar esa función
-- (create or replace) en una migración posterior; los datos no cambian.
--
-- Carga reanudable (mismo patrón que 20261212_renovaciones_carga_reanudable.sql): lotes con
-- huella SHA-256, escritura por bloques idempotente, avance, publicación atómica con validación
-- de continuidad y conservación de la versión anterior ante cualquier error.
--
-- Seguridad: RLS activado sin políticas (sin acceso directo a las tablas); toda lectura y
-- escritura pasa por RPC SECURITY DEFINER con search_path vacío y rol validado en el servidor.
-- Consulta: superadmin, admin y user activos. Carga, publicación y eliminación: superadmin y admin.
-- ════════════════════════════════════════════════════════════════════════════
begin;

create schema if not exists extensions;
create extension if not exists pg_trgm with schema extensions;

-- ── 1. Tablas ───────────────────────────────────────────────────────────────
create table public.posicion_uptime_accesorios_lotes (
  id                uuid        primary key default gen_random_uuid(),
  estado            text        not null default 'preparacion',
  archivo           text        not null,
  registros         integer     not null,
  encabezados       jsonb       not null,
  huella            text,
  valores           jsonb       not null default '[]'::jsonb,   -- valores distintos de los 12 accesorios
  clientes          integer,
  pos_habilitada    integer,
  pos_deshabilitada integer,
  cargado_por       uuid        not null,
  cargado_por_email text        not null,
  creado_en         timestamptz not null default now(),
  actualizado_en    timestamptz not null default now(),
  publicado_en      timestamptz,
  constraint posicion_uptime_accesorios_lotes_estado_check check (estado in ('preparacion', 'publicado')),
  constraint posicion_uptime_accesorios_lotes_archivo_check check (length(btrim(archivo)) between 1 and 255),
  constraint posicion_uptime_accesorios_lotes_registros_check check (registros between 1 and 300000),
  constraint posicion_uptime_accesorios_lotes_encabezados_check check (
    jsonb_typeof(encabezados) = 'array' and jsonb_array_length(encabezados) = 17),
  constraint posicion_uptime_accesorios_lotes_huella_check check (huella is null or huella ~ '^[0-9a-f]{64}$'),
  constraint posicion_uptime_accesorios_lotes_valores_check check (jsonb_typeof(valores) = 'array')
);
create unique index posicion_uptime_accesorios_lotes_un_publicado
  on public.posicion_uptime_accesorios_lotes (estado) where estado = 'publicado';

create table public.posicion_uptime_accesorios_registros (
  lote_id      uuid    not null references public.posicion_uptime_accesorios_lotes (id) on delete cascade,
  fila         integer not null,
  campos       jsonb   not null,
  b_cliente    text    not null default '',
  b_id_cliente text    not null default '',
  b_economico  text    not null default '',
  b_asset      text    not null default '',
  b_todo       text    not null default '',
  constraint posicion_uptime_accesorios_registros_pkey primary key (lote_id, fila),
  constraint posicion_uptime_accesorios_registros_fila_check check (fila >= 1),
  constraint posicion_uptime_accesorios_registros_campos_check check (
    jsonb_typeof(campos) = 'array' and jsonb_array_length(campos) = 17)
);

-- Un solo índice trigram (b_todo contiene cliente, ID cliente, económico e ID Asset); la búsqueda
-- por campo usa este índice y confirma con la columna del campo.
do $$
declare v_ns text;
begin
  select n.nspname into v_ns from pg_catalog.pg_opclass c join pg_catalog.pg_namespace n on n.oid = c.opcnamespace
   where c.opcname = 'gin_trgm_ops' limit 1;
  if v_ns is null then raise exception 'pg_trgm no está disponible'; end if;
  execute format('create index posicion_uptime_accesorios_registros_b_todo on public.posicion_uptime_accesorios_registros using gin (b_todo %I.gin_trgm_ops)', v_ns);
end $$;

comment on table public.posicion_uptime_accesorios_lotes is
  'Posicion-Uptime: versiones del Reporte de dispositivos por unidad (Identificar accesorios instalados). Solo una publicada.';
comment on table public.posicion_uptime_accesorios_registros is
  'Posicion-Uptime: un registro por fila del Excel; campos = 17 valores originales; b_* = auxiliares de búsqueda.';

alter table public.posicion_uptime_accesorios_lotes     enable row level security;
alter table public.posicion_uptime_accesorios_registros enable row level security;
revoke all on table public.posicion_uptime_accesorios_lotes     from public, anon, authenticated;
revoke all on table public.posicion_uptime_accesorios_registros from public, anon, authenticated;

-- ── 2. Funciones auxiliares (sin EXECUTE para clientes) ─────────────────────
create or replace function public.posicion_uptime_accesorios_norm(p text)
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

-- CLASIFICACIÓN PROVISIONAL (única fuente de las reglas). Valor original → (aplicabilidad, instalación)
--   aplicabilidad: aplica | no_aplica | sin_informacion
--   instalación:   instalado | no_instalado | desinstalado | no_aplica | sin_identificar | por_clasificar
-- Reglas vigentes:
--   «NOT FOUND SENSOR» / «NOT FOUND ADDON»      → sin_informacion / sin_identificar
--   descripción final «No aplica»               → no_aplica / no_aplica
--   descripción final «Instalado»               → aplica / instalado
--   descripción final «No instalado»            → aplica / no_instalado
--   descripción final «Desinstalado»            → aplica / desinstalado
--   vacío o desconocido                         → sin_informacion / por_clasificar
-- La descripción final es el texto después de la última coma («E2, status:1, No instalado»),
-- sin distinguir mayúsculas ni acentos. El número de status y los códigos (S1, S2, E2, E3, E4…)
-- NO se interpretan; se conservan en el valor original.
create or replace function public.posicion_uptime_accesorios_clasificar(p_valor text, out aplicabilidad text, out instalacion text)
language plpgsql
immutable
parallel safe
set search_path to ''
as $$
declare
  v text := public.posicion_uptime_accesorios_norm(p_valor);
  d text;
begin
  if v in ('not found sensor', 'not found addon') then
    aplicabilidad := 'sin_informacion'; instalacion := 'sin_identificar'; return;
  end if;
  d := pg_catalog.btrim(pg_catalog.regexp_replace(v, '^.*,', ''));
  d := pg_catalog.regexp_replace(d, '\s+', ' ', 'g');
  if d = 'no aplica' then aplicabilidad := 'no_aplica'; instalacion := 'no_aplica';
  elsif d = 'instalado' then aplicabilidad := 'aplica'; instalacion := 'instalado';
  elsif d = 'no instalado' then aplicabilidad := 'aplica'; instalacion := 'no_instalado';
  elsif d = 'desinstalado' then aplicabilidad := 'aplica'; instalacion := 'desinstalado';
  else aplicabilidad := 'sin_informacion'; instalacion := 'por_clasificar';
  end if;
end;
$$;

create or replace function public.posicion_uptime_accesorios_lote_publicado()
returns uuid
language sql
stable
security definer
set search_path to ''
as $$
  select l.id from public.posicion_uptime_accesorios_lotes l where l.estado = 'publicado' limit 1;
$$;

-- Filas del lote que cumplen los filtros. Compartida por buscar() y exportar() para que la
-- exportación respete exactamente los mismos filtros que la consulta.
--   p_campo: todos | cliente | id_cliente | economico | asset
--   p_accesorio: todos | buzzer_md | buzzer_core | voice_kit | paro_md | paro_core | asistencia_md |
--                asistencia_core | panico_md | panico_core | antitamper_md | antitamper_core | satelital
--   p_estado: todos | instalado | no_instalado | desinstalado | no_aplica | sin_identificar (incluye por_clasificar)
--   p_aplicabilidad: todos | aplica | no_aplica | sin_informacion
--   p_posicion: todos | habilitada | deshabilitada | sin_dato
create or replace function public.posicion_uptime_accesorios_filtrar(
  p_lote uuid, p_texto text, p_campo text, p_accesorio text, p_estado text, p_aplicabilidad text, p_posicion text,
  p_despues_de integer default 0)
returns table (fila integer, id_cliente text, posicion text)
language plpgsql
stable
security definer
set search_path to ''
as $$
declare
  v_q   text := public.posicion_uptime_accesorios_norm(p_texto);
  v_pat text;
  v_col text;
  v_idx integer[];
  v_val text[];
begin
  if p_campo is null or p_campo not in ('todos', 'cliente', 'id_cliente', 'economico', 'asset')
     or p_accesorio is null or p_accesorio not in ('todos', 'buzzer_md', 'buzzer_core', 'voice_kit', 'paro_md', 'paro_core',
          'asistencia_md', 'asistencia_core', 'panico_md', 'panico_core', 'antitamper_md', 'antitamper_core', 'satelital')
     or p_estado is null or p_estado not in ('todos', 'instalado', 'no_instalado', 'desinstalado', 'no_aplica', 'sin_identificar')
     or p_aplicabilidad is null or p_aplicabilidad not in ('todos', 'aplica', 'no_aplica', 'sin_informacion')
     or p_posicion is null or p_posicion not in ('todos', 'habilitada', 'deshabilitada', 'sin_dato')
     or length(coalesce(p_texto, '')) > 200 then
    raise exception 'PU_ACCESORIOS_INVALID_QUERY' using errcode = '22023';
  end if;
  v_pat := '%' || replace(replace(replace(v_q, '\', '\\'), '%', '\%'), '_', '\_') || '%';
  v_col := case p_campo when 'cliente' then 'b_cliente' when 'id_cliente' then 'b_id_cliente'
                        when 'economico' then 'b_economico' when 'asset' then 'b_asset' else 'b_todo' end;
  v_idx := case p_accesorio
             when 'buzzer_md' then array[5] when 'buzzer_core' then array[6] when 'voice_kit' then array[7]
             when 'paro_md' then array[8] when 'paro_core' then array[9] when 'asistencia_md' then array[10]
             when 'asistencia_core' then array[11] when 'panico_md' then array[12] when 'panico_core' then array[13]
             when 'antitamper_md' then array[14] when 'antitamper_core' then array[15] when 'satelital' then array[16]
             else array[5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16] end;
  -- Filtro por estado: valores originales (de esta versión) cuya clasificación coincide.
  if p_estado <> 'todos' or p_aplicabilidad <> 'todos' then
    select coalesce(array_agg(v.x), '{}') into v_val
      from public.posicion_uptime_accesorios_lotes l, jsonb_array_elements_text(l.valores) v(x),
           lateral public.posicion_uptime_accesorios_clasificar(v.x) c
     where l.id = p_lote
       and (p_estado = 'todos' or c.instalacion = p_estado or (p_estado = 'sin_identificar' and c.instalacion = 'por_clasificar'))
       and (p_aplicabilidad = 'todos' or c.aplicabilidad = p_aplicabilidad);
  end if;
  return query execute format($q$
    select r.fila, r.campos ->> 0,
           case pg_catalog.lower(pg_catalog.btrim(coalesce(r.campos ->> 4, ''))) when 'true' then 'habilitada'
                when 'false' then 'deshabilitada' else 'sin_dato' end
      from public.posicion_uptime_accesorios_registros r
     where r.lote_id = $1 and r.fila > $7
       and ($2 = '' or (r.b_todo like $3 and r.%I like $3))
       and ($4::text[] is null or exists (select 1 from unnest($5::integer[]) i where r.campos ->> i = any($4::text[])))
       and ($6 = 'todos' or case pg_catalog.lower(pg_catalog.btrim(coalesce(r.campos ->> 4, ''))) when 'true' then 'habilitada'
                when 'false' then 'deshabilitada' else 'sin_dato' end = $6)
  $q$, v_col)
  using p_lote, v_q, v_pat, v_val, v_idx, p_posicion, coalesce(p_despues_de, 0);
end;
$$;

-- Clasificación de los valores distintos de una versión: { valor original: [aplicabilidad, instalación] }.
-- Se calcula una vez por consulta (unas decenas de valores) en lugar de clasificar cada celda.
create or replace function public.posicion_uptime_accesorios_mapa(p_lote uuid)
returns jsonb
language sql
stable
security definer
set search_path to ''
as $$
  select coalesce(jsonb_object_agg(v.x, jsonb_build_array(c.aplicabilidad, c.instalacion)), '{}'::jsonb)
    from public.posicion_uptime_accesorios_lotes l, jsonb_array_elements_text(l.valores) v(x),
         lateral public.posicion_uptime_accesorios_clasificar(v.x) c
   where l.id = p_lote;
$$;

-- Clasificación de los 12 accesorios de un registro: [[aplicabilidad, instalación], ...], con el mapa
-- de la versión (y la función de clasificación para cualquier valor que no esté en el mapa).
create or replace function public.posicion_uptime_accesorios_clases(p_campos jsonb, p_mapa jsonb)
returns jsonb
language sql
immutable
set search_path to ''
as $$
  select jsonb_agg(coalesce(p_mapa -> (p_campos ->> i),
           (select jsonb_build_array(c.aplicabilidad, c.instalacion) from public.posicion_uptime_accesorios_clasificar(p_campos ->> i) c)) order by i)
    from generate_series(5, 16) i;
$$;

-- ── 3. RPC de consulta ──────────────────────────────────────────────────────
create or replace function public.posicion_uptime_accesorios_info()
returns table (lote_id uuid, archivo text, registros integer, clientes integer, pos_habilitada integer,
               pos_deshabilitada integer, encabezados jsonb, publicado_en timestamptz, publicado_por text)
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
    select l.id, l.archivo, l.registros, l.clientes, l.pos_habilitada, l.pos_deshabilitada, l.encabezados,
           l.publicado_en, l.cargado_por_email
      from public.posicion_uptime_accesorios_lotes l where l.estado = 'publicado';
end;
$$;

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
  v_lote := public.posicion_uptime_accesorios_lote_publicado();
  if v_lote is null then return jsonb_build_object('publicado', false); end if;
  v_mapa := public.posicion_uptime_accesorios_mapa(v_lote);
  v_pat := '%' || replace(replace(replace(v_q, '\', '\\'), '%', '\%'), '_', '\_') || '%';
  v_idx := case p_campo when 'cliente' then array[1] when 'id_cliente' then array[0] when 'economico' then array[2]
                        when 'asset' then array[3] else array[1, 0, 2, 3] end;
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

-- Exportación por bloques: registros que cumplen los filtros con fila > p_despues_de, en orden de
-- fila (paginación por llave, sin saltos ni repetidos), hasta p_limite (1..5000).
create or replace function public.posicion_uptime_accesorios_exportar(
  p_texto text, p_campo text, p_accesorio text, p_estado text, p_aplicabilidad text, p_posicion text,
  p_despues_de integer, p_limite integer)
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
as $$
declare
  v_lote uuid;
  v_mapa jsonb;
  v_res  jsonb;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin', 'user') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if p_despues_de is null or p_despues_de < 0 or p_limite is null or p_limite not between 1 and 5000 then
    raise exception 'PU_ACCESORIOS_INVALID_QUERY' using errcode = '22023';
  end if;
  v_lote := public.posicion_uptime_accesorios_lote_publicado();
  if v_lote is null then return jsonb_build_object('publicado', false); end if;
  v_mapa := public.posicion_uptime_accesorios_mapa(v_lote);
  with m as (
    select f.fila from public.posicion_uptime_accesorios_filtrar(v_lote, p_texto, p_campo, p_accesorio, p_estado, p_aplicabilidad, p_posicion, p_despues_de) f
     order by f.fila limit p_limite
  )
  select jsonb_build_object('publicado', true, 'lote_id', v_lote,
           'registros', coalesce(jsonb_agg(jsonb_build_object('fila', r.fila, 'campos', r.campos,
                          'clases', public.posicion_uptime_accesorios_clases(r.campos, v_mapa)) order by r.fila), '[]'::jsonb),
           'ultima_fila', max(r.fila))
    into v_res
    from m join public.posicion_uptime_accesorios_registros r on r.lote_id = v_lote and r.fila = m.fila;
  return v_res;
end;
$$;

-- ── 4. RPC de carga reanudable (superadmin y admin) ─────────────────────────
create or replace function public.posicion_uptime_accesorios_iniciar(
  p_archivo text, p_registros integer, p_encabezados jsonb, p_huella text)
returns uuid
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_uid uuid := auth.uid(); v_email text; v_f text := btrim(coalesce(p_archivo, '')); v_id uuid;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if length(v_f) not between 1 and 255 or p_registros is null or p_registros not between 1 and 300000
     or p_encabezados is null or jsonb_typeof(p_encabezados) <> 'array' or jsonb_array_length(p_encabezados) <> 17
     or exists (select 1 from jsonb_array_elements(p_encabezados) e where jsonb_typeof(e) <> 'string' or length(e #>> '{}') > 255)
     or (p_huella is not null and p_huella !~ '^[0-9a-f]{64}$') then
    raise exception 'PU_ACCESORIOS_INVALID_UPLOAD' using errcode = '22023';
  end if;
  select u.email into v_email from public.app_users u where u.auth_user_id = v_uid;
  -- Una carga nueva reemplaza la carga en preparación propia; las ajenas se limpian tras 24 h sin actividad.
  delete from public.posicion_uptime_accesorios_lotes l
   where l.estado = 'preparacion' and (l.cargado_por = v_uid or l.actualizado_en < now() - interval '24 hours');
  insert into public.posicion_uptime_accesorios_lotes (estado, archivo, registros, encabezados, huella, cargado_por, cargado_por_email)
  values ('preparacion', v_f, p_registros, p_encabezados, p_huella, v_uid, v_email)
  returning id into v_id;
  return v_id;
end;
$$;

-- p_registros: [{ "n": fila (1..registros), "c": [17 textos] }, ...] (1..2000). Idempotente: una fila ya
-- guardada con el mismo contenido se omite; con otro contenido se rechaza (PU_ACCESORIOS_ROW_MISMATCH).
create or replace function public.posicion_uptime_accesorios_agregar(p_lote_id uuid, p_registros jsonb)
returns integer
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_max integer; v_count integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  select l.registros into v_max from public.posicion_uptime_accesorios_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid()
   for update;
  if not found then raise exception 'PU_ACCESORIOS_UPLOAD_NOT_FOUND' using errcode = 'P0002'; end if;
  if p_registros is null or jsonb_typeof(p_registros) <> 'array' or jsonb_array_length(p_registros) not between 1 and 2000
     or exists (
       select 1 from jsonb_array_elements(p_registros) e
        where jsonb_typeof(e) <> 'object' or jsonb_typeof(e -> 'n') <> 'number'
           or jsonb_typeof(e -> 'c') is distinct from 'array' or jsonb_array_length(e -> 'c') <> 17
           or exists (select 1 from jsonb_array_elements(e -> 'c') v where jsonb_typeof(v) <> 'string' or length(v #>> '{}') > 2000)
           or not exists (select 1 from jsonb_array_elements_text(e -> 'c') v where btrim(v) <> '')) then
    raise exception 'PU_ACCESORIOS_INVALID_ROWS' using errcode = '22023';
  end if;
  begin
    insert into public.posicion_uptime_accesorios_registros (lote_id, fila, campos, b_cliente, b_id_cliente, b_economico, b_asset, b_todo)
    select p_lote_id, x.n, x.c, x.cli, x.idc, x.eco, x.ast, concat_ws(chr(31), x.cli, x.idc, x.eco, x.ast)
      from (select (e ->> 'n')::integer as n, e -> 'c' as c,
                   public.posicion_uptime_accesorios_norm(e -> 'c' ->> 1) as cli,
                   public.posicion_uptime_accesorios_norm(e -> 'c' ->> 0) as idc,
                   public.posicion_uptime_accesorios_norm(e -> 'c' ->> 2) as eco,
                   public.posicion_uptime_accesorios_norm(e -> 'c' ->> 3) as ast
              from jsonb_array_elements(p_registros) e) x
    on conflict (lote_id, fila) do nothing;
    get diagnostics v_count = row_count;
  exception when check_violation or not_null_violation or invalid_text_representation or numeric_value_out_of_range then
    raise exception 'PU_ACCESORIOS_INVALID_ROWS' using errcode = '22023';
  end;
  if exists (select 1 from public.posicion_uptime_accesorios_registros r where r.lote_id = p_lote_id and r.fila > v_max) then
    raise exception 'PU_ACCESORIOS_INVALID_ROWS' using errcode = '22023';
  end if;
  if v_count < jsonb_array_length(p_registros) and exists (
       select 1 from jsonb_array_elements(p_registros) e
         join public.posicion_uptime_accesorios_registros r on r.lote_id = p_lote_id and r.fila = (e ->> 'n')::integer
        where r.campos <> e -> 'c') then
    raise exception 'PU_ACCESORIOS_ROW_MISMATCH' using errcode = '22023';
  end if;
  -- Valores distintos de los accesorios (para filtrar por estado sin recorrer la clasificación por fila).
  update public.posicion_uptime_accesorios_lotes l
     set valores = (select coalesce(jsonb_agg(distinct v.x), '[]'::jsonb)
                      from (select jsonb_array_elements_text(l.valores) x
                            union
                            select e -> 'c' ->> i from jsonb_array_elements(p_registros) e, generate_series(5, 16) i) v),
         actualizado_en = now()
   where l.id = p_lote_id;
  return v_count;
end;
$$;

create or replace function public.posicion_uptime_accesorios_avance(p_lote_id uuid)
returns table (lote_id uuid, archivo text, registros integer, huella text, creado_en timestamptz, actualizado_en timestamptz,
               cargados integer, primera_pendiente integer, completo boolean)
language plpgsql
stable
security definer
set search_path to ''
as $$
#variable_conflict use_column
declare v_l public.posicion_uptime_accesorios_lotes%rowtype; v_n integer; v_max integer; v_p integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  select * into v_l from public.posicion_uptime_accesorios_lotes l
   where l.estado = 'preparacion' and l.cargado_por = auth.uid() and (p_lote_id is null or l.id = p_lote_id)
   order by l.actualizado_en desc limit 1;
  if not found then return; end if;
  select count(*), coalesce(max(r.fila), 0) into v_n, v_max from public.posicion_uptime_accesorios_registros r where r.lote_id = v_l.id;
  if v_n = v_max then
    v_p := case when v_max >= v_l.registros then null else v_max + 1 end;
  else
    select min(g) into v_p from generate_series(1, v_l.registros) g
     where not exists (select 1 from public.posicion_uptime_accesorios_registros r where r.lote_id = v_l.id and r.fila = g);
  end if;
  return query select v_l.id, v_l.archivo, v_l.registros, v_l.huella, v_l.creado_en, v_l.actualizado_en, v_n, v_p,
                      (v_n = v_l.registros and v_p is null);
end;
$$;

create or replace function public.posicion_uptime_accesorios_publicar(p_lote_id uuid)
returns table (lote_id uuid, archivo text, registros integer, clientes integer, pos_habilitada integer,
               pos_deshabilitada integer, encabezados jsonb, publicado_en timestamptz, publicado_por text)
language plpgsql
volatile
security definer
set search_path to ''
as $$
#variable_conflict use_column
declare v_n integer; c_n integer; c_min integer; c_max integer; c_cli integer; c_hab integer; c_des integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_accesorios_catalogo'));
  select l.registros into v_n from public.posicion_uptime_accesorios_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid() for update;
  if not found then raise exception 'PU_ACCESORIOS_UPLOAD_NOT_FOUND' using errcode = 'P0002'; end if;
  select count(*), min(r.fila), max(r.fila), count(distinct r.campos ->> 0),
         count(*) filter (where lower(btrim(coalesce(r.campos ->> 4, ''))) = 'true'),
         count(*) filter (where lower(btrim(coalesce(r.campos ->> 4, ''))) = 'false')
    into c_n, c_min, c_max, c_cli, c_hab, c_des
    from public.posicion_uptime_accesorios_registros r where r.lote_id = p_lote_id;
  -- Completo y continuo: cantidad = registros, filas 1..registros (la clave impide repetidas).
  if c_n <> v_n or c_min is distinct from 1 or c_max is distinct from v_n then
    raise exception 'PU_ACCESORIOS_INCOMPLETE' using errcode = '22023';
  end if;
  delete from public.posicion_uptime_accesorios_lotes l where l.estado = 'publicado';
  update public.posicion_uptime_accesorios_lotes l
     set estado = 'publicado', publicado_en = now(), actualizado_en = now(),
         clientes = c_cli, pos_habilitada = c_hab, pos_deshabilitada = c_des
   where l.id = p_lote_id;
  return query select l.id, l.archivo, l.registros, l.clientes, l.pos_habilitada, l.pos_deshabilitada, l.encabezados,
                      l.publicado_en, l.cargado_por_email
                 from public.posicion_uptime_accesorios_lotes l where l.id = p_lote_id;
end;
$$;

create or replace function public.posicion_uptime_accesorios_descartar(p_lote_id uuid)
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
  delete from public.posicion_uptime_accesorios_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid();
  return found;
end;
$$;

create or replace function public.posicion_uptime_accesorios_eliminar()
returns integer
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare v_total integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_accesorios_catalogo'));
  delete from public.posicion_uptime_accesorios_lotes l where l.estado = 'publicado' returning l.registros into v_total;
  return coalesce(v_total, 0);
end;
$$;

-- ── 5. Permisos de ejecución ────────────────────────────────────────────────
revoke all on function public.posicion_uptime_accesorios_norm(text)                                         from public, anon, authenticated;
revoke all on function public.posicion_uptime_accesorios_clasificar(text)                                   from public, anon, authenticated;
revoke all on function public.posicion_uptime_accesorios_lote_publicado()                                   from public, anon, authenticated;
revoke all on function public.posicion_uptime_accesorios_filtrar(uuid, text, text, text, text, text, text, integer) from public, anon, authenticated;
revoke all on function public.posicion_uptime_accesorios_mapa(uuid)                                         from public, anon, authenticated;
revoke all on function public.posicion_uptime_accesorios_clases(jsonb, jsonb)                               from public, anon, authenticated;
revoke all on function public.posicion_uptime_accesorios_info()                                             from public, anon;
revoke all on function public.posicion_uptime_accesorios_buscar(text, text, text, text, text, text, integer, integer)   from public, anon;
revoke all on function public.posicion_uptime_accesorios_exportar(text, text, text, text, text, text, integer, integer) from public, anon;
revoke all on function public.posicion_uptime_accesorios_iniciar(text, integer, jsonb, text)                from public, anon;
revoke all on function public.posicion_uptime_accesorios_agregar(uuid, jsonb)                               from public, anon;
revoke all on function public.posicion_uptime_accesorios_avance(uuid)                                       from public, anon;
revoke all on function public.posicion_uptime_accesorios_publicar(uuid)                                     from public, anon;
revoke all on function public.posicion_uptime_accesorios_descartar(uuid)                                    from public, anon;
revoke all on function public.posicion_uptime_accesorios_eliminar()                                         from public, anon;
grant execute on function public.posicion_uptime_accesorios_info()                                             to authenticated;
grant execute on function public.posicion_uptime_accesorios_buscar(text, text, text, text, text, text, integer, integer)   to authenticated;
grant execute on function public.posicion_uptime_accesorios_exportar(text, text, text, text, text, text, integer, integer) to authenticated;
grant execute on function public.posicion_uptime_accesorios_iniciar(text, integer, jsonb, text)                to authenticated;
grant execute on function public.posicion_uptime_accesorios_agregar(uuid, jsonb)                               to authenticated;
grant execute on function public.posicion_uptime_accesorios_avance(uuid)                                       to authenticated;
grant execute on function public.posicion_uptime_accesorios_publicar(uuid)                                     to authenticated;
grant execute on function public.posicion_uptime_accesorios_descartar(uuid)                                    to authenticated;
grant execute on function public.posicion_uptime_accesorios_eliminar()                                         to authenticated;

commit;
