// SIMULADOR de Canva Connect y Supabase Auth para pruebas automáticas.
// No se conecta a Canva real: reproduce los contratos documentados en canva.dev
// (token/PKCE, refresh de un solo uso, asset-uploads, designs, dataset, autofills)
// para validar el Worker sin credenciales reales.
import { createHash } from 'node:crypto';
import { TransaccionOAuth } from '../src/index.js';

export const SIM = {
  clientId: 'SIM-CLIENT-ID',
  clientSecret: 'SIM-SECRET-NO-REAL',
  supabaseUrl: 'https://sim-supabase.test',
  supabaseKey: 'sb_publishable_SIM',
  workerOrigin: 'http://127.0.0.1',
};

const b64url = (buf) => Buffer.from(buf).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

export function crearSimulador(opts = {}) {
  const st = {
    // Sesiones de Supabase (token → usuario de Auth) y filas de public.app_users
    usuarios: Object.assign({ 'sb-token-ana': { id: 'uid-ana', email: 'ana@tecnomotum.com', app_metadata: { provider: 'google' } },
                              'sb-token-ext': { id: 'uid-ext', email: 'x@gmail.com', app_metadata: { provider: 'google' } } }, opts.usuarios || {}),
    perfiles: (opts.perfiles || [{ auth_user_id: 'uid-ana', email: 'ana@tecnomotum.com', role: 'user', is_active: true }]).slice(),
    consultasPerfil: [],
    codigos: new Map(),     // code → {challenge, redirect_uri, scope}
    accesos: new Map(),     // access → {exp, refresh}
    refresh: new Map(),     // refresh → {vivo}
    assets: new Map(),      // assetId → {name, bytes}
    jobs: new Map(),        // jobId → {polls, assetId}
    autofills: new Map(),
    disenos: [],
    revocados: [],
    llamadas: [],
    expiraEn: opts.expiraEn || 14400,
    dataset: opts.dataset || { 'Titulo': { type: 'text' }, 'Total unidades': { type: 'text' }, 'Grafica': { type: 'image' } },
    autofillPermitido: opts.autofillPermitido !== false,
    fallaSubida: false,
    // Fallo forzado del siguiente POST /oauth/token: { status, body } (respuesta de Canva) o 'red' (sin respuesta)
    fallaCanje: null,
    n: 0,
  };
  const id = (p) => p + (++st.n).toString(36).toUpperCase().padStart(6, '0');

  // Llamado por la prueba cuando el navegador "autoriza" en Canva
  st.autorizar = (authUrl) => {
    const u = new URL(authUrl);
    if (u.origin + u.pathname !== 'https://www.canva.com/api/oauth/authorize') throw new Error('authorize URL inesperada');
    const q = u.searchParams;
    if (q.get('client_id') !== SIM.clientId) throw new Error('client_id');
    if (q.get('response_type') !== 'code') throw new Error('response_type');
    if (String(q.get('code_challenge_method')).toLowerCase() !== 's256') throw new Error('method');
    if (!/^[A-Za-z0-9_-]{43}$/.test(q.get('code_challenge') || '')) throw new Error('challenge');
    if (!q.get('state') || q.get('state').length < 32) throw new Error('state');
    const code = id('code');
    st.codigos.set(code, { challenge: q.get('code_challenge'), redirect_uri: q.get('redirect_uri'), scope: q.get('scope') });
    const r = new URL(q.get('redirect_uri'));
    r.searchParams.set('code', code); r.searchParams.set('state', q.get('state'));
    return r.toString();
  };
  st.expirarAccesos = () => { st.accesos.forEach((v) => { v.exp = 0; }); };

  const resp = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

  async function handler(input, init = {}) {
    const req = input instanceof Request ? input : new Request(input, init);
    const url = new URL(req.url);
    const h = req.headers;
    st.llamadas.push({ method: req.method, url: url.origin + url.pathname });

    if (url.origin === SIM.supabaseUrl && url.pathname === '/auth/v1/user') {
      if (h.get('apikey') !== SIM.supabaseKey) return resp(401, { msg: 'apikey' });
      const tok = (h.get('Authorization') || '').replace(/^Bearer\s+/i, '');
      const u = st.usuarios[tok];
      return u ? resp(200, u) : resp(401, { msg: 'invalid JWT' });
    }
    if (url.origin === SIM.supabaseUrl && url.pathname === '/rest/v1/app_users') {
      // PostgREST simulado con RLS: cada sesión solo puede leer su propia fila
      if (h.get('apikey') !== SIM.supabaseKey) return resp(401, { message: 'Invalid API key' });
      const tok = (h.get('Authorization') || '').replace(/^Bearer\s+/i, '');
      const u = st.usuarios[tok];
      if (!u) return resp(401, { message: 'JWT expired' });
      st.consultasPerfil.push({ token: tok, query: url.search, apikey: h.get('apikey') });
      const m = /^eq\.(.+)$/.exec(url.searchParams.get('auth_user_id') || '');
      const filas = st.perfiles.filter((p) => p.auth_user_id === u.id && (!m || p.auth_user_id === decodeURIComponent(m[1])));
      return resp(200, filas);
    }
    if (url.origin !== 'https://api.canva.com') return resp(599, { error: 'host no simulado ' + url.origin });
    const path = url.pathname.replace('/rest/v1', '');

    if (path === '/oauth/token' && st.fallaCanje) {
      const f = st.fallaCanje; st.fallaCanje = null;
      if (f === 'red') throw new TypeError('fetch failed: simulación de red caída');
      return typeof f.body === 'string'
        ? new Response(f.body, { status: f.status, headers: { 'Content-Type': 'text/html' } })
        : resp(f.status, f.body);
    }
    if (path === '/oauth/token' || path === '/oauth/revoke') {
      const basic = 'Basic ' + Buffer.from(SIM.clientId + ':' + SIM.clientSecret).toString('base64');
      if (h.get('Authorization') !== basic) return resp(401, { error: 'invalid_client' });
      if (!/application\/x-www-form-urlencoded/.test(h.get('Content-Type') || '')) return resp(400, { error: 'invalid_request' });
      const f = new URLSearchParams(await req.text());
      if (path === '/oauth/revoke') { st.revocados.push(f.get('token')); st.refresh.delete(f.get('token')); return resp(200, {}); }
      let scope;
      if (f.get('grant_type') === 'authorization_code') {
        const c = st.codigos.get(f.get('code'));
        if (!c) return resp(400, { error: 'invalid_grant' });
        st.codigos.delete(f.get('code'));
        const ver = f.get('code_verifier') || '';
        if (!/^[A-Za-z0-9._~-]{43,128}$/.test(ver)) return resp(400, { error: 'invalid_request' });
        if (b64url(createHash('sha256').update(ver).digest()) !== c.challenge) return resp(400, { error: 'invalid_grant' });
        if (c.redirect_uri && f.get('redirect_uri') !== c.redirect_uri) return resp(400, { error: 'invalid_grant' });
        scope = c.scope;
      } else if (f.get('grant_type') === 'refresh_token') {
        const r = st.refresh.get(f.get('refresh_token'));
        if (!r || !r.vivo) return resp(400, { error: 'invalid_grant' });
        r.vivo = false; // un solo uso
        scope = r.scope;
      } else return resp(400, { error: 'unsupported_grant_type' });
      const access = id('acc'), refresh = id('ref');
      st.accesos.set(access, { exp: Date.now() + st.expiraEn * 1000 });
      st.refresh.set(refresh, { vivo: true, scope });
      return resp(200, { access_token: access, refresh_token: refresh, token_type: 'Bearer', expires_in: st.expiraEn, scope });
    }

    const tok = (h.get('Authorization') || '').replace(/^Bearer\s+/i, '');
    const a = st.accesos.get(tok);
    if (!a || a.exp < Date.now()) return resp(401, { code: 'invalid_access_token', message: 'Access token is invalid' });

    if (path === '/asset-uploads' && req.method === 'POST') {
      if (h.get('Content-Type') !== 'application/octet-stream') return resp(400, { code: 'bad_request_body' });
      let meta; try { meta = JSON.parse(h.get('Asset-Upload-Metadata') || ''); } catch (e) { return resp(400, { code: 'invalid_header_value' }); }
      if (!meta.name_base64) return resp(400, { code: 'invalid_header_value' });
      const name = Buffer.from(meta.name_base64, 'base64').toString('utf8');
      if (name.length > 50) return resp(400, { code: 'invalid_field' });
      const bytes = new Uint8Array(await req.arrayBuffer());
      const jid = id('job');
      st.jobs.set(jid, { polls: 0, name, bytes: bytes.length, falla: st.fallaSubida });
      return resp(200, { job: { id: jid, status: 'in_progress' } });
    }
    let m = /^\/asset-uploads\/(.+)$/.exec(path);
    if (m && req.method === 'GET') {
      const j = st.jobs.get(m[1]);
      if (!j) return resp(404, { code: 'not_found' });
      j.polls++;
      if (j.polls < 2) return resp(200, { job: { id: m[1], status: 'in_progress' } });
      if (j.falla) return resp(200, { job: { id: m[1], status: 'failed', error: { code: 'import_failed', message: 'Simulated failure' } } });
      if (!j.assetId) { j.assetId = id('Mas'); st.assets.set(j.assetId, { name: j.name }); }
      return resp(200, { job: { id: m[1], status: 'success', asset: { id: j.assetId, type: 'image', name: j.name } } });
    }
    if (path === '/designs' && req.method === 'POST') {
      const b = await req.json();
      if (b.type !== 'type_and_asset') return resp(400, { code: 'invalid_field' });
      const dt = b.design_type || {};
      if (dt.type !== 'custom' || !(dt.width >= 40 && dt.width <= 8000 && dt.height >= 40 && dt.height <= 8000) || dt.width * dt.height > 25000000)
        return resp(400, { code: 'invalid_field', message: 'design_type' });
      if (!st.assets.has(b.asset_id)) return resp(400, { code: 'invalid_field', message: 'asset_id' });
      if (!b.title || b.title.length > 255) return resp(400, { code: 'invalid_field', message: 'title' });
      const did = id('DAG');
      st.disenos.push({ id: did, body: b });
      return resp(200, { design: { id: did, title: b.title, urls: { edit_url: 'https://www.canva.com/api/design/' + did + '/edit', view_url: 'https://www.canva.com/api/design/' + did + '/view' } } });
    }
    m = /^\/brand-templates\/([^/]+)\/dataset$/.exec(path);
    if (m && req.method === 'GET') return resp(200, { dataset: st.dataset });
    if (path === '/autofills' && req.method === 'POST') {
      if (!st.autofillPermitido) return resp(403, { code: 'permission_denied', message: 'Autofill requires a supported plan' });
      const b = await req.json();
      const jid = id('afj');
      st.autofills.set(jid, { polls: 0, body: b });
      return resp(200, { job: { id: jid, status: 'in_progress' } });
    }
    m = /^\/autofills\/(.+)$/.exec(path);
    if (m && req.method === 'GET') {
      const j = st.autofills.get(m[1]);
      if (!j) return resp(404, { code: 'not_found' });
      j.polls++;
      if (j.polls < 2) return resp(200, { job: { id: m[1], status: 'in_progress' } });
      return resp(200, { job: { id: m[1], status: 'success', result: { type: 'create_design', design: { id: 'DAGAF1', title: j.body.title, urls: { edit_url: 'https://www.canva.com/api/design/DAGAF1/edit', view_url: 'https://www.canva.com/api/design/DAGAF1/view' } } } } });
    }
    return resp(404, { code: 'not_found', message: 'simulador: ' + req.method + ' ' + path });
  }
  st.fetch = handler;
  return st;
}

export function envSimulado(kv, extra = {}) {
  const env = Object.assign({
    CANVA_CLIENT_ID: SIM.clientId,
    CANVA_CLIENT_SECRET: SIM.clientSecret,
    CANVA_REDIRECT_URI: 'https://worker.sim/oauth/callback',
    CANVA_RETURN_URL: 'https://portal.sim/canva-retorno.html',
    ALLOWED_ORIGINS: 'https://portal.sim',
    SUPABASE_URL: SIM.supabaseUrl,
    SUPABASE_PUBLISHABLE_KEY: SIM.supabaseKey,
    ALLOWED_EMAIL_DOMAINS: 'tecnomotum.com',
    SUPERADMIN_EMAIL: 'jefe@tecnomotum.com',
    TOKEN_ENC_KEY: 'clave-de-prueba-larga-0123456789abcdef-NO-REAL',
    CANVA_KV: kv,
  }, extra);
  if (!('OAUTH_TX' in extra)) env.OAUTH_TX = doNamespace(TransaccionOAuth, env);
  return env;
}

// SIMULACIÓN de un namespace de Durable Objects: una instancia por nombre, solicitudes procesadas
// de una en una (como el modelo de un solo hilo de Cloudflare) y almacenamiento en memoria.
export function doNamespace(Clase, env) {
  const inst = new Map();
  return {
    _inst: inst,
    idFromName: (n) => String(n),
    get(id) {
      if (!inst.has(id)) {
        const mem = new Map(); let alarma = null;
        const clon = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));
        const state = { storage: {
          get: async (k) => clon(mem.get(k)), put: async (k, v) => { mem.set(k, clon(v)); },
          delete: async (k) => mem.delete(k), deleteAll: async () => { mem.clear(); alarma = null; },
          setAlarm: async (t) => { alarma = t; },
        } };
        const obj = new Clase(state, env);
        let cola = Promise.resolve();
        inst.set(id, {
          mem, obj, alarma: () => alarma,
          fetch(u, init) { const p = cola.then(() => obj.fetch(new Request(u, init))); cola = p.catch(() => {}); return p; },
        });
      }
      return inst.get(id);
    },
    async dispararAlarmas() { for (const v of inst.values()) if (v.alarma()) { const p = v.obj.alarm(); await p; } },
  };
}

export function kvMemoria() {
  const m = new Map();
  return {
    _m: m,
    async get(k) { const v = m.get(k); if (!v) return null; if (v.exp && v.exp < Date.now()) { m.delete(k); return null; } return v.val; },
    async put(k, val, o) { m.set(k, { val, exp: o && o.expirationTtl ? Date.now() + o.expirationTtl * 1000 : 0 }); },
    async delete(k) { m.delete(k); },
  };
}

// PNG mínimo válido (1×1)
export const PNG_1x1 = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg==', 'base64');
