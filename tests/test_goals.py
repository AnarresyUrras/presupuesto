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


class SavingsGoalTests(unittest.TestCase):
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

    def test_shared_account_reservations(self):
        today = datetime.date.today().isoformat()
        self.request("balance", "POST", {"date": today, "account": "Synthetic", "amount": 500})
        before = self.request("networth")
        for name in ("First", "Second"):
            self.request("goal", "POST", {"name": name, "target": 1000, "account": "Synthetic"})
        first, second = self.request("goal")
        def allocate(goal, amount):
            return self.request("goal_add", "POST", {"id": goal["id"], "amount": amount,
                                "account": "Synthetic", "date": today})
        allocate(first, 300)
        allocate(second, 200)
        with self.assertRaises(HTTPError):
            allocate(second, 1)
        allocate(first, -50)
        allocate(second, 50)
        with self.assertRaises(HTTPError):
            allocate(first, -251)
        self.assertEqual([g["saved"] for g in self.request("goal")], [250, 250])
        self.assertEqual(self.request("networth"), before)
        app.init()
        self.assertEqual(len(self.request("goal_allocation")), 4)
        self.request("goal/" + str(first["id"]), "DELETE")
        allocate(second, 250)
        self.assertEqual(self.request("goal")[0]["saved"], 500)

    def test_goal_target_caps_contributions(self):
        today = datetime.date.today().isoformat()
        self.request("balance", "POST", {"date": today, "account": "Synthetic", "amount": 2000})
        self.request("goal", "POST", {"name": "Target", "target": 1000})
        goal, = self.request("goal")
        def allocate(amount):
            return self.request("goal_add", "POST", {"id": goal["id"], "amount": amount,
                                "account": "Synthetic", "date": today})
        allocate(900)
        with self.assertRaises(HTTPError):
            allocate(200)
        allocate(100)
        with self.assertRaises(HTTPError):
            allocate(1)
        allocate(-50)
        allocate(50)
        self.assertEqual(self.request("goal")[0]["saved"], 1000)

    def test_reserved_funds_protected_from_transaction_changes(self):
        today = datetime.date.today().isoformat()
        income = dict(date=today, kind="ingreso", category="Synthetic",
                      concept="Income", amount=500, account="Synthetic", dest="", tags="")
        self.request("tx", "POST", income)
        row, = self.request("tx?month=" + today[:7])
        self.request("goal", "POST", {"name": "Target", "target": 400})
        goal, = self.request("goal")
        allocation = {"id": goal["id"], "account": "Synthetic", "date": today}
        self.request("goal_add", "POST", dict(allocation, amount=400))
        expense = dict(income, kind="gasto", amount=101)
        with self.assertRaises(HTTPError):
            self.request("tx", "POST", expense)
        with self.assertRaises(HTTPError):
            self.request("tx/" + str(row["id"]), "PUT", dict(income, amount=399))
        with self.assertRaises(HTTPError):
            self.request("tx/" + str(row["id"]), "DELETE")
        self.request("goal_add", "POST", dict(allocation, amount=-1))
        self.request("tx", "POST", expense)
        self.assertEqual(self.request("networth")["accounts"]["Synthetic"][-1], 399)
