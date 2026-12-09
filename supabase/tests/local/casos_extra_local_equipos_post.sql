-- SOLO LOCAL. Tras la verificación con datos existentes, ambos catálogos deben seguir intactos.
do $$ begin
  if (select count(*) from public.posicion_uptime_equipos_lotes) <> 1
     or (select count(*) from public.posicion_uptime_equipos_tecnico where lote_id = '22222222-2222-2222-2222-222222222222') <> 2
     or (select count(*) from public.posicion_uptime_equipos_unidades where lote_id = '22222222-2222-2222-2222-222222222222') <> 1
     or (select count(*) from public.posicion_uptime_imei_records) <> 1 then
    raise exception 'FALLO X1: la verificación alteró datos existentes';
  end if;
  raise notice 'OK X1: con un lote publicado y un catálogo IMEI anterior, la verificación pasa y el ROLLBACK los deja intactos';
end $$;
