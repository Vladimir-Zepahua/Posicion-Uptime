// Servidor de pruebas SIMULADO: ejecuta el Worker real (src/index.js) en Node y
// sustituye Canva y Supabase por el simulador. Lo usan las pruebas de navegador
// (tests/canva_test.py). NO contacta servicios reales.
//
//   node canva-worker/test/servidor_simulado.mjs <puertoPortal> <puertoWorker> <ruta index.html>
//
// Portal: http://127.0.0.1:<puertoPortal>/  (sirve index.html con CANVA_WORKER_URL apuntando al Worker)
// Worker: http://127.0.0.1:<puertoWorker>/
// Control: GET /__sim/estado · POST /__sim/control {accion}
import http from 'node:http';
import { readFileSync } from 'node:fs';
import worker from '../src/index.js';
import { crearSimulador, envSimulado, kvMemoria } from './simulador.mjs';

const [pPortal, pWorker, html] = process.argv.slice(2);
const RETORNO = new URL('../../canva-retorno.html', import.meta.url);
const PORTAL = 'http://127.0.0.1:' + pPortal;
const WORKER = 'http://127.0.0.1:' + pWorker;

let sim, kv, env;
function reiniciar(extra = {}) {
  const SA = { id: '00000000-0000-0000-0000-000000000001', email: 'vladimirzepahua@tecnomotum.com' };
  const B = { id: '00000000-0000-0000-0000-0000000000b2', email: 'beto.user@tecnomotum.com' };   // segundo usuario (escenario de dos usuarios)
  sim = crearSimulador({
    usuarios: { mock: Object.assign({ app_metadata: { provider: 'google' } }, SA), 'mock-b': Object.assign({ app_metadata: { provider: 'google' } }, B) },
    perfiles: [{ auth_user_id: SA.id, email: SA.email, role: 'superadmin', is_active: true },
               { auth_user_id: B.id, email: B.email, role: 'user', is_active: true }],
  });
  kv = kvMemoria();
  env = envSimulado(kv, Object.assign({ CANVA_REDIRECT_URI: WORKER + '/oauth/callback', CANVA_RETURN_URL: PORTAL + '/canva-retorno.html', ALLOWED_ORIGINS: PORTAL, SUPERADMIN_EMAIL: 'vladimirzepahua@tecnomotum.com' }, extra));
  globalThis.fetch = sim.fetch; // el Worker solo "ve" el simulador
}
reiniciar();

function leer(req) {
  return new Promise((res) => { const ch = []; req.on('data', (c) => ch.push(c)); req.on('end', () => res(Buffer.concat(ch))); });
}

http.createServer((req, res) => {
  if (req.url === '/' || req.url.startsWith('/index.html')) {
    let s = readFileSync(html, 'utf8');
    // Sustituye la URL configurada (sea cual sea) por la del Worker simulado: las pruebas nunca llaman al Worker real
    const antes = s;
    s = s.replace(/var CANVA_WORKER_URL = '[^']*';/, "var CANVA_WORKER_URL = '" + WORKER + "';");
    if (s === antes) throw new Error('No se encontró CANVA_WORKER_URL en index.html');
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return res.end(s);
  }
  if (req.url.startsWith('/canva-retorno.html')) {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return res.end(readFileSync(RETORNO));
  }
  res.writeHead(404); res.end();
}).listen(+pPortal, '127.0.0.1');

http.createServer(async (req, res) => {
  const url = new URL(req.url, WORKER);
  if (url.pathname === '/__sim/autorizar') {
    try { res.writeHead(302, { Location: sim.autorizar(url.searchParams.get('u')) }); }
    catch (e) { res.writeHead(400); res.end(String(e.message)); return; }
    return res.end();
  }
  if (url.pathname === '/__sim/denegar') {   // el usuario pulsa «Cancelar» en la pantalla de permisos de Canva
    const q = new URL(url.searchParams.get('u')).searchParams;
    const r = new URL(q.get('redirect_uri')); r.searchParams.set('error', 'access_denied'); r.searchParams.set('state', q.get('state'));
    res.writeHead(302, { Location: r.toString() }); return res.end();
  }
  if (url.pathname === '/__sim/espera') {   // "Canva" mientras el usuario aún no autoriza
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return res.end('<!doctype html><title>Canva (simulado)</title><p>Esperando al usuario…</p>');
  }
  if (url.pathname === '/__sim/estado') {
    const cuerpo = {
      disenos: sim.disenos.map((d) => d.body),
      autofills: [...sim.autofills.values()].map((a) => a.body),
      subidas: [...sim.jobs.values()].map((j) => ({ name: j.name, bytes: j.bytes })),
      llamadas: sim.llamadas.map((l) => l.method + ' ' + l.url),
      refrescos: sim.llamadas.filter((l) => l.url.endsWith('/oauth/token')).length,
      canjes: sim.llamadas.filter((l) => l.url.endsWith('/oauth/token')).length,
      revocados: sim.revocados.length,
      kv: [...kv._m.values()].map((v) => v.val),
    };
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify(cuerpo));
  }
  if (url.pathname === '/__sim/control') {
    const b = JSON.parse((await leer(req)).toString() || '{}');
    if (b.accion === 'reiniciar') reiniciar(b.env || {});
    if (b.accion === 'expirar') sim.expirarAccesos();
    if (b.accion === 'alarmas') await env.OAUTH_TX.dispararAlarmas();
    if (b.accion === 'fallaSubida') sim.fallaSubida = !!b.valor;
    if (b.accion === 'fallaCanje') sim.fallaCanje = b.valor || null;
    if (b.accion === 'autofillPermitido') sim.autofillPermitido = !!b.valor;
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end('{"ok":true}');
  }
  const body = ['GET', 'HEAD', 'OPTIONS'].includes(req.method) ? undefined : await leer(req);
  const headers = new Headers();
  Object.entries(req.headers).forEach(([k, v]) => headers.set(k, Array.isArray(v) ? v.join(', ') : v));
  const r = await worker.fetch(new Request(WORKER + req.url, { method: req.method, headers, body }), env);
  const h = {}; r.headers.forEach((v, k) => { h[k] = v; });
  res.writeHead(r.status, h);
  res.end(Buffer.from(await r.arrayBuffer()));
}).listen(+pWorker, '127.0.0.1', () => console.log('LISTO ' + PORTAL + ' ' + WORKER));
