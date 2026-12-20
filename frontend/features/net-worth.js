import { $, esc } from '../core/dom.js';
import { eur, LD } from '../core/format.js';
import { api, J, Q } from '../core/api.js';
import { accsel } from '../core/catalog.js';

let wealthData=null,wealthMonths=0,wealthRequest=0,wealthSelected=null;
export function wealthRange(months){wealthMonths=months;if(!wealthData)return;const N=wealthData,ds=N.dates,ac=Object.keys(N.accounts),total=ds.map((_,i)=>ac.reduce((sum,k)=>sum+N.accounts[k][i],0));const cutoff=new Date(ds.at(-1)+'T12:00:00');cutoff.setMonth(cutoff.getMonth()-months);const first=months?Math.max(0,ds.findIndex(d=>d>=cutoff.toISOString().slice(0,10))):0;const values=total.slice(first),lo=Math.min(...values),hi=Math.max(...values),span=hi-lo||1;const points=values.map((v,i)=>(values.length===1?150:10+i*280/(values.length-1))+','+(90-(v-lo)*75/span)).join(' ');$('#wealthChart').innerHTML='<svg viewBox="0 0 300 105" role="img" aria-label="Evolución del patrimonio"><polyline fill="none" stroke="#c6a15a" stroke-width="2.5" points="'+points+'"/></svg><div class="dashboard-pair"><small>'+esc(ds[first])+'</small><small>'+esc(ds.at(-1))+'</small></div><p class="mu">Variación del periodo: '+eur(values.at(-1)-values[0])+'</p>';Array.from($('#wealthRanges').children).forEach((el,i)=>el.setAttribute('aria-pressed',String([1,3,6,12,0][i]===months)));}
export async function patri(){const request=++wealthRequest;const [N,R,V,pending]=await Promise.all([api('networth'),api('balance'),api('valuation'),api('unassigned')]);if(request!==wealthRequest)return;wealthData=N;ACS=Object.keys(N.accounts);const val=a=>N.accounts[a].at(-1),investment=ACS.filter(a=>N.types[a]==='investment').reduce((s,a)=>s+val(a),0),cash=ACS.filter(a=>N.types[a]!=='investment').reduce((s,a)=>s+val(a),0),total=cash+investment;
 $('#pk').innerHTML='<small>Patrimonio total</small><strong class="dashboard-value">'+eur(total)+'</strong><small>'+esc(N.dates.at(-1))+'</small>';
 const share=cash>=0&&investment>=0&&total>0?investment/total*100:0;
 $('#wealthAllocation').innerHTML='<div class="wealth-allocation-bar"><i style="width:'+share+'%"></i></div><div class="dashboard-pair"><span>En cuentas <strong>'+eur(cash)+'</strong></span><span>Invertido <strong>'+eur(investment)+'</strong></span></div>';
 $('#pa').innerHTML=ACS.map((a,i)=>'<div class="card dashboard-block"><div class="movement-heading"><div><strong>'+esc(a)+'</strong><small>'+ (N.types[a]==='investment'?'Inversión':'Cuenta bancaria')+'</small></div><strong>'+eur(val(a))+'</strong></div>'+ (N.valuation_changes[a]!==undefined?'<p class="mu">Variación de mercado entre valoraciones: '+eur(N.valuation_changes[a])+'</p>':'')+'<div class="row"><button class="b" data-action="openWealthValue" data-id="'+i+'">'+(N.types[a]==='investment'?'Actualizar valoración':'Actualizar saldo')+'</button><button class="b" data-action="openWealthAccount" data-id="'+i+'">Configurar</button></div><label><input type="checkbox" '+(N.locked.includes(a)?'checked':'')+' data-change-action="lockAcct" data-id="'+i+'"> No disponible</label></div>').join('')||'<p class="mu">Todavía no tienes cuentas.</p>';
 if(pending.tx.length||pending.rec.length)$('#pa').insertAdjacentHTML('beforeend','<p role="alert">'+pending.tx.length+' movimientos y '+pending.rec.length+' recurrentes pendientes de asignar.</p><button class="b" data-action="showAssignments">Asignar cuentas pendientes</button><div id="assignmentPanel"></div>');
 $('#pl').innerHTML=[...R.map(x=>({...x,table:'balance'})),...V.map(x=>({...x,table:'valuation'}))].sort((a,b)=>b.date.localeCompare(a.date)).map(x=>'<div class="card dashboard-block"><small>'+esc(x.date)+' · '+(x.table==='valuation'?'Valoración':'Saldo')+'</small><div class="dashboard-pair"><span>'+esc(x.account)+'</span><strong>'+eur(x.amount)+'</strong></div></div>').join('')||'<p class="mu">Sin registros.</p>';wealthRange(wealthMonths);}
export function openWealthAccount(i){const a=ACS[i];$('#wealthFormTitle').textContent=a?'Configurar cuenta':'Nueva cuenta';$('#ba').value=a||'';$('#ba').readOnly=!!a;$('#wealthType').value=a?wealthData.types[a]:'cash';$('#wealthAccountError').textContent='';$('#wealthForm').showModal();}
export async function saveWealthAccount(){const r=await Q('account_type',{name:$('#ba').value.trim(),kind:$('#wealthType').value});if(r.error){$('#wealthAccountError').textContent=r.error;return;}$('#wealthForm').close();patri();}
export function openWealthValue(i){wealthSelected=ACS[i];const inv=wealthData.types[wealthSelected]==='investment';$('#wealthValueTitle').textContent=inv?'Actualizar valoración':'Actualizar saldo';$('#wealthValueAccount').textContent=wealthSelected;$('#bd').value=LD();$('#bv').value=wealthData.accounts[wealthSelected].at(-1);$('#wealthValueHint').textContent=inv?'Valor total al cierre del día. Incluye las aportaciones y retiradas de ese día. Una valoración en la misma fecha corrige la anterior.':'Saldo real de la cuenta en la fecha indicada.';$('#wealthValueError').textContent='';$('#wealthValueForm').showModal();}
export async function showAssignments(){
 const data=await api('unassigned'),panel=$('#assignmentPanel');
 panel.innerHTML=['tx','rec'].map(table=>{
 const rows=data[table];
 return '<div class="card"><b>'+(table==='tx'?'Movimientos':'Recurrentes')+'</b>'+
 (rows.length?rows.map(r=>`<label style="display:block"><input type="checkbox" data-assign="${table}" value="${Number(r.id)}"> ${esc(r.date||r.start||'')} · ${esc(r.kind)} · ${esc(r.concept||r.category||'')} · ${eur(r.amount)} · ${esc(r.account||'Sin cuenta')}${r.dest?' → '+esc(r.dest):''}</label>`).join('')+
 `<div class="row"><input id="assign-${table}-account" list="da" placeholder="Cuenta" aria-label="Cuenta"><input id="assign-${table}-dest" list="da" placeholder="Destino (transferencias)" aria-label="Cuenta destino"><button data-action="assignSelected" data-mode="${esc(table)}">Asignar seleccionados</button></div><p id="assign-${table}-error" role="alert"></p>`:'<p>Sin registros pendientes.</p>')+'</div>';
 }).join('');
 await accsel();
}
export async function assignSelected(table){
 const ids=Array.from(document.querySelectorAll('input[data-assign="'+table+'"]:checked'),el=>Number(el.value));
 const account=$('#assign-'+table+'-account').value.trim(),dest=$('#assign-'+table+'-dest').value.trim(),error=$('#assign-'+table+'-error');
 if(!ids.length||!account){error.textContent='Selecciona registros e indica una cuenta.';return;}
 const result=await api('assign_accounts',J('POST',{table,ids,account,dest}));
 if(result.error){error.textContent=result.error;return;}
 await patri();if($('#assignmentPanel'))await showAssignments();
}
let ACS=[];
export async function lockAcct(i,v){await Q('acct',{name:ACS[i],locked:v?1:0});patri();}
export async function addBal(){const b={date:$('#bd').value,account:wealthSelected,amount:Number($('#bv').value.replace(',','.'))};if(!$('#bv').value.trim()||!Number.isFinite(b.amount)){ $('#wealthValueError').textContent='Introduce un importe válido.';return;}const r=await Q(wealthData.types[wealthSelected]==='investment'?'valuation':'balance',b);if(r.error){$('#wealthValueError').textContent=r.error;return;}$('#wealthValueForm').close();patri();}
