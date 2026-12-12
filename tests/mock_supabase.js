/* Simulación local de @supabase/supabase-js v2 para las pruebas (sin red).
   Configuración: window.__SB_MOCK__ = { session:{user}|null, users:{<auth_user_id>: fila de app_users},
   oauthUser:{...} (usuario que "regresa" de Google), queryError:bool, persistKey,
   authUsers:[{id,email,provider?,providers:['google'|'email'...],identityEmail?,deleted?}] (provider = proveedor
   principal, raw_app_meta_data.provider; por defecto providers[0]) (cuentas que YA existen en
   auth.users; el trigger de INSERT no vuelve a ejecutarse para ellas al iniciar sesión) }.
   imeiCatalog:{fileName,updatedBy,updatedAt,source,rows:[[id,modelo,imei],...]} (catálogo IMEI publicado inicial),
   imeiFail:{rpc:'begin'|'append'|'publish'|'discard'|'remove'|'info', call:n, message?} (falla la n-ésima llamada),
   imeiReadError:bool, imeiMissing:bool (funciones/tabla IMEI no instaladas), imeiMaxRows (límite de filas por
   petición de PostgREST; por defecto 1000), imeiMutateDuringRead:bool (otro admin publica durante la lectura).
   equipos:{techFile,unitsFile,publishedBy,publishedAt,tech:[{serie,imei,modelo,telefono,iccid}],units:[{economico,cliente,...}]}
   (lote publicado inicial del catálogo de equipos), eqFail:{rpc:'iniciar'|'agregar'|'publicar'|'descartar'|'eliminar'|'info',
   call:n}, eqMissing, eqReadError, eqMaxRows (por defecto 1000), eqMutateDuringRead.
   renovaciones:{file,publishedBy,publishedAt,headers?,rows:[{c:[62 textos],f:'AAAA-MM-DD'|null}]} (versión publicada
   inicial de Identificar renovaciones), rnSintetico:{n} (n registros generados), rnFail:{rpc:'info'|'buscar'|'iniciar'|
   'agregar'|'publicar'|'descartar'|'eliminar'|'avance', call:n, times?, message?, code?} (fallan las llamadas n..n+times-1 SIN
   guardar nada, como un statement timeout), rnLost:{rpc:'agregar'|'publicar', call:n} (la llamada n se GUARDA pero la respuesta se
   pierde: devuelve un error de red), rnMissing, rnNoResume (sin la migración 20261212), rnDelay (ms de respuesta de buscar).
   accesorios:{file,publishedBy,publishedAt,headers?,rows:[[17 textos]]} (versión publicada inicial de Identificar accesorios
   instalados), acSintetico:{n}, acRealUrl (URL de un NDJSON {n,c} con el Excel real, se carga con XHR síncrono),
   acFail / acLost (como rnFail / rnLost, con los nombres cortos de las RPC de accesorios), acMissing, acDelay.
   Estado de accesorios en memoria (window.__acMem) y en localStorage (sb-mock-acc) con hasta 20,000 registros.
   Con hasta 20,000 registros el estado se conserva en localStorage entre recargas (sb-mock-renov).
   La sesión se guarda en localStorage para emular la persistencia de Supabase Auth entre recargas.
   La consulta a app_users emula RLS: solo devuelve la fila cuyo auth_user_id es el de la sesión. */
(function(){
  var KEY='sb-mock-session';
  var calls = window.__sbCalls = window.__sbCalls || [];
  function cfg(){ return window.__SB_MOCK__ || {}; }
  function load(){ try{ var v=localStorage.getItem(KEY); return v?JSON.parse(v):null; }catch(e){ return null; } }
  function save(s){ try{ s?localStorage.setItem(KEY,JSON.stringify(s)):localStorage.removeItem(KEY); }catch(e){} }
  // Tabla app_users simulada (persistente entre recargas). Columnas reales:
  // email (PK), auth_user_id, role, is_active, created_at, updated_at. Se siembra desde cfg().users.
  var TKEY='sb-mock-app-users';
  function appTable(){
    try{ var v=localStorage.getItem(TKEY); if(v) return JSON.parse(v); }catch(e){}
    var rows=cfg().users||{}; return Object.keys(rows).map(function(k){ return JSON.parse(JSON.stringify(rows[k])); });
  }
  function saveTable(t){ try{ localStorage.setItem(TKEY,JSON.stringify(t)); }catch(e){} }
  function rowActive(r){ return r.is_active===true || (r.is_active===undefined && (r.active===true || r.activo===true || /^(active|activo)$/i.test(String(r.status||'')))); }
  var listeners=[];
  function emit(ev,s){ listeners.forEach(function(f){ try{ f(ev,s); }catch(e){} }); }
  function createClient(url,key,opts){
    calls.push({fn:'createClient',url:url,key:key,opts:opts});
    // sesión inicial: solo la primera vez en este navegador (las recargas conservan o pierden la sesión como en Supabase)
    try{ if (cfg().initSession!==undefined && !localStorage.getItem('sb-mock-seeded')){ save(cfg().initSession); localStorage.setItem('sb-mock-seeded','1'); } }catch(e){}
    var auth={
      getSession:function(){ calls.push({fn:'getSession'}); return Promise.resolve({data:{session:load()},error:null}); },
      onAuthStateChange:function(f){ listeners.push(f); setTimeout(function(){ f('INITIAL_SESSION',load()); },0); return {data:{subscription:{unsubscribe:function(){}}}}; },
      signInWithOAuth:function(a){ calls.push({fn:'signInWithOAuth',args:a}); return Promise.resolve({data:{provider:a.provider,url:'https://accounts.google.com/o/oauth2/v2/auth?mock=1'},error:null}); },
      exchangeCodeForSession:function(code){ calls.push({fn:'exchangeCodeForSession',code:code});
        var u=cfg().oauthUser; if(!u) return Promise.resolve({data:null,error:{message:'invalid code'}});
        var t=appTable(), em=String(u.email||'').toLowerCase(), r=t.find(function(x){ return String(x.email).toLowerCase()===em; });
        var existed=(cfg().authUsers||[]).some(function(a){ return a.id===u.id; });
        // emula trg_link_posicion_uptime_auth_user: solo se ejecuta al CREAR la cuenta en auth.users
        if (r && !r.auth_user_id && !existed && !t.some(function(x){ return x.auth_user_id===u.id; })){ r.auth_user_id=u.id; saveTable(t); }
        var s={access_token:'mock',user:u}; save(s); emit('SIGNED_IN',s); return Promise.resolve({data:{session:s},error:null}); },
      signOut:function(){ calls.push({fn:'signOut'}); var had=!!load(); save(null); if(had) emit('SIGNED_OUT',null); return Promise.resolve({error:null}); }
    };
    function from(table){
      if (table==='posicion_uptime_imei_records') return imeiFrom();
      if (table==='posicion_uptime_equipos_tecnico' || table==='posicion_uptime_equipos_unidades') return eqFrom(table);
      var q={table:table,filters:[]};
      var b={ select:function(c){ q.select=c; return b; }, eq:function(c,v){ q.filters.push([c,v]); return b; },
        maybeSingle:function(){ calls.push({fn:'query',q:q});
          if (cfg().queryError) return Promise.resolve({data:null,error:{message:'network'}});
          var s=load(), uid=s&&s.user&&s.user.id;
          var row = uid ? (appTable().find(function(r){ return r.auth_user_id===uid; })||null) : null;   // RLS: solo la fila propia
          var ok = row && q.filters.every(function(f){ return String(row[f[0]])===String(f[1]); });
          return Promise.resolve({data: ok ? JSON.parse(JSON.stringify(row)) : null, error:null}); } };
      return b;
    }
    // RPC simuladas: reproducen las validaciones de las funciones SECURITY DEFINER de la migración.
    // NO sustituyen la verificación de seguridad en Supabase real (supabase/tests/*.sql).
    function err(msg,code){ return Promise.resolve({data:null,error:{message:msg,code:code||'P0001'}}); }
    function pub(r){ return {email:r.email,role:r.role,is_active:rowActive(r),linked:!!r.auth_user_id,created_at:r.created_at||null,updated_at:r.updated_at||null}; }
    function isSuper(){ var s=load(), uid=s&&s.user&&s.user.id; var r=uid&&appTable().find(function(x){ return x.auth_user_id===uid; });
      return !!(r && r.role==='superadmin' && rowActive(r) && r.email==='vladimirzepahua@tecnomotum.com' && s.user.email===r.email); }
    var IKEY='sb-mock-imei';
    function imeiStore(){
      try{ var v=localStorage.getItem(IKEY); if(v) return JSON.parse(v); }catch(e){}
      var st={versions:[],records:{}}; saveImei(st);
      if (cfg().imeiCatalog) { imeiSeed(cfg().imeiCatalog); st=JSON.parse(localStorage.getItem(IKEY)); }
      return st;
    }
    function saveImei(st){ try{ localStorage.setItem(IKEY,JSON.stringify(st)); }catch(e){} }
    function imeiSeed(cat){
      var st; try{ st=JSON.parse(localStorage.getItem(IKEY))||{versions:[],records:{}}; }catch(e){ st={versions:[],records:{}}; }
      st.versions=st.versions.filter(function(v){ if(v.status==='published'){ delete st.records[v.id]; return false; } return true; });
      var id='v-seed-'+Math.random().toString(36).slice(2,10);
      st.versions.push({id:id,status:'published',source:cat.source||'excel',file_name:cat.fileName,expected_records:cat.rows.length,
        uploaded_by:'seed',uploaded_by_email:cat.updatedBy||'ana.admin@tecnomotum.com',created_at:cat.updatedAt||'2026-12-01T15:30:00Z',published_at:cat.updatedAt||'2026-12-01T15:30:00Z'});
      st.records[id]=cat.rows.map(function(r,i){ return {row_num:i+1,unit_id:String(r[0]),modelo:String(r[1]),imei:String(r[2])}; });
      saveImei(st);
    }
    var imeiCalls={};
    function imeiInfoRow(v){ return {version_id:v.id,file_name:v.file_name,records:v.expected_records,updated_at:v.published_at,updated_by_email:v.uploaded_by_email,source:v.source}; }
    function imeiRpc(name,p){
      var c=cfg(), short=name.replace('posicion_uptime_imei_','').replace('_upload','').replace('_rows','').replace('catalog_','').replace('delete_catalog','remove');
      short={begin:'begin',append:'append',publish:'publish',discard:'discard',info:'info',remove:'remove'}[short]||short;
      imeiCalls[short]=(imeiCalls[short]||0)+1;
      if (c.imeiMissing) return err('Could not find the function public.'+name,'PGRST202');
      if (c.imeiFail && c.imeiFail.rpc===short && imeiCalls[short]===(c.imeiFail.call||1)) return err(c.imeiFail.message||'Failed to fetch','');
      if (!load()) return err('permission denied for function '+name,'42501');
      var role=curRole(), s=load(), uid=s.user.id, st=imeiStore();
      var admin=role==='admin'||role==='superadmin';
      if (short==='info'){
        if (['superadmin','admin','user'].indexOf(role)<0) return err('PU_NOT_AUTHORIZED','42501');
        return Promise.resolve({data:st.versions.filter(function(v){ return v.status==='published'; }).map(imeiInfoRow),error:null});
      }
      if (!admin) return err('PU_NOT_AUTHORIZED','42501');
      var me=appTable().find(function(x){ return x.auth_user_id===uid; });
      if (short==='begin'){
        var f=String(p.p_file_name||'').trim(), n=p.p_expected_records, src=String(p.p_source||'excel');
        if (!f || f.length>255 || !Number.isInteger(n) || n<1 || n>200000 || ['excel','migracion_local'].indexOf(src)<0) return err('PU_IMEI_INVALID_UPLOAD','22023');
        st.versions=st.versions.filter(function(v){ if(v.status==='staging' && v.uploaded_by===uid){ delete st.records[v.id]; return false; } return true; });
        var id='v-'+Date.now().toString(36)+Math.random().toString(36).slice(2,8);
        st.versions.push({id:id,status:'staging',source:src,file_name:f,expected_records:n,uploaded_by:uid,uploaded_by_email:me.email,created_at:new Date().toISOString(),published_at:null});
        st.records[id]=[]; saveImei(st); return Promise.resolve({data:id,error:null});
      }
      var v=st.versions.find(function(x){ return x.id===p.p_version_id && x.status==='staging' && x.uploaded_by===uid; });
      if (short==='append'){
        if (!v) return err('PU_IMEI_UPLOAD_NOT_FOUND','P0002');
        var rows=p.p_rows, cur=st.records[v.id], seen={};
        cur.forEach(function(r){ seen[r.row_num]=1; });
        if (!Array.isArray(rows) || rows.length<1 || rows.length>2000) return err('PU_IMEI_INVALID_ROWS','22023');
        var add=[];
        for (var i=0;i<rows.length;i++){
          var e=rows[i], num=Number(e.n), u=String(e.id==null?'':e.id).trim(), m=String(e.modelo==null?'':e.modelo).trim(), im=String(e.imei==null?'':e.imei).trim();
          if (!Number.isInteger(num) || num<1 || num>v.expected_records || seen[num] || (!u&&!m&&!im) || u.length>255 || m.length>255 || im.length>255) return err('PU_IMEI_INVALID_ROWS','22023');
          seen[num]=1; add.push({row_num:num,unit_id:u,modelo:m,imei:im});
        }
        st.records[v.id]=cur.concat(add); saveImei(st); return Promise.resolve({data:add.length,error:null});
      }
      if (short==='publish'){
        if (!v) return err('PU_IMEI_UPLOAD_NOT_FOUND','P0002');
        if (st.records[v.id].length!==v.expected_records) return err('PU_IMEI_INCOMPLETE','22023');
        st.versions=st.versions.filter(function(x){ if(x.status==='published'){ delete st.records[x.id]; return false; } return true; });
        v.status='published'; v.published_at=new Date().toISOString(); saveImei(st);
        return Promise.resolve({data:[imeiInfoRow(v)],error:null});
      }
      if (short==='discard'){
        if (!v) return Promise.resolve({data:false,error:null});
        st.versions=st.versions.filter(function(x){ return x!==v; }); delete st.records[v.id]; saveImei(st);
        return Promise.resolve({data:true,error:null});
      }
      if (short==='remove'){
        var pub=st.versions.find(function(x){ return x.status==='published'; }), n2=pub?pub.expected_records:0;
        if (pub){ st.versions=st.versions.filter(function(x){ return x!==pub; }); delete st.records[pub.id]; saveImei(st); }
        return Promise.resolve({data:n2,error:null});
      }
      return err('Could not find the function public.'+name,'PGRST202');
    }
    function rpc(name,params){
      calls.push({fn:'rpc',name:name,params:params});
      if (/^posicion_uptime_imei_/.test(name)) return imeiRpc(name,params||{});
      if (/^posicion_uptime_equipos_/.test(name)) return eqRpc(name,params||{});
      if (/^posicion_uptime_renovaciones_/.test(name)) return rnRpc(name,params||{});
      if (/^posicion_uptime_accesorios_/.test(name)) return acRpc(name,params||{});
      var c=cfg();
      if (c.rpcError) return err('Failed to fetch','');
      if (c.rpcMissing) return err('Could not find the function public.'+name,'PGRST202');
      if (!load()) return err('permission denied for function '+name,'42501');      // anon: sin EXECUTE
      if (!isSuper()) return err('PU_NOT_AUTHORIZED','42501');
      var t=appTable(), p=params||{}, now=new Date().toISOString();
      if (name==='posicion_uptime_admin_list_users'){
        var d=t.map(pub).sort(function(a,b){ return (b.role==='superadmin')-(a.role==='superadmin') || (a.email<b.email?-1:a.email>b.email?1:0); });
        return Promise.resolve({data:d,error:null});
      }
      var email=String(p.p_email==null?'':p.p_email).trim().toLowerCase(), role=String(p.p_role==null?'':p.p_role).trim().toLowerCase();
      if (name==='posicion_uptime_admin_authorize_user'){
        if (!/^[a-z0-9._%+-]+@tecnomotum\.com$/.test(email)) return err('PU_INVALID_EMAIL','22023');
        if (role!=='user' && role!=='admin') return err('PU_INVALID_ROLE','22023');
        if (email==='vladimirzepahua@tecnomotum.com') return err('PU_PROTECTED','42501');
        if (t.some(function(r){ return r.email===email; })) return err('PU_DUPLICATE','23505');
        // Cuenta de Auth existente: coincidencia exacta del correo normalizado (ver migración)
        var m=(cfg().authUsers||[]).filter(function(a){ return !a.deleted && String(a.email||'').trim().toLowerCase()===email; }), aid=null;
        if (m.length>1) return err('PU_LINK_CONFLICT','23505');
        if (m.length===1){
          var a=m[0], ie=String(a.identityEmail!==undefined?a.identityEmail:a.email).trim().toLowerCase();
          var prov=a.provider!==undefined?a.provider:(a.providers||[])[0];
          if (prov!=='google' || (a.providers||[]).indexOf('google')<0 || ie!==email) return err('PU_AUTH_NOT_GOOGLE','22023');
          if (t.some(function(r){ return r.auth_user_id===a.id; })) return err('PU_LINK_CONFLICT','23505');
          aid=a.id;
        }
        var nr={email:email,auth_user_id:aid,role:role,is_active:true,created_at:now,updated_at:now}; t.push(nr); saveTable(t);
        return Promise.resolve({data:[pub(nr)],error:null});
      }
      if (name==='posicion_uptime_admin_update_user'){
        if (role!=='user' && role!=='admin') return err('PU_INVALID_ROLE','22023');
        if (typeof p.p_is_active!=='boolean') return err('PU_INVALID_STATE','22023');
        var r=t.find(function(x){ return x.email===email; });
        if (!r) return err('PU_NOT_FOUND','P0002');
        if (r.role==='superadmin' || email==='vladimirzepahua@tecnomotum.com') return err('PU_PROTECTED','42501');
        r.role=role; r.is_active=p.p_is_active; delete r.active; r.updated_at=now; saveTable(t);
        return Promise.resolve({data:[pub(r)],error:null});
      }
      return err('Could not find the function public.'+name,'PGRST202');
    }
    // ── Catálogo IMEI (emula la migración 20261209_catalogo_imei.sql) ──
    // Lectura con RLS: solo usuarios activos superadmin/admin/user y solo la versión publicada.
    function curRole(){ var s=load(), uid=s&&s.user&&s.user.id; var r=uid&&appTable().find(function(x){ return x.auth_user_id===uid; });
      return (r && rowActive(r)) ? r.role : null; }
    function imeiFrom(){
      var q={filters:[],order:null,range:null};
      var b={ select:function(c){ q.select=c; return b; }, eq:function(c,v){ q.filters.push([c,v]); return b; },
        order:function(c,o){ q.order=[c,!o||o.ascending!==false]; return b; },
        range:function(a,z){ q.range=[a,z]; return b; },
        then:function(res,rej){ return run().then(res,rej); } };
      function run(){
        calls.push({fn:'imeiSelect',q:JSON.parse(JSON.stringify(q))});
        var c=cfg();
        if (c.imeiMissing) return Promise.resolve({data:null,error:{message:'Could not find the table public.posicion_uptime_imei_records in the schema cache',code:'PGRST205'}});
        if (c.imeiReadError) return Promise.resolve({data:null,error:{message:'Failed to fetch',code:''}});
        if (!load()) return Promise.resolve({data:null,error:{message:'permission denied for table posicion_uptime_imei_records',code:'42501'}});
        var st=imeiStore(), pub=st.versions.find(function(v){ return v.status==='published'; });
        var role=curRole();
        var rows=(pub && ['superadmin','admin','user'].indexOf(role)>=0) ? (st.records[pub.id]||[]) : [];
        rows=rows.filter(function(r){ return q.filters.every(function(f){ return String(f[0]==='version_id'?pub.id:r[f[0]])===String(f[1]); }); });
        if (q.order) rows=rows.slice().sort(function(a,z){ return (a[q.order[0]]-z[q.order[0]])*(q.order[1]?1:-1); });
        var max=c.imeiMaxRows||1000, a=q.range?q.range[0]:0, z=q.range?q.range[1]:rows.length-1;
        var out=rows.slice(a, Math.min(z+1, a+max)).map(function(r){ return {row_num:r.row_num,unit_id:r.unit_id,modelo:r.modelo,imei:r.imei}; });
        if (c.imeiMutateDuringRead && a>0 && !window.__imeiMutated){   // otro administrador publica un catálogo nuevo
          window.__imeiMutated=true; imeiSeed({fileName:'nuevo_durante_lectura.xlsx',updatedBy:'otro.admin@tecnomotum.com',rows:[['N-1','M','1'],['N-2','M','2']]});
        }
        return Promise.resolve({data:out,error:null});
      }
      return b;
    }
    // ── Catálogo de equipos (emula la migración 20261210_catalogo_equipos.sql) ──
    var EKEY='sb-mock-equipos';
    var EQF={tecnico:['serie','imei','modelo','telefono','iccid'],
             unidades:['economico','cliente','dispositivo_rastreo','producto','placas','vin','telefono','serie_satelital','imei_camara']};
    function eqStore(){
      if (window.__eqMem) return window.__eqMem;      // volúmenes grandes no caben en localStorage
      try{ var v=localStorage.getItem(EKEY); if(v) return (window.__eqMem=JSON.parse(v)); }catch(e){}
      var st={lotes:[],tecnico:{},unidades:{}}; eqSave(st);
      if (cfg().equiposSintetico) eqSeed(eqSintetico(cfg().equiposSintetico));
      if (cfg().equipos) eqSeed(cfg().equipos);
      st=window.__eqMem;
      return st;
    }
    // Volumen sintético (sin pasar decenas de miles de registros por JSON): nT equipos y nU unidades;
    // cada unidad apunta a un equipo; con relleno=true, 1 de cada 3 registros usa «0»/«N/A».
    function eqSintetico(o){
      var nT=o.nT, nU=o.nU, tech=new Array(nT), units=new Array(nU), seed=7;
      var rnd=function(){ seed=(seed*1103515245+12345)%2147483648; return seed/2147483648; };
      for (var i=1;i<=nT;i++){
        var im=String(350000000000000+i), tel='55'+(10000000+i);
        if (o.relleno && i%3===0){ im='0'; tel='N/A'; }
        tech[i-1]={serie:'S'+String(i).padStart(7,'0'),imei:im,modelo:'VT-'+(i%9),telefono:tel,iccid:'8952'+(1000000000000000+i)};
      }
      for (var j=1;j<=nU;j++){
        var t=1+Math.floor(rnd()*nT), s='S'+String(t).padStart(7,'0');
        var u={economico:'E-'+String(j).padStart(6,'0'),cliente:'Cliente '+(j%850),dispositivo_rastreo:j%4?s:'',producto:'GPS',
               placas:'P'+String(j).padStart(6,'0'),vin:'VIN'+String(j).padStart(14,'0'),telefono:j%7===0?'55'+(10000000+t):'',
               serie_satelital:j%4===0?s:'',imei_camara:j%5===0?String(350000000000000+t):''};
        if (o.relleno && j%3===0){ u.imei_camara='0'; u.telefono='N/A'; }
        units[j-1]=u;
      }
      return {techFile:'tecnico_volumen.xlsx',unitsFile:'unidades_volumen.xlsx',tech:tech,units:units};
    }
    function eqSave(st){ window.__eqMem=st; try{ localStorage.setItem(EKEY,JSON.stringify(st)); }catch(e){ try{ localStorage.removeItem(EKEY); }catch(_){} } }
    function eqRow(kind,o,i){ var r={fila:i+1}; EQF[kind].forEach(function(k){ r[k]=o[k]==null?'':String(o[k]); }); return r; }
    function eqSeed(c){
      var st=window.__eqMem; if(!st){ try{ st=JSON.parse(localStorage.getItem(EKEY))||{lotes:[],tecnico:{},unidades:{}}; }catch(e){ st={lotes:[],tecnico:{},unidades:{}}; } }
      st.lotes=st.lotes.filter(function(l){ if(l.estado==='publicado'){ delete st.tecnico[l.id]; delete st.unidades[l.id]; return false; } return true; });
      var id='l-seed-'+Math.random().toString(36).slice(2,10), when=c.publishedAt||'2026-12-01T15:30:00Z';
      st.lotes.push({id:id,estado:'publicado',archivo_tecnico:c.techFile||'tecnico.xlsx',registros_tecnico:c.tech.length,
        archivo_unidades:c.unitsFile||'unidades.xlsx',registros_unidades:c.units.length,cargado_por:'seed',
        cargado_por_email:c.publishedBy||'ana.admin@tecnomotum.com',creado_en:when,publicado_en:when});
      st.tecnico[id]=c.tech.map(function(o,i){ return eqRow('tecnico',o,i); });
      st.unidades[id]=c.units.map(function(o,i){ return eqRow('unidades',o,i); });
      eqSave(st);
    }
    function eqFrom(table){
      var kind=table==='posicion_uptime_equipos_tecnico'?'tecnico':'unidades';
      var q={table:table,filters:[],order:null,range:null};
      var b={ select:function(c){ q.select=c; return b; }, eq:function(c,v){ q.filters.push([c,v]); return b; },
        order:function(c,o){ q.order=[c,!o||o.ascending!==false]; return b; }, range:function(a,z){ q.range=[a,z]; return b; },
        // Como la red real, cada respuesta llega en una tarea posterior (no en la misma microtarea).
        then:function(res,rej){ return new Promise(function(ok){ setTimeout(ok,0); }).then(run).then(res,rej); } };
      function run(){
        calls.push({fn:'eqSelect',q:JSON.parse(JSON.stringify(q))});
        var c=cfg();
        if (c.eqMissing) return Promise.resolve({data:null,error:{message:'Could not find the table public.'+table+' in the schema cache',code:'PGRST205'}});
        if (c.eqReadError) return Promise.resolve({data:null,error:{message:'Failed to fetch',code:''}});
        if (!load()) return Promise.resolve({data:null,error:{message:'permission denied for table '+table,code:'42501'}});
        if (c.eqMutateDuringRead && kind==='unidades' && !window.__eqMutated){   // otro administrador publica entre la lectura de ambos archivos
          window.__eqMutated=true;
          eqSeed({techFile:'tecnico_nuevo.xlsx',unitsFile:'unidades_nuevo.xlsx',publishedBy:'otro.admin@tecnomotum.com',
                  tech:[{serie:'NV-1',imei:'1'}],units:[{cliente:'Cliente Nuevo',dispositivo_rastreo:'NV-1'}]});
        }
        var st=eqStore(), pub=st.lotes.find(function(l){ return l.estado==='publicado'; }), role=curRole();
        var rows=(pub && ['superadmin','admin','user'].indexOf(role)>=0) ? (st[kind][pub.id]||[]) : [];
        rows=rows.filter(function(){ return q.filters.every(function(f){ return f[0]!=='lote_id' || String(pub.id)===String(f[1]); }); });
        if (q.order) rows=rows.slice().sort(function(a,z){ return (a[q.order[0]]-z[q.order[0]])*(q.order[1]?1:-1); });
        var max=c.eqMaxRows||1000, a=q.range?q.range[0]:0, z=q.range?q.range[1]:rows.length-1;
        var out=rows.slice(a,Math.min(z+1,a+max)).map(function(r){ return Object.assign({},r); });
        return Promise.resolve({data:out,error:null});
      }
      return b;
    }
    var eqCalls={};

    // ── Consulta en el servidor (emula la migración 20261215_equipos_consulta_servidor.sql) ──
    // Implementación independiente y por fuerza bruta: lista completa de resultados (equipo con sus
    // unidades o solo; después unidades sin equipo), filtro por el texto de cada registro y orden
    // estable por el rango del campo (vacíos al final).
    function eqLater(v,ms){ return new Promise(function(res){ setTimeout(function(){ res(v); }, ms||0); }); }
    var EQ_RK={'t.serie':['tecnico',0],'t.imei':['tecnico',1],'t.modelo':['tecnico',2],'u.cliente':['unidades',0],'u.economico':['unidades',1],
               'u.placas':['unidades',2],'u.vin':['unidades',3],'u.producto':['unidades',4]};
    function eqDer(st,id){ st.der=st.der||{}; if(!st.der[id]) st.der[id]={tecnico:{},unidades:{},listos:false,trabajo:null}; return st.der[id]; }
    // Lote sembrado con eqDerivados: datos derivados calculados con el núcleo de la página (window.EQC).
    function eqSeedDerived(st,l){
      var C=window.EQC; if (!C) return;
      var t=st.tecnico[l.id], u=st.unidades[l.id], rl=C.relate(C.keysOf('tecnico',t),C.keysOf('unidades',u),t.length,u.length);
      var d=C.derive(t,u,rl.pairT,rl.pairU), dv=eqDer(st,l.id);
      d.tecnico.forEach(function(x){ dv.tecnico[x.n]=x; }); d.unidades.forEach(function(x){ dv.unidades[x.n]=x; });
      dv.listos=true; dv.total=d.total;
    }
    function eqPairs(dv,l){
      var out=[];
      for (var t=1;t<=l.registros_tecnico;t++){ var r=dv.tecnico[t].rel; if(!r.length) out.push([t,null]); else r.forEach(function(u){ out.push([t,u]); }); }
      for (var u=1;u<=l.registros_unidades;u++) if(!dv.unidades[u].rel.length) out.push([null,u]);
      return out;
    }
    function eqSrvRpc(short,p){
      if (!load()) return err('permission denied for function posicion_uptime_equipos_'+short,'42501');
      var c=cfg(), st=eqStore(), role=curRole(), uid=load().user.id, admin=role==='admin'||role==='superadmin';
      var pub=st.lotes.find(function(x){ return x.estado==='publicado'; });
      if (pub && c.eqDerivados && !eqDer(st,pub.id).listos && !window.__eqSeedDer){ window.__eqSeedDer=true; eqSeedDerived(st,pub); }
      if (short==='buscar'){
        if (['superadmin','admin','user'].indexOf(role)<0) return err('PU_NOT_AUTHORIZED','42501');
        var q=p.p_texto==null?'':String(p.p_texto), rk=EQ_RK[p.p_orden];
        if (!rk || [1,-1].indexOf(p.p_dir)<0 || !(p.p_pagina>=1) || !(p.p_por_pagina>=1 && p.p_por_pagina<=100) || q.length>200) return err('PU_EQUIPOS_INVALID_QUERY','22023');
        if (!pub) return eqLater({data:{publicado:false},error:null}, c.eqDelay);
        var dv=eqDer(st,pub.id); if (!dv.listos) return eqLater({data:{publicado:true,servidor:false},error:null}, c.eqDelay);
        var all=eqPairs(dv,pub), list=all.map(function(x,i){ return [x[0],x[1],i]; });
        if (q) list=list.filter(function(x){ return (x[0]&&dv.tecnico[x[0]].x.indexOf(q)>=0)||(x[1]&&dv.unidades[x[1]].x.indexOf(q)>=0); });
        var key=function(x){ var f=rk[0]==='tecnico'?x[0]:x[1]; if(!f) return null; var v=dv[rk[0]][f].r[rk[1]]; return v==null?null:v; };
        list.sort(function(a,b){ var ka=key(a), kb=key(b); if(ka===null&&kb!==null) return 1; if(kb===null&&ka!==null) return -1;
          if (ka!==kb) return (ka-kb)*p.p_dir; return a[2]-b[2]; });
        var from=(p.p_pagina-1)*p.p_por_pagina, page=list.slice(from,from+p.p_por_pagina);
        var T=st.tecnico[pub.id], U=st.unidades[pub.id];
        return eqLater({data:{publicado:true,servidor:true,total_general:all.length,total:list.length,
          registros:page.map(function(x,k){ return {n:from+k+1,t:x[0]?Object.assign({},T[x[0]-1]):null,u:x[1]?Object.assign({},U[x[1]-1]):null}; })},error:null}, c.eqDelay);
      }
      if (!admin) return err('PU_NOT_AUTHORIZED','42501');
      var me2=appTable().find(function(x){ return x.auth_user_id===uid; });
      if (short==='iniciar'){
        var f1=String(p.p_archivo_tecnico||'').trim(), f2=String(p.p_archivo_unidades||'').trim(), n1=p.p_registros_tecnico, n2=p.p_registros_unidades, hu=p.p_huella==null?null:p.p_huella;
        if (!f1||!f2||f1.length>255||f2.length>255||!Number.isInteger(n1)||!Number.isInteger(n2)||n1<1||n2<1||n1>200000||n2>200000||(hu!==null&&!/^[0-9a-f]{64}$/.test(hu))) return err('PU_EQUIPOS_INVALID_UPLOAD','22023');
        st.lotes=st.lotes.filter(function(x){ if(x.estado==='preparacion'&&x.cargado_por===uid){ delete st.tecnico[x.id]; delete st.unidades[x.id]; if(st.der) delete st.der[x.id]; return false; } return true; });
        var id='l-'+Date.now().toString(36)+Math.random().toString(36).slice(2,8), now0=new Date().toISOString();
        st.lotes.push({id:id,estado:'preparacion',archivo_tecnico:f1,registros_tecnico:n1,archivo_unidades:f2,registros_unidades:n2,
          cargado_por:uid,cargado_por_email:me2.email,creado_en:now0,actualizado_en:now0,huella:hu,publicado_en:null});
        st.tecnico[id]=[]; st.unidades[id]=[]; eqSave(st); return eqLater({data:id,error:null});
      }
      var pend=function(rows,n){ var h={}; rows.forEach(function(r){ h[r.fila||r.n]=1; }); for(var i=1;i<=n;i++) if(!h[i]) return i; return null; };
      if (short==='avance'){
        var lp=st.lotes.filter(function(x){ return x.estado==='preparacion'&&x.cargado_por===uid&&(p.p_lote_id==null||x.id===p.p_lote_id); })
          .sort(function(a,b){ return new Date(b.actualizado_en||b.creado_en)-new Date(a.actualizado_en||a.creado_en); })[0];
        if (!lp) return eqLater({data:null,error:null});
        var dl=eqDer(st,lp.id), dt=Object.keys(dl.tecnico).map(function(k){ return dl.tecnico[k]; }), du=Object.keys(dl.unidades).map(function(k){ return dl.unidades[k]; });
        return eqLater({data:{lote_id:lp.id,archivo_tecnico:lp.archivo_tecnico,archivo_unidades:lp.archivo_unidades,registros_tecnico:lp.registros_tecnico,
          registros_unidades:lp.registros_unidades,huella:lp.huella||null,creado_en:lp.creado_en,actualizado_en:lp.actualizado_en||lp.creado_en,
          tecnico:st.tecnico[lp.id].length,unidades:st.unidades[lp.id].length,
          pendiente_tecnico:pend(st.tecnico[lp.id],lp.registros_tecnico),pendiente_unidades:pend(st.unidades[lp.id],lp.registros_unidades),
          der_tecnico:dt.length,der_unidades:du.length,der_pendiente_tecnico:pend(dt,lp.registros_tecnico),der_pendiente_unidades:pend(du,lp.registros_unidades),
          listos:dl.listos,trabajo:dl.trabajo?Object.assign({interrumpido:false},dl.trabajo):null},error:null});
      }
      var l=st.lotes.find(function(x){ return x.id===p.p_lote_id && (x.estado==='publicado' || (x.estado==='preparacion' && x.cargado_por===uid)); });
      if (short==='registros'){
        if (!l) return err('PU_EQUIPOS_UPLOAD_NOT_FOUND','P0002');
        if (['tecnico','unidades'].indexOf(p.p_tipo)<0 || !(p.p_despues_de>=0) || !(p.p_limite>=1&&p.p_limite<=5000)) return err('PU_EQUIPOS_INVALID_QUERY','22023');
        var rr=st[p.p_tipo][l.id].filter(function(r){ return r.fila>p.p_despues_de; }).sort(function(a,b){ return a.fila-b.fila; }).slice(0,p.p_limite);
        return eqLater({data:rr.map(function(r){ return Object.assign({},r); }),error:null});
      }
      if (short==='derivados_avance'){
        if (!l) return eqLater({data:null,error:null});
        var d0=eqDer(st,l.id), nt=Object.keys(d0.tecnico).length, nu=Object.keys(d0.unidades).length;
        var pend=function(map,n){ for(var i=1;i<=n;i++) if(!map[i]) return i; return null; };
        var tj=d0.trabajo;
        return eqLater({data:{lote_id:l.id,estado_lote:l.estado,listos:d0.listos,tecnico:nt,unidades:nu,registros_tecnico:l.registros_tecnico,
          registros_unidades:l.registros_unidades,pendiente_tecnico:pend(d0.tecnico,l.registros_tecnico),pendiente_unidades:pend(d0.unidades,l.registros_unidades),
          trabajo:tj?Object.assign({interrumpido:false},tj):null},error:null});
      }
      if (!l) return err('PU_EQUIPOS_UPLOAD_NOT_FOUND','P0002');
      var dv2=eqDer(st,l.id), now=new Date().toISOString();
      if (short==='derivados_iniciar'){
        var real=Object.keys(dv2.tecnico).length+Object.keys(dv2.unidades).length;
        if (!dv2.trabajo) dv2.trabajo={id:'tj-'+l.id,estado:'procesando',total:l.registros_tecnico+l.registros_unidades,procesados:real,intentos:0,iniciado_en:now,actualizado_en:now,finalizado_en:null,error_codigo:null};
        else { dv2.trabajo.procesados=real; if (dv2.trabajo.estado!=='completado'){ if (dv2.trabajo.estado==='error') dv2.trabajo.intentos++; dv2.trabajo.estado='procesando'; dv2.trabajo.error_codigo=null; } }
        eqSave(st); return eqLater({data:{trabajo_id:dv2.trabajo.id,estado:dv2.trabajo.estado,intentos:dv2.trabajo.intentos,listos:dv2.listos},error:null});
      }
      if (short==='derivados_agregar'){
        if (dv2.listos) return err('PU_EQUIPOS_DERIVED_LOCKED','22023');
        var kind=p.p_tipo, rows=p.p_registros, nr=kind==='tecnico'?3:5, n=kind==='tecnico'?l.registros_tecnico:l.registros_unidades, m=kind==='tecnico'?l.registros_unidades:l.registros_tecnico;
        if (['tecnico','unidades'].indexOf(kind)<0 || !Array.isArray(rows) || rows.length<1 || rows.length>1000) return err('PU_EQUIPOS_INVALID_DERIVED','22023');
        var relTot=0, added=0;
        for (var i=0;i<rows.length;i++){
          var e=rows[i]; relTot+=(e.rel||[]).length;
          if (!Number.isInteger(e.n)||e.n<1||e.n>n||!Array.isArray(e.rel)||!Array.isArray(e.r)||e.r.length!==nr||typeof e.x!=='string'||e.x.length>6000||
              e.rel.some(function(v,k){ return !Number.isInteger(v)||v<1||v>m||(k&&v<=e.rel[k-1]); })) return err('PU_EQUIPOS_INVALID_DERIVED','22023');
        }
        if (relTot>300000) return err('PU_EQUIPOS_INVALID_DERIVED','22023');
        for (i=0;i<rows.length;i++){ var x=rows[i], prev=dv2[kind][x.n];
          if (prev){ if (JSON.stringify(prev)!==JSON.stringify({n:x.n,rel:x.rel,r:x.r,x:x.x})) return err('PU_EQUIPOS_DERIVED_MISMATCH','22023'); continue; }
          dv2[kind][x.n]={n:x.n,rel:x.rel.slice(),r:x.r.slice(),x:x.x}; added++; }
        if (dv2.trabajo){ dv2.trabajo.procesados=Math.min(dv2.trabajo.total,dv2.trabajo.procesados+added); dv2.trabajo.estado='procesando'; dv2.trabajo.actualizado_en=now; }
        eqSave(st); return eqLater({data:added,error:null});
      }
      if (short==='derivados_error'){
        if (dv2.trabajo && dv2.trabajo.estado!=='completado'){ dv2.trabajo.estado='error'; dv2.trabajo.error_codigo=String(p.p_codigo); dv2.trabajo.intentos++; }
        eqSave(st); return eqLater({data:null,error:null});
      }
      if (short==='derivados_finalizar'){
        if (dv2.listos) return eqLater({data:{ok:true,total_resultados:dv2.total},error:null});
        var nt2=Object.keys(dv2.tecnico).length, nu2=Object.keys(dv2.unidades).length, cod=null;
        if (nt2!==l.registros_tecnico || nu2!==l.registros_unidades) cod='DERIVADOS_INCOMPLETOS';
        else {
          var a=[], b=[];
          Object.keys(dv2.tecnico).forEach(function(t){ dv2.tecnico[t].rel.forEach(function(u){ a.push(t+':'+u); }); });
          Object.keys(dv2.unidades).forEach(function(u){ dv2.unidades[u].rel.forEach(function(t){ b.push(t+':'+u); }); });
          if (a.sort().join()!==b.sort().join()) cod='RELACIONES_INCONSISTENTES';
        }
        if (cod){ if (dv2.trabajo){ dv2.trabajo.estado='error'; dv2.trabajo.error_codigo=cod; dv2.trabajo.intentos++; } eqSave(st); return eqLater({data:{ok:false,codigo:cod},error:null}); }
        dv2.listos=true; dv2.total=eqPairs(dv2,l).length;
        if (dv2.trabajo){ dv2.trabajo.estado='completado'; dv2.trabajo.procesados=dv2.trabajo.total; dv2.trabajo.finalizado_en=now; }
        eqSave(st); return eqLater({data:{ok:true,total_resultados:dv2.total},error:null});
      }
      return err('Could not find the function public.posicion_uptime_equipos_'+short,'PGRST202');
    }
    function eqInfoRow(l){ return {lote_id:l.id,archivo_tecnico:l.archivo_tecnico,registros_tecnico:l.registros_tecnico,
      archivo_unidades:l.archivo_unidades,registros_unidades:l.registros_unidades,publicado_en:l.publicado_en,publicado_por:l.cargado_por_email}; }
    // eqLost:{rpc,call}: la escritura se confirma en el servidor pero el navegador pierde la respuesta.
    function eqRpc(name,p){
      var c=cfg(), short=name.replace('posicion_uptime_equipos_',''), n=(eqCalls[short]||0)+1;
      var lost=[].concat(c.eqLost||[]).some(function(x){ return x && x.rpc===short && (x.calls ? x.calls.indexOf(n)>=0 : n===x.call); });
      var r=eqRpcInner(name,p);
      if (!lost) return r;
      return Promise.resolve(r).then(function(){ return {data:null,error:{message:'TypeError: Failed to fetch',code:''}}; });
    }
    function eqRpcInner(name,p){
      var c=cfg(), short=name.replace('posicion_uptime_equipos_','');
      eqCalls[short]=(eqCalls[short]||0)+1;
      if (c.eqMissing) return err('Could not find the function public.'+name,'PGRST202');
      if (c.eqFail && c.eqFail.rpc===short && eqCalls[short]>=(c.eqFail.call||1) && eqCalls[short]<(c.eqFail.call||1)+(c.eqFail.times||1))
        return eqLater({data:null,error:{message:c.eqFail.message||'Failed to fetch',code:c.eqFail.code||''}}, c.eqFail.delayMs||0);
      // Migración 20261215 (consulta en el servidor): solo con eqServidor; sin ella, las RPC no existen.
      if (/^(buscar|derivados_|avance$|registros$)/.test(short) || (short==='iniciar' && 'p_huella' in p)) {
        if (!c.eqServidor) return err('Could not find the function public.'+name,'PGRST202');
        return eqSrvRpc(short,p);
      }
      if (!load()) return err('permission denied for function '+name,'42501');
      var role=curRole(), uid=load().user.id, st=eqStore(), admin=role==='admin'||role==='superadmin';
      if (short==='info'){
        if (['superadmin','admin','user'].indexOf(role)<0) return err('PU_NOT_AUTHORIZED','42501');
        return Promise.resolve({data:st.lotes.filter(function(l){ return l.estado==='publicado'; }).map(eqInfoRow),error:null});
      }
      if (!admin) return err('PU_NOT_AUTHORIZED','42501');
      var me=appTable().find(function(x){ return x.auth_user_id===uid; });
      if (short==='iniciar'){
        var f1=String(p.p_archivo_tecnico||'').trim(), f2=String(p.p_archivo_unidades||'').trim(), n1=p.p_registros_tecnico, n2=p.p_registros_unidades;
        if (!f1||!f2||f1.length>255||f2.length>255||!Number.isInteger(n1)||!Number.isInteger(n2)||n1<1||n2<1||n1>200000||n2>200000) return err('PU_EQUIPOS_INVALID_UPLOAD','22023');
        st.lotes=st.lotes.filter(function(l){ if(l.estado==='preparacion'&&l.cargado_por===uid){ delete st.tecnico[l.id]; delete st.unidades[l.id]; return false; } return true; });
        var id='l-'+Date.now().toString(36)+Math.random().toString(36).slice(2,8);
        st.lotes.push({id:id,estado:'preparacion',archivo_tecnico:f1,registros_tecnico:n1,archivo_unidades:f2,registros_unidades:n2,
          cargado_por:uid,cargado_por_email:me.email,creado_en:new Date().toISOString(),publicado_en:null});
        st.tecnico[id]=[]; st.unidades[id]=[]; eqSave(st); return Promise.resolve({data:id,error:null});
      }
      var l=st.lotes.find(function(x){ return x.id===p.p_lote_id && x.estado==='preparacion' && x.cargado_por===uid; });
      if (short==='agregar'){
        if (!l) return err('PU_EQUIPOS_UPLOAD_NOT_FOUND','P0002');
        var kind=p.p_tipo, rows=p.p_registros;
        if (['tecnico','unidades'].indexOf(kind)<0 || !Array.isArray(rows) || rows.length<1 || rows.length>2000) return err('PU_EQUIPOS_INVALID_ROWS','22023');
        // Idempotente (migración 20261215): una fila ya guardada con el mismo contenido se omite; con otro, se rechaza.
        var idem=!!c.eqServidor, max=kind==='tecnico'?l.registros_tecnico:l.registros_unidades, cur=st[kind][l.id], seen={}, add=[];
        cur.forEach(function(r){ seen[r.fila]=r; });
        for (var i=0;i<rows.length;i++){
          var e=rows[i], n=Number(e.n), r={fila:n}, any=false, long=false;
          EQF[kind].forEach(function(k){ var v=e[k]==null?'':String(e[k]); r[k]=v; if(v.trim()) any=true; if(v.length>500) long=true; });
          if (!Number.isInteger(n)||n<1||n>max||!any||long) return err('PU_EQUIPOS_INVALID_ROWS','22023');
          if (seen[n]){
            if (!idem) return err('PU_EQUIPOS_INVALID_ROWS','22023');
            if (JSON.stringify(seen[n])!==JSON.stringify(r)) return err('PU_EQUIPOS_ROW_MISMATCH','22023');
            continue;
          }
          seen[n]=r; add.push(r);
        }
        st[kind][l.id]=cur.concat(add); l.actualizado_en=new Date().toISOString(); eqSave(st); return Promise.resolve({data:add.length,error:null});
      }
      if (short==='publicar'){
        if (!l) return err('PU_EQUIPOS_UPLOAD_NOT_FOUND','P0002');
        if (st.tecnico[l.id].length!==l.registros_tecnico || st.unidades[l.id].length!==l.registros_unidades) return err('PU_EQUIPOS_INCOMPLETE','22023');
        var dv=(st.der||{})[l.id];
        if (dv && !dv.listos && (Object.keys(dv.tecnico).length || Object.keys(dv.unidades).length)) return err('PU_EQUIPOS_DERIVED_INCOMPLETE','22023');
        st.lotes=st.lotes.filter(function(x){ if(x.estado==='publicado'){ delete st.tecnico[x.id]; delete st.unidades[x.id]; return false; } return true; });
        l.estado='publicado'; l.publicado_en=new Date().toISOString(); eqSave(st);
        return Promise.resolve({data:[eqInfoRow(l)],error:null});
      }
      if (short==='descartar'){
        if (!l) return Promise.resolve({data:false,error:null});
        st.lotes=st.lotes.filter(function(x){ return x!==l; }); delete st.tecnico[l.id]; delete st.unidades[l.id]; if (st.der) delete st.der[l.id]; eqSave(st);
        return Promise.resolve({data:true,error:null});
      }
      if (short==='eliminar'){
        var pub=st.lotes.find(function(x){ return x.estado==='publicado'; }), n2=pub?pub.registros_tecnico+pub.registros_unidades:0;
        if (pub){ st.lotes=st.lotes.filter(function(x){ return x!==pub; }); delete st.tecnico[pub.id]; delete st.unidades[pub.id]; if (st.der) delete st.der[pub.id]; eqSave(st); }
        return Promise.resolve({data:n2,error:null});
      }
      return err('Could not find the function public.'+name,'PGRST202');
    }
    // ── Identificar renovaciones (emula la migración 20261211_catalogo_renovaciones.sql) ──
    var rnCalls={};
    var RN_G={serie:[32,33,34],cliente:[4,5,9,6],economico:[44],placas:[55],vin:[54],ids:[0,2,1,7,8,43]};
    RN_G.todos=[].concat(RN_G.serie,RN_G.cliente,RN_G.economico,RN_G.placas,RN_G.vin,RN_G.ids);
    function rnNorm(x){ return String(x==null?'':x).trim().normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase(); }
    var RKEY='sb-mock-renov';
    function rnSave(st){
      var n=0; Object.keys(st.reg).forEach(function(k){ n+=st.reg[k].length; });
      var cp={lotes:st.lotes,reg:st.reg};
      try{ if(n<=20000) localStorage.setItem(RKEY,JSON.stringify(cp)); else localStorage.removeItem(RKEY); }catch(e){ try{ localStorage.removeItem(RKEY); }catch(_){} }
    }
    function rnStore(){
      if (window.__rnMem) return window.__rnMem;
      try{ var v=localStorage.getItem(RKEY); if(v) return (window.__rnMem=JSON.parse(v)); }catch(e){}
      var st=window.__rnMem={lotes:[],reg:{}}, c=cfg();
      var seed=c.renovaciones, rows=null;
      if (c.rnSintetico){ rows=[]; for (var i=1;i<=c.rnSintetico.n;i++){ var a=new Array(62).fill(''); a[0]='SUS-'+i; a[1]='ESUS'+i; a[2]=String(i);
        a[4]='FLOTA '+(i%300); a[11]=i%4?'ACTIVA':'BAJA'; a[32]=String(352094080000000+i); a[44]='ECO-'+i;
        var f=i%82===0?null:new Date(Date.UTC(2024,0,1)+((i*37)%1460)*864e5).toISOString().slice(0,10); a[50]=f||''; rows.push({c:a,f:f}); }
        seed={file:'sintetico.xlsx',rows:rows}; }
      if (seed){
        var id='rl-seed', rs=(seed.rows||[]).map(function(r,k){ return {fila:k+1,campos:r.c.slice(),f:r.f||null}; });
        st.lotes.push({id:id,estado:'publicado',archivo:seed.file||'base.xlsx',registros:rs.length,con_fecha:rs.filter(function(r){return r.f;}).length,
          encabezados:seed.headers||Array.from({length:62},function(_,k){return 'Encabezado '+(k+1);}),cargado_por:'seed',
          cargado_por_email:seed.publishedBy||'admin@tecnomotum.com',publicado_en:seed.publishedAt||'2026-12-01T16:00:00Z'});
        st.reg[id]=rs;
      }
      return st;
    }
    function rnInfoRow(l){ return {lote_id:l.id,archivo:l.archivo,registros:l.registros,con_fecha:l.con_fecha,sin_fecha:l.registros-l.con_fecha,
      encabezados:l.encabezados,publicado_en:l.publicado_en,publicado_por:l.cargado_por_email}; }
    function rnLater(v,ms){ return new Promise(function(res){ setTimeout(function(){ res(v); }, ms||0); }); }
    function rnRpc(name,p){
      var c=cfg(), short=name.replace('posicion_uptime_renovaciones_','');
      rnCalls[short]=(rnCalls[short]||0)+1;
      if (c.rnMissing) return err('Could not find the function public.'+name,'PGRST202');
      if (c.rnNoResume && (short==='avance' || (short==='iniciar' && 'p_huella' in p))) return err('Could not find the function public.'+name,'PGRST202');
      if (c.rnFail && c.rnFail.rpc===short && rnCalls[short]>=(c.rnFail.call||1) && rnCalls[short]<(c.rnFail.call||1)+(c.rnFail.times||1))
        return rnLater({data:null,error:{message:c.rnFail.message||'Failed to fetch',code:c.rnFail.code||''}}, c.rnFail.delayMs||0);
      var lost = c.rnLost && c.rnLost.rpc===short && rnCalls[short]===c.rnLost.call;
      if (!load()) return err('permission denied for function '+name,'42501');
      var role=curRole(), uid=load().user.id, st=rnStore(), admin=role==='admin'||role==='superadmin';
      var pub=st.lotes.find(function(l){ return l.estado==='publicado'; });
      if (short==='info'){
        if (['superadmin','admin','user'].indexOf(role)<0) return err('PU_NOT_AUTHORIZED','42501');
        return rnLater({data:pub?[rnInfoRow(pub)]:[],error:null});
      }
      if (short==='buscar'){
        if (['superadmin','admin','user'].indexOf(role)<0) return err('PU_NOT_AUTHORIZED','42501');
        var hoy=p.p_hoy, est={todos:0,vencida:1,hoy:2,vigente:3,sin_fecha:4}[p.p_estado];
        if (!RN_G[p.p_campo] || est===undefined || !/^\d{4}-\d{2}-\d{2}$/.test(String(hoy||'')) || !(p.p_pagina>=1) ||
            !(p.p_por_pagina>=1 && p.p_por_pagina<=100) || String(p.p_texto||'').length>200) return err('PU_RENOVACIONES_INVALID_QUERY','22023');
        if (!pub) return rnLater({data:{publicado:false},error:null}, c.rnDelay);
        var q=rnNorm(p.p_texto), idx=RN_G[p.p_campo], m=[];
        st.reg[pub.id].forEach(function(r){
          if (q && !idx.some(function(i){ return rnNorm(r.campos[i]).indexOf(q)>=0; })) return;
          var g=!r.f?4:r.f<hoy?1:r.f===hoy?2:3; m.push({r:r,g:g});
        });
        var cnt=[0,0,0,0,0]; m.forEach(function(x){ cnt[x.g]++; });
        var fl=m.filter(function(x){ return !est || x.g===est; });
        fl.sort(function(a,b){ if(a.g!==b.g) return a.g-b.g;
          if(a.g===1&&a.r.f!==b.r.f) return a.r.f<b.r.f?1:-1; if(a.g===3&&a.r.f!==b.r.f) return a.r.f<b.r.f?-1:1; return a.r.fila-b.r.fila; });
        var from=(p.p_pagina-1)*p.p_por_pagina, page=fl.slice(from,from+p.p_por_pagina);
        return rnLater({data:{publicado:true,total:m.length,vencidas:cnt[1],hoy:cnt[2],vigentes:cnt[3],sin_fecha:cnt[4],filtrados:fl.length,
          registros:page.map(function(x){ return {fila:x.r.fila,fecha:x.r.f,campos:x.r.campos.slice(),
            coincide:q?idx.filter(function(i){ return rnNorm(x.r.campos[i]).indexOf(q)>=0; }):[]}; })},error:null}, c.rnDelay);
      }
      if (!admin) return err('PU_NOT_AUTHORIZED','42501');
      var me=appTable().find(function(x){ return x.auth_user_id===uid; });
      if (short==='iniciar'){
        var f=String(p.p_archivo||'').trim(), n=p.p_registros, nf=p.p_con_fecha, h=p.p_encabezados, hu=p.p_huella==null?null:p.p_huella;
        if (!f||f.length>255||!Number.isInteger(n)||n<1||n>300000||!Number.isInteger(nf)||nf<0||nf>n||!Array.isArray(h)||h.length!==62||
            h.some(function(x){ return typeof x!=='string'||x.length>255; })||(hu!==null&&!/^[0-9a-f]{64}$/.test(hu))) return err('PU_RENOVACIONES_INVALID_UPLOAD','22023');
        var lim=Date.now()-24*3600e3;
        st.lotes=st.lotes.filter(function(l){ if(l.estado==='preparacion'&&(l.cargado_por===uid||new Date(l.actualizado_en||l.creado_en).getTime()<lim)){ delete st.reg[l.id]; return false; } return true; });
        var id='rl-'+Date.now().toString(36)+Math.random().toString(36).slice(2,8), now=new Date().toISOString();
        st.lotes.push({id:id,estado:'preparacion',archivo:f,registros:n,con_fecha:nf,encabezados:h.slice(),cargado_por:uid,
          cargado_por_email:me.email,creado_en:now,actualizado_en:now,huella:hu,publicado_en:null});
        st.reg[id]=[]; rnSave(st); return rnLater({data:id,error:null});
      }
      if (short==='avance'){
        var cand=st.lotes.filter(function(x){ return x.estado==='preparacion' && x.cargado_por===uid && (p.p_lote_id==null || x.id===p.p_lote_id); })
          .sort(function(a,b){ return new Date(b.actualizado_en||b.creado_en)-new Date(a.actualizado_en||a.creado_en); });
        if (!cand.length) return rnLater({data:[],error:null});
        var lt=cand[0], rs=st.reg[lt.id], have=new Set(), fc=0, mxx=0;
        rs.forEach(function(r){ have.add(r.fila); if(r.f) fc++; if(r.fila>mxx) mxx=r.fila; });
        var pend=null;
        if (rs.length===mxx) pend=mxx>=lt.registros?null:mxx+1; else { for (var g=1; g<=lt.registros; g++) if(!have.has(g)){ pend=g; break; } }
        return rnLater({data:[{lote_id:lt.id,archivo:lt.archivo,registros:lt.registros,con_fecha:lt.con_fecha,huella:lt.huella||null,
          creado_en:lt.creado_en,actualizado_en:lt.actualizado_en||lt.creado_en,cargados:rs.length,fechas_cargadas:fc,primera_pendiente:pend,
          completo:rs.length===lt.registros&&pend===null&&fc===lt.con_fecha}],error:null});
      }
      var l=st.lotes.find(function(x){ return x.id===p.p_lote_id && x.estado==='preparacion' && x.cargado_por===uid; });
      if (short==='agregar'){
        if (!l) return err('PU_RENOVACIONES_UPLOAD_NOT_FOUND','P0002');
        var rows2=p.p_registros;
        if (!Array.isArray(rows2)||rows2.length<1||rows2.length>2000) return err('PU_RENOVACIONES_INVALID_ROWS','22023');
        var byF=window.__rnIdx&&window.__rnIdx.id===l.id&&window.__rnIdx.n===st.reg[l.id].length?window.__rnIdx.m:null;
        if (!byF){ byF=new Map(); st.reg[l.id].forEach(function(r){ byF.set(r.fila,r); }); }
        var add=[], seenB=new Map();
        for (var k=0;k<rows2.length;k++){
          var e=rows2[k], n2=Number(e.n), cc=e.c;
          if (!Number.isInteger(n2)||n2<1||n2>l.registros||!Array.isArray(cc)||cc.length!==62||
              cc.some(function(v){ return typeof v!=='string'||v.length>4000; })||!cc.some(function(v){ return v.trim(); })||
              (e.f!=null && !/^\d{4}-\d{2}-\d{2}$/.test(e.f))) return err('PU_RENOVACIONES_INVALID_ROWS','22023');
          var prev=byF.get(n2)||seenB.get(n2), r={fila:n2,campos:cc.slice(),f:e.f||null};
          if (prev){ if (JSON.stringify(prev.campos)!==JSON.stringify(r.campos)||prev.f!==r.f) return err('PU_RENOVACIONES_ROW_MISMATCH','22023'); continue; }
          seenB.set(n2,r); add.push(r);
        }
        add.forEach(function(r){ st.reg[l.id].push(r); byF.set(r.fila,r); });
        window.__rnIdx={id:l.id,n:st.reg[l.id].length,m:byF};
        l.actualizado_en=new Date().toISOString(); rnSave(st);
        if (lost) return rnLater({data:null,error:{message:'TypeError: Failed to fetch',code:''}});
        return rnLater({data:add.length,error:null});
      }
      if (short==='publicar'){
        if (!l) return err('PU_RENOVACIONES_UPLOAD_NOT_FOUND','P0002');
        var rr=st.reg[l.id], mn=Infinity, mx=0; rr.forEach(function(r){ if(r.fila<mn) mn=r.fila; if(r.fila>mx) mx=r.fila; });
        if (rr.length!==l.registros || mn!==1 || mx!==l.registros || rr.filter(function(r){ return r.f; }).length!==l.con_fecha) return err('PU_RENOVACIONES_INCOMPLETE','22023');
        st.lotes=st.lotes.filter(function(x){ if(x.estado==='publicado'){ delete st.reg[x.id]; return false; } return true; });
        rr.sort(function(a,b){ return a.fila-b.fila; }); window.__rnIdx=null;
        l.estado='publicado'; l.publicado_en=new Date().toISOString(); rnSave(st);
        if (lost) return rnLater({data:null,error:{message:'TypeError: Failed to fetch',code:''}});
        return rnLater({data:[rnInfoRow(l)],error:null});
      }
      if (short==='descartar'){
        if (!l) return rnLater({data:false,error:null});
        st.lotes=st.lotes.filter(function(x){ return x!==l; }); delete st.reg[l.id]; rnSave(st);
        return rnLater({data:true,error:null});
      }
      if (short==='eliminar'){
        var n3=pub?pub.registros:0;
        if (pub){ st.lotes=st.lotes.filter(function(x){ return x!==pub; }); delete st.reg[pub.id]; rnSave(st); }
        return rnLater({data:n3,error:null});
      }
      return err('Could not find the function public.'+name,'PGRST202');
    }
    // ── Identificar accesorios instalados (emula la migración 20261213_catalogo_accesorios.sql) ──
    var acCalls={}, AKEY='sb-mock-acc';
    var AC_TR_A='ÁÀÄÂÃÉÈËÊÍÌÏÎÓÒÖÔÕÚÙÜÛÑÇáàäâãéèëêíìïîóòöôõúùüûñç', AC_TR_B='AAAAAEEEEIIIIOOOOOUUUUNCaaaaaeeeeiiiiooooouuuunc';
    function acNorm(x){ var t=String(x==null?'':x).replace(/^[\s]+|[\s]+$/g,''), o=''; for (var i=0;i<t.length;i++){ var k=AC_TR_A.indexOf(t[i]); o+=k>=0?AC_TR_B[k]:t[i]; } return o.toLowerCase(); }
    function acClasificar(v){
      v=acNorm(v);
      if (v==='not found sensor'||v==='not found addon') return ['sin_informacion','sin_identificar'];
      var d=v.replace(/^.*,/,'').trim().replace(/\s+/g,' ');
      return d==='no aplica'?['no_aplica','no_aplica']:d==='instalado'?['aplica','instalado']:d==='no instalado'?['aplica','no_instalado']
        :d==='desinstalado'?['aplica','desinstalado']:['sin_informacion','por_clasificar'];
    }
    var AC_ACC={buzzer_md:[5],buzzer_core:[6],voice_kit:[7],paro_md:[8],paro_core:[9],asistencia_md:[10],asistencia_core:[11],panico_md:[12],
      panico_core:[13],antitamper_md:[14],antitamper_core:[15],satelital:[16],todos:[5,6,7,8,9,10,11,12,13,14,15,16]};
    var AC_CAMPO={todos:[1,0,2,3],cliente:[1],id_cliente:[0],economico:[2],asset:[3]};
    function acPos(c){ var v=String(c[4]==null?'':c[4]).trim().toLowerCase(); return v==='true'?'habilitada':v==='false'?'deshabilitada':'sin_dato'; }
    function acReg(n,c){ return {fila:n,campos:c,b:[acNorm(c[0]),acNorm(c[1]),acNorm(c[2]),acNorm(c[3])]}; }
    function acSave(st){
      var n=0; Object.keys(st.reg).forEach(function(k){ n+=st.reg[k].length; });
      try{ if(n<=20000) localStorage.setItem(AKEY,JSON.stringify({lotes:st.lotes,reg:Object.keys(st.reg).reduce(function(o,k){ o[k]=st.reg[k].map(function(r){ return [r.fila,r.campos]; }); return o; },{})}));
           else localStorage.removeItem(AKEY); }catch(e){ try{ localStorage.removeItem(AKEY); }catch(_){} }
    }
    function acStore(){
      if (window.__acMem) return window.__acMem;
      try{ var v=localStorage.getItem(AKEY); if(v){ var o=JSON.parse(v), st0={lotes:o.lotes,reg:{}};
        Object.keys(o.reg).forEach(function(k){ st0.reg[k]=o.reg[k].map(function(x){ return acReg(x[0],x[1]); }); }); return (window.__acMem=st0); } }catch(e){}
      var st=window.__acMem={lotes:[],reg:{}}, c=cfg(), seed=c.accesorios, rows=null;
      if (c.acRealUrl){ var x=new XMLHttpRequest(); x.open('GET',c.acRealUrl,false); x.send();
        rows=x.responseText.split('\n').filter(Boolean).map(function(l){ return JSON.parse(l).c; }); seed={file:'Reporte de dispositivos por unidad.xlsx',rows:rows}; }
      else if (c.acSintetico){ rows=[]; var V=['NOT FOUND SENSOR','E2, status:1, Instalado','E2, status:0, No Instalado','S1, status:0, No aplica','status: 0, Desinstalado',''];
        for (var i=1;i<=c.acSintetico.n;i++){ var a=[String(1000+i%400),'CLIENTE '+(i%400),'ECO-'+(i%5000),String(100000+i),i%37?'true':'false'];
          for (var k=5;k<=16;k++) a.push(V[(i*k)%V.length]); rows.push(a); }
        seed={file:'sintetico.xlsx',rows:rows}; }
      if (seed){
        var id='al-seed', rs=(seed.rows||[]).map(function(r,k){ return acReg(k+1,r.slice()); });
        var val={}; rs.forEach(function(r){ for (var q=5;q<=16;q++) val[r.campos[q]]=1; });
        var cl={}; rs.forEach(function(r){ cl[r.campos[0]]=1; });
        st.lotes.push({id:id,estado:'publicado',archivo:seed.file||'reporte.xlsx',registros:rs.length,valores:Object.keys(val),
          encabezados:seed.headers||Array.from({length:17},function(_,k){return 'col_'+(k+1);}),cargado_por:'seed',clientes:Object.keys(cl).length,
          pos_habilitada:rs.filter(function(r){ return acPos(r.campos)==='habilitada'; }).length,
          pos_deshabilitada:rs.filter(function(r){ return acPos(r.campos)==='deshabilitada'; }).length,
          cargado_por_email:seed.publishedBy||'admin@tecnomotum.com',publicado_en:seed.publishedAt||'2026-12-01T16:00:00Z'});
        st.reg[id]=rs;
      }
      return st;
    }
    function acInfoRow(l){ return {lote_id:l.id,archivo:l.archivo,registros:l.registros,clientes:l.clientes,pos_habilitada:l.pos_habilitada,
      pos_deshabilitada:l.pos_deshabilitada,encabezados:l.encabezados,publicado_en:l.publicado_en,publicado_por:l.cargado_por_email}; }
    function acFiltrar(st,l,p,despues){
      var ok={campo:AC_CAMPO[p.p_campo],acc:AC_ACC[p.p_accesorio]};
      if (!ok.campo||!ok.acc||['todos','instalado','no_instalado','desinstalado','no_aplica','sin_identificar'].indexOf(p.p_estado)<0||
          ['todos','aplica','no_aplica','sin_informacion'].indexOf(p.p_aplicabilidad)<0||['todos','habilitada','deshabilitada','sin_dato'].indexOf(p.p_posicion)<0||
          String(p.p_texto||'').length>200) return null;
      var q=acNorm(p.p_texto), vals=null;
      if (p.p_estado!=='todos'||p.p_aplicabilidad!=='todos'){ vals={}; (l.valores||[]).forEach(function(v){ var c=acClasificar(v);
        if ((p.p_estado==='todos'||c[1]===p.p_estado||(p.p_estado==='sin_identificar'&&c[1]==='por_clasificar'))&&(p.p_aplicabilidad==='todos'||c[0]===p.p_aplicabilidad)) vals[v]=1; }); }
      var bi={1:1,0:0,2:2,3:3}, idxB=ok.campo.map(function(i){ return [1,0,2,3].indexOf(i)>=0?{1:1,0:0,2:2,3:3}[i]:i; });
      return st.reg[l.id].filter(function(r){
        if (r.fila<=(despues||0)) return false;
        if (q && !ok.campo.some(function(i){ return r.b[i].indexOf(q)>=0; })) return false;
        if (vals && !ok.acc.some(function(i){ return vals[r.campos[i]]; })) return false;
        if (p.p_posicion!=='todos' && acPos(r.campos)!==p.p_posicion) return false;
        return true;
      }).sort(function(a,b){ return a.fila-b.fila; });
    }
    function acClases(c){ var o=[]; for (var i=5;i<=16;i++) o.push(acClasificar(c[i])); return o; }
    function acLater(v,ms){ return new Promise(function(res){ setTimeout(function(){ res(v); }, ms||0); }); }
    function acRpc(name,p){
      var c=cfg(), short=name.replace('posicion_uptime_accesorios_','');
      acCalls[short]=(acCalls[short]||0)+1;
      if (c.acMissing) return err('Could not find the function public.'+name,'PGRST202');
      if (c.acFail && c.acFail.rpc===short && acCalls[short]>=(c.acFail.call||1) && acCalls[short]<(c.acFail.call||1)+(c.acFail.times||1))
        return acLater({data:null,error:{message:c.acFail.message||'Failed to fetch',code:c.acFail.code||''}}, c.acFail.delayMs||0);
      var lost = c.acLost && c.acLost.rpc===short && acCalls[short]===c.acLost.call;
      if (!load()) return err('permission denied for function '+name,'42501');
      var role=curRole(), uid=load().user.id, st=acStore(), admin=role==='admin'||role==='superadmin';
      var pub=st.lotes.find(function(l){ return l.estado==='publicado'; }), reader=['superadmin','admin','user'].indexOf(role)>=0;
      if (short==='info'){ if (!reader) return err('PU_NOT_AUTHORIZED','42501'); return acLater({data:pub?[acInfoRow(pub)]:[],error:null}); }
      if (short==='buscar'){
        if (!reader) return err('PU_NOT_AUTHORIZED','42501');
        if (!(p.p_pagina>=1&&p.p_pagina<=100000)||!(p.p_por_pagina>=1&&p.p_por_pagina<=100)) return err('PU_ACCESORIOS_INVALID_QUERY','22023');
        if (!pub) return acLater({data:{publicado:false},error:null}, c.acDelay);
        var m=acFiltrar(st,pub,p,0); if (!m) return err('PU_ACCESORIOS_INVALID_QUERY','22023');
        var q=acNorm(p.p_texto), idx=AC_CAMPO[p.p_campo], cl={};
        m.forEach(function(r){ cl[r.campos[0]]=1; });
        var from=(p.p_pagina-1)*p.p_por_pagina;
        return acLater({data:{publicado:true,total:m.length,clientes:Object.keys(cl).length,
          pos_habilitada:m.filter(function(r){ return acPos(r.campos)==='habilitada'; }).length,
          pos_deshabilitada:m.filter(function(r){ return acPos(r.campos)==='deshabilitada'; }).length,
          pos_sin_dato:m.filter(function(r){ return acPos(r.campos)==='sin_dato'; }).length,
          registros:m.slice(from,from+p.p_por_pagina).map(function(r){ return {fila:r.fila,campos:r.campos.slice(),clases:acClases(r.campos),
            coincide:q?idx.filter(function(i){ return r.b[i].indexOf(q)>=0; }):[]}; })},error:null}, c.acDelay);
      }
      if (short==='exportar'){
        if (!reader) return err('PU_NOT_AUTHORIZED','42501');
        if (!(p.p_despues_de>=0)||!(p.p_limite>=1&&p.p_limite<=5000)) return err('PU_ACCESORIOS_INVALID_QUERY','22023');
        if (!pub) return acLater({data:{publicado:false},error:null});
        var m2=acFiltrar(st,pub,p,p.p_despues_de); if (!m2) return err('PU_ACCESORIOS_INVALID_QUERY','22023');
        var pg=m2.slice(0,p.p_limite);
        return acLater({data:{publicado:true,lote_id:pub.id,registros:pg.map(function(r){ return {fila:r.fila,campos:r.campos.slice(),clases:acClases(r.campos)}; }),
          ultima_fila:pg.length?pg[pg.length-1].fila:null},error:null}, c.acDelay);
      }
      if (!admin) return err('PU_NOT_AUTHORIZED','42501');
      var me=appTable().find(function(x){ return x.auth_user_id===uid; });
      if (short==='iniciar'){
        var f=String(p.p_archivo||'').trim(), n=p.p_registros, h=p.p_encabezados, hu=p.p_huella==null?null:p.p_huella;
        if (!f||f.length>255||!Number.isInteger(n)||n<1||n>300000||!Array.isArray(h)||h.length!==17||
            h.some(function(x){ return typeof x!=='string'||x.length>255; })||(hu!==null&&!/^[0-9a-f]{64}$/.test(hu))) return err('PU_ACCESORIOS_INVALID_UPLOAD','22023');
        var lim=Date.now()-24*3600e3;
        st.lotes=st.lotes.filter(function(l){ if(l.estado==='preparacion'&&(l.cargado_por===uid||new Date(l.actualizado_en||l.creado_en).getTime()<lim)){ delete st.reg[l.id]; return false; } return true; });
        var id='al-'+Date.now().toString(36)+Math.random().toString(36).slice(2,8), now=new Date().toISOString();
        st.lotes.push({id:id,estado:'preparacion',archivo:f,registros:n,encabezados:h.slice(),valores:[],cargado_por:uid,
          cargado_por_email:me.email,creado_en:now,actualizado_en:now,huella:hu,publicado_en:null});
        st.reg[id]=[]; acSave(st); return acLater({data:id,error:null});
      }
      if (short==='avance'){
        var cand=st.lotes.filter(function(x){ return x.estado==='preparacion' && x.cargado_por===uid && (p.p_lote_id==null || x.id===p.p_lote_id); })
          .sort(function(a,b){ return new Date(b.actualizado_en||b.creado_en)-new Date(a.actualizado_en||a.creado_en); });
        if (!cand.length) return acLater({data:[],error:null});
        var lt=cand[0], rs=st.reg[lt.id], have=new Set(), mxx=0;
        rs.forEach(function(r){ have.add(r.fila); if(r.fila>mxx) mxx=r.fila; });
        var pend=null;
        if (rs.length===mxx) pend=mxx>=lt.registros?null:mxx+1; else { for (var g=1; g<=lt.registros; g++) if(!have.has(g)){ pend=g; break; } }
        return acLater({data:[{lote_id:lt.id,archivo:lt.archivo,registros:lt.registros,huella:lt.huella||null,creado_en:lt.creado_en,
          actualizado_en:lt.actualizado_en||lt.creado_en,cargados:rs.length,primera_pendiente:pend,completo:rs.length===lt.registros&&pend===null}],error:null});
      }
      var l=st.lotes.find(function(x){ return x.id===p.p_lote_id && x.estado==='preparacion' && x.cargado_por===uid; });
      if (short==='agregar'){
        if (!l) return err('PU_ACCESORIOS_UPLOAD_NOT_FOUND','P0002');
        var rows2=p.p_registros;
        if (!Array.isArray(rows2)||rows2.length<1||rows2.length>2000) return err('PU_ACCESORIOS_INVALID_ROWS','22023');
        var byF=window.__acIdx&&window.__acIdx.id===l.id&&window.__acIdx.n===st.reg[l.id].length?window.__acIdx.m:null;
        if (!byF){ byF=new Map(); st.reg[l.id].forEach(function(r){ byF.set(r.fila,r); }); }
        var add=[], seenB=new Map();
        for (var k=0;k<rows2.length;k++){
          var e=rows2[k], n2=Number(e.n), cc=e.c;
          if (!Number.isInteger(n2)||n2<1||!Array.isArray(cc)||cc.length!==17||cc.some(function(v){ return typeof v!=='string'||v.length>2000; })||
              !cc.some(function(v){ return v.trim(); })) return err('PU_ACCESORIOS_INVALID_ROWS','22023');
          if (n2>l.registros) return err('PU_ACCESORIOS_INVALID_ROWS','22023');
          var prev=byF.get(n2)||seenB.get(n2);
          if (prev){ if (JSON.stringify(prev.campos)!==JSON.stringify(cc)) return err('PU_ACCESORIOS_ROW_MISMATCH','22023'); continue; }
          var r=acReg(n2,cc.slice()); seenB.set(n2,r); add.push(r);
        }
        var vs=new Set(l.valores);
        add.forEach(function(r){ st.reg[l.id].push(r); byF.set(r.fila,r); for (var q=5;q<=16;q++) vs.add(r.campos[q]); });
        l.valores=Array.from(vs); window.__acIdx={id:l.id,n:st.reg[l.id].length,m:byF};
        l.actualizado_en=new Date().toISOString(); acSave(st);
        if (lost) return acLater({data:null,error:{message:'TypeError: Failed to fetch',code:''}});
        return acLater({data:add.length,error:null});
      }
      if (short==='publicar'){
        if (!l) return err('PU_ACCESORIOS_UPLOAD_NOT_FOUND','P0002');
        var rr=st.reg[l.id], mn=Infinity, mx=0; rr.forEach(function(r){ if(r.fila<mn) mn=r.fila; if(r.fila>mx) mx=r.fila; });
        if (rr.length!==l.registros || mn!==1 || mx!==l.registros) return err('PU_ACCESORIOS_INCOMPLETE','22023');
        st.lotes=st.lotes.filter(function(x){ if(x.estado==='publicado'){ delete st.reg[x.id]; return false; } return true; });
        rr.sort(function(a,b){ return a.fila-b.fila; }); window.__acIdx=null;
        var cl2={}; rr.forEach(function(r){ cl2[r.campos[0]]=1; });
        l.clientes=Object.keys(cl2).length; l.pos_habilitada=rr.filter(function(r){ return acPos(r.campos)==='habilitada'; }).length;
        l.pos_deshabilitada=rr.filter(function(r){ return acPos(r.campos)==='deshabilitada'; }).length;
        l.estado='publicado'; l.publicado_en=new Date().toISOString(); acSave(st);
        if (lost) return acLater({data:null,error:{message:'TypeError: Failed to fetch',code:''}});
        return acLater({data:[acInfoRow(l)],error:null});
      }
      if (short==='descartar'){
        if (!l) return acLater({data:false,error:null});
        st.lotes=st.lotes.filter(function(x){ return x!==l; }); delete st.reg[l.id]; acSave(st);
        return acLater({data:true,error:null});
      }
      if (short==='eliminar'){
        var n3=pub?pub.registros:0;
        if (pub){ st.lotes=st.lotes.filter(function(x){ return x!==pub; }); delete st.reg[pub.id]; acSave(st); }
        return acLater({data:n3,error:null});
      }
      return err('Could not find the function public.'+name,'PGRST202');
    }
    return {auth:auth, from:from, rpc:rpc};
  }
  window.supabase={createClient:createClient};
})();
