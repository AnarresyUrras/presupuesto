import { $, esc } from './dom.js';
import { api } from './api.js';

export async function cats(){const c=await api('cats');$('#dl').innerHTML=c.map(x=>`<option value="${esc(x)}">`).join('');
 $('#cs').innerHTML=c.map(x=>`<option>${esc(x)}</option>`).join('');}
export async function accsel(){const [balances,worth]=await Promise.all([api('balance'),api('networth')]);const a=[...new Set([...balances.map(b=>b.account),...Object.keys(worth.accounts)])];$('#da').innerHTML=a.map(x=>`<option value="${esc(x)}">`).join('')}
export async function tagsel(){accsel();const t=await api('tags'),c=$('#tf').value;$('#tf').innerHTML='<option value="">Todas las etiquetas</option>'+t.map(x=>`<option>${esc(x)}</option>`).join('');$('#tf').value=c;}
