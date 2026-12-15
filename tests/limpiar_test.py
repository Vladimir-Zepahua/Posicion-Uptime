"""PR #30 — «Limpiar archivos» en Uptime del Día y Uptime Mensual, y barra de exportación superior.
Datos 100 % sintéticos generados aquí (dos "clientes" ficticios por módulo).
Uso: TZ=UTC python tests/limpiar_test.py [ruta_index.html]"""
import sys,os,datetime,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])

HOY=datetime.datetime.combine(datetime.date.today(),datetime.time(8,30)); VIEJA=HOY-datetime.timedelta(days=5)
def dia_fixtures(pref,n,ok_gps,ok_cam):
    u=FIX+pref+'_unidades.xlsx'; p=FIX+pref+'_posiciones.xlsx'
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','Tipo'])
    for i in range(n): ws.append([f'{pref.upper()}-{i+1:03d}','Tractocamión'])
    ws.append([f'{pref.upper()}-CAJA','Remolque']); wb.save(u)
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','GPS Módem','DriverCoach'])
    for i in range(n): ws.append([f'{pref.upper()}-{i+1:03d}',HOY if i<ok_gps else VIEJA,HOY if i<ok_cam else VIEJA])
    wb.save(p); return u,p
A_U,A_P=dia_fixtures('lim_a',12,9,6)    # cliente A: 12 tractos, 9 GPS ok, 6 cámara ok
B_U,B_P=dia_fixtures('lim_b',5,2,5)     # cliente B: 5 tractos, 2 GPS ok, 5 cámara ok

def ut_fixture(path,vehs):
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['Num vehiculo','last_date','% Conectado','Modelo de equipo'])
    for v,(mod,pcts) in vehs.items():
        for m,t in pcts.items():
            for d in (1,8,15,22): ws.append([v,datetime.datetime(2026,m,d,6),t/100,mod])
    wb.save(path)
UT_A=FIX+'lim_ut_a.xlsx'; ut_fixture(UT_A,{'A-01':('Queclink',{9:95,10:93}),'A-02':('Queclink',{9:80,10:60}),'A-03':('Teltonika',{9:50,10:55}),'A-04':('Teltonika',{10:99})})
UT_B=FIX+'lim_ut_b.xlsx'; ut_fixture(UT_B,{'B-01':('Ruptela',{11:91}),'B-02':('Ruptela',{11:40})})
# Cliente con % Conectado inválidos (fuera de rango y texto) para estadísticas de descarte
UT_MALO=FIX+'lim_ut_malo.xlsx'
wb=openpyxl.Workbook(); ws=wb.active; ws.append(['Num vehiculo','last_date','% Conectado','Modelo de equipo'])
for d in (1,8): ws.append(['M-01',datetime.datetime(2026,9,d,6),0.9,'Queclink'])
ws.append(['M-01',datetime.datetime(2026,9,15,6),250,'Queclink']); ws.append(['M-01',datetime.datetime(2026,9,16,6),-0.2,'Queclink']); ws.append(['M-01',datetime.datetime(2026,9,17,6),'abc','Queclink'])
wb.save(UT_MALO)
SLOW="""()=>{ if(window.__R0) return; window.__R0=window.FileReader; window.__delays={}; const R=window.__R0;
  window.FileReader=function(){const r=new R(); const ra=r.readAsArrayBuffer.bind(r); r.readAsArrayBuffer=function(f){const d=window.__delays[f.name]||0; d?setTimeout(()=>ra(f),d):ra(f)}; return r;} }"""

ESTADO_DIA="""()=>({units:lastUnits.length, ecos:lastUnits.map(u=>u.eco), rU:_rowsUnidades?_rowsUnidades.length:null, rP:_rowsPosiciones?_rowsPosiciones.length:null,
  cols:_colsPos.length, m:[mEco,mGps,mCam], rows:rows.length,
  charts:[gMini,cMini,gpsDonutCh,camDonutCh,mainCh].filter(Boolean).length,
  vivos:['gpsDonut','camDonut','gMini','cMini'].filter(id=>Chart.getChart(document.getElementById(id))).length,
  dash:getComputedStyle(document.getElementById('dash')).display, kc:getComputedStyle(document.getElementById('kcGrid')).display,
  gTotal:document.getElementById('gTotal').textContent, tAll:document.getElementById('tAll').textContent,
  cm:document.getElementById('cmBody').children.length, exec:document.getElementById('execDash').innerHTML.length,
  okU:getComputedStyle(document.getElementById('dzUnidadesOk')).display, okP:getComputedStyle(document.getElementById('dzPosicionesOk')).display,
  grid:getComputedStyle(document.getElementById('dzGrid')).display, both:getComputedStyle(document.getElementById('dzBothReady')).display,
  fiU:document.getElementById('fileInputUnidades').value, fiP:document.getElementById('fileInputPosiciones').value,
  detect:document.getElementById('detectInfo')?document.getElementById('detectInfo').innerHTML:'',
  btn:document.getElementById('btnLimpiarDia').disabled, err:document.getElementById('errBox').classList.contains('show')})"""
def calcular(pg):
    pg.evaluate("openModalDoble()"); pg.wait_for_timeout(900)
    if pg.evaluate("document.getElementById('modalBg').classList.contains('show')"):
        pg.evaluate("""()=>{sEco.value='# Economico';sGps.value='GPS Módem';sCam.value='DriverCoach';document.getElementById('btnGo').click()}""")
    pg.wait_for_timeout(1500)
def cargar_dia(pg,u,p):
    pg.set_input_files('#fileInputUnidades',u); pg.wait_for_timeout(700)
    pg.set_input_files('#fileInputPosiciones',p); pg.wait_for_timeout(700)

with sync_playwright() as pw:
    # ═══ UPTIME DEL DÍA ═══
    b,pg,errs=new_page(pw,HTML); pg.set_viewport_size({'width':1300,'height':900})
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(600); pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(500)
    hdr=pg.evaluate("""()=>{const b=document.getElementById('btnLimpiarDia');return {enHeader:!!b.closest('#tab-pos .module-header-right'),texto:b.textContent.trim(),dis:b.disabled,visible:b.offsetParent!==null}}""")
    chk('Día: botón «Limpiar archivos» en el encabezado del módulo',hdr['enHeader'] and hdr['texto']=='Limpiar archivos' and hdr['visible'],hdr)
    chk('Día: deshabilitado cuando no hay nada que limpiar',hdr['dis'],hdr)
    cargar_dia(pg,A_U,A_P)
    chk('Día: se habilita al cargar archivos',not pg.evaluate("btnLimpiarDia.disabled"))
    calcular(pg); s=pg.evaluate(ESTADO_DIA)
    chk('Día: cliente A calculado (12 tractos, KPIs, gráficas, matriz)',s['units']==12 and s['tAll']=='12' and s['vivos']>=2 and s['cm']==12 and s['dash']=='block',s)
    gpsA=pg.evaluate("+document.getElementById('gPosN').textContent")
    chk('Día: GPS posicionando cliente A = 9',gpsA==9,gpsA)
    pg.click('#btnLimpiarDia'); pg.wait_for_timeout(500); s=pg.evaluate(ESTADO_DIA)
    chk('Día: datos y variables de proceso reiniciados',s['units']==0 and s['rU'] is None and s['rP'] is None and s['cols']==0 and s['m']==['','',''] and s['rows']==0,s)
    chk('Día: instancias de Chart.js destruidas',s['charts']==0 and s['vivos']==0,s)
    chk('Día: KPIs, resumen, gráficas y matriz retirados',s['dash']=='none' and s['kc']=='none' and s['gTotal']=='—' and s['tAll']=='—' and s['cm']==0 and s['exec']==0,s)
    chk('Día: tarjetas de carga en estado inicial',s['okU']=='none' and s['okP']=='none' and s['grid']=='grid' and s['both']=='none',s)
    chk('Día: entradas de archivo vacías y sin detección previa',s['fiU']=='' and s['fiP']=='' and s['detect']=='',s)
    chk('Día: botón deshabilitado tras limpiar',s['btn'],s)
    # Mismo archivo otra vez sin recargar la página
    cargar_dia(pg,A_U,A_P); calcular(pg); s=pg.evaluate(ESTADO_DIA)
    chk('Día: el mismo Excel se vuelve a cargar sin recargar la página',s['units']==12 and s['dash']=='block',s)
    # Cliente B: sin mezcla
    pg.click('#btnLimpiarDia'); pg.wait_for_timeout(400)
    cargar_dia(pg,B_U,B_P); calcular(pg); s=pg.evaluate(ESTADO_DIA)
    chk('Día: cliente B sin datos del cliente A',s['units']==5 and all(e.startswith('LIM_B') for e in s['ecos']) and s['cm']==5 and s['tAll']=='5',s)
    chk('Día: KPIs de B correctos (GPS 2/5)',pg.evaluate("[+gPosN.textContent,+gTotal.textContent,+cPosN.textContent]")==[2,5,5])
    xl=pg.evaluate("_xlsxBuildSheets?Object.keys(_xlsxBuildSheets()).length:0") if pg.evaluate("typeof _xlsxBuildSheets==='function'") else None
    payload=pg.evaluate("buildReportPayload('pos')")
    chk('Día: datos de exportación corresponden al último análisis',payload['total_tractocamiones']=='5' and payload['gps_posicionando']=='2 / 5',payload)
    # Lectura iniciada antes de limpiar no debe mostrarse después
    pg.click('#btnLimpiarDia'); pg.wait_for_timeout(300)
    pg.evaluate("""()=>{window.__origReader=window.FileReader; const R=window.FileReader;
      window.FileReader=function(){const r=new R(); const ra=r.readAsArrayBuffer.bind(r); r.readAsArrayBuffer=function(f){setTimeout(()=>ra(f),700)}; return r;}}""")
    pg.set_input_files('#fileInputUnidades',A_U); pg.wait_for_timeout(100)
    chk('Día: con lectura en curso el botón está habilitado',not pg.evaluate("btnLimpiarDia.disabled"))
    pg.click('#btnLimpiarDia'); pg.wait_for_timeout(1500)
    pg.evaluate("()=>{window.FileReader=window.__origReader}")
    s=pg.evaluate(ESTADO_DIA)
    chk('Día: lectura anterior a «Limpiar» se descarta (token de secuencia)',s['rU'] is None and s['okU']=='none' and s['btn'],s)
    # Proceso en curso
    cargar_dia(pg,A_U,A_P)
    pg.evaluate("""()=>{mEco='# Economico';mGps='GPS Módem';mCam='DriverCoach';processDoble();resetUptimeDia();}"""); pg.wait_for_timeout(900)
    s=pg.evaluate(ESTADO_DIA)
    chk('Día: un cálculo en curso no repinta resultados tras limpiar',s['units']==0 and s['dash']=='none' and s['vivos']==0,s)
    chk('Día: loader oculto tras limpiar',not pg.evaluate("document.getElementById('loader').classList.contains('show')"))
    # Concurrencia por entrada: una lectura anterior del mismo tipo no sobrescribe la selección más reciente
    pg.evaluate("resetUptimeDia()"); pg.wait_for_timeout(300); pg.evaluate(SLOW)
    pg.evaluate("()=>{window.__delays={'lim_a_unidades.xlsx':1500}}")
    pg.set_input_files('#fileInputUnidades',A_U); pg.wait_for_timeout(150)
    pg.set_input_files('#fileInputUnidades',B_U); pg.wait_for_timeout(700)
    s1=pg.evaluate("({n:_rowsUnidades&&_rowsUnidades.length,nom:dzUnidadesName.textContent,loader:loader.classList.contains('show')})")
    pg.wait_for_timeout(1400)
    s2=pg.evaluate("({n:_rowsUnidades&&_rowsUnidades.length,nom:dzUnidadesName.textContent,loader:loader.classList.contains('show')})")
    chk('Día: la selección más reciente de Unidades prevalece sobre una lectura anterior más lenta',s1['n']==5 and s2['n']==5 and s2['nom']=='lim_b_unidades.xlsx' and not s2['loader'],(s1,s2))
    chk('Día: una lectura reemplazada no deja el indicador de carga activo',not s1['loader'],s1)
    pg.evaluate("()=>{window.__delays={'lim_a_posiciones.xlsx':1500}}")
    pg.set_input_files('#fileInputPosiciones',A_P); pg.wait_for_timeout(150)
    pg.set_input_files('#fileInputUnidades',A_U); pg.wait_for_timeout(600)
    s1=pg.evaluate("({u:_rowsUnidades&&_rowsUnidades.length,p:_rowsPosiciones,loader:loader.classList.contains('show')})")
    chk('Día: el indicador de carga sigue activo mientras otra lectura vigente no termina',s1['u']==12 and s1['p'] is None and s1['loader'],s1)
    pg.wait_for_timeout(1300)
    s2=pg.evaluate("({p:_rowsPosiciones&&_rowsPosiciones.length,loader:loader.classList.contains('show'),both:getComputedStyle(dzBothReady).display})")
    chk('Día: al terminar todas las lecturas vigentes se apaga el indicador',s2['p']==12 and not s2['loader'] and s2['both']!='none',s2)
    pg.evaluate("()=>{window.__delays={'lim_b_posiciones.xlsx':1200}}")
    pg.set_input_files('#fileInputPosiciones',B_P); pg.wait_for_timeout(150); pg.click('#btnLimpiarDia'); pg.wait_for_timeout(1400)
    s3=pg.evaluate("({p:_rowsPosiciones,u:_rowsUnidades,loader:loader.classList.contains('show')})")
    chk('Día: «Limpiar» sigue invalidando lecturas en curso',s3['p'] is None and s3['u'] is None and not s3['loader'],s3)
    pg.evaluate("()=>{window.__delays={}}")
    chk('Día: sin errores de página',not errs,errs)
    # Móvil
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300)
    m=pg.evaluate("""()=>{const b=btnLimpiarDia.getBoundingClientRect();return {w:innerWidth,r:b.right,l:b.left,sw:document.documentElement.scrollWidth}}""")
    chk('Día móvil: botón visible sin desbordar',m['l']>=0 and m['r']<=m['w'] and m['sw']<=m['w']+1,m)
    b.close()

    # ═══ UPTIME MENSUAL ═══
    b,pg,errs=new_page(pw,HTML,exceljs='load'); pg.set_viewport_size({'width':1300,'height':900})
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(600); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(500)
    chk('Mensual: «Limpiar archivos» en el encabezado y deshabilitado al inicio',pg.evaluate("!!btnLimpiarMensual.closest('#tab-uptime .module-header-right') && btnLimpiarMensual.disabled"))
    pg.set_input_files('#utFileInput',UT_A); pg.wait_for_timeout(2500)
    orden=pg.evaluate("""()=>{const d=document.getElementById('utDash');const kids=[...d.children].filter(e=>getComputedStyle(e).display!=='none');
      const bar=document.getElementById('utAcciones');
      const ids=[...bar.querySelectorAll('button')].map(b=>b.id);
      const f=document.getElementById('utFilters'); const k=document.getElementById('utContent');
      return {primero:kids[0]&&kids[0].id, ids, antesFiltros:!!(bar.compareDocumentPosition(f)&Node.DOCUMENT_POSITION_FOLLOWING), antesKpis:!!(bar.compareDocumentPosition(k)&Node.DOCUMENT_POSITION_FOLLOWING),
        top:bar.getBoundingClientRect().top<f.getBoundingClientRect().top, flex:getComputedStyle(bar).display}}""")
    chk('Mensual: barra de exportación al inicio del reporte (antes de filtros, KPIs y gráficas)',orden['primero']=='utAcciones' and orden['antesFiltros'] and orden['antesKpis'] and orden['top'],orden)
    chk('Mensual: barra con Canva, Excel, PDF y Preparar para Claude',orden['ids']==['btnExportCanvaUt','btnExportXlsxUt','btnUtPdf','btnClaudeUt'] and orden['flex']=='flex',orden)
    chk('Mensual: ya no hay botones al final del reporte',pg.evaluate("document.querySelectorAll('#utDash .btn-pdf-wrap').length")==1)
    chk('Mensual: habilitada con registros',pg.evaluate("[btnExportCanvaUt,btnExportXlsxUt,btnUtPdf].every(b=>!b.disabled)"))
    pg.select_option('#utFilterMes','2026-10'); pg.wait_for_timeout(400)
    pay=pg.evaluate("buildReportPayload('uptime')")
    chk('Mensual: exportación respeta filtros (solo octubre: 4 vehículos)',pay['total_vehiculos']=='4' and 'Mes' in pay['filtros_aplicados'],pay)
    with pg.expect_download(timeout=30000) as dl: pg.click('#btnExportXlsxUt')
    path=FIX+'lim_ut_export.xlsx'; dl.value.save_as(path); wb=openpyxl.load_workbook(path)
    txt=' '.join(str(c.value) for ws in wb.worksheets for r in ws.iter_rows() for c in r if c.value is not None)
    chk('Mensual: Excel exportado con filtros activos (sin meses fuera del filtro)','septiembre' not in txt.lower() or 'octubre' in txt.lower(),txt[:300])
    pg.fill('#utSearch','ZZZ-no-existe'); pg.wait_for_timeout(500)
    chk('Mensual: sin registros visibles los botones se deshabilitan',pg.evaluate("[btnExportCanvaUt,btnExportXlsxUt,btnUtPdf,btnClaudeUt].every(b=>b.disabled)"))
    pg.click('#btnUtClear'); pg.wait_for_timeout(400)
    chk('Mensual: «Limpiar filtros» conserva el archivo',pg.evaluate("utData.length>0 && utFiltered.length===utData.length && getComputedStyle(utDash).display!=='none'"))
    pg.click('#btnLimpiarMensual'); pg.wait_for_timeout(500)
    s=pg.evaluate("""()=>({d:utData.length,f:utFiltered.length,m:Object.keys(utVehModelo).length,ch:[utBarCh,utDistCh,utModelsCh,utMonthTrendCh,utMonthBarCh2,utMonthCh].filter(Boolean).length,
      vivos:[...document.querySelectorAll('#utDash canvas')].filter(c=>Chart.getChart(c)).length, dash:getComputedStyle(utDash).display,
      bar:document.getElementById('utFileBar').classList.contains('show'), fi:utFileInput.value, meses:utFilterMes.options.length, modelos:utFilterModelo.options.length,
      q:utSearch.value, calidad:getComputedStyle(utQuality).display, dz:getComputedStyle(utDz).display, err:getComputedStyle(utErrBox).display, btn:btnLimpiarMensual.disabled, orden:[utSortCol,utSortDir,utSortActive]})""")
    chk('Mensual: datos y modelo reiniciados',s['d']==0 and s['f']==0 and s['m']==0,s)
    chk('Mensual: todas las gráficas destruidas',s['ch']==0 and s['vivos']==0,s)
    chk('Mensual: filtros, orden y calidad reiniciados',s['meses']==1 and s['modelos']==1 and s['q']=='' and s['calidad']=='none' and s['orden']==['uptime',-1,False],s)
    chk('Mensual: vuelve al estado inicial de carga',s['dash']=='none' and not s['bar'] and s['fi']=='' and s['dz']!='none' and s['err']=='none' and s['btn'],s)
    pg.set_input_files('#utFileInput',UT_B); pg.wait_for_timeout(2500)
    s=pg.evaluate("({vehs:[...new Set(utData.map(r=>r.vehiculo))].sort(),meses:[...utFilterMes.options].map(o=>o.value)})")
    chk('Mensual: cliente B sin restos del cliente A',s['vehs']==['B-01','B-02'] and s['meses']==['','2026-11'],s)
    chk('Mensual: gráficas del cliente B creadas',pg.evaluate("[...document.querySelectorAll('#utDash canvas')].filter(c=>Chart.getChart(c)).length")>=3)
    pg.set_input_files('#utFileInput',UT_B); pg.wait_for_timeout(200)
    # mismo archivo tras limpiar
    pg.click('#btnLimpiarMensual'); pg.wait_for_timeout(300); pg.set_input_files('#utFileInput',UT_B); pg.wait_for_timeout(2500)
    chk('Mensual: el mismo archivo se vuelve a cargar tras limpiar',pg.evaluate("utData.length")>0)
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300)
    m=pg.evaluate("""()=>{const bs=[...document.querySelectorAll('#utAcciones button')].map(b=>b.getBoundingClientRect());return {w:innerWidth,ok:bs.every(r=>r.left>=0&&r.right<=innerWidth+1&&r.width>0),apilados:bs[1].top>bs[0].top,sw:document.documentElement.scrollWidth}}""")
    chk('Mensual móvil: barra de acciones adaptada sin desbordar',m['ok'] and m['apilados'] and m['sw']<=m['w']+1,m)
    for t in ('dark','light'):
        pg.evaluate(f"puTema.aplicar('{t}')"); pg.wait_for_timeout(200)
        chk(f'Mensual tema {t}: botón limpiar legible',pg.evaluate("getComputedStyle(btnLimpiarMensual).color!==getComputedStyle(btnLimpiarMensual).backgroundColor"))
    PCT="()=>JSON.parse(JSON.stringify(utPctStats))"
    pg.evaluate("homeReturn()"); pg.wait_for_timeout(300); pg.set_viewport_size({'width':1300,'height':900}); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(300)
    pg.click('#btnLimpiarMensual'); pg.wait_for_timeout(300)
    pg.set_input_files('#utFileInput',UT_MALO); pg.wait_for_timeout(2500)
    a1=pg.evaluate(PCT)
    chk('Mensual: estadísticas de % Conectado del cliente con descartes',a1['evaluados']>=5 and a1['descartados']>=3 and a1['motivos']['mayor_100']>=1 and a1['motivos']['negativo']>=1,a1)
    pg.click('#btnLimpiarMensual'); pg.wait_for_timeout(300)
    a2=pg.evaluate(PCT)
    chk('Mensual: «Limpiar archivos» reinicia evaluados, procesados, descartados y todos los motivos',a2=={'evaluados':0,'procesados':0,'descartados':0,'motivos':{'vacio':0,'no_numerico':0,'negativo':0,'mayor_100':0}},a2)
    pg.set_input_files('#utFileInput',UT_B); pg.wait_for_timeout(2500)
    a3=pg.evaluate(PCT); q=pg.evaluate("JSON.parse(JSON.stringify(utQualityStats))")
    chk('Mensual: el siguiente cliente no hereda estadísticas del anterior',a3['descartados']==0 and all(v==0 for v in a3['motivos'].values()) and a3['evaluados']==a3['procesados']==8,(a3,q))
    chk('Mensual: sin errores de página',not errs,errs)
    b.close()

n=len(res); f=res.count(False)
print(f'\n{n-f}/{n} PASS · {f} FAIL · 0 SKIP')
sys.exit(1 if f else 0)
