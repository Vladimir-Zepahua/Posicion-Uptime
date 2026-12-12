"""Identificar accesorios instalados: volumen REAL (Reporte de dispositivos por unidad.xlsx, 80,181 registros × 17 columnas).
El Excel real contiene datos de clientes y NO se versiona: se toma de UT_ACC_REAL o de tests/fixtures/accesorios_real.xlsx
(carpeta ignorada por git). Si no existe, todas las pruebas se reportan como SKIP.
Supabase simulado (tests/mock_supabase.js). La referencia de valores originales se obtiene con tests/accesorios_xlsx_a_ndjson.js
(mismas reglas de lectura que el navegador, en Node). Mide la lectura en Web Worker, el bloqueo del hilo principal, la
publicación por bloques de 200 con un statement timeout en el envío 351 y una respuesta perdida, la reanudación tras una
interrupción persistente, la consulta y la exportación de todos los registros filtrados.
Tarda varios minutos. Uso: python tests/accesorios_volumen_test.py [ruta_index.html]"""
import sys,os,time,json,subprocess,collections
from playwright.sync_api import sync_playwright
from openpyxl import load_workbook
from harness import HTML_DEFAULT,FIX,auth_mock,SUPERADMIN,route
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
HERE=os.path.dirname(os.path.abspath(__file__))
REAL=os.environ.get('UT_ACC_REAL',os.path.join(FIX,'accesorios_real.xlsx'))
N=80181
CHECKS=24
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:600])
if not os.path.exists(REAL):
    print(f'SKIP volumen real: no existe {REAL} (Excel real no versionado)')
    print(f"\nRESUMEN  PASS: 0  FAIL: 0  SKIP: {CHECKS}  (total ejecutadas: 0)"); sys.exit(0)

G={'provider':'google','providers':['google']}
ADM={'id':'00000000-0000-0000-0000-000000000002','email':'ana.admin@tecnomotum.com','app_metadata':G}
USERS={'sa':{'email':SUPERADMIN['email'],'auth_user_id':SUPERADMIN['id'],'role':'superadmin','is_active':True},
       'adm':{'email':ADM['email'],'auth_user_id':ADM['id'],'role':'admin','is_active':True}}
NDJ=os.path.join(FIX,'accesorios_real.ndjson')
LIBS=os.environ.get('UT_LIBS','')
if not os.path.exists(NDJ) or os.path.getmtime(NDJ)<os.path.getmtime(REAL):
    env=dict(os.environ); env['NODE_PATH']=LIBS or env.get('NODE_PATH','')
    subprocess.run(['node',os.path.join(HERE,'accesorios_xlsx_a_ndjson.js'),REAL,NDJ],check=True,env=env)
REF=[json.loads(l)['c'] for l in open(NDJ,encoding='utf-8') if l.strip()]
def page(p,user,**extra):
    b=p.chromium.launch(); pg=b.new_page(timezone_id='America/Mexico_City',viewport={'width':1366,'height':900},accept_downloads=True); errs=[]
    pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.route('**/*',lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__='+json.dumps(auth_mock(user,dict(USERS),**extra))+';')
    pg.goto('file://'+os.path.abspath(HTML)); pg.wait_for_timeout(800)
    pg.wait_for_function("window.authState && authState.ready",timeout=8000)
    return b,pg,errs
def lag_probe(pg):
    pg.evaluate("""()=>{window.__lag=0;let last=performance.now();clearInterval(window.__lagT);
      window.__lagT=setInterval(()=>{const n=performance.now();__lag=Math.max(__lag,n-last-50);last=n},50);}""")
def admin(pg): pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(400); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1200)
def select(pg): pg.set_input_files('#acInput',REAL); pg.wait_for_function("acSelState.textContent!=='Validando...'",timeout=600000)
def publish(pg):
    pg.click('#acPublishBtn'); pg.wait_for_selector('#umConfirmBg.show',timeout=5000)
    t=pg.evaluate("[umConfirmTitle.textContent,umConfirmText.textContent]"); pg.click('#umConfirmYes')
    pg.wait_for_function("!_acBusy",timeout=900000); return t
def stored(pg):
    return pg.evaluate("""(()=>{const s=window.__acMem,l=s.lotes.find(x=>x.estado==='publicado'),r=s.reg[l.id];
      const u=new Set(r.map(x=>x.fila));let mn=1e9,mx=0;r.forEach(x=>{if(x.fila<mn)mn=x.fila;if(x.fila>mx)mx=x.fila});
      return [l.archivo,r.length,u.size,mn,mx,l.clientes,l.pos_habilitada,l.pos_deshabilitada,s.lotes.length]})()""")
def same_as_excel(pg):
    return pg.evaluate("(ref)=>{const s=window.__acMem,l=s.lotes.find(x=>x.estado==='publicado'),r=s.reg[l.id].slice().sort((a,b)=>a.fila-b.fila);let bad=0;r.forEach((x,i)=>{if(JSON.stringify(x.campos)!==JSON.stringify(ref[i]))bad++});return bad}",REF)

cli=set(r[0].strip() for r in REF if r[0].strip()); hab=sum(1 for r in REF if r[4].strip().lower()=='true'); des=sum(1 for r in REF if r[4].strip().lower()=='false')
combos=collections.Counter((r[0].strip(),r[2].strip()) for r in REF if r[2].strip()); rep=sum(1 for v in combos.values() if v>1)
raw=collections.Counter((r[0],r[2]) for r in REF); rep_raw=sum(1 for v in raw.values() if v>1)
print(f'   referencia: {len(REF):,} registros, {len(cli):,} clientes, {hab:,} habilitada, {des:,} deshabilitada, {rep} combinaciones cliente-económico repetidas (sin espacios exteriores ni económicos vacíos; {rep_raw} comparando el texto exacto)')
with sync_playwright() as p:
    # ── A) Lectura real + timeout en el envío 351 + respuesta perdida en el 360 ──
    PREV={'file':'version_anterior.xlsx','rows':[['9','PREVIA','P','1','true']+['NOT FOUND SENSOR']*12]*3}
    b,pg,errs=page(p,ADM,accesorios=PREV,acFail={'rpc':'agregar','call':351,'times':1,'code':'57014','message':'canceling statement due to statement timeout'},acLost={'rpc':'agregar','call':360})
    admin(pg); pg.evaluate("AC.upload.delaysMs=[20,20,20,20,20,20,20,20]")
    lag_probe(pg); t=time.time(); pg.set_input_files('#acInput',REAL); first=pg.evaluate("acSelState.textContent")
    pg.wait_for_function("acSelState.textContent!=='Validando...'",timeout=600000); dv=time.time()-t; lag=pg.evaluate("Math.round(__lag)")
    print(f'   lectura y validación del Excel real: {dv:.1f} s; mayor bloqueo del hilo principal {lag} ms')
    chk('estado «Validando...» inmediato',first=='Validando...')
    chk('Excel real: 80,181 registros, Válido',pg.evaluate("[acSelRecs.textContent,acSelState.textContent]")==['80,181 registros','Válido'],pg.evaluate("[acSelRecs.textContent,acSelState.textContent]"))
    L=pg.evaluate("[...document.querySelectorAll('#acSummaryAdmin li')].map(l=>l.textContent)")
    chk('validación: 17 encabezados, 2,456 clientes y posición',L[1]=='Encabezados: los 17 campos esperados.' and L[2]==f'Clientes identificados: {len(cli):,}.' and L[3]==f'Posición: {hab:,} habilitada · {des:,} deshabilitada.' and len(cli)==2456,L[:4])
    chk(f'advertencia de {rep} combinaciones cliente-económico repetidas (se conservan)',any(f'{rep} combinaciones cliente-económico' in x for x in L) and rep==268,L)
    chk('la lectura no bloquea la interfaz (Web Worker): pausa máxima < 1,000 ms',lag<1000 and pg.evaluate("!!_acWorker && !_acWorkerOff"),lag)
    lag_probe(pg); t=time.time(); publish(pg); dp=time.time()-t
    d=pg.evaluate("[...document.querySelectorAll('#acDiag li')].map(l=>[l.className,l.textContent.slice(l.querySelector('span').textContent.length+1)])")
    print(f'   publicación (simulada): {dp:.1f} s; mayor bloqueo {pg.evaluate("Math.round(__lag)")} ms')
    chk('timeout en el envío 351 (registros 70,001–70,200): código 57014, bloque reducido y reintento',any(c=='warn' and x.startswith('Envío 351 · registros 70,001–70,200 (200) · ') and 'código 57014' in x and x.endswith('con bloques de 100.') for c,x in d),d[:3])
    chk('respuesta perdida: avance consultado en Supabase',any('Avance consultado en Supabase' in x for _,x in d),d)
    f=pg.evaluate("(()=>{const m=new Map();__sbCalls.filter(x=>/accesorios_agregar/.test(x.name)).forEach(x=>x.params.p_registros.forEach(r=>m.set(r.n,(m.get(r.n)||0)+1)));let dup=0;m.forEach(v=>{if(v>1)dup++});return [m.size,dup]})()")
    chk('cada registro enviado una vez salvo el bloque del timeout (no guardado): 80,181 filas, 200 reenviadas',f==[N,200],f)
    st=stored(pg)
    chk('versión publicada: 80,181 filas únicas 1..80,181, 2,456 clientes, posición y un solo lote',st==['accesorios_real.xlsx',N,N,1,N,len(cli),hab,des,1],st)
    bad=same_as_excel(pg)
    chk('los 80,181 registros publicados son idénticos al Excel (17 valores originales, en orden)',bad==0,bad)
    chk('publicación: la interfaz sigue respondiendo (pausa máxima < 1,000 ms)',pg.evaluate("__lag")<1000,pg.evaluate("Math.round(__lag)"))
    # Consulta y exportación sobre el volumen real
    pg.evaluate("homeReturn()"); pg.wait_for_timeout(400); pg.click("button.home-menu-btn:has-text('Identificar accesorios instalados')")
    pg.wait_for_function("document.querySelectorAll('#acResults .ac-res').length===20",timeout=60000)
    k=pg.evaluate("[...document.querySelectorAll('#acKpis .ac-kpi b')].map(x=>x.textContent)")
    chk('consulta: 20 tarjetas en el DOM e indicadores del catálogo completo',k==['80,181','2,456',f'{hab:,}',f'{des:,}'],k)
    pg.select_option('#acAccesorio','panico_md'); pg.select_option('#acEstado','no_instalado'); pg.wait_for_timeout(300)
    pg.wait_for_function("![...document.querySelectorAll('#tab-acc .sk')].some(e=>e.offsetParent) && acDash.getAttribute('aria-busy')!=='true'",timeout=60000)
    exp=sum(1 for r in REF if r[12].rsplit(',',1)[-1].strip().lower()=='no instalado')
    tot=pg.evaluate("_ac.data.total")
    chk(f'filtro Pánico Main Device · No instalado = {exp:,} registros (referencia calculada del Excel)',tot==exp,(tot,exp))
    pg.evaluate("AC.exportChunk=5000"); n0=len(pg.evaluate("__sbCalls")); t=time.time()
    with pg.expect_download(timeout=600000) as dl: pg.click('#acExportBtn')
    pg.wait_for_function("!_ac.exporting",timeout=600000)
    path=os.path.join(FIX,'descarga_volumen_filtrado.xlsx'); dl.value.save_as(path)
    wb=load_workbook(path,read_only=True); rr=[r[0] for r in wb['Resultados'].iter_rows(min_row=2,values_only=True)]
    chk('exportación filtrada: todos los registros filtrados, en orden',len(rr)==exp and rr==sorted(rr) and len(set(rr))==exp,(len(rr),exp))
    print(f'   exportación filtrada: {len(rr):,} registros en {time.time()-t:.1f} s')
    for k_ in ('Accesorio','Estado'): pg.select_option('#ac'+k_,'todos')
    pg.wait_for_timeout(300); pg.wait_for_function("![...document.querySelectorAll('#tab-acc .sk')].some(e=>e.offsetParent) && acDash.getAttribute('aria-busy')!=='true'",timeout=60000)
    lag_probe(pg); t=time.time()
    with pg.expect_download(timeout=900000) as dl: pg.click('#acExportBtn')
    pg.wait_for_function("!_ac.exporting",timeout=900000); de=time.time()-t
    path=os.path.join(FIX,'descarga_volumen_completo.xlsx'); dl.value.save_as(path)
    blocks=pg.evaluate(f"__sbCalls.slice({n0}).filter(c=>/accesorios_exportar/.test(c.name) && c.params.p_accesorio==='todos').length")
    wb=load_workbook(path,read_only=True)
    det=list(wb['Detalle técnico'].iter_rows(min_row=2,values_only=True)); rs=dict((r[0],r[1]) for r in wb['Resumen'].iter_rows(values_only=True))
    print(f'   exportación completa: {len(det):,} registros, {blocks} bloques, {de:.1f} s, {os.path.getsize(path)/1e6:.1f} MB; mayor bloqueo {pg.evaluate("Math.round(__lag)")} ms')
    chk('exportación completa: 80,181 registros en 17 bloques de hasta 5,000',len(det)==N and blocks==17,(len(det),blocks))
    chk('Detalle técnico idéntico al Excel original (valores como texto)',all(tuple('' if v is None else v for v in r[1:])==tuple(REF[i]) for i,r in enumerate(det)) if len(det)==N else False)
    chk('Resumen con la cantidad exportada',rs.get('Registros exportados')==N,rs.get('Registros exportados'))
    chk('la exportación no bloquea la interfaz (XLSX en Web Worker): pausa máxima < 1,500 ms',pg.evaluate("__lag")<1500,pg.evaluate("Math.round(__lag)"))
    chk('volumen: sin errores de JavaScript',not errs,errs)
    b.close()
    # ── B) Interrupción persistente desde el envío 351 y reanudación ──
    b,pg,errs=page(p,ADM,accesorios=PREV,acFail={'rpc':'agregar','call':351,'times':100000,'code':'57014','message':'canceling statement due to statement timeout'})
    admin(pg); pg.evaluate("AC.upload.delaysMs=[10,10,10,10,10,10,10,10]"); select(pg); publish(pg)
    msg=pg.evaluate("document.getElementById('acAdminMsg').textContent")
    chk('interrupción: se conservan 70,000 registros guardados y la versión anterior sigue publicada',msg.startswith('La carga se interrumpió') and 'Se conservan 70,000 de 80,181 registros guardados' in msg and pg.evaluate("window.__acMem.lotes.find(x=>x.estado==='publicado').archivo")=='version_anterior.xlsx',msg)
    pg.evaluate("window.__SB_MOCK__.acFail=null; _acSel=null; _acPend=null; acDiagReset(); acAdminMsg(''); adminLoadState()"); pg.wait_for_timeout(800)
    select(pg); n0=len(pg.evaluate("__sbCalls")); t=time.time(); ct=publish(pg)
    sent=pg.evaluate(f"(()=>{{const c=__sbCalls.slice({n0}).filter(x=>/accesorios_agregar/.test(x.name));const f=c.flatMap(x=>x.params.p_registros.map(r=>r.n));return [f.length,f[0],f[f.length-1],new Set(f).size,__sbCalls.slice({n0}).some(x=>/accesorios_iniciar/.test(x.name))]}})()")
    print(f'   reanudación: {time.time()-t:.1f} s')
    chk('reanudación desde el registro 70,001: solo los 10,181 pendientes, sin iniciar otra carga',ct[0]=='Reanudar publicación' and sent==[10181,70001,N,10181,False],(ct[0],sent))
    st=stored(pg)
    chk('reanudación completa: 80,181 filas únicas, un solo lote',st==['accesorios_real.xlsx',N,N,1,N,len(cli),hab,des,1],st)
    chk('reanudación: registros idénticos al Excel',same_as_excel(pg)==0)
    b.close()

ok=sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res)-ok}  SKIP: 0  (total ejecutadas: {len(res)})")
sys.exit(0 if ok==len(res) else 1)
