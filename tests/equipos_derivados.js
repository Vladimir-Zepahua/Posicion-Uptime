// Identificación de Equipos e IMEI: datos derivados y oráculo de resultados con el código de index.html.
// Carga desde index.html el núcleo del módulo (EQ, eqCoreFactory, eqSortKeyOf, eqSortedOrder) y:
//   derive <datos.json> <salida_dir>   → tecnico.ndjson y unidades.ndjson (datos derivados, como los envía
//                                         el navegador del Administrador) y resumen.json
//   oracle <datos.json> <consultas.json> → resultados esperados (lista completa de pares por consulta)
// datos.json: {"tech":[{serie,imei,...}], "units":[{economico,cliente,...}]}
// consultas.json: [{"q":"texto ya en minúsculas","orden":"u.cliente","dir":1}]
// Uso: node tests/equipos_derivados.js derive|oracle ... [ruta_index.html]
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm');

function loadCore(htmlPath){
  const html = fs.readFileSync(htmlPath || path.join(__dirname, '..', 'index.html'), 'utf8');
  const pick = (start, end) => { const i = html.indexOf(start); const j = html.indexOf(end, i); if (i < 0 || j < 0) throw new Error('No se encontró ' + start); return html.slice(i, j); };
  const src = [
    pick('var EQ = {', '\nvar _eqMeta'),
    pick('var EQ_CORE_CFG = {', '\nfunction eqCoreFactory'),
    pick('function eqCoreFactory(CFG){', '\nvar EQC = '),
    pick('function eqSortKeyOf(v){', '\nfunction imeiFilter'),
    pick('function eqSortedOrder(){', '\nfunction eqSortButton'),
    'var EQC = eqCoreFactory(EQ_CORE_CFG); var _eqData = null, _eqSortKey = "u.cliente", _eqSortDir = 1, _eqOrderCache = {};'
  ].join('\n');
  const ctx = { console, Map, Set, Int32Array, Uint8Array, Array, String, Object, Math, JSON };
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  return ctx;
}

function relateAll(ctx, tech, units){
  const C = ctx.EQC;
  return C.relate(C.keysOf('tecnico', tech), C.keysOf('unidades', units), tech.length, units.length);
}

// Igual que eqApplyFilter: orden por campo y filtro por texto en el registro del equipo o de la unidad.
function view(ctx, tech, units, rel, q, orden, dir){
  const tf = ctx.EQ.files.tecnico.fields, uf = ctx.EQ.files.unidades.fields;
  ctx._eqData = { tech, units, pairT: rel.pairT, pairU: rel.pairU };
  ctx._eqSortKey = orden; ctx._eqSortDir = dir; ctx._eqOrderCache = {};
  const order = ctx.eqSortedOrder();
  const txt = (r, f) => f.map(x => r[x.k]).join('\u0001').toLowerCase();
  let tm = null, um = null;
  if (q) { tm = tech.map(r => txt(r, tf).indexOf(q) >= 0); um = units.map(r => txt(r, uf).indexOf(q) >= 0); }
  const out = [];
  for (let i = 0; i < order.length; i++) {
    const k = order[i], t = rel.pairT[k], u = rel.pairU[k];
    if (!q || (t >= 0 && tm[t]) || (u >= 0 && um[u])) out.push([t >= 0 ? t + 1 : null, u >= 0 ? u + 1 : null]);
  }
  return out;
}

if (require.main === module) {
  const [mode, a, b, html] = process.argv.slice(2);
  const ctx = loadCore(html);
  const data = JSON.parse(fs.readFileSync(a, 'utf8'));
  const norm = (rows, kind) => rows.map(r => { const o = {}; ctx.EQ.files[kind].fields.forEach(f => { o[f.k] = r[f.k] == null ? '' : String(r[f.k]); }); return o; });
  const tech = norm(data.tech, 'tecnico'), units = norm(data.units, 'unidades');
  const rel = relateAll(ctx, tech, units);
  if (mode === 'derive') {
    const d = ctx.EQC.derive(tech, units, rel.pairT, rel.pairU);
    fs.mkdirSync(b, { recursive: true });
    fs.writeFileSync(path.join(b, 'tecnico.ndjson'), d.tecnico.map(x => JSON.stringify(x)).join('\n') + '\n');
    fs.writeFileSync(path.join(b, 'unidades.ndjson'), d.unidades.map(x => JSON.stringify(x)).join('\n') + '\n');
    fs.writeFileSync(path.join(b, 'base_tecnico.ndjson'), tech.map((x, i) => JSON.stringify(Object.assign({ n: i + 1 }, x))).join('\n') + '\n');
    fs.writeFileSync(path.join(b, 'base_unidades.ndjson'), units.map((x, i) => JSON.stringify(Object.assign({ n: i + 1 }, x))).join('\n') + '\n');
    fs.writeFileSync(path.join(b, 'resumen.json'), JSON.stringify({ tecnico: tech.length, unidades: units.length, total: d.total, stats: rel.stats }));
    console.log(JSON.stringify({ tecnico: tech.length, unidades: units.length, total: d.total }));
  } else if (mode === 'oracle') {
    const qs = JSON.parse(fs.readFileSync(b, 'utf8'));
    process.stdout.write(JSON.stringify(qs.map(c => ({ c, pares: view(ctx, tech, units, rel, c.q, c.orden, c.dir) }))));
  } else {
    console.error('Modo: derive | oracle'); process.exit(2);
  }
}
module.exports = { loadCore, relateAll, view };
