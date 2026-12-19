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


class RecurringMovementTests(unittest.TestCase):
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
        self.request("rec", "POST", dict(kind="gasto", category="Synthetic",
                     concept="Synthetic recurring", amount=50, day=1,
                     account="Test bank", dest="", start=self.month))

    def request(self, path, method="GET", body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.url + path, data=data, method=method,
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=5) as response:
            return json.load(response)

    def rows(self):
        return self.request("tx?month=" + self.month)

    def test_deleted_occurrence_stays_deleted_after_restart(self):
        row, = self.rows()
        self.request("tx/" + str(row["id"]), "DELETE")
        self.assertEqual(self.rows(), [])
        app.init()
        self.assertEqual(self.rows(), [])
        self.assertEqual(len(self.request("rec")), 1)

    def test_edit_preserves_occurrence_identity_and_definition(self):
        row, = self.rows()
        path = "tx/" + str(row["id"])
        payload = dict(date=self.month + "-02", kind="gasto", category="Synthetic",
                       concept="Edited occurrence", amount=75, tags="",
                       account="Test bank", dest="")
        self.request(path, "PUT", payload)
        edited, = self.rows()
        self.assertEqual(edited["id"], row["id"])
        self.assertEqual(edited["rec_id"], row["rec_id"])
        self.assertEqual(edited["amount"], 75)
        self.assertEqual(self.request("rec")[0]["amount"], 50)
        payload["date"] = app.next_month() + "-01"
        with self.assertRaises(HTTPError) as error:
            self.request(path, "PUT", payload)
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(self.rows()[0]["date"], self.month + "-02")
