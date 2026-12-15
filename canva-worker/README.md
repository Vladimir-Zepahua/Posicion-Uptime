# Worker de Canva · Posicion-Uptime

Intermediario seguro entre el portal (`index.html`) y **Canva Connect**. Permite exportar los reportes de **Uptime del Día** y **Uptime Mensual** a la cuenta de Canva de cada usuario.

> **Estado:** el código y las pruebas **simuladas** están completos. La integración **no se ha validado contra Canva real**: falta crear la app en Canva, desplegar el Worker y hacer una exportación real con credenciales configuradas.

---

## 1. Cómo funciona

### Vinculación segura de la cuenta de Canva

El objetivo es que los permisos de una cuenta de Canva **solo** queden vinculados al perfil del portal de la persona que inició la conexión, en el mismo navegador y la misma sesión. Por eso la conexión pasa por cuatro pasos, y **los tokens no se activan hasta el último**.

```
Portal de A (navegador de A)        Worker                                    Canva
────────────────────────────        ──────                                    ─────
1. POST /canva/connect/start  ───▶  valida sesión + app_users de A
   (sesión de Supabase de A)        crea transacción tx en un Durable Object:
                                      uid A, verificador PKCE, hash(binding), hash(launch)
   ◀── tx, binding, launch_url ──   (binding queda SOLO en la memoria de la página de A)
2. ventana emergente → launch_url ▶ GET /oauth/launch  (un solo uso)
                                    fija cookie HttpOnly «pu_canva_nav» en ESTE navegador
                                    ─── 302 ──────────────────────────────▶  /api/oauth/authorize
3.                                  GET /oauth/callback ◀── code + state ──  (autoriza)
                                    exige la cookie de este navegador
                                    canjea el código (PKCE) → tokens PENDIENTES en la transacción
   canva-retorno.html#tx&c  ◀─ 302  (c = código de finalización, solo en el fragmento #)
   la ventana entrega el código SOLO a su opener (postMessage al origen del portal);
   sin opener, falla de forma segura (no hay canal alternativo)
4. POST /canva/connect/complete ──▶ exige: sesión de A + binding + código c + misma transacción
   {tx, binding, c}                 → tokens ACTIVOS (cifrados en KV) en el perfil de A
```

Por qué un tercero no puede vincular su cuenta al perfil de A:

- **A comparte su enlace de lanzamiento (`launch_url`) con B.** El enlace es de un solo uso. Si B lo abre antes, la autorización termina en el navegador de B. El código de finalización llega a la `canva-retorno.html` de B, donde no existe la transacción de A, así que la página lo descarta y le dice a B que no se vinculó nada. A no tiene ese código, de modo que no puede completar. Tras 3 intentos fallidos o al expirar (10 min), la transacción se anula y los tokens pendientes de B **se revocan en Canva**.
- **A comparte la URL de Canva (la del 302) con B.** En el navegador de B no existe la cookie `pu_canva_nav`. El callback se rechaza **sin canjear el código**, y la transacción se anula.
- **B intenta completar con su propia sesión.** La transacción pertenece al usuario A (`uid`) y además exige el binding y el código. Se rechaza.
- **Otra pestaña del mismo perfil de navegador.** Si B abre la URL compartida en otra pestaña, la cookie del navegador existe, pero la página de retorno de esa pestaña no tiene ventana que la abriera. El código **no se entrega a nadie**: no se usa `BroadcastChannel`, `localStorage` ni ningún canal entre pestañas. La transacción queda sin completar y los permisos pendientes se revocan al anularla.
- **Un solo canal, con tres condiciones a la vez.** El portal acepta el retorno **únicamente** por `postMessage`, y solo si cumple todo esto:
  1. el origen es el del portal;
  2. `event.source` es exactamente la ventana emergente que abrió esa misma página;
  3. el `tx` coincide con la transacción pendiente.

  Si se pierde la relación con la ventana emergente (se cerró o el navegador la cortó), la conexión **falla de forma segura** y pide un nuevo intento. Además, el Worker exige el binding y el código. Ningún mensaje puede marcar la conexión como activa por sí solo: el portal confirma el estado con `/canva/status` después de completar.

**Consumo único y consistencia:** el estado OAuth ya no está en KV, que es eventualmente consistente y no garantiza un consumo único. Cada transacción vive en su propia instancia de **Durable Object** (`TransaccionOAuth`). Cloudflare procesa sus solicitudes de una en una y con almacenamiento consistente. Cada fase avanza solo una vez y nunca retrocede: creada → lanzada → canjeando → autorizada → completada. Una alarma borra la transacción al expirar y revoca los tokens pendientes.

### Exportación

```
«Exportar a Canva»: PNG ──────▶   /canva/assets ──────────────────────▶  /rest/v1/asset-uploads
sondeo ───────────────────────▶   /canva/assets/jobs/:id ─────────────▶  /rest/v1/asset-uploads/:id
crear diseño ─────────────────▶   /canva/designs ─────────────────────▶  /rest/v1/designs
enlace de edición ◀───────────
```

- **Los tokens de Canva nunca salen del Worker.** Las conexiones activas se guardan cifradas (AES-GCM) en KV, asociadas al usuario de Supabase. El navegador solo envía su sesión de Supabase.
- **El Client Secret** de Canva es un *Secret* de Cloudflare. No está en el repositorio ni en el HTML.
- El token de acceso de Canva dura unas horas; el Worker lo **renueva** con el refresh token (de un solo uso) cuando hace falta.
- La autorización se abre en una **ventana emergente**, así el reporte cargado en el portal no se pierde y la exportación continúa sola al terminar.

### Endpoints del Worker

| Método | Ruta | Uso |
|---|---|---|
| GET | `/health` | Indica qué configuración falta (sin mostrar valores). |
| GET | `/canva/status` | ¿El usuario tiene Canva conectado? ¿Hay plantilla? |
| POST | `/canva/connect/start` | Crea la transacción. Devuelve `tx`, `binding` y el enlace de lanzamiento de un solo uso. |
| GET | `/oauth/launch` | Ventana emergente: fija la cookie del navegador y redirige a Canva. |
| GET | `/oauth/callback` | Retorno de Canva: exige la cookie y canjea el código. Deja los tokens **pendientes** y redirige a `canva-retorno.html`. |
| POST | `/canva/connect/complete` | Activa la conexión con sesión + `binding` + código de finalización. |
| POST | `/canva/disconnect` | Revoca el acceso en Canva y borra los tokens. |
| POST | `/canva/assets` | Sube el PNG del reporte (máx. 25 MB). |
| GET | `/canva/assets/jobs/:id` | Estado de la subida. |
| POST | `/canva/designs` | Crea el diseño con la imagen (dimensiones de la captura, dentro de los límites de Canva). |
| GET | `/canva/template/dataset` | Campos reales de la plantilla de marca (si hay). |
| POST | `/canva/autofills` · GET `/canva/autofills/:id` | Autollenado de la plantilla (opcional). |

Todas, salvo `/health`, `/oauth/launch` y `/oauth/callback`, exigen `Authorization: Bearer <token de sesión de Supabase>`. El Worker aplica **las mismas reglas que `authValidate()` del portal**:

1. Sesión válida en Supabase Auth (`/auth/v1/user`).
2. Proveedor de inicio de sesión **Google**.
3. Correo dentro de `ALLOWED_EMAIL_DOMAINS` (obligatorio).
4. Un registro en **`public.app_users`** con `auth_user_id` igual al usuario autenticado. Se consulta por PostgREST **con la sesión del propio usuario y la clave publicable**, así que se respetan las políticas RLS existentes. No se usa `service_role` ni se requieren migraciones.
5. El correo del perfil coincide con el autenticado.
6. Perfil activo (`is_active = true`, con la misma precedencia de campos que el portal).
7. Rol `superadmin`, `admin` o `user`.
8. Regla exclusiva del SuperAdministrador: `SUPERADMIN_EMAIL` solo puede tener el rol `superadmin`, y ningún otro correo puede tenerlo.

Cualquier incumplimiento responde 403. La autorización se guarda en caché 30 s por token, así que una desactivación surte efecto en ese plazo como máximo.

---

## 2. Datos que necesitas (no se inventan; los obtienes tú)

| Dato | Dónde se obtiene | Dónde se pone |
|---|---|---|
| **Client ID** de Canva | Developer Portal › tu app › *Outside Canva › Configuration › Credentials* | Variable `CANVA_CLIENT_ID` del Worker |
| **Client Secret** de Canva | Mismo lugar, botón *Generate secret* (solo se muestra una vez) | **Secret** `CANVA_CLIENT_SECRET` del Worker |
| **URL del Worker** | Cloudflare, al crear el Worker (p. ej. `https://posicion-uptime-canva.<tu-subdominio>.workers.dev`) | `CANVA_WORKER_URL` en `index.html` |
| **URL de retorno OAuth** | `https://<URL del Worker>/oauth/callback` | `CANVA_REDIRECT_URI` del Worker **y** *Redirect URLs* en Canva (idénticas) |
| **Página de retorno** | `canva-retorno.html`, publicada junto a `index.html` (p. ej. `https://<usuario>.github.io/Posicion-Uptime/canva-retorno.html`) | `CANVA_RETURN_URL` del Worker |
| **Origen del portal** | Dirección donde se abre el portal, sin ruta ni barra final (p. ej. `https://<usuario>.github.io`) | `ALLOWED_ORIGINS` del Worker |
| **Supabase URL y clave pública** | Ya están en `AUTH_CFG` de `index.html` (son públicas) | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (precargadas en `wrangler.toml`) |
| **Clave de cifrado** | Una cadena aleatoria de 40+ caracteres generada con tu gestor de contraseñas | **Secret** `TOKEN_ENC_KEY` |
| **ID de plantilla** (opcional) | URL de la plantilla de marca en Canva | `CANVA_BRAND_TEMPLATE_ID` |

---

## 3. Paso a paso en el Canva Developer Portal

1. Entra a **https://www.canva.com/developers/apps** con la cuenta de Canva que será dueña de la integración y pulsa **Create an app**.
2. Nombre (máx. 18 caracteres), por ejemplo `Posicion Uptime`.
3. En **Who can use your app?** elige con cuidado (no se puede cambiar después):
   - **Restricted to your Canva team (private):** solo tu equipo; requiere plan **Enterprise** y la aprueba un administrador del equipo.
   - **Anyone on Canva (public):** requiere la revisión de Canva antes de que la usen otras cuentas.
   - Mientras no esté aprobada, pruébala con la cuenta que creó la app. Confirma en el portal qué cuentas pueden autorizar antes de la aprobación.
4. Acepta los términos y pulsa **Create app**.
5. Ve a **Outside Canva** y pulsa **Start integrating**.
6. En **Outside Canva › Configuration › Integration methods**, activa **Canva REST APIs**.
7. En **Scopes**, activa:
   - `asset` › **Read** y **Write**
   - `design:content` › **Write**
   - `design:meta` › **Read**
   - Solo si usarás plantilla de marca: `brandtemplate:meta` › **Read** y `brandtemplate:content` › **Read**.
8. En **Credentials**, copia el **Client ID** y pulsa **Generate secret**. Guarda el secreto en tu gestor de contraseñas; no se vuelve a mostrar.
9. En **Outside Canva › Redirect URLs**, en *URL 1*, escribe exactamente `https://<URL del Worker>/oauth/callback`. Si aún no tienes el Worker, haz primero la sección 4 y vuelve a este paso.
10. Guarda los cambios.

---

## 4. Paso a paso en Cloudflare

> **Durable Object:** el Worker define la clase `TransaccionOAuth` (SQLite). Cloudflare la crea mediante una *migración* que se aplica al desplegar con la configuración de `wrangler.toml` (sección `[[migrations]]`, `new_sqlite_classes`). Hay dos caminos:
> - **Recomendado, sin instalar nada:** en el panel de Cloudflare, *Workers & Pages › Create › Import a repository*. Conecta el repositorio de GitHub y usa `canva-worker` como directorio raíz. Cloudflare despliega con `wrangler.toml`, que ya trae el enlace del Durable Object y su migración.
> - **Con terminal:** `npx wrangler deploy` dentro de `canva-worker/`.
>
> Pegar el código en *Edit code* **no basta por sí solo** para crear la clase del Durable Object. Verifica en el panel que el enlace `OAUTH_TX` aparece en *Settings › Bindings* antes de probar. Este paso no se ha probado contra una cuenta real de Cloudflare.

### 4.1 Crear el espacio KV
1. **Workers & Pages › KV** (o *Storage & Databases › KV*) › **Create namespace**.
2. Nombre: `posicion-uptime-canva`. Créalo.
3. Copia el id del namespace en `wrangler.toml` (`[[kv_namespaces]] id`). Si despliegas desde el repositorio, ese archivo se usa tal cual. El id del namespace no es un secreto.

### 4.2 Crear el Worker
1. Despliega con uno de los dos caminos anteriores. El nombre del Worker es `posicion-uptime-canva`, como en `wrangler.toml`.
2. Anota la URL que muestra Cloudflare (`https://posicion-uptime-canva.<tu-subdominio>.workers.dev`).
3. En **Settings › Bindings**, confirma que existen `CANVA_KV` (KV) y `OAUTH_TX` (Durable Object `TransaccionOAuth`).

### 4.3 Enlazar el KV
1. En el Worker: **Settings › Bindings › Add › KV namespace**.
2. *Variable name*: `CANVA_KV`. *KV namespace*: `posicion-uptime-canva`. Guarda.

### 4.4 Variables y secretos
En **Settings › Variables and Secrets › Add**:

| Tipo | Nombre | Valor |
|---|---|---|
| Text | `CANVA_CLIENT_ID` | Client ID de Canva |
| **Secret** | `CANVA_CLIENT_SECRET` | Client Secret de Canva |
| **Secret** | `TOKEN_ENC_KEY` | Cadena aleatoria de 40+ caracteres |
| Text | `CANVA_REDIRECT_URI` | `https://<URL del Worker>/oauth/callback` |
| Text | `CANVA_RETURN_URL` | URL pública de `canva-retorno.html` (**obligatorio**; su origen debe estar en `ALLOWED_ORIGINS`) |
| Text | `ALLOWED_ORIGINS` | Origen del portal, p. ej. `https://<usuario>.github.io` (varios separados por coma) |
| Text | `SUPABASE_URL` | `https://uyidmdpvzxwfdifgcjyz.supabase.co` |
| Text | `SUPABASE_PUBLISHABLE_KEY` | La clave `sb_publishable_…` de `AUTH_CFG` |
| Text | `ALLOWED_EMAIL_DOMAINS` | `tecnomotum.com` (**obligatorio**; vacío = el Worker no atiende) |
| Text | `SUPERADMIN_EMAIL` | `vladimirzepahua@tecnomotum.com` (**obligatorio**, igual a `AUTH_CFG.superadmin`) |
| Text (opcional) | `CANVA_BRAND_TEMPLATE_ID` | ID de la plantilla de marca |
| Text (opcional) | `CANVA_TEMPLATE_FIELD_MAP` | Ver sección 6 |

Pulsa **Deploy** para aplicar los cambios.

> **No cambies `TOKEN_ENC_KEY` después**: las conexiones guardadas dejarían de poder descifrarse y cada usuario tendría que volver a conectar Canva.

### 4.5 Comprobar
Abre `https://<URL del Worker>/health`. Debe responder `{"ok":true,"falta_configurar":[],...}`. Si `ok` es `false`, la lista indica qué falta.

**Diagnóstico rápido:**

- **Si la raíz del Worker muestra el portal** (pantalla «Continuar con Google»), se desplegó el repositorio completo como sitio estático en lugar del Worker. Con «Import a repository», el **directorio raíz** debe ser `canva-worker`. La raíz del Worker correcto responde JSON: `{"error":"no_encontrado",...}`.
- **Si despliegas desde el repositorio,** Cloudflare aplica las variables de texto de `wrangler.toml` en cada despliegue. Por eso `wrangler.toml` tiene `keep_vars = true` y **no** declara `CANVA_CLIENT_ID`, `CANVA_BRAND_TEMPLATE_ID` ni `CANVA_TEMPLATE_FIELD_MAP`: configúralas en el panel y se conservarán. Las que sí están en `[vars]` (`CANVA_REDIRECT_URI`, `CANVA_RETURN_URL`, `ALLOWED_ORIGINS`, etc.) toman siempre el valor del archivo; para cambiarlas, edita el archivo. Los **secretos** (`CANVA_CLIENT_SECRET`, `TOKEN_ENC_KEY`) siempre van en el panel como *Secret* y no se borran al desplegar.
- **El portal hace esta misma comprobación** antes de exportar. Si el Worker no responde, si en esa dirección hay otro contenido o si falta configuración, muestra el motivo y la lista exacta de lo que falta.

*(Alternativa por terminal: `wrangler.toml` ya trae el enlace KV y las variables. Basta con poner los valores, `wrangler secret put CANVA_CLIENT_SECRET`, `wrangler secret put TOKEN_ENC_KEY` y `wrangler deploy`.)*

---

## 5. Activar en el portal

1. Publica `canva-retorno.html` junto a `index.html`; ya está en la raíz del repositorio.
2. En `index.html`, asigna la URL del Worker (sin barra final):
   ```js
   var CANVA_WORKER_URL = 'https://posicion-uptime-canva.<tu-subdominio>.workers.dev';
   ```
3. Publica el portal en el mismo origen que pusiste en `ALLOWED_ORIGINS`.
4. Prueba real:
   1. Inicia sesión.
   2. Genera un reporte y pulsa **Conectar con Canva**.
   3. Autoriza en la ventana de Canva.
   4. Verifica que el diseño aparece en tu cuenta.
   5. Prueba ambos reportes.

Hasta completar esta prueba real, **la integración no debe darse por funcional**.

---

## 6. Plantilla de marca (opcional)

Sin plantilla (`CANVA_BRAND_TEMPLATE_ID` vacío), el portal crea un diseño nuevo con la **captura PNG** del reporte. El diseño respeta las dimensiones de la captura y queda como **imagen plana**.

Con plantilla, el Worker usa el **Autofill** de Canva. Este requiere una cuenta compatible: según la documentación actual, Pro, Teams o Enterprise. Algunas páginas de Canva aún indican Enterprise, así que verifícalo con tu cuenta. Si el plan no lo permite, el portal crea el diseño básico y lo explica.

**Los nombres de los campos no se suponen.** Hay que leerlos de la plantilla real:

1. Conecta Canva desde el portal.
2. Con la sesión iniciada, abre la consola del navegador y ejecuta:
   ```js
   canvaWorkerFetch('/canva/template/dataset').then(r => console.log(r.dataset))
   ```
3. Escribe `CANVA_TEMPLATE_FIELD_MAP` como JSON. Cada entrada es `"campo real de la plantilla": "clave del reporte"`. Usa `"@captura"` para el campo de imagen:
   ```json
   {"<campo de texto real>": "total_vehiculos", "<campo de imagen real>": "@captura"}
   ```

Reglas del mapa:

- Los campos que no existan en la plantilla se omiten y se informan.
- Solo se admiten campos de tipo texto e imagen.

Claves del reporte disponibles:

- **Uptime del Día:**
  - `titulo_reporte`, `tipo_reporte`, `fecha_generacion`, `fecha_larga`
  - `total_tractocamiones`
  - `gps_posicionando`, `cam_posicionando`, `gps_sin_posicion`, `cam_sin_posicion`
  - `pct_gps`, `pct_cam`, `ambos_posicionando`
  - `gps_sin_equipo`, `cam_sin_equipo`
- **Uptime Mensual** (respeta los filtros activos):
  - `titulo_reporte`, `tipo_reporte`, `fecha_generacion`, `fecha_larga`
  - `total_vehiculos`, `uptime_promedio`
  - `vehiculos_alto`, `vehiculos_medio`, `vehiculos_bajo`
  - `porcentaje_alto`, `porcentaje_medio`, `porcentaje_bajo`
  - `meses_analizados`, `registros_visibles`, `filtros_aplicados`

---

## 7. Seguridad

- **Autorización** con las reglas de `authValidate()`. La lectura de `public.app_users` es la misma que ya hace el portal con la sesión del usuario. Si las políticas RLS no permitieran leer la propia fila, el portal tampoco dejaría entrar; en ese caso el Worker también rechaza (403), nunca concede.
- **CORS** solo para `ALLOWED_ORIGINS`. `connect/start` exige además que el `Origin` sea uno de ellos.
- **Transacción OAuth en un Durable Object:**
  - `state` = `tx` aleatorio de 256 bits.
  - Cada fase (lanzar, callback, completar) se consume **una sola vez**, incluso con solicitudes simultáneas, y caduca a los 10 minutos.
  - Los tokens pendientes no vinculados se revocan.
- **Vinculación al navegador y a la sesión:**
  - cookie `pu_canva_nav` (HttpOnly, `SameSite=Lax`, Secure en HTTPS, `Path=/oauth`);
  - secreto `binding` solo en memoria de la página que inició;
  - código de finalización solo en el fragmento `#` de la página de retorno;
  - sesión de Supabase del iniciador.
- **Verificador PKCE** de 128 caracteres, que nunca sale del servidor.
- **Tokens** cifrados con AES-GCM. Los datos autenticados incluyen el usuario, así que el blob de un usuario no sirve para otro. La clave de KV es un hash del id del usuario.
- **Páginas de error del Worker** con CSP estricta (sin scripts, `frame-ancestors 'none'`). La página de retorno del portal borra el fragmento del historial y solo avisa a su propio origen.
- **Validación de entradas:**
  - solo PNG, hasta 25 MB;
  - ids con formato estricto;
  - títulos de hasta 255 caracteres;
  - dimensiones ajustadas a los límites de Canva (40–8000 px, área ≤ 25 000 000 px²).
- **Refresh token de un solo uso:** el Worker serializa los refrescos por usuario dentro de cada instancia. KV es eventualmente consistente, así que si dos instancias refrescan a la vez, una puede fallar. En ese caso se pide reconectar.
- **Desconectar** revoca el refresh token en Canva, con lo que también se revocan los tokens derivados.

## 8. Pruebas

> **Ninguna prueba se ha realizado contra Canva ni Cloudflare reales.** Todas las de esta carpeta y `tests/canva_test.py` son **simuladas**.

- `node --test canva-worker/test/worker.test.mjs`: 39 pruebas **simuladas** del Worker.
  - OAuth: lanzamiento de un solo uso, cookie del navegador, tokens pendientes hasta completar, PKCE, `state` reutilizado.
  - **Escenarios de dos usuarios:**
    - B abre el enlace de lanzamiento de A y autoriza con su cuenta;
    - B abre la URL de Canva de A;
    - B intenta completar la transacción de A.

    En ningún caso los permisos de B quedan en el perfil de A.
  - Consumo único con solicitudes simultáneas (Durable Object simulado), revocación al expirar.
  - Autorización contra `app_users`, subida, diseño, plantilla, refresh, errores y secretos.
- `python tests/canva_test.py`: 60 pruebas **simuladas** de extremo a extremo. Corren en un navegador real (Chromium) con el portal real y el Worker real en Node. Canva, Supabase Auth, PostgREST y el Durable Object son simulados. Incluyen:
  - el escenario de dos usuarios con dos navegadores independientes;
  - el escenario del **mismo perfil de navegador**: B abre la URL en otra pestaña y difunde el código por `BroadcastChannel` con el `tx` correcto. La plataforma de A lo rechaza sin llamar a `/canva/connect/complete`. La ventana emergente original sí completa;
  - el rechazo de mensajes que no vienen de la ventana emergente o de la transacción actual.
- Sustituciones del simulador (`test/simulador.mjs`):
  - Canva Connect;
  - Supabase Auth y `public.app_users` con RLS;
  - el namespace de Durable Objects: una instancia por nombre, solicitudes procesadas de una en una, almacenamiento en memoria y alarmas disparadas a mano.

  Reproduce el modelo de consistencia documentado de Cloudflare, **no** el servicio real.
- Las pruebas simuladas **no** sustituyen la prueba real del punto 5.

Contratos de la API verificados en canva.dev (diciembre de 2026):

- autorización y token;
- revocación;
- `asset-uploads`;
- `designs`;
- `brand-templates/{id}/dataset`;
- `autofills`.
