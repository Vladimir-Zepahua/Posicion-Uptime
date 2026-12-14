"""Herramienta de una sola vez (PR #29): sustituye colores fijos del <style> principal por tokens de tema.
Excluye las reglas de los fondos institucionales y las pantallas de inicio (se rediseñan a mano).
Uso: python3 tests/tools/tokenizar_css.py index.html  → reescribe el archivo e imprime un resumen."""
import re, sys, colorsys, collections

PATH = sys.argv[1]
s = open(PATH, encoding='utf-8').read()
a = s.index('<style>\n', s.index('pu-tema')) + len('<style>\n')
b = s.index('</style>', a)
css = s[a:b]

PROTEGIDOS = re.compile(r'^\s*(?:body|body::before|\.home-|\.auth-|\.cx-avatar|\.cx-logo|:root|html\.theme-switching|\.theme-toggle|@)')
COLOR = re.compile(r'#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*(?:,\s*[\d.]+\s*)?\)|\bwhite\b')


def parse(c):
    c = c.strip().lower()
    if c == 'white': return 255, 255, 255, 1.0
    if c.startswith('#'):
        h = c[1:]
        if len(h) == 3: h = ''.join(x * 2 for x in h)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0
    n = [float(x) for x in re.findall(r'[\d.]+', c)]
    return int(n[0]), int(n[1]), int(n[2]), (n[3] if len(n) > 3 else 1.0)


def familia(r, g, b):
    h, l, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255); h *= 360
    if min(r, g, b) >= 235: return 'white'
    if max(r, g, b) <= 20: return 'black'
    if sat < 0.14:
        return 'pale' if l > 0.85 else ('navy' if l < 0.2 else 'grey')
    if l > 0.86:
        if 80 <= h < 175: return 'pale-ok'
        if h >= 335 or h < 20: return 'pale-err'
        if 20 <= h < 60: return 'pale-warn'
        return 'pale'
    if 175 <= h < 245:
        if l < 0.24: return 'navy'
        return 'lblue' if l > 0.6 else 'sblue'
    if 80 <= h < 175: return 'ok'
    if h >= 335 or h < 20: return 'err'
    if 20 <= h < 70: return 'warn'
    if 245 <= h < 300: return 'purple'
    return 'other'


cont = collections.Counter()


def regla(sel, body):
    if PROTEGIDOS.match(sel): return body
    decls = body.split(';')
    fondo_fuerte = re.search(r'background[^;:]*:[^;]*(#1a7fff|#0055cc|#005bbb|#0046a0|#00338d|#1a6fcc|#0b3f99|#003388|#0066ee|#2a8fff|var\(--acc\)|var\(--blue-)', body, re.I)
    fondo_sem = re.search(r'background[^;:]*:\s*(#e03e52|#c0283c|#16a06a|#16a064|#2fbf80)', body, re.I)
    es_th = bool(re.search(r'(^|[\s,>])th\b|thead', sel))
    hover = ':hover' in sel or '.over' in sel
    out = []
    for d in decls:
        if ':' not in d or not COLOR.search(d):
            out.append(d); continue
        prop, val = d.split(':', 1); p = prop.strip().lower()
        if p.startswith('--') or p in ('box-shadow', 'text-shadow', 'filter', 'fill', 'stroke'):
            if p == 'box-shadow' and re.sub(r'\s', '', val.replace('!important', '')) == '04px24pxrgba(0,0,0,.3)':
                out.append(prop + ':' + val.replace(val.replace('!important', '').strip(), 'var(--shadow)')); cont['shadow'] += 1
            else: out.append(d)
            continue

        def sub(m):
            c = m.group(0); r, g, bb, al = parse(c); f = familia(r, g, bb); t = None
            if p == 'color' or p.endswith('-color') and p.startswith(('-webkit-text', 'caret', 'outline', 'text-decoration')):
                if p != 'color' and not p.startswith('caret'): return c
                if f == 'white':
                    t = 'var(--on-acc)' if (fondo_fuerte or fondo_sem) else ('var(--th-txt)' if es_th else ('var(--txt)' if al >= .85 else ('var(--txt2)' if al >= .62 else 'var(--mut)')))
                elif f in ('pale', 'pale-ok', 'pale-err', 'pale-warn'): t = 'var(--txt)'
                elif f in ('navy', 'black'): t = 'var(--on-acc)' if fondo_fuerte else 'var(--txt)'
                elif f in ('sblue', 'lblue'): t = 'var(--th-txt)' if es_th and fondo_fuerte else 'var(--acc3)'
                elif f == 'grey': t = 'var(--mut)'
                elif f == 'ok': t = 'var(--ok)'
                elif f == 'err': t = 'var(--err)'
                elif f == 'warn': t = 'var(--warn)'
            elif p.startswith('background'):
                if f == 'white':
                    t = 'var(--sur)' if al >= .85 else ('var(--fill2)' if al > .06 else 'var(--fill)')
                elif f == 'pale': t = 'var(--sur3)' if hover else 'var(--sur2)'
                elif f == 'pale-ok': t = 'var(--ok-bg)'
                elif f == 'pale-err': t = 'var(--err-bg)'
                elif f == 'pale-warn': t = 'var(--warn-bg)'
                elif f in ('navy', 'black'):
                    if re.search(r'-bg\b|loader|overlay|modal-bg', sel) and al >= .5: t = 'var(--overlay)'
                    elif f == 'black': t = 'var(--fill2)'
                    else: t = 'var(--sur2)' if (r + g + bb) < 60 and al >= .85 else 'var(--sur)'
                elif f == 'sblue':
                    if es_th: t = 'var(--th-bg)'
                    elif al >= .85: t = 'var(--acc-h)' if hover else 'var(--acc)'
                    elif al >= .3: t = 'var(--acc-soft)'
                elif f == 'lblue':
                    if al >= .85: t = 'var(--acc)'
                    elif al >= .3: t = 'var(--acc-soft)'
            elif p.startswith('border') or p.startswith('outline'):
                if f == 'white': t = 'var(--line)' if al < .15 else 'var(--brd2)'
                elif f == 'pale': t = 'var(--line)' if (r + g + bb) / 3 > 236 else 'var(--brd)'
                elif f in ('sblue', 'lblue', 'navy'):
                    if al >= .95 and f != 'navy': t = 'var(--acc)'
                    else: t = 'var(--brd)' if al < .3 else 'var(--brd2)'
            if t: cont[f'{p.split("-")[0]}:{f}'] += 1; return t
            return c
        out.append(prop + ':' + COLOR.sub(sub, val))
    return ';'.join(out)


def walk(txt):
    # Recorre reglas respetando bloques @media/@keyframes (un nivel de anidación).
    res = []; i = 0
    while i < len(txt):
        j = txt.find('{', i)
        if j < 0: res.append(txt[i:]); break
        sel = txt[i:j]
        selc = re.sub(r'/\*.*?\*/', '', sel, flags=re.S).strip()
        if selc.startswith('@media') or selc.startswith('@supports'):
            depth = 1; k = j + 1
            while depth:
                if txt[k] == '{': depth += 1
                elif txt[k] == '}': depth -= 1
                k += 1
            res.append(sel + '{' + walk(txt[j + 1:k - 1]) + '}'); i = k; continue
        if selc.startswith('@keyframes'):
            depth = 1; k = j + 1
            while depth:
                if txt[k] == '{': depth += 1
                elif txt[k] == '}': depth -= 1
                k += 1
            res.append(txt[i:k]); i = k; continue
        k = txt.index('}', j)
        res.append(sel + '{' + regla(selc, txt[j + 1:k]) + '}'); i = k + 1
    return ''.join(res)


nuevo = walk(css)
s = s[:a] + nuevo + s[b:]
open(PATH, 'w', encoding='utf-8').write(s)
for k, v in sorted(cont.items(), key=lambda x: -x[1]): print(f'{v:4d} {k}')
print('total', sum(cont.values()))
