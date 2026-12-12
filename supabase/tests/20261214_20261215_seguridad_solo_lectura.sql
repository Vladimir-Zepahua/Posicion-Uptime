-- ════════════════════════════════════════════════════════════════════════════
-- PR #28 · Comprobación de seguridad SOLO LECTURA de las migraciones 20261214_consultas_rendimiento.sql y
-- 20261215_equipos_consulta_servidor.sql. Ejecutar completo en Supabase → SQL Editor.
-- No crea, modifica ni borra nada. Devuelve una tabla: cada fila es una comprobación OK / FALLO, y la última
-- fila (TOTAL) debe decir «24 OK · TODO CORRECTO».
-- ════════════════════════════════════════════════════════════════════════════
with
t(nombre) as (values ('public.posicion_uptime_renovaciones_busqueda'), ('public.posicion_uptime_equipos_der_tecnico'),
                     ('public.posicion_uptime_equipos_der_unidades'), ('public.posicion_uptime_trabajos')),
rpc(firma) as (values
  ('public.posicion_uptime_renovaciones_buscar(text,text,date,text,integer,integer)'),
  ('public.posicion_uptime_renovaciones_agregar(uuid,jsonb)'),
  ('public.posicion_uptime_renovaciones_publicar(uuid)'),
  ('public.posicion_uptime_accesorios_buscar(text,text,text,text,text,text,integer,integer)'),
  ('public.posicion_uptime_equipos_buscar(text,text,integer,integer,integer)'),
  ('public.posicion_uptime_equipos_derivados_iniciar(uuid)'),
  ('public.posicion_uptime_equipos_derivados_agregar(uuid,text,jsonb)'),
  ('public.posicion_uptime_equipos_derivados_avance(uuid)'),
  ('public.posicion_uptime_equipos_derivados_error(uuid,text)'),
  ('public.posicion_uptime_equipos_derivados_finalizar(uuid)'),
  ('public.posicion_uptime_equipos_publicar(uuid)'),
  ('public.posicion_uptime_equipos_iniciar(text,integer,text,integer,text)'),
  ('public.posicion_uptime_equipos_agregar(uuid,text,jsonb)'),
  ('public.posicion_uptime_equipos_avance(uuid)'),
  ('public.posicion_uptime_equipos_registros(uuid,text,integer,integer)')),
aux(firma) as (values
  ('public.posicion_uptime_renovaciones_histograma(uuid)'),
  ('public.posicion_uptime_equipos_lote_preparable(uuid)'),
  ('public.posicion_uptime_equipos_lote_eliminado()'),
  ('public.posicion_uptime_equipos_pendiente(uuid,text,integer)')),
priv(p) as (values ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('REFERENCES'), ('TRIGGER')),
tablas as (select t.nombre, to_regclass(t.nombre) as oid from t),
funcs as (select f.firma, to_regprocedure(f.firma) as oid from rpc f),
auxs  as (select a.firma, to_regprocedure(a.firma) as oid from aux a),
c(n, comprobacion, esperado, obtenido) as (
  select 1, 'Las 4 tablas nuevas existen (búsqueda de renovaciones, derivados de equipos ×2, trabajos)', '4', (select count(*) from tablas where oid is not null)::text
  union all select 2, 'RLS habilitado en las 4 tablas', '4', (select count(*) from tablas x join pg_class k on k.oid = x.oid where k.relrowsecurity)::text
  union all select 3, 'Políticas RLS en las tablas nuevas (sin acceso directo: ninguna)', '0',
    (select count(*) from pg_policies p where p.schemaname || '.' || p.tablename in (select nombre from t))::text
  union all select 4, 'Privilegios de anon sobre las tablas nuevas', '0', (select count(*) from tablas x cross join priv where x.oid is not null and has_table_privilege('anon', x.oid, priv.p))::text
  union all select 5, 'Privilegios de authenticated sobre las tablas nuevas', '0', (select count(*) from tablas x cross join priv where x.oid is not null and has_table_privilege('authenticated', x.oid, priv.p))::text
  union all select 6, 'Privilegios de PUBLIC sobre las tablas nuevas', '0',
    (select count(*) from tablas x join pg_class k on k.oid = x.oid, aclexplode(coalesce(k.relacl, '{}'::aclitem[])) a where a.grantee = 0)::text
  union all select 7, 'Las 15 RPC nuevas o reemplazadas existen', '15', (select count(*) from funcs where oid is not null)::text
  union all select 8, 'RPC con SECURITY DEFINER', '15', (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.prosecdef)::text
  union all select 9, 'RPC con search_path vacío', '15', (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.proconfig @> array['search_path=""'])::text
  union all select 10, 'RPC ejecutables por anon', '0', (select count(*) from funcs f where f.oid is not null and has_function_privilege('anon', f.oid, 'EXECUTE'))::text
  union all select 11, 'RPC ejecutables por PUBLIC', '0',
    (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.proacl is null or exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0 and a.privilege_type = 'EXECUTE'))::text
  union all select 12, 'RPC ejecutables por authenticated', '15', (select count(*) from funcs f where f.oid is not null and has_function_privilege('authenticated', f.oid, 'EXECUTE'))::text
  union all select 13, 'Las RPC validan el rol con posicion_uptime_current_role()', '15',
    (select count(*) from funcs f join pg_proc p on p.oid = f.oid where p.prosrc like '%posicion_uptime_current_role()%')::text
  union all select 14, 'Escritura, preparación y recuperación solo para superadmin/admin (12 RPC)', '12',
    (select count(*) from funcs f join pg_proc p on p.oid = f.oid
      where p.proname in ('posicion_uptime_renovaciones_agregar', 'posicion_uptime_renovaciones_publicar', 'posicion_uptime_equipos_publicar',
                          'posicion_uptime_equipos_derivados_iniciar', 'posicion_uptime_equipos_derivados_agregar', 'posicion_uptime_equipos_derivados_avance',
                          'posicion_uptime_equipos_derivados_error', 'posicion_uptime_equipos_derivados_finalizar',
                          'posicion_uptime_equipos_iniciar', 'posicion_uptime_equipos_agregar', 'posicion_uptime_equipos_avance',
                          'posicion_uptime_equipos_registros')
        and p.prosrc like '%not in (''superadmin'', ''admin'')%' and p.prosrc not like '%''user''%')::text
  union all select 15, 'Consultas (renovaciones, accesorios, equipos) para superadmin/admin/user', '3',
    (select count(*) from funcs f join pg_proc p on p.oid = f.oid
      where p.proname in ('posicion_uptime_renovaciones_buscar', 'posicion_uptime_accesorios_buscar', 'posicion_uptime_equipos_buscar')
        and p.prosrc like '%not in (''superadmin'', ''admin'', ''user'')%')::text
  union all select 16, 'Funciones auxiliares ejecutables por anon, authenticated o PUBLIC', '0',
    (select count(*) from auxs x join pg_proc p on p.oid = x.oid
      where has_function_privilege('anon', x.oid, 'EXECUTE') or has_function_privilege('authenticated', x.oid, 'EXECUTE')
         or p.proacl is null or exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0 and a.privilege_type = 'EXECUTE'))::text
  union all select 17, 'Funciones auxiliares (4) con search_path vacío', '4',
    (select count(*) from auxs x join pg_proc p on p.oid = x.oid where p.proconfig @> array['search_path=""'])::text
  union all select 18, 'Índices trigram de búsqueda (renovaciones b_todo, texto de equipos ×2)', '3',
    (select count(*) from pg_indexes i where i.indexname in ('posicion_uptime_renovaciones_busqueda_b_todo', 'posicion_uptime_equipos_der_tecnico_texto',
                                                             'posicion_uptime_equipos_der_unidades_texto') and i.indexdef like '%gin_trgm_ops%')::text
  union all select 19, 'Índices retirados de la tabla de registros de renovaciones (ya no deben existir)', '0',
    (select count(*) from pg_indexes i where i.indexname in ('posicion_uptime_renovaciones_registros_b_todo', 'posicion_uptime_renovaciones_registros_fecha'))::text
  union all select 20, 'Trabajos: estados controlados, códigos de error sin texto libre y un trabajo por lote', '3',
    (select count(*) from pg_constraint k where k.conname in ('posicion_uptime_trabajos_estado_check', 'posicion_uptime_trabajos_error_check', 'posicion_uptime_trabajos_un'))::text
  union all select 21, 'Disparador que elimina los trabajos de un lote eliminado', '1',
    (select count(*) from pg_trigger g where g.tgname = 'posicion_uptime_equipos_lote_eliminado' and not g.tgisinternal)::text
  union all select 22, 'Publicación de equipos exige datos derivados verificados cuando existen', '1',
    (select count(*) from pg_proc p where p.oid = to_regprocedure('public.posicion_uptime_equipos_publicar(uuid)') and p.prosrc like '%PU_EQUIPOS_DERIVED_INCOMPLETE%')::text
  union all select 23, 'Políticas de lectura del modo compatible de equipos (sin cambios)', '2',
    (select count(*) from pg_policies p where p.policyname in ('posicion_uptime_equipos_tecnico_lectura', 'posicion_uptime_equipos_unidades_lectura'))::text
  union all select 24, 'Versiones publicadas con datos derivados de equipos (0 o 1)', '0 o 1',
    (select count(*) from public.posicion_uptime_equipos_lotes l where l.estado = 'publicado' and l.derivados_listos)::text
)
select n as "#", comprobacion as "Comprobación", esperado as "Esperado", obtenido as "Obtenido",
       case when obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1')) then 'OK' else 'FALLO' end as "Resultado"
  from c
union all
select 99, 'TOTAL', '24 OK',
       (select count(*) from c where obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1')))::text || ' OK',
       case when (select count(*) from c where obtenido = esperado or (esperado = '0 o 1' and obtenido in ('0', '1'))) = 24
            then 'TODO CORRECTO' else 'REVISAR LAS FILAS CON FALLO' end
 order by 1;
