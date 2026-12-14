"""Identidad visual del portal CX: logotipo oficial en «Acceso al portal CX», texto de acceso y bienvenida
personalizada (fotografía de perfil de Google o iniciales, y nombre de la persona que inició sesión).
Supabase simulado (tests/mock_supabase.js). La imagen de Google Drive se sirve localmente con el MISMO archivo
(tests no usan red): se prueba la carga desde la URL de Drive y el respaldo integrado cuando Drive no responde.
Uso: python tests/identidad_cx_test.py [ruta_index.html] [ruta_index_main.html]"""
import sys,os,json,hashlib,base64,re
from playwright.sync_api import sync_playwright
from harness import HTML_DEFAULT,FIX,auth_mock,route
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
HERE=os.path.dirname(os.path.abspath(__file__))
DRIVE='https://drive.google.com/uc?export=view&id=1sgq-yWib7zjQShMHMuouNBoXSjY6I63z'
G={'provider':'google','providers':['google']}
def U(i,email,meta=None,ident=None):
    u={'id':f'00000000-0000-0000-0000-{i:012d}','email':email,'app_metadata':G,'user_metadata':meta or {}}
    if ident: u['identities']=[{'provider':'google','identity_data':ident}]
    return u
ANA=U(2,'ana.perez@tecnomotum.com',{'full_name':'Ana Pérez Gómez','avatar_url':'https://lh3.googleusercontent.com/a/ana-foto','picture':'https://lh3.googleusercontent.com/a/otra'})
LUIS=U(3,'luis.user@tecnomotum.com',{})
MAR=U(4,'mar.diaz@tecnomotum.com',{'name':'Mar Díaz','picture':'https://lh3.googleusercontent.com/a/mar-404'})
SOFI=U(5,'sofia_ramirez2@tecnomotum.com',{},ident={'full_name':'Sofía Ramírez','avatar_url':'https://lh3.googleusercontent.com/a/sofi-foto'})
SA={'id':'00000000-0000-0000-0000-000000000001','email':'vladimirzepahua@tecnomotum.com','app_metadata':G,'user_metadata':{'full_name':'Vladimir Zepahua Luna'}}
def row(u,role): return {'email':u['email'],'auth_user_id':u['id'],'role':role,'is_active':True}
USERS={'a':row(ANA,'admin'),'l':row(LUIS,'user'),'m':row(MAR,'user'),'s':row(SOFI,'user'),'sa':row(SA,'superadmin')}
LOGO=os.path.join(FIX,'cx_logo_test.png')
# Copia del logotipo oficial (la misma imagen integrada como respaldo en index.html)
html=open(HTML,encoding='utf-8').read(); html_now=html
m=re.search(r"var CX_LOGO_RESPALDO = 'data:image/png;base64,([A-Za-z0-9+/=]+)'",html)
PNG=base64.b64decode(m.group(1)) if m else b''
open(LOGO,'wb').write(PNG)
# Fotografía de prueba (PNG 64×64)
from PIL import Image
FOTO=os.path.join(FIX,'cx_foto_test.png'); Image.new('RGB',(64,64),(200,80,40)).save(FOTO)

def page(p,user,drive='ok',viewport=None,html_path=None):
    b=p.chromium.launch(); pg=b.new_page(viewport=viewport or {'width':1366,'height':900}); errs=[]
    pg.on('pageerror',lambda e:errs.append(str(e)))
    def rt(r):
        u=r.request.url
        if u.startswith('https://drive.google.com/uc'):
            return r.fulfill(path=LOGO,content_type='image/png') if drive=='ok' else r.fulfill(status=403,body='Forbidden')
        if u.startswith('https://lh3.googleusercontent.com/'):
            return r.fulfill(path=FOTO,content_type='image/png') if u.endswith('-foto') else r.fulfill(status=404,body='')
        if u.startswith('https://'): return route(r)
        return r.continue_()
    pg.route('**/*',rt)
    pg.add_init_script('window.__SB_MOCK__='+json.dumps(auth_mock(user,dict(USERS)))+';')
    pg.goto('file://'+os.path.abspath(html_path or HTML)); pg.wait_for_timeout(900)
    pg.wait_for_function("window.authState && authState.ready",timeout=8000); pg.wait_for_timeout(300)
    return b,pg,errs
def logo(pg): return pg.evaluate("""(()=>{const i=document.getElementById('authLogo'),r=i.getBoundingClientRect();
    return {src:i.currentSrc||i.src,nw:i.naturalWidth,nh:i.naturalHeight,w:r.width,h:r.height,complete:i.complete,alt:i.alt,vw:innerWidth,left:r.left,right:r.right}})()""")
def welcome(pg): return pg.evaluate("""(()=>{const a=document.getElementById('welcomeAvatar'),i=document.getElementById('welcomeAvatarImg'),n=document.getElementById('welcomeAvatarIni'),r=a.getBoundingClientRect(),cs=getComputedStyle(a);
    return {title:welcomeTitle.textContent,imgShown:getComputedStyle(i).display!=='none'&&i.naturalWidth>0,src:i.getAttribute('src'),ini:getComputedStyle(n).display!=='none'?n.textContent:null,
      w:r.width,h:r.height,radius:cs.borderRadius,center:Math.abs((r.left+r.right)/2-innerWidth/2),vis:document.getElementById('homeWelcome').classList.contains('active'),
      logoInWelcome:!!document.querySelector('#homeWelcome img.home-logo'),broken:i.getAttribute('src')&&i.naturalWidth===0&&getComputedStyle(i).display!=='none'}})()""")

with sync_playwright() as p:
    # ── 1. Acceso al portal CX ──
    b,pg,errs=page(p,None)
    L=logo(pg)
    chk('acceso: logotipo cargado desde la URL directa de Google Drive (constante CX_LOGO_URL)',L['src']==DRIVE and pg.evaluate("CX_LOGO_URL")==DRIVE and L['complete'] and L['nw']>0,L)
    chk('acceso: es exactamente el logotipo oficial (1723×801, mismo archivo)',(L['nw'],L['nh'])==(1723,801) and hashlib.sha256(PNG).hexdigest()=='aef770f6fa0ad5340d8d2c890998bba1985e9ca0d5dc5661e63b2e89537a2910',(L['nw'],L['nh']))
    chk('acceso: proporción original conservada (ancho/alto = 1723/801)',abs(L['w']/L['h']-1723/801)<0.02,(L['w'],L['h']))
    im=Image.open(LOGO); chk('acceso: PNG con transparencia (canal alfa) sin fondo añadido',im.mode=='RGBA' and im.getextrema()[3][0]==0 and pg.evaluate("getComputedStyle(authLogo).backgroundColor") in ('rgba(0, 0, 0, 0)','transparent'))
    chk('acceso: texto exacto «Acceso restringido a usuarios autorizados.»',pg.evaluate("document.querySelector('#authScreen .auth-note').textContent")=='Acceso restringido a usuarios autorizados.' and 'Acceso exclusivo' not in pg.evaluate("document.body.textContent"))
    chk('acceso: título y botón de Google sin cambios',pg.evaluate("document.querySelector('#authScreen .home-title').textContent")=='Acceso al portal CX' and pg.evaluate("getComputedStyle(authGoogleBtn).display")!='none')
    pg.screenshot(path=os.path.join(FIX,'cx_acceso_escritorio.png'))
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300); L=logo(pg)
    chk('acceso móvil: logotipo dentro de la pantalla, proporción conservada y sin desbordamiento',L['left']>=0 and L['right']<=L['vw'] and L['w']<=0.6*L['vw']+1 and abs(L['w']/L['h']-1723/801)<0.02 and pg.evaluate("document.documentElement.scrollWidth<=innerWidth"),L)
    pg.screenshot(path=os.path.join(FIX,'cx_acceso_movil.png'))
    chk('acceso: sin errores de JavaScript',not errs,errs)
    b.close()
    b,pg,errs=page(p,None,drive='blocked'); L=logo(pg)
    chk('Drive no disponible: se muestra la copia integrada del mismo logotipo (sin imagen rota)',L['src'].startswith('data:image/png;base64,') and (L['nw'],L['nh'])==(1723,801),{k:L[k] for k in ('nw','nh')})
    b.close()

    # ── 2. Bienvenida personalizada ──
    b,pg,errs=page(p,ANA); W=welcome(pg)
    chk('bienvenida: se muestra al iniciar sesión, sin el logotipo de la empresa',W['vis'] and not W['logoInWelcome'],W)
    chk('bienvenida: fotografía de perfil de Google (avatar_url) del usuario autenticado',W['imgShown'] and W['src']=='https://lh3.googleusercontent.com/a/ana-foto' and W['ini'] is None,W)
    chk('bienvenida: saludo «Bienvenido, [nombre]» con full_name',W['title']=='Bienvenido, Ana Pérez Gómez',W['title'])
    chk('bienvenida: fotografía circular, centrada y de tamaño profesional',W['radius']=='50%' and W['w']==W['h']==120 and W['center']<2,W)
    chk('bienvenida: la foto no envía el referer (avatares de Google)',pg.evaluate("welcomeAvatarImg.referrerPolicy")=='no-referrer')
    pg.screenshot(path=os.path.join(FIX,'cx_bienvenida_foto.png'))
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300); W=welcome(pg)
    chk('bienvenida móvil: avatar circular de 96 px, centrado y sin desbordamiento',W['w']==W['h']==96 and W['center']<2 and pg.evaluate("document.documentElement.scrollWidth<=innerWidth"),W)
    pg.screenshot(path=os.path.join(FIX,'cx_bienvenida_movil.png'))
    # Cerrar sesión: vuelve al acceso y no queda información de la persona anterior
    pg.evaluate("authSignOut()"); pg.wait_for_timeout(1500)
    pg.wait_for_function("document.getElementById('authScreen').classList.contains('active')",timeout=8000)
    chk('cerrar sesión: vuelve a «Acceso al portal CX» con el logotipo oficial',pg.evaluate("document.getElementById('authScreen').classList.contains('active') && !authIsAuthorized()") and logo(pg)['nw']==1723)
    chk('cerrar sesión: el saludo y la foto de la persona anterior se borran',pg.evaluate("welcomeTitle.textContent")=='Bienvenido' and not pg.evaluate("welcomeAvatarImg.getAttribute('src')"))
    chk('bienvenida y cierre de sesión: sin errores de JavaScript',not errs,errs)
    b.close()
    b,pg,errs=page(p,LUIS); W=welcome(pg)
    chk('sin fotografía ni nombre en Google: iniciales y nombre legible derivados del correo',W['title']=='Bienvenido, Luis User' and W['ini']=='LU' and not W['imgShown'] and not W['broken'],W)
    pg.screenshot(path=os.path.join(FIX,'cx_bienvenida_iniciales.png'))
    b.close()
    b,pg,errs=page(p,MAR); pg.wait_for_timeout(500); W=welcome(pg)
    chk('foto que no carga (404): se muestran las iniciales, sin imagen rota; nombre desde «name»',W['title']=='Bienvenido, Mar Díaz' and W['ini']=='MD' and not W['imgShown'] and not W['broken'],W)
    b.close()
    b,pg,errs=page(p,SOFI); W=welcome(pg)
    chk('metadatos en la identidad de Google: nombre y foto de identity_data',W['title']=='Bienvenido, Sofía Ramírez' and W['imgShown'] and W['src'].endswith('sofi-foto'),W)
    b.close()
    b,pg,errs=page(p,SA); W=welcome(pg)
    chk('cada persona ve sus propios datos (SuperAdministrador: «Vladimir Zepahua Luna», VL)',W['title']=='Bienvenido, Vladimir Zepahua Luna' and W['ini']=='VL',W)
    chk('rol y correo de la sesión sin cambios (cuenta en el menú principal)',pg.evaluate("[document.querySelector('#homeMenu .auth-user-mail').textContent,document.querySelector('#homeMenu .auth-user-role').textContent]")==['vladimirzepahua@tecnomotum.com','SuperAdministrador'])
    b.close()
    b,pg,errs=page(p,None)
    r=pg.evaluate("[cxNombreUsuario({}, 'sofia_ramirez2@tecnomotum.com'), cxIniciales(cxNombreUsuario({}, 'sofia_ramirez2@tecnomotum.com')), cxNombreUsuario({full_name:'  María   José  '}, 'x@y'), cxIniciales('Ana')]")
    chk('nombre desde correo con números y separadores, espacios normalizados e iniciales de una palabra',r==['Sofia Ramirez','SR','María José','A'],r)
    b.close()

    # ── 3. «¿Qué quieres realizar?»: mismo logotipo oficial; opciones y navegación sin cambios ──
    def menu_logo(pg): return pg.evaluate("""(()=>{const i=document.getElementById('menuLogo'),r=i.getBoundingClientRect(),q=document.querySelector('#homeMenu .home-question').getBoundingClientRect();
        return {src:i.currentSrc||i.src,nw:i.naturalWidth,nh:i.naturalHeight,w:r.width,h:r.height,center:Math.abs((r.left+r.right)/2-innerWidth/2),above:r.bottom<=q.top,
                left:r.left,right:r.right,vw:innerWidth,cls:i.className,alt:i.alt,old:!!document.querySelector('#homeMenu img[src^="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAYYAAACq"]')}})()""")
    # PR #29: las tarjetas del menú incluyen icono y descripción y el botón de Administrador se rotula «Panel de
    # Administración»; se comparan título, clases, acción y visibilidad (el rótulo del administrador no se compara).
    def menu_opts(pg): return pg.evaluate("[...document.querySelectorAll('#homeMenu .home-menu-btn, #homeMenu .home-admin-btn')].map(x=>(x.classList.contains('home-admin-btn')?'[admin]':((x.querySelector('.hm-t')||x).textContent.trim().replace(/\\s+/g,' ')))+'|'+x.className+'|'+(x.getAttribute('onclick')||'')+'|'+(getComputedStyle(x).display==='none'?'oculto':'visible'))")
    b,pg,errs=page(p,ANA); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(700)
    M=menu_logo(pg); A=logo(pg)
    chk('menú: se muestra después de la bienvenida',pg.evaluate("document.getElementById('homeMenu').classList.contains('active')"))
    chk('menú: logotipo cargado desde la misma URL de Drive (CX_LOGO_URL) con cxAplicarLogo',M['src']==DRIVE and M['src']==A['src'] and (M['nw'],M['nh'])==(1723,801),M)
    chk('menú: el logotipo anterior integrado ya no existe (ni en el menú ni en el archivo)',not M['old'] and 'iVBORw0KGgoAAAANSUhEUgAAAYYAAACq' not in html_now,M['old'])
    chk('menú: mismo tamaño y proporción que en el acceso, centrado y encima de «¿Qué quieres realizar?»',abs(M['w']-180)<1 and abs(M['w']/M['h']-1723/801)<0.02 and M['center']<2 and M['above'] and M['cls']=='home-logo cx-logo' and M['alt']=='MOTUM',M)
    pg.screenshot(path=os.path.join(FIX,'cx_menu_escritorio.png'))
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300); M=menu_logo(pg)
    chk('menú móvil: logotipo dentro de la pantalla, centrado, proporción conservada y sin desbordamiento',M['left']>=0 and M['right']<=M['vw'] and M['w']<=0.6*M['vw']+1 and M['center']<2 and abs(M['w']/M['h']-1723/801)<0.02 and pg.evaluate("document.documentElement.scrollWidth<=innerWidth"),M)
    pg.screenshot(path=os.path.join(FIX,'cx_menu_movil.png'))
    pg.set_viewport_size({'width':1366,'height':900}); pg.wait_for_timeout(200)
    W=welcome(pg)
    chk('bienvenida personalizada sin cambios (foto, saludo, sin logotipo)',W['title']=='Bienvenido, Ana Pérez Gómez' and W['imgShown'] and not W['logoInWelcome'],W)
    cur=menu_opts(pg)
    pg.evaluate("homeOpenModule('reno')"); pg.wait_for_timeout(700)
    nav=pg.evaluate("document.getElementById('tab-reno').classList.contains('active')")
    chk('menú: la navegación a un módulo sigue funcionando',nav)
    chk('menú: sin errores de JavaScript',not errs,errs)
    b.close()
    b,pg,errs=page(p,ANA,drive='blocked'); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(700)
    M=menu_logo(pg); A=logo(pg)
    chk('Drive no disponible: acceso y menú muestran la copia integrada del mismo logotipo (sin imagen rota)',M['src'].startswith('data:image/png;base64,') and M['src']==A['src'] and (M['nw'],M['nh'])==(1723,801)==(A['nw'],A['nh']),{k:M[k] for k in ('nw','nh')})
    b.close()
    if BASE and os.path.exists(BASE):
        b,pg,errs=page(p,ANA,html_path=BASE); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(700)
        base=menu_opts(pg); b.close()
        # Único cambio intencional respecto de main: «Identificar accesorios instalados» habilitado (módulo de accesorios).
        ACC_ON="Identificar accesorios instalados|home-menu-btn active-option|homeOpenModule('acc')|visible"
        base_adj=[ACC_ON if o.startswith('Identificar accesorios instalados|') else o for o in base]
        chk('menú «¿Qué quieres realizar?»: opciones, clases, acciones y visibilidad idénticas a main (salvo accesorios habilitado)',cur==base_adj,(cur,base))
        chk('menú: «Identificar accesorios instalados» habilitado y abre su módulo',ACC_ON in cur and sum(o.startswith('Identificar accesorios instalados|') for o in base)==1,cur)
    else:
        print('SKIP menú idéntico a main (falta la versión de referencia)')

ok=sum(1 for x in res if x); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res)-ok}  SKIP: {0 if BASE and os.path.exists(BASE) else 1}  (total ejecutadas: {len(res)})")
sys.exit(0 if ok==len(res) else 1)
