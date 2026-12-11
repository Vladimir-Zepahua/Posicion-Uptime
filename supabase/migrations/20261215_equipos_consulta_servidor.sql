-- ════════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · Identificación de Equipos e IMEI: consulta paginada en el servidor
-- Migración INCREMENTAL para ejecutar MANUALMENTE en Supabase → SQL Editor, DESPUÉS de
-- 20261210_catalogo_equipos.sql (y de 20261214). No modifica ni elimina las tablas, los registros ni
-- la versión publicada; las políticas de lectura existentes se conservan (modo compatible).
--
-- Antes: cada apertura del módulo descargaba los dos archivos completos (páginas de 1,000, seis
-- peticiones en paralelo) y calculaba en el navegador las relaciones, el orden y la búsqueda.
--
-- Ahora: datos DERIVADOS por lote, precalculados y persistidos, con los que el servidor resuelve la
-- búsqueda, el orden y la paginación (20 resultados por petición):
--   · relaciones como listas de adyacencia por registro (equipo → filas de unidades relacionadas y
--     unidad → filas de equipos), ordenadas y sin repetidos: 2,200,000 relaciones legítimas ocupan
--     ≈ 17 MB en lugar de 2,200,000 filas;
--   · rango de orden por campo (SERIE, IMEI, MODELO, Cliente, # Económico, Placas, VIN, Producto);
--   · texto de búsqueda por registro (campos unidos y en minúsculas, igual que el navegador).
--
-- Exactitud: los datos derivados los calcula el navegador del Administrador con el MISMO código que
-- hasta ahora relaciona (SERIE↔Dispositivo de rastreo principal, SERIE↔Número de serie satelital,
-- IMEI↔IMEI Cámara, TELEFONO↔Teléfono; normalización, valores de relleno, coincidencias múltiples y
-- registros sin relación), ordena y busca; así el resultado es idéntico al actual. El servidor valida
-- la consistencia (cantidades, rangos, filas válidas, simetría de las relaciones) antes de activarlos.
--
-- Publicación atómica: una versión con datos derivados solo se publica si están completos y
-- verificados; si no, la versión anterior sigue publicada. Una versión SIN datos derivados (la ya
-- publicada antes de esta migración, o una publicada por una página anterior) se consulta en el
-- modo compatible (lectura completa en el navegador) hasta que un Administrador prepare sus datos
-- derivados desde el panel; la preparación no cambia la versión publicada.
--
-- Trabajos: posicion_uptime_trabajos registra la preparación (pendiente, procesando, completado,
-- error), con avance, intentos, inicio, fin y un código de error controlado (sin datos de clientes).
-- Es un REGISTRO persistente del procesamiento que ejecuta el navegador del Administrador; no es una
-- cola autónoma (pgmq) ni un consumidor que se ejecute solo en el servidor.
--
-- Publicación reanudable (sin descarte automático):
--   · la carga de los archivos originales es IDEMPOTENTE (reenviar no duplica; un contenido distinto se
--     rechaza) y el lote guarda la huella SHA-256 de los dos archivos y su última actividad;
--   · posicion_uptime_equipos_avance devuelve el estado REAL de la publicación en preparación (registros
--     originales y derivados guardados, primer registro pendiente de cada uno y el trabajo), para reanudar
--     después de un error o de una respuesta perdida sin reenviar lo ya guardado;
--   · posicion_uptime_equipos_registros permite leer los registros originales del lote en preparación,
--     de modo que la preparación se reanuda sin volver a seleccionar los Excel;
--   · el lote en preparación solo se elimina por una acción explícita (descartar) o al iniciar otra
--     publicación del mismo Administrador.
--
-- Seguridad: tablas nuevas con RLS sin políticas y sin privilegios para anon/authenticated/PUBLIC;
-- RPC SECURITY DEFINER con search_path vacío; rol validado en el servidor; EXECUTE solo authenticated.
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── 1. Lotes: estado de los datos derivados ─────────────────────────────────
alter table public.posicion_uptime_equipos_lotes add column if not exists derivados_listos boolean not null default false;
alter table public.posicion_uptime_equipos_lotes add column if not exists total_resultados bigint;
alter table public.posicion_uptime_equipos_lotes add column if not exists derivados_en timestamptz;
alter table public.posicion_uptime_equipos_lotes add column if not exists huella text;
alter table public.posicion_uptime_equipos_lotes add column if not exists actualizado_en timestamptz;
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'posicion_uptime_equipos_lotes_huella_check') then
    alter table public.posicion_uptime_equipos_lotes
      add constraint posicion_uptime_equipos_lotes_huella_check check (huella is null or huella ~ '^[0-9a-f]{64}$');
  end if;
end $$;

-- ── 2. Datos derivados ──────────────────────────────────────────────────────
create table if not exists public.posicion_uptime_equipos_der_tecnico (
  lote_id  uuid      not null references public.posicion_uptime_equipos_lotes (id) on delete cascade,
  fila     integer   not null,
  rel      integer[] not null,          -- filas de unidades relacionadas, ascendentes y sin repetidos
  n_rel    integer   not null,
  r_serie  integer,                     -- rango de orden (NULL = valor vacío)
  r_imei   integer,
  r_modelo integer,
  texto    text      not null,          -- campos unidos con U+0001 y en minúsculas (búsqueda)
  constraint posicion_uptime_equipos_der_tecnico_pkey primary key (lote_id, fila),
  constraint posicion_uptime_equipos_der_tecnico_check check (
    fila >= 1 and n_rel = coalesce(array_length(rel, 1), 0) and length(texto) <= 6000
    and coalesce(r_serie, 0) >= 0 and coalesce(r_imei, 0) >= 0 and coalesce(r_modelo, 0) >= 0)
);
create table if not exists public.posicion_uptime_equipos_der_unidades (
  lote_id     uuid      not null references public.posicion_uptime_equipos_lotes (id) on delete cascade,
  fila        integer   not null,
  rel         integer[] not null,       -- filas de equipos relacionados, ascendentes y sin repetidos
  n_rel       integer   not null,
  r_cliente   integer,
  r_economico integer,
  r_placas    integer,
  r_vin       integer,
  r_producto  integer,
  texto       text      not null,
  constraint posicion_uptime_equipos_der_unidades_pkey primary key (lote_id, fila),
  constraint posicion_uptime_equipos_der_unidades_check check (
    fila >= 1 and n_rel = coalesce(array_length(rel, 1), 0) and length(texto) <= 6000
    and coalesce(r_cliente, 0) >= 0 and coalesce(r_economico, 0) >= 0 and coalesce(r_placas, 0) >= 0
    and coalesce(r_vin, 0) >= 0 and coalesce(r_producto, 0) >= 0)
);
comment on table public.posicion_uptime_equipos_der_tecnico is
  'Posicion-Uptime: datos derivados del Archivo 1 por lote (relaciones, rangos de orden y texto de búsqueda).';
comment on table public.posicion_uptime_equipos_der_unidades is
  'Posicion-Uptime: datos derivados del Archivo 2 por lote (relaciones, rangos de orden y texto de búsqueda).';

-- Índices: solo el trigram del texto de búsqueda (búsqueda parcial sin recorrer los registros) y la
-- llave (lote, fila). Se midieron también índices (lote, rango, fila) por cada campo de orden: con
-- 93,895 × 80,003 registros no mejoraban el orden ni la paginación (que se resuelven con una sola
-- lectura de la tabla derivada) y ocupaban ≈ 60 MB, así que no se crean
-- (supabase/tests/local/equipos_rendimiento_local.py).
do $$
declare v_ns text;
begin
  select n.nspname into v_ns from pg_catalog.pg_opclass c join pg_catalog.pg_namespace n on n.oid = c.opcnamespace
   where c.opcname = 'gin_trgm_ops' limit 1;
  if v_ns is null then raise exception 'pg_trgm no está disponible'; end if;
  if to_regclass('public.posicion_uptime_equipos_der_tecnico_texto') is null then
    execute format('create index posicion_uptime_equipos_der_tecnico_texto on public.posicion_uptime_equipos_der_tecnico using gin (texto %I.gin_trgm_ops)', v_ns);
  end if;
  if to_regclass('public.posicion_uptime_equipos_der_unidades_texto') is null then
    execute format('create index posicion_uptime_equipos_der_unidades_texto on public.posicion_uptime_equipos_der_unidades using gin (texto %I.gin_trgm_ops)', v_ns);
  end if;
end $$;

-- ── 3. Trabajos (registro del procesamiento) ────────────────────────────────
create table if not exists public.posicion_uptime_trabajos (
  id                uuid        primary key default gen_random_uuid(),
  tipo              text        not null,
  lote_id           uuid        not null,
  estado            text        not null default 'pendiente',
  total             bigint      not null default 0,
  procesados        bigint      not null default 0,
  intentos          integer     not null default 0,
  creado_por        uuid,
  creado_en         timestamptz not null default now(),
  iniciado_en       timestamptz,
  actualizado_en    timestamptz not null default now(),
  finalizado_en     timestamptz,
  error_codigo      text,
  constraint posicion_uptime_trabajos_tipo_check check (tipo in ('equipos_derivados')),
  constraint posicion_uptime_trabajos_estado_check check (estado in ('pendiente', 'procesando', 'completado', 'error')),
  constraint posicion_uptime_trabajos_error_check check (error_codigo is null or error_codigo ~ '^[A-Z0-9_]{1,60}$'),
  constraint posicion_uptime_trabajos_un unique (tipo, lote_id)    -- un trabajo por lote: reintentos sin duplicados
);
comment on table public.posicion_uptime_trabajos is
  'Posicion-Uptime: trabajos de procesamiento (estado, avance, intentos, fechas y código de error controlado). Sin datos de clientes.';
alter table public.posicion_uptime_trabajos enable row level security;
revoke all on table public.posicion_uptime_trabajos from public, anon, authenticated;
alter table public.posicion_uptime_equipos_der_tecnico  enable row level security;
alter table public.posicion_uptime_equipos_der_unidades enable row level security;
revoke all on table public.posicion_uptime_equipos_der_tecnico  from public, anon, authenticated;
revoke all on table public.posicion_uptime_equipos_der_unidades from public, anon, authenticated;

-- Los trabajos de un lote eliminado se eliminan con él.
create or replace function public.posicion_uptime_equipos_lote_eliminado()
returns trigger
language plpgsql
security definer
set search_path to ''
as $$
begin
  delete from public.posicion_uptime_trabajos t where t.tipo = 'equipos_derivados' and t.lote_id = old.id;
  return old;
end;
$$;
drop trigger if exists posicion_uptime_equipos_lote_eliminado on public.posicion_uptime_equipos_lotes;
create trigger posicion_uptime_equipos_lote_eliminado after delete on public.posicion_uptime_equipos_lotes
  for each row execute function public.posicion_uptime_equipos_lote_eliminado();

-- ── 4. Preparación de los datos derivados ───────────────────────────────────
-- Lote permitido: el lote en preparación propio, o el lote publicado (preparación posterior).
create or replace function public.posicion_uptime_equipos_lote_preparable(p_lote_id uuid)
returns public.posicion_uptime_equipos_lotes
language sql
stable
set search_path to ''
as $$
  select l.* from public.posicion_uptime_equipos_lotes l
   where l.id = p_lote_id
     and (l.estado = 'publicado' or (l.estado = 'preparacion' and l.cargado_por = auth.uid()));
$$;

create or replace function public.posicion_uptime_equipos_derivados_iniciar(p_lote_id uuid)
returns jsonb
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_l public.posicion_uptime_equipos_lotes;
  v_t public.posicion_uptime_trabajos;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  v_l := public.posicion_uptime_equipos_lote_preparable(p_lote_id);
  if v_l.id is null then raise exception 'PU_EQUIPOS_UPLOAD_NOT_FOUND' using errcode = 'P0002'; end if;
  -- Al iniciar o reanudar, el avance se toma de los datos realmente guardados (una sola vez); después,
  -- cada bloque lo incrementa con las filas que inserta.
  insert into public.posicion_uptime_trabajos (tipo, lote_id, estado, total, procesados, creado_por, iniciado_en)
  values ('equipos_derivados', v_l.id, 'procesando', v_l.registros_tecnico + v_l.registros_unidades,
          (select count(*) from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id)
          + (select count(*) from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id), auth.uid(), now())
  on conflict (tipo, lote_id) do update
     set procesados = excluded.procesados,
         estado = case when public.posicion_uptime_trabajos.estado = 'completado' then 'completado' else 'procesando' end,
         intentos = public.posicion_uptime_trabajos.intentos + case when public.posicion_uptime_trabajos.estado = 'error' then 1 else 0 end,
         iniciado_en = coalesce(public.posicion_uptime_trabajos.iniciado_en, now()),
         actualizado_en = now(), error_codigo = null
  returning * into v_t;
  return jsonb_build_object('trabajo_id', v_t.id, 'estado', v_t.estado, 'intentos', v_t.intentos,
    'total', v_t.total, 'procesados', v_t.procesados,
    'tecnico', (select count(*) from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id),
    'unidades', (select count(*) from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id),
    'registros_tecnico', v_l.registros_tecnico, 'registros_unidades', v_l.registros_unidades,
    'listos', v_l.derivados_listos);
end;
$$;

-- p_registros: [{n, rel:[filas], r:[rangos], x:texto}] (1..1000 registros, hasta 300,000 relaciones).
-- Idempotente: una fila ya guardada con el mismo contenido se omite; con otro contenido se rechaza.
create or replace function public.posicion_uptime_equipos_derivados_agregar(p_lote_id uuid, p_tipo text, p_registros jsonb)
returns integer
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_l     public.posicion_uptime_equipos_lotes;
  v_n     integer;   -- registros del archivo
  v_m     integer;   -- registros del otro archivo (límite de rel)
  v_nr    integer;   -- cantidad de rangos
  v_count integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  v_l := public.posicion_uptime_equipos_lote_preparable(p_lote_id);
  if v_l.id is null then raise exception 'PU_EQUIPOS_UPLOAD_NOT_FOUND' using errcode = 'P0002'; end if;
  if v_l.derivados_listos then raise exception 'PU_EQUIPOS_DERIVED_LOCKED' using errcode = '22023'; end if;
  perform 1 from public.posicion_uptime_trabajos t where t.tipo = 'equipos_derivados' and t.lote_id = v_l.id for update;
  if p_tipo is null or p_tipo not in ('tecnico', 'unidades')
     or p_registros is null or jsonb_typeof(p_registros) <> 'array'
     or jsonb_array_length(p_registros) not between 1 and 1000 then
    raise exception 'PU_EQUIPOS_INVALID_DERIVED' using errcode = '22023';
  end if;
  v_n  := case p_tipo when 'tecnico' then v_l.registros_tecnico else v_l.registros_unidades end;
  v_m  := case p_tipo when 'tecnico' then v_l.registros_unidades else v_l.registros_tecnico end;
  v_nr := case p_tipo when 'tecnico' then 3 else 5 end;
  if exists (
       select 1 from jsonb_array_elements(p_registros) e
        where jsonb_typeof(e) <> 'object' or jsonb_typeof(e -> 'n') <> 'number'
           or jsonb_typeof(e -> 'rel') is distinct from 'array' or jsonb_typeof(e -> 'r') is distinct from 'array'
           or jsonb_typeof(e -> 'x') is distinct from 'string' or length(e ->> 'x') > 6000
           or jsonb_array_length(e -> 'r') <> v_nr
           or (e ->> 'n')::numeric not between 1 and v_n or (e ->> 'n')::numeric <> trunc((e ->> 'n')::numeric)
           or exists (select 1 from jsonb_array_elements(e -> 'r') r
                       where jsonb_typeof(r) not in ('number', 'null')
                          or (jsonb_typeof(r) = 'number' and ((r #>> '{}')::numeric < 0 or (r #>> '{}')::numeric > 1000000
                              or (r #>> '{}')::numeric <> trunc((r #>> '{}')::numeric))))
           or exists (select 1 from jsonb_array_elements(e -> 'rel') with ordinality as v(x, o)
                       where jsonb_typeof(v.x) <> 'number' or (v.x #>> '{}')::numeric not between 1 and v_m
                          or (v.x #>> '{}')::numeric <> trunc((v.x #>> '{}')::numeric)
                          or (v.o > 1 and (v.x #>> '{}')::numeric <= ((e -> 'rel') ->> (v.o::integer - 2))::numeric)))
     or (select sum(jsonb_array_length(e -> 'rel')) from jsonb_array_elements(p_registros) e) > 300000 then
    raise exception 'PU_EQUIPOS_INVALID_DERIVED' using errcode = '22023';
  end if;

  if p_tipo = 'tecnico' then
    insert into public.posicion_uptime_equipos_der_tecnico (lote_id, fila, rel, n_rel, r_serie, r_imei, r_modelo, texto)
    select v_l.id, (e ->> 'n')::integer, x.rel, coalesce(array_length(x.rel, 1), 0),
           (e -> 'r' ->> 0)::integer, (e -> 'r' ->> 1)::integer, (e -> 'r' ->> 2)::integer, e ->> 'x'
      from jsonb_array_elements(p_registros) e,
           lateral (select coalesce(array_agg(v::integer order by o), '{}') as rel
                      from jsonb_array_elements_text(e -> 'rel') with ordinality as a(v, o)) x
    on conflict (lote_id, fila) do nothing;
    get diagnostics v_count = row_count;
    if v_count < jsonb_array_length(p_registros) and exists (
         select 1 from jsonb_array_elements(p_registros) e
           join public.posicion_uptime_equipos_der_tecnico d on d.lote_id = v_l.id and d.fila = (e ->> 'n')::integer
          where to_jsonb(d.rel) <> e -> 'rel' or d.texto <> e ->> 'x'
             or jsonb_build_array(d.r_serie, d.r_imei, d.r_modelo) <> e -> 'r') then
      raise exception 'PU_EQUIPOS_DERIVED_MISMATCH' using errcode = '22023';
    end if;
  else
    insert into public.posicion_uptime_equipos_der_unidades
           (lote_id, fila, rel, n_rel, r_cliente, r_economico, r_placas, r_vin, r_producto, texto)
    select v_l.id, (e ->> 'n')::integer, x.rel, coalesce(array_length(x.rel, 1), 0),
           (e -> 'r' ->> 0)::integer, (e -> 'r' ->> 1)::integer, (e -> 'r' ->> 2)::integer,
           (e -> 'r' ->> 3)::integer, (e -> 'r' ->> 4)::integer, e ->> 'x'
      from jsonb_array_elements(p_registros) e,
           lateral (select coalesce(array_agg(v::integer order by o), '{}') as rel
                      from jsonb_array_elements_text(e -> 'rel') with ordinality as a(v, o)) x
    on conflict (lote_id, fila) do nothing;
    get diagnostics v_count = row_count;
    if v_count < jsonb_array_length(p_registros) and exists (
         select 1 from jsonb_array_elements(p_registros) e
           join public.posicion_uptime_equipos_der_unidades d on d.lote_id = v_l.id and d.fila = (e ->> 'n')::integer
          where to_jsonb(d.rel) <> e -> 'rel' or d.texto <> e ->> 'x'
             or jsonb_build_array(d.r_cliente, d.r_economico, d.r_placas, d.r_vin, d.r_producto) <> e -> 'r') then
      raise exception 'PU_EQUIPOS_DERIVED_MISMATCH' using errcode = '22023';
    end if;
  end if;
  -- Avance: solo las filas realmente insertadas en este bloque (GET DIAGNOSTICS); un reenvío de filas
  -- ya guardadas inserta 0 y no lo incrementa. En la misma transacción que la escritura; nunca supera el total.
  update public.posicion_uptime_trabajos t
     set procesados = least(t.total, t.procesados + v_count),
         estado = 'procesando', actualizado_en = now()
   where t.tipo = 'equipos_derivados' and t.lote_id = v_l.id;
  update public.posicion_uptime_equipos_lotes l set actualizado_en = now() where l.id = v_l.id and l.estado = 'preparacion';
  return v_count;
end;
$$;

-- Avance real: registros derivados guardados y primera fila pendiente de cada archivo.
create or replace function public.posicion_uptime_equipos_derivados_avance(p_lote_id uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
as $$
declare
  v_l public.posicion_uptime_equipos_lotes;
  v_t public.posicion_uptime_trabajos;
  v_nt integer; v_nu integer; v_pt integer; v_pu integer; v_mt integer; v_mu integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  v_l := public.posicion_uptime_equipos_lote_preparable(p_lote_id);
  if v_l.id is null then return null; end if;
  select * into v_t from public.posicion_uptime_trabajos t where t.tipo = 'equipos_derivados' and t.lote_id = v_l.id;
  select count(*), coalesce(max(d.fila), 0) into v_nt, v_mt from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id;
  select count(*), coalesce(max(d.fila), 0) into v_nu, v_mu from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id;
  if v_nt = v_mt then v_pt := case when v_mt >= v_l.registros_tecnico then null else v_mt + 1 end;
  else select min(g) into v_pt from generate_series(1, v_l.registros_tecnico) g
        where not exists (select 1 from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id and d.fila = g);
  end if;
  if v_nu = v_mu then v_pu := case when v_mu >= v_l.registros_unidades then null else v_mu + 1 end;
  else select min(g) into v_pu from generate_series(1, v_l.registros_unidades) g
        where not exists (select 1 from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id and d.fila = g);
  end if;
  return jsonb_build_object('lote_id', v_l.id, 'estado_lote', v_l.estado, 'listos', v_l.derivados_listos,
    'tecnico', v_nt, 'unidades', v_nu, 'registros_tecnico', v_l.registros_tecnico, 'registros_unidades', v_l.registros_unidades,
    'pendiente_tecnico', v_pt, 'pendiente_unidades', v_pu,
    'trabajo', case when v_t.id is null then null else jsonb_build_object(
       'id', v_t.id, 'estado', v_t.estado, 'total', v_t.total, 'procesados', v_t.procesados, 'intentos', v_t.intentos,
       'iniciado_en', v_t.iniciado_en, 'actualizado_en', v_t.actualizado_en, 'finalizado_en', v_t.finalizado_en,
       'error_codigo', v_t.error_codigo,
       'interrumpido', v_t.estado = 'procesando' and v_t.actualizado_en < now() - interval '10 minutes') end);
end;
$$;

-- Registro de un error de la preparación (código controlado; nunca datos de clientes).
create or replace function public.posicion_uptime_equipos_derivados_error(p_lote_id uuid, p_codigo text)
returns void
language plpgsql
volatile
security definer
set search_path to ''
as $$
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if p_codigo is null or p_codigo !~ '^[A-Z0-9_]{1,60}$' then
    raise exception 'PU_EQUIPOS_INVALID_DERIVED' using errcode = '22023';
  end if;
  update public.posicion_uptime_trabajos t
     set estado = 'error', error_codigo = p_codigo, intentos = t.intentos + 1, actualizado_en = now()
   where t.tipo = 'equipos_derivados' and t.lote_id = p_lote_id and t.estado <> 'completado'
     and t.lote_id = (public.posicion_uptime_equipos_lote_preparable(p_lote_id)).id;
end;
$$;

-- Verificación y activación. No lanza error ante datos inconsistentes: deja el trabajo en «error»
-- con un código (queda registrado) y devuelve {ok:false, codigo}; los datos se pueden reenviar.
create or replace function public.posicion_uptime_equipos_derivados_finalizar(p_lote_id uuid)
returns jsonb
language plpgsql
volatile
security definer
set search_path to ''
as $$
declare
  v_l  public.posicion_uptime_equipos_lotes;
  v_nt bigint; v_nu bigint; v_mint integer; v_maxt integer; v_minu integer; v_maxu integer;
  v_et bigint; v_eu bigint; v_h1t bigint; v_h1u bigint; v_h2t bigint; v_h2u bigint;
  v_rt boolean; v_ru boolean; v_total bigint; v_cod text;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  v_l := public.posicion_uptime_equipos_lote_preparable(p_lote_id);
  if v_l.id is null then raise exception 'PU_EQUIPOS_UPLOAD_NOT_FOUND' using errcode = 'P0002'; end if;
  perform 1 from public.posicion_uptime_equipos_lotes l where l.id = v_l.id for update;
  if v_l.derivados_listos then
    return jsonb_build_object('ok', true, 'total_resultados', v_l.total_resultados);
  end if;
  -- Cantidades, continuidad de filas y simetría de las relaciones (dos sumas de hash independientes
  -- de cada par equipo-unidad, calculadas desde ambos archivos; más la cantidad de pares).
  select count(*), min(d.fila), max(d.fila), coalesce(sum(d.n_rel), 0) into v_nt, v_mint, v_maxt, v_et
    from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id;
  select count(*), min(d.fila), max(d.fila), coalesce(sum(d.n_rel), 0) into v_nu, v_minu, v_maxu, v_eu
    from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id;
  select coalesce(sum(hashint8(d.fila::bigint * 1048576 + u)), 0),
         coalesce(sum(hashint8extended(d.fila::bigint * 1048576 + u, 7) % 1000000007), 0)
    into v_h1t, v_h2t
    from public.posicion_uptime_equipos_der_tecnico d, unnest(d.rel) u where d.lote_id = v_l.id;
  select coalesce(sum(hashint8(t::bigint * 1048576 + d.fila)), 0),
         coalesce(sum(hashint8extended(t::bigint * 1048576 + d.fila, 7) % 1000000007), 0)
    into v_h1u, v_h2u
    from public.posicion_uptime_equipos_der_unidades d, unnest(d.rel) t where d.lote_id = v_l.id;
  -- Rangos densos dentro del archivo (0..cantidad-1)
  select bool_and(coalesce(d.r_serie, 0) < v_l.registros_tecnico and coalesce(d.r_imei, 0) < v_l.registros_tecnico
                  and coalesce(d.r_modelo, 0) < v_l.registros_tecnico) into v_rt
    from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id;
  select bool_and(coalesce(d.r_cliente, 0) < v_l.registros_unidades and coalesce(d.r_economico, 0) < v_l.registros_unidades
                  and coalesce(d.r_placas, 0) < v_l.registros_unidades and coalesce(d.r_vin, 0) < v_l.registros_unidades
                  and coalesce(d.r_producto, 0) < v_l.registros_unidades) into v_ru
    from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id;

  v_cod := case
    when v_nt <> v_l.registros_tecnico or v_nu <> v_l.registros_unidades
      or v_mint is distinct from 1 or v_minu is distinct from 1
      or v_maxt is distinct from v_l.registros_tecnico or v_maxu is distinct from v_l.registros_unidades then 'DERIVADOS_INCOMPLETOS'
    when v_et <> v_eu or v_h1t <> v_h1u or v_h2t <> v_h2u then 'RELACIONES_INCONSISTENTES'
    when not coalesce(v_rt, false) or not coalesce(v_ru, false) then 'RANGOS_INVALIDOS'
    else null end;
  if v_cod is not null then
    update public.posicion_uptime_trabajos t set estado = 'error', error_codigo = v_cod, intentos = t.intentos + 1, actualizado_en = now()
     where t.tipo = 'equipos_derivados' and t.lote_id = v_l.id;
    return jsonb_build_object('ok', false, 'codigo', v_cod);
  end if;
  -- Total de resultados: un resultado por relación, por equipo sin unidad y por unidad sin equipo.
  select coalesce(sum(greatest(d.n_rel, 1)), 0) into v_total from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id;
  v_total := v_total + (select count(*) from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id and d.n_rel = 0);
  update public.posicion_uptime_equipos_lotes l
     set derivados_listos = true, total_resultados = v_total, derivados_en = now()
   where l.id = v_l.id;
  update public.posicion_uptime_trabajos t
     set estado = 'completado', procesados = t.total, finalizado_en = now(), actualizado_en = now(), error_codigo = null
   where t.tipo = 'equipos_derivados' and t.lote_id = v_l.id;
  return jsonb_build_object('ok', true, 'total_resultados', v_total);
end;
$$;


-- ── 4b. Archivos originales: carga reanudable ───────────────────────────────
-- Inicio con huella (SHA-256 de los dos archivos, para reanudar solo con los mismos datos). Reemplaza las
-- publicaciones en preparación de este Administrador (el panel lo confirma antes) y elimina las de otros
-- Administradores con más de 24 h sin actividad. La variante anterior (sin huella) se conserva.
create or replace function public.posicion_uptime_equipos_iniciar(
  p_archivo_tecnico text, p_registros_tecnico integer,
  p_archivo_unidades text, p_registros_unidades integer, p_huella text)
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
     or p_registros_unidades is null or p_registros_unidades not between 1 and 200000
     or (p_huella is not null and p_huella !~ '^[0-9a-f]{64}$') then
    raise exception 'PU_EQUIPOS_INVALID_UPLOAD' using errcode = '22023';
  end if;
  select u.email into v_email from public.app_users u where u.auth_user_id = v_uid;
  delete from public.posicion_uptime_equipos_lotes l
   where l.estado = 'preparacion'
     and (l.cargado_por = v_uid or coalesce(l.actualizado_en, l.creado_en) < now() - interval '24 hours');
  insert into public.posicion_uptime_equipos_lotes
         (estado, archivo_tecnico, registros_tecnico, archivo_unidades, registros_unidades, cargado_por, cargado_por_email,
          huella, actualizado_en)
  values ('preparacion', v_f1, p_registros_tecnico, v_f2, p_registros_unidades, v_uid, v_email, p_huella, now())
  returning id into v_id;
  return v_id;
end;
$$;

-- Escritura IDEMPOTENTE de los registros originales: una fila ya guardada con el mismo contenido se omite
-- (reenviar tras un tiempo de espera o una respuesta perdida no duplica); con otro contenido se rechaza
-- (PU_EQUIPOS_ROW_MISMATCH) sin cambiar nada. Devuelve las filas realmente insertadas.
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
  -- El bloqueo del lote serializa los envíos (por ejemplo, un reenvío tras una respuesta perdida).
  select l.registros_tecnico, l.registros_unidades into v_n1, v_n2
    from public.posicion_uptime_equipos_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid()
   for update;
  if not found then
    raise exception 'PU_EQUIPOS_UPLOAD_NOT_FOUND' using errcode = 'P0002';
  end if;
  if p_tipo is null or p_tipo not in ('tecnico', 'unidades')
     or p_registros is null or jsonb_typeof(p_registros) <> 'array'
     or jsonb_array_length(p_registros) not between 1 and 2000
     or exists (select 1 from jsonb_array_elements(p_registros) e
                 where jsonb_typeof(e) <> 'object' or jsonb_typeof(e -> 'n') <> 'number') then
    raise exception 'PU_EQUIPOS_INVALID_ROWS' using errcode = '22023';
  end if;
  begin
    if p_tipo = 'tecnico' then
      v_max := v_n1;
      insert into public.posicion_uptime_equipos_tecnico (lote_id, fila, serie, imei, modelo, telefono, iccid)
      select p_lote_id, (e ->> 'n')::integer,
             coalesce(e ->> 'serie', ''), coalesce(e ->> 'imei', ''), coalesce(e ->> 'modelo', ''),
             coalesce(e ->> 'telefono', ''), coalesce(e ->> 'iccid', '')
        from jsonb_array_elements(p_registros) as e
      on conflict (lote_id, fila) do nothing;
    else
      v_max := v_n2;
      insert into public.posicion_uptime_equipos_unidades
             (lote_id, fila, economico, cliente, dispositivo_rastreo, producto, placas, vin, telefono, serie_satelital, imei_camara)
      select p_lote_id, (e ->> 'n')::integer,
             coalesce(e ->> 'economico', ''), coalesce(e ->> 'cliente', ''), coalesce(e ->> 'dispositivo_rastreo', ''),
             coalesce(e ->> 'producto', ''), coalesce(e ->> 'placas', ''), coalesce(e ->> 'vin', ''),
             coalesce(e ->> 'telefono', ''), coalesce(e ->> 'serie_satelital', ''), coalesce(e ->> 'imei_camara', '')
        from jsonb_array_elements(p_registros) as e
      on conflict (lote_id, fila) do nothing;
    end if;
    get diagnostics v_count = row_count;
  exception
    when check_violation or not_null_violation
      or invalid_text_representation or numeric_value_out_of_range then
      raise exception 'PU_EQUIPOS_INVALID_ROWS' using errcode = '22023';
  end;
  if (p_tipo = 'tecnico' and exists (select 1 from public.posicion_uptime_equipos_tecnico t
                                       where t.lote_id = p_lote_id and t.fila > v_max))
     or (p_tipo = 'unidades' and exists (select 1 from public.posicion_uptime_equipos_unidades u
                                       where u.lote_id = p_lote_id and u.fila > v_max)) then
    raise exception 'PU_EQUIPOS_INVALID_ROWS' using errcode = '22023';
  end if;
  -- Idempotencia segura: si alguna fila ya existía, cada fila enviada debe coincidir con la guardada.
  if v_count < jsonb_array_length(p_registros) and (
       (p_tipo = 'tecnico' and exists (
          select 1 from jsonb_array_elements(p_registros) e
            join public.posicion_uptime_equipos_tecnico t on t.lote_id = p_lote_id and t.fila = (e ->> 'n')::integer
           where (t.serie, t.imei, t.modelo, t.telefono, t.iccid) is distinct from
                 (coalesce(e ->> 'serie', ''), coalesce(e ->> 'imei', ''), coalesce(e ->> 'modelo', ''),
                  coalesce(e ->> 'telefono', ''), coalesce(e ->> 'iccid', ''))))
    or (p_tipo = 'unidades' and exists (
          select 1 from jsonb_array_elements(p_registros) e
            join public.posicion_uptime_equipos_unidades u on u.lote_id = p_lote_id and u.fila = (e ->> 'n')::integer
           where (u.economico, u.cliente, u.dispositivo_rastreo, u.producto, u.placas, u.vin, u.telefono, u.serie_satelital, u.imei_camara)
                 is distinct from
                 (coalesce(e ->> 'economico', ''), coalesce(e ->> 'cliente', ''), coalesce(e ->> 'dispositivo_rastreo', ''),
                  coalesce(e ->> 'producto', ''), coalesce(e ->> 'placas', ''), coalesce(e ->> 'vin', ''),
                  coalesce(e ->> 'telefono', ''), coalesce(e ->> 'serie_satelital', ''), coalesce(e ->> 'imei_camara', ''))))) then
    raise exception 'PU_EQUIPOS_ROW_MISMATCH' using errcode = '22023';
  end if;
  update public.posicion_uptime_equipos_lotes l set actualizado_en = now() where l.id = p_lote_id;
  return v_count;
end;
$$;

-- Primera fila pendiente (1..n) de una tabla del lote; NULL si está completa.
create or replace function public.posicion_uptime_equipos_pendiente(p_lote uuid, p_tabla text, p_n integer)
returns integer
language plpgsql
stable
set search_path to ''
as $$
declare v_c integer; v_m integer; v_p integer;
begin
  if p_tabla not in ('posicion_uptime_equipos_tecnico', 'posicion_uptime_equipos_unidades',
                     'posicion_uptime_equipos_der_tecnico', 'posicion_uptime_equipos_der_unidades') then
    raise exception 'PU_EQUIPOS_INVALID_QUERY' using errcode = '22023';
  end if;
  execute format('select count(*), coalesce(max(fila), 0) from public.%I where lote_id = $1', p_tabla) into v_c, v_m using p_lote;
  if v_c = v_m then return case when v_m >= p_n then null else v_m + 1 end; end if;
  execute format('select min(g) from generate_series(1, $2) g where not exists (select 1 from public.%I x where x.lote_id = $1 and x.fila = g)', p_tabla)
    into v_p using p_lote, p_n;
  return v_p;
end;
$$;

-- Estado REAL de la publicación en preparación del Administrador (la más reciente o la indicada):
-- registros originales y derivados guardados, primer pendiente de cada uno y el trabajo.
create or replace function public.posicion_uptime_equipos_avance(p_lote_id uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
as $$
declare
  v_l public.posicion_uptime_equipos_lotes;
  v_t public.posicion_uptime_trabajos;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  select * into v_l from public.posicion_uptime_equipos_lotes l
   where l.estado = 'preparacion' and l.cargado_por = auth.uid() and (p_lote_id is null or l.id = p_lote_id)
   order by coalesce(l.actualizado_en, l.creado_en) desc limit 1;
  if v_l.id is null then return null; end if;
  select * into v_t from public.posicion_uptime_trabajos t where t.tipo = 'equipos_derivados' and t.lote_id = v_l.id;
  return jsonb_build_object(
    'lote_id', v_l.id, 'archivo_tecnico', v_l.archivo_tecnico, 'archivo_unidades', v_l.archivo_unidades,
    'registros_tecnico', v_l.registros_tecnico, 'registros_unidades', v_l.registros_unidades, 'huella', v_l.huella,
    'creado_en', v_l.creado_en, 'actualizado_en', coalesce(v_l.actualizado_en, v_l.creado_en),
    'tecnico', (select count(*) from public.posicion_uptime_equipos_tecnico t where t.lote_id = v_l.id),
    'unidades', (select count(*) from public.posicion_uptime_equipos_unidades u where u.lote_id = v_l.id),
    'pendiente_tecnico', public.posicion_uptime_equipos_pendiente(v_l.id, 'posicion_uptime_equipos_tecnico', v_l.registros_tecnico),
    'pendiente_unidades', public.posicion_uptime_equipos_pendiente(v_l.id, 'posicion_uptime_equipos_unidades', v_l.registros_unidades),
    'der_tecnico', (select count(*) from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id),
    'der_unidades', (select count(*) from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id),
    'der_pendiente_tecnico', public.posicion_uptime_equipos_pendiente(v_l.id, 'posicion_uptime_equipos_der_tecnico', v_l.registros_tecnico),
    'der_pendiente_unidades', public.posicion_uptime_equipos_pendiente(v_l.id, 'posicion_uptime_equipos_der_unidades', v_l.registros_unidades),
    'listos', v_l.derivados_listos,
    'trabajo', case when v_t.id is null then null else jsonb_build_object(
       'id', v_t.id, 'estado', v_t.estado, 'total', v_t.total, 'procesados', v_t.procesados, 'intentos', v_t.intentos,
       'iniciado_en', v_t.iniciado_en, 'actualizado_en', v_t.actualizado_en, 'finalizado_en', v_t.finalizado_en,
       'error_codigo', v_t.error_codigo,
       'interrumpido', v_t.estado = 'procesando' and v_t.actualizado_en < now() - interval '10 minutes') end);
end;
$$;

-- Lectura por páginas (llave fila) de los registros originales del lote en preparación propio o del
-- publicado, para preparar los datos derivados sin volver a seleccionar los Excel. Solo Administradores.
create or replace function public.posicion_uptime_equipos_registros(p_lote_id uuid, p_tipo text, p_despues_de integer, p_limite integer)
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
as $$
declare v_l public.posicion_uptime_equipos_lotes; v_r jsonb;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if p_tipo is null or p_tipo not in ('tecnico', 'unidades') or p_despues_de is null or p_despues_de < 0
     or p_limite is null or p_limite not between 1 and 5000 then
    raise exception 'PU_EQUIPOS_INVALID_QUERY' using errcode = '22023';
  end if;
  v_l := public.posicion_uptime_equipos_lote_preparable(p_lote_id);
  if v_l.id is null then raise exception 'PU_EQUIPOS_UPLOAD_NOT_FOUND' using errcode = 'P0002'; end if;
  if p_tipo = 'tecnico' then
    select coalesce(jsonb_agg(jsonb_build_object('fila', t.fila, 'serie', t.serie, 'imei', t.imei, 'modelo', t.modelo,
             'telefono', t.telefono, 'iccid', t.iccid) order by t.fila), '[]') into v_r
      from (select * from public.posicion_uptime_equipos_tecnico t where t.lote_id = v_l.id and t.fila > p_despues_de
             order by t.fila limit p_limite) t;
  else
    select coalesce(jsonb_agg(jsonb_build_object('fila', u.fila, 'economico', u.economico, 'cliente', u.cliente,
             'dispositivo_rastreo', u.dispositivo_rastreo, 'producto', u.producto, 'placas', u.placas, 'vin', u.vin,
             'telefono', u.telefono, 'serie_satelital', u.serie_satelital, 'imei_camara', u.imei_camara) order by u.fila), '[]') into v_r
      from (select * from public.posicion_uptime_equipos_unidades u where u.lote_id = v_l.id and u.fila > p_despues_de
             order by u.fila limit p_limite) u;
  end if;
  return v_r;
end;
$$;

-- ── 5. Publicación: atómica también respecto a los datos derivados ──────────
-- Si el lote tiene datos derivados, deben estar verificados (derivados_listos); si no tiene
-- ninguno (página anterior), se publica como antes y se consulta en el modo compatible.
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
  v_n1 integer; v_n2 integer; v_listos boolean;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  perform pg_advisory_xact_lock(hashtext('posicion_uptime_equipos_catalogo'));
  select l.registros_tecnico, l.registros_unidades, l.derivados_listos into v_n1, v_n2, v_listos
    from public.posicion_uptime_equipos_lotes l
   where l.id = p_lote_id and l.estado = 'preparacion' and l.cargado_por = auth.uid()
   for update;
  if not found then
    raise exception 'PU_EQUIPOS_UPLOAD_NOT_FOUND' using errcode = 'P0002';
  end if;
  if public.posicion_uptime_equipos_pendiente(p_lote_id, 'posicion_uptime_equipos_tecnico', v_n1) is not null
     or public.posicion_uptime_equipos_pendiente(p_lote_id, 'posicion_uptime_equipos_unidades', v_n2) is not null
     or (select count(*) from public.posicion_uptime_equipos_tecnico t where t.lote_id = p_lote_id) <> v_n1
     or (select count(*) from public.posicion_uptime_equipos_unidades u where u.lote_id = p_lote_id) <> v_n2 then
    raise exception 'PU_EQUIPOS_INCOMPLETE' using errcode = '22023';
  end if;
  if not v_listos and (exists (select 1 from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = p_lote_id)
                       or exists (select 1 from public.posicion_uptime_equipos_der_unidades d where d.lote_id = p_lote_id)) then
    raise exception 'PU_EQUIPOS_DERIVED_INCOMPLETE' using errcode = '22023';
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

-- ── 6. Búsqueda, orden y paginación en el servidor ──────────────────────────
-- Mismo resultado que el navegador:
--   · lista original: cada equipo (en orden del Archivo 1) con sus unidades relacionadas en orden del
--     Archivo 2, o solo si no tiene; después, las unidades sin equipo;
--   · búsqueda: un resultado se incluye si el texto aparece en su equipo o en su unidad (p_texto ya
--     viene en minúsculas y sin espacios exteriores, como lo prepara el navegador);
--   · orden por el campo (rango) del equipo o de la unidad, ascendente o descendente, vacíos al final
--     y empates en el orden de la lista original.
-- p_orden: t.serie | t.imei | t.modelo | u.cliente | u.economico | u.placas | u.vin | u.producto.
create or replace function public.posicion_uptime_equipos_buscar(
  p_texto text, p_orden text, p_dir integer, p_pagina integer, p_por_pagina integer)
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
as $$
declare
  v_l     public.posicion_uptime_equipos_lotes;
  v_q     text := coalesce(p_texto, '');
  v_pat   text;
  v_side  text;
  v_col   text;
  v_tm    integer[];
  v_um    integer[];
  v_allt  boolean := true;
  v_allu  boolean := true;
  v_o     bigint;
  v_lim   integer;
  v_total bigint;
  v_tt    bigint;
  v_pares jsonb := '[]';
  v_res   jsonb;
  v_part  jsonb;
  v_empty bigint;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin', 'user') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  if p_orden is null or p_orden not in ('t.serie', 't.imei', 't.modelo', 'u.cliente', 'u.economico', 'u.placas', 'u.vin', 'u.producto')
     or p_dir is null or p_dir not in (1, -1)
     or p_pagina is null or p_pagina < 1 or p_pagina > 1000000
     or p_por_pagina is null or p_por_pagina not between 1 and 100
     or length(v_q) > 200 then
    raise exception 'PU_EQUIPOS_INVALID_QUERY' using errcode = '22023';
  end if;
  select * into v_l from public.posicion_uptime_equipos_lotes l where l.estado = 'publicado' limit 1;
  if v_l.id is null then return jsonb_build_object('publicado', false); end if;
  if not v_l.derivados_listos then return jsonb_build_object('publicado', true, 'servidor', false); end if;

  v_side := left(p_orden, 1);
  v_col  := 'r_' || substr(p_orden, 3);
  v_o    := (p_pagina - 1)::bigint * p_por_pagina;
  v_lim  := p_por_pagina;

  if v_q <> '' then
    v_pat := '%' || replace(replace(replace(v_q, '\', '\\'), '%', '\%'), '_', '\_') || '%';
    select coalesce(array_agg(d.fila order by d.fila), '{}') into v_tm
      from public.posicion_uptime_equipos_der_tecnico d where d.lote_id = v_l.id and d.texto like v_pat;
    select coalesce(array_agg(d.fila order by d.fila), '{}') into v_um
      from public.posicion_uptime_equipos_der_unidades d where d.lote_id = v_l.id and d.texto like v_pat;
    v_allt := coalesce(array_length(v_tm, 1), 0) = v_l.registros_tecnico;
    v_allu := coalesce(array_length(v_um, 1), 0) = v_l.registros_unidades;
  end if;

  if v_side = 't' then
    -- Elementos: equipos con su aporte (cantidad de resultados), en orden; después, unidades sin equipo.
    -- full = se incluyen todas sus unidades; si no, solo las que coinciden con el texto.
    execute format($q$
      with tm as (select f from unnest($2::integer[]) f),
           um as (select f from unnest($3::integer[]) f),
           eu as (select x.t as f, count(*)::integer as c
                    from public.posicion_uptime_equipos_der_unidades u join um on um.f = u.fila, unnest(u.rel) x(t)
                   where u.lote_id = $1 and not $4 and not $5 group by x.t),
           it as (
             select d.fila, d.%1$I as r, greatest(d.n_rel, 1) as c, true as full
               from public.posicion_uptime_equipos_der_tecnico d
              where d.lote_id = $1 and ($4 or ($5 and d.n_rel > 0) or d.fila in (select f from tm))
             union all
             select d.fila, d.%1$I, e.c, false
               from eu e join public.posicion_uptime_equipos_der_tecnico d on d.lote_id = $1 and d.fila = e.f
              where e.f not in (select f from tm)),
           o as (select it.*, sum(it.c) over (order by (it.r is null), it.r * $6, it.fila) - it.c as s from it),
           tot as (select coalesce(sum(c), 0) as n from it),
           win as (select * from o where o.s < $7 + $8 and o.s + o.c > $7),
           pt as (
             select w.s + k.k - 1 as pos, w.fila as t, k.u
               from win w join public.posicion_uptime_equipos_der_tecnico d on d.lote_id = $1 and d.fila = w.fila,
                    lateral (select z.u, row_number() over (order by z.u) as k
                               from unnest(case when d.n_rel = 0 then array[null::integer] else d.rel end) z(u)
                              where w.full or z.u in (select f from um)) k),
           al as (select u.fila, row_number() over (order by u.fila) - 1 as k
                    from public.posicion_uptime_equipos_der_unidades u
                   where u.lote_id = $1 and u.n_rel = 0 and ($5 or u.fila in (select f from um))),
           pa as (select (select n from tot) + al.k as pos, null::integer as t, al.fila as u from al
                   where (select n from tot) + al.k >= $7 and (select n from tot) + al.k < $7 + $8)
      select (select n from tot), (select n from tot) + (select count(*) from al),
             coalesce((select jsonb_agg(jsonb_build_array(x.pos, x.t, x.u) order by x.pos)
                         from (select * from pt where pt.pos >= $7 and pt.pos < $7 + $8 union all select * from pa) x), '[]')
    $q$, v_col)
    into v_tt, v_total, v_pares
    using v_l.id, coalesce(v_tm, '{}'), coalesce(v_um, '{}'), v_allt, v_allu, p_dir, v_o, v_lim;
  else
    -- Unidades por rango (grupos); dentro de un grupo, orden de la lista original (equipo, unidad;
    -- unidades sin equipo al final). Después, el grupo vacío: equipos sin unidad, resultados con
    -- unidades sin valor en el campo y unidades sin equipo sin valor, en orden original.
    execute format($q$
      with tm as (select f from unnest($2::integer[]) f),
           um as (select f from unnest($3::integer[]) f),
           et as (select x.u as f, count(*)::integer as c
                    from public.posicion_uptime_equipos_der_tecnico t join tm on tm.f = t.fila, unnest(t.rel) x(u)
                   where t.lote_id = $1 and not $4 and not $5 group by x.u),
           iu as (
             select d.fila, d.%1$I as r, greatest(d.n_rel, 1) as c
               from public.posicion_uptime_equipos_der_unidades d
              where d.lote_id = $1 and ($5 or ($4 and d.n_rel > 0) or d.fila in (select f from um))
             union all
             select d.fila, d.%1$I, e.c
               from et e join public.posicion_uptime_equipos_der_unidades d on d.lote_id = $1 and d.fila = e.f
              where e.f not in (select f from um)),
           at as (select count(*) as n from public.posicion_uptime_equipos_der_tecnico d
                   where d.lote_id = $1 and d.n_rel = 0 and ($4 or d.fila in (select f from tm)))
      select coalesce(sum(iu.c), 0) + (select n from at), coalesce(sum(iu.c) filter (where iu.r is null), 0) + (select n from at)
        from iu
    $q$, v_col)
    into v_total, v_empty
    using v_l.id, coalesce(v_tm, '{}'), coalesce(v_um, '{}'), v_allt, v_allu;
    -- Grupos con valor que cubren la página (a lo sumo uno por resultado) y, en una sola lectura,
    -- sus resultados en el orden original con la posición de cada uno.
    execute format($q$
      with tm as (select f from unnest($2::integer[]) f),
           um as (select f from unnest($3::integer[]) f),
           et as (select x.u as f, count(*)::integer as c
                    from public.posicion_uptime_equipos_der_tecnico t join tm on tm.f = t.fila, unnest(t.rel) x(u)
                   where t.lote_id = $1 and not $4 and not $5 group by x.u),
           iu as (
             select d.%1$I as r, greatest(d.n_rel, 1) as c
               from public.posicion_uptime_equipos_der_unidades d
              where d.lote_id = $1 and d.%1$I is not null and ($5 or ($4 and d.n_rel > 0) or d.fila in (select f from um))
             union all
             select d.%1$I, e.c
               from et e join public.posicion_uptime_equipos_der_unidades d on d.lote_id = $1 and d.fila = e.f
              where d.%1$I is not null and e.f not in (select f from um)),
           g as (select iu.r, sum(iu.c) as n from iu group by iu.r),
           o as (select g.r, g.n, sum(g.n) over (order by g.r * $6) - g.n as s from g),
           w as (select o.r, o.s, greatest($7, o.s) - o.s as lo, least($7 + $8, o.s + o.n) - greatest($7, o.s) as need
                   from o where o.s < $7 + $8 and o.s + o.n > $7),
           p as (
             select d.%1$I as r, z.t, d.fila as u
               from public.posicion_uptime_equipos_der_unidades d,
                    lateral unnest(case when d.n_rel = 0 then array[null::integer] else d.rel end) z(t)
              where d.lote_id = $1 and d.%1$I in (select w.r from w)
                and (case when d.n_rel = 0 then ($5 or d.fila in (select f from um))
                          else ($5 or $4 or d.fila in (select f from um) or z.t in (select f from tm)) end)),
           k as (select p.*, row_number() over (partition by p.r order by p.t nulls last, p.u) as k from p)
      select coalesce(jsonb_agg(jsonb_build_array(w.s + k.k - 1, k.t, k.u) order by w.s + k.k), '[]')
        from k join w on w.r = k.r where k.k > w.lo and k.k <= w.lo + w.need
    $q$, v_col)
    into v_part
    using v_l.id, coalesce(v_tm, '{}'), coalesce(v_um, '{}'), v_allt, v_allu, p_dir, v_o, v_lim;
    v_pares := v_pares || v_part;
    -- Grupo vacío (al final)
    v_tt := v_total - v_empty;
    if v_o + v_lim > v_tt and v_empty > 0 then
      execute format($q$
        with tm as (select f from unnest($2::integer[]) f),
             um as (select f from unnest($3::integer[]) f),
             p as (
               select d.fila as t, null::integer as u
                 from public.posicion_uptime_equipos_der_tecnico d
                where d.lote_id = $1 and d.n_rel = 0 and ($4 or d.fila in (select f from tm))
               union all
               select z.t, d.fila
                 from public.posicion_uptime_equipos_der_unidades d,
                      lateral unnest(case when d.n_rel = 0 then array[null::integer] else d.rel end) z(t)
                where d.lote_id = $1 and d.%1$I is null
                  and (case when d.n_rel = 0 then ($5 or d.fila in (select f from um))
                            else ($5 or $4 or d.fila in (select f from um) or z.t in (select f from tm)) end))
        select coalesce(jsonb_agg(jsonb_build_array($6 + q.k - 1, q.t, q.u) order by q.k), '[]') from (
          select p.t, p.u, row_number() over (order by p.t nulls last, p.u) as k from p
           order by p.t nulls last, p.u offset $7 limit $8) q
      $q$, v_col)
      into v_part
      using v_l.id, coalesce(v_tm, '{}'), coalesce(v_um, '{}'), v_allt, v_allu,
            v_tt, greatest(v_o - v_tt, 0), v_o + v_lim - greatest(v_o, v_tt);
      v_pares := v_pares || v_part;
    end if;
  end if;

  -- Registros completos (todos los campos originales) de los resultados de la página.
  select jsonb_build_object(
           'publicado', true, 'servidor', true,
           'total_general', v_l.total_resultados, 'total', v_total,
           'registros', coalesce((
             select jsonb_agg(jsonb_build_object('n', (x.e ->> 0)::bigint + 1,
                      't', case when t.fila is null then null else jsonb_build_object('fila', t.fila, 'serie', t.serie, 'imei', t.imei,
                             'modelo', t.modelo, 'telefono', t.telefono, 'iccid', t.iccid) end,
                      'u', case when u.fila is null then null else jsonb_build_object('fila', u.fila, 'economico', u.economico,
                             'cliente', u.cliente, 'dispositivo_rastreo', u.dispositivo_rastreo, 'producto', u.producto,
                             'placas', u.placas, 'vin', u.vin, 'telefono', u.telefono, 'serie_satelital', u.serie_satelital,
                             'imei_camara', u.imei_camara) end)
                    order by (x.e ->> 0)::bigint)
               from jsonb_array_elements(v_pares) x(e)
               left join public.posicion_uptime_equipos_tecnico t on t.lote_id = v_l.id and t.fila = (x.e ->> 1)::integer
               left join public.posicion_uptime_equipos_unidades u on u.lote_id = v_l.id and u.fila = (x.e ->> 2)::integer), '[]'))
    into v_res;
  return v_res;
end;
$$;

-- ── 7. Permisos ─────────────────────────────────────────────────────────────
revoke all on function public.posicion_uptime_equipos_lote_eliminado() from public, anon, authenticated;
revoke all on function public.posicion_uptime_equipos_lote_preparable(uuid) from public, anon, authenticated;
revoke all on function public.posicion_uptime_equipos_derivados_iniciar(uuid) from public, anon;
revoke all on function public.posicion_uptime_equipos_derivados_agregar(uuid, text, jsonb) from public, anon;
revoke all on function public.posicion_uptime_equipos_derivados_avance(uuid) from public, anon;
revoke all on function public.posicion_uptime_equipos_derivados_error(uuid, text) from public, anon;
revoke all on function public.posicion_uptime_equipos_derivados_finalizar(uuid) from public, anon;
revoke all on function public.posicion_uptime_equipos_publicar(uuid) from public, anon;
revoke all on function public.posicion_uptime_equipos_buscar(text, text, integer, integer, integer) from public, anon;
revoke all on function public.posicion_uptime_equipos_pendiente(uuid, text, integer) from public, anon, authenticated;
revoke all on function public.posicion_uptime_equipos_iniciar(text, integer, text, integer, text) from public, anon;
revoke all on function public.posicion_uptime_equipos_agregar(uuid, text, jsonb) from public, anon;
revoke all on function public.posicion_uptime_equipos_avance(uuid) from public, anon;
revoke all on function public.posicion_uptime_equipos_registros(uuid, text, integer, integer) from public, anon;
grant execute on function public.posicion_uptime_equipos_derivados_iniciar(uuid) to authenticated;
grant execute on function public.posicion_uptime_equipos_derivados_agregar(uuid, text, jsonb) to authenticated;
grant execute on function public.posicion_uptime_equipos_derivados_avance(uuid) to authenticated;
grant execute on function public.posicion_uptime_equipos_derivados_error(uuid, text) to authenticated;
grant execute on function public.posicion_uptime_equipos_derivados_finalizar(uuid) to authenticated;
grant execute on function public.posicion_uptime_equipos_publicar(uuid) to authenticated;
grant execute on function public.posicion_uptime_equipos_buscar(text, text, integer, integer, integer) to authenticated;
grant execute on function public.posicion_uptime_equipos_iniciar(text, integer, text, integer, text) to authenticated;
grant execute on function public.posicion_uptime_equipos_agregar(uuid, text, jsonb) to authenticated;
grant execute on function public.posicion_uptime_equipos_avance(uuid) to authenticated;
grant execute on function public.posicion_uptime_equipos_registros(uuid, text, integer, integer) to authenticated;

commit;
