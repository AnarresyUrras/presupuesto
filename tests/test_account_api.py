import json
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
