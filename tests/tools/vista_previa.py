"""Genera la vista previa funcional del PR en curso (PR #30): el mismo index.html de la rama con Supabase simulado
(datos 100 % sintéticos, sin red ni credenciales) y una banda que la identifica como vista previa.
No se publica en el repositorio de producción ni sustituye a index.html.
Uso: python3 tests/tools/vista_previa.py index.html salida/index.html"""
import json, re, sys, os

SRC, OUT = sys.argv[1], sys.argv[2]
s = open(SRC, encoding='utf-8').read()
mock = open(os.path.join(os.path.dirname(__file__), '..', 'mock_supabase.js'), encoding='utf-8').read()
SA = {'id': '00000000-0000-0000-0000-000000000001', 'email': 'vladimirzepahua@tecnomotum.com', 'app_metadata': {'provider': 'google', 'providers': ['google']}}
cfg = {'initSession': {'access_token': 'mock', 'user': SA}, 'oauthUser': SA,
       'users': {SA['id']: {'auth_user_id': SA['id'], 'email': SA['email'], 'role': 'superadmin', 'is_active': True}},
       'rnSintetico': {'n': 120}, 'acSintetico': {'n': 120}, 'equiposSintetico': {'nT': 200, 'nU': 180, 'relleno': True},
       'eqServidor': True, 'eqDerivados': True}
# 1) Supabase: se sustituye la biblioteca por la simulación local (incrustada)
linea = re.search(r"\n\s*\['supabase',[^\n]*\]\n", s).group(0)
s = s.replace(linea, '\n', 1)
s = s.replace("    ['Dexie',       'dexie@3.2.4/dist/dexie.min.js',                      'sha384-vG8R9Zn5YZHCeXt9gLNp8MnsUCqmIy7HPxhdOdLGa/30/c8uZXFrrN0iKGID/ZvC'],",
              "    ['Dexie',       'dexie@3.2.4/dist/dexie.min.js',                      'sha384-vG8R9Zn5YZHCeXt9gLNp8MnsUCqmIy7HPxhdOdLGa/30/c8uZXFrrN0iKGID/ZvC']", 1)
retorno = """<script>
// Vista previa: «Continuar con Google» simula el regreso desde Google con el usuario sintético (sin salir de la página).
(function(){var cc=window.supabase.createClient;window.supabase.createClient=function(){var c=cc.apply(this,arguments),o=c.auth.signInWithOAuth;
  c.auth.signInWithOAuth=function(a){var r=o.call(c.auth,a);setTimeout(function(){c.auth.exchangeCodeForSession('vista-previa')},700);return r};return c};})();
</script>"""
pre = ('<meta name="claude:search" content="Vista previa funcional del portal CX Posicion-Uptime del PR #30: limpieza de archivos en Uptime del Día y Uptime Mensual, barra de exportación superior y flujo de Canva '
       '(sin Worker configurado), en modo claro y oscuro con la paleta Tecnomotum. '
       'Usa datos sintéticos y un inicio de sesión simulado.">\n'
       '<script>window.__SB_MOCK__=' + json.dumps(cfg) + ';</script>\n<script>' + mock + '</script>\n' + retorno + '\n')
s = s.replace('<title>Análisis de Posicionamiento de Unidades</title>\n', '<title>Posicion-Uptime · Vista previa PR #30</title>\n' + pre, 1)
# 2) Banda de vista previa (no tapa controles; se puede ocultar)
banda = """
<div id="pvBanda" style="position:fixed;left:50%;bottom:44px;transform:translateX(-50%);z-index:5000;display:flex;align-items:center;gap:10px;
  padding:7px 8px 7px 14px;border-radius:999px;background:rgba(8,30,67,.92);color:#F2F6FB;font:600 11.5px Montserrat,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.35);max-width:calc(100vw - 24px)">
  <span>Vista previa PR #30 · datos sintéticos · sesión simulada</span>
  <button type="button" onclick="authSignOut()" style="border:1px solid rgba(166,219,255,.5);background:transparent;color:#A6DBFF;border-radius:999px;padding:4px 10px;font:700 11px Montserrat,sans-serif;cursor:pointer">Ver acceso</button>
  <button type="button" aria-label="Ocultar aviso" onclick="this.parentNode.remove()" style="border:0;background:transparent;color:#A6DBFF;font-size:15px;cursor:pointer;padding:2px 6px">×</button>
</div>
"""
s = s.replace('</body>', banda + '</body>', 1)
os.makedirs(os.path.dirname(OUT) or '.', exist_ok=True)
open(OUT, 'w', encoding='utf-8').write(s)
print('ok', len(s))
