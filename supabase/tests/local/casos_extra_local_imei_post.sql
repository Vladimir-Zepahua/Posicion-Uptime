-- SOLO LOCAL. Tras ejecutar la verificación con un catálogo ya publicado, debe seguir intacto.
do $$ begin
  if (select count(*) from public.posicion_uptime_imei_records where version_id = '11111111-1111-1111-1111-111111111111') <> 3
     or (select count(*) from public.posicion_uptime_imei_versions) <> 1 then
    raise exception 'FALLO X1: la verificación alteró el catálogo existente';
  end if;
  raise notice 'OK X1: con un catálogo ya publicado la verificación pasa y el ROLLBACK lo deja intacto';
end $$;
