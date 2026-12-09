-- SOLO LOCAL (réplica). Siembra un lote publicado y un catálogo IMEI anterior, como podría existir
-- en el proyecto, para comprobar que la verificación (con ROLLBACK) no los altera.
reset role;
insert into public.posicion_uptime_equipos_lotes (id, estado, archivo_tecnico, registros_tecnico, archivo_unidades, registros_unidades,
       cargado_por, cargado_por_email, publicado_en)
values ('22222222-2222-2222-2222-222222222222', 'publicado', 'tecnico_existente.xlsx', 2, 'unidades_existente.xlsx', 1,
        '00000000-0000-0000-0000-000000000002', 'ana.admin@tecnomotum.com', now());
insert into public.posicion_uptime_equipos_tecnico (lote_id, fila, serie, imei) values
  ('22222222-2222-2222-2222-222222222222', 1, 'E1', '1'), ('22222222-2222-2222-2222-222222222222', 2, 'E2', '2');
insert into public.posicion_uptime_equipos_unidades (lote_id, fila, cliente, dispositivo_rastreo) values
  ('22222222-2222-2222-2222-222222222222', 1, 'Cliente existente', 'E1');
insert into public.posicion_uptime_imei_versions (id, status, source, file_name, expected_records, uploaded_by, uploaded_by_email, published_at)
values ('33333333-3333-3333-3333-333333333333', 'published', 'excel', 'imei_anterior.xlsx', 1,
        '00000000-0000-0000-0000-000000000002', 'ana.admin@tecnomotum.com', now());
insert into public.posicion_uptime_imei_records (version_id, row_num, unit_id, modelo, imei)
values ('33333333-3333-3333-3333-333333333333', 1, 'U1', 'M', '1');
