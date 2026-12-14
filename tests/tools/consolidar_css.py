"""Herramienta de una sola vez (PR #29): integra las capas de anulación («Dark theme overrides», «VISUAL FIXES»,
«COMPACT DASHBOARD LAYOUT», reglas repetidas) en la regla base del mismo selector y elimina la regla duplicada.
Modo --sin-important: además quita !important de las declaraciones integradas (se valida con snapshot_estilos.py).
Uso: python3 tests/tools/consolidar_css.py index.html [--sin-important] [--excepto sel1|sel2]"""
import re, sys

PATH = sys.argv[1]
SIN_IMP = '--sin-important' in sys.argv
EXCEPTO = set()
if '--excepto' in sys.argv:
    EXCEPTO = set(x.strip() for x in sys.argv[sys.argv.index('--excepto') + 1].split('|'))
s = open(PATH, encoding='utf-8').read()
a = s.index('<style>\n', s.index('pu-tema')) + len('<style>\n')
b = s.index('</style>', a)
css = s[a:b]
ZONA = css.index('/* ── Dark theme overrides for app modules')
FIN = css.index('/* Single-chart card layout */')


def items(txt, off=0):
    """Reglas de primer nivel: (ini, fin, selector_normalizado, cuerpo, ini_cuerpo) ; ignora @media/@keyframes."""
    out = []; i = 0
    while True:
        j = txt.find('{', i)
        if j < 0: break
        pre = txt[i:j]
        # quitar comentarios del selector
        selc = re.sub(r'/\*.*?\*/', '', pre, flags=re.S).strip()
        if selc.startswith('@'):
            depth = 1; k = j + 1
            while depth:
                depth += {'{': 1, '}': -1}.get(txt[k], 0); k += 1
            i = k; continue
        k = txt.index('}', j)
        # inicio real de la regla (después del último comentario)
        cm = pre.rfind('*/'); ini = i + (cm + 2 if cm >= 0 else 0)
        out.append([ini + off, k + 1 + off, re.sub(r'\s+', ' ', selc), txt[j + 1:k]])
        i = k + 1
    return out


def decls(body):
    res = []
    for d in re.split(r';(?![^(]*\))', body):
        if ':' not in d or not d.strip(): continue
        p, v = d.split(':', 1); p = p.strip().lower()
        if p.startswith('/*'): p = re.sub(r'/\*.*?\*/', '', p).strip()
        imp = '!important' in v; v = re.sub(r'\s*!important', '', v).strip()
        res.append([p, v, imp])
    return res


R = items(css)
base = {}
for r in R:
    if r[0] < ZONA: base.setdefault(r[2], []).append(r)
mods = {}    # id(regla base) -> lista de declaraciones finales
borrar = []
fusion = 0
for r in R:
    if not (ZONA <= r[0] < FIN): continue
    sel = r[2]
    if sel in EXCEPTO: continue
    if sel in base:
        tgt = base[sel][-1]
        cur = mods.get(id(tgt)) or decls(tgt[3])
        for p, v, imp in decls(r[3]):
            for d in cur:
                if d[0] == p: d[1] = v; d[2] = imp and not SIN_IMP; break
            else:
                cur.append([p, v, imp and not SIN_IMP])
        mods[id(tgt)] = cur; borrar.append(r); fusion += 1
    else:
        # primera aparición dentro de la zona: pasa a ser la base de las siguientes repeticiones
        base[sel] = [r]
        if SIN_IMP:
            mods[id(r)] = [[p, v, False] for p, v, imp in decls(r[3])]

todos = {id(r): r for r in R}
cambios = []
for rid, ds in mods.items():
    r = todos[rid]
    body = '\n    ' + ';\n    '.join(f'{p}: {v}' + (' !important' if imp else '') for p, v, imp in ds) + ';\n  '
    j = css.index('{', r[0])
    cambios.append((j + 1, r[1] - 1, body))
for r in borrar:
    cambios.append((r[0], r[1], ''))
for ini, fin, txt in sorted(cambios, key=lambda x: -x[0]):
    css = css[:ini] + txt + css[fin:]
css = re.sub(r'\n(\s*\n){2,}', '\n\n', css)
s = s[:a] + css + s[b:]
open(PATH, 'w', encoding='utf-8').write(s)
print('reglas integradas', fusion, '· reglas base modificadas', len(mods), '· !important restantes', s.count('!important'))
