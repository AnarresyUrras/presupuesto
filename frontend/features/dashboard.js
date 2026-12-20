import { $, esc } from '../core/dom.js';
import { eur, LD, MN, PAL } from '../core/format.js';
import { api } from '../core/api.js';
import { tab } from '../core/navigation.js';
import { shiftMonth, monthTotals } from '../core/finance.js';
import { openMovement, movementColor, movementLabel, movementAmount } from './movements.js';

let S=[],CH={};
export function initializeDashboardControls() {
 MN.forEach((m,i)=>$('#mm').add(new Option(m,String(i+1).padStart(2,'0'))));
}
function mk(id,type,data,opt={}){CH[id]?.destroy();CH[id]=new Chart($('#'+id),{type,data,options:{maintainAspectRatio:false,...opt}})}
let dashboardRequest=0;
export function shiftDashboardMonth(delta){$('#dashboardMonth').value=shiftMonth($('#dashboardMonth').value,delta);dash();}
export function dashboardMovements(){ $('#mon').value=$('#dashboardMonth').value;$('#movementSearch').value='';$('#movementKind').value='';$('#movementAccountFilter').value='';$('#tf').value='';tab('m');}
export function dashboardNewMovement(){dashboardMovements();$('#fd').value=$('#dashboardMonth').value===LD().slice(0,7)?LD():$('#dashboardMonth').value+'-01';openMovement();}
export function dashboardBudgetOpen(){$('#bm').value=$('#dashboardMonth').value;tab('b');}
function dashboardSpark(values){if(values.length<2)return '';const lo=Math.min(...values),hi=Math.max(...values),span=hi-lo||1;const points=values.map((v,i)=>(i*300/(values.length-1)).toFixed(2)+','+(52-(v-lo)/span*44).toFixed(2)).join(' ');return '<svg class="dashboard-spark" viewBox="0 0 300 60" preserveAspectRatio="none" aria-hidden="true"><polyline points="'+points+'" fill="none" stroke="#c6a15a" stroke-width="2.5" vector-effect="non-scaling-stroke" stroke-linecap="round" stroke-linejoin="round"/></svg>';}
export async function dash(){
 const request=++dashboardRequest,month=$('#dashboardMonth').value;
 const [summary,N,B,rows]=await Promise.all([api('summary'),api('networth'),api('budget?month='+encodeURIComponent(month)),api('tx?month='+encodeURIComponent(month))]);if(request!==dashboardRequest)return;
 S=summary;const y=month.split('-')[0],{rows:per,income:I,expenses:G,balance}=monthTotals(S,month);
 const history=N.dates.map((date,i)=>({date,value:Object.values(N.accounts).reduce((s,v)=>s+v[i],0)})).filter(x=>x.date.slice(0,7)<=month);
 const current=history.at(-1)?.value||0,previous=history.filter(x=>x.date.slice(0,7)<month).at(-1)?.value||0,delta=current-previous;
 const signed=v=>(v>0?'+':'')+eur(v);
 $('#dashboardWorth').innerHTML='<small>Patrimonio total</small><strong id="dashboardWorthValue">'+eur(current)+'</strong><span>'+signed(delta)+' respecto al mes anterior</span>'+dashboardSpark(history.slice(-31).map(x=>x.value))+'<button data-action="wealth">Ver patrimonio ›</button>';
 $('#dashboardTotals').innerHTML='<div class="card"><small>Ingresos</small><b class="pos" id="dashboardIncome">'+eur(I)+'</b></div><div class="card"><small>Gastos</small><b class="neg" id="dashboardExpenses">'+eur(G)+'</b></div>';
 $('#dashboardBalance').innerHTML='<div class="dashboard-pair"><div><small>Balance mensual</small><strong id="dashboardNet" class="'+(balance<0?'neg':'pos')+'">'+signed(balance)+'</strong></div><div><small>Tasa de ahorro</small><strong id="dashboardRate">'+(I?Math.round(balance/I*100)+' %':'—')+'</strong></div></div>';
 const planned=B.reduce((s,b)=>s+b.amount,0),categories=new Set(B.map(b=>b.category)),spent=per.filter(r=>r.kind==='gasto'&&categories.has(r.category)).reduce((s,r)=>s+r.t,0),available=planned-spent;
 $('#dashboardBudget').innerHTML='<div class="movement-heading"><h2>Presupuesto</h2><button class="dashboard-link" data-action="dashboard-budget">Ver ›</button></div>'+(planned?'<small>Disponible en categorías presupuestadas</small><strong class="dashboard-value '+(available<0?'neg':'pos')+'">'+eur(available)+'</strong><div class="bar"><i style="width:'+Math.min(100,Math.max(0,spent/planned*100))+'%;background:'+(available<0?'var(--out)':'var(--accent)')+'"></i></div><div class="dashboard-pair"><small>Presupuestado '+eur(planned)+'</small><small>Gastado '+eur(spent)+'</small></div>':'<p class="mu">Todavía no tienes presupuestos.</p><button class="b" data-action="dashboard-budget">Crear presupuesto</button>');
 if(B.length===1){const heading=$('#dashboardBudget h2');heading.textContent='Presupuesto';const label=$('#dashboardBudget > small');if(label){label.textContent=B[0].category;label.classList.add('dashboard-single-category');}}else if(B.length)$('#dashboardBudget').insertAdjacentHTML('beforeend',B.map(b=>{
  const used=per.filter(r=>r.kind==='gasto'&&r.category===b.category).reduce((sum,r)=>sum+r.t,0),left=b.amount-used;
  const percent=b.amount>0?Math.min(100,Math.max(0,used/b.amount*100)):used>0?100:0;
  return '<div class="dashboard-budget-category"><div class="dashboard-pair"><strong>'+esc(b.category)+'</strong><strong class="'+(left<0?'neg':'pos')+'">'+eur(left)+'</strong></div><div class="bar"><i style="width:'+percent+'%;background:'+(left<0?'var(--out)':'var(--accent)')+'"></i></div><div class="dashboard-pair"><small>Presupuestado '+eur(b.amount)+'</small><small>Gastado '+eur(used)+'</small></div></div>';
 }).join(''));
 $('#dashboardRecent').innerHTML=rows.length?'<div class="card movement-group">'+rows.slice(0,5).map(x=>`<button class="movement-item" data-action="dashboard-movements"><span class="movement-icon ${movementColor(x)}" aria-hidden="true">${x.kind==='ahorro'?'↔':x.kind==='ingreso'?'↓':'↑'}</span><span class="movement-copy"><strong>${esc(x.concept||x.category||movementLabel(x))}</strong><small>${esc(x.category||movementLabel(x))} · ${esc(x.date)}</small></span><strong class="movement-amount ${movementColor(x)}">${movementAmount(x)}</strong></button>`).join('')+'</div>':'<div class="card movement-empty"><p class="mu">Sin movimientos este mes.</p></div>';
 const ys=[...new Set([LD().slice(0,4),...S.map(r=>String(r.y))])].sort().reverse(),c=$('#yy').value;$('#yy').innerHTML=ys.map(y=>'<option>'+esc(y)+'</option>').join('');$('#yy').value=ys.includes(c)?c:y;if($('#dashboardAnalytics').open)draw();
}
export function draw(){
 if(typeof Chart==="undefined")return;
 const y=$('#yy').value,mo=$('#mm').value,R=S.filter(r=>r.y==y),per=R.filter(r=>!mo||r.m==mo);
 const sm=(a,f)=>a.filter(f).reduce((s,r)=>s+r.t,0),I=sm(per,r=>r.kind=='ingreso'),G=sm(per,r=>r.kind=='gasto');
 $('#kpi').innerHTML=[['Ingresos',eur(I)],['Gastos',eur(G)],['Ingresos − gastos',eur(I-G)],['Ahorro e inversión',eur(sm(per,r=>r.kind=='ahorro'))],['Tasa de ahorro',I?Math.round((I-G)/I*100)+' %':'–']]
  .map(([a,b])=>`<div class="card"><small>${a}</small><b>${b}</b></div>`).join('');
 const bc={};per.filter(r=>r.kind=='gasto').forEach(r=>bc[r.category]=(bc[r.category]||0)+r.t);
 const cs=Object.entries(bc).sort((a,b)=>b[1]-a[1]);
 mk('c1','doughnut',{labels:cs.map(c=>c[0]),datasets:[{data:cs.map(c=>Math.round(c[1])),backgroundColor:cs.map((_,i)=>PAL[i%PAL.length])}]},{plugins:{legend:{position:'right'}}});
 const mm=k=>MN.map((_,i)=>Math.round(sm(R,r=>r.kind==k&&+r.m==i+1)));
 mk('c2','bar',{labels:MN,datasets:[{label:'Ingresos',data:mm('ingreso'),backgroundColor:PAL[0]},{label:'Gastos',data:mm('gasto'),backgroundColor:PAL[3]}]});
 mk('c3','line',{labels:MN,datasets:cs.slice(0,5).map((c,i)=>({label:c[0],borderColor:PAL[i],backgroundColor:PAL[i],tension:.3,
  data:MN.map((_,j)=>Math.round(sm(R,r=>r.kind=='gasto'&&r.category==c[0]&&+r.m==j+1)))}))});
 const ys=[...new Set(S.map(r=>r.y))].sort();
 mk('c4','line',{labels:MN,datasets:ys.map((yy,i)=>({label:yy,borderColor:PAL[i],backgroundColor:PAL[i],tension:.3,
  data:MN.map((_,j)=>Math.round(sm(S,r=>r.y==yy&&r.kind=='gasto'&&+r.m==j+1)))}))});
}
