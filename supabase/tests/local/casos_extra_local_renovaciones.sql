-- Prueba LOCAL: siembra una versión publicada de 3 registros (como postgres) para comprobar que la
-- verificación funciona con datos previos y que su ROLLBACK los deja intactos.
insert into public.posicion_uptime_renovaciones_lotes (id, estado, archivo, registros, con_fecha, encabezados, cargado_por, cargado_por_email, publicado_en)
values ('11111111-1111-1111-1111-111111111111', 'publicado', 'previo.xlsx', 3, 2,
        (select jsonb_agg('Encabezado ' || i order by i) from generate_series(1, 62) i),
        gen_random_uuid(), 'previo@tecnomotum.com', now());
insert into public.posicion_uptime_renovaciones_registros (lote_id, fila, campos, fecha_vencimiento, b_ids, b_todo)
select '11111111-1111-1111-1111-111111111111', i,
       (select jsonb_agg(case when k = 0 then 'PREVIO-' || i else '' end order by k) from generate_series(0, 61) k),
       case when i < 3 then date '2027-01-01' end, 'previo-' || i, 'previo-' || i
  from generate_series(1, 3) i;
