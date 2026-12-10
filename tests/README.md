# Pruebas de Uptime Mensual — payload de Canva

Pruebas automatizadas (Playwright + Chromium headless) con un cálculo independiente en Python (`ut_fixture.py`).

- `unif_test.py` — indicadores unificados (PR #6): dashboard = Excel = PDF = Canva en todos los filtros; payload con los campos previos + distribución completa y autofill con los 6 campos como `text`.
- `dist_test.py` — distribución Alto/Medio/Bajo del payload de Canva (PR #7).
- `usuarios_test.py` — gestión de usuarios y roles (PR #17), con **Supabase simulado**: listado, autorizar (normalización, dominio, duplicado, correo del SuperAdministrador), cambio de rol, activar/desactivar, confirmaciones, protección del SuperAdministrador, bloqueo para admin, user y anon, errores de Supabase (funciones no instaladas, fallo de red), persistencia, vinculación en el primer inicio (cuenta nueva), **cuentas que ya existen en Auth** (Google existente vinculada al autorizar; cuenta no Google, proveedor principal `email` con identidad Google secundaria, identidad con otro correo, cuenta ya asociada a otro registro y cuentas duplicadas rechazadas sin cambios; cuenta eliminada ignorada; inicio de sesión posterior sin duplicar), cuenta desactivada y diseño móvil. **No valida la seguridad del servidor real.**
- `fondo_test.py` — fondo global de la plataforma: imagen «Home_Uptime _VZL (I).png» embebida como JPEG en `--app-bg-img` (sin dependencias externas), decodificable, aplicada con `cover` al `body` y a las pantallas de inicio/acceso/menú, y visible tras el contenido de Uptime del Día, Uptime Mensual, IMEI y Panel de Administrador.
- `equipos_test.py` — «Identificación de Equipos e IMEI» (Archivo 1: catálogo técnico SERIE/IMEI/MODELO/TELEFONO/ICCID; Archivo 2: relación de unidades y clientes) con **Supabase simulado** y datos sintéticos: vinculación exacta por cada regla (SERIE↔Dispositivo de rastreo principal, SERIE↔Número de serie satelital, IMEI↔IMEI Cámara, TELEFONO↔Teléfono; sin mayúsculas ni espacios exteriores, sin coincidencias parciales; teléfonos con espacios, guiones, paréntesis o «+» sin quitar código de país ni ceros iniciales), una y varias coincidencias, clientes distintos por separado, duplicados conservados, sin duplicar una unidad relacionada por varios identificadores, valores originales y campos vacíos, sin mensajes del mecanismo; búsqueda por todos los campos con resaltado, ordenamiento, paginación de tarjetas y contador; paginación de la API (también con `max-rows`), estados vacío/error/no instalado/versión nueva durante la lectura; panel con dos archivos (encabezados correctos e incorrectos, números largos y ceros iniciales, ICCID de 20 dígitos como texto (válido y sin advertencia); ICCID numérico de más de 15 dígitos como **advertencia visible que no bloquea** (archivo Válido, publicación habilitada y exitosa, porque ICCID no participa en las relaciones); los demás campos de identificación conservan su validación estricta: IMEI o Dispositivo de rastreo principal numéricos de más de 15 dígitos siguen siendo error que bloquea, también cuando el mismo archivo tiene un ICCID largo, resumen de validación con estado y registros de cada archivo (estados «Válido»/«No válido» y líneas de error visibles en pantalla, sin que las oculte la regla global `.err`, que sigue igual para los demás módulos), errores concretos, coincidencias encontradas y equipos/unidades sin coincidencia, confirmación; «Publicar versión» depende solo de que ambos archivos sean válidos y tengan registros: se habilita con el análisis de coincidencias pendiente o con error —que se muestra sin ocultar el estado de los archivos— y se bloquea si cualquiera de los dos no es válido; publicación de 2,600 y 1,500 registros sin esperar el análisis), publicación atómica y conservación del lote anterior ante fallos, permisos de superadmin/admin/user, eliminación, limpieza del IMEI heredado local sin afectar Renovaciones; diseño de escritorio y móvil.
- `equipos_volumen_test.py` — volumen real, capacidad y rendimiento del mismo módulo (Supabase simulado, datos sintéticos; genera sus Excel en `tests/fixtures`): Archivo 1 con 93,895 y Archivo 2 con 80,003 registros con valores de relleno («0» en IMEI/IMEI Cámara, «N/A» en TELEFONO/Teléfono), cantidades iguales y Archivo 2 mayor; estado «Validando...» inmediato, validación independiente en Web Worker, resumen antes de terminar el análisis de coincidencias (con publicar ya habilitado) y nunca vacío; avisos informativos de valores de relleno y de registros sin relación; valores de relleno que dependen del campo («0» en SERIE sí relaciona); identificador legítimo con 52,000 combinaciones conservadas; 2,200,000 relaciones legítimas publicables y consultables como Usuario (búsqueda, orden y paginación hasta la última página); pausa máxima del hilo principal < 1 s; teléfono compartido por 40 unidades, valor de más de 500 caracteres y alternativa sin Web Worker. Tarda varios minutos.
- `auth_test.py` — acceso con Google + Supabase (Etapa 1): login sin sesión, flujo OAuth (inicio, regreso con `?code=`, error devuelto, callback de Canva), SuperAdministrador, roles admin y user, rechazos (dominio, proveedor, sin autorización, inactivo, rol no válido, superadmin indebido, correo distinto, error de consulta), protección de `homeGoToMenu`/`homeOpenModule`/`openAdminPanel`/`switchTab`, recarga, cierre de sesión, ausencia del PIN, sin conexión al servicio y diseño en escritorio y móvil.
- `fechas_csv_test.py` — fechas de CSV en Uptime Mensual (Mejora 15): texto original conservado en `__txt`; `2026-09-01`, `2026-11-01`, `2026-11-30`, `2026-12-01`, `01/11/2026`, `30/11/2026`, fechas con hora, seriales, inválidas y vacías; cambios de mes y año, días solo de registros válidos, porcentajes con coma, calidad de datos con valores originales; en UTC y America/Mexico_City y contra `main` (XLSX y Uptime del Día idénticos).
- `fechas_ut_test.py` — fechas seriales de Excel en Uptime Mensual (Mejora 14): `parseUtDate()` con 01/11, 05/11, 30/11 y 01/12/2026 (más fin de año y bisiesto) con fracciones de día; otros tipos iguales a `parseDate()`; archivo de noviembre con registros a 00:00 y 23:59, cambio de mes, días solo de registros válidos, CSV; en 5 zonas horarias (UTC, America/Mexico_City, Pacific/Pago_Pago, Asia/Tokyo, Pacific/Kiritimati) y comparación con `main` (Uptime del Día idéntico; en UTC todo idéntico).
- `model_filter_test.py` — filtro por modelo de equipo de Uptime Mensual (Mejora 13): catálogo (orden alfabético, «Sin modelo», asignación `utVehModelo` sin cambios), cada modelo y combinaciones con mes, nivel y búsqueda contra un oráculo independiente (KPIs, Top 5, gráficas, modelos, tendencias, heatmap y tablas), catálogo persistente, limpiar, archivo nuevo, «Cambiar», estado vacío, Excel (ExcelJS y SheetJS), PDF, Canva (payload y captura), escritorio y móvil, y equivalencia con `main` con «Todos los modelos» (1 prueba que requiere la referencia). Desde la Mejora 14 también pasa con `TZ_TEST=America/Mexico_City` (salvo la comparación con un `main` anterior a esa mejora, que sí tenía el desfase).
- `matriz_test.py` — matriz de conectividad por unidad de Uptime del Día (Mejora 12): unidades, orden, estados y fechas iguales a `lastUnits`, los 6 filtros, búsqueda por ECO, contador, repetidos en modo de un archivo y depuración del modo de dos archivos, colores de estado, encabezado fijo con flotilla de 180 unidades, escritorio y móvil, y compatibilidad con `main` (KPIs, tablas existentes y Excel; 2 pruebas que requieren la referencia).
- `dia_xlsx_test.py` — Excel completo de Uptime del Día (Mejora 11): 4 hojas, detalle sin ECO duplicados, estados y fechas iguales a los datos procesados, resumen igual al detalle y a los KPIs, formato Motum, ExcelJS y respaldo SheetJS, modos de un archivo y de dos archivos, y hojas «Sin Posicion GPS/Camara» idénticas a `main` (4 pruebas que requieren la referencia).
- `calidad_test.py` — calidad de datos integral (Mejora 10): los 8 motivos de omisión (sin vehículo, fecha vacía / no válida / fuera de rango y los 4 de % Conectado), prioridad y ausencia de doble conteo, fila original con filas en blanco, interfaz, Excel «Registros omitidos» (ExcelJS y respaldo SheetJS), independencia de filtros, todo omitido, limpieza, CSV, conservación de `utPctStats` y `utDiscarded`, y compatibilidad con `main` (3 pruebas que requieren la referencia).
- `desc_test.py` — reporte descargable de registros descartados por % Conectado inválido (Mejora 9): visibilidad del apartado, datos de cada descarte, Excel (ExcelJS y respaldo SheetJS), independencia de filtros, todo inválido, limpieza al cargar otro archivo y con «Cambiar», CSV y consola sin errores. Con un segundo argumento compara con `main`.
- `pct_test.py` — normalización y validación de % Conectado (Mejora 8). Con un segundo argumento (ruta a un `index.html` de `main`) compara los resultados con la versión anterior.

```bash
pip install playwright openpyxl && python -m playwright install chromium
TZ=UTC python tests/unif_test.py
TZ=UTC python tests/dist_test.py
TZ=UTC python tests/pct_test.py index.html ruta/index_main.html
TZ=UTC python tests/desc_test.py index.html ruta/index_main.html
TZ=UTC python tests/calidad_test.py index.html ruta/index_main.html
TZ=UTC python tests/dia_xlsx_test.py index.html ruta/index_main.html
TZ=UTC python tests/matriz_test.py index.html ruta/index_main.html
TZ=UTC python tests/model_filter_test.py index.html ruta/index_main.html
TZ=UTC python tests/fechas_ut_test.py index.html ruta/index_main.html
TZ=UTC python tests/fechas_csv_test.py index.html ruta/index_main.html
TZ=UTC python tests/auth_test.py index.html
TZ=UTC python tests/usuarios_test.py index.html
TZ=UTC python tests/equipos_test.py index.html
TZ=UTC python tests/equipos_volumen_test.py index.html
```

Variables opcionales: `UT_HTML` (ruta a `index.html`), `UT_LIBS` (carpeta `node_modules` local para no usar el CDN), `UT_FIXTURES` (carpeta de datos generados), `UT_HTML_BASE` (versión de referencia para compatibilidad).
Los archivos de datos se generan solos en `tests/fixtures/` (ignorado por git).

## Pruebas de compatibilidad de `pct_test.py` (requieren la versión de `main`)

Las 4 pruebas `compatibilidad …: utData/KPIs idénticos a main` cargan el mismo archivo en la versión de referencia de `main` y en la versión de la rama, y exigen datos e indicadores idénticos:

| Fixture | Contenido (sintético y determinista, generado por la prueba) |
|---|---|
| `UT_3meses.xlsx` | 12 vehículos, 3 meses, bordes 70/90, acentos (`ut_fixture.make`) |
| `UT_eco.xlsx` | ECO 1 = 100% en 1 mes; ECO 2 = 50% en 3 meses |
| `UT_40veh_sintetico.xlsx` | 40 vehículos con semilla fija (`random.Random(40)`) |
| `UT_3meses.csv` | `UT_3meses.xlsx` exportado a CSV |

No se usan archivos de clientes. Para ejecutarlas, guarda el `index.html` de `main` y pásalo como segundo argumento (o en `UT_HTML_BASE`):

```bash
git show origin/main:index.html > /tmp/index_main.html
TZ=UTC python tests/pct_test.py index.html /tmp/index_main.html
```

Sin esa referencia (o si la ruta no existe) esas 4 pruebas se reportan como **SKIP**, con el motivo, y no cuentan como PASS ni como FAIL. El resumen final muestra `PASS`, `FAIL` y `SKIP` por separado; el código de salida es 1 solo si hay algún FAIL.

`desc_test.py` (actualizado en la Mejora 10 al nuevo nombre, hoja, columnas y etiquetas del Excel de omisiones; mantiene sus validaciones de `utDiscarded`) tiene además 1 prueba de compatibilidad (`desc_mixto.xlsx`: datos e indicadores idénticos a `main`) que sigue la misma regla: sin referencia se reporta como **SKIP**. Todos sus archivos (`desc_*.xlsx`, `desc_mixto.csv`) son sintéticos y se generan al ejecutar la prueba.

`TZ_TEST` define la zona horaria del navegador de prueba (por defecto `UTC`); por ejemplo `TZ_TEST=America/Mexico_City`.

`matriz_test.py` incluye 2 pruebas que comparan los filtros de la matriz con las tablas «Unidades sin posición» retiradas en la Mejora 12; con una referencia de `main` posterior a esa mejora se reportan como SKIP (para ejecutarlas, usar como referencia una versión anterior, p. ej. `git show a02a863:index.html`).

`fechas_ut_test.py` incluye 4 pruebas de reproducción del desfase en `main`; con una referencia que ya incluye la Mejora 14 se reportan como SKIP (para ejecutarlas, usar `git show e64676e:index.html` como referencia).

## Acceso (Supabase simulado)

Desde la Etapa 1 la aplicación exige una sesión de Supabase. Las pruebas no usan red ni credenciales: `harness.py` sirve `tests/mock_supabase.js` en lugar de la librería de Supabase y, por defecto, inicia con una sesión válida del SuperAdministrador (`auth_mock()`), de modo que las suites anteriores se ejecutan igual. `new_page(..., auth=None)` desactiva la simulación y `auth=auth_mock(usuario, usuarios)` permite probar otros perfiles. La simulación emula RLS (solo devuelve la fila de `app_users` cuyo `auth_user_id` es el de la sesión) y la persistencia de la sesión entre recargas.

`fechas_csv_test.py` incluye 2 comparaciones con el comportamiento previo a la Mejora 15; con una referencia que ya la incluye se reportan como SKIP (usar `git show 27aa735:index.html`).

## Gestión de usuarios: pruebas del servidor (SQL)

- `supabase/tests/20261208_gestion_usuarios_roles_verificacion.sql`: **se ejecuta en el proyecto real de Supabase** (SQL Editor), después de la migración. Todo ocurre en una transacción con `ROLLBACK`. Comprueba como SuperAdministrador, como usuario autenticado sin privilegios y como `anon`: listado, alta, duplicados, dominio, rol `superadmin`, cambios de rol y estado, protección del SuperAdministrador, ausencia de escrituras directas (RLS), la vinculación automática con el trigger existente para una cuenta **nueva** (sección D) y, para cuentas que **ya existen** en `auth.users` (sección F): vinculación al autorizar una cuenta Google, conservación de la vinculación, y rechazo sin cambios de cuentas no Google, cuentas con proveedor principal distinto de Google aunque tengan identidad Google secundaria (F7), identidades Google con otro correo y cuentas ya asociadas a otro registro.
- `supabase/tests/local/`: réplica **aproximada** del esquema (las funciones existentes de Supabase se imitan según su descripción) para ejecutar la migración y la verificación en un PostgreSQL local desechable: `PGHOST=… PGPORT=… PGUSER=postgres bash supabase/tests/local/run_local.sh`. Incluye `casos_extra_local.sql` (varias cuentas con el mismo correo y cuenta eliminada), casos que Supabase no permite construir. Sirve para detectar errores de sintaxis y de lógica; no sustituye la ejecución en Supabase.

## Catálogo de equipos: pruebas del servidor (SQL)

- `supabase/tests/20261210_catalogo_equipos_verificacion.sql`: **se ejecuta en el proyecto real de Supabase** (SQL Editor) después de la migración `20261210_catalogo_equipos.sql`. Corre en una transacción con `ROLLBACK`; crea dentro de ella cuentas de prueba (admin, user e inactiva) y comprueba: RLS en las 3 tablas, sin escritura directa, EXECUTE solo `authenticated`, SECURITY DEFINER con `search_path` vacío (E1); anon sin acceso (E2); user solo lectura (E3); lote con ambos archivos, metadatos y valores originales (E4, E4b); inactivo y sesión sin autorización sin acceso (E4c); archivo incompleto y registros inválidos sin alterar el lote publicado (E5); lotes aislados por administrador (E6); reemplazo atómico con más de 1,000 registros (E7, E7b); eliminación protegida (E8); catálogo IMEI anterior sin cambios (E9).
- `supabase/tests/local/run_local_equipos.sh`: aplica en PostgreSQL local la réplica aproximada, las migraciones anteriores y la del catálogo de equipos, y ejecuta la verificación dos veces (vacío y con un lote ya publicado, que debe quedar intacto). Acepta otra migración como argumento para controles negativos. No sustituye la ejecución en Supabase.

## Catálogo IMEI: pruebas del servidor (SQL)

- `supabase/tests/20261209_catalogo_imei_verificacion.sql`: **se ejecuta en el proyecto real de Supabase** (SQL Editor) después de la migración `20261209_catalogo_imei.sql`. Corre en una transacción con `ROLLBACK`; crea dentro de ella cuentas de prueba (admin, user e inactiva) y comprueba: RLS habilitado, sin escritura directa, EXECUTE solo para `authenticated`, SECURITY DEFINER con `search_path` vacío (V1); anon sin acceso (V2); user solo lectura (V3); inactivo y sesión sin autorización sin acceso (V4, V5c, V5d); carga por etapas, metadatos, duplicados y texto (V5, V5b); errores de carga sin alterar el catálogo publicado (V6); cargas aisladas por administrador (V7); reemplazo atómico con 2,500 registros (V8); eliminación protegida (V9).
- `supabase/tests/local/run_local_imei.sh`: aplica la réplica aproximada, la migración del catálogo IMEI y la verificación en PostgreSQL local, dos veces (catálogo vacío y con un catálogo ya publicado, que debe quedar intacto tras el `ROLLBACK`). Acepta otra migración como argumento para controles negativos. No sustituye la ejecución en Supabase.

`mock_supabase.js` incluye una tabla `app_users` simulada (columnas reales: `email`, `auth_user_id`, `role`, `is_active`, `created_at`, `updated_at`) y las 3 RPC con las mismas reglas que la migración, solo para probar la interfaz.
