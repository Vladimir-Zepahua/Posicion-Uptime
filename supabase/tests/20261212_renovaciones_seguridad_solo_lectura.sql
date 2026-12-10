-- ════════════════════════════════════════════════════════════════════════════
-- Identificar renovaciones (PR #25) · Comprobación de seguridad SOLO LECTURA
-- Migraciones 20261211_catalogo_renovaciones.sql y 20261212_renovaciones_carga_reanudable.sql.
-- Ejecutar completo en Supabase → SQL Editor. No crea, modifica ni borra nada.
-- Devuelve una tabla: cada fila es una comprobación con su resultado OK / FALLO.
-- ════════════════════════════════════════════════════════════════════════════
with
t(nombre) as (values ('public.posicion_uptime_renovaciones_lotes'), ('public.posicion_uptime_renovaciones_registros')),
rpc(firma) as (values
  ('public.posicion_uptime_renovaciones_info()'),
  ('public.posicion_uptime_renovaciones_buscar(text,text,date,text,integer,integer)'),
  ('public.posicion_uptime_renovaciones_iniciar(text,integer,integer,jsonb,text)'),
  ('public.posicion_uptime_renovaciones_agregar(uuid,jsonb)'),
  ('public.posicion_uptime_renovaciones_avance(uuid)'),
  ('public.posicion_uptime_renovaciones_publicar(uuid)'),
  ('public.posicion_uptime_renovaciones_descartar(uuid)'),
  ('public.posicion_uptime_renovaciones_eliminar()')),
-- Variante anterior de iniciar (sin huella): delega en la nueva, que valida el rol.
legado(firma) as (values ('public.posicion_uptime_renovaciones_iniciar(text,integer,integer,jsonb)')),
aux(firma) as (values
  ('public.posicion_uptime_renovaciones_norm(text)'),
  ('public.posicion_uptime_renovaciones_lote_publicado()')),
priv(p) as (values ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('REFERENCES'), ('TRIGGER')),
tablas as (select t.nombre, to_regclass(t.nombre) as oid from t),
funcs as (select f.firma, to_regprocedure(f.firma) as oid from rpc f),
auxs  as (select a.firma, to_regprocedure(a.firma) as oid from aux a),
legs  as (select g.firma, to_regprocedure(g.firma) as oid from legado g),
c(n, comprobacion, esperado, obtenido) as (
  select 1, 'Las 2 tablas del módulo existen', '2',
         (select count(*) from tablas where oid is not null)::text
  union all
  select 2, 'RLS habilitado en las 2 tablas', '2',
         (select count(*) from tablas x join pg_class k on k.oid = x.oid where k.relrowsecurity)::text
  union all
  select 3, 'Políticas RLS en las 2 tablas (sin acceso directo: ninguna)', '0',
         (select count(*) from pg_policies p
           where p.schemaname = 'public' and p.tablename in ('posicion_uptime_renovaciones_lotes', 'posicion_uptime_renovaciones_registros'))::text
  union all
  select 4, 'Privilegios de anon sobre las tablas', '0',
         (select count(*) from tablas x cross join priv where x.oid is not null and has_table_privilege('anon', x.oid, priv.p))::text
  union all
  select 5, 'Privilegios de authenticated sobre las tablas', '0',
         (select count(*) from tablas x cross join priv where x.oid is not null and has_table_privilege('authenticated', x.oid, priv.p))::text
  union all
  select 6, 'Privilegios de PUBLIC sobre las tablas', '0',
         (select count(*) from tablas x join pg_class k on k.oid = x.oid, aclexplode(coalesce(k.relacl, '{}'::aclitem[])) a
           where a.grantee = 0)::text
  union all
  select 7, 'Las 8 RPC existen', '8',
         (select count(*) from funcs where oid is not null)::text
  union all
  select 8, 'RPC con SECURITY DEFINER', '8',
         (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.prosecdef)::text
  union all
  select 9, 'RPC con search_path vacío', '8',
         (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.proconfig @> array['search_path=""'])::text
  union all
  select 10, 'RPC ejecutables por anon', '0',
         (select count(*) from funcs f where f.oid is not null and has_function_privilege('anon', f.oid, 'EXECUTE'))::text
  union all
  select 11, 'RPC ejecutables por PUBLIC', '0',
         (select count(*) from funcs f join pg_proc p on p.oid = f.oid
           where p.proacl is null or exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0 and a.privilege_type = 'EXECUTE'))::text
  union all
  select 12, 'RPC ejecutables por authenticated', '8',
         (select count(*) from funcs f where f.oid is not null and has_function_privilege('authenticated', f.oid, 'EXECUTE'))::text
  union all
  select 13, 'Funciones auxiliares (norm, lote_publicado) existen', '2',
         (select count(*) from auxs where oid is not null)::text
  union all
  select 14, 'Funciones auxiliares ejecutables por anon, authenticated o PUBLIC', '0',
         (select count(*) from auxs x join pg_proc p on p.oid = x.oid
           where has_function_privilege('anon', x.oid, 'EXECUTE') or has_function_privilege('authenticated', x.oid, 'EXECUTE')
              or p.proacl is null or exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0 and a.privilege_type = 'EXECUTE'))::text
  union all
  select 15, 'Funciones auxiliares con search_path vacío', '2',
         (select count(*) from auxs x join pg_proc p on p.oid = x.oid where p.proconfig @> array['search_path=""'])::text
  union all
  select 16, 'Las RPC validan el rol con posicion_uptime_current_role()', '8',
         (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.prosrc like '%posicion_uptime_current_role()%')::text
  union all
  select 17, 'RPC de carga, avance, publicación y eliminación solo para superadmin/admin', '6',
         (select count(*) from funcs f join pg_proc p on p.oid = f.oid
           where p.proname in ('posicion_uptime_renovaciones_iniciar', 'posicion_uptime_renovaciones_agregar', 'posicion_uptime_renovaciones_publicar',
                               'posicion_uptime_renovaciones_descartar', 'posicion_uptime_renovaciones_eliminar', 'posicion_uptime_renovaciones_avance')
             and p.prosrc like '%not in (''superadmin'', ''admin'')%' and p.prosrc not like '%''user''%')::text
  union all
  select 18, 'RPC de consulta (info, buscar) para superadmin/admin/user', '2',
         (select count(*) from funcs f join pg_proc p on p.oid = f.oid
           where p.proname in ('posicion_uptime_renovaciones_info', 'posicion_uptime_renovaciones_buscar')
             and p.prosrc like '%not in (''superadmin'', ''admin'', ''user'')%')::text
  union all
  select 19, 'posicion_uptime_current_role() existe, SECURITY DEFINER y exige usuario activo', '1',
         (select count(*) from pg_proc p where p.oid = to_regprocedure('public.posicion_uptime_current_role()')
             and p.prosecdef and p.prosrc like '%is_active%')::text
  union all
  select 20, 'Índice único: una sola versión publicada', '1',
         (select count(*) from pg_indexes i where i.schemaname = 'public'
             and i.indexname = 'posicion_uptime_renovaciones_lotes_un_publicado' and i.indexdef like 'CREATE UNIQUE INDEX%')::text
  union all
  select 21, 'Restricciones CHECK de lotes y registros', '6',
         (select count(*) from pg_constraint k where k.contype = 'c' and k.conname in (
            'posicion_uptime_renovaciones_lotes_estado_check', 'posicion_uptime_renovaciones_lotes_archivo_check',
            'posicion_uptime_renovaciones_lotes_registros_check', 'posicion_uptime_renovaciones_lotes_encabezados_check',
            'posicion_uptime_renovaciones_registros_campos_check', 'posicion_uptime_renovaciones_registros_fecha_check'))::text
  union all
  select 22, 'Registros ligados a su versión (llave foránea con borrado en cascada)', '1',
         (select count(*) from pg_constraint k where k.contype = 'f' and k.confdeltype = 'c'
             and k.conrelid = to_regclass('public.posicion_uptime_renovaciones_registros')
             and k.confrelid = to_regclass('public.posicion_uptime_renovaciones_lotes'))::text
  union all
  select 23, 'Extensión pg_trgm instalada', '1',
         (select count(*) from pg_extension e where e.extname = 'pg_trgm')::text
  union all
  select 24, 'Índices de búsqueda: trigram solo en b_todo (1) y por fecha (1)', '2',
         (select count(*) from pg_indexes i where i.schemaname = 'public' and i.tablename = 'posicion_uptime_renovaciones_registros'
             and ((i.indexdef like '%gin_trgm_ops%' and i.indexname = 'posicion_uptime_renovaciones_registros_b_todo')
                  or i.indexname = 'posicion_uptime_renovaciones_registros_fecha'))::text
         || case when (select count(*) from pg_indexes i where i.schemaname = 'public' and i.tablename = 'posicion_uptime_renovaciones_registros'
                         and i.indexdef like '%gin_trgm_ops%') > 1 then ' (+ índices trigram de más)' else '' end
  union all
  select 25, 'Versiones publicadas actualmente (0 o 1)', '0 o 1',
         (select count(*) from public.posicion_uptime_renovaciones_lotes l where l.estado = 'publicado')::text
  union all
  select 27, 'Variante anterior de iniciar: SECURITY DEFINER, search_path vacío, sin EXECUTE para anon/PUBLIC y delega en la nueva', '1',
         (select count(*) from legs x join pg_proc p on p.oid = x.oid
           where p.prosecdef and p.proconfig @> array['search_path=""'] and not has_function_privilege('anon', x.oid, 'EXECUTE')
             and p.proacl is not null and not exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0 and a.privilege_type = 'EXECUTE')
             and p.prosrc like '%posicion_uptime_renovaciones_iniciar(p_archivo, p_registros, p_con_fecha, p_encabezados, null)%')::text
  union all
  select 28, 'Carga reanudable: columnas huella y actualizado_en, y restricción de huella', '3',
         ((select count(*) from information_schema.columns c where c.table_schema = 'public' and c.table_name = 'posicion_uptime_renovaciones_lotes'
             and c.column_name in ('huella', 'actualizado_en'))
          + (select count(*) from pg_constraint k where k.conname = 'posicion_uptime_renovaciones_lotes_huella_check'))::text
  union all
  select 29, 'Escritura idempotente: agregar usa ON CONFLICT y rechaza contenido distinto', '1',
         (select count(*) from pg_proc p where p.oid = to_regprocedure('public.posicion_uptime_renovaciones_agregar(uuid,jsonb)')
             and p.prosrc like '%on conflict (lote_id, fila) do nothing%' and p.prosrc like '%PU_RENOVACIONES_ROW_MISMATCH%')::text
  union all
  select 30, 'Publicación valida continuidad de filas (mínima 1 y máxima = registros)', '1',
         (select count(*) from pg_proc p where p.oid = to_regprocedure('public.posicion_uptime_renovaciones_publicar(uuid)')
             and p.prosrc like '%c_min is distinct from 1 or c_max is distinct from v_n%')::text
  union all
  select 26, 'Otros módulos: RLS sigue activo en app_users, catálogo IMEI y equipos', '6',
         (select count(*) from pg_class k where k.relrowsecurity and k.oid in (
            to_regclass('public.app_users'), to_regclass('public.posicion_uptime_imei_versions'), to_regclass('public.posicion_uptime_imei_records'),
            to_regclass('public.posicion_uptime_equipos_lotes'), to_regclass('public.posicion_uptime_equipos_tecnico'),
            to_regclass('public.posicion_uptime_equipos_unidades')))::text
)
select n as "#", comprobacion as "Comprobación", esperado as "Esperado", obtenido as "Obtenido",
       case when obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1')) then 'OK' else 'FALLO' end as "Resultado"
  from c
union all
select 99, 'TOTAL', '30 OK',
       (select count(*) from c where obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1')))::text || ' OK',
       case when (select count(*) from c where obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1'))) = 30
            then 'TODO CORRECTO' else 'REVISAR LAS FILAS CON FALLO' end
 order by 1;
