"""PR #17 — Gestión de usuarios y roles (solo SuperAdministrador).
IMPORTANTE: Supabase se sustituye por una simulación local (tests/mock_supabase.js) que reproduce las reglas
de las RPC de la migración. Estas pruebas validan la interfaz y su integración con las RPC; NO son una
validación de seguridad del servidor real. La seguridad real se verifica con
supabase/tests/20261208_gestion_usuarios_roles_verificacion.sql en el proyecto de Supabase.
Uso: TZ=UTC python tests/usuarios_test.py [ruta_index.html]"""
import sys,os,re,json
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX,auth_mock,SUPERADMIN
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
URL='file://'+os.path.abspath(HTML)
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
G={'provider':'google','providers':['google']}
def U(i,email): return {'id':f'00000000-0000-0000-0000-{i:012d}','email':email,'app_metadata':G}
SA=SUPERADMIN; ADM=U(2,'ana.admin@tecnomotum.com'); USR=U(3,'luis.user@tecnomotum.com'); INA=U(4,'inactivo@tecnomotum.com')
NEW=U(20,'nuevo.ingreso@tecnomotum.com')
# Cuentas que YA existen en auth.users (el trigger de INSERT no vuelve a ejecutarse para ellas)
EXG=U(30,'existente.google@tecnomotum.com')
AUTH_EXIST=[{'id':EXG['id'],'email':EXG['email'],'providers':['google']},
    {'id':U(31,'x')['id'],'email':'solo.correo@tecnomotum.com','providers':['email']},
    {'id':U(32,'x')['id'],'email':'mezcla@tecnomotum.com','providers':['google'],'identityEmail':'otra.persona@gmail.com'},
    {'id':ADM['id'],'email':'ana.cambio@tecnomotum.com','providers':['google']},            # ya asociada al registro de ana.admin
    {'id':U(33,'x')['id'],'email':'doble@tecnomotum.com','providers':['google']},
    {'id':U(34,'x')['id'],'email':'DOBLE@tecnomotum.com ','providers':['google']},
    {'id':U(35,'x')['id'],'email':'borrada@tecnomotum.com','providers':['google'],'deleted':True},
    {'id':U(36,'x')['id'],'email':'secundaria@tecnomotum.com','provider':'email','providers':['email','google']}]   # principal email + Google secundaria
def row(u,role,active=True,linked=True,email=None):
    return {'email':email or u['email'],'auth_user_id':(u['id'] if linked else None),'role':role,'is_active':active,
            'created_at':'2026-12-01T00:00:00Z','updated_at':'2026-12-01T00:00:00Z'}
def seed():
    return {'sa':row(SA,'superadmin'),'adm':row(ADM,'admin'),'usr':row(USR,'user'),'ina':row(INA,'user',False),
            'pend':{'email':'pendiente@tecnomotum.com','auth_user_id':None,'role':'user','is_active':True}}
SEED_EMAILS=sorted(['ana.admin@tecnomotum.com','luis.user@tecnomotum.com','inactivo@tecnomotum.com','pendiente@tecnomotum.com'])
def page(p,user,**extra):
    cons=[]; b,pg,errs=new_page(p,HTML,auth=auth_mock(user,seed(),**extra),console=cons); return b,pg,errs,cons
def open_admin(pg):
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1200)
def table(pg):
    return pg.evaluate("""()=>[...document.querySelectorAll('#umTbody tr[data-email]')].map(tr=>({email:tr.dataset.email,
       cells:[...tr.cells].map(td=>td.textContent.trim()),btns:[...tr.querySelectorAll('button')].map(b=>b.textContent.trim())}))""")
# Solo las RPC de gestión de usuarios (el Panel de Administrador también consulta el catálogo IMEI central).
def rpc_calls(pg): return pg.evaluate("__sbCalls.filter(c=>c.fn==='rpc' && c.name.indexOf('posicion_uptime_admin_')===0).map(c=>[c.name,c.params||null])")
def msg(pg): return pg.evaluate("(()=>{const m=document.getElementById('umMsg');return m.classList.contains('show')?[m.className.includes('ok')?'ok':'err',m.textContent]:null})()")
def confirm(pg,yes=True):
    pg.wait_for_selector('#umConfirmBg.show',timeout=3000)
    t=pg.evaluate("[umConfirmTitle.textContent,umConfirmText.textContent]")
    pg.click('#umConfirmYes' if yes else '#umConfirmNo'); pg.wait_for_timeout(700); return t
def click_row(pg,email,label):
    pg.click(f'#umTbody tr[data-email="{email}"] button:has-text("{label}")')
def direct(pg,name,params=None):
    return pg.evaluate("([n,p])=>authClient().rpc(n,p).then(r=>r.error?{code:r.error.code,message:r.error.message}:{ok:true,data:r.data})",[name,params])
with sync_playwright() as p:
    # ── SuperAdministrador ─────────────────────────────────────────────
    b,pg,errs,cons=page(p,SA); open_admin(pg)
    chk('SuperAdministrador: sección "Gestión de usuarios y roles" visible',pg.evaluate("document.getElementById('umSection').classList.contains('visible') && [...document.querySelectorAll('#umSection .sec-lbl')].some(e=>e.textContent.trim()==='Gestión de usuarios y roles')"))
    chk('encabezados del listado',pg.evaluate("[...document.querySelectorAll('#umSection thead th')].map(t=>t.textContent.trim())")==['Correo electrónico','Rol','Estado','Vinculación','Acciones'])
    t=table(pg); by={r['email']:r for r in t}
    chk('carga del listado: 5 usuarios, SuperAdministrador primero',len(t)==5 and t[0]['email']==SA['email'] and sorted(r['email'] for r in t[1:])==SEED_EMAILS,[r['email'] for r in t])
    chk('listado vía RPC posicion_uptime_admin_list_users',rpc_calls(pg)[:1]==[['posicion_uptime_admin_list_users',None]],rpc_calls(pg))
    chk('rol, estado y vinculación mostrados',by['ana.admin@tecnomotum.com']['cells'][1:4]==['Administrador','Activo','Cuenta vinculada'] and by['inactivo@tecnomotum.com']['cells'][1:3]==['Usuario','Inactivo']
        and by['pendiente@tecnomotum.com']['cells'][3]=='Pendiente de primer inicio de sesión',by)
    chk('contadores (usuarios, activos, pendientes)',pg.evaluate("umCounts.textContent.replace(/\\s+/g,' ').trim()")=='5usuarios4activos1pendientes',pg.evaluate("umCounts.textContent"))
    sa=by[SA['email']]
    chk('SuperAdministrador visible como protegido y sin acciones',sa['cells'][1]=='SuperAdministrador' and 'SuperAdministrador protegido' in sa['cells'][4] and sa['btns']==[],sa)
    chk('el selector de rol inicial solo ofrece Usuario y Administrador',pg.evaluate("[...umRole.options].map(o=>[o.value,o.textContent])")==[['user','Usuario'],['admin','Administrador']])
    # autorizar correo válido
    pg.click('#umAuthBtn'); pg.fill('#umEmail','  Nuevo.Ingreso@TECNOMOTUM.com '); pg.select_option('#umRole','admin'); pg.click('#umForm button[type=submit]')
    ct=confirm(pg)
    chk('autorizar: pide confirmación',ct[0]=='Autorizar usuario' and 'nuevo.ingreso@tecnomotum.com' in ct[1] and 'Administrador' in ct[1],ct)
    chk('autorizar: RPC con correo normalizado y rol',['posicion_uptime_admin_authorize_user',{'p_email':'nuevo.ingreso@tecnomotum.com','p_role':'admin'}] in rpc_calls(pg),rpc_calls(pg))
    r=next((x for x in table(pg) if x['email']=='nuevo.ingreso@tecnomotum.com'),None)
    chk('autorizar: listado actualizado (activo, Administrador, pendiente de vincular)',r and r['cells'][1:4]==['Administrador','Activo','Pendiente de primer inicio de sesión'],r)
    chk('autorizar: mensaje de éxito (pendiente de primer inicio) y formulario cerrado',msg(pg)==['ok','Usuario autorizado: nuevo.ingreso@tecnomotum.com. Quedará vinculado en su primer inicio de sesión con Google.'] and not pg.evaluate("umForm.classList.contains('show')"),msg(pg))
    # cancelar confirmación
    n=len(rpc_calls(pg)); pg.click('#umAuthBtn'); pg.fill('#umEmail','otra.persona@tecnomotum.com'); pg.click('#umForm button[type=submit]'); confirm(pg,False)
    chk('autorizar: cancelar la confirmación no llama a Supabase',len(rpc_calls(pg))==n and not any(x['email']=='otra.persona@tecnomotum.com' for x in table(pg)))
    # rechazos de dominio y duplicado (interfaz y servidor simulado)
    for bad in ('juan@gmail.com','juan@tecnomotum.com.mx','juan@sub.tecnomotum.com','sin-arroba','@tecnomotum.com'):
        n=len(rpc_calls(pg)); pg.fill('#umEmail',bad); pg.click('#umForm button[type=submit]'); pg.wait_for_timeout(200)
        chk(f'rechazo de correo fuera del dominio: {bad}',len(rpc_calls(pg))==n and msg(pg)==['err','El correo debe ser una cuenta válida @tecnomotum.com.'] and not pg.evaluate("umConfirmBg.classList.contains('show')"),msg(pg))
    n=len(rpc_calls(pg)); pg.fill('#umEmail','LUIS.user@tecnomotum.com'); pg.click('#umForm button[type=submit]'); pg.wait_for_timeout(200)
    chk('rechazo de correo duplicado (sin llamar a Supabase)',len(rpc_calls(pg))==n and msg(pg)==['err','Ese correo ya está registrado.'],msg(pg))
    pg.fill('#umEmail',SA['email']); pg.click('#umForm button[type=submit]'); pg.wait_for_timeout(200)
    chk('rechazo del correo del SuperAdministrador',msg(pg)==['err','La cuenta del SuperAdministrador está protegida y no se puede modificar.'],msg(pg))
    chk('servidor (simulado): dominio inválido',direct(pg,'posicion_uptime_admin_authorize_user',{'p_email':'x@gmail.com','p_role':'user'})['message']=='PU_INVALID_EMAIL')
    chk('servidor (simulado): duplicado',direct(pg,'posicion_uptime_admin_authorize_user',{'p_email':'luis.user@tecnomotum.com','p_role':'user'})['message']=='PU_DUPLICATE')
    pg.evaluate("umRun(UM_RPC.authorize,{p_email:'luis.user@tecnomotum.com',p_role:'user'},'x')"); pg.wait_for_timeout(500)
    chk('duplicado detectado por el servidor se muestra en español',msg(pg)==['err','Ese correo ya está registrado.'],msg(pg))
    # roles
    click_row(pg,'luis.user@tecnomotum.com','Cambiar a Administrador'); ct=confirm(pg)
    chk('cambio de rol: confirmación y RPC (user → admin, conserva estado)',ct[0]=='Cambiar rol' and ['posicion_uptime_admin_update_user',{'p_email':'luis.user@tecnomotum.com','p_role':'admin','p_is_active':True}] in rpc_calls(pg),(ct,rpc_calls(pg)[-2:]))
    chk('cambio de rol: listado actualizado a Administrador',next(x for x in table(pg) if x['email']=='luis.user@tecnomotum.com')['cells'][1]=='Administrador')
    click_row(pg,'luis.user@tecnomotum.com','Cambiar a Usuario'); confirm(pg)
    chk('cambio de rol: admin → user',next(x for x in table(pg) if x['email']=='luis.user@tecnomotum.com')['cells'][1]=='Usuario')
    n=len(rpc_calls(pg)); click_row(pg,'luis.user@tecnomotum.com','Cambiar a Administrador'); confirm(pg,False)
    chk('cambio de rol: cancelar no modifica',len(rpc_calls(pg))==n and next(x for x in table(pg) if x['email']=='luis.user@tecnomotum.com')['cells'][1]=='Usuario')
    # activar / desactivar
    click_row(pg,'luis.user@tecnomotum.com','Desactivar'); ct=confirm(pg)
    chk('desactivar: confirmación, RPC y listado Inactivo',ct[0]=='Desactivar cuenta' and ['posicion_uptime_admin_update_user',{'p_email':'luis.user@tecnomotum.com','p_role':'user','p_is_active':False}] in rpc_calls(pg)
        and next(x for x in table(pg) if x['email']=='luis.user@tecnomotum.com')['cells'][2]=='Inactivo',ct)
    click_row(pg,'inactivo@tecnomotum.com','Activar'); ct=confirm(pg)
    chk('activar: confirmación, RPC y listado Activo',ct[0]=='Activar cuenta' and next(x for x in table(pg) if x['email']=='inactivo@tecnomotum.com')['cells'][2]=='Activo',ct)
    # protección del SuperAdministrador
    n=len(rpc_calls(pg))
    r1=pg.evaluate(f"umChangeRole('{SA['email']}','admin')"); r2=pg.evaluate(f"umSetActive('{SA['email']}',false)"); pg.wait_for_timeout(200)
    chk('SuperAdministrador: la interfaz no permite cambiar su rol ni desactivarlo',r1 is False and r2 is False and len(rpc_calls(pg))==n and msg(pg)[1].startswith('La cuenta del SuperAdministrador está protegida'))
    chk('servidor (simulado): no permite modificar ni desactivar al SuperAdministrador',direct(pg,'posicion_uptime_admin_update_user',{'p_email':SA['email'],'p_role':'admin','p_is_active':True})['message']=='PU_PROTECTED'
        and direct(pg,'posicion_uptime_admin_update_user',{'p_email':SA['email'],'p_role':'user','p_is_active':False})['message']=='PU_PROTECTED')
    chk('servidor (simulado): nadie más obtiene el rol superadmin',direct(pg,'posicion_uptime_admin_authorize_user',{'p_email':'x2@tecnomotum.com','p_role':'superadmin'})['message']=='PU_INVALID_ROLE'
        and direct(pg,'posicion_uptime_admin_update_user',{'p_email':'luis.user@tecnomotum.com','p_role':'superadmin','p_is_active':True})['message']=='PU_INVALID_ROLE')
    chk('sin opción de eliminar usuarios',not any('Eliminar' in ' '.join(x['btns']) for x in table(pg)))
    # persistencia
    pg.reload(); pg.wait_for_function("authState.ready",timeout=8000); open_admin(pg); t2={r['email']:r['cells'] for r in table(pg)}
    chk('persistencia: tras recargar se conservan los cambios',t2.get('nuevo.ingreso@tecnomotum.com',[None]*4)[1:4]==['Administrador','Activo','Pendiente de primer inicio de sesión']
        and t2['luis.user@tecnomotum.com'][1:3]==['Usuario','Inactivo'] and t2['inactivo@tecnomotum.com'][2]=='Activo',t2)
    chk('SuperAdministrador: sin errores de JavaScript ni de consola',not errs and not [c for c in cons if 'Failed to load resource' not in c],(errs,cons))
    # diseño escritorio
    pg.evaluate("document.getElementById('umSection').scrollIntoView()"); pg.wait_for_timeout(300); pg.screenshot(path=FIX+'um_1300.png')
    b.close()
    # ── vinculación en el primer inicio de sesión de un usuario autorizado ──
    b,pg,errs,cons=page(p,SA,oauthUser=NEW); open_admin(pg)
    pg.click('#umAuthBtn'); pg.fill('#umEmail',NEW['email']); pg.select_option('#umRole','admin'); pg.click('#umForm button[type=submit]'); confirm(pg)
    pg.evaluate("authSignOut()"); pg.wait_for_timeout(1500); pg.wait_for_function("authState.ready",timeout=8000)
    pg.goto(URL+'?code=nuevo'); pg.wait_for_function("authState.ready && authState.user",timeout=8000)
    st=pg.evaluate("[authState.user.email,authState.role,JSON.parse(localStorage.getItem('sb-mock-app-users')).filter(r=>r.email==='"+NEW['email']+"')]")
    chk('usuario autorizado entra en su primer inicio con Google y queda vinculado (rol admin)',st[0]==NEW['email'] and st[1]=='admin' and len(st[2])==1 and st[2][0]['auth_user_id']==NEW['id'],st)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(800)
    chk('el nuevo admin entra al panel pero no ve la gestión de usuarios',pg.evaluate("document.getElementById('tab-admin').classList.contains('active') && !document.getElementById('umSection').classList.contains('visible')"))
    b.close()
    # ── cuenta de Google EXISTENTE en Auth (antes de autorizar) ──
    b,pg,errs,cons=page(p,None,oauthUser=EXG,authUsers=AUTH_EXIST)
    pg.goto(URL+'?code=existente'); pg.wait_for_timeout(1800)
    chk('cuenta Google existente sin autorizar: su inicio de sesión se rechaza',pg.evaluate("!authIsAuthorized()"))
    b.close()
    b,pg,errs,cons=page(p,SA,oauthUser=EXG,authUsers=AUTH_EXIST); open_admin(pg)
    pg.click('#umAuthBtn'); pg.fill('#umEmail','  Existente.Google@TECNOMOTUM.com '); pg.select_option('#umRole','user'); pg.click('#umForm button[type=submit]')
    ct=confirm(pg)
    chk('confirmación: explica vinculación inmediata o en el primer inicio',('vinculará de inmediato' in ct[1] and 'primer inicio de sesión con Google' in ct[1]),ct)
    t=pg.evaluate("JSON.parse(localStorage.getItem('sb-mock-app-users')).filter(r=>r.email==='"+EXG['email']+"')")
    chk('cuenta Google existente: se autoriza YA vinculada (correo normalizado, auth_user_id exacto)',len(t)==1 and t[0]['auth_user_id']==EXG['id'] and t[0]['role']=='user',t)
    chk('cuenta Google existente: mensaje de vinculación inmediata',msg(pg)==['ok','Usuario autorizado y vinculado a su cuenta de Google existente: '+EXG['email']+'.'],msg(pg))
    r=next((x for x in table(pg) if x['email']==EXG['email']),None)
    chk('cuenta Google existente: el listado la muestra como «Cuenta vinculada»',r and r['cells'][1:4]==['Usuario','Activo','Cuenta vinculada'],r)
    click_row(pg,EXG['email'],'Cambiar a Administrador'); confirm(pg)
    t=pg.evaluate("JSON.parse(localStorage.getItem('sb-mock-app-users')).filter(r=>r.auth_user_id==='"+EXG['id']+"')")
    chk('cuenta Google existente: el cambio de rol conserva la vinculación y no la duplica',len(t)==1 and t[0]['email']==EXG['email'] and t[0]['role']=='admin',t)
    chk('cuenta Google existente: reautorizar se rechaza (no sobrescribe la vinculación)',direct(pg,'posicion_uptime_admin_authorize_user',{'p_email':EXG['email'],'p_role':'user'})['message']=='PU_DUPLICATE')
    def rejected(email,code,text):
        n0=pg.evaluate("JSON.parse(localStorage.getItem('sb-mock-app-users')).length")
        pg.click('#umAuthBtn'); pg.fill('#umEmail',email); pg.select_option('#umRole','user'); pg.click('#umForm button[type=submit]'); confirm(pg)
        m=msg(pg); n1=pg.evaluate("JSON.parse(localStorage.getItem('sb-mock-app-users')).length")
        last=[c for c in rpc_calls(pg) if c[0]=='posicion_uptime_admin_authorize_user'][-1]
        pg.evaluate("umToggleForm(false)")
        return m and m[0]=='err' and text in m[1] and n1==n0 and last[1]['p_email']==email.strip().lower(), (m,n0,n1)
    ok,d=rejected('solo.correo@tecnomotum.com','PU_AUTH_NOT_GOOGLE','no es de Google')
    chk('cuenta existente que no es de Google: rechazo claro y sin registro',ok,d)
    ok,d=rejected('mezcla@tecnomotum.com','PU_AUTH_NOT_GOOGLE','no es de Google')
    chk('identidad Google con otro correo: rechazo y sin registro',ok,d)
    ok,d=rejected('secundaria@tecnomotum.com','PU_AUTH_NOT_GOOGLE','no es de Google')
    sec=pg.evaluate("JSON.parse(localStorage.getItem('sb-mock-app-users')).filter(r=>r.email==='secundaria@tecnomotum.com' || r.auth_user_id==='"+U(36,'x')['id']+"')")
    chk('proveedor principal email con identidad Google secundaria: rechazo y ningún registro en app_users',ok and sec==[],(d,sec))
    ok,d=rejected('ana.cambio@tecnomotum.com','PU_LINK_CONFLICT','asociación duplicada')
    ana=pg.evaluate("JSON.parse(localStorage.getItem('sb-mock-app-users')).filter(r=>r.auth_user_id==='"+ADM['id']+"')")
    chk('cuenta Google ya asociada a otro registro: conflicto rechazado y la asociación existente no cambia',ok and len(ana)==1 and ana[0]['email']=='ana.admin@tecnomotum.com',(d,ana))
    ok,d=rejected('doble@tecnomotum.com','PU_LINK_CONFLICT','asociación duplicada')
    chk('varias cuentas de Auth con el mismo correo: conflicto rechazado',ok,d)
    r=direct(pg,'posicion_uptime_admin_authorize_user',{'p_email':'borrada@tecnomotum.com','p_role':'user'})
    chk('cuenta de Auth eliminada: se ignora y el registro queda pendiente',r.get('ok') and r['data'][0]['linked'] is False,r)
    chk('cuentas existentes: sin errores de JavaScript',not errs,errs)
    # el usuario de la cuenta existente inicia sesión: entra con el registro ya vinculado
    pg.evaluate("authSignOut()"); pg.wait_for_timeout(1500); pg.wait_for_function("authState.ready",timeout=8000)
    pg.goto(URL+'?code=existente'); pg.wait_for_function("authState.ready && authState.user",timeout=8000); pg.wait_for_timeout(500)
    st=pg.evaluate("[authIsAuthorized(),authState.user.email,authState.role,JSON.parse(localStorage.getItem('sb-mock-app-users')).filter(r=>r.auth_user_id==='"+EXG['id']+"').length]")
    chk('cuenta Google existente: inicia sesión con su rol sin depender del trigger y sin duplicar',st==[True,EXG['email'],'admin',1],st)
    b.close()
    # ── control: sin la vinculación al autorizar, la cuenta existente quedaría bloqueada ──
    b,pg,errs,cons=page(p,SA,oauthUser=EXG,authUsers=AUTH_EXIST); open_admin(pg)
    pg.evaluate("""()=>{const k='sb-mock-app-users';const t=JSON.parse(localStorage.getItem(k)||'[]');
        t.push({email:'"""+EXG['email']+"""',auth_user_id:null,role:'user',is_active:true});localStorage.setItem(k,JSON.stringify(t));}""")
    pg.evaluate("authSignOut()"); pg.wait_for_timeout(1500); pg.wait_for_function("authState.ready",timeout=8000)
    pg.goto(URL+'?code=existente'); pg.wait_for_timeout(1800)
    chk('control: un registro pendiente de una cuenta ya existente no se vincula al iniciar sesión (escenario corregido)',pg.evaluate("!authIsAuthorized()"))
    b.close()
    # ── cuenta desactivada no puede iniciar sesión ──
    b,pg,errs,cons=page(p,SA,oauthUser=USR); open_admin(pg)
    click_row(pg,'luis.user@tecnomotum.com','Desactivar'); confirm(pg)
    pg.evaluate("authSignOut()"); pg.wait_for_timeout(1500); pg.wait_for_function("authState.ready",timeout=8000)
    pg.goto(URL+'?code=luis'); pg.wait_for_timeout(1800)
    chk('cuenta desactivada: se rechaza su siguiente inicio de sesión',pg.evaluate("!authIsAuthorized() && /inactiva/.test(authMsg.textContent)"),pg.evaluate("authMsg.textContent"))
    b.close()
    # ── rol admin: sin acceso a la gestión ─────────────────────────────
    b,pg,errs,cons=page(p,ADM); open_admin(pg)
    chk('admin: entra al panel pero la sección está oculta',pg.evaluate("document.getElementById('tab-admin').classList.contains('active') && !document.getElementById('umSection').classList.contains('visible')"))
    chk('admin: no se consulta el listado',not any(c[0]=='posicion_uptime_admin_list_users' for c in rpc_calls(pg)),rpc_calls(pg))
    r=pg.evaluate("Promise.all([umSubmitAuthorize(),umChangeRole('luis.user@tecnomotum.com','admin'),umSetActive('luis.user@tecnomotum.com',false)])")
    chk('admin: las funciones de la interfaz no ejecutan operaciones',r==[False,False,False] and rpc_calls(pg)==[],(r,rpc_calls(pg)))
    chk('admin: el servidor (simulado) rechaza las RPC directas',all(direct(pg,n,pp)['message']=='PU_NOT_AUTHORIZED' for n,pp in (('posicion_uptime_admin_list_users',None),('posicion_uptime_admin_authorize_user',{'p_email':'z@tecnomotum.com','p_role':'user'}),('posicion_uptime_admin_update_user',{'p_email':'luis.user@tecnomotum.com','p_role':'admin','p_is_active':True}))))
    chk('admin: sin errores de JavaScript',not errs,errs); b.close()
    # ── rol user ──────────────────────────────────────────────────────
    b,pg,errs,cons=page(p,USR); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(500); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(500)
    chk('user: no entra al panel ni ve la gestión',pg.evaluate("!document.getElementById('tab-admin').classList.contains('active') && !document.getElementById('umSection').classList.contains('visible')"))
    chk('user: el servidor (simulado) rechaza las RPC directas',direct(pg,'posicion_uptime_admin_list_users')['message']=='PU_NOT_AUTHORIZED' and direct(pg,'posicion_uptime_admin_authorize_user',{'p_email':'z@tecnomotum.com','p_role':'admin'})['message']=='PU_NOT_AUTHORIZED')
    b.close()
    # ── sin sesión (anon) ─────────────────────────────────────────────
    b,pg,errs,cons=page(p,None)
    chk('sin sesión: sin permiso de ejecución (anon)',direct(pg,'posicion_uptime_admin_list_users')['code']=='42501')
    b.close()
    # ── errores de Supabase ───────────────────────────────────────────
    b,pg,errs,cons=page(p,SA,rpcMissing=True); open_admin(pg)
    chk('error: funciones no instaladas (PGRST202) → aviso claro',msg(pg)==['err','Las funciones de gestión de usuarios no están instaladas en Supabase. Ejecuta la migración del PR #17.'] and 'No se pudo cargar' in pg.evaluate("umTbody.textContent"),msg(pg))
    chk('error: sin errores de JavaScript',not errs,errs); b.close()
    b,pg,errs,cons=page(p,SA,rpcError=True); open_admin(pg)
    chk('error: fallo de red → aviso genérico y listado vacío',msg(pg)==['err','No fue posible completar la operación en Supabase. Intenta de nuevo.'] and table(pg)==[],msg(pg))
    b.close()
    b,pg,errs,cons=page(p,SA); open_admin(pg)
    pg.evaluate("window.__SB_MOCK__.rpcError=true"); click_row(pg,'luis.user@tecnomotum.com','Desactivar'); confirm(pg); pg.wait_for_timeout(400)
    chk('error al actualizar: mensaje y sin cambios aplicados',msg(pg)[0]=='err' and pg.evaluate("JSON.parse(localStorage.getItem('sb-mock-app-users')||'null')") is None,msg(pg))
    pg.evaluate("window.__SB_MOCK__.rpcError=false; umLoad()"); pg.wait_for_timeout(500)
    chk('error al actualizar: el listado se recupera',next(x for x in table(pg) if x['email']=='luis.user@tecnomotum.com')['cells'][2]=='Activo')
    b.close()
    # ── móvil ─────────────────────────────────────────────────────────
    b,pg,errs,cons=page(p,SA); pg.set_viewport_size({'width':390,'height':844}); open_admin(pg); pg.click('#umAuthBtn'); pg.wait_for_timeout(300)
    m=pg.evaluate("""()=>{const s=document.getElementById('umSection'),e=umEmail.getBoundingClientRect(),f=umForm.getBoundingClientRect();
       const sc=s.querySelector('.um-scroll');
       const out=[...s.querySelectorAll('*')].filter(x=>x.offsetParent&&!sc.contains(x)&&x.getBoundingClientRect().right>innerWidth+1).map(x=>x.tagName+'.'+x.className);
       return {out:out,scroll:sc.getBoundingClientRect().right<=innerWidth+1,vw:innerWidth,sec:s.getBoundingClientRect().width,email:e.width,form:f.width,font:getComputedStyle(s).fontFamily}}""")
    chk('móvil (390px): la sección no se sale de la pantalla (la tabla se desplaza en su contenedor), campos a todo el ancho, Montserrat',not m['out'] and m['scroll'] and m['email']>=m['form']-40 and 'Montserrat' in m['font'],m)
    pg.evaluate("document.getElementById('umSection').scrollIntoView()"); pg.wait_for_timeout(300); pg.screenshot(path=FIX+'um_390.png')
    b.close()
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: 0  (total ejecutadas: {len(res)})')
print('NOTA: pruebas con Supabase SIMULADO. La seguridad del servidor se valida con supabase/tests/20261208_gestion_usuarios_roles_verificacion.sql')
sys.exit(1 if n_fail else 0)
