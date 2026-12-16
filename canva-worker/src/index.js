/**
 * Posicion-Uptime · Intermediario seguro con Canva Connect (Cloudflare Worker)
 * ---------------------------------------------------------------------------
 * - OAuth 2.0 Authorization Code + PKCE (S256) contra Canva.
 * - Los tokens de Canva (acceso y actualización) viven SOLO aquí, cifrados
 *   (AES-GCM) en Cloudflare KV. Nunca se devuelven al navegador.
 * - Cada solicitud del portal se identifica con la sesión de Supabase del
 *   usuario (token de acceso), que se valida contra Supabase Auth.
 * - El Client Secret de Canva y la clave de cifrado son secretos de Cloudflare
 *   (variables de tipo "Secret"); no forman parte del código ni del repositorio.
 *
 * Archivo autocontenido: se puede pegar tal cual en el editor del panel de
 * Cloudflare (Workers & Pages › tu Worker › Edit code). Sin dependencias.
 *
 * Contratos de Canva verificados en canva.dev (diciembre de 2026):
 *   GET  https://www.canva.com/api/oauth/authorize
 *   POST https://api.canva.com/rest/v1/oauth/token          (Basic auth, form-urlencoded)
 *   POST https://api.canva.com/rest/v1/oauth/revoke         (Basic auth, form-urlencoded)
 *   POST https://api.canva.com/rest/v1/asset-uploads        (octet-stream + Asset-Upload-Metadata)
 *   GET  https://api.canva.com/rest/v1/asset-uploads/{id}
 *   POST https://api.canva.com/rest/v1/designs              (type_and_asset, custom 40–8000 px)
 *   GET  https://api.canva.com/rest/v1/brand-templates/{id}/dataset
 *   POST https://api.canva.com/rest/v1/autofills ; GET /v1/autofills/{id}
 */

const CANVA_AUTHORIZE_URL = 'https://www.canva.com/api/oauth/authorize';
const CANVA_API = 'https://api.canva.com/rest/v1';

// Permisos mínimos. Los de plantilla solo se piden si hay plantilla configurada.
const SCOPES_BASE = ['asset:read', 'asset:write', 'design:content:write', 'design:meta:read'];
const SCOPES_PLANTILLA = ['brandtemplate:meta:read', 'brandtemplate:content:read'];

const STATE_TTL_S = 600;               // 10 min para completar la autorización
const COOKIE_NAVEGADOR = 'pu_canva_nav'; // vincula la ventana de autorización con el navegador que la inició
const MAX_PNG_BYTES = 25 * 1024 * 1024; // límite propio, por debajo del de Canva
const MIN_DIM = 40, MAX_DIM = 8000, MAX_AREA = 25000000;

// ── Utilidades ────────────────────────────────────────────────────────────
const enc = new TextEncoder();
const dec = new TextDecoder();

function b64url(bytes) {
  let s = '';
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  for (let i = 0; i < arr.length; i++) s += String.fromCharCode(arr[i]);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
function b64(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s);
}
function unb64(str) {
  const bin = atob(str);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function randomB64url(n) {
  const a = new Uint8Array(n);
  crypto.getRandomValues(a);
  return b64url(a);
}
async function sha256(data) {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', typeof data === 'string' ? enc.encode(data) : data));
}
export async function pkceChallenge(verifier) {
  return b64url(await sha256(verifier));
}

class HttpError extends Error {
  constructor(status, code, message, extra) {
    super(message);
    this.status = status; this.code = code; this.extra = extra || null;
  }
}

function listVar(v) {
  return String(v || '').split(',').map((x) => x.trim()).filter(Boolean);
}

function config(env) {
  return {
    clientId: String(env.CANVA_CLIENT_ID || '').trim(),
    clientSecret: String(env.CANVA_CLIENT_SECRET || ''),
    redirectUri: String(env.CANVA_REDIRECT_URI || '').trim(),
    templateId: String(env.CANVA_BRAND_TEMPLATE_ID || '').trim(),
    fieldMapRaw: String(env.CANVA_TEMPLATE_FIELD_MAP || '').trim(),
    supabaseUrl: String(env.SUPABASE_URL || '').trim().replace(/\/+$/, ''),
    supabaseKey: String(env.SUPABASE_PUBLISHABLE_KEY || '').trim(),
    origins: listVar(env.ALLOWED_ORIGINS),
    domains: listVar(env.ALLOWED_EMAIL_DOMAINS).map((d) => d.toLowerCase().replace(/^@/, '')),
    superadmin: String(env.SUPERADMIN_EMAIL || '').trim().toLowerCase(),
    encKey: String(env.TOKEN_ENC_KEY || ''),
    kv: env.CANVA_KV,
    returnUrl: String(env.CANVA_RETURN_URL || '').trim(),
    tx: env.OAUTH_TX,
  };
}
function missingConfig(c) {
  const faltan = [];
  if (!c.clientId) faltan.push('CANVA_CLIENT_ID');
  if (!c.clientSecret) faltan.push('CANVA_CLIENT_SECRET');
  if (!c.redirectUri) faltan.push('CANVA_REDIRECT_URI');
  if (!c.supabaseUrl) faltan.push('SUPABASE_URL');
  if (!c.supabaseKey) faltan.push('SUPABASE_PUBLISHABLE_KEY');
  if (!c.origins.length) faltan.push('ALLOWED_ORIGINS');
  if (!c.domains.length) faltan.push('ALLOWED_EMAIL_DOMAINS');
  if (!/^[^@\s]+@[^@\s]+$/.test(c.superadmin)) faltan.push('SUPERADMIN_EMAIL');
  if (!c.encKey || c.encKey.length < 32) faltan.push('TOKEN_ENC_KEY');
  if (!c.kv) faltan.push('CANVA_KV (enlace de KV)');
  if (!c.tx) faltan.push('OAUTH_TX (enlace de Durable Object)');
  let ru = null; try { ru = new URL(c.returnUrl); } catch (e) { ru = null; }
  if (!ru || !c.origins.includes(ru.origin)) faltan.push('CANVA_RETURN_URL (página canva-retorno.html en un origen de ALLOWED_ORIGINS)');
  return faltan;
}
function scopesFor(c) {
  return SCOPES_BASE.concat(c.templateId ? SCOPES_PLANTILLA : []);
}

// ── CORS (solo orígenes del portal configurados) ──────────────────────────
function corsHeaders(req, c) {
  const origin = req.headers.get('Origin') || '';
  const h = { 'Vary': 'Origin' };
  if (origin && c.origins.includes(origin)) {
    h['Access-Control-Allow-Origin'] = origin;
    h['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS';
    h['Access-Control-Allow-Headers'] = 'Authorization, Content-Type, X-Asset-Name';
    h['Access-Control-Max-Age'] = '600';
  }
  return h;
}
function json(body, status, extraHeaders) {
  return new Response(JSON.stringify(body), {
    status: status || 200,
    headers: Object.assign({
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
    }, extraHeaders || {}),
  });
}

// ── Cifrado de tokens en KV (AES-GCM, clave derivada de TOKEN_ENC_KEY) ───
const _keyCache = new Map();
async function aesKey(secret) {
  if (_keyCache.has(secret)) return _keyCache.get(secret);
  const k = await crypto.subtle.importKey('raw', await sha256('posicion-uptime/canva/v1|' + secret), 'AES-GCM', false, ['encrypt', 'decrypt']);
  _keyCache.set(secret, k);
  return k;
}
export async function seal(secret, obj, aad) {
  const iv = new Uint8Array(12);
  crypto.getRandomValues(iv);
  const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: enc.encode(aad) }, await aesKey(secret), enc.encode(JSON.stringify(obj)));
  return 'v1.' + b64(iv) + '.' + b64(new Uint8Array(ct));
}
export async function unseal(secret, blob, aad) {
  const p = String(blob || '').split('.');
  if (p.length !== 3 || p[0] !== 'v1') throw new Error('formato');
  const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: unb64(p[1]), additionalData: enc.encode(aad) }, await aesKey(secret), unb64(p[2]));
  return JSON.parse(dec.decode(pt));
}
// La clave KV no contiene el id del usuario en claro
async function tokenKey(uid) { return 'tk:' + b64url(await sha256('uid|' + uid)); }

// ── Identidad y autorización: mismas reglas que authValidate() del portal ──
// 1) sesión válida de Supabase  2) proveedor Google  3) dominio institucional
// 4) perfil en public.app_users (consultado con la sesión del usuario y la clave publicable; respeta RLS)
// 5) auth_user_id y correo coinciden  6) activo  7) rol válido  8) regla exclusiva del SuperAdministrador
export const ROLES_VALIDOS = ['superadmin', 'admin', 'user'];
export function perfilActivo(p) {          // misma precedencia que _authActive() del portal
  if ('active' in p) return p.active === true;
  if ('is_active' in p) return p.is_active === true;
  if ('activo' in p) return p.activo === true;
  if ('status' in p) return /^(active|activo)$/i.test(String(p.status || ''));
  return false;
}
export function perfilRol(p) { return String(p.role != null ? p.role : (p.rol != null ? p.rol : '')).trim().toLowerCase(); }

const NO_AUTORIZADO = (m) => new HttpError(403, 'usuario_no_autorizado', m || 'Tu cuenta no está autorizada para usar la integración con Canva.');
const _userCache = new Map(); // hash(token) → {user, until}
async function requireUser(req, c) {
  const auth = req.headers.get('Authorization') || '';
  const m = /^Bearer\s+(.+)$/i.exec(auth);
  if (!m) throw new HttpError(401, 'sesion_requerida', 'Inicia sesión en el portal para usar Canva.');
  const token = m[1].trim();
  const hk = b64url(await sha256(token));
  const hit = _userCache.get(hk);
  if (hit && hit.until > Date.now()) return hit.user;
  const sbHeaders = { apikey: c.supabaseKey, Authorization: 'Bearer ' + token, Accept: 'application/json' };
  // 1) Sesión
  let r;
  try { r = await fetch(c.supabaseUrl + '/auth/v1/user', { headers: sbHeaders }); }
  catch (e) { throw new HttpError(502, 'supabase_no_disponible', 'No se pudo validar la sesión con Supabase.'); }
  if (r.status === 401 || r.status === 403) throw new HttpError(401, 'sesion_invalida', 'Tu sesión expiró. Vuelve a iniciar sesión en el portal.');
  if (!r.ok) throw new HttpError(502, 'supabase_error', 'No se pudo validar la sesión con Supabase.');
  const u = await r.json().catch(() => null);
  if (!u || !u.id) throw new HttpError(401, 'sesion_invalida', 'Sesión no válida.');
  const email = String(u.email || '').trim().toLowerCase();
  // 2) Proveedor Google
  const am = u.app_metadata || {};
  if (am.provider !== 'google') throw NO_AUTORIZADO('Solo se permite el acceso con una cuenta de Google.');
  // 3) Dominio (obligatorio en la configuración)
  if (!email || !c.domains.some((d) => email.endsWith('@' + d))) throw new HttpError(403, 'dominio_no_permitido', 'Tu cuenta no está autorizada para usar la integración con Canva.');
  // 4) Perfil en public.app_users con la sesión del usuario (nunca service_role)
  let pr;
  try {
    pr = await fetch(c.supabaseUrl + '/rest/v1/app_users?select=*&auth_user_id=eq.' + encodeURIComponent(u.id), { headers: sbHeaders });
  } catch (e) { throw new HttpError(502, 'supabase_no_disponible', 'No fue posible verificar tu autorización.'); }
  if (pr.status === 401) throw new HttpError(401, 'sesion_invalida', 'Tu sesión expiró. Vuelve a iniciar sesión en el portal.');
  if (!pr.ok) throw new HttpError(502, 'supabase_error', 'No fue posible verificar tu autorización.');
  const filas = await pr.json().catch(() => null);
  if (!Array.isArray(filas)) throw new HttpError(502, 'supabase_error', 'No fue posible verificar tu autorización.');
  if (filas.length !== 1) throw NO_AUTORIZADO(filas.length ? 'No fue posible verificar tu autorización.' : 'Tu cuenta no está autorizada para usar esta aplicación.');
  const p = filas[0] || {};
  // 5) Correspondencia de identidad
  if (p.auth_user_id === undefined || String(p.auth_user_id) !== String(u.id)) throw NO_AUTORIZADO('No fue posible verificar tu autorización.');
  if (p.email == null || String(p.email).trim().toLowerCase() !== email) throw NO_AUTORIZADO('Tu perfil no coincide con la cuenta de Google utilizada.');
  // 6) Activo
  if (!perfilActivo(p)) throw NO_AUTORIZADO('Tu cuenta está inactiva.');
  // 7) Rol válido
  const role = perfilRol(p);
  if (!ROLES_VALIDOS.includes(role)) throw NO_AUTORIZADO('Tu cuenta no tiene un rol válido asignado.');
  // 8) SuperAdministrador exclusivo: ese correo solo como superadmin y ningún otro correo como superadmin
  if ((email === c.superadmin) !== (role === 'superadmin')) throw NO_AUTORIZADO('El rol de SuperAdministrador no corresponde a esta cuenta.');
  const user = { id: String(u.id), email, role };
  _userCache.set(hk, { user, until: Date.now() + 30000 }); // 30 s: una baja o desactivación surte efecto pronto
  if (_userCache.size > 500) _userCache.clear();
  return user;
}

// ── Llamadas a Canva ──────────────────────────────────────────────────────
function basicAuth(c) { return 'Basic ' + btoa(c.clientId + ':' + c.clientSecret); }

// ── Diagnóstico OAuth (sin datos sensibles) ───────────────────────────────
// Solo se registran y transmiten: etapa, tipo, estado HTTP y un código de error NORMALIZADO.
// Nunca: authorization code, Client Secret, tokens, verificador PKCE, cookies, binding ni state.
// De la respuesta de Canva solo se lee el identificador `error`/`code`; jamás `message` ni
// `error_description` (texto libre), ni la respuesta completa.
const CODIGO_OAUTH_RE = /^[a-z][a-z0-9_]{0,39}$/;
// Errores que el endpoint /oauth/authorize puede devolver en la URL de retorno (RFC 6749 §4.1.2.1).
// Ese parámetro llega en la URL, así que se acepta solo esta lista cerrada.
const ERRORES_AUTORIZACION = ['access_denied', 'invalid_request', 'unauthorized_client', 'unsupported_response_type',
  'invalid_scope', 'server_error', 'temporarily_unavailable'];
export function normalizarCodigoOAuth(v) {
  const s = String(v == null ? '' : v).trim().toLowerCase();
  if (!s) return 'sin_codigo';
  return CODIGO_OAUTH_RE.test(s) ? s : 'no_reconocido';
}
function codigoAutorizacion(v) {
  const s = normalizarCodigoOAuth(v);
  return ERRORES_AUTORIZACION.includes(s) ? s : 'no_reconocido';
}
// Clasifica el fallo del canje del código (o del refresco) por tokens
export function tipoErrorCanje(http, codigo) {
  if (codigo === 'red') return 'red';
  if (http === 429) return 'limite';
  if (http >= 500) return 'servidor';
  if (codigo === 'respuesta_sin_token') return 'respuesta';
  if (codigo === 'invalid_client' || codigo === 'unauthorized_client' || codigo === 'invalid_access_token' || http === 401) return 'credenciales';
  if (codigo === 'invalid_grant') return 'concesion';
  if (codigo === 'invalid_scope') return 'alcance';
  return 'solicitud';
}
// Código que viaja al portal: «etapa.codigo.http» (p. ej. canje.invalid_client.401)
function diagCodigo(etapa, codigo, http) { return etapa + '.' + codigo + '.' + (Number(http) || 0); }
function registrarOAuth(etapa, tipo, http, codigo) {
  const linea = '[canva-oauth] ' + JSON.stringify({ etapa, tipo, http: Number(http) || 0, codigo });
  if (tipo === 'ok') console.log(linea); else console.warn(linea);
}

async function canvaToken(c, params) {
  let r;
  try {
    r = await fetch(CANVA_API + '/oauth/token', {
      method: 'POST',
      headers: { Authorization: basicAuth(c), 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams(params).toString(),
    });
  } catch (e) {
    throw errorToken(0, 'red');      // sin respuesta de Canva (DNS, TLS, conexión): no se registra el error original
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok || !data || !data.access_token) {
    throw errorToken(r.status, r.ok ? 'respuesta_sin_token' : normalizarCodigoOAuth(data && (data.error || data.code)));
  }
  return data;
}
function errorToken(http, codigo) {
  const tipo = tipoErrorCanje(http, codigo);
  // Mismo estado HTTP que antes para los rechazos (400), de modo que el refresco conserva su comportamiento
  const status = http === 429 ? 429 : (http >= 500 || tipo === 'red') ? 502 : 400;
  const e = new HttpError(status, 'canva_token_' + codigo,
    http === 429 ? 'Canva está limitando las solicitudes. Intenta de nuevo en un momento.'
      : tipo === 'red' ? 'No se pudo contactar a Canva.' : 'Canva rechazó la autorización (' + codigo + ').');
  e.diag = { etapa: 'canje', tipo, http: Number(http) || 0, codigo };
  return e;
}

async function loadTokens(c, uid) {
  const raw = await c.kv.get(await tokenKey(uid));
  if (!raw) return null;
  try { return await unseal(c.encKey, raw, 'tok|' + uid); } catch (e) { return null; }
}
async function saveTokens(c, uid, t) {
  await c.kv.put(await tokenKey(uid), await seal(c.encKey, t, 'tok|' + uid));
}
async function deleteTokens(c, uid) { await c.kv.delete(await tokenKey(uid)); }

// Un refresco por usuario a la vez dentro de este isolate (los refresh tokens de Canva son de un solo uso)
const _refreshing = new Map();
async function accessTokenFor(c, uid, forzar) {
  const t = await loadTokens(c, uid);
  if (!t) throw new HttpError(409, 'canva_no_conectado', 'Conecta tu cuenta de Canva para exportar.');
  if (!forzar && t.expires_at - Date.now() > 60000) return t.access_token;
  if (_refreshing.has(uid)) return _refreshing.get(uid);
  const p = (async () => {
    // Releer por si otro isolate ya refrescó
    const actual = (await loadTokens(c, uid)) || t;
    if (!forzar && actual.expires_at - Date.now() > 60000) return actual.access_token;
    let data;
    try {
      data = await canvaToken(c, { grant_type: 'refresh_token', refresh_token: actual.refresh_token });
    } catch (e) {
      if (e instanceof HttpError && e.status === 400) {
        await deleteTokens(c, uid);
        throw new HttpError(409, 'canva_no_conectado', 'La conexión con Canva expiró. Vuelve a conectar tu cuenta.');
      }
      throw e;
    }
    const nuevo = {
      access_token: data.access_token,
      refresh_token: data.refresh_token || actual.refresh_token,
      expires_at: Date.now() + (Number(data.expires_in) || 3600) * 1000,
      scope: data.scope || actual.scope || '',
      connected_at: actual.connected_at,
    };
    await saveTokens(c, uid, nuevo);
    return nuevo.access_token;
  })();
  _refreshing.set(uid, p);
  try { return await p; } finally { _refreshing.delete(uid); }
}

// Llamada autenticada a Canva con reintento único tras refrescar si el token fue rechazado
async function canvaFetch(c, uid, path, init) {
  let tok = await accessTokenFor(c, uid, false);
  for (let intento = 0; intento < 2; intento++) {
    const headers = Object.assign({}, (init && init.headers) || {}, { Authorization: 'Bearer ' + tok });
    const r = await fetch(CANVA_API + path, Object.assign({}, init || {}, { headers }));
    if (r.status === 401 && intento === 0) { tok = await accessTokenFor(c, uid, true); continue; }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const code = data.code || data.error || ('http_' + r.status);
      if (r.status === 401) { await deleteTokens(c, uid); throw new HttpError(409, 'canva_no_conectado', 'Canva rechazó la conexión. Vuelve a conectar tu cuenta.'); }
      if (r.status === 429) throw new HttpError(429, 'canva_limite', 'Canva está limitando las solicitudes. Espera un momento e intenta de nuevo.');
      if (r.status === 403) throw new HttpError(403, 'canva_permiso_' + code, data.message || 'Tu cuenta o plan de Canva no permite esta operación.');
      throw new HttpError(r.status >= 500 ? 502 : 400, 'canva_' + code, data.message || ('Canva respondió con error ' + r.status + '.'));
    }
    return data;
  }
  throw new HttpError(502, 'canva_error', 'No se pudo completar la solicitud a Canva.');
}

// ── Validaciones de entrada ───────────────────────────────────────────────
function isPng(bytes) {
  const sig = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
  if (bytes.length < 8) return false;
  for (let i = 0; i < 8; i++) if (bytes[i] !== sig[i]) return false;
  return true;
}
function cleanTitle(t, fallback) {
  const s = String(t || '').replace(/[\u0000-\u001f]/g, ' ').trim().slice(0, 255);
  return s || fallback;
}
function jobIdOk(id) { return /^[A-Za-z0-9_-]{1,128}$/.test(String(id || '')); }
export function fitDesign(w, h) {
  w = Math.round(Number(w)); h = Math.round(Number(h));
  if (!(w > 0) || !(h > 0)) throw new HttpError(400, 'dimensiones_invalidas', 'Dimensiones de diseño no válidas.');
  let f = Math.min(1, MAX_DIM / w, MAX_DIM / h, Math.sqrt(MAX_AREA / (w * h)));
  w = Math.max(MIN_DIM, Math.floor(w * f)); h = Math.max(MIN_DIM, Math.floor(h * f));
  return { width: w, height: h };
}
async function readJson(req, max) {
  const len = Number(req.headers.get('Content-Length') || 0);
  if (len > (max || 65536)) throw new HttpError(413, 'solicitud_grande', 'Solicitud demasiado grande.');
  const txt = await req.text();
  if (txt.length > (max || 65536)) throw new HttpError(413, 'solicitud_grande', 'Solicitud demasiado grande.');
  try { return JSON.parse(txt || '{}'); } catch (e) { throw new HttpError(400, 'json_invalido', 'Cuerpo JSON no válido.'); }
}

// Mapa de campos de la plantilla: { "<campo real de la plantilla>": "<clave del reporte>" }
function parseFieldMap(c) {
  if (!c.fieldMapRaw) return null;
  let m;
  try { m = JSON.parse(c.fieldMapRaw); } catch (e) { throw new HttpError(500, 'mapa_invalido', 'CANVA_TEMPLATE_FIELD_MAP no es JSON válido.'); }
  if (!m || typeof m !== 'object' || Array.isArray(m)) throw new HttpError(500, 'mapa_invalido', 'CANVA_TEMPLATE_FIELD_MAP debe ser un objeto JSON.');
  return m;
}
// Construye el "data" del autofill usando SOLO campos que existen en el dataset real de la plantilla
export function buildAutofillData(dataset, fieldMap, valores, assetId) {
  const data = {}, omitidos = [], usados = [];
  Object.keys(fieldMap).forEach((campo) => {
    const def = dataset[campo];
    const fuente = String(fieldMap[campo]);
    if (!def) { omitidos.push(campo + ' (no existe en la plantilla)'); return; }
    if (def.type === 'image') {
      if (fuente === '@captura' && assetId) { data[campo] = { type: 'image', asset_id: assetId }; usados.push(campo); }
      else omitidos.push(campo + ' (campo de imagen: solo admite @captura)');
      return;
    }
    if (def.type === 'text') {
      if (!(fuente in valores)) { omitidos.push(campo + ' (el reporte no tiene «' + fuente + '»)'); return; }
      data[campo] = { type: 'text', text: String(valores[fuente]).slice(0, 2000) }; usados.push(campo);
      return;
    }
    omitidos.push(campo + ' (tipo ' + def.type + ' no soportado)');
  });
  return { data, omitidos, usados };
}

// ── Página de error del OAuth (solo se muestra en la ventana de autorización) ──
function paginaError(mensaje, status, extraHeaders) {
  const esc = (x) => String(x).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const html = '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Canva · Posicion-Uptime</title><style>body{font-family:system-ui,sans-serif;background:#081E43;color:#F2F6FB;display:grid;place-items:center;min-height:100vh;margin:0}' +
    'main{max-width:440px;padding:28px;text-align:center}h1{font-size:18px}p{color:#A6DBFF;font-size:14px;line-height:1.5}</style></head><body><main>' +
    '<h1>No se pudo conectar con Canva</h1><p>' + esc(mensaje) + '</p><p>Cierra esta ventana y vuelve a intentarlo desde el portal.</p></main></body></html>';
  return new Response(html, {
    status: status || 400,
    headers: Object.assign({
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': 'no-store',
      'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
      'Referrer-Policy': 'no-referrer',
      'X-Content-Type-Options': 'nosniff',
    }, extraHeaders || {}),
  });
}
function leerCookie(req, nombre) {
  const h = req.headers.get('Cookie') || '';
  const m = h.split(/;\s*/).find((x) => x.startsWith(nombre + '='));
  return m ? m.slice(nombre.length + 1) : '';
}
function cookieNavegador(url, valor, maxAge) {
  const segura = url.protocol === 'https:';
  return COOKIE_NAVEGADOR + '=' + valor + '; Path=/oauth; HttpOnly; SameSite=Lax; Max-Age=' + maxAge + (segura ? '; Secure' : '');
}
const hashB64 = async (x) => b64url(await sha256('pu|' + String(x || '')));
function igualSeguro(a, b) {
  a = String(a || ''); b = String(b || '');
  if (!a || a.length !== b.length) return false;
  let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
async function txOp(c, tx, cuerpo) {
  if (!/^[A-Za-z0-9_-]{43}$/.test(String(tx || ''))) return { ok: false, motivo: 'tx_invalida' };
  const stub = c.tx.get(c.tx.idFromName(tx));
  const r = await stub.fetch('https://oauth-tx/op', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  return r.json();
}

// ── Durable Object: una instancia por transacción OAuth ───────────────────
// Un Durable Object procesa sus solicitudes de una en una y sus operaciones de almacenamiento son
// consistentes, así que cada fase (lanzar → callback → autorizada → completar) se consume UNA sola vez.
// Fases: creada → lanzada (cookie del navegador fijada) → canjeando → autorizada (tokens PENDIENTES)
//        → completada (tokens activos en el perfil del iniciador). Nunca se reutiliza ni retrocede.
export class TransaccionOAuth {
  constructor(state, env) { this.state = state; this.env = env; }
  async fetch(req) {
    const b = await req.json();
    const st = this.state.storage;
    const t = await st.get('t');
    const ahora = Date.now();
    const res = (o) => new Response(JSON.stringify(o), { headers: { 'Content-Type': 'application/json' } });
    if (b.op === 'crear') {
      if (t) return res({ ok: false, motivo: 'existe' });
      await st.put('t', { fase: 'creada', uid: b.uid, origin: b.origin, verifier: b.verifier, bindingHash: b.bindingHash,
        launchHash: b.launchHash, challenge: b.challenge, exp: ahora + STATE_TTL_S * 1000, intentos: 0 });
      await st.setAlarm(ahora + STATE_TTL_S * 1000);
      return res({ ok: true });
    }
    if (!t) return res({ ok: false, motivo: 'no_existe' });
    if (t.exp < ahora) { await this._terminar(t); return res({ ok: false, motivo: 'expirada' }); }
    if (b.op === 'lanzar') {
      if (t.fase !== 'creada') return res({ ok: false, motivo: 'ya_usada' });
      if (!igualSeguro(t.launchHash, b.launchHash)) return res({ ok: false, motivo: 'enlace_invalido' });
      t.fase = 'lanzada'; t.browserHash = b.browserHash;
      await st.put('t', t);
      return res({ ok: true, challenge: t.challenge });
    }
    if (b.op === 'callback') {
      if (t.fase !== 'lanzada') return res({ ok: false, motivo: 'ya_usada' });
      if (!igualSeguro(t.browserHash, b.browserHash)) { await this._terminar(t); return res({ ok: false, motivo: 'otro_navegador' }); }
      t.fase = 'canjeando';
      await st.put('t', t);
      return res({ ok: true, verifier: t.verifier, uid: t.uid });
    }
    if (b.op === 'autorizada') {
      if (t.fase !== 'canjeando') return res({ ok: false, motivo: 'fase' });
      t.fase = 'autorizada'; t.tokens = b.tokensSellados; t.completionHash = b.completionHash; delete t.verifier;
      await st.put('t', t);
      return res({ ok: true });
    }
    if (b.op === 'fallar') { await this._terminar(t); return res({ ok: true }); }
    if (b.op === 'completar') {
      if (t.fase !== 'autorizada') return res({ ok: false, motivo: t.fase === 'completada' ? 'ya_usada' : 'no_autorizada' });
      const valido = t.uid === b.uid && igualSeguro(t.bindingHash, b.bindingHash) && igualSeguro(t.completionHash, b.completionHash);
      if (!valido) {
        t.intentos = (t.intentos || 0) + 1;
        if (t.intentos >= 3) { await this._terminar(t); return res({ ok: false, motivo: 'vinculacion_invalida' }); }
        await st.put('t', t);
        return res({ ok: false, motivo: 'vinculacion_invalida' });
      }
      const tokens = t.tokens;
      await st.put('t', { fase: 'completada', exp: t.exp });
      return res({ ok: true, tokensSellados: tokens });
    }
    return res({ ok: false, motivo: 'op' });
  }
  // Transacción abandonada o rechazada: se revocan en Canva los tokens que nunca se vincularon
  async _terminar(t) {
    if (t && t.tokens && t.uid) {
      try {
        const tok = await unseal(String(this.env.TOKEN_ENC_KEY || ''), t.tokens, 'pend|' + t.uid);
        await fetch(CANVA_API + '/oauth/revoke', {
          method: 'POST',
          headers: { Authorization: 'Basic ' + btoa(String(this.env.CANVA_CLIENT_ID || '').trim() + ':' + String(this.env.CANVA_CLIENT_SECRET || '')), 'Content-Type': 'application/x-www-form-urlencoded' },
          body: new URLSearchParams({ token: tok.refresh_token }).toString(),
        });
      } catch (e) { /* se descarta igualmente */ }
    }
    await this.state.storage.deleteAll();
  }
  async alarm() {
    const t = await this.state.storage.get('t');
    await this._terminar(t);
  }
}

// ── Rutas ─────────────────────────────────────────────────────────────────
async function route(req, c, url) {
  const p = url.pathname.replace(/\/+$/, '') || '/';
  const M = req.method;

  if (p === '/health' && M === 'GET') {
    const faltan = missingConfig(c);
    return json({ ok: faltan.length === 0, falta_configurar: faltan, plantilla: !!c.templateId });
  }

  const faltan = missingConfig(c);
  if (faltan.length) throw new HttpError(503, 'worker_sin_configurar', 'El Worker de Canva no está configurado: falta ' + faltan.join(', ') + '.');

  // Paso 2 (ventana emergente): fija la cookie que liga la autorización a ESTE navegador y redirige a Canva
  if (p === '/oauth/launch' && M === 'GET') {
    const tx = url.searchParams.get('tx') || '';
    const navegador = randomB64url(32);
    const r = await txOp(c, tx, { op: 'lanzar', launchHash: await hashB64(url.searchParams.get('k')), browserHash: await hashB64(navegador) });
    if (!r.ok) return paginaError(r.motivo === 'ya_usada' ? 'Este enlace de autorización ya se utilizó. Los enlaces son de un solo uso y no deben compartirse.' : 'El enlace de autorización no es válido o expiró.');
    const q = new URLSearchParams({
      client_id: c.clientId, response_type: 'code',
      code_challenge: r.challenge, code_challenge_method: 's256',
      scope: scopesFor(c).join(' '), state: tx, redirect_uri: c.redirectUri,
    });
    return new Response(null, { status: 302, headers: {
      Location: CANVA_AUTHORIZE_URL + '?' + q.toString().replace(/\+/g, '%20'),
      'Set-Cookie': cookieNavegador(url, navegador, STATE_TTL_S), 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer' } });
  }

  // Paso 3: retorno de Canva. Solo se acepta en el navegador que abrió el enlace (cookie) y una sola vez.
  // Los tokens quedan PENDIENTES; no se activan hasta que el portal del iniciador complete la vinculación.
  if (p === '/oauth/callback' && M === 'GET') {
    const tx = url.searchParams.get('state') || '';
    const borrar = { 'Set-Cookie': cookieNavegador(url, '', 0) };
    const nav = leerCookie(req, COOKIE_NAVEGADOR);
    let r;
    try { r = await txOp(c, tx, { op: 'callback', browserHash: await hashB64(nav) }); }
    catch (e) {
      registrarOAuth('transaccion', 'fallo_transaccion', 0, 'transaccion_no_disponible');
      return paginaError('No se pudo validar la solicitud de autorización. Cierra esta ventana e inténtalo de nuevo.', 503, borrar);
    }
    if (!r.ok) {
      // La solicitud no pertenece a una transacción válida de este navegador: no se regresa al portal
      registrarOAuth('transaccion', 'rechazo_transaccion', 0, !nav ? 'sin_cookie' : normalizarCodigoOAuth(r.motivo));
      const msg = r.motivo === 'otro_navegador' || !nav
        ? 'Esta autorización no se inició en este navegador. Por seguridad no se vinculó ninguna cuenta de Canva.'
        : r.motivo === 'ya_usada' ? 'Esta autorización ya se procesó.' : 'La solicitud de autorización no es válida o expiró.';
      return paginaError(msg, 400, borrar);
    }
    const volver = (frag) => new Response(null, { status: 302, headers: Object.assign({ Location: c.returnUrl + '#' + new URLSearchParams(frag).toString(), 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer' }, borrar) });
    const fallarTx = async () => { try { await txOp(c, tx, { op: 'fallar' }); } catch (e) { /* la alarma la descarta al expirar */ } };
    const err = url.searchParams.get('error');
    const code = url.searchParams.get('code');
    // (1) Rechazo de Canva en la pantalla de permisos (o retorno sin código)
    if (err || !code) {
      const codigo = err ? codigoAutorizacion(err) : 'sin_codigo';
      registrarOAuth('autorizacion', 'rechazo_canva', 0, codigo);
      await fallarTx();
      return volver({ tx, ok: '0', error: codigo === 'access_denied' ? 'cancelado' : 'canva', d: diagCodigo('autorizacion', codigo, 0) });
    }
    // (2) Intercambio del código por tokens
    let data;
    try {
      data = await canvaToken(c, { grant_type: 'authorization_code', code, code_verifier: r.verifier, redirect_uri: c.redirectUri });
    } catch (e) {
      const dg = (e && e.diag) || { etapa: 'canje', tipo: 'interno', http: 0, codigo: 'error_interno' };
      registrarOAuth(dg.etapa, dg.tipo, dg.http, dg.codigo);
      await fallarTx();
      return volver({ tx, ok: '0', error: 'canje', d: diagCodigo(dg.etapa, dg.codigo, dg.http) });
    }
    registrarOAuth('canje', 'ok', 200, 'ok');
    // (3) Registro de los tokens pendientes en la transacción
    const completion = randomB64url(32);
    const uidTx = r.uid;
    let a;
    try {
      const sellados = await seal(c.encKey, {
        access_token: data.access_token, refresh_token: data.refresh_token,
        expires_at: Date.now() + (Number(data.expires_in) || 3600) * 1000, scope: data.scope || '', connected_at: Date.now(),
      }, 'pend|' + uidTx);
      a = await txOp(c, tx, { op: 'autorizada', tokensSellados: sellados, completionHash: await hashB64(completion) });
    } catch (e) {
      a = { ok: false, motivo: 'error_interno' };
      await fallarTx();
    }
    if (!a.ok) {
      const motivo = normalizarCodigoOAuth(a.motivo);
      registrarOAuth('transaccion', 'fallo_transaccion', 0, motivo);
      return volver({ tx, ok: '0', error: 'estado', d: diagCodigo('transaccion', motivo, 0) });
    }
    // El código de finalización viaja en el fragmento (#): no llega a ningún servidor
    return volver({ tx, ok: '1', c: completion });
  }

  const user = await requireUser(req, c);

  if (p === '/canva/status' && M === 'GET') {
    const t = await loadTokens(c, user.id);
    return json({ connected: !!t, plantilla: !!c.templateId, scope: t ? t.scope : '' });
  }

  // Paso 1: el portal del usuario autenticado crea la transacción. Recibe en memoria el secreto de
  // vinculación (binding) y un enlace de lanzamiento de un solo uso para la ventana emergente.
  if (p === '/canva/connect/start' && M === 'POST') {
    const origin = req.headers.get('Origin') || '';
    if (!c.origins.includes(origin)) throw new HttpError(403, 'origen_no_permitido', 'Origen no permitido.');
    const tx = randomB64url(32);            // también es el "state" de OAuth
    const verifier = randomB64url(96);      // 128 caracteres (43–128 permitidos); nunca sale del servidor
    const binding = randomB64url(32);
    const launch = randomB64url(32);
    const r = await txOp(c, tx, { op: 'crear', uid: user.id, origin, verifier, bindingHash: await hashB64(binding), launchHash: await hashB64(launch), challenge: await pkceChallenge(verifier) });
    if (!r.ok) throw new HttpError(500, 'transaccion', 'No se pudo iniciar la autorización.');
    const base = url.origin;
    const lq = new URLSearchParams({ tx, k: launch });
    return json({ tx, binding, launch_url: base + '/oauth/launch?' + lq.toString(), expira_en: STATE_TTL_S });
  }

  // Paso 4: el MISMO portal que inició (sesión de Supabase + binding en memoria) entrega el código de
  // finalización que recibió de su ventana emergente. Solo entonces los tokens quedan activos.
  if (p === '/canva/connect/complete' && M === 'POST') {
    const origin = req.headers.get('Origin') || '';
    if (!c.origins.includes(origin)) throw new HttpError(403, 'origen_no_permitido', 'Origen no permitido.');
    const b = await readJson(req);
    const r = await txOp(c, String(b.tx || ''), { op: 'completar', uid: user.id, bindingHash: await hashB64(b.binding), completionHash: await hashB64(b.code) });
    if (!r.ok) throw new HttpError(403, 'vinculacion_invalida', 'La autorización de Canva no corresponde a esta sesión. No se vinculó ninguna cuenta.');
    let tokens;
    try { tokens = await unseal(c.encKey, r.tokensSellados, 'pend|' + user.id); }
    catch (e) { throw new HttpError(403, 'vinculacion_invalida', 'La autorización de Canva no corresponde a esta sesión.'); }
    await saveTokens(c, user.id, tokens);
    return json({ connected: true });
  }

  if (p === '/canva/disconnect' && M === 'POST') {
    const t = await loadTokens(c, user.id);
    if (t && t.refresh_token) {
      try {
        await fetch(CANVA_API + '/oauth/revoke', {
          method: 'POST',
          headers: { Authorization: basicAuth(c), 'Content-Type': 'application/x-www-form-urlencoded' },
          body: new URLSearchParams({ token: t.refresh_token }).toString(),
        });
      } catch (e) { /* se elimina localmente aunque Canva no responda */ }
    }
    await deleteTokens(c, user.id);
    return json({ connected: false });
  }

  if (p === '/canva/assets' && M === 'POST') {
    const len = Number(req.headers.get('Content-Length') || 0);
    if (len > MAX_PNG_BYTES) throw new HttpError(413, 'imagen_grande', 'La imagen del reporte es demasiado grande.');
    const bytes = new Uint8Array(await req.arrayBuffer());
    if (bytes.length > MAX_PNG_BYTES) throw new HttpError(413, 'imagen_grande', 'La imagen del reporte es demasiado grande.');
    if (!isPng(bytes)) throw new HttpError(415, 'no_es_png', 'Solo se aceptan imágenes PNG.');
    let nombre = 'Reporte';
    try { nombre = decodeURIComponent(req.headers.get('X-Asset-Name') || 'Reporte'); } catch (e) { /* nombre por defecto */ }
    nombre = cleanTitle(nombre, 'Reporte').slice(0, 50);
    const data = await canvaFetch(c, user.id, '/asset-uploads', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/octet-stream',
        'Asset-Upload-Metadata': JSON.stringify({ name_base64: b64(enc.encode(nombre)) }),
      },
      body: bytes,
    });
    return json({ job: data.job || null });
  }

  let m = /^\/canva\/assets\/jobs\/([^/]+)$/.exec(p);
  if (m && M === 'GET') {
    if (!jobIdOk(m[1])) throw new HttpError(400, 'job_invalido', 'Identificador de trabajo no válido.');
    const data = await canvaFetch(c, user.id, '/asset-uploads/' + encodeURIComponent(m[1]), { method: 'GET' });
    return json({ job: data.job || null });
  }

  if (p === '/canva/designs' && M === 'POST') {
    const b = await readJson(req);
    const assetId = String(b.asset_id || '');
    if (!jobIdOk(assetId)) throw new HttpError(400, 'asset_invalido', 'Identificador de imagen no válido.');
    const dims = fitDesign(b.width, b.height);
    const data = await canvaFetch(c, user.id, '/designs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        type: 'type_and_asset',
        design_type: { type: 'custom', width: dims.width, height: dims.height },
        asset_id: assetId,
        title: cleanTitle(b.title, 'Reporte Posicion-Uptime'),
      }),
    });
    const d = data.design || {};
    return json({ design: { id: d.id, title: d.title, urls: d.urls || {} } });
  }

  if (p === '/canva/template/dataset' && M === 'GET') {
    if (!c.templateId) throw new HttpError(404, 'sin_plantilla', 'No hay plantilla de marca configurada.');
    const data = await canvaFetch(c, user.id, '/brand-templates/' + encodeURIComponent(c.templateId) + '/dataset', { method: 'GET' });
    return json({ dataset: data.dataset || {} });
  }

  if (p === '/canva/autofills' && M === 'POST') {
    if (!c.templateId) throw new HttpError(404, 'sin_plantilla', 'No hay plantilla de marca configurada.');
    const fieldMap = parseFieldMap(c);
    if (!fieldMap || !Object.keys(fieldMap).length) throw new HttpError(409, 'mapa_vacio', 'Falta CANVA_TEMPLATE_FIELD_MAP con los campos reales de la plantilla.');
    const b = await readJson(req);
    const valores = (b && typeof b.valores === 'object' && b.valores) ? b.valores : {};
    const assetId = b.asset_id && jobIdOk(b.asset_id) ? String(b.asset_id) : '';
    const ds = await canvaFetch(c, user.id, '/brand-templates/' + encodeURIComponent(c.templateId) + '/dataset', { method: 'GET' });
    const dataset = ds.dataset || {};
    if (!Object.keys(dataset).length) throw new HttpError(409, 'plantilla_sin_campos', 'La plantilla no tiene campos de autollenado.');
    const r = buildAutofillData(dataset, fieldMap, valores, assetId);
    if (!r.usados.length) throw new HttpError(409, 'mapa_sin_coincidencias', 'Ningún campo del mapa coincide con la plantilla: ' + r.omitidos.join('; '));
    const data = await canvaFetch(c, user.id, '/autofills', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'create_from_brand_template', brand_template_id: c.templateId, title: cleanTitle(b.title, 'Reporte Posicion-Uptime'), data: r.data }),
    });
    return json({ job: data.job || null, omitidos: r.omitidos });
  }

  m = /^\/canva\/autofills\/([^/]+)$/.exec(p);
  if (m && M === 'GET') {
    if (!jobIdOk(m[1])) throw new HttpError(400, 'job_invalido', 'Identificador de trabajo no válido.');
    const data = await canvaFetch(c, user.id, '/autofills/' + encodeURIComponent(m[1]), { method: 'GET' });
    return json({ job: data.job || null });
  }

  throw new HttpError(404, 'no_encontrado', 'Ruta no encontrada.');
}

export default {
  async fetch(req, env) {
    const c = config(env);
    const url = new URL(req.url);
    const cors = corsHeaders(req, c);
    if (req.method === 'OPTIONS') {
      return new Response(null, { status: cors['Access-Control-Allow-Origin'] ? 204 : 403, headers: cors });
    }
    try {
      const res = await route(req, c, url);
      Object.keys(cors).forEach((k) => res.headers.set(k, cors[k]));
      return res;
    } catch (e) {
      const he = e instanceof HttpError ? e : new HttpError(500, 'error_interno', 'Error interno del Worker de Canva.');
      if (!(e instanceof HttpError)) console.error('[canva-worker]', e && e.stack || e);
      return json({ error: he.code, message: he.message }, he.status, cors);
    }
  },
};
