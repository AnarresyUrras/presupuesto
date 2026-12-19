import datetime
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import app


class InvestmentValuationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p = patch.object(app, "DB", str(Path(temp.name) / "test.db"))
        p.start()
        self.addCleanup(p.stop)
        app.init()
        server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.H)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/api/"
        self.month = datetime.date.today().strftime("%Y-%m")
    def request(self, path, method="GET", body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.url + path, data=data, method=method,
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=5) as response:
            return json.load(response)

    def test_valuation_reconciles_flows_without_changing_summary(self):
        today = datetime.date.today()
        first = (today - datetime.timedelta(days=3)).isoformat()
        second = (today - datetime.timedelta(days=2)).isoformat()
        last = today.isoformat()
        self.request("account_type", "POST", {"name": "Test ETF", "kind": "investment"})
        self.request("valuation", "POST", {"account": "Test ETF", "date": first, "amount": 1000})
        self.request("tx", "POST", dict(date=second, kind="ahorro", category="Synthetic",
                     concept="Contribution", amount=200, account="Test bank", dest="Test ETF"))
        before = self.request("summary")
        self.request("valuation", "POST", {"account": "Test ETF", "date": last, "amount": 1250})
        worth = self.request("networth")
        self.assertEqual(worth["accounts"]["test etf"][-1], 1250)
        self.assertEqual(worth["valuation_changes"]["test etf"], 50)
        self.assertEqual(self.request("summary"), before)
        self.request("valuation", "POST", {"account": "Test ETF", "date": last, "amount": 1150})
        self.assertEqual(len(self.request("valuation")), 2)
        self.assertEqual(self.request("networth")["valuation_changes"]["test etf"], -50)

    def test_withdrawal_and_same_day_snapshot_reconciliation(self):
        today = datetime.date.today()
        first = (today - datetime.timedelta(days=4)).isoformat()
        middle = (today - datetime.timedelta(days=2)).isoformat()
        last = today.isoformat()
        self.request("account_type", "POST", {"name": "Test ETF", "kind": "investment"})
        self.request("balance", "POST", {"account": "Test ETF", "date": first, "amount": 900})
        self.request("valuation", "POST", {"account": "Test ETF", "date": middle, "amount": 1000})
        self.request("tx", "POST", dict(date=last, kind="ahorro", category="Synthetic",
                     concept="Withdrawal", amount=200, account="Test ETF", dest="Test bank"))
        self.request("valuation", "POST", {"account": "Test ETF", "date": last, "amount": 850})
        worth = self.request("networth")
        name = next(k for k in worth["accounts"] if k.lower() == "test etf")
        self.assertEqual(worth["accounts"][name][worth["dates"].index(first)], 900)
        self.assertEqual(worth["accounts"][name][worth["dates"].index(middle)], 1000)
        self.assertEqual(worth["accounts"][name][-1], 850)
        self.assertEqual(worth["valuation_changes"][name], 50)
        bank = next(k for k in worth["accounts"] if k.lower() == "test bank")
        self.assertEqual(worth["accounts"][bank][-1], 200)
