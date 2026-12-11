# PR #28 — Optimización de rendimiento, experiencia de consulta y procesamiento asíncrono

Módulos: Identificar renovaciones · Identificación de Equipos e IMEI · Identificar accesorios instalados.
Uptime y los módulos administrativos no cambian, salvo la tarjeta de Equipos e IMEI del panel.

## 1. Arquitectura y decisiones técnicas

### Diagnóstico (medido, no supuesto)
- **Renovaciones.** Con 106,015 registros, cada búsqueda sin texto, y también las de texto muy común, leía toda la tabla de registros: ≈ 20,650 páginas (161 MB), según EXPLAIN BUFFERS. Los indicadores y el orden necesitan la fecha de cada fila, y cada fila guarda además los 62 campos (≈ 1.4 KB, dentro del heap). En una instancia pequeña con caché fría esa lectura explica el `57014 statement timeout`.
- **Accesorios.** Sin filtros, los indicadores y la página recorrían los 80,181 registros, aunque esas cifras ya se guardan al publicar.
- **Equipos e IMEI.** Cada apertura descargaba los dos archivos completos (páginas de 1,000, 6 peticiones en paralelo) y calculaba en el navegador relaciones, orden y búsqueda.

### Renovaciones y Accesorios (migración `20261214_consultas_rendimiento.sql`)
- **Tabla estrecha de búsqueda** `posicion_uptime_renovaciones_busqueda`: fecha y las mismas columnas `b_*`, ≈ 410 B por fila (43 MB frente a 161 MB). La búsqueda y los indicadores leen esta tabla; los 62 campos solo se leen para los 20 registros de la página.
- **Histograma de fechas** por lote (`lotes.fechas`). Sin texto, los indicadores (vencidas, vencen hoy, vigentes y sin fecha) se calculan con la fecha local recibida sin leer registros. La página se ubica por fecha, así que la última página cuesta lo mismo que la primera.
- **Índices.** El trigram de `b_todo` y el índice (lote, fecha, fila) pasan a la tabla estrecha, y se retiran de la tabla de registros los dos índices que dejan de usarse. La carga mantiene así los mismos índices que antes.
- **Accesorios.** Sin texto ni filtros, los indicadores son los guardados al publicar y la página es un rango de la llave (filas 1..n continuas).
- **Mismos resultados.** La verificación compara las funciones nuevas con copias literales de las anteriores, en el proyecto real (P3) y con datos sintéticos (P4). En local: 1,504 + 612 comparaciones exhaustivas sin ninguna diferencia.

| Consulta (local, PostgreSQL 16) | Antes | Después |
|---|---|---|
| Renovaciones sin texto | 82 ms · ≈ 20,650 páginas | 3 ms · ≈ 100 páginas |
| Renovaciones, vigentes, página 1,000 | 87 ms | 2 ms |
| Renovaciones, texto «a» (coincide con todo) | 100 ms · ≈ 20,650 páginas | 75 ms · ≈ 5,570 páginas |
| Accesorios sin filtros (página 1 y página 4,000) | 104 / 111 ms | 1 / 1 ms |

Los tiempos locales son con caché caliente. Lo que importa en Supabase es la reducción de páginas leídas.

### Equipos e IMEI (migración `20261215_equipos_consulta_servidor.sql`)
- **Datos derivados por lote, persistidos en Supabase:**
  - relaciones como listas de adyacencia por registro (equipo → filas de unidades y unidad → filas de equipos). 2,200,000 relaciones legítimas ocupan ≈ 17 MB, en lugar de 2,200,000 filas;
  - un rango de orden por campo;
  - el texto de búsqueda de cada registro.
- **Exactitud.** Los datos derivados los calcula el navegador del Administrador con el mismo código que hoy relaciona, ordena y busca. Las reglas quedan intactas:
  - SERIE↔Dispositivo de rastreo principal, SERIE↔Número de serie satelital, IMEI↔IMEI Cámara y TELEFONO↔Teléfono;
  - normalización, valores de relleno, coincidencias múltiples y registros sin relación.

  Replicarlos en SQL habría introducido diferencias: `trim` y `toLowerCase` de JavaScript, acentos, orden natural de números. El servidor no los recalcula: valida cantidades, filas, rangos y la simetría de las relaciones antes de activarlos.
- **Consulta.** `posicion_uptime_equipos_buscar` resuelve en el servidor la búsqueda, los 8 órdenes en ambas direcciones (vacíos al final y empates en el orden original) y la página de 20, con todos los campos originales.
  - Equivalencia en local: ≈ 7,200 comprobaciones aleatorias (todas las páginas de 8 órdenes × 2 direcciones × 16 textos) frente al oráculo del navegador, 0 diferencias. En Supabase, la verificación E2 compara 176 consultas.
  - Rendimiento local con `statement_timeout = 8 s`:

    | Escenario | Peor consulta |
    |---|---|
    | 93,895 × 80,003 (120,034 resultados) | 782 ms |
    | 2,200,000 relaciones (última página 110,000 incluida) | 207 ms |

  - Índices: solo el trigram del texto. Se midieron índices por rango de orden y no mejoraban (≈ 60 MB), así que no se crean.
- **Publicación atómica y reanudable.** Registros originales → datos derivados (bloques idempotentes de hasta 1,000 registros y 300,000 relaciones) → verificación → publicar. Si los datos derivados existen y no están verificados, o falta algún registro original, `publicar` lo rechaza y la versión anterior sigue publicada.
  - **Sin descarte automático.** Un fallo (57014, tiempo de espera, red, cierre de la página, rechazo) ya no llama a `posicion_uptime_equipos_descartar`. En Supabase quedan el lote en preparación, los registros originales guardados, los datos derivados confirmados y el trabajo, y la versión vigente no cambia.
  - **Estado real antes de reenviar.** Tras cada error transitorio se espera (1, 2, 4, 8, 15 y 30 s) y se consulta el avance real (`posicion_uptime_equipos_avance` o `…_derivados_avance`): si la escritura se confirmó aunque se perdiera la respuesta, se continúa desde el primer registro pendiente sin reenviarla. Ambas cargas son idempotentes (un reenvío no duplica; un contenido distinto se rechaza con `PU_EQUIPOS_ROW_MISMATCH` / `PU_EQUIPOS_DERIVED_MISMATCH`). Si la respuesta de `publicar` se pierde, se consulta qué versión quedó publicada antes de informar un error.
  - **Recuperación desde el panel.** Panel de Administración → Identificación de Equipos e IMEI muestra «Publicación interrumpida en Supabase» con los archivos, los registros originales (x de y por archivo), los datos de consulta, el estado del trabajo y los reintentos, con **«Reanudar publicación»** y **«Descartar publicación interrumpida»** (solo con confirmación explícita).
    - Si los registros originales están completos, la reanudación **no necesita los Excel**: los lee del lote (`posicion_uptime_equipos_registros`, por páginas de 5,000), recalcula los datos derivados con el mismo código y envía solo los pendientes.
    - Si la interrupción ocurrió durante la carga de originales, se piden los mismos archivos; se comprueba la huella SHA-256 de su contenido, los nombres y las cantidades, y solo se envía lo pendiente. Con otros archivos se ofrece reemplazar la publicación interrumpida.
  - Un lote en preparación de otro administrador se conserva salvo que lleve más de 24 h sin actividad (`actualizado_en`); al iniciar una publicación nueva se eliminan el lote propio y esos lotes abandonados.
- **Compatibilidad:**
  - Una versión publicada SIN datos derivados se sigue consultando en el **modo compatible** (lectura completa en el navegador, ahora con skeletons). Es el caso de la versión publicada hoy o de una publicada con una página anterior.
  - Las políticas de lectura existentes no cambian.
  - El panel ofrece **«Preparar consulta en el servidor»**: prepara los datos derivados de la versión publicada sin cambiarla y se puede reanudar.

### Registro de trabajos y cola (evaluación de Supabase Queues / pgmq)
**Implementado: un registro persistente, no una cola autónoma.** `posicion_uptime_trabajos` es una tabla de estado. No hay ningún consumidor en el servidor que procese trabajos por su cuenta: el trabajo lo ejecuta el navegador del Administrador y la tabla deja constancia de él. Registra la preparación de datos derivados:
- estados pendiente / procesando / completado / error;
- avance (procesados / total), intentos, inicio, última actividad, fin y un código de error controlado (`^[A-Z0-9_]{1,60}$`, nunca texto libre ni datos de clientes);
- un trabajo por lote (los reintentos no lo duplican) y trabajos interrumpidos detectables (procesando sin actividad durante 10 min) y reanudables desde el primer registro pendiente;
- escritura idempotente: reenviar no duplica y un contenido distinto se rechaza;
- avance incremental: `procesados` suma solo las filas realmente insertadas en cada bloque (`GET DIAGNOSTICS`, en la misma transacción), nunca supera el total, y al iniciar o reanudar se recalcula una vez con el número exacto de filas guardadas;
- reintentos con espera progresiva (1, 2, 4, 8, 15 y 30 s), consultando el avance real antes de cada reenvío;
- RLS sin políticas; solo RPC para admin y superadmin.

**Límites operativos del registro:**
- El avance solo progresa mientras la página del Administrador está abierta y enviando. Si se cierra, el trabajo queda «procesando» (se muestra como interrumpido tras 10 min sin actividad) o «error», hasta que un Administrador lo reanude o lo descarte. Nadie lo retoma automáticamente.
- No hay reintentos programados en el servidor, ni avisos, ni ejecución en segundo plano fuera del navegador.
- La reanudación sin los Excel requiere que los registros originales estén completos en Supabase; si no, hay que volver a seleccionar los mismos archivos (solo se envía lo pendiente).
- Los lotes en preparación sin actividad durante más de 24 h se eliminan al iniciar otra publicación.

**No implementado: pgmq ni Edge Function.** No se deja ninguna pieza simulada como terminada. Motivos:
1. No se pudo comprobar en el proyecto la versión de PostgreSQL ni la disponibilidad de `pgmq` (requiere 15.6.1.143 o posterior), porque no hay acceso al proyecto real desde este entorno. El PostgreSQL local de pruebas tampoco la tiene.
2. La generación de relaciones debe usar el mismo código JavaScript del navegador para ser exacta. Un consumidor Edge Function podría ejecutarlo, pero necesitaría la clave `service_role` en su configuración, leer los dos catálogos completos (hasta 400,000 registros) dentro de sus límites de memoria y tiempo, y una programación (pg_cron + pg_net o Cron de Supabase). Nada de eso se puede desplegar ni validar desde aquí.
3. Exportaciones asíncronas: la única exportación de gran volumen (Accesorios) genera los 80,181 registros con los filtros activos por bloques y en Web Worker, sin bloquear la interfaz (ver la prueba de volumen). No hay un umbral medido que justifique moverla a Storage, así que no se implementó.

Si se decide incorporarlas, la tabla de trabajos ya ofrece el estado, el avance, los intentos y la idempotencia que necesita un consumidor. Lo pendiente sería: verificar `pgmq`, crear la cola con mensajes que contengan solo `trabajo_id` y `lote_id`, desarrollar el consumidor con `service_role` solo en el servidor y su programación (no `EdgeRuntime.waitUntil` como única persistencia) y validarlo en un proyecto de pruebas.

### Experiencia de consulta (index.html)
- **Skeletons** en la carga inicial y en cada búsqueda:
  - encabezado, indicadores, tarjetas con la clase real de cada módulo y paginación;
  - `aria-busy` y una región `aria-live` con el anuncio;
  - shimmer desactivado con `prefers-reduced-motion`.

  Desaparecen los contadores «Cargando información… X / Y» y «Preparando resultados… X / Y» de Equipos. El progreso del panel de administración y el de la exportación se conservan.
- **Espera de escritura de 300 ms** en los tres módulos (IMEI ya no usa 150 ms condicional). Los selectores y el orden responden de inmediato, y la secuencia de cada consulta impide que una respuesta antigua reemplace a una nueva.
- **Errores y tiempos de espera:**
  - hasta 3 reintentos ante fallos transitorios (57014, `statement timeout`, red, 5xx) con esperas de 1, 2 y 4 s;
  - un error temporal nunca se muestra como «sin datos» y conserva el último resultado válido, con un aviso y el botón **«Reintentar consulta»**;
  - sin resultado previo, se muestra un error temporal distinto de «sin versión publicada» y de «sin resultados»; nunca se pide volver a subir el Excel;
  - traza técnica en `QRY.trace` y en la consola (módulo, RPC, duración, código, intento), sin parámetros ni texto buscado.
- **Bibliotecas externas:**
  - una sola versión explícita de cada una, con **SRI SHA-384** del archivo publicado en npm (verificado contra los paquetes del registro);
  - jsDelivr como CDN principal y unpkg como respaldo, que sirve el mismo archivo y valida con el mismo hash;
  - `preconnect`, y ExcelJS bajo demanda con integridad y respaldo;
  - el Web Worker importa SheetJS desde la misma dirección versionada que la página verificó (importScripts no admite SRI; una copia `blob:` se descartó porque en algunos orígenes el Worker no puede importarla y la lectura pasaría al hilo principal).

  Se cambió de cdnjs a jsDelivr porque desde este entorno no se pudo obtener cada archivo de cdnjs para comprobar su hash, y un SRI incorrecto bloquearía la biblioteca. Por el CDN solo se cargan bibliotecas públicas.
- **Archivos propios de la plataforma: siguen incrustados en `index.html`.** El CSS y el JavaScript propios no se migraron a un CDN ni a archivos estáticos separados, por los requisitos del hosting actual: el portal se distribuye como un único `index.html`, y separar los archivos exigiría un hosting propio con versionado, política de caché e invalidación. Por un CDN solo se sirven las bibliotecas públicas anteriores (versión explícita, SRI y respaldo); ningún archivo propio se sirve desde un CDN.

## 2. Instrucciones exactas (Supabase → SQL Editor, con una cuenta de propietario)
No ejecutar en producción sin revisar antes en un proyecto de pruebas o en una ventana acordada.
1. Ejecutar `supabase/migrations/20261214_consultas_rendimiento.sql` completo. Copia la tabla de búsqueda de los lotes existentes (≈ 6 s con 106,015 registros en local) y calcula el histograma de la versión publicada. No borra ni modifica versiones publicadas.
2. Ejecutar `supabase/tests/20261214_consultas_rendimiento_verificacion.sql`. Debe mostrar «OK P0» a «OK P6» y termina en ROLLBACK. Con la versión publicada real, P3 tarda unos segundos por llamar a las funciones anteriores.
3. Ejecutar `supabase/migrations/20261215_equipos_consulta_servidor.sql` completo. No modifica la versión publicada de equipos.
   - Esta migración se modificó en esta revisión antes de su primera ejecución (publicación reanudable, contador incremental, RPC `posicion_uptime_equipos_avance` y `…_registros`, carga idempotente de registros originales). No se necesita una migración incremental adicional.
   - Si ya se hubiera ejecutado la versión anterior en algún proyecto, basta con volver a ejecutarla completa: usa `if not exists` y `create or replace`, conserva los datos y no toca triggers, `app_users` ni funciones de protección o Auth Hook. Hay que hacerlo **sin publicaciones de equipos en curso**.
4. Ejecutar `supabase/tests/20261215_equipos_consulta_servidor_verificacion.sql`. Debe mostrar «OK E0» a «OK E7» y termina en ROLLBACK.
5. Ejecutar `supabase/tests/20261214_20261215_seguridad_solo_lectura.sql`. La fila TOTAL debe decir «24 OK · TODO CORRECTO». Ahora comprueba 15 RPC (12 solo para admin/superadmin) y 4 funciones auxiliares sin EXECUTE.
   - Opcional: `supabase/tests/20261210_catalogo_equipos_verificacion.sql` acepta ahora `PU_EQUIPOS_ROW_MISMATCH` para una fila repetida con otro contenido (sigue rechazándose).
6. Publicar el nuevo `index.html`. Después, en Panel de Administración → Identificación de Equipos e IMEI, pulsar **«Preparar consulta en el servidor»** para la versión ya publicada. Mientras tanto los usuarios consultan en el modo compatible. Las versiones que se publiquen a partir de ahora ya incluyen los datos derivados.

**Orden y compatibilidad.** Si se publica el `index.html` antes de las migraciones, funciona igual que hoy: detecta que faltan las funciones y usa el modo compatible. Si se aplican las migraciones antes del `index.html`, la página anterior sigue funcionando; publica sin datos derivados, y esas versiones se consultan en el modo compatible.

**Edge Functions:** no se requiere ninguna.

## 3. Configuración de Supabase
- Extensión `pg_trgm`, ya requerida por las migraciones anteriores.
- No se requieren `pgmq`, `pg_net`, `pg_cron`, Storage ni la clave `service_role`.
- Espacio: los datos derivados de Equipos ocupan ≈ 64–80 MB con 93,895 × 80,003 registros (≈ 13–14 MB de datos por tabla más los índices trigram) y ≈ 83 MB con 2,200,000 relaciones. Una publicación interrumpida conserva su lote hasta reanudarla o descartarla, así que puede ocupar temporalmente lo mismo que una versión. La tabla de búsqueda de renovaciones ocupa ≈ 70 MB con 106,015 registros (43 MB de datos), mientras que los índices retirados de la tabla de registros liberan su espacio. Conviene revisar el límite de base de datos del plan.

## 4. Reversión
- **Renovaciones y Accesorios:** volver a ejecutar las funciones de 20261212 y 20261213 y recrear los dos índices retirados. Las sentencias están al final de `20261214_consultas_rendimiento_verificacion.sql`.
- **Equipos:** con el `index.html` anterior la consulta vuelve a leer los catálogos completos; las tablas derivadas pueden conservarse.

## 5. Pruebas y validación
- Automatizadas con Supabase simulado: `tests/rendimiento_ux_test.py` (nueva), la regresión completa y las de volumen. Estas pruebas no sustituyen la validación de seguridad del servidor real.
- SQL para el proyecto real: los scripts de los pasos 2, 4 y 5.
- Solo locales (PostgreSQL 16): `supabase/tests/local/run_local_rendimiento.sh` (con `--volumen`), `equipos_equivalencia_local.py` y `equipos_rendimiento_local.py`.
  - `equipos_rendimiento_local.py` envía ahora los registros originales y los datos derivados completos por las RPC reales. Comprueba que un bloque reenviado no inserta ni incrementa, que uno solapado incrementa solo por las filas nuevas, que la reanudación conserva el avance exacto y que al final procesados = total = filas insertadas.
- Recuperación (Supabase simulado, `rendimiento_ux_test.py` §7d–7g): interrupción por 57014 durante los datos derivados → la versión anterior sigue publicada → recarga de la página → «Reanudar publicación» sin volver a seleccionar los Excel → solo se envían los pendientes → publicación. También: respuestas perdidas en los originales, los datos derivados y `publicar`; interrupción durante los originales; y descarte solo con confirmación.
