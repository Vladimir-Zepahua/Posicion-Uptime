-- ════════════════════════════════════════════════════════════════════════════
-- Verificación de rendimiento de consultas (migración 20261214_consultas_rendimiento.sql)
-- Para ejecutar en Supabase → SQL Editor DESPUÉS de aplicar la migración.
--
-- · Todo corre en una transacción que termina en ROLLBACK: no deja usuarios, lotes ni cambios.
-- · Compara las búsquedas NUEVAS con las ANTERIORES (copias literales de las funciones de 20261212 y 20261213,
--   como funciones temporales de esta sesión): con la versión publicada real (si existe) y con datos sintéticos.
--   Los términos de búsqueda sobre datos reales se toman de los propios registros: el script no contiene datos de
--   clientes y no muestra ningún valor; solo informa cuántas comparaciones coinciden.
-- · Cada comprobación emite NOTICE «OK …»; cualquier fallo aborta con «FALLO …».
-- ════════════════════════════════════════════════════════════════════════════
begin;
reset role;
set local statement_timeout = 0;

-- ── P0. Funciones de referencia (versión anterior) y cuentas de prueba ─────
create function pg_temp.ref_renovaciones_buscar(
  p_texto text, p_campo text, p_hoy date, p_estado text, p_pagina integer, p_por_pagina integer)
returns jsonb
language plpgsql
stable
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

create function pg_temp.ref_accesorios_buscar(
  p_texto text, p_campo text, p_accesorio text, p_estado text, p_aplicabilidad text, p_posicion text,
  p_pagina integer, p_por_pagina integer)
returns jsonb
language plpgsql
stable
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

create function pg_temp.como(p_uid uuid) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_uid, 'role', 'authenticated')::text, true) $$;
do $$
declare v_a uuid := gen_random_uuid(); v_u uuid := gen_random_uuid(); v_off uuid := gen_random_uuid();
begin
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at) values
    ('00000000-0000-0000-0000-000000000000', v_a,   'authenticated','authenticated','prueba.rend.admin@tecnomotum.com',    '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_u,   'authenticated','authenticated','prueba.rend.user@tecnomotum.com',     '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_off, 'authenticated','authenticated','prueba.rend.inactivo@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values
    ('prueba.rend.admin@tecnomotum.com', v_a, 'admin', true), ('prueba.rend.user@tecnomotum.com', v_u, 'user', true),
    ('prueba.rend.inactivo@tecnomotum.com', v_off, 'user', false);
  perform set_config('pu.a', v_a::text, true); perform set_config('pu.u', v_u::text, true); perform set_config('pu.off', v_off::text, true);
  perform set_config('pu.otros', (select count(*) from public.posicion_uptime_imei_records)::text || '/' ||
                                 (select count(*) from public.posicion_uptime_equipos_lotes)::text, true);
  raise notice 'OK P0: funciones de referencia y cuentas de prueba (se revierten al final)';
end $$;

-- ── P1. Estructura, RLS, permisos e índices ─────────────────────────────────
do $$
declare t text := 'public.posicion_uptime_renovaciones_busqueda';
begin
  if not (select c.relrowsecurity from pg_class c where c.oid = t::regclass) then raise exception 'FALLO P1: RLS no habilitado en %', t; end if;
  if (select count(*) from pg_policies p where p.schemaname || '.' || p.tablename = t) <> 0 then raise exception 'FALLO P1: hay políticas en %', t; end if;
  if has_table_privilege('anon', t, 'select') or has_table_privilege('authenticated', t, 'select') or has_table_privilege('authenticated', t, 'insert')
     or has_table_privilege('authenticated', t, 'update') or has_table_privilege('authenticated', t, 'delete') then raise exception 'FALLO P1: acceso directo en %', t; end if;
  if to_regclass('public.posicion_uptime_renovaciones_busqueda_b_todo') is null or to_regclass('public.posicion_uptime_renovaciones_busqueda_fecha') is null then
    raise exception 'FALLO P1: faltan índices de la tabla de búsqueda'; end if;
  if to_regclass('public.posicion_uptime_renovaciones_registros_b_todo') is not null or to_regclass('public.posicion_uptime_renovaciones_registros_fecha') is not null then
    raise exception 'FALLO P1: siguen los índices retirados de la tabla de registros'; end if;
  if has_function_privilege('authenticated', 'public.posicion_uptime_renovaciones_histograma(uuid)', 'execute')
     or has_function_privilege('anon', 'public.posicion_uptime_renovaciones_histograma(uuid)', 'execute') then raise exception 'FALLO P1: histograma ejecutable por clientes'; end if;
  if has_function_privilege('anon', 'public.posicion_uptime_renovaciones_buscar(text,text,date,text,integer,integer)', 'execute')
     or has_function_privilege('anon', 'public.posicion_uptime_accesorios_buscar(text,text,text,text,text,text,integer,integer)', 'execute')
     or not has_function_privilege('authenticated', 'public.posicion_uptime_renovaciones_buscar(text,text,date,text,integer,integer)', 'execute')
     or not has_function_privilege('authenticated', 'public.posicion_uptime_accesorios_buscar(text,text,text,text,text,text,integer,integer)', 'execute') then
    raise exception 'FALLO P1: permisos EXECUTE incorrectos'; end if;
  if not (select bool_and(p.prosecdef and p.proconfig @> array['search_path=""']) from pg_proc p
           where p.oid in ('public.posicion_uptime_renovaciones_buscar(text,text,date,text,integer,integer)'::regprocedure,
                           'public.posicion_uptime_renovaciones_agregar(uuid,jsonb)'::regprocedure, 'public.posicion_uptime_renovaciones_publicar(uuid)'::regprocedure,
                           'public.posicion_uptime_accesorios_buscar(text,text,text,text,text,text,integer,integer)'::regprocedure)) then
    raise exception 'FALLO P1: RPC sin SECURITY DEFINER o sin search_path vacío'; end if;
  raise notice 'OK P1: tabla de búsqueda sin acceso directo, índices nuevos y retirados, permisos';
end $$;

-- ── P2. Datos copiados: la tabla de búsqueda es idéntica a la de registros ─
do $$
declare n_r bigint; n_b bigint; dif bigint; l record;
begin
  select count(*) into n_r from public.posicion_uptime_renovaciones_registros;
  select count(*) into n_b from public.posicion_uptime_renovaciones_busqueda;
  select count(*) into dif from public.posicion_uptime_renovaciones_registros r
    left join public.posicion_uptime_renovaciones_busqueda b on b.lote_id = r.lote_id and b.fila = r.fila
   where b.fila is null or b.fecha_vencimiento is distinct from r.fecha_vencimiento or b.b_todo <> r.b_todo or b.b_serie <> r.b_serie
      or b.b_cliente <> r.b_cliente or b.b_economico <> r.b_economico or b.b_placas <> r.b_placas or b.b_vin <> r.b_vin or b.b_ids <> r.b_ids;
  if n_r <> n_b or dif <> 0 then raise exception 'FALLO P2: % registros, % de búsqueda, % diferencias', n_r, n_b, dif; end if;
  for l in select * from public.posicion_uptime_renovaciones_lotes x where x.estado = 'publicado' loop
    if l.fechas is distinct from public.posicion_uptime_renovaciones_histograma(l.id) then raise exception 'FALLO P2: histograma desactualizado'; end if;
  end loop;
  raise notice 'OK P2: % filas de búsqueda idénticas a los registros (fecha y campos normalizados); histograma de la versión publicada correcto', n_b;
end $$;

-- ── P3. Resultados iguales a la versión anterior con los datos publicados reales ─
select pg_temp.como(current_setting('pu.u')::uuid);
do $$
declare q text; c text; e text; h date; pp integer; a jsonb; b jsonb; n integer := 0; tot integer; terms text[]; lote uuid;
begin
  lote := public.posicion_uptime_renovaciones_lote_publicado();
  if lote is null then raise notice 'OK P3: sin versión publicada de renovaciones (se omite la comparación con datos reales)'; return; end if;
  -- Términos de los propios datos (no se muestran): 3 y 5 caracteres de distintos campos normalizados.
  select array_agg(t) into terms from (
    select distinct left(nullif(split_part(b.b_cliente, chr(31), 1), ''), 5) t from public.posicion_uptime_renovaciones_busqueda b where b.lote_id = lote and b.fila in (1, 2, 3)
    union select distinct left(nullif(b.b_economico, ''), 3) from public.posicion_uptime_renovaciones_busqueda b where b.lote_id = lote and b.fila in (1, 5)
    union select distinct right(nullif(split_part(b.b_serie, chr(31), 1), ''), 4) from public.posicion_uptime_renovaciones_busqueda b where b.lote_id = lote and b.fila in (1, 7)) z where t is not null;
  -- Muestra representativa (la versión anterior recorre toda la tabla en cada llamada).
  terms := array['', 'a', 'zz-no-existe-zz'] || coalesce(terms, '{}');
  foreach h in array array[current_date, current_date + 400] loop
    foreach q in array terms loop
      continue when h <> current_date and q <> '';
      foreach c in array (case when q = '' then array['todos'] else array['todos', 'cliente'] end) loop
        foreach e in array array['todos', 'vencida', 'hoy', 'vigente', 'sin_fecha'] loop
          a := public.posicion_uptime_renovaciones_buscar(q, c, h, e, 1, 20);
          tot := coalesce((a ->> 'filtrados')::integer, 0);
          foreach pp in array array[1, greatest(1, tot / 40), greatest(1, (tot + 19) / 20), (tot + 19) / 20 + 1] loop
            a := public.posicion_uptime_renovaciones_buscar(q, c, h, e, pp, 20);
            b := pg_temp.ref_renovaciones_buscar(q, c, h, e, pp, 20);
            n := n + 1;
            if a is distinct from b then raise exception 'FALLO P3: resultado distinto (texto de % caracteres, campo %, estado %, página %)', length(q), c, e, pp; end if;
          end loop;
        end loop;
      end loop;
    end loop;
  end loop;
  raise notice 'OK P3: % consultas de renovaciones sobre la versión publicada idénticas a la versión anterior', n;
end $$;
do $$
declare q text; c text; e text; pp integer; a jsonb; b jsonb; n integer := 0; total integer; lote uuid; terms text[];
begin
  lote := public.posicion_uptime_accesorios_lote_publicado();
  if lote is null then raise notice 'OK P3: sin versión publicada de accesorios (se omite la comparación con datos reales)'; return; end if;
  select registros into total from public.posicion_uptime_accesorios_lotes where id = lote;
  select array_agg(t) into terms from (select distinct left(nullif(r.b_cliente, ''), 4) t from public.posicion_uptime_accesorios_registros r
                                        where r.lote_id = lote and r.fila in (1, 2)) z where t is not null;
  terms := array['', '1', 'zz-no-existe-zz'] || coalesce(terms, '{}');
  foreach q in array terms loop
    foreach c in array (case when q = '' then array['todos'] else array['todos', 'cliente'] end) loop
      foreach e in array array['todos', 'instalado', 'sin_identificar'] loop
        foreach pp in array array[1, greatest(1, total / 40), (total + 19) / 20, (total + 19) / 20 + 1] loop
          a := public.posicion_uptime_accesorios_buscar(q, c, 'todos', e, 'todos', 'todos', pp, 20);
          b := pg_temp.ref_accesorios_buscar(q, c, 'todos', e, 'todos', 'todos', pp, 20);
          n := n + 1;
          if a is distinct from b then raise exception 'FALLO P3: accesorios distinto (campo %, estado %, página %)', c, e, pp; end if;
        end loop;
      end loop;
    end loop;
  end loop;
  foreach pp in array array[1, (total + 99) / 100, (total + 99) / 100 + 1] loop
    if public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', pp, 100)
       is distinct from pg_temp.ref_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', pp, 100) then
      raise exception 'FALLO P3: catálogo completo de accesorios distinto en la página % de 100', pp; end if;
    n := n + 1;
  end loop;
  raise notice 'OK P3: % consultas de accesorios sobre la versión publicada idénticas a la versión anterior', n;
end $$;

-- ── P4. Flujo completo con datos sintéticos (carga, publicación, histograma) ─
select pg_temp.como(current_setting('pu.a')::uuid);
set local role authenticated;
do $$
declare v uuid; regs jsonb; n integer; nf integer;
begin
  -- 40 suscripciones: fechas antes, en y después de hoy, sin fecha y repetidas; textos con acentos, % y _.
  select jsonb_agg(jsonb_build_object('n', i, 'f', case when i % 9 = 0 then null else to_char(current_date + ((i * 7) % 41) - 20, 'YYYY-MM-DD') end,
           'c', (select jsonb_agg(case k when 4 then 'FLOTA ÁGUILA ' || (i % 4) when 5 then 'RAZÓN 100%_' || (i % 3) when 32 then 'SER' || lpad(i::text, 5, '0')
                                         when 44 then 'ECO-' || (i % 6) when 0 then 'ID' || i else 'v' || k end order by k) from generate_series(0, 61) k)) order by i)
    into regs from generate_series(1, 40) i;
  select count(*) into nf from jsonb_array_elements(regs) e where e ->> 'f' is not null;
  v := public.posicion_uptime_renovaciones_iniciar('verificacion.xlsx', 40, nf, (select jsonb_agg('E' || i) from generate_series(1, 62) i), null);
  n := public.posicion_uptime_renovaciones_agregar(v, (select jsonb_agg(e order by o) from jsonb_array_elements(regs) with ordinality x(e, o) where o <= 20));
  n := public.posicion_uptime_renovaciones_agregar(v, regs);
  if n <> 20 then raise exception 'FALLO P4: el reenvío superpuesto guardó % filas nuevas (esperado 20)', n; end if;
  perform public.posicion_uptime_renovaciones_publicar(v);
  perform set_config('pu.v4', v::text, true); perform set_config('pu.regs', regs::text, true);
end $$;
reset role;
do $$ declare v uuid := current_setting('pu.v4')::uuid; begin
  if (select count(*) from public.posicion_uptime_renovaciones_busqueda b where b.lote_id = v) <> 40 then raise exception 'FALLO P4: tabla de búsqueda incompleta'; end if;
  if (select l.fechas from public.posicion_uptime_renovaciones_lotes l where l.id = v) is distinct from public.posicion_uptime_renovaciones_histograma(v) then
    raise exception 'FALLO P4: histograma no guardado al publicar'; end if;
  raise notice 'OK P4: carga idempotente en ambas tablas y histograma al publicar';
end $$;
select pg_temp.como(current_setting('pu.u')::uuid);
do $$
declare q text; c text; e text; h date; pp integer; n integer := 0;
begin
  foreach h in array array[current_date, current_date - 5, current_date + 30, current_date - 60] loop
    foreach q in array array['', 'aguila', 'ÁGUILA 1', '100%', '%_', '_', 'eco-1', 'ser0000', 'zz'] loop
      foreach c in array array['todos', 'serie', 'cliente', 'economico', 'ids'] loop
        continue when q = '' and c <> 'todos';
        foreach e in array array['todos', 'vencida', 'hoy', 'vigente', 'sin_fecha'] loop
          foreach pp in array array[1, 2, 3] loop
            if public.posicion_uptime_renovaciones_buscar(q, c, h, e, pp, 7) is distinct from pg_temp.ref_renovaciones_buscar(q, c, h, e, pp, 7) then
              raise exception 'FALLO P4: «%» % % % página % distinto a la versión anterior', q, c, h, e, pp; end if;
            n := n + 1;
          end loop;
        end loop;
      end loop;
    end loop;
  end loop;
  raise notice 'OK P4: % consultas sintéticas (fecha local antes, en y después del vencimiento; %% y _ literales) idénticas a la versión anterior', n;
end $$;
-- Publicación exige la tabla de búsqueda completa (la versión publicada no cambia)
select pg_temp.como(current_setting('pu.a')::uuid);
set local role authenticated;
do $$ declare v uuid; regs jsonb := current_setting('pu.regs')::jsonb; begin
  v := public.posicion_uptime_renovaciones_iniciar('incompleto.xlsx', 40, (select count(*) from jsonb_array_elements(regs) e where e ->> 'f' is not null)::integer,
                                                   (select jsonb_agg('E' || i) from generate_series(1, 62) i), null);
  perform public.posicion_uptime_renovaciones_agregar(v, regs);
  perform set_config('pu.v4b', v::text, true);
end $$;
reset role;
delete from public.posicion_uptime_renovaciones_busqueda b where b.lote_id = current_setting('pu.v4b')::uuid and b.fila = 7;
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_renovaciones_publicar(current_setting('pu.v4b')::uuid); raise exception 'FALLO P4: publicó sin la tabla de búsqueda completa';
  exception when others then if sqlerrm not like 'PU_RENOVACIONES_INCOMPLETE%' then raise; end if; end;
end $$;
reset role;
do $$ begin
  if public.posicion_uptime_renovaciones_lote_publicado() <> current_setting('pu.v4')::uuid then raise exception 'FALLO P4: cambió la versión publicada'; end if;
end $$;
set local role authenticated;
do $$ begin
  -- Reenviar el bloque completa la tabla de búsqueda (también para cargas iniciadas antes de la migración)
  perform public.posicion_uptime_renovaciones_agregar(current_setting('pu.v4b')::uuid, current_setting('pu.regs')::jsonb);
  perform public.posicion_uptime_renovaciones_publicar(current_setting('pu.v4b')::uuid);
  raise notice 'OK P4: publicar exige la tabla de búsqueda completa; el reenvío la completa y la publicación es atómica';
end $$;
-- Accesorios: catálogo completo (indicadores guardados y página por llave) igual a la versión anterior
do $$ declare v uuid; regs jsonb; begin
  select jsonb_agg(jsonb_build_object('n', i, 'c', (select jsonb_agg(case k when 0 then (100 + i % 7)::text when 1 then 'CLIENTE ' || (i % 7)
           when 2 then 'ECO-' || (i % 9) when 3 then (5000 + i)::text when 4 then case i % 5 when 0 then 'false' when 1 then '' else 'true' end
           else case (i + k) % 4 when 0 then 'NOT FOUND SENSOR' when 1 then 'E2, status:1, Instalado' when 2 then 'S1, status:0, No aplica' else 'status: 0, Desinstalado' end end
           order by k) from generate_series(0, 16) k)) order by i) into regs from generate_series(1, 53) i;
  v := public.posicion_uptime_accesorios_iniciar('verificacion.xlsx', 53, (select jsonb_agg('h' || i) from generate_series(1, 17) i), null);
  perform public.posicion_uptime_accesorios_agregar(v, regs);
  perform public.posicion_uptime_accesorios_publicar(v);
end $$;
reset role;
select pg_temp.como(current_setting('pu.u')::uuid);
do $$ declare pp integer; n integer := 0; begin
  foreach pp in array array[1, 2, 3, 4] loop
    if public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', pp, 20)
       is distinct from pg_temp.ref_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', pp, 20) then
      raise exception 'FALLO P4: catálogo de accesorios distinto en la página %', pp; end if;
    if public.posicion_uptime_accesorios_buscar('eco-1', 'economico', 'todos', 'instalado', 'todos', 'habilitada', pp, 7)
       is distinct from pg_temp.ref_accesorios_buscar('eco-1', 'economico', 'todos', 'instalado', 'todos', 'habilitada', pp, 7) then
      raise exception 'FALLO P4: búsqueda filtrada de accesorios distinta en la página %', pp; end if;
    n := n + 2;
  end loop;
  raise notice 'OK P4: % consultas de accesorios (catálogo completo y filtradas) idénticas a la versión anterior', n;
end $$;
reset role;

-- ── P5. Permisos por rol ────────────────────────────────────────────────────
select pg_temp.como(current_setting('pu.off')::uuid);
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_renovaciones_buscar('', 'todos', current_date, 'todos', 1, 20); raise exception 'FALLO P5: una cuenta inactiva consultó renovaciones';
  exception when others then if sqlerrm not like 'PU_NOT_AUTHORIZED%' then raise; end if; end;
  begin perform public.posicion_uptime_accesorios_buscar('', 'todos', 'todos', 'todos', 'todos', 'todos', 1, 20); raise exception 'FALLO P5: una cuenta inactiva consultó accesorios';
  exception when others then if sqlerrm not like 'PU_NOT_AUTHORIZED%' then raise; end if; end;
end $$;
reset role;
select pg_temp.como(current_setting('pu.u')::uuid);
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_renovaciones_agregar(current_setting('pu.v4')::uuid, '[]'); raise exception 'FALLO P5: el usuario escribió';
  exception when others then if sqlerrm not like 'PU_NOT_AUTHORIZED%' then raise; end if; end;
  begin perform 1 from public.posicion_uptime_renovaciones_busqueda limit 1; raise exception 'FALLO P5: el usuario leyó la tabla de búsqueda';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
set local role anon;
do $$ begin
  begin perform public.posicion_uptime_renovaciones_buscar('', 'todos', current_date, 'todos', 1, 20); raise exception 'FALLO P5: anon consultó';
  exception when insufficient_privilege then null; end;
  raise notice 'OK P5: cuenta inactiva y anon sin acceso; user sin escritura ni lectura directa';
end $$;
reset role;
do $$ begin
  if (select count(*) from public.posicion_uptime_imei_records)::text || '/' || (select count(*) from public.posicion_uptime_equipos_lotes)::text <> current_setting('pu.otros') then
    raise exception 'FALLO P6: cambiaron otros módulos'; end if;
  raise notice 'OK P6: catálogos IMEI y equipos sin cambios';
end $$;

rollback;

-- ── Reversión (solo si se decide volver a la versión anterior; NO forma parte de la verificación) ──
-- Restaurar las funciones buscar/agregar/publicar de 20261212 y buscar de 20261213 (volver a ejecutar sus
-- bloques create or replace) y recrear en la tabla de registros los índices retirados:
--   create index posicion_uptime_renovaciones_registros_fecha on public.posicion_uptime_renovaciones_registros (lote_id, fecha_vencimiento);
--   create index posicion_uptime_renovaciones_registros_b_todo on public.posicion_uptime_renovaciones_registros using gin (b_todo extensions.gin_trgm_ops);
-- La tabla de búsqueda y la columna lotes.fechas pueden conservarse (no afectan a la versión anterior).
