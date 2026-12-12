"""Identificación de Equipos e IMEI: catálogo técnico + relación de unidades y clientes (Supabase).
IMPORTANTE: Supabase se sustituye por una simulación local (tests/mock_supabase.js) que reproduce la RLS
y las RPC de supabase/migrations/20261210_catalogo_equipos.sql. Estas pruebas validan la interfaz, la
vinculación y la integración; NO son una validación de seguridad del servidor real (ver
supabase/tests/20261210_catalogo_equipos_verificacion.sql). Todos los datos son sintéticos.
Uso: TZ=UTC python tests/equipos_test.py [ruta_index.html]"""
import sys,os,re
from playwright.sync_api import sync_playwright
from openpyxl import Workbook
from harness import new_page,HTML_DEFAULT,FIX,auth_mock,SUPERADMIN
HTML=sys.argv[1] if len(sys.argv)>1 else HTML_DEFAULT
res=[]
def chk(n,c,d=''):
    res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,'' if c else str(d)[:600])
G={'provider':'google','providers':['google']}
def U(i,email): return {'id':f'00000000-0000-0000-0000-{i:012d}','email':email,'app_metadata':G}
SA=SUPERADMIN; ADM=U(2,'ana.admin@tecnomotum.com'); USR=U(3,'luis.user@tecnomotum.com')
def row(u,role): return {'email':u['email'],'auth_user_id':u['id'],'role':role,'is_active':True}
USERS={'sa':row(SA,'superadmin'),'adm':row(ADM,'admin'),'usr':row(USR,'user')}
TECH_H=['SERIE','IMEI','MODELO','TELEFONO','ICCID']
UNIT_H=['# Económico','Cliente','Dispositivo de rastreo principal','Producto','Placas','VIN','Teléfono','Número de serie satelital','IMEI Cámara']
TK=['serie','imei','modelo','telefono','iccid']
UK=['economico','cliente','dispositivo_rastreo','producto','placas','vin','telefono','serie_satelital','imei_camara']
def T(*v): return dict(zip(TK,v))
def UN(**k): return {x:k.get(x,'') for x in UK}

# ── Datos sintéticos con un caso por regla de vinculación ──
TECH=[
  T('000123456','352094081234567','VT-100','5512345678','8952140061234567890'),   # T1: Dispositivo (U1) y serie satelital (U2)
  T('SAT-777','861230000000001','CAM-2','',''),                                    # T2: IMEI Cámara (U3) y Dispositivo sin mayúsculas (U7)
  T('SOLO-1','111','VT-9','',''),                                                  # T3: sin unidad
  T('S-PHONE','IM-PHONE','VT-1','5500000001','8952000000000000001'),               # T4: Teléfono (U4)
  T('000123456','352094081234567','VT-100','5512345678','8952140061234567890'),   # T5: registro idéntico a T1
  T('DUAL-9','IM-DUAL','VT-3','5599999999',''),                                    # T6: misma unidad por 3 identificadores (U8)
]
UNITS=[
  UN(economico='TH-205',cliente='Transportes del Norte Sintético',dispositivo_rastreo='000123456',producto='GPS',placas='XX-1234',vin='3ABC456789XYZ1234'),
  UN(economico='TH-236',cliente='Transportes del Bajío Sintético',serie_satelital=' 000123456 ',placas='YY-5678',vin='4DEF567890XYZ5678'),
  UN(economico='CAM-01',cliente='Cliente Cámara Sintético',imei_camara='861230000000001',producto='Cámara'),
  UN(economico='TEL-04',cliente='Cliente Teléfono Sintético',telefono='5500000001'),
  UN(economico='SIN-05',cliente='Cliente Sin Equipo',dispositivo_rastreo='NO-EXISTE'),
  UN(economico='PAR-06',cliente='Cliente Parcial',dispositivo_rastreo='00012345'),          # prefijo: NO debe relacionarse
  UN(economico='MIN-07',cliente='Cliente Minúsculas',dispositivo_rastreo='sat-777'),
  UN(economico='DUA-08',cliente='Cliente Triple Coincidencia',dispositivo_rastreo='DUAL-9',telefono='5599999999',serie_satelital='dual-9'),
]
# Teléfonos con distintos separadores (solo se normalizan para comparar)
PHONE_TECH=[T('PH-1','','VT-1','+52 (55) 1234-5678',''),     # ↔ '52 55 1234 5678'
            T('PH-2','','VT-2','(55) 9876-5432',''),         # ↔ '55-9876-5432'
            T('PH-3','','VT-3','+52 5511112222',''),         # código de país: NO ↔ '5511112222'
            T('PH-4','','VT-4','044 55 1234 0000',''),       # ceros iniciales: ↔ '(044)55-1234-0000', NO ↔ '44 55 1234 0000'
            T('PH-5','','VT-5','55.1234.9999','')]           # el punto no es un separador admitido: NO ↔ '5512349999'
PHONE_UNITS=[UN(economico='P-01',cliente='Cliente Tel Uno',telefono='52 55 1234 5678'),
             UN(economico='P-02',cliente='Cliente Tel Dos',telefono='55-9876-5432'),
             UN(economico='P-03',cliente='Cliente Sin Lada',telefono='5511112222'),
             UN(economico='P-04',cliente='Cliente Cero',telefono='(044)55-1234-0000'),
             UN(economico='P-05',cliente='Cliente Sin Cero',telefono='44 55 1234 0000'),
             UN(economico='P-06',cliente='Cliente Punto',telefono='5512349999')]
PHONE_SEED={'techFile':'tel_tecnico.xlsx','unitsFile':'tel_unidades.xlsx','tech':PHONE_TECH,'units':PHONE_UNITS}
SEED={'techFile':'tecnico_sintetico.xlsx','unitsFile':'unidades_sinteticas.xlsx','publishedBy':'ana.admin@tecnomotum.com','publishedAt':'2026-12-01T15:30:00Z','tech':TECH,'units':UNITS}
FORBIDDEN=re.compile(r'coincidencia por|ambig|vinculad|relacionad|coincidió|match',re.I)

def page(p,user,**extra):
    cons=[]; b,pg,errs=new_page(p,HTML,auth=auth_mock(user,dict(USERS),**extra),console=cons); return b,pg,errs,cons
def to_menu(pg):
    if pg.evaluate("document.getElementById('appRoot').classList.contains('show')"): pg.evaluate("homeReturn()")
    else: pg.evaluate("homeGoToMenu()")
    pg.wait_for_timeout(500)
def open_mod(pg):
    to_menu(pg); pg.evaluate("window.__eqSeq0=_eqLoadSeq"); pg.evaluate("homeOpenModule('imei')")
    # espera a que termine ESTA carga (consulta, relaciones y resultados se preparan de forma asíncrona)
    pg.wait_for_function("""(()=>_eqLoadSeq>window.__eqSeq0 && !/Cargando|Preparando/.test(imeiFInfo.textContent) && imeiDash.getAttribute('aria-busy')!=='true' && ![...document.querySelectorAll('#tab-imei .sk')].some(e=>e.offsetParent) &&
        (imeiDash.style.display==='block' || getComputedStyle(imeiNoDataBanner).display!=='none' || getComputedStyle(imeiErrBox).display!=='none'))()""",timeout=120000)
    pg.wait_for_timeout(300)
def open_admin(pg): to_menu(pg); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(1500)
def search(pg,q): pg.fill('#imeiSearch',q); pg.wait_for_timeout(450)   # espera de escritura unificada de 300 ms
def cards(pg):
    return pg.evaluate("""[...document.querySelectorAll('#eqResults .eq-res')].map(c=>({n:c.querySelector('.eq-res-n').textContent,
        cli:c.querySelector('.eq-client').textContent, f:[...c.querySelectorAll('.eq-f')].map(f=>[f.querySelector('.eq-f-h').textContent,f.querySelector('.eq-f-v').textContent]),
        text:c.textContent}))""")
def f(c,h): return dict(c['f']).get(h)
def stats(pg): return pg.evaluate("imeiStats.textContent.trim()")
def selects(pg): return pg.evaluate("__sbCalls.filter(c=>c.fn==='eqSelect').map(c=>c.q)")
def rpcs(pg): return pg.evaluate("__sbCalls.filter(c=>c.fn==='rpc' && /equipos/.test(c.name)).map(c=>c.name.replace('posicion_uptime_equipos_',''))")
def store(pg): return pg.evaluate("window.__eqMem ? JSON.parse(JSON.stringify(window.__eqMem)) : JSON.parse(localStorage.getItem('sb-mock-equipos')||'null')")
def pub(st):
    l=[x for x in st['lotes'] if x['estado']=='publicado']
    return (l[0],st['tecnico'][l[0]['id']],st['unidades'][l[0]['id']]) if l else (None,[],[])
def amsg(pg): return pg.evaluate("(()=>{const m=document.getElementById('imeiAdminMsg');return m.classList.contains('show')?[m.classList.contains('ok')?'ok':'err',m.textContent]:null})()")
def slot(pg,k): return pg.evaluate(f"['eqName','eqRecs','eqState'].map(x=>document.getElementById(x+'-{k}').textContent)")
def summary(pg): return pg.evaluate("[...document.querySelectorAll('#eqSummary li')].map(l=>[l.className,l.textContent])")
def visible_lines(pg):
    # [clase, texto, visible] de cada línea del resumen: visible = ocupa espacio en pantalla.
    return pg.evaluate("[...document.querySelectorAll('#eqSummary li')].map(l=>[l.className,l.textContent,l.getClientRects().length>0 && l.offsetHeight>0])")
def state_visible(pg,k): return pg.evaluate(f"(()=>{{const e=document.getElementById('eqState-{k}');return [e.textContent,e.getClientRects().length>0 && e.offsetWidth>0]}})()")
def pub_enabled(pg): return pg.evaluate("!document.getElementById('eqPublishBtn').disabled")
def confirm(pg,yes=True):
    pg.wait_for_selector('#umConfirmBg.show',timeout=3000)
    t=pg.evaluate("[umConfirmTitle.textContent,umConfirmText.textContent]")
    pg.click('#umConfirmYes' if yes else '#umConfirmNo'); pg.wait_for_timeout(900); return t
def audit(pg): return pg.evaluate("[...document.querySelectorAll('#auditTbody tr')].map(tr=>[...tr.cells].slice(1).map(td=>td.textContent.trim()))")
def select_file(pg,kind,path):
    # La validación y el análisis de relaciones son asíncronos (Web Worker): esperar a que terminen.
    pg.set_input_files(f'#eqInput-{kind}',path)
    pg.wait_for_function(f"document.getElementById('eqState-{kind}').textContent!=='Validando...' && !/Analizando|Validando\.\.\./.test(document.getElementById('eqSummary').textContent)",timeout=120000)
    pg.wait_for_timeout(150)
def publish(pg,yes=True):
    pg.click('#eqPublishBtn'); t=confirm(pg,yes)
    if yes: pg.wait_for_function("!_eqBusy",timeout=30000); pg.wait_for_timeout(700)
    return t

def xlsx(name,header,rows,fmt=None):
    wb=Workbook(); ws=wb.active; ws.append(header)
    for r in rows: ws.append(r)
    for cell,fm in (fmt or []): ws[cell].number_format=fm
    path=os.path.join(FIX,name); wb.save(path); return path
# Archivo 1 válido: números largos y ceros iniciales (texto y número con formato), fila vacía, duplicado completo.
F1_ROWS=[['000777',352094081234567,'VT-100',5512345678,'89521400612345678901'],
         [45,'861230000000009','CAM-2','5598765432','8952140061234567890F'],
         ['ABC-1','','VT-9','',''],
         [None,None,None,None,None],
         ['000777',352094081234567,'VT-100',5512345678,'89521400612345678901']]
F1=xlsx('eq_tecnico_ok.xlsx',[' serie ','Imei','MODELO','telefono','ICCID','Extra'],[r+['ignorar'] for r in F1_ROWS],fmt=[('A3','00000')])
F2=xlsx('eq_unidades_ok.xlsx',['#Economico','CLIENTE','Dispositivo de rastreo principal','Producto','Placas','VIN','Teléfono','Numero de serie satelital','IMEI Cámara'],
    [['E-01','Cliente Uno Sintético','000777','GPS','AA-0001','1HGCM82633A004352','','',''],
     ['E-02','Cliente Dos Sintético','','Cámara','BB-0002','','','','861230000000009'],
     ['E-03','Cliente Tres Sintético','','','','','5512345678','000777',''],
     ['E-04','Cliente Sin Equipo','X','','','','','','']])
F1_BAD=xlsx('eq_tecnico_sin_iccid.xlsx',['SERIE','IMEI','MODELO','TELEFONO'],[['1','2','3','4']])
F2_BAD=xlsx('eq_unidades_mal.xlsx',['# Económico','Cliente','Cliente','Producto','Placas','VIN','Teléfono','Número de serie satelital'],[['1','2','3','4','5','6','7','8']])
F1_EMPTY=xlsx('eq_tecnico_vacio.xlsx',TECH_H,[[None]*5])
# Identificadores numéricos largos: ICCID de 20 dígitos como texto (válido) y como número (pérdida de precisión)
F1_ICCID_TXT=xlsx('eq_tecnico_iccid_texto.xlsx',TECH_H,[['S-1',352094081234567,'VT-1','5512345678','89521400612345678901'],
                                                      ['S-2','352094081234568','VT-1','','8952140061234567890']])
F1_ICCID_NUM=xlsx('eq_tecnico_iccid_numero.xlsx',TECH_H,[['S-1',352094081234567,'VT-1','5512345678',89521400612345678901],
                                                       ['S-2','352094081234568','VT-1','','8952140061234567890'],
                                                       ['S-3',352094081234569,'VT-1',5512345678,8952140061234567890]])
F1_IMEI16=xlsx('eq_tecnico_imei16.xlsx',TECH_H,[['S-1',3520940812345670,'VT-1','','89521400612345678901']])
F1_ICCID_IMEI=xlsx('eq_tecnico_iccid_e_imei.xlsx',TECH_H,[['S-1',3520940812345670,'VT-1','',89521400612345678901],['S-2','352094081234568','VT-1','','8952140061234567890']])
F2_LONGNUM=xlsx('eq_unidades_numeros.xlsx',UNIT_H,[['E-1','Cliente A',1234567890123456789,'GPS','AA-1','1HGCM82633A004352',525512345678,'','']])
BIG_T=[T(f'S{i:05d}',str(350000000000000+i),f'M-{i%4}','','') for i in range(1,2601)]
BIG_U=[UN(economico=f'E-{i:05d}',cliente=f'Cliente {i%60:02d}',dispositivo_rastreo=f'S{i:05d}') for i in range(1,1501)]
F1_BIG=xlsx('eq_tecnico_2600.xlsx',TECH_H,[[r[k] for k in TK] for r in BIG_T])
F2_BIG=xlsx('eq_unidades_1500.xlsx',UNIT_H,[[r[k] for k in UK] for r in BIG_U])

with sync_playwright() as p:
    # ── 1. Vinculación y presentación (rol user) ──
    b,pg,errs,cons=page(p,USR,equipos=SEED); open_mod(pg)
    allc=cards(pg)
    chk('carga: una tarjeta por par equipo–unidad, equipos sin unidad y unidades sin equipo (11)',len(allc)==11 and stats(pg)=='11 resultados',(len(allc),stats(pg)))
    chk('presentación: «Resultado N», Cliente destacado y los 14 encabezados originales',all(c['n']==f'Resultado {i+1}' for i,c in enumerate(allc)) and all([x[0] for x in c['f']]==[h for h in UNIT_H if h!='Cliente']+TECH_H for c in allc) and pg.evaluate("getComputedStyle(document.querySelector('.eq-client')).fontSize")=='19px',allc[0]['f'])
    chk('presentación: sin mensajes del mecanismo de relación ni etiquetas ajenas a los Excel',not any(FORBIDDEN.search(c['text']) for c in allc),[c['text'] for c in allc if FORBIDDEN.search(c['text'])][:1])
    search(pg,'000123456'); c=cards(pg)
    chk('SERIE ↔ Dispositivo y ↔ Número de serie satelital (espacios exteriores): clientes distintos por separado',sorted(x['cli'] for x in c)==['Transportes del Bajío Sintético','Transportes del Bajío Sintético','Transportes del Norte Sintético','Transportes del Norte Sintético'] and stats(pg)=='4 resultados de 11',(sorted(x['cli'] for x in c),stats(pg)))
    norte=[x for x in c if x['cli']=='Transportes del Norte Sintético'][0]; bajio=[x for x in c if x['cli']=='Transportes del Bajío Sintético'][0]
    chk('sin combinar unidades: cada tarjeta con sus propias Placas, VIN y # Económico',[f(norte,'# Económico'),f(norte,'Placas'),f(norte,'VIN')]==['TH-205','XX-1234','3ABC456789XYZ1234'] and [f(bajio,'# Económico'),f(bajio,'Placas'),f(bajio,'VIN')]==['TH-236','YY-5678','4DEF567890XYZ5678'],(norte['f'],bajio['f']))
    chk('datos técnicos completos del Archivo 1 en cada tarjeta',[f(norte,h) for h in TECH_H]==['000123456','352094081234567','VT-100','5512345678','8952140061234567890'])
    chk('valor original conservado (sin recortar) en Número de serie satelital',f(bajio,'Número de serie satelital')==' 000123456 ',f(bajio,'Número de serie satelital'))
    chk('registros duplicados del Archivo 1 se conservan (no se elige uno automáticamente)',len(c)==4)
    chk('resaltado del texto buscado',pg.evaluate("document.querySelectorAll('#eqResults mark.imei-hl').length")>=8)
    search(pg,'861230000000001'); c=cards(pg)
    chk('IMEI ↔ IMEI Cámara',any(x['cli']=='Cliente Cámara Sintético' and f(x,'IMEI Cámara')=='861230000000001' and f(x,'SERIE')=='SAT-777' for x in c),[(x['cli'],f(x,'SERIE')) for x in c])
    search(pg,'SAT-777'); c=cards(pg)
    chk('SERIE ↔ Dispositivo sin distinguir mayúsculas; un equipo con dos clientes muestra ambos',sorted(x['cli'] for x in c)==['Cliente Cámara Sintético','Cliente Minúsculas'] and f([x for x in c if x['cli']=='Cliente Minúsculas'][0],'Dispositivo de rastreo principal')=='sat-777',[x['cli'] for x in c])
    search(pg,'5500000001'); c=cards(pg)
    chk('TELEFONO ↔ Teléfono (una coincidencia)',len(c)==1 and c[0]['cli']=='Cliente Teléfono Sintético' and f(c[0],'SERIE')=='S-PHONE',[x['cli'] for x in c])
    search(pg,'DUAL-9'); c=cards(pg)
    chk('misma unidad por tres identificadores: una sola tarjeta',len(c)==1 and c[0]['cli']=='Cliente Triple Coincidencia',[x['cli'] for x in c])
    search(pg,'Cliente Parcial'); c=cards(pg)
    chk('sin coincidencias parciales: la unidad con un prefijo de SERIE queda sin equipo',len(c)==1 and all(f(c[0],h)=='—' for h in TECH_H),c[0]['f'] if c else c)
    search(pg,'SOLO-1'); c=cards(pg)
    chk('equipo sin unidad: disponible con sus datos técnicos; campos vacíos sin valores inventados',len(c)==1 and c[0]['cli']=='—' and f(c[0],'SERIE')=='SOLO-1' and all(f(c[0],h)=='—' for h in UNIT_H if h!='Cliente'),c)
    search(pg,'XX-1234'); c=cards(pg)
    chk('búsqueda por Placas: datos completos del registro relacionado',len(c)==2 and all(f(x,'IMEI')=='352094081234567' and f(x,'VIN')=='3ABC456789XYZ1234' for x in c),[x['f'] for x in c])
    for q,exp in (('TH-236',2),('GPS',2),('4DEF567890XYZ5678',2),('VT-100',4),('8952000000000000001',1),('cliente sin equipo',1),('transportes del norte',2)):
        search(pg,q); chk(f'búsqueda «{q}»',len(cards(pg))==exp,(q,len(cards(pg))))
    search(pg,'no-existe-zzz')
    chk('sin resultados: mensaje y contador en 0',pg.evaluate("eqResults.textContent").startswith('Sin resultados') and stats(pg)=='0 resultados de 11')
    search(pg,'')
    pg.select_option('#eqSortSel','t.serie'); pg.wait_for_timeout(200)
    s1=[f(x,'SERIE') for x in cards(pg)]
    chk('ordenamiento por SERIE ascendente (vacíos al final)',s1[:6]==['000123456']*4+['DUAL-9','S-PHONE'] and s1[-2:]==['—','—'],s1)
    pg.click('#eqSortDirBtn'); pg.wait_for_timeout(200)
    s2=[f(x,'SERIE') for x in cards(pg)]
    chk('ordenamiento descendente',s2[0]=='SOLO-1' and s2[-2:]==['—','—'] and pg.evaluate("eqSortDirBtn.dataset.dir")=='desc',s2)
    pg.select_option('#eqSortSel','u.cliente'); pg.wait_for_timeout(200)
    chk('ordenamiento por Cliente',[x['cli'] for x in cards(pg)][:2]==['Cliente Cámara Sintético','Cliente Minúsculas'],[x['cli'] for x in cards(pg)])
    chk('módulo (user): sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 1b. Teléfonos con distintos separadores ──
    b,pg,errs,cons=page(p,USR,equipos=PHONE_SEED); open_mod(pg)
    def by_serie(sr): return [x for x in cards(pg) if f(x,'SERIE')==sr]
    def clis(sr): return sorted(x['cli'] for x in by_serie(sr))
    chk('teléfono con +, espacios, paréntesis y guiones ↔ espacios',clis('PH-1')==['Cliente Tel Uno'],clis('PH-1'))
    chk('teléfono con paréntesis y guion ↔ guiones',clis('PH-2')==['Cliente Tel Dos'],clis('PH-2'))
    chk('no se quita el código de país (+52 5511112222 ≠ 5511112222)',clis('PH-3')==['—'] and any(x['cli']=='Cliente Sin Lada' and f(x,'SERIE')=='—' for x in cards(pg)),clis('PH-3'))
    chk('se conservan los ceros iniciales (044… ↔ (044)…, ≠ 44…)',clis('PH-4')==['Cliente Cero'] and any(x['cli']=='Cliente Sin Cero' and f(x,'SERIE')=='—' for x in cards(pg)),clis('PH-4'))
    chk('solo se normalizan espacios, guiones, paréntesis y + (el punto no)',clis('PH-5')==['—'],clis('PH-5'))
    c=by_serie('PH-1')[0]
    chk('tarjeta: teléfonos mostrados con su formato original',f(c,'TELEFONO')=='+52 (55) 1234-5678' and f(c,'Teléfono')=='52 55 1234 5678',c['f'])
    search(pg,'(55) 9876'); c=cards(pg)
    chk('búsqueda con el formato original del teléfono',len(c)==1 and c[0]['cli']=='Cliente Tel Dos',[x['cli'] for x in c])
    st=store(pg); l=[x for x in st['lotes'] if x['estado']=='publicado'][0]
    chk('valores almacenados sin modificar',[r['telefono'] for r in st['tecnico'][l['id']]]==[x['telefono'] for x in PHONE_TECH] and [r['telefono'] for r in st['unidades'][l['id']]]==[x['telefono'] for x in PHONE_UNITS])
    b.close()

    # ── 1c. Orden numérico de identificadores largos (15, 20, 21, 25 y 30 dígitos) ──
    NUMS=['100000000000000000000','352094081234567','1000000000000000000000000','99999999999999999999',
          '123456789012345678901234567890','000000000000000000099','5','99999999999999999999999999999']
    NUM_ASC=['5','000000000000000000099','352094081234567','99999999999999999999','100000000000000000000',
             '1000000000000000000000000','99999999999999999999999999999','123456789012345678901234567890']
    ECO=['EC-100000000000000000000','EC-352094081234567','EC-99999999999999999999','EC-1000000000000000000000000']
    ECO_ASC=['EC-352094081234567','EC-99999999999999999999','EC-100000000000000000000','EC-1000000000000000000000000']
    b,pg,errs,cons=page(p,USR,equipos={'tech':[T(n,'','M','','') for n in NUMS]+[T('','IM-SOLO','M','','')],
        'units':[UN(economico=e,cliente='Cliente '+str(i)) for i,e in enumerate(ECO)],'techFile':'t.xlsx','unitsFile':'u.xlsx'}); open_mod(pg)
    def col(h): return [f(x,h) for x in cards(pg)]
    pg.select_option('#eqSortSel','t.serie'); pg.wait_for_timeout(200)
    chk('SERIE ascendente: 15 < 20 < 21 < 25 < 29 < 30 dígitos (ceros a la izquierda por valor); vacíos al final',[v for v in col('SERIE') if v!='—']==NUM_ASC and col('SERIE')[-5:]==['—']*5,col('SERIE'))
    pg.click('#eqSortDirBtn'); pg.wait_for_timeout(200)
    chk('SERIE descendente: 30 > 29 > 25 > 21 > 20 > 15 dígitos; vacíos al final',[v for v in col('SERIE') if v!='—']==NUM_ASC[::-1] and col('SERIE')[-5:]==['—']*5,col('SERIE'))
    pg.select_option('#eqSortSel','u.economico'); pg.wait_for_timeout(200)
    chk('# Económico ascendente con números de 15, 20, 21 y 25 dígitos dentro del texto',[v for v in col('# Económico') if v!='—']==ECO_ASC,col('# Económico'))
    pg.click('#eqSortDirBtn'); pg.wait_for_timeout(200)
    chk('# Económico descendente',[v for v in col('# Económico') if v!='—']==ECO_ASC[::-1],col('# Económico'))
    k=pg.evaluate("['99999999999999999999','100000000000000000000'].map(eqSortKeyOf)")
    chk('clave de orden: 20 dígitos antes que 21 (99999999999999999999 < 100000000000000000000)',k[0]<k[1],k)
    b.close()

    # ── 2. Volumen: paginación de API y de resultados ──
    b,pg,errs,cons=page(p,USR,equipos={'tech':BIG_T,'units':BIG_U,'techFile':'t.xlsx','unitsFile':'u.xlsx'}); open_mod(pg)
    q=selects(pg)
    chk('API: 2,600 + 1,500 registros por páginas de 1,000 (sin limitarse a los primeros 1,000)',[(x['table'][-8:],x['range']) for x in q]==[('_tecnico',[0,999]),('_tecnico',[1000,1999]),('_tecnico',[2000,2999]),('unidades',[0,999]),('unidades',[1000,1999])],[(x['table'],x['range']) for x in q])
    chk('API: lectura filtrada por lote y ordenada por fila',all(x['filters'][0][0]=='lote_id' and x['order']==['fila',True] for x in q))
    chk('resultados: 2,600 (1,500 con unidad y 1,100 sin unidad)',stats(pg)=='2,600 resultados' and pg.evaluate("eqViewItems(0).filter(r=>r.t&&r.u).length")==1500)
    pi=pg.evaluate("document.querySelector('.imei-page-info').textContent")
    chk('paginación: 20 tarjetas por página, 130 páginas',len(cards(pg))==20 and pi.startswith('Pág. 1 / 130') and 'Resultados 1–20 de 2,600' in pi,pi)
    pg.evaluate("imeiGoPage(130)"); pg.wait_for_timeout(200)
    chk('paginación: última página y numeración global',cards(pg)[-1]['n']=='Resultado 2,600' and 'Resultados 2,581–2,600' in pg.evaluate("document.querySelector('.imei-page-info').textContent"))
    search(pg,'cliente 07')
    chk('búsqueda en volumen: 25 unidades del cliente, cada una con su equipo',stats(pg)=='25 resultados de 2,600' and all(x['cli']=='Cliente 07' and f(x,'SERIE')!='—' for x in cards(pg)),stats(pg))
    b.close()
    b,pg,errs,cons=page(p,USR,equipos={'tech':BIG_T,'units':BIG_U,'techFile':'t.xlsx','unitsFile':'u.xlsx'},eqMaxRows=400); open_mod(pg)
    chk('API con max-rows=400: también recupera todo',stats(pg)=='2,600 resultados' and len(selects(pg))==11,(stats(pg),len(selects(pg))))
    b.close()

    # ── 3. Estados del módulo ──
    b,pg,errs,cons=page(p,USR); open_mod(pg)
    chk('sin versión publicada: «Sin datos disponibles»',pg.evaluate("getComputedStyle(imeiNoDataBanner).display!=='none' && imeiDash.style.display==='none' && getComputedStyle(imeiErrBox).display==='none'"))
    b.close()
    b,pg,errs,cons=page(p,USR,equipos=SEED,eqReadError=True); open_mod(pg)
    chk('error de conexión: mensaje visible y sin datos parciales',pg.evaluate("getComputedStyle(imeiErrBox).display")=='flex' and 'No se pudo conectar' in pg.evaluate("imeiErrMsg.textContent") and pg.evaluate("eqTotalResults()")==0)
    b.close()
    b,pg,errs,cons=page(p,USR,eqMissing=True); open_mod(pg)
    chk('migración no instalada: mensaje claro',pg.evaluate("imeiErrMsg.textContent").startswith('El catálogo de equipos no está instalado'),pg.evaluate("imeiErrMsg.textContent"))
    b.close()
    b,pg,errs,cons=page(p,USR,equipos=SEED,eqMutateDuringRead=True); open_mod(pg)
    chk('versión publicada durante la lectura: reintenta y muestra solo la versión nueva completa',[x['cli'] for x in cards(pg)]==['Cliente Nuevo'] and pg.evaluate("imeiFName.textContent")=='tecnico_nuevo.xlsx · unidades_nuevo.xlsx',[x['cli'] for x in cards(pg)])
    b.close()
    for u in (ADM,SA):
        b,pg,errs,cons=page(p,u,equipos=SEED); open_mod(pg)
        chk(f'{"admin" if u is ADM else "SuperAdministrador"}: consulta el mismo catálogo',len(cards(pg))==11); b.close()

    # ── 4. Panel de Administrador: dos archivos, validación, resumen y publicación ──
    b,pg,errs,cons=page(p,ADM,equipos=SEED); open_admin(pg)
    meta=pg.evaluate("[...document.querySelectorAll('#maestroMeta-imei .maestro-meta-item')].map(e=>e.textContent)")
    chk('tarjeta: versión publicada con ambos archivos, registros, fecha y administrador',meta[0]=='tecnico_sintetico.xlsxArchivo 1 · 6 registros' and meta[1]=='unidades_sinteticas.xlsxArchivo 2 · 8 registros' and meta[2].startswith('01/12/2026') and meta[3]=='ana.admin@tecnomotum.comUsuario',meta)
    chk('estadísticas del panel: 2 archivos y 14 registros',pg.evaluate("[adminStatFiles.textContent,adminStatRecords.textContent]")==['2','14'],pg.evaluate("[adminStatFiles.textContent,adminStatRecords.textContent]"))
    chk('sin archivos seleccionados: publicar deshabilitado',not pub_enabled(pg) and slot(pg,'tecnico')==['Sin archivo seleccionado','—','Pendiente'])
    select_file(pg,'tecnico',F1)
    chk('Archivo 1: encabezados tolerantes a mayúsculas/espacios, columnas extra ignoradas, 4 registros (fila vacía omitida)',slot(pg,'tecnico')==['eq_tecnico_ok.xlsx','4 registros','Válido'],slot(pg,'tecnico'))
    chk('un solo archivo: publicar deshabilitado y aviso de que se requieren ambos',not pub_enabled(pg) and any('Se requieren ambos archivos' in t for _,t in summary(pg)),summary(pg))
    select_file(pg,'unidades',F2)
    sm=summary(pg); txt=' | '.join(t for _,t in sm)
    chk('Archivo 2: encabezados sin acentos ni espacio tras «#» aceptados',slot(pg,'unidades')==['eq_unidades_ok.xlsx','4 registros','Válido'],slot(pg,'unidades'))
    chk('resumen: estado de cada archivo, registros y filas vacías',"Archivo 1 (eq_tecnico_ok.xlsx): Válido · 4 registros · 1 filas vacías omitidas." in txt and "Archivo 2 (eq_unidades_ok.xlsx): Válido · 4 registros." in txt,txt)
    chk('resumen: duplicados detectados (registro idéntico y valores repetidos)',"Archivo 1: 1 registros idénticos a otro registro del mismo archivo (se conservarán)." in txt and '«SERIE» aparecen en más de un registro' in txt and '«IMEI» aparecen' in txt,txt)
    chk('resumen: coincidencias encontradas, equipos y unidades sin coincidencia',re.search(r'Coincidencias encontradas: \d+\.',txt) and 'Equipos sin coincidencia: 1 (se conservan y podrán consultarse).' in txt and 'Unidades sin coincidencia: 1 (se conservan y podrán consultarse).' in txt,txt)
    chk('ambos válidos: publicar habilitado',pub_enabled(pg))
    t=publish(pg,yes=False)
    chk('confirmación con ambos archivos y registros; cancelar no publica',t[0]=='Publicar nueva versión' and '«eq_tecnico_ok.xlsx» (4 registros)' in t[1] and '«eq_unidades_ok.xlsx» (4 registros)' in t[1] and pub(store(pg))[0]['archivo_tecnico']=='tecnico_sintetico.xlsx' and 'iniciar' not in rpcs(pg),t)
    publish(pg)
    st=store(pg); l,tt,uu=pub(st); cl=rpcs(pg)
    seq=[x for x in cl[cl.index('iniciar'):cl.index('publicar')+1] if not x.startswith('derivados_') and x!='avance']
    chk('publicación: iniciar → agregar técnico → agregar unidades → (datos derivados) → publicar (un solo lote)',seq==['iniciar','agregar','agregar','publicar'] and [x['estado'] for x in st['lotes']]==['publicado'],cl)
    chk('publicación: lote con ambos archivos y metadatos',l['archivo_tecnico']=='eq_tecnico_ok.xlsx' and l['archivo_unidades']=='eq_unidades_ok.xlsx' and l['registros_tecnico']==4 and l['registros_unidades']==4 and l['cargado_por_email']==ADM['email'],l)
    chk('valores como texto: números largos sin notación científica, ceros iniciales e ICCID de 20 dígitos',[tt[0]['serie'],tt[0]['imei'],tt[0]['telefono'],tt[0]['iccid'],tt[1]['serie'],tt[1]['iccid']]==['000777','352094081234567','5512345678','89521400612345678901','00045','8952140061234567890F'],tt[:2])
    chk('campos vacíos se guardan vacíos (sin inferir valores)',tt[2]=={'fila':3,'serie':'ABC-1','imei':'','modelo':'VT-9','telefono':'','iccid':''},tt[2])
    chk('duplicado completo conservado',tt[3]['serie']=='000777' and len(tt)==4)
    m=amsg(pg)
    chk('resultado de la operación y auditoría',m==['ok','Versión publicada: eq_tecnico_ok.xlsx (4 registros) y eq_unidades_ok.xlsx (4 registros).'] and audit(pg)[0][:4]==['Equipos e IMEI','eq_tecnico_ok.xlsx + eq_unidades_ok.xlsx','8','Correcto'],(m,audit(pg)[:1]))
    chk('tras publicar: selección limpia y tarjeta actualizada',slot(pg,'tecnico')[2]=='Pendiente' and not pub_enabled(pg) and 'eq_tecnico_ok.xlsx' in pg.evaluate("document.getElementById('maestroMeta-imei').textContent"))
    open_mod(pg)
    search(pg,'000777'); c=cards(pg)
    chk('versión publicada consultable: SERIE con dos clientes y el duplicado conservado',sorted(x['cli'] for x in c)==['Cliente Tres Sintético','Cliente Tres Sintético','Cliente Uno Sintético','Cliente Uno Sintético'],[x['cli'] for x in c])
    chk('administración: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 5. Validaciones que impiden publicar ──
    b,pg,errs,cons=page(p,ADM,equipos=SEED); open_admin(pg)
    select_file(pg,'tecnico',F1_BAD); select_file(pg,'unidades',F2)
    chk('estado «No válido» visible (no lo oculta la regla global .err)',state_visible(pg,'tecnico')==['No válido',True] and state_visible(pg,'unidades')==['Válido',True],[state_visible(pg,'tecnico'),state_visible(pg,'unidades')])
    vl=visible_lines(pg)
    chk('resumen: todas las líneas visibles, incluidos los errores con el motivo exacto',vl and all(v for _,_,v in vl) and any(c=='err' and 'Encabezados faltantes: ICCID.' in t for c,t,_ in vl),vl)
    chk('línea de error del resumen sin el formato de caja global (misma altura que una línea normal)',pg.evaluate("(()=>{const l=[...document.querySelectorAll('#eqSummary li')];const e=l.find(x=>x.classList.contains('err')),o=l.find(x=>!x.classList.contains('err'));const cs=getComputedStyle(e);return Math.abs(e.offsetHeight-o.offsetHeight)<=2 && cs.paddingTop==='0px' && cs.marginBottom==='0px' && cs.borderTopWidth==='0px'})()"))
    chk('encabezado faltante (ICCID): No válido y publicar deshabilitado',slot(pg,'tecnico')[2]=='No válido' and any('Encabezados faltantes: ICCID.' in t for _,t in summary(pg)) and not pub_enabled(pg),summary(pg))
    select_file(pg,'unidades',F2_BAD)
    tx=' | '.join(t for _,t in summary(pg))
    chk('Archivo 2: encabezado repetido y faltantes detectados','Encabezados repetidos: Cliente.' in tx and 'Encabezados faltantes: Dispositivo de rastreo principal, IMEI Cámara.' in tx,tx)
    select_file(pg,'tecnico',F1_EMPTY)
    chk('Archivo sin registros: No válido','El archivo no contiene registros.' in ' '.join(t for _,t in summary(pg)))
    pg.evaluate("()=>{ eqPublish(); }"); pg.wait_for_timeout(300)   # sin esperar la promesa (el modal la dejaría pendiente)
    shown=pg.evaluate("umConfirmBg.classList.contains('show')")
    if shown: pg.click('#umConfirmNo'); pg.wait_for_timeout(300)
    chk('publicación imposible con archivos no válidos (ni confirmación ni RPC)',not shown and 'iniciar' not in rpcs(pg))
    pg.click('#eqClearBtn'); pg.wait_for_timeout(200)
    chk('limpiar selección',slot(pg,'tecnico')[2]=='Pendiente' and slot(pg,'unidades')[2]=='Pendiente' and pg.evaluate("getComputedStyle(eqSummary).display")=='none')
    b.close()

    # ── 5c. Publicar depende solo de los archivos; el análisis de coincidencias es informativo ──
    def sel_only(pg,kind,path):
        # Espera solo la validación del archivo (el análisis de coincidencias puede quedar pendiente).
        pg.set_input_files(f'#eqInput-{kind}',path)
        pg.wait_for_function(f"document.getElementById('eqState-{kind}').textContent!=='Validando...'",timeout=120000); pg.wait_for_timeout(150)
    def lines(pg): return [t for _,t in summary(pg)]
    STUCK="()=>{window.__eqRun0=eqRun; eqRun=function(op,p,t){ return op==='relate' ? new Promise(()=>{}) : window.__eqRun0(op,p,t); };}"
    FAILR="()=>{window.__eqRun0=eqRun; eqRun=function(op,p,t){ return op==='relate' ? Promise.reject(new Error('fallo simulado del análisis')) : window.__eqRun0(op,p,t); };}"
    # Reproducción del caso reportado: ambos archivos válidos, análisis sin terminar.
    b,pg,errs,cons=page(p,ADM,equipos=SEED); open_admin(pg); pg.evaluate(STUCK)
    pg.evaluate("()=>{window.__snaps=[];new MutationObserver(()=>__snaps.push(eqSummary.querySelectorAll('li').length)).observe(eqSummary,{childList:true,subtree:true});}")
    sel_only(pg,'tecnico',F1_BIG); sel_only(pg,'unidades',F2_BIG); pg.wait_for_timeout(300)
    sm=lines(pg)
    chk('reproducción: ambos archivos seleccionados y validados por separado',slot(pg,'tecnico')==['eq_tecnico_2600.xlsx','2,600 registros','Válido'] and slot(pg,'unidades')==['eq_unidades_1500.xlsx','1,500 registros','Válido'],(slot(pg,'tecnico'),slot(pg,'unidades')))
    chk('resumen con estado y registros de cada archivo mientras el análisis sigue pendiente',sm[0].startswith('Archivo 1 (eq_tecnico_2600.xlsx): Válido · 2,600 registros') and any(x.startswith('Archivo 2 (eq_unidades_1500.xlsx): Válido · 1,500 registros') for x in sm) and 'Analizando coincidencias (informativo; no impide publicar)...' in sm,sm)
    chk('el resumen nunca queda vacío (todas sus actualizaciones tienen líneas)',pg.evaluate("__snaps.length>0 && __snaps.every(n=>n>0)"),pg.evaluate("__snaps"))
    chk('ambos válidos con análisis pendiente: Publicar versión habilitado',pub_enabled(pg))
    chk('ambos válidos: estados «Válido» y todas las líneas del resumen visibles',state_visible(pg,'tecnico')==['Válido',True] and state_visible(pg,'unidades')==['Válido',True] and all(v for _,_,v in visible_lines(pg)),visible_lines(pg))
    t=publish(pg)
    l,tt,uu=pub(store(pg))
    chk('publicación con cantidades distintas (2,600 y 1,500) sin esperar el análisis',l['registros_tecnico']==2600 and l['registros_unidades']==1500 and len(tt)==2600 and len(uu)==1500 and '(2,600 registros)' in t[1] and '(1,500 registros)' in t[1],(l.get('registros_tecnico'),l.get('registros_unidades'),len(tt),len(uu)))
    chk('tras publicar: mensaje correcto',amsg(pg)==['ok','Versión publicada: eq_tecnico_2600.xlsx (2,600 registros) y eq_unidades_1500.xlsx (1,500 registros).'],amsg(pg))
    chk('análisis pendiente: sin errores de JavaScript',not errs,errs)
    b.close()
    # Un archivo no válido bloquea aunque el otro sea válido (y aunque el análisis no intervenga).
    b,pg,errs,cons=page(p,ADM,equipos=SEED); open_admin(pg); pg.evaluate(STUCK)
    sel_only(pg,'tecnico',F1_BIG); sel_only(pg,'unidades',F2_BAD); pg.wait_for_timeout(200)
    sm=lines(pg)
    chk('Archivo 2 no válido: publicar deshabilitado, estado No válido y errores concretos',not pub_enabled(pg) and any(x.startswith('Archivo 2 (eq_unidades_mal.xlsx): No válido') for x in sm) and 'Archivo 2: Encabezados repetidos: Cliente.' in sm and sm[0].startswith('Archivo 1 (eq_tecnico_2600.xlsx): Válido'),sm)
    vl=visible_lines(pg)
    chk('Archivo 2 no válido: estado y todos los errores visibles en pantalla',state_visible(pg,'unidades')==['No válido',True] and all(v for _,_,v in vl) and sum(1 for c,t,_ in vl if c=='err' and t.startswith('Archivo 2: '))>=2,vl)
    sel_only(pg,'tecnico',F1_BAD); sel_only(pg,'unidades',F2_BIG); pg.wait_for_timeout(200)
    chk('Archivo 1 no válido: publicar deshabilitado',not pub_enabled(pg) and any(x.startswith('Archivo 1 (eq_tecnico_sin_iccid.xlsx): No válido') for x in lines(pg)),lines(pg))
    b.close()
    # Error del análisis: se muestra claramente, sin ocultar el estado de los archivos ni impedir publicar.
    b,pg,errs,cons=page(p,ADM,equipos=SEED); open_admin(pg); pg.evaluate(FAILR)
    sel_only(pg,'tecnico',F1); sel_only(pg,'unidades',F2); pg.wait_for_timeout(300)
    sm=summary(pg)
    chk('error del análisis visible y sin ocultar los estados de los archivos',[c for c,t in sm if t.startswith('Archivo 1 (') or t.startswith('Archivo 2 (')]==['ok','ok'] and any(c=='err' and 'No se pudieron analizar las coincidencias entre los archivos: fallo simulado del análisis. Esto no impide publicar.' in t for c,t in sm),sm)
    chk('error del análisis: publicar sigue habilitado',pub_enabled(pg))
    chk('error del análisis visible en pantalla',any(c=='err' and v for c,_,v in visible_lines(pg)),visible_lines(pg))
    # Otros módulos: la regla global .err sigue igual (oculta sin .show, visible con .show).
    ob=pg.evaluate("(()=>{const d=document.createElement('div');d.className='err';document.body.appendChild(d);const a=getComputedStyle(d).display;d.classList.add('show');const b=getComputedStyle(d).display;d.remove();const u=document.getElementById('utErrBox');const u0=getComputedStyle(u).display;u.style.display='flex';const u1=getComputedStyle(u).display;u.style.display='none';return [a,b,u0,u1]})()")
    chk('otros módulos: regla global .err sin cambios (oculta sin .show, flex con .show) y caja de error de Uptime Mensual igual',ob==['none','flex','none','flex'],ob)
    b.close()

    # ── 5b. Identificadores numéricos largos: ICCID advierte; los demás campos bloquean ──
    b,pg,errs,cons=page(p,ADM,equipos=SEED); open_admin(pg)
    select_file(pg,'tecnico',F1_ICCID_NUM); select_file(pg,'unidades',F2)
    sm=summary(pg); tx=' | '.join(t for _,t in sm)
    w=[t for c,t in sm if c=='warn' and 'Advertencia' in t]
    chk('ICCID numérico de 20 dígitos: archivo Válido y sin errores',slot(pg,'tecnico')==['eq_tecnico_iccid_numero.xlsx','3 registros','Válido'] and not [c for c,_ in sm if c=='err'],sm)
    chk('ICCID numérico largo: advertencia con cantidad, filas, motivo, ICCID informativo, no impide publicar y cómo conservarlo',
        len(w)==1 and w[0].startswith('Archivo 1 · Advertencia: «ICCID»: 2 valores numéricos de más de 15 dígitos (filas 2, 4).') and
        'Excel conserva solo 15 dígitos significativos' in w[0] and 'pudo alterarse' in w[0] and 'no participa en las relaciones entre archivos' in w[0] and
        'no impide publicar' in w[0] and 'expórtalo como texto desde el origen' in w[0],w)
    vl=visible_lines(pg)
    chk('ICCID numérico largo: advertencia visible en pantalla',any(c=='warn' and 'Advertencia' in t and v for c,t,v in vl),vl)
    chk('ICCID numérico largo: Publicar versión habilitado',pub_enabled(pg))
    chk('IMEI y TELEFONO numéricos de hasta 15 dígitos no se señalan','«IMEI»: ' not in tx and '«TELEFONO»: ' not in tx,tx)
    t=publish(pg)
    st=store(pg); l,tt,uu=pub(st)
    chk('publicación exitosa de un archivo con ICCID numérico largo (3 registros, valores conservados)',l['archivo_tecnico']=='eq_tecnico_iccid_numero.xlsx' and l['registros_tecnico']==3 and len(tt)==3 and [r['serie'] for r in tt]==['S-1','S-2','S-3'] and tt[1]['iccid']=='8952140061234567890' and all(r['iccid'] for r in tt) and amsg(pg)[0]=='ok',(l,[r['iccid'] for r in tt],amsg(pg)))
    select_file(pg,'tecnico',F1_IMEI16); select_file(pg,'unidades',F2)
    sm=summary(pg); tx=' | '.join(t for _,t in sm)
    chk('IMEI numérico de 16 dígitos: sigue No válido, error con la fila y publicar bloqueado',slot(pg,'tecnico')[2]=='No válido' and any(c=='err' and '«IMEI»: 1 valor numérico de más de 15 dígitos (fila 2)' in t and 'Captura esa columna como texto en el archivo original' in t for c,t in sm) and not pub_enabled(pg),sm)
    pg.evaluate("()=>{ eqPublish(); }"); pg.wait_for_timeout(300)   # sin esperar la promesa (el modal la dejaría pendiente)
    shown=pg.evaluate("umConfirmBg.classList.contains('show')")
    if shown: pg.click('#umConfirmNo'); pg.wait_for_timeout(300)
    chk('IMEI largo: no se puede publicar el valor potencialmente alterado',not shown and rpcs(pg).count('iniciar')==1)
    select_file(pg,'tecnico',F1_ICCID_IMEI)
    sm=summary(pg); vl=visible_lines(pg)
    chk('ICCID largo e IMEI largo en el mismo archivo: IMEI es error y ICCID advertencia (ambos visibles); No válido y bloqueado',
        slot(pg,'tecnico')[2]=='No válido' and any(c=='err' and t.startswith('Archivo 1: «IMEI»: 1 valor numérico') and v for c,t,v in vl) and
        any(c=='warn' and t.startswith('Archivo 1 · Advertencia: «ICCID»: 1 valor numérico de más de 15 dígitos (fila 2).') and v for c,t,v in vl) and
        not any(c=='err' and '«ICCID»' in t for c,t,_ in vl) and not pub_enabled(pg),vl)
    select_file(pg,'tecnico',F1); select_file(pg,'unidades',F2_LONGNUM)
    sm=summary(pg); tx=' | '.join(t for _,t in sm)
    chk('Archivo 2: Dispositivo de rastreo principal numérico de 19 dígitos sigue siendo error bloqueante; Teléfono de 12 dígitos no',any(c=='err' and '«Dispositivo de rastreo principal»: 1 valor numérico' in t for c,t in sm) and '«Teléfono»: ' not in tx and slot(pg,'unidades')[2]=='No válido' and not pub_enabled(pg),sm)
    select_file(pg,'tecnico',F1_ICCID_TXT); select_file(pg,'unidades',F2)
    sm=summary(pg)
    chk('ICCID de 20 dígitos como texto: válido, sin advertencia y publicable',slot(pg,'tecnico')==['eq_tecnico_iccid_texto.xlsx','2 registros','Válido'] and not [c for c,_ in sm if c in ('err',)] and not any('Advertencia' in t for _,t in sm) and pub_enabled(pg),sm)
    publish(pg)
    tt=pub(store(pg))[1]
    chk('ICCID de 20 dígitos publicado completo; IMEI numérico de 15 dígitos exacto',[r['iccid'] for r in tt]==['89521400612345678901','8952140061234567890'] and tt[0]['imei']=='352094081234567',tt)
    chk('identificadores largos: sin errores de JavaScript',not errs,errs)
    b.close()

    # ── 6. Publicación atómica: errores conservan el lote anterior ──
    for fail,label in ((('iniciar',1),'al iniciar'),(('agregar',1),'en el archivo técnico'),(('agregar',3),'en el 2.º bloque de unidades'),(('publicar',1),'al publicar')):
        b,pg,errs,cons=page(p,ADM,equipos=SEED,eqFail={'rpc':fail[0],'call':fail[1]}); open_admin(pg)
        before=pub(store(pg))
        select_file(pg,'tecnico',F1_BIG); select_file(pg,'unidades',F2_BIG); publish(pg)
        st=store(pg); m=amsg(pg); cl=rpcs(pg)
        chk(f'falla {label}: no se publica, mensaje y lote anterior íntegro',m and m[0]=='err' and m[1].startswith('No se publicó la nueva versión') and pub(st)==before and len(pub(st)[1])==6 and len(pub(st)[2])==8,(m,len(pub(st)[1])))
        # PR #28: ningún fallo descarta automáticamente la carga (puede haberse confirmado aunque se perdiera la respuesta).
        chk(f'falla {label}: la carga en preparación se conserva (sin descarte automático)',[x['estado'] for x in st['lotes']]==(['publicado'] if fail[0]=='iniciar' else ['publicado','preparacion']) and 'descartar' not in cl,(cl[-4:],[x['estado'] for x in st['lotes']]))
        chk(f'falla {label}: auditoría registra el error',audit(pg)[0][3]=='Error')
        b.close()
    b,pg,errs,cons=page(p,ADM,equipos=SEED); open_admin(pg)
    select_file(pg,'tecnico',F1_BIG); select_file(pg,'unidades',F2_BIG); publish(pg)
    l,tt,uu=pub(store(pg)); cl=rpcs(pg)
    chk('volumen: 2,600 + 1,500 registros en bloques de 1,000 y publicación única',l['registros_tecnico']==2600 and len(uu)==1500 and cl.count('agregar')==5 and cl.count('publicar')==1,(cl.count('agregar'),l))
    b.close()

    # ── 7. Permisos ──
    b,pg,errs,cons=page(p,USR,equipos=SEED)
    r=pg.evaluate("authClient().rpc('posicion_uptime_equipos_iniciar',{p_archivo_tecnico:'a.xlsx',p_registros_tecnico:1,p_archivo_unidades:'b.xlsx',p_registros_unidades:1}).then(r=>r.error&&r.error.message)")
    chk('user: el servidor rechaza iniciar una carga',r=='PU_NOT_AUTHORIZED',r)
    r=pg.evaluate("authClient().rpc('posicion_uptime_equipos_eliminar').then(r=>r.error&&r.error.message)")
    chk('user: el servidor rechaza eliminar y el lote sigue intacto',r=='PU_NOT_AUTHORIZED' and len(pub(store(pg))[1])==6,r)
    to_menu(pg); pg.evaluate("openAdminPanel()"); pg.wait_for_timeout(800)
    chk('user: sin acceso al Panel de Administrador',not pg.evaluate("document.getElementById('tab-admin').classList.contains('active')"))
    b.close()
    b,pg,errs,cons=page(p,SA,equipos=SEED); open_admin(pg)
    select_file(pg,'tecnico',F1); select_file(pg,'unidades',F2); publish(pg)
    chk('SuperAdministrador: publica',pub(store(pg))[0]['cargado_por_email']==SA['email'])
    pg.click('#maestroDelBtn-imei'); t=confirm(pg,yes=False)
    chk('eliminar: confirmación con ambos archivos; cancelar no elimina',t[0]=='Eliminar catálogo de equipos' and 'eq_tecnico_ok.xlsx y eq_unidades_ok.xlsx' in t[1] and pub(store(pg))[0] is not None,t)
    pg.click('#maestroDelBtn-imei'); confirm(pg)
    chk('eliminar: RPC en Supabase, catálogo vacío, mensaje y auditoría',store(pg)['lotes']==[] and amsg(pg)==['ok','Versión eliminada de Supabase (8 registros).'] and audit(pg)[0][3]=='Eliminado' and pg.evaluate("document.getElementById('maestroStatus-imei').textContent.trim()")=='Sin versión publicada',(amsg(pg),audit(pg)[:1]))
    open_mod(pg)
    chk('eliminar: el módulo muestra «Sin datos disponibles»',pg.evaluate("getComputedStyle(imeiNoDataBanner).display!=='none'"))
    b.close()

    # ── 8. Catálogo IMEI heredado local y otros módulos ──
    b,pg,errs,cons=page(p,ADM,equipos=SEED)
    pg.evaluate("""async ()=>{const db=await adminDbReady();
        await db.data_imei.bulkAdd([{mid:'imei',ID:'L1',Modelo:'M',IMEI:'1'}]);
        await db.maestros.put({modulo:'imei',fileName:'imei_local.xlsx',records:1,uploadedAt:'2026-11-20T10:00:00Z',uploadedBy:'Administrador',status:'ok',error:null});
        await db.data_reno.bulkAdd([{mid:'reno',ID:'1',Unidad:'U1'}]);
        await db.maestros.put({modulo:'reno',fileName:'reno_local.xlsx',records:1,uploadedAt:'2026-11-20T10:00:00Z',uploadedBy:'Administrador',status:'ok',error:null});}""")
    open_admin(pg)
    chk('la tarjeta no ofrece migrar el formato anterior (incompatible con los dos archivos)',pg.evaluate("!document.getElementById('imeiMigrateBox')"))
    select_file(pg,'tecnico',F1); select_file(pg,'unidades',F2); publish(pg)
    loc=pg.evaluate("adminDbReady().then(db=>Promise.all([db.data_imei.count(),db.maestros.get('imei'),db.data_reno.count(),db.maestros.get('reno')])).then(([a,b,c,d])=>[a,!!b,c,d&&d.fileName])")
    chk('tras publicar: IMEI heredado local eliminado; Renovaciones intacto',loc==[0,False,1,'reno_local.xlsx'],loc)
    # La tarjeta de Renovaciones muestra la versión central (Identificar renovaciones en Supabase), no el archivo local anterior.
    chk('Renovaciones: tarjeta sin cambios por la publicación de equipos',pg.evaluate("document.getElementById('maestroStatus-reno').textContent.trim()")=='Sin versión publicada' and 'rn_' not in rpcs(pg))
    # ── 9. Diseño de escritorio y móvil ──
    pg.set_viewport_size({'width':1366,'height':900}); pg.evaluate("document.getElementById('maestroCard-imei').scrollIntoView({block:'start'})"); pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(FIX,'eq_admin_escritorio.png'))
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300)
    # (el encabezado del panel y la tabla de auditoría ya desbordaban en main; se mide solo la tarjeta)
    chk('móvil: la tarjeta del panel y sus dos archivos no desbordan',pg.evaluate("(()=>{const els=[document.getElementById('maestroCard-imei'),...document.querySelectorAll('.eq-slot')];return els.every(e=>{const c=e.getBoundingClientRect();return c.right<=innerWidth+1 && c.left>=-1}) && document.getElementById('eqSlot-tecnico').getBoundingClientRect().top<document.getElementById('eqSlot-unidades').getBoundingClientRect().top})()"))
    pg.screenshot(path=os.path.join(FIX,'eq_admin_movil.png'))
    b.close()
    b,pg,errs,cons=page(p,USR,equipos=SEED)
    pg.set_viewport_size({'width':1366,'height':900}); open_mod(pg); search(pg,'000123456')
    chk('escritorio: tarjetas en varias columnas',pg.evaluate("(()=>{const r=[...document.querySelectorAll('.eq-res')].map(e=>e.getBoundingClientRect().left);return new Set(r).size>1})()"))
    pg.screenshot(path=os.path.join(FIX,'eq_modulo_escritorio.png'))
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(300)
    chk('móvil: una columna sin desbordamiento horizontal',pg.evaluate("(()=>{const r=[...document.querySelectorAll('.eq-res')].map(e=>e.getBoundingClientRect());return new Set(r.map(x=>Math.round(x.left))).size===1 && r.every(x=>x.right<=innerWidth+1) && document.documentElement.scrollWidth<=innerWidth+1})()"),pg.evaluate("[document.documentElement.scrollWidth,innerWidth]"))
    pg.screenshot(path=os.path.join(FIX,'eq_modulo_movil.png'),full_page=False)
    chk('diseño: sin errores de JavaScript',not errs,errs)
    b.close()

ok=sum(res); print(f"\nRESUMEN  PASS: {ok}  FAIL: {len(res)-ok}  SKIP: 0  (total ejecutadas: {len(res)})")
sys.exit(0 if ok==len(res) else 1)
