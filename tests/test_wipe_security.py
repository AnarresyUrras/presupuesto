import tempfile
import unittest
from pathlib import Path

import app


class WipeRequest(app.RequestHandlers):
    path = '/api/wipe'

    def __init__(self, payload):
        self.payload = payload

    def body(self):
        return self.payload

    def out(self, data, ct='application/json', status=200):
        self.result = (status, data)


class WipeSecurityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        context = app.financial_database(str(Path(temp.name) / 'test.db'))
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        app.init()
        with app.db() as c:
            for source, amount in [('manual', 20), ('resumen:2025', 100), ('import:test', 25)]:
                c.execute('INSERT INTO tx(date,kind,category,concept,amount,source) VALUES(?,?,?,?,?,?)',
                          ('2025-01-01', 'gasto', 'Test', 'Synthetic', amount, source))
            c.executemany('INSERT INTO balance(date,account,amount,source) VALUES(?,?,?,?)', [
                ('2025-01-01', 'Test account', 500, 'import'),
                ('2025-01-02', 'Test account', 600, 'manual'),
            ])

    def snapshot(self):
        with app.db() as c:
            return tuple(tuple(tuple(r) for r in c.execute(f'SELECT * FROM {table} ORDER BY id'))
                         for table in ('tx', 'balance'))

    def request(self, payload):
        handler = WipeRequest(payload)
        handler.do_POST()
        return handler.result

    def test_invalid_scopes_do_not_delete_anything(self):
        before = self.snapshot()
        for payload in ({}, {'scope': None}, {'scope': ''}, {'scope': 'typo'},
                        {'scope': True}, {'scope': 1}, {'scope': []}, {'scope': {}}):
            with self.subTest(payload=payload):
                status, result = self.request(payload)
                self.assertEqual(status, 400)
                self.assertIn('error', result)
                self.assertEqual(self.snapshot(), before)

    def test_imports_scope_preserves_manual_data(self):
        self.assertEqual(self.request({'scope': 'imports'})[0], 200)
        with app.db() as c:
            for table in ('tx', 'balance'):
                self.assertEqual([r[0] for r in c.execute(f'SELECT source FROM {table}')], ['manual'])

    def test_all_scope_still_deletes_all_transactions_and_balances(self):
        self.assertEqual(self.request({'scope': 'all'})[0], 200)
        self.assertEqual(self.snapshot(), ((), ()))


if __name__ == '__main__':
    unittest.main()
