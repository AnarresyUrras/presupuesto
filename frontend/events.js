import { $ } from './core/dom.js';
import { tab } from './core/navigation.js';
import { switchCloudSpace, openCloudManagement, createCloudSpace, inviteCloudMember, cloudMembershipAction, logoutCloud } from './features/spaces.js';
import { dashboardBudgetOpen, dashboardMovements, dashboardNewMovement, shiftDashboardMonth, dash, draw } from './features/dashboard.js';
import { showMovement, editMovement, deleteMovement, openMovement, closeMovement, movementAccounts, goalLimit, add, shiftMovementMonth, list, renderMovements, confirmMovementDelete } from './features/movements.js';
import { openBudget, budgetAction, shiftBudgetMonth, budget, saveBudgetForm } from './features/budgets.js';
import { showAssignments, assignSelected, openWealthValue, openWealthAccount, lockAcct, wealthRange, saveWealthAccount, addBal } from './features/net-worth.js';
import { openGoalAdjust, openGoal, confirmGoalDelete, addGoal, deleteGoal } from './features/goals.js';
import { deleteSettingsItem, openSettings, settingsHome, upload, wipe, addRule, applyRules, ren } from './features/settings.js';
import { recurringAccounts, addRec } from './features/recurring.js';
import { confirmSettingsAction } from './features/settings-ui.js';

export function bindEvents() {
// Dispatch only explicitly supported dynamic actions; never evaluate markup as code.
document.addEventListener('click', event => {
 const button=event.target.closest('button[data-action]');
 if(!button || button.disabled)return;
 const {action,mode}=button.dataset;
 const id=Number(button.dataset.id);
 switch(action){
 case 'wealth':tab('p');break;
 case 'dashboard-budget':dashboardBudgetOpen();break;
 case 'dashboard-movements':dashboardMovements();break;
 case 'showAssignments':showAssignments();break;
 case 'assignSelected':if(['tx','rec'].includes(mode))assignSelected(mode);break;
 default:
  if(!Number.isSafeInteger(id)||id<0)return;
  switch(action){
  case 'showMovement':showMovement(id);break;
  case 'editMovement':editMovement(id);break;
  case 'deleteMovement':deleteMovement(id);break;
  case 'openBudget':if(['once','monthly'].includes(mode))openBudget(id,mode);break;
  case 'budgetAction':if(['end','reset','skip'].includes(mode))budgetAction(id,mode);break;
  case 'openWealthValue':openWealthValue(id);break;
  case 'openWealthAccount':openWealthAccount(id);break;
  case 'openGoalAdjust':openGoalAdjust(id);break;
  case 'openGoal':openGoal(id);break;
  case 'confirmGoalDelete':confirmGoalDelete(id);break;
  case 'deleteSettingsItem':if(['rule','rec'].includes(mode))deleteSettingsItem(mode,id);break;
  }
 }
});
document.addEventListener('change', event => {
 const input=event.target;
 if(!input.matches('input[type="checkbox"][data-change-action="lockAcct"]'))return;
 const id=Number(input.dataset.id);
 if(Number.isSafeInteger(id)&&id>=0)lockAcct(id,input.checked);
});

// Bind static controls without inline JavaScript.
document.querySelector('[data-handler-click="1"]').addEventListener('click', function(event){tab('d')});
document.querySelector('[data-handler-click="2"]').addEventListener('click', function(event){tab('m')});
document.querySelector('[data-handler-click="3"]').addEventListener('click', function(event){tab('b')});
document.querySelector('[data-handler-click="4"]').addEventListener('click', function(event){tab('p')});
document.querySelector('[data-handler-click="5"]').addEventListener('click', function(event){tab('i')});
document.querySelector('[data-handler-change="6"]').addEventListener('change', function(event){switchCloudSpace()});
document.querySelector('[data-handler-click="7"]').addEventListener('click', function(event){openCloudManagement()});
document.querySelector('[data-handler-click="8"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-submit="9"]').addEventListener('submit', function(event){createCloudSpace(event)});
document.querySelector('[data-handler-submit="10"]').addEventListener('submit', function(event){inviteCloudMember(event)});
document.querySelector('[data-handler-click="11"]').addEventListener('click', function(event){cloudMembershipAction('leave',{},'¿Abandonar este espacio?')});
document.querySelector('[data-handler-click="12"]').addEventListener('click', function(event){$('#cloudMemberConfirm').hidden=true});
document.querySelector('[data-handler-click="13"]').addEventListener('click', function(event){logoutCloud()});
document.querySelector('[data-handler-click="14"]').addEventListener('click', function(event){dashboardNewMovement()});
document.querySelector('[data-handler-click="15"]').addEventListener('click', function(event){shiftDashboardMonth(-1)});
document.querySelector('[data-handler-change="16"]').addEventListener('change', function(event){dash()});
document.querySelector('[data-handler-click="17"]').addEventListener('click', function(event){shiftDashboardMonth(1)});
document.querySelector('[data-handler-click="18"]').addEventListener('click', function(event){dashboardMovements()});
document.querySelector('[data-handler-click="19"]').addEventListener('click', function(event){dashboardNewMovement()});
document.querySelector('[data-handler-toggle="20"]').addEventListener('toggle', function(event){if(this.open)draw()});
document.querySelector('[data-handler-change="21"]').addEventListener('change', function(event){draw()});
document.querySelector('[data-handler-change="22"]').addEventListener('change', function(event){draw()});
document.querySelector('[data-handler-click="23"]').addEventListener('click', function(event){openMovement()});
document.querySelector('[data-handler-click="24"]').addEventListener('click', function(event){closeMovement()});
document.querySelector('[data-handler-change="25"]').addEventListener('change', function(event){movementAccounts()});
document.querySelector('[data-handler-change="26"]').addEventListener('change', function(event){goalLimit()});
document.querySelector('[data-handler-keydown="27"]').addEventListener('keydown', function(event){if(event.key=='Enter')add()});
document.querySelector('[data-handler-click="28"]').addEventListener('click', function(event){add()});
document.querySelector('[data-handler-click="29"]').addEventListener('click', function(event){shiftMovementMonth(-1)});
document.querySelector('[data-handler-change="30"]').addEventListener('change', function(event){list()});
document.querySelector('[data-handler-click="31"]').addEventListener('click', function(event){shiftMovementMonth(1)});
document.querySelector('[data-handler-input="32"]').addEventListener('input', function(event){renderMovements()});
document.querySelector('[data-handler-change="33"]').addEventListener('change', function(event){renderMovements()});
document.querySelector('[data-handler-change="34"]').addEventListener('change', function(event){renderMovements()});
document.querySelector('[data-handler-change="35"]').addEventListener('change', function(event){renderMovements()});
document.querySelector('[data-handler-click="36"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-click="37"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-click="38"]').addEventListener('click', function(event){confirmMovementDelete()});
document.querySelector('[data-handler-click="39"]').addEventListener('click', function(event){openBudget()});
document.querySelector('[data-handler-click="40"]').addEventListener('click', function(event){shiftBudgetMonth(-1)});
document.querySelector('[data-handler-change="41"]').addEventListener('change', function(event){budget()});
document.querySelector('[data-handler-click="42"]').addEventListener('click', function(event){shiftBudgetMonth(1)});
document.querySelector('[data-handler-click="43"]').addEventListener('click', function(event){openBudget()});
document.querySelector('[data-handler-click="44"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-submit="45"]').addEventListener('submit', function(event){event.preventDefault();saveBudgetForm()});
document.querySelector('[data-handler-click="46"]').addEventListener('click', function(event){openWealthAccount()});
document.querySelector('[data-handler-click="47"]').addEventListener('click', function(event){wealthRange(1)});
document.querySelector('[data-handler-click="48"]').addEventListener('click', function(event){wealthRange(3)});
document.querySelector('[data-handler-click="49"]').addEventListener('click', function(event){wealthRange(6)});
document.querySelector('[data-handler-click="50"]').addEventListener('click', function(event){wealthRange(12)});
document.querySelector('[data-handler-click="51"]').addEventListener('click', function(event){wealthRange(0)});
document.querySelector('[data-handler-click="52"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-click="53"]').addEventListener('click', function(event){saveWealthAccount()});
document.querySelector('[data-handler-click="54"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-click="55"]').addEventListener('click', function(event){addBal()});
document.querySelector('[data-handler-click="56"]').addEventListener('click', function(event){openGoal()});
document.querySelector('[data-handler-click="57"]').addEventListener('click', function(event){tab('i')});
document.querySelector('[data-handler-click="58"]').addEventListener('click', function(event){openGoal()});
document.querySelector('[data-handler-click="59"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-click="60"]').addEventListener('click', function(event){addGoal()});
document.querySelector('[data-handler-click="63"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-click="64"]').addEventListener('click', function(event){deleteGoal()});
document.querySelector('[data-handler-click="65"]').addEventListener('click', function(event){tab('o')});
document.querySelector('[data-handler-click="66"]').addEventListener('click', function(event){openSettings('rec')});
document.querySelector('[data-handler-click="67"]').addEventListener('click', function(event){tab('p')});
document.querySelector('[data-handler-click="68"]').addEventListener('click', function(event){openSettings('cats')});
document.querySelector('[data-handler-click="69"]').addEventListener('click', function(event){openSettings('rules')});
document.querySelector('[data-handler-click="70"]').addEventListener('click', function(event){openSettings('import')});
document.querySelector('[data-handler-click="71"]').addEventListener('click', function(event){openSettings('data')});
document.querySelector('[data-handler-click="72"]').addEventListener('click', function(event){settingsHome()});
document.querySelector('[data-handler-click="73"]').addEventListener('click', function(event){upload()});
document.querySelector('[data-handler-click="74"]').addEventListener('click', function(event){settingsHome()});
document.querySelector('[data-handler-click="75"]').addEventListener('click', function(event){wipe('imports')});
document.querySelector('[data-handler-click="76"]').addEventListener('click', function(event){wipe('all')});
document.querySelector('[data-handler-click="77"]').addEventListener('click', function(event){settingsHome()});
document.querySelector('[data-handler-change="78"]').addEventListener('change', function(event){recurringAccounts()});
document.querySelector('[data-handler-click="79"]').addEventListener('click', function(event){addRec()});
document.querySelector('[data-handler-click="80"]').addEventListener('click', function(event){settingsHome()});
document.querySelector('[data-handler-click="81"]').addEventListener('click', function(event){addRule()});
document.querySelector('[data-handler-click="82"]').addEventListener('click', function(event){applyRules()});
document.querySelector('[data-handler-click="83"]').addEventListener('click', function(event){settingsHome()});
document.querySelector('[data-handler-click="84"]').addEventListener('click', function(event){ren()});
document.querySelector('[data-handler-click="85"]').addEventListener('click', function(event){this.closest('dialog').close()});
document.querySelector('[data-handler-click="86"]').addEventListener('click', function(event){confirmSettingsAction()});
}
