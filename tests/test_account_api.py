import json
from concurrent.futures import ThreadPoolExecutor
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
import app


class AccountApiTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db_patch = patch.object(app, 'DB', str(Path(directory.name) / 'test.db'))
        db_patch.start()
        self.addCleanup(db_patch.stop)
        app.init()
        server = ThreadingHTTPServer(('127.0.0.1', 0), app.H)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 5)
        self.addCleanup(server.shutdown)
        self.url = f'http://127.0.0.1:{server.server_port}/api/'

    def request(self, path, body=None):
        request = Request(self.url + path,
                          data=json.dumps(body).encode() if body is not None else None,
                          headers={'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            with response:
                return response.code, json.load(response)

    def test_manual_transaction_requires_account(self):
        body = dict(date='2024-01-01', kind='ingreso', category='Test',
                    concept='Synthetic', amount=2500, account='')
        self.assertEqual(self.request('tx', body)[0], 400)
        body['account'] = 'Checking'
        self.assertEqual(self.request('tx', body)[0], 200)
        self.assertEqual(self.request('networth')[1]['accounts']['Checking'][-1], 2500)

    def test_transfer_requires_distinct_accounts(self):
        body = dict(date='2024-01-01', kind='ahorro', category='Test',
                    concept='Synthetic', amount=50, account='Checking', dest='checking')
        self.assertEqual(self.request('tx', body)[0], 400)
        body['dest'] = 'Savings'
        self.assertEqual(self.request('tx', body)[0], 200)
        accounts = self.request('networth')[1]['accounts']
        self.assertEqual(accounts['Checking'][-1], -50)
        self.assertEqual(accounts['Savings'][-1], 50)

    def test_recurring_transaction_requires_account(self):
        body = dict(kind='gasto', category='Test', concept='Synthetic',
                    amount=50, day=1, account='', dest='', start='9999-01')
        self.assertEqual(self.request('rec', body)[0], 400)
        body['account'] = 'Checking'
        self.assertEqual(self.request('rec', body)[0], 200)

    def test_bulk_assignment_is_atomic(self):
        with app.db() as c:
            c.executemany("INSERT INTO tx(id,date,kind,amount) VALUES(?,?,?,?)",
                          [(1, '2024-01-01', 'ingreso', 2500),
                           (2, '2024-01-01', 'gasto', 50)])
        body = dict(table='tx', ids=[1, 999], account='Checking', dest='')
        self.assertEqual(self.request('assign_accounts', body)[0], 400)
        self.assertEqual(len(self.request('unassigned')[1]['tx']), 2)
        body['ids'] = [1, 2]
        status, result = self.request('assign_accounts', body)
        self.assertEqual(status, 200)
        self.assertEqual(result['updated'], 2)
        self.assertEqual(self.request('unassigned')[1]['tx'], [])
        self.assertEqual(self.request('networth')[1]['accounts']['Checking'][-1], 2450)
        self.assertEqual(self.request('assign_accounts', body)[0], 400)

    def test_invalid_financial_inputs_are_rejected(self):
        body = dict(date='2024-01-01', kind='ingreso', category='Test',
                    concept='Synthetic', amount=2500, account='Checking')
        for change in (dict(date='2024-02-30'), dict(account=42),
                       dict(amount='2500'), dict(amount=True)):
            self.assertEqual(self.request('tx', dict(body, **change))[0], 400)
        self.assertEqual(self.request('balance', dict(date='bad', account='Checking', amount=1))[0], 400)
        recurring = dict(kind='gasto', category='Test', concept='Synthetic',
                         amount=50, day=1, account='Checking', start='2024-13')
        self.assertEqual(self.request('rec', recurring)[0], 400)
        self.assertEqual(self.request('rec', dict(recurring, start='2024-01', day=0))[0], 400)
        self.assertEqual(self.request('networth')[1]['accounts'], {})

    def test_nonpositive_transaction_and_recurring_amounts_are_rejected(self):
        tx = dict(date='2025-01-01', kind='gasto', category='Test',
                  concept='Synthetic', account='Checking')
        rec = dict(kind='gasto', category='Test', concept='Synthetic',
                   account='Checking', day=1, start='9999-01')
        for path, body in [('tx', tx), ('rec', rec)]:
            for amount in (0, -1):
                with self.subTest(path=path, amount=amount):
                    self.assertEqual(self.request(path, dict(body, amount=amount))[0], 400)
        with app.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM tx").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM rec").fetchone()[0], 0)
        self.assertEqual(self.request('balance', dict(date='2025-01-01',
                                                      account='Checking', amount=-1))[0], 200)

    def test_rule_requires_nonempty_pattern_and_action(self):
        body = dict(pattern='Synthetic', category='Test', tags='')
        for change in (dict(pattern=''), dict(pattern='  '), dict(pattern=None),
                       dict(category='', tags=' '), dict(tags=None), dict(category=42)):
            with self.subTest(change=change):
                self.assertEqual(self.request('rule', dict(body, **change))[0], 400)
        self.assertEqual(self.request('rule', {})[0], 400)
        self.assertEqual(self.request('rule')[1], [])
        self.assertEqual(self.request('rule', body)[0], 200)
        self.assertEqual(len(self.request('rule')[1]), 1)

    def test_account_lock_requires_valid_name_and_state(self):
        for body in ({}, dict(name='', locked=1), dict(name=1, locked=1),
                     dict(name='Checking', locked='1'), dict(name='Checking', locked=2),
                     dict(name='Checking', locked=True)):
            with self.subTest(body=body):
                self.assertEqual(self.request('acct', body)[0], 400)
        with app.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM acct").fetchone()[0], 0)
        for state in (1, 0):
            self.assertEqual(self.request('acct', dict(name='Checking', locked=state))[0], 200)
            with app.db() as c:
                self.assertEqual(c.execute("SELECT locked FROM acct").fetchone()[0], state)

    def test_rename_rejects_invalid_categories_without_writes(self):
        with app.db() as c:
            c.execute("INSERT INTO tx(date,kind,category,concept,amount) VALUES(?,?,?,?,?)",
                      ('2025-01-01', 'gasto', 'Test', 'Synthetic', 5))
        for body in ({}, dict(old='Test', new=''), dict(old='Test', new=' '),
                     dict(old=None, new='New'), dict(old='Test', new=1)):
            with self.subTest(body=body):
                self.assertEqual(self.request('rename', body)[0], 400)
        self.assertEqual(self.request('cats')[1], ['Test'])
        self.assertEqual(self.request('rename', dict(old='Test', new='New'))[0], 200)
        self.assertEqual(self.request('cats')[1], ['New'])

    def test_concurrent_assignment_rejects_second_writer(self):
        with app.db() as c:
            c.execute("INSERT INTO tx(id,date,kind,amount) VALUES(?,?,?,?)",
                      (1, '2025-01-01', 'gasto', 50))
        barrier = threading.Barrier(2)

        def assign(account):
            barrier.wait(timeout=5)
            return account, self.request('assign_accounts',
                                         dict(table='tx', ids=[1], account=account, dest=''))[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(assign, ['Checking', 'Savings']))
        self.assertCountEqual([status for _, status in results], [200, 400])
        winner, = [account for account, status in results if status == 200]
        with app.db() as c:
            self.assertEqual(c.execute("SELECT account FROM tx WHERE id=1").fetchone()[0], winner)
