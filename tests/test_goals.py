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

    def test_manual_and_linked_goals(self):
        today = datetime.date.today().isoformat()
        self.request("balance", "POST", {"date": today, "account": "Synthetic", "amount": 500})
        before = self.request("networth")
        self.request("goal", "POST", {"name": "Manual", "target": 200, "deadline": ""})
        goal, = self.request("goal")
        self.request("goal_add", "POST", {"id": goal["id"], "amount": 100})
        self.request("goal_add", "POST", {"id": goal["id"], "amount": -25})
        self.assertEqual(self.request("goal")[0]["saved"], 75)
        with self.assertRaises(HTTPError):
            self.request("goal_add", "POST", {"id": goal["id"], "amount": -100})
        self.request("goal", "POST", {"name": "Linked", "target": 1000, "account": "Synthetic"})
        linked = self.request("goal")[1]
        self.assertEqual(linked["saved"], 500)
        with self.assertRaises(HTTPError):
            self.request("goal", "POST", {"name": "Duplicate", "target": 1000, "account": "SYNTHETIC"})
        with self.assertRaises(HTTPError):
            self.request("goal_add", "POST", {"id": linked["id"], "amount": 10})
        self.assertEqual(self.request("networth"), before)
        app.init()
        self.assertEqual(self.request("goal")[0]["saved"], 75)
        self.assertEqual(self.request("goal")[1]["saved"], 500)
