import { test } from 'node:test';
import assert from 'node:assert/strict';
import { shiftMonth, monthTotals, budgetTotals, accountError, exceedsGoalRemaining } from '../../frontend/core/finance.js';
import { esc } from '../../frontend/core/dom.js';
import { eur } from '../../frontend/core/format.js';

const summary = [
    { y: '2026', m: '12', kind: 'ingreso', category: 'Income', t: 2500 },
    { y: '2026', m: '12', kind: 'gasto', category: 'Food', t: 50 },
    { y: '2026', m: '12', kind: 'gasto', category: 'Food', t: 20 },
    { y: '2026', m: '12', kind: 'gasto', category: 'Other', t: 40 },
    { y: '2026', m: '12', kind: 'ahorro', category: 'Transfer', t: 500 },
    { y: '2027', m: '01', kind: 'gasto', category: 'Food', t: 900 },
];

test('month navigation crosses calendar years without losing zero padding', () => {
    assert.equal(shiftMonth('2026-12', 1), '2027-01');
    assert.equal(shiftMonth('2026-01', -1), '2025-12');
    assert.equal(shiftMonth('2026-02', 3), '2026-05');
});

test('monthly balance excludes transfers and other months', () => {
    const totals = monthTotals(summary, '2026-12');
    assert.equal(totals.income, 2500);
    assert.equal(totals.expenses, 110);
    assert.equal(totals.balance, 2390);
    assert.equal(totals.rows.length, 5);
    assert.equal(monthTotals(summary, '2026-11').balance, 0);
});

test('budget aggregates expenses only for budgeted categories', () => {
    const totals = budgetTotals(summary, [{ category: 'Food', amount: 60 }], '2026-12');
    assert.equal(totals.planned, 60);
    assert.equal(totals.spent, 70);
    assert.equal(totals.available, -10);
    assert.deepEqual([...totals.spending.entries()], [['Food', 70], ['Other', 40]]);
    assert.equal(budgetTotals(summary, [], '2026-12').available, 0);
});

test('account validation requires distinct accounts for transfers', () => {
    assert.equal(accountError({ kind: 'gasto', account: '' }), 'Indica una cuenta.');
    assert.equal(accountError({ kind: 'ingreso', account: 'Synthetic' }), '');
    assert.equal(accountError({ kind: 'ahorro', account: 'Synthetic', dest: '' }), 'Indica dos cuentas diferentes.');
    assert.equal(accountError({ kind: 'ahorro', account: 'Synthetic', dest: 'synthetic' }), 'Indica dos cuentas diferentes.');
    assert.equal(accountError({ kind: 'ahorro', account: 'Synthetic', dest: 'Other' }), '');
});

test('goal contribution compares cents, including an exhausted goal', () => {
    assert.equal(exceedsGoalRemaining(0.1, { target: 0.3, saved: 0.2 }), false);
    assert.equal(exceedsGoalRemaining(0.11, { target: 0.3, saved: 0.2 }), true);
    assert.equal(exceedsGoalRemaining(1, { target: 10, saved: 11 }), true);
});

test('escaping and currency presentation retain the existing contracts', () => {
    assert.equal(esc('<img src=x onerror="x">&'), '&lt;img src=x onerror=&quot;x&quot;&gt;&amp;');
    assert.match(eur(1234.5), /^1\.234,50\s€$/u);
});
