// Pruebas SIMULADAS del Worker: TODAS usan canva-worker/test/simulador.mjs en lugar de
// Canva Connect, Supabase Auth y PostgREST (public.app_users con RLS). No contactan servicios reales.
// Ejecutar: node --test canva-worker/test/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import worker, { pkceChallenge, seal, unseal, fitDesign, buildAutofillData, normalizarCodigoOAuth, tipoErrorCanje } from '../src/index.js';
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
  // Flujo OAuth completo en un "navegador" simulado (tarro de cookies propio)
  const ruta = (u) => { const x = new URL(u); return x.pathname + x.search; };
  const iniciar = async (token = 'sb-token-ana') => call('/canva/connect/start', { method: 'POST', token });
  const lanzar = async (launchUrl, nav) => {
    const r = await call(ruta(launchUrl), { token: null, origin: null, headers: nav.cookie ? { Cookie: nav.cookie } : {} });
    const sc = r.res.headers.get('Set-Cookie') || '';
    if (sc) nav.cookie = sc.split(';')[0];
    return { status: r.status, location: r.res.headers.get('Location'), data: r.data, setCookie: sc };
  };
  const volverDeCanva = async (authUrl, nav, transformar) => {
    const cb = sim.autorizar(transformar ? transformar(authUrl) : authUrl);
    const r = await call(ruta(cb), { token: null, origin: null, headers: nav.cookie ? { Cookie: nav.cookie } : {} });
    const loc = r.res.headers.get('Location') || '';
    return { status: r.status, location: loc, frag: new URLSearchParams(loc.split('#')[1] || ''), data: r.data, setCookie: r.res.headers.get('Set-Cookie') || '' };
  };
  const completar = (token, tx, binding, code) => call('/canva/connect/complete', { method: 'POST', token, body: JSON.stringify({ tx, binding, code }) });
  const conectar = async (token = 'sb-token-ana') => {
    const nav = {};
    const s = await iniciar(token);
    assert.equal(s.status, 200, JSON.stringify(s.data));
    const l = await lanzar(s.data.launch_url, nav);
    assert.equal(l.status, 302, String(l.data));
    const v = await volverDeCanva(l.location, nav);
    assert.equal(v.status, 302, String(v.data));
    const c = await completar(token, s.data.tx, s.data.binding, v.frag.get('c'));
    assert.equal(c.status, 200, JSON.stringify(c.data));
    return { start: s, authUrl: l.location, cb: v, completo: c, nav };
  };
  return { sim, kv, env, call, conectar, iniciar, lanzar, volverDeCanva, completar };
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

test('inicio OAuth: transacción, secreto de vinculación y enlace de lanzamiento de un solo uso', async () => {
  const { iniciar, lanzar, call } = preparar();
  const r = await iniciar();
  assert.equal(r.status, 200);
  assert.match(r.data.tx, /^[A-Za-z0-9_-]{43}$/);
  assert.match(r.data.binding, /^[A-Za-z0-9_-]{43}$/);
  assert.ok(r.data.launch_url.startsWith(W + '/oauth/launch?'));
  assert.ok(!/canva\.com|verifier|code_challenge/.test(r.data.launch_url), 'el portal no recibe la URL de Canva ni datos PKCE');
  assert.ok(!r.data.launch_url.includes(r.data.binding), 'el secreto de vinculación no viaja en la URL');
  const nav = {};
  const l = await lanzar(r.data.launch_url, nav);
  assert.equal(l.status, 302);
  const u = new URL(l.location);
  assert.equal(u.origin + u.pathname, 'https://www.canva.com/api/oauth/authorize');
  assert.equal(u.searchParams.get('client_id'), SIM.clientId);
  assert.equal(u.searchParams.get('response_type'), 'code');
  assert.equal(u.searchParams.get('code_challenge_method').toLowerCase(), 's256');
  assert.match(u.searchParams.get('code_challenge'), /^[A-Za-z0-9_-]{43}$/);
  assert.equal(u.searchParams.get('state'), r.data.tx);
  assert.deepEqual(u.searchParams.get('scope').split(' ').sort(), ['asset:read', 'asset:write', 'design:content:write', 'design:meta:read']);
  assert.ok(!l.location.includes('+'), 'scope codificado con %20');
  assert.match(l.setCookie, /^pu_canva_nav=[A-Za-z0-9_-]{43}; Path=\/oauth; HttpOnly; SameSite=Lax/);
  // El enlace de lanzamiento es de un solo uso (aunque se reenvíe a otra persona)
  const otra = await lanzar(r.data.launch_url, {});
  assert.equal(otra.status, 400);
  assert.match(otra.data, /un solo uso/);
  const malo = await call('/canva/connect/start', { method: 'POST', origin: 'https://otro.example' });
  assert.equal(malo.status, 403);
  const r2 = await iniciar();
  assert.notEqual(r2.data.tx, r.data.tx);
});

test('callback: tokens PENDIENTES hasta completar; luego cifrados y activos', async () => {
  const { call, iniciar, lanzar, volverDeCanva, completar, kv, sim, env } = preparar();
  const nav = {};
  const s = await iniciar();
  const l = await lanzar(s.data.launch_url, nav);
  const v = await volverDeCanva(l.location, nav);
  assert.equal(v.status, 302);
  assert.ok(v.location.startsWith('https://portal.sim/canva-retorno.html#'), v.location);
  assert.equal(v.frag.get('tx'), s.data.tx);
  assert.equal(v.frag.get('ok'), '1');
  assert.match(v.frag.get('c'), /^[A-Za-z0-9_-]{43}$/);
  assert.ok(!v.location.includes('acc') && !v.location.includes('ref0'), 'la redirección no lleva tokens');
  assert.match(v.setCookie, /Max-Age=0/, 'la cookie del navegador se elimina');
  assert.equal((await call('/canva/status')).data.connected, false, 'sin completar no hay conexión activa');
  assert.equal(kv._m.size, 0, 'nada guardado en KV antes de completar');
  const c = await completar('sb-token-ana', s.data.tx, s.data.binding, v.frag.get('c'));
  assert.equal(c.status, 200);
  const st = await call('/canva/status');
  assert.equal(st.data.connected, true);
  const vals = [...kv._m.values()].map((x) => x.val).join('|');
  sim.accesos.forEach((_, acc) => assert.ok(!vals.includes(acc)));
  sim.refresh.forEach((_, ref) => assert.ok(!vals.includes(ref)));
  // La transacción se consumió: completar otra vez no vuelve a vincular
  assert.equal((await completar('sb-token-ana', s.data.tx, s.data.binding, v.frag.get('c'))).status, 403);
  void env;
});

test('callback: sin la cookie del navegador que inició, no se canjea el código', async () => {
  const { call, iniciar, lanzar, volverDeCanva, sim } = preparar();
  const s = await iniciar();
  const l = await lanzar(s.data.launch_url, {});
  const tokensAntes = sim.accesos.size;
  const v = await volverDeCanva(l.location, {});   // otro navegador (sin cookie)
  assert.equal(v.status, 400);
  assert.match(v.data, /no se inició en este navegador/);
  assert.equal(sim.accesos.size, tokensAntes, 'no se pidió ningún token a Canva');
  assert.ok(!sim.llamadas.some((x) => x.url.endsWith('/oauth/token')));
  // y la transacción queda anulada aunque después llegue el navegador correcto
  const nav2 = { cookie: 'pu_canva_nav=valor-adivinado' };
  assert.equal((await volverDeCanva(l.location, nav2)).status, 400);
  assert.equal((await call('/canva/status')).data.connected, false);
});

test('callback: state desconocido, reutilizado o cancelación en Canva', async () => {
  const { call, iniciar, lanzar, volverDeCanva } = preparar();
  const s = await iniciar(); const nav = {};
  const l = await lanzar(s.data.launch_url, nav);
  const v = await volverDeCanva(l.location, nav);
  assert.equal(v.status, 302);
  const cbRepetido = await call('/oauth/callback?code=otro&state=' + s.data.tx, { token: null, origin: null, headers: { Cookie: nav.cookie || '' } });
  assert.equal(cbRepetido.status, 400, 'state de un solo uso');
  assert.equal((await call('/oauth/callback?code=x&state=inventado', { token: null, origin: null })).status, 400);
  const s2 = await iniciar(); const nav2 = {};
  await lanzar(s2.data.launch_url, nav2);
  const den = await call('/oauth/callback?error=access_denied&state=' + s2.data.tx, { token: null, origin: null, headers: { Cookie: nav2.cookie } });
  assert.equal(den.status, 302);
  const f = new URLSearchParams(den.res.headers.get('Location').split('#')[1]);
  assert.equal(f.get('ok'), '0'); assert.equal(f.get('error'), 'cancelado');
});

test('verificador PKCE alterado es rechazado por el simulador de Canva', async () => {
  const { call, iniciar, lanzar, volverDeCanva } = preparar();
  const s = await iniciar(); const nav = {};
  const l = await lanzar(s.data.launch_url, nav);
  const otro = await pkceChallenge('otro-verificador-que-no-corresponde-000000000000');
  const v = await volverDeCanva(l.location, nav, (u) => { const x = new URL(u); x.searchParams.set('code_challenge', otro); return x.toString(); });
  assert.equal(v.status, 302);
  assert.equal(v.frag.get('ok'), '0');
  assert.equal((await call('/canva/status')).data.connected, false);
});

// ── Escenario de dos usuarios (SIMULADO): A inicia, B autoriza con su propia cuenta de Canva ──
function dosUsuarios() {
  const ctx = preparar({}, {
    usuarios: {
      'sb-token-ana': { id: 'uid-ana', email: 'ana@tecnomotum.com', app_metadata: { provider: 'google' } },
      'sb-token-beto': { id: 'uid-beto', email: 'beto@tecnomotum.com', app_metadata: { provider: 'google' } },
    },
    perfiles: [
      { auth_user_id: 'uid-ana', email: 'ana@tecnomotum.com', role: 'user', is_active: true },
      { auth_user_id: 'uid-beto', email: 'beto@tecnomotum.com', role: 'user', is_active: true },
    ],
  });
  return ctx;
}

test('dos usuarios: B abre el enlace de lanzamiento de A y autoriza → no se vincula a A', async () => {
  const { call, iniciar, lanzar, volverDeCanva, completar, sim, env } = dosUsuarios();
  const a = await iniciar('sb-token-ana');                 // A obtiene su transacción
  const navB = {};                                        // navegador de B
  const l = await lanzar(a.data.launch_url, navB);        // A comparte el enlace; B lo abre primero
  assert.equal(l.status, 302);
  const v = await volverDeCanva(l.location, navB);        // B autoriza con su cuenta de Canva
  assert.equal(v.status, 302);
  const codigoEnNavegadorB = v.frag.get('c');             // el código solo llega a la página de B
  // A no tiene el código: con su sesión y su binding no puede completar
  for (const code of ['', 'adivinado', undefined]) {
    assert.equal((await completar('sb-token-ana', a.data.tx, a.data.binding, code)).status, 403);
  }
  assert.equal((await call('/canva/status', { token: 'sb-token-ana' })).data.connected, false, 'A no quedó con la cuenta de B');
  // Aunque B entregara el código, B no puede completarlo con su sesión (la transacción es de A y ya se anuló)
  assert.equal((await completar('sb-token-beto', a.data.tx, a.data.binding, codigoEnNavegadorB)).status, 403);
  assert.equal((await call('/canva/status', { token: 'sb-token-beto' })).data.connected, false);
  // Los tokens de B nunca se activaron y se revocan en Canva al anular la transacción
  assert.ok(sim.revocados.length >= 1, 'los permisos de B se revocan');
  void env;
});

test('dos usuarios: B abre la URL de Canva de A (sin la cookie) → rechazado sin canjear el código', async () => {
  const { call, iniciar, lanzar, volverDeCanva, sim } = dosUsuarios();
  const a = await iniciar('sb-token-ana');
  const navA = {};
  const l = await lanzar(a.data.launch_url, navA);        // A abre su ventana (cookie en el navegador de A)
  const v = await volverDeCanva(l.location, {});          // B abre la URL de Canva en su navegador
  assert.equal(v.status, 400);
  assert.match(v.data, /no se inició en este navegador/);
  assert.ok(!sim.llamadas.some((x) => x.url.endsWith('/oauth/token')), 'el código de B no se canjeó');
  assert.equal((await call('/canva/status', { token: 'sb-token-ana' })).data.connected, false);
  assert.equal((await call('/canva/status', { token: 'sb-token-beto' })).data.connected, false);
});

test('dos usuarios: B no puede completar con su sesión una transacción de A aunque tenga todo', async () => {
  const { call, iniciar, lanzar, volverDeCanva, completar } = dosUsuarios();
  const a = await iniciar('sb-token-ana'); const navA = {};
  const l = await lanzar(a.data.launch_url, navA);
  const v = await volverDeCanva(l.location, navA);
  const r = await completar('sb-token-beto', a.data.tx, a.data.binding, v.frag.get('c'));
  assert.equal(r.status, 403);
  assert.equal((await call('/canva/status', { token: 'sb-token-beto' })).data.connected, false);
  // A, que sí la inició en su navegador, puede completarla (si no se agotaron los intentos)
  assert.equal((await completar('sb-token-ana', a.data.tx, a.data.binding, v.frag.get('c'))).status, 200);
});

test('completar: binding incorrecto se rechaza y tras 3 intentos la transacción se anula y se revoca', async () => {
  const { call, iniciar, lanzar, volverDeCanva, completar, sim } = preparar();
  const s = await iniciar(); const nav = {};
  const v = await volverDeCanva((await lanzar(s.data.launch_url, nav)).location, nav);
  for (let i = 0; i < 3; i++) assert.equal((await completar('sb-token-ana', s.data.tx, 'binding-falso', v.frag.get('c'))).status, 403);
  assert.equal((await completar('sb-token-ana', s.data.tx, s.data.binding, v.frag.get('c'))).status, 403, 'anulada');
  assert.equal((await call('/canva/status')).data.connected, false);
  assert.equal(sim.revocados.length, 1);
});

test('Durable Object: callbacks y lanzamientos simultáneos se consumen una sola vez', async () => {
  const { call, iniciar, lanzar, sim } = preparar();
  const s = await iniciar();
  const lanz = await Promise.all([1, 2, 3, 4, 5].map(() => lanzar(s.data.launch_url, {})));
  assert.equal(lanz.filter((x) => x.status === 302).length, 1, 'un solo lanzamiento válido');
  const nav = { cookie: lanz.find((x) => x.status === 302).setCookie.split(';')[0] };
  const cb = new URL(sim.autorizar(lanz.find((x) => x.status === 302).location));
  const resp = await Promise.all([1, 2, 3, 4, 5].map(() => call(cb.pathname + cb.search, { token: null, origin: null, headers: { Cookie: nav.cookie } })));
  assert.equal(resp.filter((x) => x.status === 302).length, 1, 'un solo callback procesado');
  assert.equal(sim.llamadas.filter((x) => x.url.endsWith('/oauth/token')).length, 1, 'un solo canje del código');
});

test('transacción abandonada: al expirar se borran y revocan los tokens pendientes', async () => {
  const { call, iniciar, lanzar, volverDeCanva, sim, env } = preparar();
  const s = await iniciar(); const nav = {};
  await volverDeCanva((await lanzar(s.data.launch_url, nav)).location, nav);
  await env.OAUTH_TX.dispararAlarmas();
  assert.equal(sim.revocados.length, 1);
  assert.equal([...env.OAUTH_TX._inst.values()].every((x) => x.mem.size === 0), true);
  assert.equal((await call('/canva/status')).data.connected, false);
});

test('configuración: sin Durable Object o CANVA_RETURN_URL válida el Worker no atiende', async () => {
  for (const extra of [{ OAUTH_TX: undefined }, { CANVA_RETURN_URL: '' }, { CANVA_RETURN_URL: 'https://otro.example/canva-retorno.html' }]) {
    const { call } = preparar(extra);
    const h = await call('/health', { token: null });
    assert.equal(h.data.ok, false, JSON.stringify(extra));
    assert.equal((await call('/canva/status')).status, 503);
  }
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
  const scope = new URL(s.authUrl).searchParams.get('scope');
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

// ── Diagnóstico del callback OAuth (SIMULADO) ─────────────────────────────
// Verifica el código «etapa.codigo.http» que recibe el portal y la línea [canva-oauth] del registro,
// y que ninguno de los dos contenga datos sensibles.
const DETALLE_PRIVADO = 'DETALLE-PRIVADO-DE-CANVA';

function capturarConsola() {
  const lineas = []; const orig = {};
  for (const k of ['log', 'info', 'warn', 'error', 'debug']) {
    orig[k] = console[k];
    console[k] = (...a) => lineas.push(a.map((x) => (typeof x === 'string' ? x : (x && x.stack) || JSON.stringify(x))).join(' '));
  }
  return { lineas, restaurar() { Object.assign(console, orig); } };
}

// Recorre start → launch → (Canva) → callback y captura la consola solo durante el callback
async function callbackDiag(ctx, { antes, cambiarCb } = {}) {
  const { call, iniciar, lanzar, sim } = ctx;
  const s = await iniciar(); const nav = {};
  const l = await lanzar(s.data.launch_url, nav);
  let cb = sim.autorizar(l.location);
  if (cambiarCb) cb = cambiarCb(cb);
  const u = new URL(cb);
  if (antes) antes(sim);
  const cons = capturarConsola();
  let r;
  try { r = await call(u.pathname + u.search, { token: null, origin: null, headers: { Cookie: nav.cookie } }); }
  finally { cons.restaurar(); }
  const loc = r.res.headers.get('Location') || '';
  return { r, status: r.status, loc, frag: new URLSearchParams(loc.split('#')[1] || ''), logs: cons.lineas,
    code: u.searchParams.get('code') || '', start: s, nav, k: new URL(s.data.launch_url).searchParams.get('k') };
}

function registros(out) {
  return out.logs.map((t) => {
    const m = /^\[canva-oauth\] (\{.*\})$/.exec(t);
    assert.ok(m, 'solo se permiten líneas [canva-oauth] estructuradas; se encontró: ' + t.slice(0, 120));
    const o = JSON.parse(m[1]);
    assert.deepEqual(Object.keys(o).sort(), ['codigo', 'etapa', 'http', 'tipo'], 'solo etapa, tipo, http y código');
    return o;
  });
}

function sinFugas(ctx, out, extra = []) {
  const { sim } = ctx;
  const sensibles = [out.code, SIM.clientSecret, out.start.data.binding, out.start.data.tx, out.k,
    (out.nav.cookie || '').split('=')[1], DETALLE_PRIVADO,
    ...sim.accesos.keys(), ...sim.refresh.keys(), ...extra].filter((x) => x && String(x).length >= 4);
  const d = out.frag.get('d') || '';
  const texto = out.logs.join('\n');
  for (const x of sensibles) {
    assert.ok(!texto.includes(x), 'el registro no debe contener datos sensibles');
    assert.ok(!d.includes(x), 'el código de diagnóstico no debe contener datos sensibles');
  }
  // El fragmento hacia canva-retorno.html solo lleva tx, ok, error y d (sin código de finalización si falló)
  if (out.frag.get('ok') === '0') assert.deepEqual([...out.frag.keys()].sort(), ['d', 'error', 'ok', 'tx']);
  // El verificador PKCE (128 caracteres) nunca aparece
  assert.ok(!/[A-Za-z0-9_-]{96,}/.test(texto + d), 'sin cadenas con forma de verificador PKCE o token');
}

async function sigueDesconectado(ctx, out) {
  assert.equal((await ctx.call('/canva/status')).data.connected, false);
  // La transacción quedó anulada: repetir el callback no vuelve a canjear
  const rep = await ctx.call('/oauth/callback?code=otro&state=' + out.start.data.tx, { token: null, origin: null, headers: { Cookie: out.nav.cookie } });
  assert.equal(rep.status, 400);
}

test('diagnóstico: invalid_client (Client Secret incorrecto) → canje.invalid_client.401', async () => {
  const ctx = preparar({ CANVA_CLIENT_SECRET: 'secreto-equivocado-NO-REAL' });
  const out = await callbackDiag(ctx);
  assert.equal(out.status, 302);
  assert.equal(out.frag.get('ok'), '0');
  assert.equal(out.frag.get('error'), 'canje');
  assert.equal(out.frag.get('d'), 'canje.invalid_client.401');
  assert.deepEqual(registros(out), [{ etapa: 'canje', tipo: 'credenciales', http: 401, codigo: 'invalid_client' }]);
  sinFugas(ctx, out, ['secreto-equivocado-NO-REAL']);
  await sigueDesconectado(ctx, out);
});

test('diagnóstico: invalid_grant (código inválido o vencido) → canje.invalid_grant.400', async () => {
  const ctx = preparar();
  const out = await callbackDiag(ctx, { cambiarCb: (cb) => { const u = new URL(cb); u.searchParams.set('code', 'codigo-vencido-0123456789'); return u.toString(); } });
  assert.equal(out.frag.get('d'), 'canje.invalid_grant.400');
  assert.deepEqual(registros(out), [{ etapa: 'canje', tipo: 'concesion', http: 400, codigo: 'invalid_grant' }]);
  sinFugas(ctx, out, ['codigo-vencido-0123456789']);
  await sigueDesconectado(ctx, out);
});

test('diagnóstico: invalid_scope → canje.invalid_scope.400 sin registrar el mensaje de Canva', async () => {
  const ctx = preparar();
  const out = await callbackDiag(ctx, { antes: (sim) => { sim.fallaCanje = { status: 400, body: { code: 'invalid_scope', message: DETALLE_PRIVADO } }; } });
  assert.equal(out.frag.get('d'), 'canje.invalid_scope.400');
  assert.deepEqual(registros(out), [{ etapa: 'canje', tipo: 'alcance', http: 400, codigo: 'invalid_scope' }]);
  sinFugas(ctx, out);
  await sigueDesconectado(ctx, out);
});

test('diagnóstico: unauthorized_client (formato error/error_description) → canje.unauthorized_client.400', async () => {
  const ctx = preparar();
  const out = await callbackDiag(ctx, { antes: (sim) => { sim.fallaCanje = { status: 400, body: { error: 'unauthorized_client', error_description: DETALLE_PRIVADO } }; } });
  assert.equal(out.frag.get('d'), 'canje.unauthorized_client.400');
  assert.deepEqual(registros(out), [{ etapa: 'canje', tipo: 'credenciales', http: 400, codigo: 'unauthorized_client' }]);
  sinFugas(ctx, out);
});

test('diagnóstico: error de servidor de Canva (5xx, con o sin JSON) → tipo servidor', async () => {
  const ctx = preparar();
  const a = await callbackDiag(ctx, { antes: (sim) => { sim.fallaCanje = { status: 503, body: '<html>' + DETALLE_PRIVADO + '</html>' }; } });
  assert.equal(a.frag.get('d'), 'canje.sin_codigo.503');
  assert.deepEqual(registros(a), [{ etapa: 'canje', tipo: 'servidor', http: 503, codigo: 'sin_codigo' }]);
  sinFugas(ctx, a);
  const b = await callbackDiag(ctx, { antes: (sim) => { sim.fallaCanje = { status: 500, body: { error: 'server_error', error_description: DETALLE_PRIVADO } }; } });
  assert.equal(b.frag.get('d'), 'canje.server_error.500');
  assert.deepEqual(registros(b), [{ etapa: 'canje', tipo: 'servidor', http: 500, codigo: 'server_error' }]);
  sinFugas(ctx, b);
});

test('diagnóstico: error de red al contactar a Canva → canje.red.0 sin registrar el error original', async () => {
  const ctx = preparar();
  const out = await callbackDiag(ctx, { antes: (sim) => { sim.fallaCanje = 'red'; } });
  assert.equal(out.status, 302);
  assert.equal(out.frag.get('error'), 'canje');
  assert.equal(out.frag.get('d'), 'canje.red.0');
  assert.deepEqual(registros(out), [{ etapa: 'canje', tipo: 'red', http: 0, codigo: 'red' }]);
  assert.ok(!out.logs.join('\n').includes('simulación de red caída'), 'no se registra el mensaje del error de red');
  sinFugas(ctx, out);
  await sigueDesconectado(ctx, out);
});

test('diagnóstico: access_denied en Canva → cancelado, autorizacion.access_denied.0 y sin canje', async () => {
  const ctx = preparar();
  const out = await callbackDiag(ctx, { cambiarCb: (cb) => { const u = new URL(cb); u.searchParams.delete('code'); u.searchParams.set('error', 'access_denied'); return u.toString(); } });
  assert.equal(out.frag.get('error'), 'cancelado');
  assert.equal(out.frag.get('d'), 'autorizacion.access_denied.0');
  assert.deepEqual(registros(out), [{ etapa: 'autorizacion', tipo: 'rechazo_canva', http: 0, codigo: 'access_denied' }]);
  assert.ok(!ctx.sim.llamadas.some((x) => x.url.endsWith('/oauth/token')), 'no se intentó el canje');
  sinFugas(ctx, out);
  await sigueDesconectado(ctx, out);
});

test('diagnóstico: códigos manipulados o desconocidos se normalizan (sin inyectar texto)', async () => {
  const ctx = preparar();
  // error= en la URL de retorno: solo la lista cerrada de errores de autorización
  const a = await callbackDiag(ctx, { cambiarCb: (cb) => { const u = new URL(cb); u.searchParams.delete('code'); u.searchParams.set('error', 'llame_al_555_' + DETALLE_PRIVADO); return u.toString(); } });
  assert.equal(a.frag.get('error'), 'canva');
  assert.equal(a.frag.get('d'), 'autorizacion.no_reconocido.0');
  sinFugas(ctx, a);
  // Respuesta de Canva con un código que no tiene forma de identificador
  const b = await callbackDiag(ctx, { antes: (sim) => { sim.fallaCanje = { status: 400, body: { error: '<img src=x onerror=alert(1)>' } }; } });
  assert.equal(b.frag.get('d'), 'canje.no_reconocido.400');
  assert.deepEqual(registros(b), [{ etapa: 'canje', tipo: 'solicitud', http: 400, codigo: 'no_reconocido' }]);
  // Respuesta 200 sin access_token
  const c = await callbackDiag(ctx, { antes: (sim) => { sim.fallaCanje = { status: 200, body: { token_type: 'Bearer' } }; } });
  assert.equal(c.frag.get('d'), 'canje.respuesta_sin_token.200');
  assert.deepEqual(registros(c), [{ etapa: 'canje', tipo: 'respuesta', http: 200, codigo: 'respuesta_sin_token' }]);
});

test('diagnóstico: fallo de la transacción después del canje → error estado, transaccion.*', async () => {
  const ctx = preparar();
  const ns = ctx.env.OAUTH_TX; const getOrig = ns.get.bind(ns);
  let modo = 'excepcion';
  ns.get = (id) => {
    const stub = getOrig(id);
    return { fetch: async (u, init) => {
      if (JSON.parse(init.body).op === 'autorizada') {
        if (modo === 'excepcion') throw new Error('Durable Object no disponible ' + DETALLE_PRIVADO);
        return new Response(JSON.stringify({ ok: false, motivo: 'fase' }), { headers: { 'Content-Type': 'application/json' } });
      }
      return stub.fetch(u, init);
    } };
  };
  const a = await callbackDiag(ctx);
  assert.equal(a.frag.get('error'), 'estado');
  assert.equal(a.frag.get('d'), 'transaccion.error_interno.0');
  assert.deepEqual(registros(a), [{ etapa: 'canje', tipo: 'ok', http: 200, codigo: 'ok' },
    { etapa: 'transaccion', tipo: 'fallo_transaccion', http: 0, codigo: 'error_interno' }]);
  sinFugas(ctx, a);
  modo = 'fase';
  const b = await callbackDiag(ctx);
  assert.equal(b.frag.get('d'), 'transaccion.fase.0');
  assert.equal((await ctx.call('/canva/status')).data.connected, false);
  sinFugas(ctx, b);
});

test('diagnóstico: callback sin transacción válida registra el motivo y no regresa al portal', async () => {
  const ctx = preparar();
  const s = await ctx.iniciar(); const nav = {};
  await ctx.lanzar(s.data.launch_url, nav);
  const cons = capturarConsola();
  let r1, r2;
  try {
    r1 = await ctx.call('/oauth/callback?code=codigo-de-otro-navegador-123&state=' + s.data.tx, { token: null, origin: null });
    r2 = await ctx.call('/oauth/callback?code=x&state=inventado', { token: null, origin: null, headers: { Cookie: nav.cookie } });
  } finally { cons.restaurar(); }
  assert.equal(r1.status, 400); assert.equal(r2.status, 400);
  assert.equal(r1.res.headers.get('Location'), null);
  const o = registros({ logs: cons.lineas });
  assert.deepEqual(o, [{ etapa: 'transaccion', tipo: 'rechazo_transaccion', http: 0, codigo: 'sin_cookie' },
    { etapa: 'transaccion', tipo: 'rechazo_transaccion', http: 0, codigo: 'tx_invalida' }]);
  assert.ok(!cons.lineas.join('\n').includes('codigo-de-otro-navegador-123'));
});

test('diagnóstico: autorización exitosa registra solo canje ok y no expone tokens', async () => {
  const ctx = preparar();
  const out = await callbackDiag(ctx);
  assert.equal(out.frag.get('ok'), '1');
  assert.equal(out.frag.get('d'), null, 'sin código de diagnóstico en el éxito');
  assert.deepEqual(registros(out), [{ etapa: 'canje', tipo: 'ok', http: 200, codigo: 'ok' }]);
  sinFugas(ctx, out, [out.frag.get('c')]);
  const c = await ctx.completar('sb-token-ana', out.start.data.tx, out.start.data.binding, out.frag.get('c'));
  assert.equal(c.status, 200);
});

test('diagnóstico: normalización y clasificación de códigos', () => {
  assert.equal(normalizarCodigoOAuth('Invalid_Client'), 'invalid_client');
  assert.equal(normalizarCodigoOAuth(''), 'sin_codigo');
  assert.equal(normalizarCodigoOAuth(undefined), 'sin_codigo');
  assert.equal(normalizarCodigoOAuth('a'.repeat(41)), 'no_reconocido');
  assert.equal(normalizarCodigoOAuth('code=abc'), 'no_reconocido');
  assert.equal(tipoErrorCanje(401, 'invalid_client'), 'credenciales');
  assert.equal(tipoErrorCanje(400, 'unauthorized_client'), 'credenciales');
  assert.equal(tipoErrorCanje(400, 'invalid_grant'), 'concesion');
  assert.equal(tipoErrorCanje(400, 'invalid_scope'), 'alcance');
  assert.equal(tipoErrorCanje(502, 'sin_codigo'), 'servidor');
  assert.equal(tipoErrorCanje(429, 'too_many_requests'), 'limite');
  assert.equal(tipoErrorCanje(0, 'red'), 'red');
  assert.equal(tipoErrorCanje(400, 'invalid_request'), 'solicitud');
});
