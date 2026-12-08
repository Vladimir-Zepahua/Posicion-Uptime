"""Fondo global de la plataforma (imagen "Home_Uptime _VZL (I).png" embebida como JPEG).
Uso: python3 tests/fondo_test.py   (UT_HTML, UT_LIBS opcionales; ver README)."""
import re,sys
from harness import *
R={'PASS':0,'FAIL':0}
def chk(n,ok):
    R['PASS' if ok else 'FAIL']+=1; print(('PASS ' if ok else 'FAIL ')+n)
src=open(HTML_DEFAULT,encoding='utf-8').read()
chk('variable --app-bg-img definida una sola vez con JPEG embebido',len(re.findall(r'--app-bg-img:url\(data:image/jpeg;base64,',src))==1)
chk('sin URL externa para el fondo (no depende de Google Drive)',not re.search(r'--app-bg-img:url\((https?:|//)',src))
chk('tamaño del fondo embebido < 60 KB',len(re.search(r'--app-bg-img:url\(([^)]*)\)',src).group(1))<60*1024*4/3)
with sync_playwright() as p:
    for auth,tag in [('default','sesión SuperAdministrador'),(auth_mock(session_user=None),'sin sesión')]:
        b,pg,errs=new_page(p,HTML_DEFAULT,auth=auth)
        r=pg.evaluate("""async()=>{
          const v=getComputedStyle(document.documentElement).getPropertyValue('--app-bg-img').trim();
          const u=v.slice(4,-1).replace(/^["']|["']$/g,'');
          const im=new Image(); im.src=u; try{await im.decode()}catch(e){}
          const vis=[...document.querySelectorAll('.home-screen.active .home-bg')];
          return {w:im.naturalWidth,h:im.naturalHeight,
            body:getComputedStyle(document.body).backgroundImage.includes('data:image/jpeg'),
            bodySize:getComputedStyle(document.body).backgroundSize,
            home:vis.length>0 && vis.every(e=>getComputedStyle(e).backgroundImage.includes('data:image/jpeg')),
            homeSize:vis.length?getComputedStyle(vis[0]).backgroundSize:''}}""")
        chk(f'[{tag}] la imagen se decodifica (816x636)',r['w']==816 and r['h']==636)
        chk(f'[{tag}] body usa la imagen como fondo (cover)',r['body'] and 'cover' in r['bodySize'])
        chk(f'[{tag}] pantalla de inicio visible usa la imagen (cover)',r['home'] and 'cover' in r['homeSize'])
        if tag.startswith('sesión'):
            for m in ['pos','uptime','imei','admin']:
                b2,pg2,e2=new_page(p,HTML_DEFAULT)   # página nueva por módulo: inicio → menú → módulo
                pg2.evaluate("()=>homeGoToMenu()"); pg2.wait_for_timeout(700)
                pg2.evaluate(f"()=>homeOpenModule('{m}')"); pg2.wait_for_timeout(1200)
                ok=pg2.evaluate("()=>!document.querySelector('.home-screen.active') && getComputedStyle(document.body).backgroundImage.includes('data:image/jpeg')")
                chk(f'[{tag}] módulo {m}: fondo global visible tras el contenido',ok and not e2)
                b2.close()
        chk(f'[{tag}] sin errores de página',not errs)
        b.close()
print(f"\nRESULTADO: {R['PASS']} PASS / {R['FAIL']} FAIL / 0 SKIP"); sys.exit(1 if R['FAIL'] else 0)
