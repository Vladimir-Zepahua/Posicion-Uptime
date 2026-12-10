-- ════════════════════════════════════════════════════════════════════════════
-- Verificación de Identificar renovaciones (migración 20261211_catalogo_renovaciones.sql)
-- Para ejecutar en Supabase → SQL Editor DESPUÉS de aplicar la migración.
--
-- · Todo corre en una transacción que termina en ROLLBACK: no deja usuarios, lotes ni
--   cambios. Si ya hay una versión publicada, las pruebas la reemplazan y la eliminan
--   DENTRO de la transacción; el ROLLBACK la restaura.
-- · Crea, dentro de la transacción, tres cuentas de prueba en auth.users y
--   public.app_users (admin, user e inactiva) para probar los permisos por rol.
-- · Comprueba que los catálogos IMEI y de equipos no cambian.
-- · Cada comprobación emite NOTICE «OK …»; cualquier fallo aborta con «FALLO …».
-- ════════════════════════════════════════════════════════════════════════════
begin;

-- ── R0. Preparación (como postgres) ─────────────────────────────────────────
reset role;
-- Registro de prueba: 62 campos vacíos con los valores indicados por índice (base 0).
create function pg_temp.rn(p_n integer, p_f text, p_kv jsonb) returns jsonb
language sql immutable as $$
  select jsonb_build_object('n', p_n, 'f', p_f, 'c',
    (select jsonb_agg(coalesce(p_kv ->> i::text, '') order by i) from generate_series(0, 61) i));
$$;
grant execute on function pg_temp.rn(integer, text, jsonb) to authenticated;
create function pg_temp.enc() returns jsonb language sql immutable as $$
  select jsonb_agg('Encabezado ' || i order by i) from generate_series(1, 62) i;
$$;
grant execute on function pg_temp.enc() to authenticated;

do $$
declare
  v_admin uuid := gen_random_uuid(); v_user uuid := gen_random_uuid(); v_off uuid := gen_random_uuid();
  v_sa uuid;
begin
  select u.auth_user_id into v_sa from public.app_users u where u.role = 'superadmin' and u.auth_user_id is not null;
  if v_sa is null then raise exception 'FALLO R0: no hay SuperAdministrador vinculado'; end if;
  insert into auth.users (instance_id, id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at) values
    ('00000000-0000-0000-0000-000000000000', v_admin, 'authenticated','authenticated','prueba.renov.admin@tecnomotum.com',    '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_user,  'authenticated','authenticated','prueba.renov.user@tecnomotum.com',     '{"provider":"google","providers":["google"]}', '{}', now(), now()),
    ('00000000-0000-0000-0000-000000000000', v_off,   'authenticated','authenticated','prueba.renov.inactivo@tecnomotum.com', '{"provider":"google","providers":["google"]}', '{}', now(), now());
  insert into public.app_users (email, auth_user_id, role, is_active) values
    ('prueba.renov.admin@tecnomotum.com',    v_admin, 'admin', true),
    ('prueba.renov.user@tecnomotum.com',     v_user,  'user',  true),
    ('prueba.renov.inactivo@tecnomotum.com', v_off,   'admin', false);
  perform set_config('pu.sa',    v_sa::text,    true);
  perform set_config('pu.admin', v_admin::text, true);
  perform set_config('pu.user',  v_user::text,  true);
  perform set_config('pu.off',   v_off::text,   true);
  perform set_config('pu.base_lote', coalesce(public.posicion_uptime_renovaciones_lote_publicado()::text, ''), true);
  perform set_config('pu.base_n', (select count(*) from public.posicion_uptime_renovaciones_registros r
                                     where r.lote_id = public.posicion_uptime_renovaciones_lote_publicado())::text, true);
  perform set_config('pu.imei_v', (select count(*) from public.posicion_uptime_imei_versions)::text, true);
  perform set_config('pu.imei_r', (select count(*) from public.posicion_uptime_imei_records)::text, true);
  perform set_config('pu.eq_l',   (select count(*) from public.posicion_uptime_equipos_lotes)::text, true);
  perform set_config('pu.eq_t',   (select count(*) from public.posicion_uptime_equipos_tecnico)::text, true);
  raise notice 'OK R0: cuentas de prueba creadas (se revierten al final)';
end $$;

-- ── R1. Estructura, RLS y permisos ──────────────────────────────────────────
do $$
declare f text; t text;
begin
  foreach t in array array['public.posicion_uptime_renovaciones_lotes', 'public.posicion_uptime_renovaciones_registros'] loop
    if not (select c.relrowsecurity from pg_class c where c.oid = t::regclass) then
      raise exception 'FALLO R1: RLS no está habilitado en %', t; end if;
    if has_table_privilege('anon', t, 'select') or has_table_privilege('anon', t, 'insert')
       or has_table_privilege('authenticated', t, 'select') or has_table_privilege('authenticated', t, 'insert')
       or has_table_privilege('authenticated', t, 'update') or has_table_privilege('authenticated', t, 'delete')
       or has_table_privilege('authenticated', t, 'truncate') then
      raise exception 'FALLO R1: acceso directo permitido en %', t; end if;
  end loop;
  foreach f in array array[
    'public.posicion_uptime_renovaciones_info()',
    'public.posicion_uptime_renovaciones_buscar(text,text,date,text,integer,integer)',
    'public.posicion_uptime_renovaciones_iniciar(text,integer,integer,jsonb)',
    'public.posicion_uptime_renovaciones_agregar(uuid,jsonb)',
    'public.posicion_uptime_renovaciones_publicar(uuid)', 'public.posicion_uptime_renovaciones_descartar(uuid)',
    'public.posicion_uptime_renovaciones_eliminar()'] loop
    if has_function_privilege('anon', f, 'execute') then raise exception 'FALLO R1: anon puede ejecutar %', f; end if;
    if not has_function_privilege('authenticated', f, 'execute') then raise exception 'FALLO R1: authenticated no puede ejecutar %', f; end if;
    if not (select p.prosecdef and p.proconfig @> array['search_path=""'] from pg_proc p where p.oid = f::regprocedure) then
      raise exception 'FALLO R1: % no es SECURITY DEFINER con search_path vacío', f; end if;
  end loop;
  foreach f in array array['public.posicion_uptime_renovaciones_norm(text)', 'public.posicion_uptime_renovaciones_lote_publicado()'] loop
    if has_function_privilege('anon', f, 'execute') or has_function_privilege('authenticated', f, 'execute') then
      raise exception 'FALLO R1: la función auxiliar % es ejecutable por clientes', f; end if;
    if not (select p.proconfig @> array['search_path=""'] from pg_proc p where p.oid = f::regprocedure) then
      raise exception 'FALLO R1: % sin search_path vacío', f; end if;
  end loop;
  raise notice 'OK R1: RLS en las 2 tablas, sin acceso directo, EXECUTE solo authenticated, SECURITY DEFINER + search_path vacío, auxiliares sin EXECUTE';
end $$;

-- ── R2. anon ────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims', '{"role":"anon"}', true);
set local role anon;
do $$ begin
  begin perform 1 from public.posicion_uptime_renovaciones_registros limit 1;
        raise exception 'FALLO R2: anon leyó registros';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_renovaciones_buscar('', 'todos', current_date, 'todos', 1, 20);
        raise exception 'FALLO R2: anon ejecutó buscar';
  exception when insufficient_privilege then null; end;
  begin perform * from public.posicion_uptime_renovaciones_info();
        raise exception 'FALLO R2: anon ejecutó info';
  exception when insufficient_privilege then null; end;
  raise notice 'OK R2: anon sin lectura ni EXECUTE';
end $$;
reset role;

-- ── R3. user: solo lectura ──────────────────────────────────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.user'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare r jsonb;
begin
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 20);
  if current_setting('pu.base_lote') = '' and (r ->> 'publicado')::boolean then
    raise exception 'FALLO R3: buscar indica una versión publicada inexistente'; end if;
  if current_setting('pu.base_lote') <> '' and (r ->> 'total')::int <> current_setting('pu.base_n')::int then
    raise exception 'FALLO R3: user no ve la versión vigente completa (%)', r ->> 'total'; end if;
  begin perform public.posicion_uptime_renovaciones_iniciar('x.xlsx', 1, 0, pg_temp.enc());
        raise exception 'FALLO R3: user inició una carga';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_renovaciones_publicar(gen_random_uuid());
        raise exception 'FALLO R3: user publicó';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_renovaciones_eliminar();
        raise exception 'FALLO R3: user eliminó';
  exception when insufficient_privilege then null; end;
  begin perform 1 from public.posicion_uptime_renovaciones_registros limit 1;
        raise exception 'FALLO R3: lectura directa de registros permitida';
  exception when insufficient_privilege then null; end;
  begin insert into public.posicion_uptime_renovaciones_lotes (archivo, registros, con_fecha, encabezados, cargado_por, cargado_por_email)
        values ('x', 1, 0, pg_temp.enc(), gen_random_uuid(), 'x');
        raise exception 'FALLO R3: INSERT directo permitido';
  exception when insufficient_privilege then null; end;
  raise notice 'OK R3: user consulta y no puede cargar, publicar, eliminar ni leer o escribir directamente';
end $$;
reset role;

-- ── R4. Usuario inactivo: sin acceso ────────────────────────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.off'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$ begin
  begin perform public.posicion_uptime_renovaciones_buscar('', 'todos', current_date, 'todos', 1, 20);
        raise exception 'FALLO R4: inactivo consultó';
  exception when insufficient_privilege then null; end;
  begin perform * from public.posicion_uptime_renovaciones_info();
        raise exception 'FALLO R4: inactivo leyó metadatos';
  exception when insufficient_privilege then null; end;
  begin perform public.posicion_uptime_renovaciones_iniciar('x.xlsx', 1, 0, pg_temp.enc());
        raise exception 'FALLO R4: inactivo (rol admin) inició una carga';
  exception when insufficient_privilege then null; end;
  raise notice 'OK R4: usuario inactivo sin consulta, metadatos ni carga';
end $$;
reset role;

-- ── R5. admin: carga por bloques y publicación ──────────────────────────────
-- Índices: 0 ID externo · 1 Nombre · 2 ID BS · 4 Flota · 5 Razón Social · 6 Base Fact. · 7 ID ERP
-- 8 ID Plataforma · 9 Cliente Padre · 11 Estatus · 32 Serial Dispositivo · 33 Identificador Almacén
-- 34 Serial Core · 43 Asset ID · 44 Económico · 50 Fecha de Vencimiento · 54 VIN · 55 Placas
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare v uuid; n int; r jsonb; m record;
begin
  v := public.posicion_uptime_renovaciones_iniciar(' base_prueba.xlsx ', 8, 6, pg_temp.enc());
  n := public.posicion_uptime_renovaciones_agregar(v, jsonb_build_array(
    pg_temp.rn(1, '2026-12-01', '{"0":"SUS-001","1":"ESUS1","2":"001","4":"TRANSPORTES ÁGUILA","5":"Águila SA de CV","9":"GRUPO AGUILA","11":"ACTIVA","32":"352094081234567","44":"ECO-0007","50":"12/1/26","54":"3ALFCYCS3JDJR7465","55":"AB-12-CD"}'),
    pg_temp.rn(2, '2026-12-10', '{"0":"SUS-002","1":"ESUS2","2":"002","4":"TRANSPORTES ÁGUILA","11":"ACTIVA","32":"0001234","44":"ECO-0008"}'),
    pg_temp.rn(3, '2027-01-15', '{"0":"SUS-003","1":"ESUS3","2":"003","4":"LOGÍSTICA NORTE","11":"BAJA","33":"ALM-55","44":"N-1"}'),
    pg_temp.rn(4, null,         '{"0":"SUS-004","1":"ESUS4","2":"004","4":"LOGÍSTICA NORTE","11":"ACTIVA","34":"CORE-9","43":"777"}')));
  if n <> 4 then raise exception 'FALLO R5: bloque 1 insertó % filas', n; end if;
  n := public.posicion_uptime_renovaciones_agregar(v, jsonb_build_array(
    pg_temp.rn(5, '2025-06-30', '{"0":"SUS-005","1":"ESUS5","2":"005","4":"100% REAL_CO","11":"BAJA","7":"ERP-9","8":"PLAT-3"}'),
    pg_temp.rn(6, '2026-12-11', '{"0":"SUS-006","1":"ESUS6","2":"006","4":"OTRO","11":"ACTIVA","55":"XYZ-999"}'),
    pg_temp.rn(7, null,         '{"0":"SUS-007","1":"ESUS7","2":"007","4":"OTRO","11":"ACTIVA"}'),
    pg_temp.rn(8, '2026-12-11', '{"0":"SUS-006","1":"ESUS6","2":"006","4":"OTRO","11":"ACTIVA","55":"XYZ-999"}')));
  if n <> 4 then raise exception 'FALLO R5: bloque 2 insertó % filas', n; end if;
  -- El lote en preparación no es visible.
  r := public.posicion_uptime_renovaciones_buscar('SUS-00', 'todos', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'publicado')::boolean and (r ->> 'total')::int >= 8 then
    raise exception 'FALLO R5: el lote en preparación es visible'; end if;
  select * into m from public.posicion_uptime_renovaciones_publicar(v);
  if m.archivo <> 'base_prueba.xlsx' or m.registros <> 8 or m.con_fecha <> 6 or m.sin_fecha <> 2
     or jsonb_array_length(m.encabezados) <> 62 or m.publicado_por <> 'prueba.renov.admin@tecnomotum.com' or m.publicado_en is null then
    raise exception 'FALLO R5: metadatos incorrectos %', row_to_json(m); end if;
  select * into m from public.posicion_uptime_renovaciones_info();
  if m.lote_id <> v or m.registros <> 8 then raise exception 'FALLO R5: info no devuelve la versión publicada'; end if;
  raise notice 'OK R5: carga en 2 bloques, lote invisible hasta publicar, publicación con metadatos (archivo, 8 registros, 6 con fecha, 2 sin fecha, 62 encabezados)';
end $$;
reset role;

-- ── R6. Búsqueda y vigencia (como user) ─────────────────────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.user'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare r jsonb; ids text;
begin
  -- Catálogo completo con fecha local 2026-12-10.
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 8 or (r ->> 'vencidas')::int <> 2 or (r ->> 'hoy')::int <> 1
     or (r ->> 'vigentes')::int <> 3 or (r ->> 'sin_fecha')::int <> 2 or (r ->> 'filtrados')::int <> 8 then
    raise exception 'FALLO R6: conteos por vigencia incorrectos %', r - 'registros'; end if;
  -- Orden: vencidas (más reciente primero), hoy, vigentes (más próxima primero, a igualdad por fila), sin fecha.
  select string_agg(x ->> 'fila', ',' order by o) into ids from jsonb_array_elements(r -> 'registros') with ordinality t(x, o);
  if ids <> '1,5,2,6,8,3,4,7' then raise exception 'FALLO R6: orden incorrecto %', ids; end if;
  raise notice 'OK R6a: vigencia con la fecha local recibida (2 vencidas, 1 hoy, 3 vigentes, 2 sin fecha) y orden requerido';

  -- Cambio de fecha local: el mismo catálogo con 2026-12-11.
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-11', 'todos', 1, 20);
  if (r ->> 'vencidas')::int <> 3 or (r ->> 'hoy')::int <> 2 or (r ->> 'vigentes')::int <> 1 then
    raise exception 'FALLO R6: la vigencia no cambia con la fecha %', r - 'registros'; end if;
  raise notice 'OK R6b: al cambiar la fecha local cambian las vigencias (3 vencidas, 2 hoy, 1 vigente)';

  -- Estatus administrativo independiente: BAJA con fecha futura sigue VIGENTE por fecha.
  r := public.posicion_uptime_renovaciones_buscar('SUS-003', 'ids', date '2026-12-10', 'vigente', 1, 20);
  if (r ->> 'filtrados')::int <> 1 or r -> 'registros' -> 0 -> 'campos' ->> 11 <> 'BAJA' then
    raise exception 'FALLO R6: BAJA con fecha futura no aparece como vigente'; end if;
  r := public.posicion_uptime_renovaciones_buscar('SUS-001', 'ids', date '2026-12-10', 'vencida', 1, 20);
  if (r ->> 'filtrados')::int <> 1 or r -> 'registros' -> 0 -> 'campos' ->> 11 <> 'ACTIVA' then
    raise exception 'FALLO R6: ACTIVA con fecha pasada no aparece como vencida'; end if;
  raise notice 'OK R6c: Estatus Suscripcion (BAJA/ACTIVA) independiente de la vigencia calculada';

  -- Búsqueda parcial, sin mayúsculas ni acentos, por cada campo.
  r := public.posicion_uptime_renovaciones_buscar('aguila', 'cliente', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 2 then raise exception 'FALLO R6: cliente sin acentos (%)', r ->> 'total'; end if;
  if r -> 'registros' -> 0 -> 'coincide' <> '[4, 5, 9]'::jsonb then
    raise exception 'FALLO R6: campos de coincidencia %', r -> 'registros' -> 0 -> 'coincide'; end if;
  r := public.posicion_uptime_renovaciones_buscar('08123', 'serie', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'coincide' <> '[32]'::jsonb then
    raise exception 'FALLO R6: IMEI de 15 dígitos en Serial Dispositivo'; end if;
  r := public.posicion_uptime_renovaciones_buscar('0001234', 'serie', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'campos' ->> 32 <> '0001234' then
    raise exception 'FALLO R6: ceros iniciales'; end if;
  r := public.posicion_uptime_renovaciones_buscar('alm-5', 'serie', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'coincide' <> '[33]'::jsonb then raise exception 'FALLO R6: Identificador Almacen'; end if;
  r := public.posicion_uptime_renovaciones_buscar('core-9', 'serie', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'coincide' <> '[34]'::jsonb then raise exception 'FALLO R6: Serial Core'; end if;
  r := public.posicion_uptime_renovaciones_buscar('eco-000', 'economico', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 2 then raise exception 'FALLO R6: Económico'; end if;
  r := public.posicion_uptime_renovaciones_buscar('xyz-9', 'placas', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 2 then raise exception 'FALLO R6: Placas y duplicados'; end if;
  r := public.posicion_uptime_renovaciones_buscar('jdjr74', 'vin', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO R6: VIN'; end if;
  r := public.posicion_uptime_renovaciones_buscar('erp-9', 'ids', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'coincide' <> '[7]'::jsonb then raise exception 'FALLO R6: ID Cliente ERP'; end if;
  r := public.posicion_uptime_renovaciones_buscar('plat-3', 'ids', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO R6: ID Cliente Plataforma'; end if;
  r := public.posicion_uptime_renovaciones_buscar('777', 'ids', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'coincide' <> '[43]'::jsonb then raise exception 'FALLO R6: Asset ID'; end if;
  r := public.posicion_uptime_renovaciones_buscar('esus4', 'ids', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'coincide' <> '[1]'::jsonb then raise exception 'FALLO R6: Nombre de la Suscripcion'; end if;
  r := public.posicion_uptime_renovaciones_buscar('ECO-0007', 'placas', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 0 then raise exception 'FALLO R6: el selector de campo no restringe la búsqueda'; end if;
  r := public.posicion_uptime_renovaciones_buscar('eco-0007', 'todos', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 or r -> 'registros' -> 0 -> 'coincide' <> '[44]'::jsonb then raise exception 'FALLO R6: Todos'; end if;
  -- Comodines literales: «%» y «_» no actúan como comodín.
  r := public.posicion_uptime_renovaciones_buscar('100%', 'cliente', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO R6: «%%» literal'; end if;
  r := public.posicion_uptime_renovaciones_buscar('l_co', 'cliente', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 1 then raise exception 'FALLO R6: «_» literal'; end if;
  r := public.posicion_uptime_renovaciones_buscar('s_s', 'todos', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 0 then raise exception 'FALLO R6: «_» actuó como comodín'; end if;
  raise notice 'OK R6d: búsqueda parcial sin mayúsculas ni acentos por Serie/IMEI, Cliente, Económico, Placas, VIN e IDs, con el campo de coincidencia';

  -- Duplicados conservados y paginación.
  r := public.posicion_uptime_renovaciones_buscar('sus-006', 'ids', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 2 then raise exception 'FALLO R6: duplicados no conservados'; end if;
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 2, 3);
  select string_agg(x ->> 'fila', ',' order by o) into ids from jsonb_array_elements(r -> 'registros') with ordinality t(x, o);
  if ids <> '6,8,3' or (r ->> 'total')::int <> 8 then raise exception 'FALLO R6: paginación %', ids; end if;
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'sin_fecha', 1, 20);
  if (r ->> 'filtrados')::int <> 2 or (r ->> 'total')::int <> 8 or jsonb_array_length(r -> 'registros') <> 2 then
    raise exception 'FALLO R6: filtro por estado'; end if;
  -- Los 62 campos originales se devuelven sin cambios.
  r := public.posicion_uptime_renovaciones_buscar('sus-001', 'ids', date '2026-12-10', 'todos', 1, 20);
  if jsonb_array_length(r -> 'registros' -> 0 -> 'campos') <> 62 or r -> 'registros' -> 0 -> 'campos' ->> 50 <> '12/1/26'
     or r -> 'registros' -> 0 -> 'campos' ->> 4 <> 'TRANSPORTES ÁGUILA' or r -> 'registros' -> 0 ->> 'fecha' <> '2026-12-01' then
    raise exception 'FALLO R6: campos originales alterados'; end if;
  raise notice 'OK R6e: duplicados conservados, paginación desde el servidor, filtro por estado y 62 campos originales';

  -- Parámetros inválidos.
  begin perform public.posicion_uptime_renovaciones_buscar('', 'otro', current_date, 'todos', 1, 20);
        raise exception 'FALLO R6: campo inválido aceptado';
  exception when invalid_parameter_value then null; end;
  begin perform public.posicion_uptime_renovaciones_buscar('', 'todos', current_date, 'todos', 1, 101);
        raise exception 'FALLO R6: más de 100 por página aceptado';
  exception when invalid_parameter_value then null; end;
  begin perform public.posicion_uptime_renovaciones_buscar('', 'todos', null, 'todos', 1, 20);
        raise exception 'FALLO R6: fecha nula aceptada';
  exception when invalid_parameter_value then null; end;
  raise notice 'OK R6f: parámetros inválidos rechazados';
end $$;
reset role;

-- ── R7. Registros inválidos y publicación incompleta: la versión vigente se conserva ──
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare v uuid; r jsonb; bad jsonb;
begin
  v := public.posicion_uptime_renovaciones_iniciar('incompleto.xlsx', 3, 1, pg_temp.enc());
  foreach bad in array array[
    jsonb_build_array(jsonb_build_object('n', 1, 'f', null::text, 'c', (select jsonb_agg('x'::text) from generate_series(1, 61)))),   -- 61 campos
    jsonb_build_array(jsonb_build_object('n', 1, 'f', null::text, 'c', (select jsonb_agg(1) from generate_series(1, 62)))),     -- no texto
    jsonb_build_array(pg_temp.rn(1, null, '{}')),                                                                        -- fila vacía
    jsonb_build_array(pg_temp.rn(1, 'no-es-fecha', '{"0":"A"}')),                                                         -- fecha inválida
    jsonb_build_array(pg_temp.rn(4, null, '{"0":"A"}')),                                                                  -- fila > registros
    jsonb_build_array(pg_temp.rn(1, null, '{"0":"A"}'), pg_temp.rn(1, null, '{"0":"B"}')),                                -- fila repetida
    jsonb_build_array(pg_temp.rn(1, null, jsonb_build_object('45', repeat('x', 4001))))] loop                            -- > 4000 caracteres
    begin perform public.posicion_uptime_renovaciones_agregar(v, bad);
          raise exception 'FALLO R7: se aceptó un bloque inválido %', left(bad::text, 80);
    exception when invalid_parameter_value then null; end;
  end loop;
  perform public.posicion_uptime_renovaciones_agregar(v, jsonb_build_array(pg_temp.rn(1, '2026-01-01', '{"0":"A"}'), pg_temp.rn(2, null, '{"0":"B"}')));
  begin perform public.posicion_uptime_renovaciones_publicar(v);
        raise exception 'FALLO R7: se publicó un archivo incompleto';
  exception when invalid_parameter_value then null; end;
  -- Cantidad de fechas distinta a la declarada.
  perform public.posicion_uptime_renovaciones_agregar(v, jsonb_build_array(pg_temp.rn(3, '2026-01-02', '{"0":"C"}')));
  begin perform public.posicion_uptime_renovaciones_publicar(v);
        raise exception 'FALLO R7: se publicó con fechas distintas a las declaradas';
  exception when invalid_parameter_value then null; end;
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 8 then raise exception 'FALLO R7: la versión vigente cambió'; end if;
  if not public.posicion_uptime_renovaciones_descartar(v) then raise exception 'FALLO R7: no se descartó el lote'; end if;
  raise notice 'OK R7: bloques inválidos (61 campos, no texto, fila vacía, fecha inválida, fila fuera de rango, repetida, > 4000) y publicación incompleta rechazados; versión vigente intacta';
end $$;
reset role;

-- ── R8. Lotes aislados por administrador ────────────────────────────────────
do $$
declare v uuid;
begin
  perform set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
  set local role authenticated;
  v := public.posicion_uptime_renovaciones_iniciar('ajeno.xlsx', 1, 0, pg_temp.enc());
  reset role;
  perform set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.sa'), 'role', 'authenticated')::text, true);
  set local role authenticated;
  begin perform public.posicion_uptime_renovaciones_agregar(v, jsonb_build_array(pg_temp.rn(1, null, '{"0":"A"}')));
        raise exception 'FALLO R8: otro administrador agregó registros a un lote ajeno';
  exception when no_data_found then null; end;
  begin perform public.posicion_uptime_renovaciones_publicar(v);
        raise exception 'FALLO R8: otro administrador publicó un lote ajeno';
  exception when no_data_found then null; end;
  reset role;
  raise notice 'OK R8: un administrador no puede agregar ni publicar el lote de otro';
end $$;

-- ── R9. Reemplazo atómico con más de 2,000 registros (SuperAdministrador) ───
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.sa'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare v uuid; r jsonb; m record;
begin
  v := public.posicion_uptime_renovaciones_iniciar('reemplazo.xlsx', 4500, 4000, pg_temp.enc());
  perform public.posicion_uptime_renovaciones_agregar(v, (select jsonb_agg(pg_temp.rn(i, case when i <= 4000 then '2027-01-01' end,
            jsonb_build_object('0', 'R-' || i, '4', 'Cliente ' || (i % 7)))) from generate_series(1, 2000) i));
  perform public.posicion_uptime_renovaciones_agregar(v, (select jsonb_agg(pg_temp.rn(i, case when i <= 4000 then '2027-01-01' end,
            jsonb_build_object('0', 'R-' || i, '4', 'Cliente ' || (i % 7)))) from generate_series(2001, 4000) i));
  -- Antes de publicar, la versión anterior sigue vigente.
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 8 then raise exception 'FALLO R9: la versión anterior cambió antes de publicar'; end if;
  perform public.posicion_uptime_renovaciones_agregar(v, (select jsonb_agg(pg_temp.rn(i, null,
            jsonb_build_object('0', 'R-' || i))) from generate_series(4001, 4500) i));
  select * into m from public.posicion_uptime_renovaciones_publicar(v);
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 4500 or (r ->> 'sin_fecha')::int <> 500 or (r ->> 'vigentes')::int <> 4000 then
    raise exception 'FALLO R9: la nueva versión no quedó completa %', r - 'registros'; end if;
  r := public.posicion_uptime_renovaciones_buscar('sus-00', 'ids', date '2026-12-10', 'todos', 1, 20);
  if (r ->> 'total')::int <> 0 then raise exception 'FALLO R9: quedaron registros de la versión anterior'; end if;
  reset role;
  if (select count(*) from public.posicion_uptime_renovaciones_lotes l where l.estado = 'publicado') <> 1
     or (select count(*) from public.posicion_uptime_renovaciones_registros r where r.lote_id <> m.lote_id
          and r.lote_id in (select l.id from public.posicion_uptime_renovaciones_lotes l where l.estado = 'publicado')) <> 0 then
    raise exception 'FALLO R9: quedaron versiones anteriores publicadas'; end if;
  raise notice 'OK R9: SuperAdministrador reemplaza de forma atómica con 4,500 registros (3 bloques); sin restos de la versión anterior';
end $$;
reset role;

-- ── R10. Eliminación ────────────────────────────────────────────────────────
select set_config('request.jwt.claims', json_build_object('sub', current_setting('pu.admin'), 'role', 'authenticated')::text, true);
set local role authenticated;
do $$
declare n int; r jsonb;
begin
  n := public.posicion_uptime_renovaciones_eliminar();
  if n <> 4500 then raise exception 'FALLO R10: eliminar devolvió %', n; end if;
  r := public.posicion_uptime_renovaciones_buscar('', 'todos', current_date, 'todos', 1, 20);
  if (r ->> 'publicado')::boolean then raise exception 'FALLO R10: la versión sigue publicada'; end if;
  raise notice 'OK R10: admin elimina la versión publicada; la consulta indica que no hay datos';
end $$;
reset role;

-- ── R11. Otros módulos sin cambios ──────────────────────────────────────────
do $$ begin
  if (select count(*) from public.posicion_uptime_imei_versions)::text <> current_setting('pu.imei_v')
     or (select count(*) from public.posicion_uptime_imei_records)::text <> current_setting('pu.imei_r')
     or (select count(*) from public.posicion_uptime_equipos_lotes)::text <> current_setting('pu.eq_l')
     or (select count(*) from public.posicion_uptime_equipos_tecnico)::text <> current_setting('pu.eq_t') then
    raise exception 'FALLO R11: cambiaron los catálogos IMEI o de equipos'; end if;
  raise notice 'OK R11: catálogos IMEI y de equipos sin cambios';
end $$;

rollback;
