-- Prueba LOCAL de rendimiento (no es para Supabase): 106,015 registros de 62 campos cargados por
-- bloques de 1,000 con las RPC reales, publicación y búsquedas. Se revierte al final.
begin;
reset role;
do $$
declare v_admin uuid := gen_random_uuid();
begin
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
  values ('00000000-0000-0000-0000-000000000000', v_admin, 'authenticated', 'authenticated', 'perf.renov@tecnomotum.com',
          '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values ('perf.renov@tecnomotum.com', v_admin, 'admin', true);
  perform set_config('pu.admin', v_admin::text, true);
end $$;
-- Registros de forma realista (valores de 6 a 40 caracteres; 1,300 sin fecha; duplicados).
create temp table perf_src as
select i as n,
  case when i % 82 = 0 then null else to_char(date '2024-01-01' + ((i * 37) % 1460), 'YYYY-MM-DD') end as f,
  (select jsonb_agg(case k
      when 0 then 'SUSADSHIS' || lpad((i % 100000)::text, 6, '0')
      when 1 then 'ESUS' || i when 2 then i::text
      when 4 then 'FLOTA ' || (i % 3000) when 5 then 'RAZÓN SOCIAL ' || (i % 3000) || ' SA DE CV'
      when 9 then 'CLIENTE PADRE ' || (i % 900) when 6 then (i % 50) || ' EQUIPOS'
      when 11 then case when i % 4 = 0 then 'BAJA' else 'ACTIVA' end
      when 32 then case when i % 3 = 0 then (352094080000000 + i)::text else (10000000 + i)::text end
      when 33 then case when i % 5 = 0 then 'ALM' || i else '' end
      when 34 then case when i % 7 = 0 then 'CORE' || i else '' end
      when 43 then (100000 + i)::text when 44 then 'ECO-' || (i % 20000)
      when 54 then '3ALFCYCS' || lpad(i::text, 9, '0') when 55 then 'PL' || (i % 50000)
      when 45 then 'Comentario de seguimiento de la suscripción número ' || i
      else 'VALOR ' || k || '-' || (i % 97) end order by k) from generate_series(0, 61) k) as c
  from generate_series(1, 106015) i;
grant select on perf_src to authenticated;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
do $$
declare v uuid; b int; t0 timestamptz; t1 timestamptz; mx interval := '0'; tot interval := '0'; nf int; r jsonb; q text; cc text;
begin
  select count(*) filter (where f is not null) into nf from perf_src;
  set local role authenticated;
  v := public.posicion_uptime_renovaciones_iniciar('perf.xlsx', 106015, nf, (select jsonb_agg('E' || i) from generate_series(1, 62) i));
  for b in 0..106 loop
    t0 := clock_timestamp();
    perform public.posicion_uptime_renovaciones_agregar(v, (select jsonb_agg(jsonb_build_object('n', n, 'f', f, 'c', c))
                                                              from perf_src where n > b * 1000 and n <= (b + 1) * 1000));
    t1 := clock_timestamp(); tot := tot + (t1 - t0); if t1 - t0 > mx then mx := t1 - t0; end if;
  end loop;
  raise notice 'PERF carga: 107 bloques de 1,000 · total % · bloque más lento %', tot, mx;
  t0 := clock_timestamp(); perform public.posicion_uptime_renovaciones_publicar(v);
  raise notice 'PERF publicar 106,015 registros: %', clock_timestamp() - t0;
  reset role; analyze public.posicion_uptime_renovaciones_registros; set local role authenticated;
  -- Reemplazo: segunda versión completa y publicación (borra la anterior).
  v := public.posicion_uptime_renovaciones_iniciar('perf2.xlsx', 106015, nf, (select jsonb_agg('E' || i) from generate_series(1, 62) i));
  reset role;
  insert into public.posicion_uptime_renovaciones_registros (lote_id, fila, campos, fecha_vencimiento, b_serie, b_cliente, b_economico, b_placas, b_vin, b_ids, b_todo)
  select v, r2.fila, r2.campos, r2.fecha_vencimiento, r2.b_serie, r2.b_cliente, r2.b_economico, r2.b_placas, r2.b_vin, r2.b_ids, r2.b_todo
    from public.posicion_uptime_renovaciones_registros r2 where r2.lote_id = public.posicion_uptime_renovaciones_lote_publicado();
  set local role authenticated;
  t0 := clock_timestamp(); perform public.posicion_uptime_renovaciones_publicar(v);
  raise notice 'PERF reemplazo atómico (borra 106,015 y publica 106,015): %', clock_timestamp() - t0;
  reset role; analyze public.posicion_uptime_renovaciones_registros; set local role authenticated;
  foreach q in array array['', '3520940800', 'flota 12', 'razon social 2999', 'eco-1999', 'pl4999', 'jcys3alf', 'esus10601', 'zz-no-existe', 'a'] loop
    foreach cc in array array['todos'] loop
      t0 := clock_timestamp();
      r := public.posicion_uptime_renovaciones_buscar(q, cc, date '2026-12-10', 'todos', 1, 20);
      raise notice 'PERF buscar «%» (%): % coincidencias · %', q, cc, r ->> 'total', clock_timestamp() - t0;
    end loop;
  end loop;
  t0 := clock_timestamp(); r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'vigente', 1000, 20);
  raise notice 'PERF página 1,000 de vigentes (catálogo completo): % · %', jsonb_array_length(r -> 'registros'), clock_timestamp() - t0;
  t0 := clock_timestamp(); r := public.posicion_uptime_renovaciones_buscar('cliente padre 5', 'cliente', date '2026-12-10', 'vencida', 3, 20);
  raise notice 'PERF cliente + filtro vencidas, página 3: % de % · %', jsonb_array_length(r -> 'registros'), r ->> 'filtrados', clock_timestamp() - t0;
  t0 := clock_timestamp(); perform public.posicion_uptime_renovaciones_eliminar();
  raise notice 'PERF eliminar 106,015: %', clock_timestamp() - t0;
end $$;
rollback;
