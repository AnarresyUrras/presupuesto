import { $ } from '../core/dom.js';

export const X=(kind,id)=>`<button data-action="deleteSettingsItem" data-mode="${kind}" data-id="${Number(id)}" title="Eliminar" style="border:0;background:none;color:var(--mu);cursor:pointer">✕</button>`;
let settingsAction=null;
export function askSettings(text,action){settingsAction=action;$('#settingsConfirmText').textContent=text;$('#settingsConfirmError').textContent='';$('#settingsConfirm').showModal();}
export async function confirmSettingsAction(){const button=$('#settingsConfirmButton');button.disabled=true;try{await settingsAction();$('#settingsConfirm').close();}catch(e){$('#settingsConfirmError').textContent=e.message;}finally{button.disabled=false;}}
