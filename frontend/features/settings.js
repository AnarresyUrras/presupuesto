import { $, esc } from '../core/dom.js';
import { api, J, Q, D } from '../core/api.js';
import { cats } from '../core/catalog.js';
import { X, askSettings } from './settings-ui.js';
import { recs } from './recurring.js';

export async function upload(){const f=$('#file').files[0];if(!f){$('#res').textContent='Elige un archivo .xlsx.';return}
 const u=new Uint8Array(await f.arrayBuffer());let s='';for(let i=0;i<u.length;i+=32768)s+=String.fromCharCode(...u.subarray(i,i+32768));
 const r=await api('import',J('POST',{data:btoa(s)}));
 $('#res').textContent=r.error||`Importados ${r.n} movimientos de ${r.years.join(', ')||'ningún año'}${r.bal?` y ${r.bal} saldos`:''}.`;cats();}
export function wipe(scope){askSettings(scope==='all'?'¿Borrar TODOS los movimientos, incluidos los manuales?':'¿Borrar todo lo importado? Lo escrito a mano se conserva.',async()=>{const r=await Q('wipe',{scope});if(r.error)throw Error(r.error);$('#settingsStatus-data').textContent='Datos borrados.';cats();});}

export async function ren(){const n=$('#nw').value.trim();if(!n)return;await api('rename',J('POST',{old:$('#cs').value,new:n}));$('#nw').value='';cats();}
export function settingsHome(){$('#settingsHub').hidden=false;$('#heading-i').hidden=false;document.querySelectorAll('.settings-panel').forEach(p=>p.hidden=true);window.scrollTo(0,0);}
export function openSettings(id){settingsHome();$('#settingsHub').hidden=true;$('#heading-i').hidden=true;$('#settings-'+id).hidden=false;window.scrollTo(0,0);}
export function settings(){settingsHome();cats();rules();recs();}
export function deleteSettingsItem(type,id){askSettings(type==='rec'?'¿Eliminar el movimiento recurrente y sus ocurrencias desde este mes?':'¿Eliminar esta regla automática?',async()=>{const r=await D(type,id);if(r.error)throw Error(r.error);await (type==='rec'?recs():rules());});}
async function rules(){const R=await api('rule');$('#rr').innerHTML=R.map(r=>`<div class="row" style="margin:4px 0">«${esc(r.pattern.startsWith('n26-merchant:')?'N26 · '+r.pattern.slice(13):r.pattern)}» → <b>${esc(r.category||'—')}</b> <small>${esc(r.tags||'')}</small>${X('rule',r.id)}</div>`).join('');}
export async function addRule(){const b={pattern:$('#rp').value.trim(),category:$('#rc').value.trim(),tags:$('#rt').value.replace(/\s*,\s*/g,',').trim()};if(!b.pattern||(!b.category&&!b.tags))return;await Q('rule',b);$('#rp').value=$('#rc').value=$('#rt').value='';rules();}
export async function applyRules(){const r=await Q('apply_rules',{});$('#settingsStatus-rules').textContent=`Reglas aplicadas a ${r.n} movimientos.`;}
