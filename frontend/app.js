import { $ } from './core/dom.js';
import { LD } from './core/format.js';
import { registerViews, tab } from './core/navigation.js';
import { initializeSpaces } from './features/spaces.js';
import { initializeDashboardControls, dash } from './features/dashboard.js';
import { list, movementAccounts } from './features/movements.js';
import { budget } from './features/budgets.js';
import { patri } from './features/net-worth.js';
import { goals } from './features/goals.js';
import { settings } from './features/settings.js';
import { initializeN26Import } from './features/n26-import.js';
import { bindEvents } from './events.js';

initializeDashboardControls();
$('#fd').value=LD();
$('#mon').value=$('#fd').value.slice(0,7);
$('#bd').value=$('#fd').value;
$('#bm').value=$('#mon').value;
$('#dashboardMonth').value=$('#mon').value;
registerViews({d:dash,m:list,b:budget,p:patri,o:goals,i:settings});
bindEvents();

async function initializeFinancialUi() {
    if (!await initializeSpaces()) return;
    initializeN26Import();
    movementAccounts();
    tab('d');
}
initializeFinancialUi().catch(error=>{
    document.body.replaceChildren();
    const message=document.createElement('p');
    message.textContent=error.message;
    document.body.append(message);
});
if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(error=>console.warn('Service worker registration failed',error));
}
