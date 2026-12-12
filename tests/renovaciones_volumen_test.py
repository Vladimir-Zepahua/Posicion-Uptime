"""Identificar renovaciones: volumen real (106,015 registros × 62 columnas, 104,715 fechas y 1,300 sin fecha).
Supabase simulado (tests/mock_supabase.js); datos sintéticos generados en tests/fixtures (no se versionan).
Mide la lectura en Web Worker, el bloqueo del hilo principal, la publicación por bloques de 200 y la consulta, y prueba
la carga reanudable: statement timeout en el envío 351 (registros 70,001–70,200), respuesta perdida, interrupción
persistente y reanudación sin duplicados, con la versión anterior disponible hasta publicar.
Tarda varios minutos. Uso: python tests/renovaciones_volumen_test.py [ruta_index.html]"""
import sys,os,time,datetime,json
from playwright.sync_api import sync_playwright
from openpyxl import Workbook
from harness import HTML_DEFAULT,FIX,auth_mock,SUPERADMIN,route
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:600])
G={'provider':'google','providers':['google']}
ADM={'id':'00000000-0000-0000-0000-000000000002','email':'ana.admin@tecnomotum.com','app_metadata':G}
USERS={'sa':{'email':SUPERADMIN['email'],'auth_user_id':SUPERADMIN['id'],'role':'superadmin','is_active':True},
       'adm':{'email':ADM['email'],'auth_user_id':ADM['id'],'role':'admin','is_active':True}}
H=['ID externo','Nombre de la Suscripcion','ID BS','RFC Facturacion','Flota Plataforma','Razon Social Facturacion','Base Facturacion',
   'ID Cliente ERP','ID Cliente Plataforma','Cliente Padre','Tipo de Suscripcion','Estatus Suscripcion','Tipo de Baja','Fecha de Ejecucion',
   'Dias sin Instalar (PRUEBA)','Fecha de Activacion Plataforma','Fecha de Baja','Fecha de Renovacion','Fecha de Activacion CTS',
   'Fecha de Suspension','Fecha de Nueva Instalacion','Demos','Clasificacion Finanzas','Canal Cliente','Clasificacion','CTS',
   'Sensor de Temperatura','Plataforma','Clon','Meses Activo (Formula)','Homologacion Suscripcion','Articulo de Suscripcion',
   'Serial Dispositivo','Identificador Almacen','Serial Core','Precio','Porcentaje Descuento','Facturable','Estatus Direccion',
   'Pago Aseguradora (12 Meses)','Proxima Facturacion','Dashcam','Satelital','Asset ID','Economico','Comentarios','Contrato/Anexo',
   'Plazo','Control BS (Formula)','Meses del Plazo (Formula)','Fecha de Vencimiento (Formula)','Estado de Vencimiento (Formula)',
   'Fecha de Ultima Validacion','Dealer Asignado','VIN','Placas','Telefono','Tipo de Vehiculo','Marca de Vehiculo','Modelo de Vehiculo',
   'Año Modelo de Vehiculo','Orden de Venta (PRUEBA)']
assert len(H)==62
N=106015; SIN=1300
def gen(path):
    if os.path.exists(path): return path
    wb=Workbook(write_only=True); ws=wb.create_sheet('ListadeBaseSuscripcionesV')
    ws.append(H)
    base=datetime.datetime(2024,1,1)
    for i in range(1,N+1):
        r=[f'VALOR {k}-{i%97}' for k in range(62)]
        r[0]=f'SUSADSHIS{i:06d}'; r[1]=f'ESUS{i}'; r[2]=str(i); r[4]=f'FLOTA {i%3000}'; r[5]=f'RAZÓN SOCIAL {i%3000} SA DE CV'
        r[9]=f'CLIENTE PADRE {i%900}'; r[11]='BAJA' if i%4==0 else 'ACTIVA'; r[32]=str(352094080000000+i) if i%3==0 else f'{i:08d}'
        r[43]=str(100000+i); r[44]=f'ECO-{i%20000}'; r[54]=f'3ALFCYCS{i:09d}'; r[55]=f'PL{i%50000}'; r[45]=f'Comentario {i}'
        r[50]=None if i<=SIN else base+datetime.timedelta(days=(i*37)%1460)
        r[15]=base+datetime.timedelta(days=i%700)
        ws.append(r)
    wb.save(path); return path

def page(p,user,**extra):
    b=p.chromium.launch(); pg=b.new_page(timezone_id='America/Mexico_City',viewport={'width':1366,'height':900}); errs=[]
    pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.route('**/*',lambda r: route(r) if r.request.url.startswith('https://') else r.continue_())
    pg.add_init_script('window.__SB_MOCK__='+json.dumps(auth_mock(user,dict(USERS),**extra))+';')
    pg.goto('file://'+os.path.abspath(HTML)); pg.wait_for_timeout(800)
    pg.wait_for_function("window.authState && authState.ready",timeout=8000)
    return b,pg,errs
def lag_probe(pg):
    pg.evaluate("""()=>{window.__lag=0;let last=performance.now();clearInterval(window.__lagT);
      window.__lagT=setInterval(()=>{const n=performance.now();__lag=Math.max(__lag,n-last-50);last=n},50);}""")

t0=time.time(); F=gen(os.path.join(FIX,'rn_volumen_106015.xlsx'))
print(f'   archivo: {os.path.getsize(F)/1e6:.1f} MB (generado o reutilizado en {time.time()-t0:.0f} s)')
with sync_playwright() as p:
    b,pg,errs=page(p,ADM)
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(400); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1200)
    lag_probe(pg)
    t=time.time(); pg.set_input_files('#rnInput',F)
    first=pg.evaluate("rnSelState.textContent")
    pg.wait_for_function("rnSelState.textContent!=='Validando...'",timeout=600000)
    dv=time.time()-t; lag=pg.evaluate("Math.round(__lag)")
    print(f'   lectura y validación: {dv:.1f} s; mayor bloqueo del hilo principal {lag} ms')
    chk('estado «Validando...» inmediato',first=='Validando...')
    chk('106,015 registros: Válido',pg.evaluate("[rnSelRecs.textContent,rnSelState.textContent]")==['106,015 registros','Válido'],pg.evaluate("[rnSelRecs.textContent,rnSelState.textContent]"))
    tx=pg.evaluate("[...document.querySelectorAll('#rnSummaryAdmin li')].map(l=>l.textContent)")
    chk('104,715 fechas de vencimiento y 1,300 registros sin fecha',tx[1]=='Fechas de vencimiento disponibles: 104,715.' and tx[2].startswith('Registros sin fecha de vencimiento: 1,300'),tx[:3])
    chk('la lectura no bloquea la interfaz (Web Worker): pausa máxima < 1,000 ms',lag<1000,lag)
    chk('se usó el Web Worker',pg.evaluate("!!_rnWorker && !_rnWorkerOff"))
    lag_probe(pg)
    t=time.time(); pg.click('#rnPublishBtn'); pg.wait_for_selector('#umConfirmBg.show',timeout=5000); pg.click('#umConfirmYes')
    pg.wait_for_function("!_rnBusy",timeout=900000); dp=time.time()-t
    calls=pg.evaluate("__sbCalls.filter(c=>/renovaciones_agregar/.test(c.name)).map(c=>c.params.p_registros.length)")
    st=pg.evaluate("(()=>{const s=window.__rnMem,l=s.lotes.find(x=>x.estado==='publicado');return [l.registros,l.con_fecha,s.reg[l.id].length,s.reg[l.id].filter(r=>r.f).length,s.reg[l.id][1400].campos.length]})()")
    print(f'   publicación (simulada): {dp:.1f} s; {len(calls)} bloques; mayor bloqueo {pg.evaluate("Math.round(__lag)")} ms')
    chk('publicación por bloques de 200: 531 llamadas, máximo 200 y último bloque de 15',len(calls)==531 and max(calls)==200 and calls[:530]==[200]*530 and calls[-1]==15 and sum(calls)==N,(len(calls),max(calls) if calls else 0,calls[-1:] ))
    filas=pg.evaluate("(()=>{let k=0,ok=true;for(const c of __sbCalls)if(/renovaciones_agregar/.test(c.name))for(const r of c.params.p_registros){if(r.n!==++k)ok=false}return [ok,k]})()")
    chk('filas numeradas 1..106,015 en orden, sin huecos ni repetidos',filas==[True,N],filas)
    chk('versión publicada completa: 106,015 registros, 104,715 fechas, 62 campos',st==[N,N-SIN,N,N-SIN,62],st)
    chk('publicación: la interfaz sigue respondiendo (pausa máxima < 1,000 ms)',pg.evaluate("__lag")<1000,pg.evaluate("Math.round(__lag)"))
    pg.evaluate("homeReturn()"); pg.wait_for_timeout(500)
    pg.click("button.home-menu-btn:has-text('Identificar renovaciones')")
    pg.wait_for_function("document.querySelectorAll('#rnResults .rn-card').length===20",timeout=60000)
    k=pg.evaluate("Object.fromEntries([...document.querySelectorAll('#rnSummary .rn-kpi')].map(b=>[b.dataset.estado,b.querySelector('b').textContent]))")
    chk('consulta del catálogo completo: 20 tarjetas y resumen sin doble conteo',k['todos']=='106,015' and sum(int(k[x].replace(',','')) for x in ('vencida','hoy','vigente','sin_fecha'))==N and k['sin_fecha']=='1,300',k)
    big=pg.evaluate("__sbCalls.filter(c=>/renovaciones_buscar/.test(c.name)).every(c=>c.params.p_por_pagina===20)")
    chk('cada consulta pide solo una página de 20 al servidor',big)
    pg.fill('#rnSearch','352094080001'); pg.wait_for_timeout(500)
    pg.wait_for_function("![...document.querySelectorAll('#tab-reno .sk')].some(e=>e.offsetParent) && rnDash.getAttribute('aria-busy')!=='true'",timeout=60000)
    chk('búsqueda de IMEI en 106,015 registros',pg.evaluate("rnStats.textContent").startswith('Mostrando 1–') and 'Serial Dispositivo (IMEI)' in pg.evaluate("rnResults.textContent"),pg.evaluate("rnStats.textContent"))
    chk('volumen: sin errores de JavaScript',not errs,errs)
    b.close()
    # ── Carga reanudable con el volumen real ──
    PREV={'file':'version_anterior.xlsx','rows':[{'c':['PREV-'+str(i)]+['']*61,'f':'2027-01-01'} for i in range(1,4)]}
    def stored(pg):
        return pg.evaluate("""(()=>{const s=window.__rnMem,l=s.lotes.find(x=>x.estado==='publicado'),r=s.reg[l.id];
          const u=new Set(r.map(x=>x.fila));let mn=1e9,mx=0;r.forEach(x=>{if(x.fila<mn)mn=x.fila;if(x.fila>mx)mx=x.fila});
          return [l.archivo,r.length,u.size,mn,mx,r.filter(x=>x.f).length,r.filter(x=>!x.f).length,s.lotes.length]})()""")
    def diag(pg): return pg.evaluate("[...document.querySelectorAll('#rnDiag li')].map(l=>[l.className,l.textContent.slice(l.querySelector('span').textContent.length+1)])")
    def prev_total(pg): return pg.evaluate("authClient().rpc('posicion_uptime_renovaciones_buscar',{p_texto:'',p_campo:'todos',p_hoy:'2026-12-10',p_estado:'todos',p_pagina:1,p_por_pagina:20}).then(r=>[r.data.total, (r.data.registros[0]||{campos:['']}).campos[0]])")
    def admin_select(pg):
        pg.set_input_files('#rnInput',F); pg.wait_for_function("rnSelState.textContent!=='Validando...'",timeout=600000)
    # A) Timeout real en el envío 351 y respuesta perdida en el envío 360: se completa sola
    b,pg,errs=page(p,ADM,renovaciones=PREV,rnFail={'rpc':'agregar','call':351,'times':1,'code':'57014','message':'canceling statement due to statement timeout'},rnLost={'rpc':'agregar','call':360})
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(400); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1200)
    pg.evaluate("RN.upload.delaysMs=[20,20,20,20,20,20,20,20]")
    admin_select(pg); t=time.time()
    pg.click('#rnPublishBtn'); pg.wait_for_selector('#umConfirmBg.show',timeout=5000); pg.click('#umConfirmYes')
    pg.wait_for_function("!_rnBusy",timeout=900000); d=diag(pg)
    print(f'   carga con timeout y respuesta perdida: {time.time()-t:.1f} s')
    chk('timeout real en el envío 351 (registros 70,001–70,200): código 57014, bloque reducido y reintento',any(c=='warn' and x.startswith('Envío 351 · registros 70,001–70,200 (200) · ') and 'código 57014 · canceling statement due to statement timeout · reintento 1 de 8' in x and x.endswith('con bloques de 100.') for c,x in d),d[:4])
    chk('respuesta perdida en el envío 360: avance recuperado consultando Supabase',any(x.startswith('Avance consultado en Supabase: ') and 'registros guardados; se continúa desde el registro' in x for _,x in d),d)
    filas=pg.evaluate("(()=>{const c=__sbCalls.filter(x=>/renovaciones_agregar/.test(x.name));const m=new Map();c.forEach(x=>x.params.p_registros.forEach(r=>m.set(r.n,(m.get(r.n)||0)+1)));let dup=0;m.forEach((v,k)=>{if(v>1)dup++});return [m.size,dup]})()")
    chk('cada registro se envió una vez salvo el bloque del timeout (no guardado): 106,015 filas, 200 reenviadas',filas==[N,200],filas)
    st=stored(pg)
    chk('publicación completa sin duplicados: 106,015 filas únicas (1..106,015), 104,715 fechas y 1,300 sin fecha',st==['rn_volumen_106015.xlsx',N,N,1,N,N-SIN,SIN,1],st)
    chk('mensaje de versión publicada',pg.evaluate("document.getElementById('rnAdminMsg').textContent")=='Versión publicada: rn_volumen_106015.xlsx (106,015 registros).')
    chk('timeout y respuesta perdida: sin errores de JavaScript',not errs,errs)
    b.close()
    # B) Interrupción persistente desde el envío 351: avance y versión anterior conservados; reanudación sin duplicados
    b,pg,errs=page(p,ADM,renovaciones=PREV,rnFail={'rpc':'agregar','call':351,'times':100000,'code':'57014','message':'canceling statement due to statement timeout'})
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(400); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1200)
    pg.evaluate("RN.upload.delaysMs=[10,10,10,10,10,10,10,10]")
    admin_select(pg)
    pg.click('#rnPublishBtn'); pg.wait_for_selector('#umConfirmBg.show',timeout=5000); pg.click('#umConfirmYes')
    pg.wait_for_function("!_rnBusy",timeout=900000)
    msg=pg.evaluate("document.getElementById('rnAdminMsg').textContent")
    chk('interrupción en el registro 70,001: se conservan 70,000 registros guardados, sin descartar',msg.startswith('La carga se interrumpió') and 'Se conservan 70,000 de 106,015 registros guardados en Supabase y la versión publicada no cambió' in msg and
        not pg.evaluate("__sbCalls.some(c=>/renovaciones_descartar/.test(c.name))"),msg)
    chk('durante la interrupción la versión anterior sigue disponible',prev_total(pg)==[3,'PREV-1'],prev_total(pg))
    chk('el panel indica que se puede reanudar',('70,000 de 106,015 registros guardados' in pg.evaluate("rnPendBox.textContent")) and pg.evaluate("rnPublishBtn.textContent")=='⇪ Reanudar publicación',pg.evaluate("rnPendBox.textContent"))
    # Nueva sesión: estado del navegador reiniciado, mismo archivo, fallos resueltos
    pg.evaluate("window.__SB_MOCK__.rnFail=null; _rnSel=null; _rnPend=null; _rnDiag=[]; rnRenderDiag(); rnAdminMsg(''); adminLoadState()"); pg.wait_for_timeout(800)
    chk('nueva sesión: la carga interrumpida se recupera desde Supabase',pg.evaluate("getComputedStyle(rnPendBox).display")!='none' and '70,000 de 106,015' in pg.evaluate("rnPendBox.textContent"))
    admin_select(pg)
    n0=len(pg.evaluate("__sbCalls")); t=time.time()
    pg.click('#rnPublishBtn'); pg.wait_for_selector('#umConfirmBg.show',timeout=5000)
    ct=pg.evaluate("[umConfirmTitle.textContent,umConfirmText.textContent]"); pg.click('#umConfirmYes')
    pg.wait_for_function("!_rnBusy",timeout=900000)
    print(f'   reanudación: {time.time()-t:.1f} s')
    chk('confirmación de reanudación desde el registro 70,001',ct[0]=='Reanudar publicación' and '70,000 registros ya guardados' in ct[1] and 'desde el registro 70,001' in ct[1],ct)
    sent=pg.evaluate(f"(()=>{{const c=__sbCalls.slice({n0}).filter(x=>/renovaciones_agregar/.test(x.name));const f=c.flatMap(x=>x.params.p_registros.map(r=>r.n));return [c.length,f.length,f[0],f[f.length-1],new Set(f).size, __sbCalls.slice({n0}).some(x=>/renovaciones_iniciar/.test(x.name))]}})()")
    chk('reanudación: solo se envían los 36,015 registros pendientes (70,001–106,015), sin iniciar otro lote',sent==[181,36015,70001,N,36015,False],sent)
    st=stored(pg)
    chk('reanudación completa sin duplicados: 106,015 filas únicas, 104,715 fechas y 1,300 sin fecha; un solo lote',st==['rn_volumen_106015.xlsx',N,N,1,N,N-SIN,SIN,1],st)
    chk('la versión anterior se sustituyó solo al publicar correctamente',prev_total(pg)[0]==N)
    chk('interrupción y reanudación: sin errores de JavaScript',not errs,errs)
    b.close()
    # Sin Web Worker: misma validación en el hilo principal (respaldo)
    b,pg,errs=page(p,ADM)
    pg.add_init_script("window.__RN_NO_WORKER=true")
    pg.evaluate("window.__RN_NO_WORKER=true"); pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(400); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1200)
    pg.set_input_files('#rnInput',os.path.join(FIX,'rn_base_2500.xlsx') if os.path.exists(os.path.join(FIX,'rn_base_2500.xlsx')) else F)
    pg.wait_for_function("rnSelState.textContent!=='Validando...'",timeout=600000)
    chk('sin Web Worker: validación completa en el hilo principal',pg.evaluate("rnSelState.textContent")=='Válido' and pg.evaluate("_rnWorker")==None)
    b.close()

ok=sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res)-ok}  SKIP: 0  (total ejecutadas: {len(res)})")
sys.exit(0 if ok==len(res) else 1)
