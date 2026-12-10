-- Prueba LOCAL: tras la verificación (ROLLBACK), la versión sembrada sigue publicada e íntegra.
do $$ begin
  if public.posicion_uptime_renovaciones_lote_publicado() is distinct from '11111111-1111-1111-1111-111111111111'::uuid
     or (select count(*) from public.posicion_uptime_renovaciones_registros
          where lote_id = '11111111-1111-1111-1111-111111111111') <> 3
     or (select count(*) from public.posicion_uptime_renovaciones_lotes) <> 1
     or exists (select 1 from public.app_users where email like 'prueba.renov.%') then
    raise exception 'FALLO post: la verificación dejó cambios';
  end if;
  raise notice 'OK post: versión previa intacta (3 registros), sin lotes ni cuentas de prueba restantes';
end $$;
