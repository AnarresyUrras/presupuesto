import { $, esc } from '../core/dom.js';
import { eur } from '../core/format.js';
import { api, Q } from '../core/api.js';
import { shiftMonth, budgetTotals } from '../core/finance.js';

let budgetRows=[],budgetRequest=0;
export function shiftBudgetMonth(delta){$('#bm').value=shiftMonth($('#bm').value,delta);budget();}
export async function budget(){
 const request=++budgetRequest,month=$('#bm').value;
 const [summary,B]=await Promise.all([api('summary'),api('budget?month='+encodeURIComponent(month))]);if(request!==budgetRequest)return;
 budgetRows=B;const {spending:sp,planned,spent,available}=budgetTotals(summary,B,month);
 $('#budgetSummary').innerHTML='<small>Disponible</small><strong id="budgetAvailable">'+eur(available)+'</strong><div class="dashboard-pair"><span>Presupuestado '+eur(planned)+'</span><span>Gastado '+eur(spent)+'</span></div>';
 $('#bl').innerHTML=B.map((b,i)=>{const used=sp.get(b.category)||0,left=b.amount-used;return `<div class="card dashboard-block budget-card"><div class="movement-heading"><div><strong>${esc(b.category)}</strong><small>${b.override?(b.recurring?'Excepción mensual':'Solo este mes'):'Recurrente'}</small></div><strong class="${left<0?'neg':'pos'}">${eur(left)}</strong></div><div class="bar"><i style="width:${b.amount?Math.min(100,Math.max(0,used/b.amount*100)):used>0?100:0}%;background:${left<0?'var(--out)':'var(--accent)'}"></i></div><div class="dashboard-pair"><small>Gastado ${eur(used)}</small><small>Presupuesto ${eur(b.amount)}</small></div><details class="entry-disclosure"><summary>Opciones</summary><div class="budget-actions"><button class="b" data-action="openBudget" data-id="${i}" data-mode="once">Modificar solo este mes</button>${b.recurring?`<button class="b" data-action="openBudget" data-id="${i}" data-mode="monthly">Modificar desde este mes</button><button class="b" data-action="budgetAction" data-id="${i}" data-mode="end">Finalizar desde este mes</button>` : ''}${b.override?`<button class="b" data-action="budgetAction" data-id="${i}" data-mode="reset">Eliminar excepción mensual</button>`:`<button class="b" data-action="budgetAction" data-id="${i}" data-mode="skip">Omitir este mes</button>`}</div></details></div>`;}).join('')||'<div class="card movement-empty"><strong>Sin presupuestos este mes</strong><p class="mu">Crea un presupuesto puntual o recurrente.</p></div>';
 const unplanned=[...sp].filter(([category])=>!B.some(b=>b.category===category));if(unplanned.length)$('#bl').insertAdjacentHTML('beforeend','<div class="card dashboard-block"><h2>Gastos sin presupuesto</h2>'+unplanned.map(([category,amount])=>'<div class="dashboard-pair"><span>'+esc(category)+'</span><strong>'+eur(amount)+'</strong></div>').join('')+'</div>');
}
export async function openBudget(index,mode='once'){
 const row=budgetRows[index];$('#budgetTitle').textContent=row?'Modificar presupuesto':'Nuevo presupuesto';$('#budgetCategory').value=row?.category||'';$('#budgetCategory').readOnly=!!row;$('#budgetAmount').value=row?.amount||'';$('#budgetMode').value=mode;$('#budgetStart').value=$('#bm').value;$('#budgetError').textContent='';$('#budgetForm').showModal();
 const names=await api('cats');$('#budgetCategories').innerHTML=names.filter(Boolean).map(n=>'<option value="'+esc(n)+'">').join('');
}
export async function saveBudgetForm(){const b={category:$('#budgetCategory').value.trim(),amount:Number($('#budgetAmount').value),mode:$('#budgetMode').value,month:$('#budgetStart').value};const r=await Q('budget',b);if(r.error){$('#budgetError').textContent=r.error;return;}$('#budgetForm').close();$('#bm').value=b.month;budget();}
export async function budgetAction(i,mode){const row=budgetRows[i];if(!row||!confirm('¿Confirmar el cambio desde '+$('#bm').value+'?'))return;const r=await Q('budget',{category:row.category,month:$('#bm').value,mode});if(r.error){alert(r.error);return;}budget();}
