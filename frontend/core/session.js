export const cloudMode=document.documentElement.dataset.cloud==='true';
export let cloudContext=null;
export let cloudSwitching=false;
export function invalidateCloudPage(message){
 cloudContext=null;cloudSwitching=true;
 document.body.replaceChildren();
 const notice=document.createElement('p'),link=document.createElement('a');
 notice.textContent=message;link.href='/';link.textContent='Volver a cargar';
 document.body.append(notice,link);
}
if(cloudMode){
 window.addEventListener('pagehide',event=>{
  if(event.persisted)invalidateCloudPage('Comprueba de nuevo tu sesión.');
 });
 window.addEventListener('pageshow',event=>{if(event.persisted)location.reload();});
}

export function setCloudSwitching(switching) { cloudSwitching = switching; }

export function expireSession() {
    cloudContext = null;
    cloudSwitching = true;
    document.body.replaceChildren();
    location.replace('/login');
}

export async function initializeSession() {
  const sessionResponse=await fetch('/session',{cache:'no-store',credentials:'same-origin'});
  if(!sessionResponse.ok)throw Error('No se pudo comprobar la sesión');
  const session=await sessionResponse.json();
  if(!session.authenticated){location.replace('/login');return null;}
  const response=await fetch('/api/spaces',{cache:'no-store',credentials:'same-origin'});
  if(!response.ok)throw Error('No se pudieron cargar los espacios');
  const snapshot=await response.json();
  if(typeof session.csrf!=='string'||!session.csrf||!Number.isSafeInteger(snapshot.active_space_id)||snapshot.active_space_id<=0||!Array.isArray(snapshot.spaces)||!snapshot.spaces.some(s=>s.id===snapshot.active_space_id))throw Error('Espacio no disponible');
  cloudContext=Object.freeze({space:snapshot.active_space_id,csrf:session.csrf,kind:snapshot.spaces.find(s=>s.id===snapshot.active_space_id).kind});
  return snapshot;
}
