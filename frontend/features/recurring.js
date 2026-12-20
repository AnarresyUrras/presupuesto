import { $, esc } from '../core/dom.js';
import { eur } from '../core/format.js';
import { api, Q } from '../core/api.js';
import { accsel } from '../core/catalog.js';
import { accountError } from '../core/finance.js';
import { X } from './settings-ui.js';

export function recurringAccounts(){const kind=$('#rk').value;$('#ry').hidden=kind!=='ahorro';$('#ry').required=kind==='ahorro';$('#rx').required=true;$('#rx').placeholder=kind==='ingreso'?'Cuenta destino':'Cuenta origen';}
export async function recs(){recurringAccounts();accsel();const R=await api('rec');
 if(!$('#rs').value){const n=new Date();n.setMonth(n.getMonth()+1,1);$('#rs').value=n.getFullYear()+'-'+String(n.getMonth()+1).padStart(2,'0')}
 const t=k=>R.filter(r=>r.kind==k).reduce((s,r)=>s+r.amount,0);
 $('#rl').innerHTML=R.map(r=>`<div class="row" style="margin:4px 0"><b>${esc(r.concept)}</b> ${eur(r.amount)} <small>${esc(r.kind)} · ${esc(r.category)} · día ${esc(r.day)} · ${esc(r.account||'sin cuenta')}${r.dest?' → '+esc(r.dest):''} · desde ${esc(r.start)}</small>${X('rec',r.id)}</div>`).join('')
  +(R.length?`<p class="mu">Al mes: ingresos ${eur(t('ingreso'))} · gastos ${eur(t('gasto'))} · ahorro ${eur(t('ahorro'))}</p>`:'');}
export async function addRec(){const b={kind:$('#rk').value,category:$('#rg').value.trim()||'Sin categoría',concept:$('#rn').value.trim(),amount:parseFloat($('#ra').value.replace(',','.')),day:parseInt($('#rd').value)||1,account:$('#rx').value.trim(),dest:$('#rk').value==='ahorro'?$('#ry').value.trim():'',start:$('#rs').value};
 const error=accountError(b);if(error){$('#recerror').textContent=error;return;}if(!b.concept||!(b.amount>0))return;const result=await Q('rec',b);if(result?.error){$('#recerror').textContent=result.error;return;}$('#recerror').textContent='';$('#rn').value=$('#ra').value=$('#ry').value='';$('#rk').closest('details').open=false;recs();}
