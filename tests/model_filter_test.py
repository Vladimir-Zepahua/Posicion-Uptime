"""Mejora 13 — Filtro por modelo de equipo en Uptime Mensual.
Datos 100 % sintéticos y deterministas, generados aquí.
Uso: TZ=UTC python tests/model_filter_test.py [ruta_index.html] [ruta_index_main_para_compatibilidad]"""
import sys,os,re,datetime,openpyxl
from playwright.sync_api import sync_playwright
from harness import new_page,HTML_DEFAULT,FIX
from ut_fixture import V,oracle as _oracle,apply,summary,level
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
BASE=sys.argv[2] if len(sys.argv)>2 else os.environ.get('UT_HTML_BASE','')
res=[]; skips=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:500])
def skip(n,why): skips.append(n); print(f'SKIP {n} — {why}')
def near(a,b,t=0.06): return abs(float(a)-float(b))<=t
SIN='__sin_modelo__'
# ── Datos: V (Queclink, Teltonika, Concox y un vehículo sin modelo) + casos de asignación de modelo
EXTRA={'MIX01':[(9,'',96),(10,'Concox',94),(11,'Teltonika',40)],   # primer modelo válido = Concox (no Teltonika)
       'SPC01':[(9,'  Queclink  ',72),(10,'Queclink',81)],         # espacios: mismo modelo (no categoría nueva)
       'SINMOD2':[(10,'',99),(11,'',98)]}                           # sin modelo, alto
def build(path,vs,extra):
    wb=openpyxl.Workbook();ws=wb.active; ws.append(['Num vehiculo','last_date','% Conectado','Modelo de equipo'])
    for v,(mod,tg) in vs.items():
        for m,t in tg.items():
            for d in (1,8,15,22):
                for k in range(2): ws.append([v,datetime.datetime(2026,m,d,k*6),max(0,min(100,t+(k*2-1)))/100,mod])
    for v,rows in extra.items():
        for m,mod,t in rows:
            for d in (2,9):
                for k in range(2): ws.append([v,datetime.datetime(2026,m,d,k*6),max(0,min(100,t+(k*2-1)))/100,mod])
    wb.save(path)
def oracle(path):
    recs,_=_oracle(path)
    model={}
    for r in openpyxl.load_workbook(path).active.iter_rows(min_row=2,values_only=True):
        v,_,_,mod=r; m=str(mod or '').strip()
        if m and m!='Sin modelo' and v not in model: model[v]=m
    return recs,model
F1=FIX+'mf_flota.xlsx'; build(F1,V,EXTRA)
F2=FIX+'mf_otro.xlsx'; build(F2,{'R-01':('Ruptela',{9:91}),'R-02':('Ruptela',{9:65}),'G-01':('Galileo',{9:80})},{})
recs,model=oracle(F1)
def mod_of(v): return model.get(v,'Sin modelo')
def fapply(mes='',lvl='',q='',mod=''):
    f=apply(recs,mes,lvl,q)
    return [r for r in f if not mod or (mod==SIN and r['veh'] not in model) or model.get(r['veh'])==mod]
def state(pg):
    return pg.evaluate("""()=>{
      const t=id=>{const e=document.getElementById(id);return e?e.innerText.trim():null};
      const ch=c=>c?{l:c.data.labels,d:c.data.datasets[0].data}:null;
      return {count:t('utRowCount'),veh:t('utKpiVeh'),avg:t('utKpiAvg'),bad:t('utKpiBad'),meses:t('utKpiMeses'),
        high:t('utGlobHigh'),low:t('utGlobLow'),
        tbody:[...document.querySelectorAll('#utTbody tr')].map(r=>r.children[0].innerText),
        glob:[...document.querySelectorAll('#utGlobalTbody tr')].map(r=>r.children[1].innerText.trim()),
        heat:[...document.querySelectorAll('#utHeatWrap tbody tr')].map(r=>r.children[0].innerText.trim()),
        heatCols:document.querySelectorAll('#utHeatWrap thead th').length,
        modelRows:[...document.querySelectorAll('#utModelsTable tbody tr')].map(r=>[r.children[0].innerText,+r.children[1].innerText]),
        top:[...document.querySelectorAll('#top5Best .top5-veh')].map(e=>e.innerText),
        worst:[...document.querySelectorAll('#top5Worst .top5-veh')].map(e=>e.innerText),
        bar:ch(utBarCh),dist:ch(utDistCh),trend:ch(utMonthTrendCh),mbar:ch(utMonthBarCh2),mline:ch(utMonthCh),models:ch(utModelsCh),
        emptyVis:getComputedStyle(document.getElementById('utEmpty')).display,contentVis:getComputedStyle(document.getElementById('utContent')).display,
        pdfDis:document.getElementById('btnUtPdf').disabled,canvaDis:document.getElementById('btnExportCanvaUt').disabled,xlsDis:document.getElementById('btnExportXlsxUt').disabled,
        tableInfo:t('utTableInfo'),opts:[...document.querySelectorAll('#utFilterModelo option')].map(o=>[o.value,o.textContent]),sel:(document.getElementById('utFilterModelo')||{}).value}}""")
def verify(tag,st,f):
    sm=summary(f,model); T=len(recs)
    if not f:
        chk(f'{tag}: estado vacío visible y contenido oculto',st['emptyVis']=='block' and st['contentVis']=='none',st)
        chk(f'{tag}: contador 0 de {T}',st['count']==f'Mostrando 0 de {T} registros',st['count'])
        chk(f'{tag}: exportaciones deshabilitadas',st['pdfDis'] and st['canvaDis'] and st['xlsDis'])
        return
    chk(f'{tag}: contador {len(f)} de {T}',st['count']==f'Mostrando {len(f)} de {T} registros',st['count'])
    chk(f'{tag}: KPIs vehículos/uptime promedio/bajos/meses',int(st['veh'])==sm['veh'] and near(st['avg'].rstrip('%'),sm['avg']) and int(st['bad'])==sm['bad'] and int(st['meses'])==sm['meses'],(st['veh'],st['avg'],st['bad'],st['meses'],sm['veh'],sm['avg'],sm['bad']))
    chk(f'{tag}: equipos alto/bajo',int(st['high'])==sm['high'] and int(st['low'])==sm['low'],(st['high'],st['low'],sm['high'],sm['low']))
    chk(f'{tag}: detalle vehículo-mes = registros filtrados',sorted(st['tbody'])==sorted(r['veh'] for r in f) and st['tableInfo']==f'{len(f)} registros',(len(st['tbody']),st['tableInfo']))
    chk(f'{tag}: detalle global y heatmap = vehículos filtrados',sorted(st['glob'])==sorted(sm['va']) and sorted(st['heat'])==sorted(sm['va']) and st['heatCols']==sm['meses']+2,(st['glob'],st['heat']))
    chk(f'{tag}: inventario por modelo',{k:v for k,v in st['modelRows']}==sm['models'],(st['modelRows'],sm['models']))
    chk(f'{tag}: Top 5 mejores/peores',st['top']==[v for v,_ in sm['top']] and st['worst']==[v for v,_ in sm['worst']],(st['top'],st['worst']))
    bl=dict(zip(st['bar']['l'],st['bar']['d']))
    chk(f'{tag}: gráfica de uptime global por vehículo',set(bl)==set(sm['va']) and all(near(bl[k],sm['va'][k]) for k in bl),(bl,sm['va']))
    chk(f'{tag}: gráfica de distribución por nivel',st['dist']['d']==[sm['high'],sm['med'],sm['low']],st['dist'])
    tr=sm['trend']; ks=sorted(tr)
    chk(f'{tag}: tendencias mensuales (3 gráficas)',len(st['trend']['d'])==len(ks) and all(near(a,tr[k],0.01) for a,k in zip(st['trend']['d'],ks)) and all(near(a,tr[k],0.01) for a,k in zip(st['mbar']['d'],ks)) and len(st['mline']['d'])==len(ks),(st['trend'],tr))
    chk(f'{tag}: gráfica de distribución por modelo',dict(zip(st['models']['l'],st['models']['d']))==sm['models'],(st['models'],sm['models']))
    chk(f'{tag}: contenido visible y exportaciones habilitadas',st['contentVis']!='none' and st['emptyVis']=='none' and not st['pdfDis'] and not st['canvaDis'] and not st['xlsDis'])
def setf(pg,mod='',mes='',lvl='',q=''):
    pg.select_option('#utFilterModelo',mod); pg.select_option('#utFilterMes',mes); pg.select_option('#utFilterRange',lvl); pg.fill('#utSearch',q); pg.wait_for_timeout(450)
def open_ut(p,html,exceljs='load',cons=None,vw=1300):
    b,pg,errs=new_page(p,html,exceljs=exceljs,console=cons); pg.set_viewport_size({'width':vw,'height':900})
    pg.evaluate("homeGoToMenu()"); pg.wait_for_timeout(1200); pg.evaluate("homeOpenModule('uptime')"); pg.wait_for_timeout(1200)
    return b,pg,errs
def load(pg,path): pg.set_input_files('#utFileInput',path); pg.wait_for_timeout(3000)
CAP="""async()=>{const rec=[];const O=window.jspdf.jsPDF;
 window.jspdf.jsPDF=function(...a){const d=new O(...a);const t=d.text.bind(d);d.text=function(x,...r){rec.push(Array.isArray(x)?x.join(' '):String(x));return t(x,...r)};d.save=function(){rec.push('SAVE');return d};return d};
 window.jspdf.jsPDF.API=O.API;
 const img='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==';
 try{await triggerUtPdf(img,'motum')}catch(e){rec.push('ERR '+e.message)} window.jspdf.jsPDF=O; return rec}"""
def xlsx(pg,path):
    with pg.expect_download(timeout=30000) as dl: pg.click('#btnExportXlsxUt')
    d=dl.value; d.save_as(path); return openpyxl.load_workbook(path)
MODELS=sorted({m for m in model.values()},key=str.lower)
with sync_playwright() as p:
    cons=[]; b,pg,errs=open_ut(p,HTML,'load',cons); load(pg,F1)
    st=state(pg)
    # 1, 2) catálogo
    chk('1. modelos detectados del archivo (orden alfabético)',[o[1] for o in st['opts']][1:-1]==MODELS and pg.evaluate("utModelCatalog")==MODELS+['Sin modelo'],(st['opts'],MODELS))
    chk('1. opción predeterminada "Todos los modelos"',st['opts'][0]==['','Todos los modelos'] and st['sel']=='')
    chk('2. "Sin modelo" incluido (vehículos sin modelo)',st['opts'][-1]==[SIN,'Sin modelo'] and any(v not in model for v in {r['veh'] for r in recs}))
    chk('asignación existente utVehModelo sin cambios (primer modelo válido, sin categorías por espacios)',pg.evaluate("utVehModelo")==model and model['MIX01']=='Concox' and model['SPC01']=='Queclink',pg.evaluate("utVehModelo"))
    # 4) Todos = sin filtro
    verify('4. Todos los modelos',st,recs)
    # 3, 9) cada modelo
    for val,txt in st['opts'][1:]:
        setf(pg,mod=val); s2=state(pg); verify(f'3. modelo "{txt}"',s2,fapply(mod=val))
        chk(f'6. modelo "{txt}": catálogo completo se conserva',s2['opts']==st['opts'],s2['opts'])
    # 5) combinación de 4 filtros
    for args in ({'mod':'Teltonika','mes':'2026-11','lvl':'low'},{'mod':'Queclink','mes':'2026-10','lvl':'med','q':'T18'},
                 {'mod':'Concox','lvl':'high'},{'mod':SIN,'mes':'2026-09'},{'mod':'Teltonika','mes':'2026-10','lvl':'low','q':'PE2504'}):
        setf(pg,**args); s2=state(pg); f=fapply(**args)
        verify('5. combinado '+str(args),s2,f)
        chk('6. combinado '+str(args)+': catálogo completo se conserva',s2['opts']==st['opts'])
    # 10) estado vacío
    setf(pg,mod=SIN,q='PE2501'); verify('10. sin resultados (Sin modelo + PE2501)',state(pg),[])
    # 7) Limpiar filtros (ambos botones)
    for btn in ('#btnUtClear2','#btnUtClear'):
        if btn=='#btnUtClear': setf(pg,mod='Concox',mes='2026-11',lvl='high',q='PE')
        pg.click(btn); pg.wait_for_timeout(400); s2=state(pg)
        chk(f'7. Limpiar filtros ({btn}) regresa a "Todos los modelos"',s2['sel']=='' and pg.evaluate("[utFilterMes.value,utFilterRange.value,utSearch.value]")==['','',''] and s2['opts']==st['opts'],s2['sel'])
        verify(f'7. tras limpiar ({btn})',s2,recs)
    # 11) Excel
    setf(pg,mod='Teltonika',mes='2026-10'); f=fapply(mod='Teltonika',mes='2026-10'); sm=summary(f,model)
    wb=xlsx(pg,FIX+'mf_teltonika.xlsx'); R={r[0].value:r[1].value for r in wb['Resumen ejecutivo'].iter_rows(min_row=2)}
    chk('11. Excel: cuatro hojas',wb.sheetnames==['Resumen ejecutivo','Detalle vehículo-mes','Resumen por vehículo','Heatmap'],wb.sheetnames)
    chk('11. Excel: modelo seleccionado en el resumen',R.get('Filtro de modelo de equipo')=='Teltonika' and list(R).index('Filtro de modelo de equipo')==list(R).index('Filtro de nivel')+1,list(R))
    chk('11. Excel: indicadores = registros filtrados',R['Total de vehículos únicos']==sm['veh'] and near(R['Uptime promedio de la flota (%)'],sm['avg'],1e-6) and R['Vehículos con uptime promedio < 70%']==sm['bad'] and R['Total de registros vehículo-mes']==len(f),R)
    det=[r[0].value for r in wb['Detalle vehículo-mes'].iter_rows(min_row=2)]; pv=[r[0].value for r in wb['Resumen por vehículo'].iter_rows(min_row=2)]; ht=[r[0].value for r in wb['Heatmap'].iter_rows(min_row=2)]
    chk('11. Excel: hojas solo con registros/vehículos del modelo',sorted(det)==sorted(r['veh'] for r in f) and sorted(pv)==sorted(sm['va']) and sorted(ht)==sorted(sm['va']) and all(mod_of(v)=='Teltonika' for v in det),(det,pv,ht))
    ws=wb['Resumen ejecutivo']; row=[c for c in ws['A'] if c.value=='Uptime promedio de la flota (%)'][0].row
    chk('11. Excel: formatos existentes (uptime promedio con 2 decimales, conteos enteros)',ws.cell(row,2).number_format=='0.00"%"' and [c for c in ws['A'] if c.value=='Total de vehículos únicos'][0].offset(0,1).number_format=='0',ws.cell(row,2).number_format)
    # 12) PDF
    rec=pg.evaluate(CAP); txt=' | '.join(rec)
    # PDF mensual rediseñado: el modelo se declara en «Filtros aplicados»
    chk('12. PDF generado e identifica el modelo','SAVE' in rec and any('Modelo Teltonika' in x for x in rec),[x for x in rec if 'Modelo' in x])
    chk('12. PDF: indicadores del modelo',str(sm['veh']) in rec and f"{sm['avg']:.1f}%" in rec,(sm['veh'],sm['avg']))
    otros=[m for m in MODELS if m!='Teltonika']
    chk('12. PDF: inventario solo con el modelo seleccionado',not any(m in x for m in otros for x in rec if not x.startswith('Modelo de equipo')),[x for x in rec if any(m in x for m in otros)])
    # 13) Canva
    pl=pg.evaluate("buildReportPayload('uptime')")
    hi=sum(1 for x in sm['va'].values() if x>=90); lo=sum(1 for x in sm['va'].values() if x<70); me=sm['veh']-hi-lo
    chk('13. Canva: payload = registros filtrados',pl['total_vehiculos']==str(sm['veh']) and pl['uptime_promedio']==f"{sm['avg']:.1f}%" and [pl['vehiculos_alto'],pl['vehiculos_medio'],pl['vehiculos_bajo']]==[str(hi),str(me),str(lo)] and pl['meses_analizados']==str(sm['meses']),pl)
    chk('13. Canva: campos del payload (previos + filtros del PR #30)',sorted(pl)==sorted(['registros_visibles','filtros_aplicados','titulo_reporte','fecha_generacion','fecha_larga','total_vehiculos','uptime_promedio','vehiculos_alto','vehiculos_medio','vehiculos_bajo','porcentaje_alto','porcentaje_medio','porcentaje_bajo','meses_analizados','tipo_reporte']),sorted(pl))
    cap=pg.evaluate("""async()=>{const s=document.getElementById('utFilterModelo');const inDash=document.getElementById('utDash').contains(s);
       try{await captureCanvaDistribucion('uptime');return {capturo:true,inDash}}catch(e){return {code:e.code,inDash,txt:s.options[s.selectedIndex].text}}}""")
    chk('13. Canva: Mensual no tiene las gráficas de distribución; no se captura y el filtro de modelo se conserva',cap.get('code')=='sin_graficas' and cap['inDash'] and cap['txt']=='Teltonika',cap)
    # 8) otro archivo y Cambiar
    load(pg,F2); s2=state(pg)
    chk('8. archivo nuevo: catálogo reconstruido y filtros restablecidos',[o[1] for o in s2['opts']]==['Todos los modelos','Galileo','Ruptela'] and s2['sel']=='' and pg.evaluate("[utFilterMes.value,utFilterRange.value,utSearch.value]")==['','',''] and s2['count']=='Mostrando 3 de 3 registros',(s2['opts'],s2['count']))
    setf(pg,mod='Ruptela'); chk('8. archivo nuevo: filtro operativo',state(pg)['count']=='Mostrando 2 de 3 registros')
    pg.click('#btnUtReset'); pg.wait_for_timeout(400)
    chk('8. Cambiar: selector y opciones dinámicas limpios',pg.evaluate("[[...utFilterModelo.options].map(o=>o.textContent),utFilterModelo.value,utModelCatalog.length,utData.length,utFiltered.length]")==[['Todos los modelos'],'',0,0,0])
    load(pg,F1); chk('8. recarga tras Cambiar: catálogo completo',state(pg)['opts']==st['opts'])
    chk('15. sin errores de JavaScript ni de consola',not errs and not [c for c in cons if 'Failed to load resource' not in c],(errs,cons))
    b.close()
    # Excel con respaldo SheetJS
    b,pg,errs=open_ut(p,HTML,'abort'); load(pg,F1); setf(pg,mod=SIN)
    wb=xlsx(pg,FIX+'mf_basic.xlsx'); R={r[0].value:r[1].value for r in wb['Resumen ejecutivo'].iter_rows(min_row=2)}
    f=fapply(mod=SIN)
    chk('11. Excel respaldo SheetJS: modelo y registros filtrados',len(wb.sheetnames)==4 and R.get('Filtro de modelo de equipo')=='Sin modelo' and R['Total de registros vehículo-mes']==len(f),R)
    chk('11. Excel respaldo: sin errores de JavaScript',not errs,errs); b.close()
    # 14) escritorio y móvil
    for vw in (1300,390):
        tag=f'14. {"escritorio" if vw>500 else "móvil"} {vw}px'
        b,pg,errs=open_ut(p,HTML,vw=vw); load(pg,F1)
        r=pg.evaluate("""()=>{const g=[...document.querySelectorAll('#utFilters .ut-fgroup')];const s=document.getElementById('utFilterModelo').getBoundingClientRect();
          return {labels:g.map(x=>x.querySelector('label').textContent.trim()),doc:document.documentElement.scrollWidth,vw:innerWidth,left:s.left,right:s.right,w:s.width,
            font:getComputedStyle(document.getElementById('utFilterModelo')).fontFamily,bar:document.getElementById('utFilters').getBoundingClientRect().width,
            sameRow:(()=>{const t=g.map(x=>x.getBoundingClientRect().top);return Math.max(...t)-Math.min(...t)<=4})()}}""")
        chk(f'{tag}: orden Mes, Nivel, Modelo, Vehículo',r['labels']==['Mes','Nivel de uptime','Modelo de equipo','Vehículo'],r['labels'])
        chk(f'{tag}: selector visible dentro de la pantalla, Montserrat',r['left']>=0 and r['right']<=r['vw'] and r['w']>100 and 'Montserrat' in r['font'],r)
        chk(f'{tag}: sin desbordamiento horizontal',r['doc']<=r['vw'],r)
        if vw<500: chk(f'{tag}: controles apilados a todo el ancho',not r['sameRow'] and r['w']>=r['bar']-40,r)
        else: chk(f'{tag}: filtros en una fila',r['sameRow'],r)
        pg.screenshot(path=FIX+f'mf_{vw}.png'); chk(f'{tag}: sin errores de JavaScript',not errs,errs); b.close()
    # 4) equivalencia con main con "Todos los modelos"
    test='4. "Todos los modelos" = main: dashboard, Excel (salvo la fila nueva), PDF (salvo la línea del modelo) y Canva'
    if not BASE: skip(test,'falta el index.html de referencia de main (2.º argumento o UT_HTML_BASE)')
    elif not os.path.exists(BASE): skip(test,f'no existe {BASE}')
    else:
        out=[]
        for h in (BASE,HTML):
            bb,pp,_=open_ut(p,h); load(pp,F1); s=state(pp); s.pop('opts'); s.pop('sel')
            wb=xlsx(pp,FIX+f'mf_cmp_{len(out)}.xlsx')
            x={n:[[c.value for c in r] for r in wb[n].iter_rows()] for n in wb.sheetnames}
            x['Resumen ejecutivo']=[r for r in x['Resumen ejecutivo'] if r[0] not in ('Fecha de generación','Filtro de modelo de equipo')]
            # El PDF mensual se rediseñó (su texto cambia a propósito): se exige que se genere sin errores;
            # su correspondencia fila por fila con la pantalla se verifica en pdf_mensual_test.py
            rec=pp.evaluate(CAP); pdf='SAVE' in rec and not any(str(t).startswith('ERR') for t in rec)
            pl=pp.evaluate("buildReportPayload('uptime')"); pl={k:v for k,v in pl.items() if 'fecha' not in k and k not in ('registros_visibles','filtros_aplicados')}   # campos nuevos del PR #30
            out.append({'dash':s,'xlsx':x,'pdf':pdf,'canva':pl}); bb.close()
        chk(test,out[0]==out[1],[k for k in out[0] if out[0][k]!=out[1][k]])
n_pass=sum(res); n_fail=len(res)-n_pass
print(f'\nRESUMEN  PASS: {n_pass}  FAIL: {n_fail}  SKIP: {len(skips)}  (total ejecutadas: {len(res)})')
for n in skips: print('  SKIP:',n)
sys.exit(1 if n_fail else 0)
