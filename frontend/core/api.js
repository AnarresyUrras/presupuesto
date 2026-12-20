import { cloudMode, cloudContext, cloudSwitching, invalidateCloudPage, expireSession } from './session.js';

export let cloudPending=0;

export async function api(p,o){
 if(!cloudMode)return fetch('/api/'+p,o).then(r=>r.json());
 if(!cloudContext||cloudSwitching)throw Error('Espacio no disponible');
 cloudPending++;
 try{
 const headers=new Headers(o?.headers);
 headers.set('X-Space-ID',String(cloudContext.space));
 headers.set('X-CSRF-Token',cloudContext.csrf);
 const response=await fetch('/api/'+p,{...o,headers,cache:'no-store',credentials:'same-origin'});
 if(response.status===401){expireSession();throw Error('Sesión caducada');}
 if(response.status===403||(response.status===400&&(!o?.method||o.method==='GET'))){
  invalidateCloudPage('El acceso al espacio ya no está disponible.');
  throw Error('Acceso no disponible');
 }
 const result=await response.json();
 if(!response.ok&&(!o?.method||o.method==='GET'))throw Error(result.error||'Acceso no disponible');
 return result;
 }finally{cloudPending--;}
}
export let cloudManagementPending=0;
export async function cloudManagementRequest(path,body){
 if(!cloudContext||cloudSwitching)throw Error('Espacio no disponible');
 cloudManagementPending++;
 try{
 const response=await fetch(path,{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRF-Token':cloudContext.csrf},body:JSON.stringify(body)});
 if(response.status===401){document.body.replaceChildren();location.replace('/login');throw Error('Sesión caducada');}
 if(!response.ok)throw Error('No se pudo completar la operación');
 return await response.json();
 }finally{cloudManagementPending--;}
}
export const J=(m,b)=>({method:m,headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
export const Q=(p,b)=>api(p,J('POST',b));
export const D=(t,id)=>api(t+'/'+id,{method:'DELETE'});
