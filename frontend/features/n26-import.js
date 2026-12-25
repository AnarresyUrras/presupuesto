import { $ } from '../core/dom.js';
import { Q, api } from '../core/api.js';
import { cloudMode, cloudContext } from '../core/session.js';
import { eur } from '../core/format.js';
import { list } from './movements.js';

let review=null, data=null, busy=false, selections=[];
const MAX_BYTES=1024*1024;
const el=(tag, text, cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node;};
function setBusy(value){busy=value;for(const id of ['n26Close','n26Account','n26File','n26Preview','n26SelectNew','n26Clear'])$('#'+id).disabled=value;for(const s of selections){s.check.disabled=value||s.row.status==='duplicate';s.category.disabled=value||s.row.status==='duplicate';}updateSelection();}
function clearReview(){review=null;data=null;selections=[];$('#n26Review').hidden=true;$('#n26Rows').replaceChildren();$('#n26Confirm').disabled=true;$('#n26Error').textContent='';}
function updateSelection(){const active=selections.filter(x=>x.check.checked);$('#n26Confirm').disabled=busy||!active.length;const total=active.reduce((a,x)=>a+x.row.cents,0);$('#n26Selection').textContent=active.length+' seleccionados · saldo neto '+eur(total/100);}
async function openImport(){
 clearReview();$('#n26File').value='';$('#n26Success').hidden=true;$('#n26Dialog').showModal();setBusy(true);
 try{const worth=await api('networth');const names=Object.keys(worth.accounts).filter(a=>worth.types?.[a]!=='investment').sort((a,b)=>a.localeCompare(b));$('#n26Account').replaceChildren(new Option('Selecciona una cuenta bancaria',''),...names.map(a=>new Option(a,a)));if(names.length===1)$('#n26Account').value=names[0];if(!names.length)$('#n26Error').textContent='Crea primero la cuenta conjunta en Patrimonio.';}
 catch(e){$('#n26Error').textContent=e.message;}finally{setBusy(false);}
}
function renderReview(value){
 review=value;$('#n26Review').hidden=false;const rows=value.rows,dups=rows.filter(x=>x.status==='duplicate').length,possible=rows.filter(x=>x.status==='possible').length;
 $('#n26Summary').textContent=(value.statement_account?'Extracto: '+value.statement_account+' · ':'')+rows.length+' movimientos · '+dups+' ya importados · '+possible+' posibles duplicados.';
 const alerts=['Comprueba que el extracto corresponde a '+value.account+'. No se sobrescriben saldos ni movimientos anteriores. Los ingresos y gastos se pueden reclasificar después.'];
 if(value.aggregate_overlap)alerts.push('Hay importaciones de totales mensuales en el periodo; evita contar el mismo dinero dos veces. Por seguridad, no se han preseleccionado los nuevos.');
 if(value.same_day_snapshots.length)alerts.push('Hay saldos registrados en fechas del extracto. Los movimientos de esa fecha cuentan como incluidos en ese saldo, al no disponer de hora exacta.');
 if(possible)alerts.push('Los posibles duplicados tienen misma fecha e importe en esta cuenta. Selecciónalos únicamente si son movimientos distintos.');
 $('#n26Warnings').textContent=alerts.join(' ');const fragment=document.createDocumentFragment();selections=[];
 for(const row of rows){
  const card=el('div',null,'card n26-row');const label=el('label',null,'n26-choice');const check=el('input');check.type='checkbox';check.checked=row.status==='new'&&!value.aggregate_overlap;check.disabled=row.status==='duplicate';const title=el('span',row.concept);label.append(check,title);card.append(label);
  card.append(el('strong',(row.cents>0?'+':'−')+eur(Math.abs(row.cents)/100),row.cents>0?'pos':'neg'),el('small',row.date+' · '+row.transaction_type,'mu'));
  if(row.status==='duplicate')card.append(el('small','Ya importado','mu'));
  if(row.status==='possible'){card.append(el('small','Posible duplicado · '+row.candidate_count+' movimiento(s) coincidente(s)','neg'));for(const x of row.candidates)card.append(el('small',x.concept+' · '+x.category,'mu'));}
  const categoryLabel=el('label','Categoría');const category=el('input');category.maxLength=120;category.value=row.category;category.setAttribute('list','dl');category.disabled=row.status==='duplicate';categoryLabel.append(category);card.append(categoryLabel);check.addEventListener('change',updateSelection);selections.push({row,check,category});fragment.append(card);
 }
 $('#n26Rows').replaceChildren(fragment);updateSelection();
}
async function preview(event){event.preventDefault();clearReview();const file=$('#n26File').files[0],account=$('#n26Account').value;if(!file||!account)return;
 if(file.size>MAX_BYTES){$('#n26Error').textContent='El CSV debe pesar como máximo 1 MB.';return;}setBusy(true);
 try{const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));data=btoa(binary);
 const result=await Q('n26/preview',{account,data});if(result.error)throw Error(result.error);renderReview(result);}
 catch(e){clearReview();$('#n26Error').textContent=e.message;}finally{setBusy(false);}
}
async function commit(){if(busy||!review||!data)return;const selected=selections.filter(s=>s.check.checked).map(s=>({key:s.row.key,category:s.category.value.trim(),allow_possible:s.row.status==='possible'}));if(!selected.length)return;setBusy(true);$('#n26Error').textContent='';
 try{const result=await Q('n26/commit',{account:review.account,data,review_id:review.review_id,selected});if(result.error)throw Error(result.error);$('#n26Dialog').close();clearReview();$('#n26File').value='';$('#mon').value=result.last_month;$('#n26Success').textContent=result.imported+' movimientos de N26 importados.';$('#n26Success').hidden=false;await list();}
 catch(e){$('#n26Error').textContent=e.message;}finally{setBusy(false);}
}
export function initializeN26Import(){
 if(!cloudMode||cloudContext?.kind!=='shared')return;
 $('#n26Open').hidden=false;$('#n26Open').addEventListener('click',openImport);$('#n26Close').addEventListener('click',()=>{$('#n26Dialog').close();});$('#n26Dialog').addEventListener('cancel',e=>{if(busy)e.preventDefault();});$('#n26Dialog').addEventListener('close',()=>{clearReview();$('#n26File').value='';});
 $('#n26PreviewForm').addEventListener('submit',preview);$('#n26Account').addEventListener('change',clearReview);$('#n26File').addEventListener('change',clearReview);
 $('#n26Confirm').addEventListener('click',commit);$('#n26SelectNew').addEventListener('click',()=>{for(const s of selections)s.check.checked=s.row.status==='new';updateSelection();});$('#n26Clear').addEventListener('click',()=>{for(const s of selections)s.check.checked=false;updateSelection();});
}
