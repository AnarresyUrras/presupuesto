export function accountError(b){return !b.account?'Indica una cuenta.':b.kind==='ahorro'&&(!b.dest||b.account.toLowerCase()===b.dest.toLowerCase())?'Indica dos cuentas diferentes.':'';}

export function shiftMonth(month, delta) {
    const [year, value] = month.split('-').map(Number);
    const date = new Date(year, value - 1 + delta, 1);
    return date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0');
}

export function monthTotals(summary, month) {
    const [year, value] = month.split('-');
    const rows = summary.filter(row => row.y == year && row.m == value);
    const sum = kind => rows.filter(row => row.kind === kind).reduce((total, row) => total + row.t, 0);
    const income = sum('ingreso'), expenses = sum('gasto');
    return { rows, income, expenses, balance: income - expenses };
}

export function budgetTotals(summary, budgets, month) {
    const [year, value] = month.split('-');
    const spending = new Map();
    summary.filter(row => row.y == year && row.m == value && row.kind === 'gasto')
        .forEach(row => spending.set(row.category, (spending.get(row.category) || 0) + row.t));
    const planned = budgets.reduce((total, row) => total + row.amount, 0);
    const spent = budgets.reduce((total, row) => total + (spending.get(row.category) || 0), 0);
    return { spending, planned, spent, available: planned - spent };
}

export function exceedsGoalRemaining(amount, goal) {
    return Math.round(amount * 100) > Math.max(0, Math.round((goal.target - goal.saved) * 100));
}
