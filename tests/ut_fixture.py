import openpyxl,datetime,random,json
random.seed(7)
# vehículo -> (modelo, {mes: uptime_objetivo %})
V={
 'PE2501':('Queclink',{9:97,10:95,11:93}),   # alto siempre
 'PE2502':('Queclink',{9:92,10:88,11:91}),   # mixto alto/medio
 'PE2503':('Teltonika',{9:75,10:72,11:78}),  # medio
 'PE2504':('Teltonika',{9:65,10:45,11:55}),  # bajo
 'PE2505':('Teltonika',{9:98,10:60,11:81}),  # variado
 'PE2506':('Queclink',{10:89.5,11:95}),      # sin septiembre
 'PE2507':('',{9:30,10:35}),                 # sin modelo, bajo
 'PE2508':('Concox',{11:70}),                # solo noviembre, borde 70
 'PE2509':('Concox',{9:90,10:90,11:90}),     # borde 90
 'T1805A':('Queclink',{9:85,10:86,11:84}),
 'ñandú7':('Concox',{9:99,11:20}),           # acento/ñ
 'XX900':('Teltonika',{10:50}),
}
def make(path,vs=V,months=(9,10,11),days=(1,8,15,22)):
    wb=openpyxl.Workbook();ws=wb.active
    ws.append(['Num vehiculo','last_date','% Conectado','Modelo de equipo'])
    for v,(mod,tg) in vs.items():
        for m,t in tg.items():
            for d in days:
                for k in range(2):   # 2 lecturas por día (promedio diario)
                    p=max(0,min(100,t+(k*2-1)*1.0))/100
                    ws.append([v,datetime.datetime(2026,m,d,k*6),p,mod])
    wb.save(path)
def oracle(path):
    ws=openpyxl.load_workbook(path).active; rows=list(ws.iter_rows(min_row=2,values_only=True))
    day={}; model={}
    for v,d,p,mod in rows:
        day.setdefault((v,d.strftime('%Y-%m'),d.date()),[]).append(p)
        if mod and v not in model: model[v]=mod
    vm={}
    for (v,mk,dt),vals in day.items(): vm.setdefault((v,mk),[]).append(sum(vals)/len(vals))
    recs=[]
    for (v,mk),da in vm.items():
        recs.append({'veh':v,'mk':mk,'dias':len(da),'up':sum(da)/len(da)*100})
    recs.sort(key=lambda r:(r['mk'],r['veh']))
    return recs,model
def level(u): return 'high' if u>=90 else 'med' if u>=70 else 'low'
def apply(recs,mes='',lvl='',q=''):
    import unicodedata
    n=lambda s:unicodedata.normalize('NFD',str(s)).encode('ascii','ignore').decode().lower().strip()
    return [r for r in recs if (not mes or r['mk']==mes) and (not lvl or level(r['up'])==lvl) and (not q or n(q) in n(r['veh']))]
def summary(recs,model):
    vm={}
    for r in recs: vm.setdefault(r['veh'],[]).append(r['up'])
    va={v:sum(x)/len(x) for v,x in vm.items()}
    meses=sorted({r['mk'] for r in recs})
    mc={}
    for v in va: mc[model.get(v,'Sin modelo')]=mc.get(model.get(v,'Sin modelo'),0)+1
    trend={}
    for r in recs: trend.setdefault(r['mk'],[]).append(r['up'])
    trend={k:sum(x)/len(x) for k,x in trend.items()}
    avg=sum(va.values())/len(va) if va else 0
    ranked=sorted(va.items(),key=lambda kv:-kv[1])
    return {'rows':len(recs),'veh':len(va),'avg':avg,'bad':sum(1 for x in va.values() if x<70),'meses':len(meses),
            'high':sum(1 for x in va.values() if x>=90),'med':sum(1 for x in va.values() if 70<=x<90),'low':sum(1 for x in va.values() if x<70),
            'models':mc,'trend':trend,'top':ranked[:5],'worst':ranked[::-1][:5],'va':va}
if __name__=='__main__':
    from harness import FIX
    make(FIX+'UT_3meses.xlsx')
    # segundo archivo para reinicio de filtros
    make(FIX+'UT_otro.xlsx',{'ZZ1':('Concox',{8:95,12:50}),'ZZ2':('Concox',{8:75,12:92})})
    r,m=oracle(FIX+'UT_3meses.xlsx'); print(len(r),summary(r,m)['veh'],summary(r,m)['avg'])
