"""Catálogo «Identificar IMEI de las Unidades» centralizado en Supabase.
IMPORTANTE: Supabase se sustituye por una simulación local (tests/mock_supabase.js) que reproduce la RLS
y las RPC de supabase/migrations/20261209_catalogo_imei.sql. Estas pruebas validan la interfaz y su
integración; NO son una validación de seguridad del servidor real. La seguridad real se verifica con
supabase/tests/20261209_catalogo_imei_verificacion.sql en el proyecto de Supabase.
Uso: TZ=UTC python tests/imei_catalogo_test.py [ruta_index.html]"""
import sys,os,json
from playwright.sync_api import sync_playwright
from openpyxl import Workbook
from harness import new_page,HTML_DEFAULT,FIX,auth_mock,SUPERADMIN
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
G={'provider':'google','providers':['google']}
def U(i,email): return {'id':f'00000000-0000-0000-0000-{i:012d}','email':email,'app_metadata':G}
SA=SUPERADMIN; ADM=U(2,'ana.admin@tecnomotum.com'); USR=U(3,'luis.user@tecnomotum.com')
def row(u,role,active=True): return {'email':u['email'],'auth_user_id':u['id'],'role':role,'is_active':active}
USERS={'sa':row(SA,'superadmin'),'adm':row(ADM,'admin'),'usr':row(USR,'user')}

# Catálogo publicado inicial: 2,600 registros (más de 1,000), con ID e IMEI repetidos y ceros a la izquierda.
def seed_rows(n=2600):
    out=[]
    for i in range(1,n+1):
        uid=f'U-{(i-1)//2+1:04d}'                    # cada ID aparece 2 veces
        imei=str(352094081200000+((i-1)%1300))      # cada IMEI aparece 2 veces
        out.append([uid,f'VT-{i%7}',imei])
    out[9]=['00045','MX-ZERO','0861230000000001']
    return out
SEED={'fileName':'catalogo_imei_dic.xlsx','updatedBy':'ana.admin@tecnomotum.com','updatedAt':'2026-12-01T15:30:00Z','rows':seed_rows()}

def page(p,user,**extra):
    cons=[]; b,pg,errs=new_page(p,HTML,auth=auth_mock(user,dict(USERS),**extra),console=cons); return b,pg,errs,cons
def to_menu(pg):
    # Desde la bienvenida → menú; desde un módulo o el panel → «Volver al menú» (homeReturn)
    if pg.evaluate("document.getElementById('appRoot').classList.contains('show')"): pg.evaluate("homeReturn()")
    else: pg.evaluate("homeGoToMenu()")
    pg.wait_for_timeout(500)
def open_imei(pg):
    to_menu(pg); pg.evaluate("homeOpenModule('imei')")
    pg.wait_for_function("(()=>{const f=document.getElementById('imeiFInfo');return !/Cargando/.test(f.textContent)})()",timeout=15000)
    pg.wait_for_timeout(300)
def open_admin(pg):
    to_menu(pg); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1500)
def selects(pg): return pg.evaluate("__sbCalls.filter(c=>c.fn==='imeiSelect').map(c=>c.q)")
def rpcs(pg): return pg.evaluate("__sbCalls.filter(c=>c.fn==='rpc' && /imei/.test(c.name)).map(c=>c.name.replace('posicion_uptime_imei_',''))")
def store(pg): return pg.evaluate("JSON.parse(localStorage.getItem('sb-mock-imei')||'null')")
def pub(st):
    v=[x for x in st['versions'] if x['status']=='published']
    return (v[0],st['records'][v[0]['id']]) if v else (None,[])
def stats(pg): return pg.evaluate("document.getElementById('imeiStats').textContent.trim()")
def table_rows(pg): return pg.evaluate("[...document.querySelectorAll('#imeiTbody tr')].map(tr=>[...tr.cells].map(td=>td.textContent.trim()))")
def amsg(pg): return pg.evaluate("(()=>{const m=document.getElementById('imeiAdminMsg');return m.classList.contains('show')?[m.classList.contains('ok')?'ok':'err',m.textContent]:null})()")
def card(pg): return pg.evaluate("[document.getElementById('maestroStatus-imei').textContent.trim(),[...document.querySelectorAll('#maestroMeta-imei .maestro-meta-item')].map(e=>e.textContent.trim()),getComputedStyle(document.getElementById('maestroDelBtn-imei')).display]")
def confirm(pg,yes=True):
    pg.wait_for_selector('#umConfirmBg.show',timeout=3000)
    t=pg.evaluate("[umConfirmTitle.textContent,umConfirmText.textContent]")
    pg.click('#umConfirmYes' if yes else '#umConfirmNo'); pg.wait_for_timeout(900); return t
def audit(pg): return pg.evaluate("[...document.querySelectorAll('#auditTbody tr')].map(tr=>[...tr.cells].slice(1).map(td=>td.textContent.trim()))")
def upload(pg,path,wait=True):
    pg.set_input_files('#maestroInput-imei',path)
    if wait: pg.wait_for_function("!_imeiAdminBusy",timeout=20000); pg.wait_for_timeout(600)

def make_xlsx(name,header,rows,fmt=None):
    wb=Workbook(); ws=wb.active; ws.append(header)
    for r in rows: ws.append(r)
    if fmt:
        for (cell,f) in fmt: ws[cell].number_format=f
    path=os.path.join(FIX,name); wb.save(path); return path
# Excel válido: 2,345 registros + 2 filas vacías; IMEI numéricos de 15 dígitos (como número),
# ID con ceros a la izquierda (texto y número con formato 00000), duplicados de ID e IMEI.
up_rows=[]
for i in range(1,2346):
    up_rows.append([f'E-{(i-1)//3+1:04d}', f'MOD-{i%5}', 352094081234000+(i%800)])
up_rows[0]=['00077','MX-1',352094081234567]
up_rows[1]=[45,'MX-2',352094081234567]          # número con formato 00000 → '00045'
up_rows[2]=['E-0001','MX-3','8612300000000001234']
up_rows.insert(100,[None,None,None]); up_rows.insert(500,['','',''])
XLSX_OK=make_xlsx('imei_carga_ok.xlsx',['ID','Modelo','IMEI'],up_rows,fmt=[('A3','00000')])
XLSX_SMALL=make_xlsx('imei_carga_reemplazo.xlsx',[' id ','MODELO','Imei'],[['R-1','N1','111'],['R-1','N1','111'],['R-2','N2','222']])
XLSX_BAD=make_xlsx('imei_sin_modelo.xlsx',['ID','Equipo','IMEI'],[['A','B','1']])
XLSX_EMPTY=make_xlsx('imei_vacio.xlsx',['ID','Modelo','IMEI'],[])

with sync_playwright() as p:
    # ── 1. Módulo IMEI (rol user): lee el catálogo central completo por páginas ──
    b,pg,errs,cons=page(p,USR,imeiCatalog=SEED); open_imei(pg)
    q=selects(pg)
    chk('módulo: consulta la tabla central por páginas de 1,000 (sin limitarse a los primeros 1,000)',[x['range'] for x in q]==[[0,999],[1000,1999],[2000,2999]] and all(x['order']==['row_num',True] and x['filters'][0][0]=='version_id' for x in q),q)
    chk('módulo: recupera los 2,600 registros, con ID e IMEI repetidos',pg.evaluate("_imeiData.length")==2600 and pg.evaluate("_imeiData.filter(r=>r.id==='U-0001').length")==2,pg.evaluate("_imeiData.length"))
    chk('módulo: contador de resultados',stats(pg)=='2600 registros totales',stats(pg))
    fi=pg.evaluate("[imeiFName.textContent,imeiFInfo.textContent]")
    chk('módulo: archivo, cantidad, fecha y administrador del catálogo central',fi[0]=='catalogo_imei_dic.xlsx' and fi[1].startswith('2,600 registros · Actualizado 01/12/2026') and fi[1].endswith('por ana.admin@tecnomotum.com'),fi)
    chk('módulo: sin aviso de catálogo vacío ni errores',pg.evaluate("getComputedStyle(imeiNoDataBanner).display==='none' && getComputedStyle(imeiErrBox).display==='none' && imeiDash.style.display==='block'"))
    r1=table_rows(pg)
    chk('paginación: 50 registros por página, orden por ID',len(r1)==50 and r1[0][0]=='00045' and r1[1][0]=='U-0001',r1[:3])
    pinfo=pg.evaluate("document.querySelector('.imei-page-info').textContent")
    chk('paginación: 52 páginas',pinfo.startswith('Pág. 1 / 52') and 'Registros 1–50 de 2600' in pinfo,pinfo)
    pg.evaluate("imeiGoPage(52)"); pg.wait_for_timeout(200)
    chk('paginación: última página con los registros 2551–2600',len(table_rows(pg))==50 and 'Registros 2551–2600 de 2600' in pg.evaluate("document.querySelector('.imei-page-info').textContent"))
    pg.fill('#imeiSearch','u-0007'); pg.wait_for_timeout(300)
    chk('búsqueda por ID (sin distinguir mayúsculas)',[r[0] for r in table_rows(pg)]==['U-0007','U-0007'] and stats(pg)=='2 coincidencias de 2600 registros',(table_rows(pg),stats(pg)))
    chk('búsqueda: resaltado de la coincidencia',pg.evaluate("document.querySelectorAll('#imeiTbody mark.imei-hl').length")==2)
    pg.fill('#imeiSearch','mx-zero'); pg.wait_for_timeout(300)
    chk('búsqueda por Modelo',table_rows(pg)==[['00045','MX-ZERO','0861230000000001']],table_rows(pg))
    pg.fill('#imeiSearch','352094081200005'); pg.wait_for_timeout(300)
    chk('búsqueda por IMEI (IMEI repetido en 2 registros)',len(table_rows(pg))==2 and all(r[2]=='352094081200005' for r in table_rows(pg)),table_rows(pg))
    pg.fill('#imeiSearch','no-existe-xyz'); pg.wait_for_timeout(300)
    chk('búsqueda sin resultados: mensaje y contador en 0',pg.evaluate("imeiTbody.textContent").strip().startswith('Sin resultados') and stats(pg)=='0 coincidencias de 2600 registros')
    pg.fill('#imeiSearch',''); pg.wait_for_timeout(300)
    pg.click('#imeiTable th[data-col="imei"]'); pg.wait_for_timeout(200); pg.click('#imeiTable th[data-col="imei"]'); pg.wait_for_timeout(300)
    r2=table_rows(pg)
    chk('ordenamiento por IMEI descendente',pg.evaluate("document.querySelector('#imeiTable th[data-col=imei]').classList.contains('desc')") and r2[0][2]=='0861230000000001' and r2[1][2]=='352094081201299',r2[:2])
    pg.click('#imeiTable th[data-col="modelo"]'); pg.wait_for_timeout(300)
    chk('ordenamiento por Modelo ascendente',table_rows(pg)[0][1]=='MX-ZERO' or table_rows(pg)[0][1].startswith('VT-0'),table_rows(pg)[0])
    chk('módulo (user): sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 2. Mismo catálogo para cualquier usuario autorizado (admin y SuperAdministrador) ──
    same=[]
    for u in (ADM,SA):
        b,pg,errs,cons=page(p,u,imeiCatalog=SEED); open_imei(pg)
        same.append((pg.evaluate("_imeiData.length"),pg.evaluate("JSON.stringify(_imeiData.slice(0,5))"),stats(pg))); b.close()
    chk('admin y SuperAdministrador consultan exactamente el mismo catálogo central',same[0]==same[1] and same[0][0]==2600,same)

    # ── 3. Servidor con límite de filas menor que la página (max-rows=400) ──
    b,pg,errs,cons=page(p,USR,imeiCatalog=SEED,imeiMaxRows=400); open_imei(pg)
    chk('paginación de API robusta: con max-rows=400 también recupera los 2,600',pg.evaluate("_imeiData.length")==2600 and len(selects(pg))==7,(pg.evaluate("_imeiData.length"),len(selects(pg))))
    b.close()

    # ── 4. Estados: vacío, error de red, no instalado, cambio durante la lectura ──
    b,pg,errs,cons=page(p,USR); open_imei(pg)
    chk('catálogo vacío: aviso «Sin datos disponibles», sin tabla ni error',pg.evaluate("getComputedStyle(imeiNoDataBanner).display!=='none' && imeiDash.style.display==='none' && getComputedStyle(imeiErrBox).display==='none'") and selects(pg)==[])
    b.close()
    b,pg,errs,cons=page(p,USR,imeiCatalog=SEED,imeiReadError=True); open_imei(pg)
    chk('error de conexión: mensaje visible y sin datos parciales',pg.evaluate("getComputedStyle(imeiErrBox).display==='flex' && imeiDash.style.display==='none' && _imeiData.length===0") and 'No se pudo conectar con Supabase' in pg.evaluate("imeiErrMsg.textContent"),pg.evaluate("imeiErrMsg.textContent"))
    b.close()
    b,pg,errs,cons=page(p,USR,imeiMissing=True); open_imei(pg)
    chk('migración no instalada: mensaje claro',pg.evaluate("imeiErrMsg.textContent").startswith('El catálogo IMEI centralizado no está instalado en Supabase') and pg.evaluate("getComputedStyle(imeiErrBox).display")=='flex',pg.evaluate("imeiErrMsg.textContent"))
    b.close()
    b,pg,errs,cons=page(p,USR,imeiCatalog=SEED,imeiMutateDuringRead=True); open_imei(pg)
    chk('catálogo reemplazado durante la lectura: reintenta y muestra el catálogo nuevo completo (sin mezclar)',pg.evaluate("_imeiData.length")==2 and pg.evaluate("imeiFName.textContent")=='nuevo_durante_lectura.xlsx',(pg.evaluate("_imeiData.length"),pg.evaluate("imeiFName.textContent")))
    b.close()

    # ── 5. Panel de Administrador: metadatos centrales ──
    b,pg,errs,cons=page(p,ADM,imeiCatalog=SEED); open_admin(pg)
    c=card(pg)
    chk('tarjeta IMEI: metadatos del catálogo central (archivo, registros, fecha, administrador)',c[0]=='Carga correcta' and c[1][0]=='catalogo_imei_dic.xlsxArchivo' and c[1][1]=='2,600Registros' and c[1][2].startswith('01/12/2026') and c[1][3]=='ana.admin@tecnomotum.comUsuario' and c[2]!='none',c)
    chk('estadísticas del panel incluyen el catálogo central',pg.evaluate("[adminStatFiles.textContent,adminStatRecords.textContent]")==['1','2,600'],pg.evaluate("[adminStatFiles.textContent,adminStatRecords.textContent]"))
    chk('sin aviso de migración cuando el catálogo central tiene datos',pg.evaluate("getComputedStyle(imeiMigrateBox).display")=='none')

    # ── 6. Carga de Excel: validación, texto, carga por etapas y publicación ──
    upload(pg,XLSX_OK)
    st=store(pg); v,recs=pub(st)
    calls=rpcs(pg)
    chk('carga: begin → 3 bloques → publish (carga por etapas), verificación y relectura de metadatos',calls[-7:]==['begin_upload','append_rows','append_rows','append_rows','publish','catalog_info','catalog_info'],calls)
    chk('carga: 2,345 registros publicados (filas vacías omitidas, duplicados conservados)',v and v['expected_records']==2345 and len(recs)==2345 and v['file_name']=='imei_carga_ok.xlsx' and v['uploaded_by_email']==ADM['email'] and v['source']=='excel',v)
    chk('texto: IMEI numérico de 15 dígitos sin notación científica',recs[0]['imei']=='352094081234567' and not any('E+' in r['imei'] for r in recs),recs[0])
    chk('texto: ceros a la izquierda (texto y número con formato 00000) e IMEI de 19 dígitos',[recs[0]['unit_id'],recs[1]['unit_id'],recs[2]['imei']]==['00077','00045','8612300000000001234'],recs[:3])
    chk('duplicados: ID e IMEI repetidos se conservan',sum(1 for r in recs if r['imei']=='352094081234567')>=2 and sum(1 for r in recs if r['unit_id']=='E-0002')==3)
    chk('carga: sin cargas pendientes en el servidor',[x['status'] for x in st['versions']]==['published'])
    m=amsg(pg)
    chk('carga: resultado y cantidad de registros',m and m[0]=='ok' and '2,345 registros de imei_carga_ok.xlsx' in m[1] and 'Se omitieron 2 filas vacías' in m[1],m)
    chk('carga: tarjeta y auditoría actualizadas',card(pg)[1][1]=='2,345Registros' and audit(pg)[0][:4]==['IMEI de Unidades','imei_carga_ok.xlsx','2,345','Correcto'],(card(pg),audit(pg)[:1]))

    # ── 7. Errores de carga: el catálogo anterior se conserva íntegro ──
    before=pub(store(pg)); n_before=len([c for c in rpcs(pg) if c!='catalog_info'])
    upload(pg,XLSX_BAD)
    m=amsg(pg)
    chk('columnas faltantes: rechazo sin llamar a Supabase',m and m[0]=='err' and 'Columnas faltantes: Modelo' in m[1] and n_before==len([c for c in rpcs(pg) if c!='catalog_info']),(m,rpcs(pg)[-3:]))
    upload(pg,XLSX_EMPTY)
    chk('archivo sin registros: rechazo',amsg(pg) and amsg(pg)[0]=='err' and pub(store(pg))==before,amsg(pg))
    chk('errores de validación registrados en la auditoría',[r[3] for r in audit(pg)[:2]]==['Error','Error'],audit(pg)[:2])
    chk('tras errores de validación el catálogo no cambia',pub(store(pg))==before)
    b.close()
    for fail,label in ((('append',2),'falla de red en el 2.º bloque'),(('publish',1),'falla al publicar'),(('begin',1),'falla al iniciar')):
        b,pg,errs,cons=page(p,ADM,imeiCatalog=SEED,imeiFail={'rpc':fail[0],'call':fail[1]}); open_admin(pg)
        before=pub(store(pg)); upload(pg,XLSX_OK); st=store(pg)
        m=amsg(pg); calls=rpcs(pg)
        chk(f'{label}: mensaje de error y catálogo anterior íntegro (2,600)',m and m[0]=='err' and 'No se pudo conectar' in m[1] and pub(st)==before and len(pub(st)[1])==2600,(m,len(pub(st)[1])))
        chk(f'{label}: la carga parcial se descarta (sin staging)',[x['status'] for x in st['versions']]==['published'] and (fail[0]=='begin' or calls[-2:]==['discard_upload','catalog_info']),(calls[-3:],[x['status'] for x in st['versions']]))
        b.close()
    b,pg,errs,cons=page(p,USR,imeiCatalog=SEED);
    r=pg.evaluate("imeiCatUpload([{id:'A',modelo:'B',imei:'C'}],'x.xlsx','excel').then(()=>'ok',e=>imeiCatErrorText(e))")
    chk('rol user: el servidor rechaza la carga (PU_NOT_AUTHORIZED)',r.startswith('Tu cuenta no tiene permisos') and len(pub(store(pg))[1])==2600,r)
    r=pg.evaluate("authClient().rpc('posicion_uptime_imei_delete_catalog').then(r=>r.error&&r.error.message)")
    chk('rol user: el servidor rechaza la eliminación',r=='PU_NOT_AUTHORIZED' and len(pub(store(pg))[1])==2600,r)
    b.close()

    # ── 8. Reemplazo y eliminación por el SuperAdministrador ──
    b,pg,errs,cons=page(p,SA,imeiCatalog=SEED); open_admin(pg)
    upload(pg,XLSX_SMALL)
    st=store(pg); v,recs=pub(st)
    chk('reemplazo: encabezados con espacios/mayúsculas aceptados y catálogo sustituido',v['file_name']=='imei_carga_reemplazo.xlsx' and [(r['unit_id'],r['imei']) for r in recs]==[('R-1','111'),('R-1','111'),('R-2','222')] and len(st['versions'])==1,recs)
    open_imei(pg)
    chk('reemplazo: el módulo muestra el catálogo nuevo',pg.evaluate("_imeiData.length")==3 and stats(pg)=='3 registros totales')
    open_admin(pg)
    pg.click('#maestroDelBtn-imei'); t=confirm(pg,yes=False)
    chk('eliminar: confirmación con archivo y registros; cancelar no elimina',t[0]=='Eliminar catálogo IMEI' and 'imei_carga_reemplazo.xlsx, 3 registros' in t[1] and len(pub(store(pg))[1])==3,t)
    pg.click('#maestroDelBtn-imei'); confirm(pg)
    st=store(pg)
    chk('eliminar: se ejecuta en Supabase (RPC) y el catálogo queda vacío',rpcs(pg)[-2:]==['delete_catalog','catalog_info'] and st['versions']==[] ,(rpcs(pg)[-3:],st))
    chk('eliminar: tarjeta sin archivo, mensaje y auditoría',card(pg)[0]=='Sin archivo cargado' and amsg(pg)==['ok','Catálogo IMEI eliminado de Supabase (3 registros).'] and audit(pg)[0][3]=='Eliminado',(card(pg),amsg(pg),audit(pg)[:1]))
    open_imei(pg)
    chk('eliminar: el módulo muestra «Sin datos disponibles»',pg.evaluate("getComputedStyle(imeiNoDataBanner).display!=='none' && imeiDash.style.display==='none'"))
    chk('administración: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 9. Migración desde IndexedDB (versión anterior) ──
    LOCAL=[{'ID':f'L-{i:04d}','Modelo':f'ML-{i%3}','IMEI':str(866000000000000+i)} for i in range(1,1201)]
    LOCAL[0]['IMEI']='3.52094E+14'; LOCAL[5]['ID']='L-0005'   # IMEI dañado por la versión anterior; ID repetido
    def seed_local(pg,rows=LOCAL,fname='imei_local_nov.xlsx'):
        pg.evaluate("""async ([rows,fname])=>{const db=await adminDbReady();await db.data_imei.clear();
            await db.data_imei.bulkAdd(rows.map(r=>Object.assign({mid:'imei'},r)));
            await db.maestros.put({modulo:'imei',fileName:fname,records:rows.length,uploadedAt:'2026-11-20T10:00:00Z',uploadedBy:'Administrador',status:'ok',error:null});}""",[rows,fname])
    def local_count(pg): return pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_imei.count(),db.maestros.get('imei')])).then(([n,m])=>[n,!!m])")
    b,pg,errs,cons=page(p,ADM); seed_local(pg); open_admin(pg)
    box=pg.evaluate("[getComputedStyle(imeiMigrateBox).display,imeiMigrateBox.textContent]")
    chk('migración: aviso con nombre de archivo y cantidad cuando el central está vacío',box[0]!='none' and 'imei_local_nov.xlsx' in box[1] and '1,200' in box[1],box)
    chk('migración: advierte IMEI en notación científica heredados',"1 IMEI está en notación científica" in box[1],box[1])
    chk('migración: la tarjeta local no se muestra como «Carga correcta» (el central está vacío)',card(pg)[0]=='Sin archivo cargado' and pg.evaluate("adminStatFiles.textContent")=='0',card(pg))
    pg.click('#imeiMigrateBtn'); t=confirm(pg,yes=False)
    chk('migración: requiere confirmación explícita (archivo y registros); cancelar no migra',t[0]=='Migrar catálogo IMEI a Supabase' and 'imei_local_nov.xlsx' in t[1] and '1,200 registros' in t[1] and store(pg)['versions']==[] and local_count(pg)==[1200,True],t)
    pg.click('#imeiMigrateBtn'); confirm(pg); pg.wait_for_function("!_imeiAdminBusy",timeout=20000); pg.wait_for_timeout(600)
    st=store(pg); v,recs=pub(st)
    chk('migración: 1,200 registros publicados en Supabase con origen «migracion_local»',v and v['source']=='migracion_local' and v['file_name']=='imei_local_nov.xlsx' and len(recs)==1200 and recs[1]['unit_id']=='L-0002' and recs[5]['unit_id']=='L-0005',v)
    cl=rpcs(pg); ip=cl.index('publish')
    chk('migración: datos locales eliminados tras publicar y volver a verificar en Supabase',local_count(pg)==[0,False] and cl[ip+1:ip+2]==['catalog_info'],(local_count(pg),cl[ip-1:]))
    m=amsg(pg)
    chk('migración: mensaje de resultado, tarjeta y auditoría',m and m[0]=='ok' and 'Migración completada: 1,200 registros' in m[1] and card(pg)[1][1]=='1,200Registros' and audit(pg)[0][:4]==['IMEI de Unidades','imei_local_nov.xlsx (migración local)','1,200','Correcto'] and pg.evaluate("getComputedStyle(imeiMigrateBox).display")=='none',(m,card(pg),audit(pg)[:1]))
    chk('migración: sin errores de JavaScript',not errs,errs)
    b.close()
    b,pg,errs,cons=page(p,ADM,imeiFail={'rpc':'append','call':1}); seed_local(pg); open_admin(pg)
    pg.click('#imeiMigrateBtn'); confirm(pg); pg.wait_for_function("!_imeiAdminBusy",timeout=20000); pg.wait_for_timeout(600)
    m=amsg(pg)
    chk('migración fallida: datos locales conservados, catálogo central vacío y mensaje',m and m[0]=='err' and 'Los datos locales se conservaron' in m[1] and local_count(pg)==[1200,True] and store(pg)['versions']==[] and pg.evaluate("getComputedStyle(imeiMigrateBox).display")!='none',(m,local_count(pg)))
    b.close()
    # ── 9b. Carga de Excel con un catálogo local heredado en IndexedDB ──
    def seed_reno(pg):
        pg.evaluate("""async ()=>{const db=await adminDbReady();await db.data_reno.clear();await db.data_acc.clear();
            await db.data_reno.bulkAdd([{mid:'reno',ID:'1',Unidad:'U1'},{mid:'reno',ID:'2',Unidad:'U2'}]);
            await db.data_acc.bulkAdd([{mid:'acc',ID:'9',Unidad:'U9'}]);
            await db.maestros.put({modulo:'reno',fileName:'reno_local.xlsx',records:2,uploadedAt:'2026-11-20T10:00:00Z',uploadedBy:'Administrador',status:'ok',error:null});
            await db.maestros.put({modulo:'acc',fileName:'acc_local.xlsx',records:1,uploadedAt:'2026-11-20T10:00:00Z',uploadedBy:'Administrador',status:'ok',error:null});}""")
    def others(pg): return pg.evaluate("""adminDbReady().then(db=>Promise.all([db.data_reno.count(),db.data_acc.count(),db.maestros.get('reno'),db.maestros.get('acc')]))
        .then(([r,a,mr,ma])=>[r,a,mr&&mr.fileName,ma&&ma.fileName])""")
    OTHERS=[2,1,'reno_local.xlsx','acc_local.xlsx']
    b,pg,errs,cons=page(p,ADM,imeiCatalog=SEED); seed_local(pg); seed_reno(pg); open_admin(pg)
    chk('carga con datos locales previos: estado inicial (IMEI local 1,200 y Renovaciones/Accesorios locales)',local_count(pg)==[1200,True] and others(pg)==OTHERS,(local_count(pg),others(pg)))
    upload(pg,XLSX_SMALL)
    cl=rpcs(pg); ip=len(cl)-1-cl[::-1].index('publish')
    chk('carga exitosa: catálogo central publicado (3 registros)',len(pub(store(pg))[1])==3 and amsg(pg)[0]=='ok',amsg(pg))
    chk('carga exitosa: se verifica la publicación en Supabase antes de limpiar',cl[ip+1:ip+2]==['catalog_info'],cl[ip-1:])
    chk('carga exitosa: IMEI heredado eliminado de IndexedDB (data_imei y metadatos «imei»)',local_count(pg)==[0,False],local_count(pg))
    chk('carga exitosa: data_reno, data_acc y sus metadatos intactos',others(pg)==OTHERS,others(pg))
    pg.click('#maestroDelBtn-imei'); confirm(pg)
    chk('tras eliminar el catálogo central ya no se ofrece migrar datos locales desactualizados',store(pg)['versions']==[] and pg.evaluate("getComputedStyle(imeiMigrateBox).display")=='none',pg.evaluate("imeiMigrateBox.textContent"))
    chk('carga con datos locales: sin errores de JavaScript',not errs,errs)
    b.close()
    for fail,label in ((('append',2),'falla de red en el 2.º bloque'),(('publish',1),'falla al publicar'),(('begin',1),'falla al iniciar')):
        b,pg,errs,cons=page(p,ADM,imeiCatalog=SEED,imeiFail={'rpc':fail[0],'call':fail[1]}); seed_local(pg); seed_reno(pg); open_admin(pg)
        upload(pg,XLSX_OK)   # 2,345 registros: 3 bloques
        chk(f'carga fallida ({label}): datos IMEI locales conservados íntegros',local_count(pg)==[1200,True] and pg.evaluate("adminDbReady().then(db=>db.data_imei.toArray()).then(a=>a[1].ID+'|'+a[1].IMEI)")=='L-0002|866000000000002' and amsg(pg)[0]=='err',(local_count(pg),amsg(pg)))
        chk(f'carga fallida ({label}): catálogo central y Renovaciones/Accesorios sin cambios',len(pub(store(pg))[1])==2600 and others(pg)==OTHERS,(len(pub(store(pg))[1]),others(pg)))
        b.close()
    # Publicación correcta pero la comprobación posterior en Supabase falla → no se limpia el local
    b,pg,errs,cons=page(p,ADM,imeiCatalog=SEED,imeiFail={'rpc':'info','call':2}); seed_local(pg); open_admin(pg)
    upload(pg,XLSX_SMALL)
    chk('publicación sin confirmación posterior: la carga central se informa correcta pero el IMEI local se conserva',len(pub(store(pg))[1])==3 and amsg(pg)[0]=='ok' and local_count(pg)==[1200,True],(amsg(pg),local_count(pg)))
    b.close()
    b,pg,errs,cons=page(p,ADM,imeiCatalog=SEED); seed_local(pg); open_admin(pg)
    chk('migración: no se ofrece si el catálogo central ya tiene datos (local intacto)',pg.evaluate("getComputedStyle(imeiMigrateBox).display")=='none' and local_count(pg)==[1200,True])
    b.close()
    b,pg,errs,cons=page(p,ADM); open_admin(pg)
    chk('sin datos locales ni centrales: sin aviso de migración; se puede cargar el Excel',pg.evaluate("getComputedStyle(imeiMigrateBox).display")=='none' and card(pg)[0]=='Sin archivo cargado')
    upload(pg,XLSX_SMALL)
    chk('sin datos locales: carga de Excel desde Archivos Maestros',len(pub(store(pg))[1])==3)
    # ── 10. Renovaciones y Accesorios siguen en IndexedDB, sin llamar al catálogo IMEI ──
    reno=make_xlsx('reno_simple.xlsx',['ID','Unidad','Fecha','Tipo'],[['1','U1','2026-01-01','A']])
    n0=len(rpcs(pg))
    pg.set_input_files('#maestroInput-reno',reno); pg.wait_for_timeout(1500)
    loc=pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_reno.count(),db.maestros.get('reno')])).then(([n,m])=>[n,m&&m.status])")
    chk('Renovaciones: carga local sin cambios y sin RPC del catálogo IMEI',loc==[1,'ok'] and all(x=='catalog_info' for x in rpcs(pg)[n0:]) and pg.evaluate("document.getElementById('maestroStatus-reno').textContent.trim()")=='Carga correcta',(loc,rpcs(pg)[n0:]))
    chk('Renovaciones: tarjeta conserva «Administrador» como usuario',pg.evaluate("[...document.querySelectorAll('#maestroMeta-reno .maestro-meta-item')].map(e=>e.textContent.trim())[3]")=='AdministradorUsuario')
    pg.set_viewport_size({'width':1366,'height':900}); pg.evaluate("document.getElementById('maestroCard-imei').scrollIntoView({block:'center'})"); pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(FIX,'imei_admin_card.png'))
    b.close()
    b,pg,errs,cons=page(p,ADM); seed_local(pg); open_admin(pg)
    pg.set_viewport_size({'width':1366,'height':900}); pg.evaluate("document.getElementById('maestroCard-imei').scrollIntoView({block:'center'})"); pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(FIX,'imei_admin_migracion.png'))
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300)
    chk('móvil: la tarjeta IMEI con el aviso de migración no desborda',pg.evaluate("(()=>{const c=document.getElementById('maestroCard-imei').getBoundingClientRect();return c.right<=window.innerWidth+1})()"))
    b.close()
    b,pg,errs,cons=page(p,USR,imeiCatalog=SEED); open_imei(pg)
    pg.set_viewport_size({'width':1366,'height':900}); pg.wait_for_timeout(300); pg.screenshot(path=os.path.join(FIX,'imei_modulo.png'))
    b.close()

ok=sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res)-ok}  SKIP: 0  (total ejecutadas: {len(res)})")
sys.exit(0 if ok==len(res) else 1)
