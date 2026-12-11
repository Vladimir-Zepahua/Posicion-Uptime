-- ════════════════════════════════════════════════════════════════════════════
-- Identificar accesorios instalados · Comprobación de seguridad SOLO LECTURA
-- Migración 20261213_catalogo_accesorios.sql. Ejecutar completo en Supabase → SQL Editor.
-- No crea, modifica ni borra nada. Devuelve una tabla: cada fila es una comprobación OK / FALLO,
-- y la última fila (TOTAL) debe decir «22 OK · TODO CORRECTO».
-- ════════════════════════════════════════════════════════════════════════════
with
t(nombre) as (values ('public.posicion_uptime_accesorios_lotes'), ('public.posicion_uptime_accesorios_registros')),
rpc(firma) as (values
  ('public.posicion_uptime_accesorios_info()'),
  ('public.posicion_uptime_accesorios_buscar(text,text,text,text,text,text,integer,integer)'),
  ('public.posicion_uptime_accesorios_exportar(text,text,text,text,text,text,integer,integer)'),
  ('public.posicion_uptime_accesorios_iniciar(text,integer,jsonb,text)'),
  ('public.posicion_uptime_accesorios_agregar(uuid,jsonb)'),
  ('public.posicion_uptime_accesorios_avance(uuid)'),
  ('public.posicion_uptime_accesorios_publicar(uuid)'),
  ('public.posicion_uptime_accesorios_descartar(uuid)'),
  ('public.posicion_uptime_accesorios_eliminar()')),
aux(firma) as (values
  ('public.posicion_uptime_accesorios_norm(text)'),
  ('public.posicion_uptime_accesorios_clasificar(text)'),
  ('public.posicion_uptime_accesorios_lote_publicado()'),
  ('public.posicion_uptime_accesorios_filtrar(uuid,text,text,text,text,text,text,integer)'),
  ('public.posicion_uptime_accesorios_mapa(uuid)'),
  ('public.posicion_uptime_accesorios_clases(jsonb,jsonb)')),
priv(p) as (values ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('REFERENCES'), ('TRIGGER')),
tablas as (select t.nombre, to_regclass(t.nombre) as oid from t),
funcs as (select f.firma, to_regprocedure(f.firma) as oid from rpc f),
auxs  as (select a.firma, to_regprocedure(a.firma) as oid from aux a),
c(n, comprobacion, esperado, obtenido) as (
  select 1, 'Las 2 tablas del módulo existen', '2', (select count(*) from tablas where oid is not null)::text
  union all select 2, 'RLS habilitado en las 2 tablas', '2', (select count(*) from tablas x join pg_class k on k.oid = x.oid where k.relrowsecurity)::text
  union all select 3, 'Políticas RLS en las tablas (sin acceso directo: ninguna)', '0',
    (select count(*) from pg_policies p where p.schemaname = 'public' and p.tablename in ('posicion_uptime_accesorios_lotes', 'posicion_uptime_accesorios_registros'))::text
  union all select 4, 'Privilegios de anon sobre las tablas', '0', (select count(*) from tablas x cross join priv where x.oid is not null and has_table_privilege('anon', x.oid, priv.p))::text
  union all select 5, 'Privilegios de authenticated sobre las tablas', '0', (select count(*) from tablas x cross join priv where x.oid is not null and has_table_privilege('authenticated', x.oid, priv.p))::text
  union all select 6, 'Privilegios de PUBLIC sobre las tablas', '0',
    (select count(*) from tablas x join pg_class k on k.oid = x.oid, aclexplode(coalesce(k.relacl, '{}'::aclitem[])) a where a.grantee = 0)::text
  union all select 7, 'Las 9 RPC existen', '9', (select count(*) from funcs where oid is not null)::text
  union all select 8, 'RPC con SECURITY DEFINER', '9', (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.prosecdef)::text
  union all select 9, 'RPC con search_path vacío', '9', (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.proconfig @> array['search_path=""'])::text
  union all select 10, 'RPC ejecutables por anon', '0', (select count(*) from funcs f where f.oid is not null and has_function_privilege('anon', f.oid, 'EXECUTE'))::text
  union all select 11, 'RPC ejecutables por PUBLIC', '0',
    (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.proacl is null or exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0 and a.privilege_type = 'EXECUTE'))::text
  union all select 12, 'RPC ejecutables por authenticated', '9', (select count(*) from funcs f where f.oid is not null and has_function_privilege('authenticated', f.oid, 'EXECUTE'))::text
  union all select 13, 'Las RPC validan el rol con posicion_uptime_current_role()', '9',
    (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.prosrc like '%posicion_uptime_current_role()%')::text
  union all select 14, 'Carga, avance, publicación y eliminación solo para superadmin/admin', '6',
    (select count(*) from funcs f join pg_proc p on p.oid = f.oid
      where p.proname in ('posicion_uptime_accesorios_iniciar', 'posicion_uptime_accesorios_agregar', 'posicion_uptime_accesorios_avance',
                          'posicion_uptime_accesorios_publicar', 'posicion_uptime_accesorios_descartar', 'posicion_uptime_accesorios_eliminar')
        and p.prosrc like '%not in (''superadmin'', ''admin'')%' and p.prosrc not like '%''user''%')::text
  union all select 15, 'Consulta y exportación (info, buscar, exportar) para superadmin/admin/user', '3',
    (select count(*) from funcs f join pg_proc p on p.oid = f.oid
      where p.proname in ('posicion_uptime_accesorios_info', 'posicion_uptime_accesorios_buscar', 'posicion_uptime_accesorios_exportar')
        and p.prosrc like '%not in (''superadmin'', ''admin'', ''user'')%')::text
  union all select 16, 'Funciones auxiliares (6) existen, con search_path vacío', '6',
    (select count(*) from auxs x join pg_proc p on p.oid = x.oid where p.proconfig @> array['search_path=""'])::text
  union all select 17, 'Funciones auxiliares ejecutables por anon, authenticated o PUBLIC', '0',
    (select count(*) from auxs x join pg_proc p on p.oid = x.oid
      where has_function_privilege('anon', x.oid, 'EXECUTE') or has_function_privilege('authenticated', x.oid, 'EXECUTE')
         or p.proacl is null or exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0 and a.privilege_type = 'EXECUTE'))::text
  union all select 18, 'Índice único: una sola versión publicada', '1',
    (select count(*) from pg_indexes i where i.indexname = 'posicion_uptime_accesorios_lotes_un_publicado' and i.indexdef like 'CREATE UNIQUE INDEX%')::text
  union all select 19, 'Restricciones CHECK (estado, archivo, registros, 17 encabezados, huella, valores, fila, 17 campos)', '8',
    (select count(*) from pg_constraint k where k.contype = 'c' and k.conname in ('posicion_uptime_accesorios_lotes_estado_check',
       'posicion_uptime_accesorios_lotes_archivo_check', 'posicion_uptime_accesorios_lotes_registros_check', 'posicion_uptime_accesorios_lotes_encabezados_check',
       'posicion_uptime_accesorios_lotes_huella_check', 'posicion_uptime_accesorios_lotes_valores_check', 'posicion_uptime_accesorios_registros_fila_check',
       'posicion_uptime_accesorios_registros_campos_check'))::text
  union all select 20, 'Índices: trigram solo en b_todo (1) y llave (lote_id, fila)', '2',
    (select count(*) from pg_indexes i where i.tablename = 'posicion_uptime_accesorios_registros'
       and ((i.indexname = 'posicion_uptime_accesorios_registros_b_todo' and i.indexdef like '%gin_trgm_ops%') or i.indexname = 'posicion_uptime_accesorios_registros_pkey'))::text
     || case when (select count(*) from pg_indexes i where i.tablename = 'posicion_uptime_accesorios_registros' and i.indexdef like '%gin_trgm_ops%') > 1 then ' (+ índices trigram de más)' else '' end
  union all select 21, 'Carga idempotente y publicación con continuidad de filas', '2',
    ((select count(*) from pg_proc p where p.oid = to_regprocedure('public.posicion_uptime_accesorios_agregar(uuid,jsonb)')
        and p.prosrc like '%on conflict (lote_id, fila) do nothing%' and p.prosrc like '%PU_ACCESORIOS_ROW_MISMATCH%')
     + (select count(*) from pg_proc p where p.oid = to_regprocedure('public.posicion_uptime_accesorios_publicar(uuid)')
        and p.prosrc like '%c_min is distinct from 1 or c_max is distinct from v_n%'))::text
  union all select 22, 'Versiones publicadas actualmente (0 o 1)', '0 o 1',
    (select count(*) from public.posicion_uptime_accesorios_lotes l where l.estado = 'publicado')::text
)
select n as "#", comprobacion as "Comprobación", esperado as "Esperado", obtenido as "Obtenido",
       case when obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1')) then 'OK' else 'FALLO' end as "Resultado"
  from c
union all
select 99, 'TOTAL', '22 OK',
       (select count(*) from c where obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1')))::text || ' OK',
       case when (select count(*) from c where obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1'))) = 22
            then 'TODO CORRECTO' else 'REVISAR LAS FILAS CON FALLO' end
 order by 1;
