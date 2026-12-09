-- SOLO LOCAL (réplica). Siembra un catálogo publicado (como si ya existiera en el proyecto)
-- para comprobar después que la verificación, que termina en ROLLBACK, no lo altera.
reset role;
insert into public.posicion_uptime_imei_versions (id, status, source, file_name, expected_records, uploaded_by, uploaded_by_email, published_at)
values ('11111111-1111-1111-1111-111111111111', 'published', 'excel', 'existente.xlsx', 3,
        '00000000-0000-0000-0000-000000000002', 'ana.admin@tecnomotum.com', now());
insert into public.posicion_uptime_imei_records (version_id, row_num, unit_id, modelo, imei) values
  ('11111111-1111-1111-1111-111111111111', 1, 'E-1', 'M', '1'),
  ('11111111-1111-1111-1111-111111111111', 2, 'E-1', 'M', '1'),
  ('11111111-1111-1111-1111-111111111111', 3, 'E-2', 'N', '2');
