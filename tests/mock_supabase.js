/* Simulación local de @supabase/supabase-js v2 para las pruebas (sin red).
   Configuración: window.__SB_MOCK__ = { session:{user}|null, users:{<auth_user_id>: fila de app_users},
   oauthUser:{...} (usuario que "regresa" de Google), queryError:bool, persistKey }.
   La sesión se guarda en localStorage para emular la persistencia de Supabase Auth entre recargas.
   La consulta a app_users emula RLS: solo devuelve la fila cuyo auth_user_id es el de la sesión. */
(function(){
  var KEY='sb-mock-session';
  var calls = window.__sbCalls = window.__sbCalls || [];
  function cfg(){ return window.__SB_MOCK__ || {}; }
  function load(){ try{ var v=localStorage.getItem(KEY); return v?JSON.parse(v):null; }catch(e){ return null; } }
  function save(s){ try{ s?localStorage.setItem(KEY,JSON.stringify(s)):localStorage.removeItem(KEY); }catch(e){} }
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
        var s={access_token:'mock',user:u}; save(s); emit('SIGNED_IN',s); return Promise.resolve({data:{session:s},error:null}); },
      signOut:function(){ calls.push({fn:'signOut'}); var had=!!load(); save(null); if(had) emit('SIGNED_OUT',null); return Promise.resolve({error:null}); }
    };
    function from(table){
      var q={table:table,filters:[]};
      var b={ select:function(c){ q.select=c; return b; }, eq:function(c,v){ q.filters.push([c,v]); return b; },
        maybeSingle:function(){ calls.push({fn:'query',q:q});
          if (cfg().queryError) return Promise.resolve({data:null,error:{message:'network'}});
          var s=load(), uid=s&&s.user&&s.user.id, rows=cfg().users||{};
          var row = (uid && rows[uid]) ? rows[uid] : null;                       // RLS: solo la fila propia
          var ok = row && q.filters.every(function(f){ return String(row[f[0]])===String(f[1]); });
          return Promise.resolve({data: ok ? JSON.parse(JSON.stringify(row)) : null, error:null}); } };
      return b;
    }
    return {auth:auth, from:from};
  }
  window.supabase={createClient:createClient};
})();
