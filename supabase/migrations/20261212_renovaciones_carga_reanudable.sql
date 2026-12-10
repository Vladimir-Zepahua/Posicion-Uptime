-- ════════════════════════════════════════════════════════════════════════════
-- Posicion-Uptime · Identificar renovaciones · Carga reanudable
-- Migración INCREMENTAL para ejecutar MANUALMENTE en Supabase → SQL Editor,
-- DESPUÉS de 20261211_catalogo_renovaciones.sql. No elimina tablas ni datos: la versión
-- publicada y los lotes en preparación se conservan.
--
-- Motivo: la publicación de 106,015 registros se interrumpía con 57014 (statement timeout)
-- alrededor del registro 70,000, con bloques de 1,000 y de 200. El punto de falla depende del
-- tamaño acumulado, no del bloque: cada inserción mantenía 7 índices trigram (184 MB con
-- 106,015 registros, más que la propia tabla). Además el navegador descartaba el lote ante
-- cualquier error y se perdía todo el avance.
--
-- Cambios
--   1. Lotes: columnas huella (SHA-256 del archivo, para reanudar solo con el mismo archivo) y
--      actualizado_en (última actividad; la limpieza de lotes abandonados usa 24 h sin actividad).
--   2. Índices: se conserva el índice trigram de b_todo (contiene todos los campos de búsqueda) y
--      se eliminan los 6 índices trigram por campo (b_serie, b_cliente, b_economico, b_placas,
--      b_vin, b_ids). Las columnas b_* se conservan. buscar() usa el índice de b_todo y después
--      filtra por la columna del campo elegido: los resultados no cambian.
--   3. agregar(): escritura IDEMPOTENTE. Una fila que ya existe con el mismo contenido se omite
--      (reenviar un bloque tras un tiempo de espera o una respuesta perdida no duplica); si el
--      contenido difiere, se rechaza (PU_RENOVACIONES_ROW_MISMATCH) sin cambiar nada.
--   4. avance(lote): avance real del lote en preparación propio (registros guardados, fechas,
--      primer registro pendiente, última actividad). Sin lote: el lote propio más reciente.
--   5. iniciar(..., huella): nueva variante con la huella del archivo (la anterior se conserva).
--   6. publicar(): además de las cantidades, valida la continuidad de filas (1..registros).
--
-- Seguridad: mismas reglas que 20261211 (RLS sin acceso directo, RPC SECURITY DEFINER con
-- search_path vacío, rol validado en el servidor, EXECUTE solo authenticated).
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── 1. Columnas nuevas en lotes ─────────────────────────────────────────────
alter table public.posicion_uptime_renovaciones_lotes add column if not exists huella text;
alter table public.posicion_uptime_renovaciones_lotes add column if not exists actualizado_en timestamptz;
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'posicion_uptime_renovaciones_lotes_huella_check') then
    alter table public.posicion_uptime_renovaciones_lotes
      add constraint posicion_uptime_renovaciones_lotes_huella_check check (huella is null or huella ~ '^[0-9a-f]{64}$');
  end if;
end $$;

-- ── 2. Índices trigram: solo b_todo ─────────────────────────────────────────
drop index if exists public.posicion_uptime_renovaciones_registros_b_serie;
drop index if exists public.posicion_uptime_renovaciones_registros_b_cliente;
drop index if exists public.posicion_uptime_renovaciones_registros_b_economico;
drop index if exists public.posicion_uptime_renovaciones_registros_b_placas;
drop index if exists public.posicion_uptime_renovaciones_registros_b_vin;
drop index if exists public.posicion_uptime_renovaciones_registros_b_ids;

-- ── 3. Búsqueda: índice de b_todo + filtro por la columna del campo ─────────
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

  -- b_todo contiene todos los campos de búsqueda: su índice selecciona los candidatos y la
  -- columna del campo elegido confirma la coincidencia (mismo resultado que antes).
  execute format($q$
    with m as (
      select r.fila, r.fecha_vencimiento as f,
             case when r.fecha_vencimiento is null then 4
                  when r.fecha_vencimiento < $2 then 1
                  when r.fecha_vencimiento = $2 then 2
                  else 3 end as g
        from public.posicion_uptime_renovaciones_registros r
       where r.lote_id = $1 and ($3 = '' or (r.b_todo like $4 and r.%I like $4))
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

-- ── 4. iniciar: limpieza por inactividad y variante con huella ──────────────
-- Variante anterior (sin huella): mismo comportamiento; la limpieza de lotes ajenos usa ahora
-- 24 h sin actividad (no 24 h desde su creación), para no borrar una carga que se está reanudando.
create or replace function public.posicion_uptime_renovaciones_iniciar(
  p_archivo text, p_registros integer, p_con_fecha integer, p_encabezados jsonb)
returns uuid
language plpgsql
volatile
security definer
set search_path to ''
as $$
begin
  return public.posicion_uptime_renovaciones_iniciar(p_archivo, p_registros, p_con_fecha, p_encabezados, null);
end;
$$;

create or replace function public.posicion_uptime_renovaciones_iniciar(
  p_archivo text, p_registros integer, p_con_fecha integer, p_encabezados jsonb, p_huella text)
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
                 where jsonb_typeof(e) <> 'string' or length(e #>> '{}') > 255)
     or (p_huella is not null and p_huella !~ '^[0-9a-f]{64}$') then
    raise exception 'PU_RENOVACIONES_INVALID_UPLOAD' using errcode = '22023';
  end if;
  select u.email into v_email from public.app_users u where u.auth_user_id = v_uid;

  -- Una carga nueva reemplaza la carga en preparación propia; las ajenas solo se limpian tras
  -- 24 h sin actividad.
  delete from public.posicion_uptime_renovaciones_lotes l
   where l.estado = 'preparacion'
     and (l.cargado_por = v_uid or coalesce(l.actualizado_en, l.creado_en) < now() - interval '24 hours');

  insert into public.posicion_uptime_renovaciones_lotes
         (estado, archivo, registros, con_fecha, encabezados, cargado_por, cargado_por_email, huella, actualizado_en)
  values ('preparacion', v_f, p_registros, p_con_fecha, p_encabezados, v_uid, v_email, p_huella, now())
  returning id into v_id;
  return v_id;
end;
$$;

-- ── 5. agregar: escritura idempotente ───────────────────────────────────────
-- p_registros: [{ "n": fila (1..registros), "c": [62 textos], "f": "AAAA-MM-DD" | null }, ...] (1..2000)
-- Devuelve cuántas filas del bloque eran nuevas (0 si el bloque ya estaba guardado).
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
  -- El bloqueo del lote serializa los envíos (por ejemplo, un reenvío tras una respuesta perdida).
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
  -- Idempotencia segura: si alguna fila ya existía (reenvío, superposición o número repetido en el
  -- bloque), cada fila enviada debe coincidir con la guardada. Si todas eran nuevas, no hace falta.
  if v_count < jsonb_array_length(p_registros) and exists (select 1 from jsonb_array_elements(p_registros) e
               join public.posicion_uptime_renovaciones_registros r
                 on r.lote_id = p_lote_id and r.fila = (e ->> 'n')::integer
              where r.campos <> e -> 'c' or r.fecha_vencimiento is distinct from (e ->> 'f')::date) then
    raise exception 'PU_RENOVACIONES_ROW_MISMATCH' using errcode = '22023';
  end if;

  update public.posicion_uptime_renovaciones_lotes l set actualizado_en = now() where l.id = p_lote_id;
  return v_count;
end;
$$;

-- ── 6. avance: avance real del lote en preparación propio ───────────────────
create or replace function public.posicion_uptime_renovaciones_avance(p_lote_id uuid)
returns table (lote_id uuid, archivo text, registros integer, con_fecha integer, huella text,
               creado_en timestamptz, actualizado_en timestamptz,
               cargados integer, fechas_cargadas integer, primera_pendiente integer, completo boolean)
language plpgsql
stable
security definer
set search_path to ''
as $$
#variable_conflict use_column
declare
  v_l   public.posicion_uptime_renovaciones_lotes%rowtype;
  v_n   integer; v_f integer; v_max integer; v_p integer;
begin
  if coalesce(public.posicion_uptime_current_role(), '') not in ('superadmin', 'admin') then
    raise exception 'PU_NOT_AUTHORIZED' using errcode = '42501';
  end if;
  select * into v_l
    from public.posicion_uptime_renovaciones_lotes l
   where l.estado = 'preparacion' and l.cargado_por = auth.uid()
     and (p_lote_id is null or l.id = p_lote_id)
   order by coalesce(l.actualizado_en, l.creado_en) desc
   limit 1;
  if not found then
    return;
  end if;
  select count(*), count(r.fecha_vencimiento), coalesce(max(r.fila), 0) into v_n, v_f, v_max
    from public.posicion_uptime_renovaciones_registros r where r.lote_id = v_l.id;
  if v_n = v_max then
    v_p := case when v_max >= v_l.registros then null else v_max + 1 end;    -- filas 1..v_max continuas
  else
    select min(g) into v_p from generate_series(1, v_l.registros) g
     where not exists (select 1 from public.posicion_uptime_renovaciones_registros r
                        where r.lote_id = v_l.id and r.fila = g);
  end if;
  return query select v_l.id, v_l.archivo, v_l.registros, v_l.con_fecha, v_l.huella, v_l.creado_en,
                      coalesce(v_l.actualizado_en, v_l.creado_en), v_n, v_f, v_p,
                      (v_n = v_l.registros and v_p is null and v_f = v_l.con_fecha);
end;
$$;

-- ── 7. publicar: cantidades + continuidad de filas ──────────────────────────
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
  v_n integer; v_f integer; c_n integer; c_f integer; c_min integer; c_max integer;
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
  -- Archivo completo: todas las filas 1..registros (la clave (lote_id, fila) impide repetidas,
  -- así que cantidad = registros, mínima = 1 y máxima = registros implica continuidad) y la
  -- misma cantidad de fechas declarada.
  select count(*), count(r.fecha_vencimiento), min(r.fila), max(r.fila) into c_n, c_f, c_min, c_max
    from public.posicion_uptime_renovaciones_registros r where r.lote_id = p_lote_id;
  if c_n <> v_n or c_min is distinct from 1 or c_max is distinct from v_n or c_f <> v_f then
    raise exception 'PU_RENOVACIONES_INCOMPLETE' using errcode = '22023';
  end if;

  delete from public.posicion_uptime_renovaciones_lotes l where l.estado = 'publicado';
  update public.posicion_uptime_renovaciones_lotes l
     set estado = 'publicado', publicado_en = now(), actualizado_en = now()
   where l.id = p_lote_id;

  return query
    select l.id, l.archivo, l.registros, l.con_fecha, l.registros - l.con_fecha, l.encabezados,
           l.publicado_en, l.cargado_por_email
      from public.posicion_uptime_renovaciones_lotes l
     where l.id = p_lote_id;
end;
$$;

-- ── 8. Permisos de las funciones nuevas (las reemplazadas conservan los suyos) ──
revoke all on function public.posicion_uptime_renovaciones_iniciar(text, integer, integer, jsonb, text) from public, anon;
revoke all on function public.posicion_uptime_renovaciones_avance(uuid)                                from public, anon;
grant execute on function public.posicion_uptime_renovaciones_iniciar(text, integer, integer, jsonb, text) to authenticated;
grant execute on function public.posicion_uptime_renovaciones_avance(uuid)                                to authenticated;

commit;
