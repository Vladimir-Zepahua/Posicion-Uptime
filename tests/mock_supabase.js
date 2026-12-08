/* Simulación local de @supabase/supabase-js v2 para las pruebas (sin red).
   Configuración: window.__SB_MOCK__ = { session:{user}|null, users:{<auth_user_id>: fila de app_users},
   oauthUser:{...} (usuario que "regresa" de Google), queryError:bool, persistKey,
   authUsers:[{id,email,provider?,providers:['google'|'email'...],identityEmail?,deleted?}] (provider = proveedor
   principal, raw_app_meta_data.provider; por defecto providers[0]) (cuentas que YA existen en
   auth.users; el trigger de INSERT no vuelve a ejecutarse para ellas al iniciar sesión) }.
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
    function rpc(name,params){
      calls.push({fn:'rpc',name:name,params:params});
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
    return {auth:auth, from:from, rpc:rpc};
  }
  window.supabase={createClient:createClient};
})();
