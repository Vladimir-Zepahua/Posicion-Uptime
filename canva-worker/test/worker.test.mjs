// Pruebas SIMULADAS del Worker: TODAS usan canva-worker/test/simulador.mjs en lugar de
// Canva Connect, Supabase Auth y PostgREST (public.app_users con RLS). No contactan servicios reales.
// Ejecutar: node --test canva-worker/test/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import worker, { pkceChallenge, seal, unseal, fitDesign, buildAutofillData } from '../src/index.js';
import { crearSimulador, envSimulado, kvMemoria, PNG_1x1, SIM } from './simulador.mjs';

const ORIGIN = 'https://portal.sim';
const W = 'https://worker.sim';

function preparar(extraEnv, simOpts) {
  const sim = crearSimulador(simOpts);
  const kv = kvMemoria();
  const env = envSimulado(kv, extraEnv);
  globalThis.fetch = sim.fetch;
  const call = async (path, { method = 'GET', token = 'sb-token-ana', body, headers = {}, origin = ORIGIN } = {}) => {
    const h = Object.assign({}, headers);
    if (token) h.Authorization = 'Bearer ' + token;
    if (origin) h.Origin = origin;
    const res = await worker.fetch(new Request(W + path, { method, headers: h, body }), env);
    const ct = res.headers.get('Content-Type') || '';
    return { res, status: res.status, data: ct.includes('json') ? await res.json() : await res.text() };
  };
  const conectar = async (token = 'sb-token-ana') => {
    const s = await call('/canva/connect/start', { method: 'POST', token });
    assert.equal(s.status, 200, JSON.stringify(s.data));
    const cb = sim.autorizar(s.data.auth_url);
    const r = await call(new URL(cb).pathname + new URL(cb).search, { token: null, origin: null });
    return { start: s, cb: r };
  };
  return { sim, kv, env, call, conectar };
}

test('health informa configuración faltante sin exponer secretos', async () => {
  const { call } = preparar({ CANVA_CLIENT_SECRET: '', TOKEN_ENC_KEY: '' });
  const r = await call('/health', { token: null });
  assert.equal(r.status, 200);
  assert.equal(r.data.ok, false);
  assert.ok(r.data.falta_configurar.includes('CANVA_CLIENT_SECRET'));
  assert.ok(!JSON.stringify(r.data).includes(SIM.clientSecret));
  const s = await call('/canva/status');
  assert.equal(s.status, 503);
  assert.equal(s.data.error, 'worker_sin_configurar');
});

test('CORS solo para orígenes permitidos', async () => {
  const { env } = preparar();
  const ok = await worker.fetch(new Request(W + '/canva/status', { method: 'OPTIONS', headers: { Origin: ORIGIN } }), env);
  assert.equal(ok.status, 204);
  assert.equal(ok.headers.get('Access-Control-Allow-Origin'), ORIGIN);
  const no = await worker.fetch(new Request(W + '/canva/status', { method: 'OPTIONS', headers: { Origin: 'https://malicioso.example' } }), env);
  assert.equal(no.status, 403);
  assert.equal(no.headers.get('Access-Control-Allow-Origin'), null);
});

test('exige sesión válida de Supabase y dominio institucional', async () => {
  const { call } = preparar();
  assert.equal((await call('/canva/status', { token: null })).status, 401);
  assert.equal((await call('/canva/status', { token: 'token-falso' })).data.error, 'sesion_invalida');
  assert.equal((await call('/canva/status', { token: 'sb-token-ext' })).data.error, 'dominio_no_permitido');
  const ok = await call('/canva/status');
  assert.equal(ok.status, 200);
  assert.equal(ok.data.connected, false);
});

test('inicio OAuth: PKCE S256, state aleatorio, scopes mínimos y origen validado', async () => {
  const { call, kv } = preparar();
  const r = await call('/canva/connect/start', { method: 'POST' });
  const u = new URL(r.data.auth_url);
  assert.equal(u.origin + u.pathname, 'https://www.canva.com/api/oauth/authorize');
  assert.equal(u.searchParams.get('client_id'), SIM.clientId);
  assert.equal(u.searchParams.get('response_type'), 'code');
  assert.equal(u.searchParams.get('code_challenge_method').toLowerCase(), 's256');
  assert.match(u.searchParams.get('code_challenge'), /^[A-Za-z0-9_-]{43}$/);
  assert.ok(u.searchParams.get('state').length >= 40);
  assert.deepEqual(u.searchParams.get('scope').split(' ').sort(), ['asset:read', 'asset:write', 'design:content:write', 'design:meta:read']);
  assert.ok(!r.data.auth_url.includes('+'), 'scope codificado con %20');
  // El verificador PKCE no viaja al navegador y el estado se guarda cifrado
  const guardado = [...kv._m.values()][0].val;
  assert.ok(guardado.startsWith('v1.'));
  assert.ok(!r.data.auth_url.includes('verifier'));
  const r2 = await call('/canva/connect/start', { method: 'POST' });
  assert.notEqual(new URL(r2.data.auth_url).searchParams.get('state'), u.searchParams.get('state'));
  const malo = await call('/canva/connect/start', { method: 'POST', origin: 'https://otro.example' });
  assert.equal(malo.status, 403);
});

test('callback: intercambia código con PKCE, guarda tokens cifrados y avisa al portal', async () => {
  const { call, conectar, kv, sim } = preparar();
  const { cb } = await conectar();
  assert.equal(cb.status, 200);
  assert.match(cb.data, /pu-canva-oauth/);
  assert.match(cb.data, /"https:\/\/portal\.sim"/);
  assert.match(cb.res.headers.get('Content-Security-Policy'), /frame-ancestors 'none'/);
  // Tokens: nunca en claro en KV
  const vals = [...kv._m.values()].map((v) => v.val).join('|');
  sim.accesos.forEach((_, acc) => assert.ok(!vals.includes(acc)));
  sim.refresh.forEach((_, ref) => assert.ok(!vals.includes(ref)));
  const st = await call('/canva/status');
  assert.equal(st.data.connected, true);
  assert.ok(!JSON.stringify(st.data).match(/acc0|ref0/i), 'status no expone tokens');
});

test('callback rechaza state reutilizado, desconocido o de error', async () => {
  const { call, sim } = preparar();
  const s = await call('/canva/connect/start', { method: 'POST' });
  const cb = new URL(sim.autorizar(s.data.auth_url));
  const p = cb.pathname + cb.search;
  assert.equal((await call(p, { token: null, origin: null })).status, 200);
  const otra = await call(p, { token: null, origin: null });
  assert.equal(otra.status, 400, 'state de un solo uso');
  const falso = await call('/oauth/callback?code=x&state=inventado', { token: null, origin: null });
  assert.equal(falso.status, 400);
  const s2 = await call('/canva/connect/start', { method: 'POST' });
  const st2 = new URL(s2.data.auth_url).searchParams.get('state');
  const den = await call('/oauth/callback?error=access_denied&state=' + st2, { token: null, origin: null });
  assert.equal(den.status, 400);
  assert.match(den.data, /Cancelaste/);
});

test('verificador PKCE alterado es rechazado por el simulador de Canva', async () => {
  const { call, sim } = preparar();
  const s = await call('/canva/connect/start', { method: 'POST' });
  const u = new URL(s.data.auth_url);
  u.searchParams.set('code_challenge', await pkceChallenge('otro-verificador-que-no-corresponde-000000000000'));
  const cb = new URL(sim.autorizar(u.toString()));
  const r = await call(cb.pathname + cb.search, { token: null, origin: null });
  assert.equal(r.status, 400);
  assert.equal((await call('/canva/status')).data.connected, false);
});

test('subida de PNG, sondeo del trabajo y creación del diseño', async () => {
  const { call, conectar, sim } = preparar();
  await conectar();
  const up = await call('/canva/assets', { method: 'POST', body: PNG_1x1, headers: { 'Content-Type': 'image/png', 'X-Asset-Name': encodeURIComponent('Uptime del Día 14-12-2026') } });
  assert.equal(up.status, 200, JSON.stringify(up.data));
  assert.equal(up.data.job.status, 'in_progress');
  let j;
  for (let i = 0; i < 5; i++) { j = await call('/canva/assets/jobs/' + up.data.job.id); if (j.data.job.status !== 'in_progress') break; }
  assert.equal(j.data.job.status, 'success');
  const assetId = j.data.job.asset.id;
  assert.equal(j.data.job.asset.name, 'Uptime del Día 14-12-2026');
  const d = await call('/canva/designs', { method: 'POST', body: JSON.stringify({ asset_id: assetId, title: 'Uptime del Día', width: 1920, height: 12000 }), headers: { 'Content-Type': 'application/json' } });
  assert.equal(d.status, 200, JSON.stringify(d.data));
  assert.match(d.data.design.urls.edit_url, /^https:\/\/www\.canva\.com\//);
  const enviado = sim.disenos[0].body;
  assert.ok(enviado.design_type.height <= 8000 && enviado.design_type.width * enviado.design_type.height <= 25000000);
  assert.ok(Math.abs(enviado.design_type.width / enviado.design_type.height - 1920 / 12000) < 0.01, 'conserva la proporción');
});

test('rechaza archivos que no son PNG e ids manipulados', async () => {
  const { call, conectar } = preparar();
  await conectar();
  assert.equal((await call('/canva/assets', { method: 'POST', body: Buffer.from('GIF89a....') })).status, 415);
  assert.equal((await call('/canva/assets/jobs/..%2F..%2Fusers')).status, 400);
  assert.equal((await call('/canva/designs', { method: 'POST', body: JSON.stringify({ asset_id: 'a/b', width: 10, height: 10 }) })).status, 400);
});

test('sin conexión con Canva responde 409 canva_no_conectado', async () => {
  const { call } = preparar();
  const r = await call('/canva/assets', { method: 'POST', body: PNG_1x1 });
  assert.equal(r.status, 409);
  assert.equal(r.data.error, 'canva_no_conectado');
});

test('refresca el token vencido (refresh de un solo uso) y reintenta', async () => {
  const { call, conectar, sim } = preparar();
  await conectar();
  sim.expirarAccesos();
  const antes = [...sim.refresh.entries()].filter(([, v]) => v.vivo).map(([k]) => k);
  const r = await call('/canva/assets', { method: 'POST', body: PNG_1x1 });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  antes.forEach((k) => assert.equal(sim.refresh.get(k).vivo, false, 'el refresh anterior quedó consumido'));
  assert.ok(sim.llamadas.some((l) => l.url.endsWith('/oauth/token')));
  // Un segundo uso funciona con el nuevo refresh guardado
  sim.expirarAccesos();
  assert.equal((await call('/canva/assets', { method: 'POST', body: PNG_1x1 })).status, 200);
});

test('refresh inválido elimina la conexión y pide reconectar', async () => {
  const { call, conectar, sim } = preparar();
  await conectar();
  sim.expirarAccesos();
  sim.refresh.forEach((v) => { v.vivo = false; });
  const r = await call('/canva/assets', { method: 'POST', body: PNG_1x1 });
  assert.equal(r.status, 409);
  assert.equal((await call('/canva/status')).data.connected, false);
});

test('error de subida en Canva se reporta como trabajo fallido', async () => {
  const { call, conectar, sim } = preparar();
  await conectar();
  sim.fallaSubida = true;
  const up = await call('/canva/assets', { method: 'POST', body: PNG_1x1 });
  let j;
  for (let i = 0; i < 5; i++) { j = await call('/canva/assets/jobs/' + up.data.job.id); if (j.data.job.status !== 'in_progress') break; }
  assert.equal(j.data.job.status, 'failed');
  assert.equal(j.data.job.error.code, 'import_failed');
});

test('desconectar revoca en Canva y borra los tokens', async () => {
  const { call, conectar, sim } = preparar();
  await conectar();
  const r = await call('/canva/disconnect', { method: 'POST' });
  assert.equal(r.status, 200);
  assert.equal(sim.revocados.length, 1);
  assert.equal((await call('/canva/status')).data.connected, false);
});

test('aislamiento: un usuario no usa la conexión de otro', async () => {
  const { call, conectar, sim } = preparar();
  sim.usuarios['sb-token-beto'] = { id: 'uid-beto', email: 'beto@tecnomotum.com', app_metadata: { provider: 'google' } };
  sim.perfiles.push({ auth_user_id: 'uid-beto', email: 'beto@tecnomotum.com', role: 'admin', is_active: true });
  await conectar('sb-token-ana');
  assert.equal((await call('/canva/status', { token: 'sb-token-beto' })).data.connected, false);
  assert.equal((await call('/canva/assets', { method: 'POST', body: PNG_1x1, token: 'sb-token-beto' })).status, 409);
});

test('plantilla: lee el dataset real y solo llena campos existentes', async () => {
  const mapa = JSON.stringify({ 'Titulo': 'titulo_reporte', 'Total unidades': 'total_unidades', 'Grafica': '@captura', 'Campo inventado': 'x' });
  const { call, conectar, sim } = preparar({ CANVA_BRAND_TEMPLATE_ID: 'EAFsim', CANVA_TEMPLATE_FIELD_MAP: mapa });
  const s = await conectar();
  const scope = new URL(s.start.data.auth_url).searchParams.get('scope');
  assert.ok(scope.includes('brandtemplate:content:read'));
  const ds = await call('/canva/template/dataset');
  assert.deepEqual(Object.keys(ds.data.dataset).sort(), ['Grafica', 'Titulo', 'Total unidades']);
  const af = await call('/canva/autofills', { method: 'POST', body: JSON.stringify({ title: 'R', asset_id: 'Mas1', valores: { titulo_reporte: 'Uptime', total_unidades: '42' } }) });
  assert.equal(af.status, 200, JSON.stringify(af.data));
  assert.ok(af.data.omitidos.some((o) => o.startsWith('Campo inventado')));
  const body = [...sim.autofills.values()][0].body;
  assert.equal(body.brand_template_id, 'EAFsim');
  assert.deepEqual(body.data['Total unidades'], { type: 'text', text: '42' });
  assert.deepEqual(body.data['Grafica'], { type: 'image', asset_id: 'Mas1' });
  assert.ok(!('Campo inventado' in body.data));
  let j;
  for (let i = 0; i < 4; i++) { j = await call('/canva/autofills/' + af.data.job.id); if (j.data.job.status !== 'in_progress') break; }
  assert.match(j.data.job.result.design.urls.edit_url, /canva\.com/);
});

test('plantilla en plan no compatible devuelve 403 identificable', async () => {
  const { call, conectar, sim } = preparar({ CANVA_BRAND_TEMPLATE_ID: 'EAFsim', CANVA_TEMPLATE_FIELD_MAP: '{"Titulo":"titulo_reporte"}' });
  sim.autofillPermitido = false;
  await conectar();
  const af = await call('/canva/autofills', { method: 'POST', body: JSON.stringify({ title: 'R', valores: { titulo_reporte: 'X' } }) });
  assert.equal(af.status, 403);
  assert.match(af.data.error, /^canva_permiso_/);
});

test('utilidades: cifrado autenticado, ajuste de dimensiones y mapa', async () => {
  const b = await seal('k'.repeat(40), { a: 1 }, 'tok|u1');
  assert.deepEqual(await unseal('k'.repeat(40), b, 'tok|u1'), { a: 1 });
  await assert.rejects(unseal('k'.repeat(40), b, 'tok|u2'), 'AAD distinto no descifra');
  await assert.rejects(unseal('z'.repeat(40), b, 'tok|u1'));
  assert.deepEqual(fitDesign(1920, 1080), { width: 1920, height: 1080 });
  const f = fitDesign(9000, 9000);
  assert.ok(f.width <= 8000 && f.width * f.height <= 25000000);
  const r = buildAutofillData({ T: { type: 'text' }, C: { type: 'chart' } }, { T: 'no_existe', C: 'x' }, {}, '');
  assert.equal(r.usados.length, 0);
  assert.equal(r.omitidos.length, 2);
});

test('el repositorio no contiene secretos de Canva ni service_role', () => {
  const raiz = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
  const hallazgos = [];
  const recorrer = (d) => readdirSync(d).forEach((n) => {
    if (['.git', 'node_modules', 'fixtures', '__pycache__'].includes(n)) return;
    const p = join(d, n);
    if (statSync(p).isDirectory()) return recorrer(p);
    if (!/\.(html|js|mjs|py|toml|json|md|sql|txt)$/.test(n)) return;
    const t = readFileSync(p, 'utf8');
    if (/cnvca[A-Za-z0-9_-]{8,}/.test(t)) hallazgos.push(p + ': Client Secret de Canva');
    if (/service_role["']?\s*[:=]\s*["']ey/.test(t) || /sb_secret_[A-Za-z0-9]/.test(t)) hallazgos.push(p + ': clave secreta de Supabase');
  });
  recorrer(raiz);
  assert.deepEqual(hallazgos, []);
});

// ── Autorización equivalente a authValidate() del portal (SIMULADO) ──────────
// Cada caso usa un token nuevo: el Worker guarda en caché (30 s) la autorización por token
let _n = 0;
function conUsuario(u, perfiles) {
  const tok = 'sb-token-' + u.id + '-' + (++_n);
  return { tok, opts: { usuarios: { [tok]: Object.assign({ app_metadata: { provider: 'google' } }, u) }, perfiles } };
}
async function estado(u, perfiles, extraEnv) {
  const x = conUsuario(u, perfiles);
  const { call, sim } = preparar(extraEnv, x.opts);
  const r = await call('/canva/status', { token: x.tok });
  return { r, sim };
}
const PEDRO = { id: 'uid-pedro', email: 'pedro@tecnomotum.com' };

test('autorización: usuario válido de app_users es aceptado y la consulta usa su sesión y la clave publicable', async () => {
  const { r, sim } = await estado(PEDRO, [{ auth_user_id: 'uid-pedro', email: 'Pedro@Tecnomotum.com ', role: 'User', is_active: true }]);
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const q = sim.consultasPerfil[0];
  assert.equal(q.apikey, SIM.supabaseKey, 'clave publicable');
  assert.match(q.token, /^sb-token-uid-pedro-/, 'sesión del propio usuario (no service_role)');
  assert.match(q.query, /auth_user_id=eq\.uid-pedro/);
});

test('autorización: rechaza usuario sin registro en app_users', async () => {
  const { r } = await estado(PEDRO, []);
  assert.equal(r.status, 403);
  assert.equal(r.data.error, 'usuario_no_autorizado');
});

test('autorización: rechaza usuario con is_active = false', async () => {
  const { r } = await estado(PEDRO, [{ auth_user_id: 'uid-pedro', email: PEDRO.email, role: 'user', is_active: false }]);
  assert.equal(r.status, 403);
  assert.match(r.data.message, /inactiva/);
});

test('autorización: rechaza perfil sin indicador de estado reconocible', async () => {
  const { r } = await estado(PEDRO, [{ auth_user_id: 'uid-pedro', email: PEDRO.email, role: 'user' }]);
  assert.equal(r.status, 403);
});

test('autorización: rechaza rol inválido o vacío', async () => {
  for (const role of ['editor', '', null, 'superadministrador']) {
    const { r } = await estado(PEDRO, [{ auth_user_id: 'uid-pedro', email: PEDRO.email, role, is_active: true }]);
    assert.equal(r.status, 403, 'rol ' + role);
    assert.equal(r.data.error, 'usuario_no_autorizado');
  }
});

test('autorización: rechaza correo del perfil distinto al autenticado (o ausente)', async () => {
  for (const email of ['otro@tecnomotum.com', null]) {
    const { r } = await estado(PEDRO, [{ auth_user_id: 'uid-pedro', email, role: 'user', is_active: true }]);
    assert.equal(r.status, 403, 'correo ' + email);
  }
});

test('autorización: rechaza perfil con auth_user_id distinto (no confía en el filtro de la consulta)', async () => {
  // Simula una política RLS mal configurada que devolviera otra fila: el Worker debe rechazarla igual
  const x = conUsuario(PEDRO, []);
  const { call, sim } = preparar({}, x.opts);
  const orig = sim.fetch;
  globalThis.fetch = async (input, init) => {
    const url = String(input instanceof Request ? input.url : input);
    if (url.includes('/rest/v1/app_users')) return new Response(JSON.stringify([{ auth_user_id: 'uid-otro', email: PEDRO.email, role: 'user', is_active: true }]), { status: 200 });
    return orig(input, init);
  };
  const r = await call('/canva/status', { token: x.tok });
  assert.equal(r.status, 403);
});

test('autorización: rechaza usuario que no inició sesión con Google', async () => {
  for (const provider of ['email', 'github', undefined]) {
    const u = Object.assign({}, PEDRO, { id: 'uid-p-' + provider });
    const x = conUsuario(u, [{ auth_user_id: u.id, email: u.email, role: 'user', is_active: true }]);
    x.opts.usuarios[x.tok].app_metadata = provider ? { provider } : {};
    const { call } = preparar({}, x.opts);
    const r = await call('/canva/status', { token: x.tok });
    assert.equal(r.status, 403, 'proveedor ' + provider);
    assert.match(r.data.message, /Google/);
  }
});

test('autorización: regla exclusiva del SuperAdministrador', async () => {
  const SA = { id: 'uid-jefe', email: 'jefe@tecnomotum.com' };
  // correo del SuperAdministrador con rol superadmin: aceptado
  assert.equal((await estado(SA, [{ auth_user_id: 'uid-jefe', email: SA.email, role: 'superadmin', is_active: true }])).r.status, 200);
  // correo del SuperAdministrador con otro rol: rechazado
  assert.equal((await estado(SA, [{ auth_user_id: 'uid-jefe', email: SA.email, role: 'admin', is_active: true }])).r.status, 403);
  // otro correo con rol superadmin: rechazado
  const r = (await estado(PEDRO, [{ auth_user_id: 'uid-pedro', email: PEDRO.email, role: 'superadmin', is_active: true }])).r;
  assert.equal(r.status, 403);
  assert.match(r.data.message, /SuperAdministrador/);
});

test('autorización: sin registro no puede iniciar OAuth ni subir imágenes', async () => {
  const x = conUsuario(PEDRO, []);
  const { call } = preparar({}, x.opts);
  assert.equal((await call('/canva/connect/start', { method: 'POST', token: x.tok })).status, 403);
  assert.equal((await call('/canva/assets', { method: 'POST', token: x.tok, body: PNG_1x1 })).status, 403);
});

test('configuración: sin ALLOWED_EMAIL_DOMAINS el Worker no atiende solicitudes', async () => {
  for (const v of ['', '  ', ' , ']) {
    const { call } = preparar({ ALLOWED_EMAIL_DOMAINS: v });
    const h = await call('/health', { token: null });
    assert.equal(h.data.ok, false);
    assert.ok(h.data.falta_configurar.includes('ALLOWED_EMAIL_DOMAINS'));
    const r = await call('/canva/status');
    assert.equal(r.status, 503);
    assert.equal((await call('/canva/connect/start', { method: 'POST' })).status, 503);
    assert.equal((await call('/oauth/callback?code=x&state=y', { token: null, origin: null })).status, 503);
  }
});

test('configuración: sin SUPERADMIN_EMAIL el Worker no atiende solicitudes', async () => {
  const { call } = preparar({ SUPERADMIN_EMAIL: '' });
  assert.ok((await call('/health', { token: null })).data.falta_configurar.includes('SUPERADMIN_EMAIL'));
  assert.equal((await call('/canva/status')).status, 503);
});
