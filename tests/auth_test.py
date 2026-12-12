"""Etapa 1 — Acceso con Google + Supabase (sin PIN).
Supabase se sustituye por una simulación local (tests/mock_supabase.js): no hay red ni credenciales reales.
Uso: TZ=UTC python tests/auth_test.py [ruta_index.html]"""
import sys,os,re,json
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX,auth_mock,SUPERADMIN
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
G={'provider':'google','providers':['google']}
def U(i,email,prov=G): return {'id':f'00000000-0000-0000-0000-{i:012d}','email':email,'app_metadata':prov}
SA=SUPERADMIN; ADM=U(2,'ana.admin@tecnomotum.com'); USR=U(3,'luis.user@tecnomotum.com'); INA=U(4,'inactivo@tecnomotum.com')
NOA=U(5,'nuevo@tecnomotum.com'); EXT=U(6,'juan@gmail.com'); EML=U(7,'eva@tecnomotum.com',{'provider':'email','providers':['email']})
BAD=U(8,'rol.raro@tecnomotum.com'); FSA=U(9,'otro@tecnomotum.com'); MIS=U(10,'pepe@tecnomotum.com'); STA=U(11,'status@tecnomotum.com')
def row(u,role,active=True,email=None,**k):
    r={'auth_user_id':u['id'],'email':email or u['email'],'role':role,'active':active}; r.update(k); return r
USERS={SA['id']:row(SA,'superadmin'),ADM['id']:row(ADM,'admin'),USR['id']:row(USR,'user'),INA['id']:row(INA,'user',False),
       EXT['id']:row(EXT,'user'),EML['id']:row(EML,'user'),BAD['id']:row(BAD,'viewer'),FSA['id']:row(FSA,'superadmin'),
       MIS['id']:row(MIS,'user',email='otra.persona@tecnomotum.com'),
       STA['id']:{'auth_user_id':STA['id'],'email':STA['email'],'rol':'admin','status':'activo'}}
SA_ADMIN={SA['id']:row(SA,'admin')}
def page(p,user,users=USERS,**extra):
    cons=[]; b,pg,errs=new_page(p,HTML,auth=auth_mock(user,users,**extra),console=cons); return b,pg,errs,cons
def st(pg):
    return pg.evaluate("""()=>{const a=id=>{const e=document.getElementById(id);return !!e&&e.classList.contains('active')};
      const vis=e=>!!e&&getComputedStyle(e).display!=='none'&&e.offsetParent!==null;
      return {login:a('authScreen'),welcome:a('homeWelcome'),menu:a('homeMenu'),app:document.getElementById('appRoot').classList.contains('show'),
        adminTab:document.getElementById('tab-admin').classList.contains('active'),googleBtn:vis(document.getElementById('authGoogleBtn')),
        msg:document.getElementById('authMsg').classList.contains('show')?document.getElementById('authMsg').textContent:'',
        adminBtn:document.getElementById('homeAdminBtnM').classList.contains('visible'),
        chip:[...document.querySelectorAll('.auth-user')].map(b=>[b.classList.contains('visible'),b.querySelector('.auth-user-mail').textContent,b.querySelector('.auth-user-role').textContent]),
        role:authState.role,ok:authIsAuthorized(),canAdmin:authCanAdmin(),
        session:localStorage.getItem('sb-mock-session'),calls:window.__sbCalls.map(c=>c.fn)}}""")
def try_modules(pg):
    """Intenta entrar por todas las rutas, incluida la llamada directa a las funciones."""
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(400); r1=st(pg)
    pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(400); r2=st(pg)
    pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(400); r3=st(pg)
    pg.evaluate("switchTab('tab-admin',null)"); pg.wait_for_timeout(200); r4=st(pg)
    return r1,r2,r3,r4
def denied(tag,p,user,msg_re,users=USERS,**extra):
    b,pg,errs,cons=page(p,user,users,**extra); s=st(pg)
    chk(f'{tag}: acceso rechazado y vuelve al login con mensaje',s['login'] and not s['welcome'] and not s['ok'] and re.search(msg_re,s['msg'] or '') is not None,s)
    chk(f'{tag}: sesión cerrada (signOut) y sin sesión guardada',('signOut' in s['calls']) and s['session'] is None,s['calls'])
    rr=try_modules(pg)
    chk(f'{tag}: no puede entrar a módulos ni al panel (ni llamando las funciones directamente)',all(r['login'] and not r['menu'] and not r['app'] and not r['adminTab'] for r in rr),[(r['login'],r['menu'],r['app'],r['adminTab']) for r in rr])
    chk(f'{tag}: sin errores de JavaScript',not errs,errs); b.close()
with sync_playwright() as p:
    # 0) revisión estática
    src=open(HTML,encoding='utf-8').read()
    chk('PIN eliminado: sin unitpos_admin_pin, modal, funciones ni textos de PIN',not re.search(r'unitpos_admin_pin|pinModal|adminOpenWithPin|pinConfirm|pinKey|pinSetupMode|pinHash|_adminSession|ADMIN_PIN_KEY|\bPIN\b',src),re.findall(r'.{30}(?:unitpos_admin_pin|pinModal|adminOpenWithPin|\bPIN\b).{30}',src)[:3])
    chk('sin claves secret/service_role en el navegador; solo la clave publicable',not re.search(r'service_role|sb_secret_',src) and 'sb_publishable_RbPaBVcSgRtUrqFcZvlk3A_JIe1ikt1' in src)
    chk('Supabase JS v2 con versión fija (jsDelivr npm + ruta con versión exacta e integridad)',re.search(r"primario: 'https://cdn\.jsdelivr\.net/npm/'",src) is not None and
        re.search(r"'@supabase/supabase-js@2\.\d+\.\d+/dist/umd/supabase\.js', *'sha384-[A-Za-z0-9+/=]{64}'",src) is not None)
    # 1) sin sesión
    b,pg,errs,cons=page(p,None); s=st(pg)
    chk('sin sesión: muestra el login con el botón de Google',s['login'] and s['googleBtn'] and not s['welcome'] and not s['menu'] and not s['app'],s)
    chk('sin sesión: cliente con URL, clave publicable y PKCE',pg.evaluate("(()=>{const c=__sbCalls.find(x=>x.fn==='createClient');return c.url==='https://uyidmdpvzxwfdifgcjyz.supabase.co'&&c.key.startsWith('sb_publishable_')&&c.opts.auth.flowType==='pkce'&&c.opts.auth.persistSession===true})()"))
    rr=try_modules(pg)
    chk('sin sesión: módulos y panel bloqueados (incluso llamando funciones directamente)',all(r['login'] and not r['menu'] and not r['app'] and not r['adminTab'] for r in rr))
    chk('sin sesión: botón Administrador oculto',not s['adminBtn'])
    # 2) flujo OAuth
    pg.click('#authGoogleBtn'); pg.wait_for_timeout(300)
    oa=pg.evaluate("__sbCalls.filter(c=>c.fn==='signInWithOAuth').map(c=>c.args)")
    url='file://'+os.path.abspath(HTML)
    chk('Google OAuth: inicia el flujo con provider google, redirectTo a la app, hd=tecnomotum.com y selección de cuenta',len(oa)==1 and oa[0]['provider']=='google' and oa[0]['options']['redirectTo']==url and oa[0]['options']['queryParams']=={'hd':'tecnomotum.com','prompt':'select_account'},oa)
    chk('Google OAuth: mensaje de redirección',re.search('Redirigiendo a Google',st(pg)['msg']) is not None)
    b.close()
    # regreso desde Google con ?code= (PKCE)
    b,pg,errs,cons=page(p,None,oauthUser=SA)
    pg.goto(url+'?code=abc123'); pg.wait_for_function("authState.ready && authState.user",timeout=8000); s=st(pg)
    chk('Google OAuth: el regreso con ?code= intercambia el código, limpia la URL y concede acceso',s['welcome'] and s['ok'] and 'exchangeCodeForSession' in s['calls'] and pg.evaluate("location.search")=='' and pg.evaluate("__sbCalls.find(c=>c.fn==='exchangeCodeForSession').code")=='abc123',(s,pg.evaluate("location.search")))
    chk('Google OAuth: sin errores de JavaScript',not errs,errs); b.close()
    b,pg,errs,cons=page(p,None)
    pg.goto(url+'?error=access_denied&error_description=Dominio%20no%20permitido'); pg.wait_for_timeout(1200); s=st(pg)
    chk('Google OAuth: error devuelto (p. ej. por el Auth Hook) se muestra y no concede acceso',s['login'] and not s['ok'] and 'Dominio no permitido' in s['msg'] and pg.evaluate("location.search")=='',s)
    b.close()
    b,pg,errs,cons=page(p,SA)
    pg.goto(url+'?code=canva1&state=xyz'); pg.wait_for_timeout(1500); s=st(pg)
    chk('callback de Canva (?code=&state=) no se trata como inicio de sesión',s['ok'] and 'exchangeCodeForSession' not in s['calls'],s['calls'])
    b.close()
    # 3) SuperAdministrador
    b,pg,errs,cons=page(p,SA); s=st(pg)
    chk('SuperAdministrador: acceso concedido, rol superadmin',s['welcome'] and s['ok'] and s['role']=='superadmin' and s['canAdmin'],s)
    chk('SuperAdministrador: sesión visible con correo y rol',s['chip'][0]==[True,SA['email'],'SuperAdministrador'],s['chip'])
    q=pg.evaluate("__sbCalls.filter(c=>c.fn==='query').map(c=>c.q)")
    chk('perfil consultado en app_users por auth_user_id',q==[{'table':'app_users','filters':[['auth_user_id',SA['id']]],'select':'*'}],q)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); s=st(pg)
    chk('SuperAdministrador: botón Administrador visible',s['menu'] and s['adminBtn'],s)
    pg.click('#homeAdminBtnM'); pg.wait_for_timeout(600); s=st(pg)
    chk('SuperAdministrador: entra al panel administrativo',s['app'] and s['adminTab'],s)
    b2=pg.evaluate("(()=>{const b=document.querySelector('#tab-admin .btn-back-home');return [b.textContent.trim(),b.getAttribute('onclick')]})()")
    chk('panel administrativo: el botón del encabezado dice "Volver al menú" y ejecuta adminClose()',b2==['Volver al menú','adminClose()'],b2)
    pg.click('#tab-admin .btn-back-home'); pg.wait_for_timeout(700); s=st(pg)
    chk('panel administrativo: "Volver al menú" regresa al menú y conserva la sesión',s['menu'] and not s['app'] and s['ok'] and s['session'] is not None and 'signOut' not in s['calls'],s)
    for mod,tab in (('pos','tab-pos'),('uptime','tab-uptime'),('imei','tab-imei')):
        pg.evaluate("homeReturn()"); pg.wait_for_timeout(400); pg.evaluate(f"homeOpenModule('{mod}')"); pg.wait_for_timeout(600)
        chk(f'SuperAdministrador: módulo {mod}',pg.evaluate(f"document.getElementById('appRoot').classList.contains('show') && !!document.querySelector('#{tab}.active')"))
    # 4) recargar conserva la sesión
    pg.reload(); pg.wait_for_function("authState.ready",timeout=8000); s=st(pg)
    chk('actualizar la página conserva la sesión válida',s['welcome'] and s['ok'] and s['role']=='superadmin',s)
    # 5) cerrar sesión
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500)
    pg.click('#homeMenu .auth-logout'); pg.wait_for_timeout(1500); pg.wait_for_function("authState.ready",timeout=8000); s=st(pg)
    chk('cerrar sesión: vuelve al login y elimina la sesión',s['login'] and not s['ok'] and s['session'] is None and s['googleBtn'],s)
    pg.reload(); pg.wait_for_function("authState.ready",timeout=8000); s=st(pg)
    chk('cerrar sesión: tras recargar sigue en el login',s['login'] and not s['ok'],s)
    chk('SuperAdministrador: sin errores de JavaScript ni de consola',not errs and not [c for c in cons if 'Failed to load resource' not in c],(errs,cons)); b.close()
    # 6) rol admin
    b,pg,errs,cons=page(p,ADM); s=st(pg)
    chk('rol admin: acceso concedido',s['ok'] and s['role']=='admin' and s['chip'][0]==[True,ADM['email'],'Administrador'],s)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500)
    chk('rol admin: botón Administrador visible',st(pg)['adminBtn'])
    pg.evaluate("homeOpenModule('admin')"); pg.wait_for_timeout(600); s=st(pg)
    chk('rol admin: entra al panel administrativo',s['app'] and s['adminTab'],s); b.close()
    # 7) rol user
    b,pg,errs,cons=page(p,USR); s=st(pg)
    chk('rol user: acceso concedido',s['ok'] and s['role']=='user' and not s['canAdmin'],s)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); s=st(pg)
    chk('rol user: botón Administrador oculto',s['menu'] and not s['adminBtn'],s)
    pg.evaluate("homeOpenModule('admin')"); pg.wait_for_timeout(500); s1=st(pg)
    pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(500); s2=st(pg)
    chk('rol user: no entra al panel (homeOpenModule y openAdminPanel directos)',not s1['adminTab'] and not s1['app'] and not s2['adminTab'] and not s2['app'],(s1,s2))
    for mod,tab in (('pos','tab-pos'),('uptime','tab-uptime'),('imei','tab-imei')):
        pg.evaluate("homeReturn()"); pg.wait_for_timeout(400); pg.evaluate(f"homeOpenModule('{mod}')"); pg.wait_for_timeout(600)
        chk(f'rol user: puede usar el módulo {mod}',pg.evaluate(f"document.getElementById('appRoot').classList.contains('show') && !!document.querySelector('#{tab}.active')"))
    pg.evaluate("switchTab('tab-admin',null)"); pg.wait_for_timeout(300)
    chk('rol user: switchTab(tab-admin) bloqueado dentro de la app',not st(pg)['adminTab'])
    chk('rol user: sin errores de JavaScript',not errs,errs); b.close()
    # columnas alternativas (rol / status)
    b,pg,errs,cons=page(p,STA); s=st(pg)
    chk('perfil con columnas "rol" y "status=activo": reconocido',s['ok'] and s['role']=='admin',s); b.close()
    # 8) rechazos
    denied('dominio distinto (gmail.com)',p,EXT,r'@tecnomotum\.com')
    denied('proveedor distinto de Google',p,EML,r'Google')
    denied('usuario corporativo sin autorización',p,NOA,r'no está autorizada')
    denied('usuario inactivo',p,INA,r'inactiva')
    denied('rol no válido',p,BAD,r'rol válido')
    denied('rol superadmin en otra cuenta',p,FSA,r'SuperAdministrador')
    denied('SuperAdministrador con rol distinto de superadmin',p,SA,r'SuperAdministrador',users=SA_ADMIN)
    denied('perfil con correo distinto al de Google',p,MIS,r'no coincide')
    denied('error al consultar app_users',p,SA,r'No fue posible verificar',queryError=True)
    # 9) sin librería de Supabase
    b=p.chromium.launch(); pg=b.new_page(); errs=[]; pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.route('**/*',lambda r: r.abort() if r.request.url.startswith('https://') else r.continue_())
    pg.goto(url); pg.wait_for_timeout(1500); s=pg.evaluate("({login:document.getElementById('authScreen').classList.contains('active'),msg:document.getElementById('authMsg').textContent,ok:authIsAuthorized()})")
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(400)
    chk('sin conexión al servicio de autenticación: login con aviso y módulos bloqueados',s['login'] and not s['ok'] and 'autenticación' in s['msg'] and not pg.evaluate("document.getElementById('homeMenu').classList.contains('active')"),s)
    b.close()
    # 10) escritorio y móvil
    for vw in (1300,390):
        b,pg,errs,cons=page(p,None); pg.set_viewport_size({'width':vw,'height':844}); pg.wait_for_timeout(300)
        r=pg.evaluate("""()=>{const b=document.getElementById('authGoogleBtn').getBoundingClientRect();return {l:b.left,r:b.right,vw:innerWidth,doc:document.documentElement.scrollWidth,
          font:getComputedStyle(document.getElementById('authGoogleBtn')).fontFamily,logo:document.getElementById('authLogo').naturalWidth}}""")
        chk(f'login {vw}px: botón visible en pantalla, Montserrat, logo, sin desbordamiento',r['l']>=0 and r['r']<=r['vw'] and r['doc']<=r['vw'] and 'Montserrat' in r['font'] and r['logo']>0,r)
        pg.screenshot(path=FIX+f'auth_login_{vw}.png'); b.close()
    b,pg,errs,cons=page(p,ADM); pg.set_viewport_size({'width':390,'height':844}); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(600)
    r=pg.evaluate("""()=>{const u=document.querySelector('#homeMenu .auth-user').getBoundingClientRect(),a=document.getElementById('homeAdminBtnM').getBoundingClientRect();
      return {overlap:!(u.right<=a.left||a.right<=u.left||u.bottom<=a.top||a.bottom<=u.top),doc:document.documentElement.scrollWidth,vw:innerWidth}}""")
    chk('móvil: sesión y botón Administrador sin encimarse',not r['overlap'] and r['doc']<=r['vw'],r)
    pg.screenshot(path=FIX+'auth_menu_390.png'); b.close()
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: 0  (total ejecutadas: {len(res)})')
sys.exit(1 if n_fail else 0)
