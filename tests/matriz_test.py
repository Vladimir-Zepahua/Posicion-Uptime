"""Mejora 12 — Matriz de conectividad por unidad (Uptime del Día).
Datos 100 % sintéticos y deterministas (fechas relativas al día de ejecución), generados aquí.
Uso: TZ=UTC python tests/matriz_test.py [ruta_index.html] [ruta_index_main_para_compatibilidad]"""
import sys,os,re,datetime,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
res=[]; skips=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
def skip(n,why): skips.append(n); print(f'SKIP {n} — {why}')
TODAY=datetime.datetime.combine(datetime.date.today(),datetime.time(8,30))
VAL={'ok':TODAY,'old':TODAY-datetime.timedelta(days=3),'older':TODAY-datetime.timedelta(days=40),'dash':'-','na':'N/A'}
POS=[('T-01','ok','ok'),('T-02','ok','old'),('T-03','old','ok'),('T-04','dash','na'),('T-05','na','dash'),
     ('T-06','older','older'),('T-07','na','na'),('T-08','ok','dash'),('T-02','old','old'),
     ('CAJA-1','ok','ok'),('T-09','dash','dash'),('T-10','old','ok'),('T-12','na','ok')]
UNI=[(e,'Tractocamión') for e in ('T-01','T-02','T-03','T-04','T-05','T-06','T-07','T-08','T-09','T-10','T-11','T-12')]+[('CAJA-1','Remolque')]
LBL={'Posicionando','Sin posición','Sin reporte','Sin equipo'}
def fixtures():
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','Tipo'])
    for r in UNI: ws.append(list(r))
    wb.save(FIX+'cm_unidades.xlsx')
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','GPS Módem','DriverCoach'])
    for e,g,c in POS: ws.append([e,VAL[g],VAL[c]])
    wb.save(FIX+'cm_posiciones.xlsx')
    # flotilla grande para desplazamiento y encabezado fijo
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(['# Economico','GPS Módem','DriverCoach'])
    ks=['ok','old','dash','na']
    for i in range(1,181): ws.append([f'F-{i:03d}',VAL[ks[i%4]],VAL[ks[(i//4)%4]]])
    wb.save(FIX+'cm_grande.xlsx')
def open_mode(p,html,mode,cons=None,file='cm_posiciones.xlsx',vw=1300):
    b,pg,errs=new_page(p,html,console=cons); pg.set_viewport_size({'width':vw,'height':900})
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1200); pg.evaluate("homeOpenModule('pos')"); pg.wait_for_timeout(400)
    if mode=='doble':
        pg.set_input_files('#fileInputUnidades',FIX+'cm_unidades.xlsx'); pg.wait_for_timeout(800)
        pg.set_input_files('#fileInputPosiciones',FIX+file); pg.wait_for_timeout(800)
        pg.evaluate("openModalDoble()"); pg.wait_for_timeout(800)
    else:
        pg.set_input_files('#fileInput',FIX+file); pg.wait_for_timeout(1200)
    pg.evaluate("""()=>{document.getElementById('sEco').value='# Economico';document.getElementById('sGps').value='GPS Módem';document.getElementById('sCam').value='DriverCoach';document.getElementById('btnGo').click()}""")
    pg.wait_for_timeout(2000)
    return b,pg,errs
def units(pg):
    return pg.evaluate("""()=>lastUnits.map(u=>({eco:u.eco,gpsNA:u.gpsNA,gpsOk:u.gpsOk,gpsDash:u.gpsDash,camNA:u.camNA,camOk:u.camOk,camDash:u.camDash,
        gd:u.gpsDate?fmtDate(u.gpsDate):null,cd:u.camDate?fmtDate(u.camDate):null}))""")
def matrix(pg):
    return pg.evaluate("""()=>({rows:[...document.querySelectorAll('#cmBody tr')].map(tr=>[...tr.cells].map(td=>td.textContent.trim())),
      cls:[...document.querySelectorAll('#cmBody tr')].map(tr=>[...tr.querySelectorAll('.cm-st')].map(s=>s.className.replace('cm-st ',''))),
      count:document.getElementById('cmCount').textContent.trim(),empty:getComputedStyle(document.getElementById('cmEmpty')).display!=='none'})""")
def st(u,k): return 'Sin equipo' if u[k+'NA'] else 'Posicionando' if u[k+'Ok'] else 'Sin reporte' if u[k+'Dash'] else 'Sin posición'
def exp_row(u): return [u['eco'],st(u,'gps'),u['gd'] or '—',st(u,'cam'),u['cd'] or '—']
F={'all':lambda u:True,'gps':lambda u:not u['gpsNA'] and not u['gpsOk'],'cam':lambda u:not u['camNA'] and not u['camOk'],
   'both':lambda u:not u['gpsNA'] and not u['camNA'] and not u['gpsOk'] and not u['camOk'],'bothok':lambda u:u['gpsOk'] and u['camOk'],
   'missing':lambda u:u['gpsNA'] or u['camNA']}
def set_view(pg,f='all',q=''):
    pg.select_option('#cmFilter',f); pg.fill('#cmSearch',q); pg.wait_for_timeout(150)
with sync_playwright() as p:
    fixtures()
    for mode in ('doble','single'):
        tag=f'[{mode}]'; cons=[]
        b,pg,errs=open_mode(p,HTML,mode,cons); U=units(pg); m=matrix(pg)
        chk(f'{tag} sección visible con título',pg.evaluate("[...document.querySelectorAll('#dash .sec-lbl')].some(e=>e.textContent.trim()==='Matriz de conectividad por unidad') && !!document.getElementById('cmCard').offsetParent"))
        chk(f'{tag} tablas "Unidades sin posición" retiradas; "Conectividad por grupo" conservada',pg.evaluate("""()=>!document.getElementById('gTable')&&!document.getElementById('cTable')&&!document.getElementById('gCnt')&&!document.getElementById('cCnt')
            &&![...document.querySelectorAll('#dash .sec-lbl')].some(e=>/Unidades sin posición/.test(e.textContent))
            &&[...document.querySelectorAll('#dash .cc-head')].some(e=>e.textContent.trim()==='Conectividad por grupo')&&document.getElementById('bars').children.length>0"""))
        chk(f'{tag} encabezados',pg.evaluate("[...document.querySelectorAll('#cmTable thead th')].map(t=>t.textContent.trim())")==['Económico','Estado GPS','Última posición GPS','Estado Cámara','Última posición Cámara'])
        chk(f'{tag} todas las unidades de lastUnits, en el mismo orden ({len(U)})',[r[0] for r in m['rows']]==[u['eco'] for u in U],([r[0] for r in m['rows']],[u['eco'] for u in U]))
        chk(f'{tag} estados y fechas = lastUnits',m['rows']==[exp_row(u) for u in U],[(r,exp_row(u)) for r,u in zip(m['rows'],U) if r!=exp_row(u)][:3])
        chk(f'{tag} contador inicial',m['count']==f'{len(U)} de {len(U)} unidades',m['count'])
        cmap={'Posicionando':'cm-ok','Sin posición':'cm-nopos','Sin reporte':'cm-dash','Sin equipo':'cm-na'}
        chk(f'{tag} estados con su color (clase)',all(c==[cmap[r[1]],cmap[r[3]]] for r,c in zip(m['rows'],m['cls'])) and {r[1] for r in m['rows']}|{r[3] for r in m['rows']}==LBL,m['cls'][:3])
        if mode=='single':
            chk(f'{tag} registros repetidos conservados (T-02 dos veces, como el dashboard)',[r[0] for r in m['rows']].count('T-02')==2 and len(m['rows'])==len(POS))
            chk(f'{tag} unidades fuera de tractocamiones también (modo un archivo)','CAJA-1' in [r[0] for r in m['rows']])
        else:
            ecos=[r[0] for r in m['rows']]
            chk(f'{tag} depuración del modo doble respetada (sin duplicados, sin remolque, con T-11 sin posiciones)',ecos.count('T-02')==1 and 'CAJA-1' not in ecos and 'T-11' in ecos and len(ecos)==12,ecos)
        # seis filtros
        for f,fn in F.items():
            set_view(pg,f); m=matrix(pg); want=[exp_row(u) for u in U if fn(u)]
            chk(f'{tag} filtro "{f}": {len(want)} unidades',m['rows']==want and m['count']==f'{len(want)} de {len(U)} unidades',(m['count'],[r[0] for r in m['rows']]))
        # cobertura de los filtros con los datos de prueba
        chk(f'{tag} cada filtro tiene resultados con los datos de prueba',all(any(fn(u) for u in U) for fn in F.values()))
        # búsqueda
        for q in ('t-0','T-1','2','caja','xyz'):
            set_view(pg,'all',q); m=matrix(pg); want=[exp_row(u) for u in U if q.lower() in u['eco'].lower()]
            chk(f'{tag} búsqueda "{q}"',m['rows']==want and m['count']==f'{len(want)} de {len(U)} unidades' and m['empty']==(not want),(m['count'],[r[0] for r in m['rows']]))
        set_view(pg,'gps','T-0'); m=matrix(pg); want=[exp_row(u) for u in U if F['gps'](u) and 't-0' in u['eco'].lower()]
        chk(f'{tag} búsqueda + filtro combinados',m['rows']==want and m['count']==f'{len(want)} de {len(U)} unidades',m['count'])
        # el contador coincide con filas visibles en todos los casos probados
        chk(f'{tag} contador = filas visibles',int(m['count'].split()[0])==len(m['rows']))
        # Cambiar archivo limpia la matriz
        pg.evaluate("document.getElementById('btnReset').click()"); pg.wait_for_timeout(300); m=matrix(pg)
        chk(f'{tag} "Cambiar" limpia la matriz',m['rows']==[] and m['count']=='0 de 0 unidades',m)
        chk(f'{tag} sin errores de JavaScript ni de consola',not errs and not [c for c in cons if 'Failed to load resource' not in c],(errs,cons))
        b.close()
    # flotilla grande: desplazamiento vertical y encabezado fijo; diseño en escritorio y móvil
    for vw in (1300,390):
        tag=f'[{"escritorio" if vw>500 else "móvil"} {vw}px]'
        b,pg,errs=open_mode(p,HTML,'single',file='cm_grande.xlsx',vw=vw)
        r=pg.evaluate("""()=>{const sc=document.querySelector('#cmCard .cm-scroll'),th=document.querySelector('#cmTable thead th'),card=document.getElementById('cmCard');
          const t0=th.getBoundingClientRect().top; sc.scrollTop=600; const t1=th.getBoundingClientRect().top, sTop=sc.getBoundingClientRect().top;
          const c=getComputedStyle(th), q=document.getElementById('cmSearch').getBoundingClientRect(), f=document.getElementById('cmFilter').getBoundingClientRect();
          return {rows:document.querySelectorAll('#cmBody tr').length,scrollable:sc.scrollHeight>sc.clientHeight,maxH:getComputedStyle(sc).maxHeight,
            stuck:Math.abs(t1-sTop)<=1 && sc.scrollTop>0,thBg:c.backgroundColor,thColor:c.color,font:getComputedStyle(card).fontFamily,
            doc:document.documentElement.scrollWidth,vw:innerWidth,cardW:card.getBoundingClientRect().width,qW:q.width,fW:f.width,
            inp:[getComputedStyle(document.getElementById('cmSearch')).backgroundColor,getComputedStyle(document.getElementById('cmFilter')).backgroundColor],
            alt:[getComputedStyle(document.querySelector('#cmBody tr:nth-child(1)')).backgroundColor,getComputedStyle(document.querySelector('#cmBody tr:nth-child(2)')).backgroundColor]}}""")
        chk(f'{tag} 180 unidades con desplazamiento vertical',r['rows']==180 and r['scrollable'],r)
        chk(f'{tag} encabezado fijo al desplazar',r['stuck'],r)
        chk(f'{tag} encabezado azul con texto blanco, Montserrat, filas alternas',r['thBg']=='rgb(0, 86, 184)' and r['thColor']=='rgb(255, 255, 255)' and 'Montserrat' in r['font'] and r['alt'][0]!=r['alt'][1],r)
        chk(f'{tag} buscador y filtro con fondo blanco (vidrio blanco ≥ 85 %, ajustes PR #29)',all(re.match(r'rgba?\(255, 255, 255(, 0\.(8[5-9]|9\d*))?\)$',x) for x in r['inp']) and len(r['inp'])==2,r['inp'])
        chk(f'{tag} sin desbordamiento horizontal de la página',r['doc']<=r['vw'],r)
        if vw<500: chk(f'{tag} buscador y filtro a todo el ancho',r['qW']>=r['cardW']-40 and r['fW']>=r['cardW']-40,r)
        chk(f'{tag} sin errores de JavaScript',not errs,errs)
        pg.screenshot(path=FIX+f'cm_{vw}.png',full_page=False); b.close()
    # compatibilidad: KPIs, tablas existentes y Excel (Mejora 11) iguales a main
    for mode in ('doble','single'):
        test=f'compatibilidad [{mode}]: lastUnits, KPIs, tablas existentes y Excel idénticos a main'
        if not BASE: skip(test,'falta el index.html de referencia de main (2.º argumento o UT_HTML_BASE)'); continue
        if not os.path.exists(BASE): skip(test,f'no existe {BASE}'); continue
        out=[]
        for h in (BASE,HTML):
            b,pg,_=open_mode(p,h,mode)
            snap=pg.evaluate("""()=>({u:lastUnits.map(u=>[u.eco,u.gpsOk,u.camOk,u.gpsNA,u.camNA,u.gpsDash,u.camDash,u.gpsDate&&u.gpsDate.getTime(),u.camDate&&u.camDate.getTime()]),
              k:['gTotal','gPosN','gNegN','gPosPct','gNegPct','cTotal','cPosN','cNegN','cPosPct','cNegPct'].map(i=>{const e=document.getElementById(i);return e?e.textContent:null}),
              ex:document.getElementById('execDash').innerText,bars:document.getElementById('bars').innerText})""")
            with pg.expect_download(timeout=30000) as dl: pg.evaluate("exportSinPosicionXlsx()")
            path=FIX+f'cm_cmp_{len(out)}.xlsx'; dl.value.save_as(path); b.close()
            wb=openpyxl.load_workbook(path)
            snap['x']={n:[[c.value for c in r] for r in wb[n].iter_rows()] for n in wb.sheetnames}
            for row in snap['x'].get('Resumen ejecutivo',[]):
                if row and row[0]=='Fecha de generación': row[1]='(hora)'
            out.append(snap)
        chk(test,out[0]==out[1],[k for k in out[0] if out[0][k]!=out[1][k]])
        test2=f'[{mode}] filtros GPS/Cámara con incidencia = tablas retiradas de main (mismas unidades, orden y conteo)'
        tabs=[]
        b,pg,_=open_mode(p,BASE,mode)
        has_tables=pg.evaluate("!!document.getElementById('gTable')")
        if has_tables: tabs.append(pg.evaluate("['gTable','cTable'].map(i=>[...document.querySelectorAll('#'+i+' tbody tr')].map(tr=>tr.cells[0].textContent.trim())).concat([['gCnt','cCnt'].map(i=>document.getElementById(i).textContent.trim())])"))
        b.close()
        b,pg,_=open_mode(p,HTML,mode); mm=[]
        for f in ('gps','cam'):
            set_view(pg,f); m=matrix(pg); mm.append([r[0] for r in m['rows']]); mm.append(m['count'])
        b.close()
        # Rediseño del PDF (feature/uptime-dia-pdf-redesign): el texto del PDF cambia a propósito; se comparan con main
        # los indicadores (payload de Canva) y que el PDF nuevo contenga los mismos cuatro totales de conectividad.
        test3=f'[{mode}] PDF e indicadores del payload de Canva de Uptime del Día iguales a main'
        pdfs=[]
        for h in (BASE,HTML):
            b,pg,errs3=open_mode(p,h,mode)
            pdfs.append([pg.evaluate("""async()=>{const rec=[];const O=window.jspdf.jsPDF;
              window.jspdf.jsPDF=function(...a){const d=new O(...a);const t=d.text.bind(d);d.text=function(x,...r){rec.push(Array.isArray(x)?x.join(' '):String(x));return t(x,...r)};d.save=function(){rec.push('SAVE');return d};return d};
              window.jspdf.jsPDF.API=O.API;
              const img='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==';
              try{await triggerPosPdf(img,'motum')}catch(e){rec.push('ERR '+e.message)}
              let pl;try{pl=buildReportPayload('pos')}catch(e){pl='ERR '+e.message}
              const g=lastUnits.filter(u=>!u.gpsNA),c=lastUnits.filter(u=>!u.camNA);
              const ind=[g.filter(u=>u.gpsOk).length,g.filter(u=>!u.gpsOk).length,c.filter(u=>u.camOk).length,c.filter(u=>!u.camOk).length].map(String);
              return {pdf:rec.filter(x=>!/\\d{1,2}\\/\\d{1,2}\\/\\d{4}|\\d{1,2}:\\d{2}|20\\d\\d/.test(x)),pl,ind}}"""),errs3])
            b.close()
        for x in pdfs:
            if isinstance(x[0]['pl'],dict):
                # PR #30: el payload de Canva se amplió y renombró; se comparan los indicadores comunes con main
                pl=x[0]['pl']
                if 'total_tractocamiones' in pl: pl['total_vehiculos']=pl['total_tractocamiones']
                x[0]['pl']={k:pl.get(k) for k in ('total_vehiculos','gps_posicionando','cam_posicionando','pct_gps','pct_cam')}
        ok3=(pdfs[0][0]['pl']==pdfs[1][0]['pl'] and pdfs[0][0]['ind']==pdfs[1][0]['ind'] and 'SAVE' in pdfs[0][0]['pdf'] and 'SAVE' in pdfs[1][0]['pdf']
             and all(v in pdfs[1][0]['pdf'] for v in pdfs[1][0]['ind']) and not any(str(x).startswith('ERR') for x in pdfs[1][0]['pdf']) and not pdfs[1][1])
        chk(test3,ok3,(pdfs[0][0]['pl'],pdfs[1][0]['pl'],pdfs[1][0]['ind'],[x for x in pdfs[1][0]['pdf'] if str(x).startswith('ERR')],pdfs[1][1]))
        if not has_tables: skip(test2,'la referencia ya no contiene las tablas retiradas (main posterior a la Mejora 12)'); continue
        old_g,old_c,(gc,cc)=tabs[0]
        chk(test2,mm[0]==old_g and mm[2]==old_c and mm[1].split()[0]==gc.split()[0] and mm[3].split()[0]==cc.split()[0],(mm,tabs[0]))
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})')
for n in skips: print('  SKIP:',n)
sys.exit(1 if n_fail else 0)
