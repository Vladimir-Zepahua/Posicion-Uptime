# Worker de Canva · Posicion-Uptime

Intermediario seguro entre el portal (`index.html`) y **Canva Connect**. Permite exportar los reportes de **Uptime del Día** y **Uptime Mensual** a la cuenta de Canva de cada usuario.

> **Estado:** el código y las pruebas **simuladas** están completos. La integración **no se ha validado contra Canva real**: falta crear la app en Canva, desplegar el Worker y hacer una exportación real con credenciales configuradas.

---

## 1. Cómo funciona

```
Portal (navegador)                Worker (Cloudflare)                     Canva / Supabase
──────────────────                ───────────────────                     ────────────────
Sesión de Supabase  ──Bearer──▶   valida la sesión  ───────────────────▶  /auth/v1/user
«Conectar con Canva» ─────────▶   /canva/connect/start
                                  · genera state + PKCE (S256)
                                  · guarda el verificador cifrado en KV (10 min)
ventana emergente  ◀── auth_url ─
       └──────────────────────────────────────────────────────────────▶  www.canva.com/api/oauth/authorize
                                  /oauth/callback  ◀──── code + state ──  (el usuario autoriza)
                                  · valida state (un solo uso)
                                  · canjea el código con PKCE + Client Secret ─▶ /rest/v1/oauth/token
                                  · guarda access/refresh token CIFRADOS en KV
postMessage ◀── página de cierre ─
«Exportar a Canva»: PNG ──────▶   /canva/assets ──────────────────────▶  /rest/v1/asset-uploads
sondeo ───────────────────────▶   /canva/assets/jobs/:id ─────────────▶  /rest/v1/asset-uploads/:id
crear diseño ─────────────────▶   /canva/designs ─────────────────────▶  /rest/v1/designs
enlace de edición ◀───────────
```

- **Los tokens de Canva nunca salen del Worker.** Se guardan cifrados (AES-GCM) en KV, asociados al usuario de Supabase. El navegador solo envía su sesión de Supabase.
- **El Client Secret** de Canva es un *Secret* de Cloudflare. No está en el repositorio ni en el HTML.
- El token de acceso de Canva dura unas horas; el Worker lo **renueva** con el refresh token (de un solo uso) cuando hace falta.
- La autorización se abre en una **ventana emergente**, así el reporte cargado en el portal no se pierde y la exportación continúa sola al terminar.

### Endpoints del Worker

| Método | Ruta | Uso |
|---|---|---|
| GET | `/health` | Indica qué configuración falta (sin mostrar valores). |
| GET | `/canva/status` | ¿El usuario tiene Canva conectado? ¿Hay plantilla? |
| POST | `/canva/connect/start` | Devuelve la URL de autorización de Canva (PKCE + state). |
| GET | `/oauth/callback` | Retorno de Canva: canjea el código y guarda los tokens. |
| POST | `/canva/disconnect` | Revoca el acceso en Canva y borra los tokens. |
| POST | `/canva/assets` | Sube el PNG del reporte (máx. 25 MB). |
| GET | `/canva/assets/jobs/:id` | Estado de la subida. |
| POST | `/canva/designs` | Crea el diseño con la imagen (dimensiones de la captura, dentro de los límites de Canva). |
| GET | `/canva/template/dataset` | Campos reales de la plantilla de marca (si hay). |
| POST | `/canva/autofills` · GET `/canva/autofills/:id` | Autollenado de la plantilla (opcional). |

Todas, salvo `/health` y `/oauth/callback`, exigen `Authorization: Bearer <token de sesión de Supabase>`. El Worker aplica **las mismas reglas que `authValidate()` del portal**:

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

## 4. Paso a paso en el panel de Cloudflare (sin terminal)

### 4.1 Crear el espacio KV
1. **Workers & Pages › KV** (o *Storage & Databases › KV*) › **Create namespace**.
2. Nombre: `posicion-uptime-canva`. Créalo.

### 4.2 Crear el Worker
1. **Workers & Pages › Create › Create Worker**.
2. Nombre: `posicion-uptime-canva`. Pulsa **Deploy** (con el código de ejemplo).
3. Anota la URL que muestra Cloudflare (`https://posicion-uptime-canva.<tu-subdominio>.workers.dev`).
4. Pulsa **Edit code**, borra el contenido del archivo y **pega completo** `canva-worker/src/index.js`. Pulsa **Deploy**.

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

*(Alternativa por terminal: `wrangler.toml` ya trae el enlace KV y las variables. Basta con poner los valores, `wrangler secret put CANVA_CLIENT_SECRET`, `wrangler secret put TOKEN_ENC_KEY` y `wrangler deploy`.)*

---

## 5. Activar en el portal

1. En `index.html`, asigna la URL del Worker (sin barra final):
   ```js
   var CANVA_WORKER_URL = 'https://posicion-uptime-canva.<tu-subdominio>.workers.dev';
   ```
2. Publica el portal en el mismo origen que pusiste en `ALLOWED_ORIGINS`.
3. Prueba real:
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
- **state** aleatorio de 256 bits, de un solo uso, que caduca a los 10 minutos.
- **Verificador PKCE** de 128 caracteres, guardado cifrado y nunca enviado al navegador.
- **Tokens** cifrados con AES-GCM. Los datos autenticados incluyen el usuario, así que el blob de un usuario no sirve para otro. La clave de KV es un hash del id del usuario.
- **Página de retorno** con CSP estricta (`script-src` con nonce, `frame-ancestors 'none'`). Avisa al portal con `postMessage` dirigido solo al origen registrado.
- **Validación de entradas:**
  - solo PNG, hasta 25 MB;
  - ids con formato estricto;
  - títulos de hasta 255 caracteres;
  - dimensiones ajustadas a los límites de Canva (40–8000 px, área ≤ 25 000 000 px²).
- **Refresh token de un solo uso:** el Worker serializa los refrescos por usuario dentro de cada instancia. KV es eventualmente consistente, así que si dos instancias refrescan a la vez, una puede fallar. En ese caso se pide reconectar.
- **Desconectar** revoca el refresh token en Canva, con lo que también se revocan los tokens derivados.

## 8. Pruebas

- `node --test canva-worker/test/worker.test.mjs`: 31 pruebas **simuladas** del Worker:
  - OAuth/PKCE, state y refresh;
  - subida, diseño y plantilla;
  - errores y aislamiento entre usuarios;
  - secretos;
  - **autorización contra `app_users`**: sin registro, inactivo, rol inválido, correo distinto, proveedor distinto de Google, regla del SuperAdministrador, y configuración sin `ALLOWED_EMAIL_DOMAINS` o `SUPERADMIN_EMAIL`.

  Canva, Supabase Auth y PostgREST con RLS se sustituyen por `test/simulador.mjs`.
- `python tests/canva_test.py`: pruebas **simuladas** de extremo a extremo. El navegador usa el portal real y el Worker real (en Node) contra el simulador de Canva.
- Las pruebas simuladas **no** sustituyen la prueba real del punto 5.

Contratos de la API verificados en canva.dev (diciembre de 2026):

- autorización y token;
- revocación;
- `asset-uploads`;
- `designs`;
- `brand-templates/{id}/dataset`;
- `autofills`.
