import { $ } from '../core/dom.js';
import { cloudMode, cloudContext, cloudSwitching, setCloudSwitching, initializeSession } from '../core/session.js';
import { cloudPending, cloudManagementPending, cloudManagementRequest } from '../core/api.js';

export async function switchCloudSpace(){
 const selector=$('#cloudSpaceSelect'),error=$('#cloudSpaceError');
 const target=Number(selector.value);
 if(!cloudContext||cloudSwitching||target===cloudContext.space)return;
 if(cloudPending||cloudManagementPending||cloudMembershipBusy||document.querySelector('dialog[open]')){selector.value=String(cloudContext.space);error.textContent='Espera a que terminen las operaciones y cierra los formularios.';error.hidden=false;return;}
 setCloudSwitching(true);
 selector.disabled=true;error.hidden=true;
 document.querySelectorAll('main > section, nav').forEach(element=>{element.inert=true;element.style.visibility='hidden';});
 try{
  const response=await fetch('/api/spaces/active',{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRF-Token':cloudContext.csrf},body:JSON.stringify({space_id:target})});
  if(!response.ok)throw Error('No se pudo cambiar de espacio');
  const result=await response.json();
  if(result.active_space_id!==target)throw Error('No se pudo confirmar el espacio');
  document.body.replaceChildren();
  location.reload();
 }catch(e){setCloudSwitching(false);document.querySelectorAll('main > section, nav').forEach(element=>{element.inert=false;element.style.visibility='';});selector.value=String(cloudContext.space);selector.disabled=false;error.textContent=e.message;error.hidden=false;}
}
export function openCloudManagement(){
 if(!cloudContext||cloudSwitching)return;
 $('#cloudManagementStatus').textContent='';
 if(cloudManagementPending||cloudMembershipBusy)return;
 $('#cloudManagement').showModal();
 loadCloudMembership();
}
export async function logoutCloud(){
 const status=$('#cloudManagementStatus'),button=$('#cloudLogout');
 if(cloudPending||cloudManagementPending||cloudMembershipBusy||cloudSwitching){status.textContent='Espera a que terminen las operaciones.';return;}
 button.disabled=true;
 try{
  await cloudManagementRequest('/logout',{});
  document.body.replaceChildren();location.replace('/login');
 }catch(error){status.textContent=error.message;button.disabled=false;}
}
export let cloudMembershipBusy=false;
async function loadCloudMembership(){
 const panel=$('#cloudMembership'),status=$('#cloudManagementStatus');
 panel.hidden=true;
 $('#cloudMemberConfirm').hidden=true;
 if(cloudContext.kind!=='shared')return;
 try{
  const result=await cloudManagementRequest('/api/spaces/members',{space_id:cloudContext.space});
  const owner=result.role==='owner';
  $('#cloudInviteForm').hidden=!owner;
  $('#cloudLeave').hidden=result.role!=='member';
  for(const [id,items,action,label] of [
   ['cloudMemberList',result.members||[],'remove-member','Eliminar miembro'],
   ['cloudInvitationList',result.invitations||[],'revoke','Revocar invitación']
  ]){
   const list=$('#'+id);list.replaceChildren();
   if(!owner)continue;
   const heading=document.createElement('h4');heading.textContent=id==='cloudMemberList'?'Miembros':'Invitaciones pendientes';list.append(heading);
   for(const item of items){
    const row=document.createElement('div'),button=document.createElement('button'),email=document.createElement('span');
    email.textContent=item.email;button.type='button';button.className='b';button.textContent=label;
    button.onclick=()=>cloudMembershipAction(action,action==='revoke'?{email:item.email}:{member_id:item.id},label+': '+item.email+'?');
    row.append(email,button);list.append(row);
   }
  }
  panel.hidden=false;
 }catch(error){status.textContent=error.message;}
}
export function cloudMembershipAction(action,body,message){
 if(cloudMembershipBusy||cloudManagementPending)return;
 $('#cloudMemberConfirmText').textContent=message;
 $('#cloudMemberConfirm').hidden=false;
 $('#cloudMemberConfirmYes').onclick=async()=>{
  if(cloudMembershipBusy||cloudManagementPending)return;
  cloudMembershipBusy=true;$('#cloudMemberConfirm').hidden=true;
  try{
   await cloudManagementRequest('/api/spaces/'+action,{...body,space_id:cloudContext.space});
   if(action==='leave'){document.body.replaceChildren();location.reload();return;}
   await loadCloudMembership();
  }catch(error){const status=$('#cloudManagementStatus');if(status)status.textContent=error.message;}
  finally{cloudMembershipBusy=false;}
 };
}
export async function inviteCloudMember(event){
 event.preventDefault();
 if(cloudMembershipBusy||cloudManagementPending)return;
 cloudMembershipBusy=true;
 const button=event.currentTarget.querySelector('button'),status=$('#cloudManagementStatus');
 button.disabled=true;
 try{
  await cloudManagementRequest('/api/spaces/invite',{space_id:cloudContext.space,email:$('#cloudInviteEmail').value.trim()});
  $('#cloudInviteEmail').value='';status.textContent='Invitación enviada.';
  await loadCloudMembership();
 }catch(error){status.textContent=error.message;}
 finally{cloudMembershipBusy=false;button.disabled=false;}
}
export async function createCloudSpace(event){
 event.preventDefault();
 const form=event.currentTarget,button=form.querySelector('button[type=submit]'),status=$('#cloudManagementStatus');
 const name=$('#cloudSpaceName').value.trim();
 if(!name||button.disabled||cloudManagementPending||cloudMembershipBusy||cloudPending)return;
 button.disabled=true;
 try{
  await cloudManagementRequest('/api/spaces',{name});
  document.body.replaceChildren();
  location.reload();
 }catch(error){status.textContent=error.message;button.disabled=false;}
}

export async function initializeSpaces() {
 if (!cloudMode) return true;
 const snapshot=await initializeSession();
 if (!snapshot) return false;
  const selector=$('#cloudSpaceSelect');
  selector.replaceChildren(...snapshot.spaces.map(space=>new Option(space.kind==='personal'?'Personal':space.name+' · Compartido',String(space.id))));
  selector.value=String(cloudContext.space);
  $('#cloudSpaceBar').hidden=false;
 return true;
 }
