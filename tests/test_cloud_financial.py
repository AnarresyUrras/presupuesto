"""Financial isolation tests through the opt-in WSGI entry point."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
import base64
import datetime
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from invitations import InvitationStore
from account_tokens import AccountTokenStore
from openpyxl import Workbook
from wsgi import application
from cloud_financial import GET_ROUTES, POST_ROUTES


class CloudFinancialTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cloud = Path(directory.name) / "cloud.sqlite"
        self.origin = "https://example.test"
        settings = patch.dict("os.environ", {
            "PRESUPUESTO_CLOUD_DB": str(self.cloud),
            "PRESUPUESTO_ORIGIN": self.origin,
            "PRESUPUESTO_FINANCIAL_ENABLED": "true",
        })
        settings.start()
        self.addCleanup(settings.stop)
        self.store = InvitationStore(self.cloud.with_name(self.cloud.name + ".auth.sqlite"))
        self.users = [self.store.register(email, "synthetic-password")
                      for email in ("alice@example.test", "bob@example.test")]
        with self.store.connection() as conn:
            conn.execute("UPDATE users SET verified = 1")
        self.sessions = [self.store.create_user_session(user) for user in self.users]
        self.personal = [self.store.personal_space(user) for user in self.users]
        self.shared = self.store.create_shared_space(self.users[0], "Shared")

    def request(self, method, path, space, user=0, body=None, csrf=True, scheme="https", origin=None, query="", raw=None):
        token, secret = self.sessions[user]
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
        env = {
            "PATH_INFO": path, "REQUEST_METHOD": method, "QUERY_STRING": query,
            "CONTENT_LENGTH": str(len(data)), "CONTENT_TYPE": "application/json",
            "HTTP_COOKIE": "__Host-presupuesto=" + token,
            "HTTP_X_CSRF_TOKEN": secret if csrf else "",
            "HTTP_X_SPACE_ID": str(space),
            "HTTP_ORIGIN": self.origin if origin is None else origin,
            "wsgi.input": io.BytesIO(data), "wsgi.url_scheme": scheme,
        }
        result = {}
        def start_response(status, headers):
            result["status"] = int(status.split()[0])
        response = b"".join(application(env, start_response))
        return result["status"], json.loads(response)

    def test_denied_requests_do_not_provision(self):
        self.assertEqual(self.request("GET", "/api/summary", self.personal[1])[0], 400)
        self.assertEqual(self.request("GET", "/api/summary", self.personal[0], csrf=False)[0], 403)
        self.assertEqual(self.request("GET", "/api/summary", self.personal[0], scheme="http")[0], 403)
        self.assertEqual(self.request("POST", "/api/wipe", self.personal[0], body={"scope": "all"},
                                      origin="https://other.test")[0], 403)
        self.assertEqual(self.request("GET", "/api/summary", "../1")[0], 400)
        self.assertFalse(self.cloud.with_name(self.cloud.name + ".spaces").exists())

    def test_mutation_query_strings_are_rejected_before_provisioning(self):
        for method, path in (("POST", "/api/wipe"), ("PUT", "/api/tx/1"),
                             ("DELETE", "/api/tx/1")):
            with self.subTest(method=method):
                status, response = self.request(method, path, self.personal[0],
                                                body={"scope": "all"}, query="unexpected=1")
                self.assertEqual(status, 400)
                self.assertEqual(response["error"], "Query parameters are not allowed for writes")
        self.assertFalse(self.cloud.with_name(self.cloud.name + ".spaces").exists())

    def test_invalid_json_does_not_provision_financial_database(self):
        for raw in (b"null", b"[]", b"42", b"{", b'{"amount":NaN}',
                    b'{"amount":Infinity}', b'{"amount":1e999}',
                    b'{"name":"\xff"}', b'{"nested":' + b"[" * 2000 + b"]" * 2000 + b"}"):
            with self.subTest(raw=raw[:40]):
                status, response = self.request("POST", "/api/tx", self.personal[0], raw=raw)
                self.assertEqual(status, 400)
                self.assertEqual(response["error"], "Invalid JSON request")
        self.assertFalse(self.cloud.with_name(self.cloud.name + ".spaces").exists())

    def test_transactions_and_wipe_are_space_local(self):
        for user, amount in enumerate((100, 200)):
            body = {"date": "2026-01-01", "kind": "ingreso", "category": "Test",
                    "concept": "Synthetic", "amount": amount, "account": "cash", "dest": ""}
            status, response = self.request("POST", "/api/tx", self.personal[user], user, body)
            self.assertEqual(status, 200, response)
        for user, amount in enumerate((100, 200)):
            status, rows = self.request("GET", "/api/summary", self.personal[user], user)
            self.assertEqual(status, 200)
            self.assertEqual(rows[0]["t"], amount)
        self.assertEqual(self.request("POST", "/api/wipe", self.personal[1], body={"scope": "all"})[0], 400)
        self.assertEqual(self.request("POST", "/api/wipe", self.personal[0], body={"scope": "all"})[0], 200)
        self.assertEqual(self.request("GET", "/api/summary", self.personal[0])[1], [])
        self.assertEqual(self.request("GET", "/api/summary", self.personal[1], 1)[1][0]["t"], 200)
        self.assertFalse(self.cloud.exists())

    def test_membership_revocation_blocks_financial_access(self):
        owner, member = (session[0] for session in self.sessions)
        invitation = self.store.issue_invitation(owner, self.shared, "bob@example.test")
        self.store.accept_invitation(member, invitation)
        self.assertEqual(self.request("GET", "/api/summary", self.shared, 1)[0], 200)
        self.store.remove_member(owner, self.shared, self.users[1])
        self.assertEqual(self.request("GET", "/api/summary", self.shared, 1)[0], 400)
        self.assertEqual(self.request("GET", "/api/summary", self.shared)[0], 200)

    def test_feature_gate_and_unknown_routes(self):
        with patch.dict("os.environ", {"PRESUPUESTO_FINANCIAL_ENABLED": "false"}):
            self.assertEqual(self.request("GET", "/api/summary", self.personal[0])[0], 503)
        self.assertEqual(self.request("GET", "/health", self.personal[0])[1]["financial_access"], "enabled")
        self.assertEqual(self.request("GET", "/", self.personal[0])[0], 503)
        self.assertEqual(self.request("POST", "/api/unknown", self.personal[0], body={})[0], 503)
        self.assertFalse(self.cloud.with_name(self.cloud.name + ".spaces").exists())

    def test_import_replacement_is_space_local(self):
        def workbook(amount):
            book = Workbook()
            sheet = book.active
            sheet.title = "2026"
            sheet.append(["INCOME"])
            sheet.append(["Salary", amount])
            stream = io.BytesIO()
            book.save(stream)
            book.close()
            return {"data": base64.b64encode(stream.getvalue()).decode("ascii")}

        for user, amount in enumerate((100, 200)):
            status, response = self.request("POST", "/api/import", self.personal[user],
                                            user, workbook(amount))
            self.assertEqual(status, 200, response)
            self.assertEqual(response["n"], 1)
        status, response = self.request("POST", "/api/import", self.personal[0],
                                        body=workbook(300))
        self.assertEqual(status, 200, response)
        self.assertEqual(response["n"], 1)
        for user, amount in enumerate((300, 200)):
            status, rows = self.request("GET", "/api/summary", self.personal[user], user)
            self.assertEqual(status, 200)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["t"], amount)

    def test_n26_import_is_shared_only_and_atomic_across_member_sessions(self):
        header='"Booking Date","Value Date","Partner Name","Partner Iban",Type,"Payment Reference","Account Name","Amount (EUR)","Original Amount","Original Currency","Exchange Rate"\n'
        csv=header+'2026-12-01,2026-12-01,Synthetic shop,,Card Payment,Fixture,Shared,-12.50,,,\n'
        body={"account":"joint","data":base64.b64encode(csv.encode()).decode()}
        self.assertEqual(self.request("POST","/api/n26/preview",self.personal[0],body=body)[0],400)
        self.assertEqual(self.request("POST","/api/n26/preview",self.shared,user=1,body=body)[0],400)
        self.assertEqual(self.request("POST","/api/n26/preview",self.shared,body=body,csrf=False)[0],403)
        self.assertFalse(self.cloud.with_name(self.cloud.name + ".spaces").exists())
        self.assertEqual(self.request("POST","/api/account_type",self.shared,body={"name":"joint","kind":"cash"})[0],200)
        # The registered owner and accepted member share the same statement review.
        owner,member=(session[0] for session in self.sessions)
        invite=self.store.issue_invitation(owner,self.shared,"bob@example.test")
        self.store.accept_invitation(member,invite)
        st,preview=self.request("POST","/api/n26/preview",self.shared,user=1,body=body)
        self.assertEqual(st,200,preview)
        commit={**body,"review_id":preview['review_id'],"selected":[{"key":preview['rows'][0]['key'],"category":"Groceries","allow_possible":False}]}
        self.assertEqual(self.request("POST","/api/n26/commit",self.shared,user=1,body=commit)[0],200)
        self.assertEqual(self.request("POST","/api/n26/commit",self.shared,body=commit)[0],409)
        self.assertEqual(len(self.request("GET","/api/tx",self.shared,query="month=2026-12")[1]),1)
        self.assertEqual(self.request("GET","/api/tx",self.personal[0],query="month=2026-12")[1],[])
        self.store.remove_member(owner,self.shared,self.users[1])
        self.assertEqual(self.request("POST","/api/n26/preview",self.shared,user=1,body=body)[0],400)

    def test_recurring_generation_and_deletion_are_space_local(self):
        month = datetime.date.today().strftime("%Y-%m")
        for user, amount in enumerate((100, 200)):
            body = {"kind": "ingreso", "category": "Test", "concept": "Recurring",
                    "amount": amount, "account": "cash", "dest": "", "day": 1,
                    "start": month}
            status, response = self.request("POST", "/api/rec", self.personal[user], user, body)
            self.assertEqual(status, 200, response)
        for user, amount in enumerate((100, 200)):
            for _ in range(2):
                status, rows = self.request("GET", "/api/summary", self.personal[user], user)
                self.assertEqual(status, 200)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["t"], amount)
        self.assertEqual(self.request("DELETE", "/api/rec/1", self.personal[1])[0], 400)
        self.assertEqual(self.request("DELETE", "/api/rec/1", self.personal[0])[0], 200)
        self.assertEqual(self.request("GET", "/api/summary", self.personal[0])[1], [])
        self.assertEqual(self.request("GET", "/api/summary", self.personal[1], 1)[1][0]["t"], 200)

    def test_concurrent_requests_remain_isolated(self):
        barrier = Barrier(2, timeout=10)

        def write(user):
            barrier.wait()
            for index in range(3):
                body = {"date": "2026-01-01", "kind": "ingreso", "category": "Test",
                        "concept": "Concurrent", "amount": (user + 1) * 100,
                        "account": "cash", "dest": ""}
                status, response = self.request("POST", "/api/tx", self.personal[user], user, body)
                self.assertEqual(status, 200, response)
            return self.request("GET", "/api/summary", self.personal[user], user)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, (0, 1)))
        for user, (status, rows) in enumerate(results):
            self.assertEqual(status, 200)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["t"], (user + 1) * 300)

    def test_revoked_session_cannot_access_financial_data(self):
        self.assertEqual(self.request("GET", "/api/summary", self.personal[0])[0], 200)
        self.store.revoke_user_session(self.sessions[0][0])
        self.assertEqual(self.request("GET", "/api/summary", self.personal[0])[0], 401)
        self.assertEqual(self.request("POST", "/api/wipe", self.personal[0],
                                      body={"scope": "all"})[0], 401)

    def test_revocation_serializes_with_financial_authorization(self):
        owner, member = (session[0] for session in self.sessions)
        invitation = self.store.issue_invitation(owner, self.shared, "bob@example.test")
        self.store.accept_invitation(member, invitation)
        for action in ("membership", "logout", "reset"):
            with self.subTest(action=action):
                if action == "membership":
                    token, space = member, self.shared
                    revoke = lambda: self.store.remove_member(owner, self.shared, self.users[1])
                elif action == "logout":
                    token, space = member, self.personal[1]
                    revoke = lambda: self.store.revoke_user_session(member)
                else:
                    token, _ = self.store.create_user_session(self.users[1])
                    space = self.personal[1]
                    accounts = AccountTokenStore(self.store.path)
                    reset = accounts.issue(self.users[1], "reset")
                    revoke = lambda: accounts.consume(reset, "reset", "synthetic-new-password")

                started = Event()
                def revoke_access():
                    started.set()
                    return revoke()

                with ThreadPoolExecutor(max_workers=1) as executor:
                    with self.store.authorized_financial_space(token, space):
                        future = executor.submit(revoke_access)
                        self.assertTrue(started.wait(timeout=5))
                        self.assertFalse(future.done())
                    future.result(timeout=15)
                with self.assertRaises(ValueError):
                    with self.store.authorized_financial_space(token, space):
                        self.fail("Revoked access was authorized")

    def test_all_financial_routes_require_space_membership(self):
        routes = [("GET", path) for path in sorted(GET_ROUTES)]
        routes += [("POST", path) for path in sorted(POST_ROUTES)]
        routes += [("PUT", "/api/tx/1")]
        routes += [("DELETE", "/api/" + resource + "/1")
                   for resource in ("tx", "balance", "rule", "goal", "rec", "valuation")]
        with patch("cloud_financial.provision_space_database") as provision:
            for method, path in routes:
                with self.subTest(method=method, path=path):
                    status, _ = self.request(method, path, self.personal[1], body={})
                    self.assertEqual(status, 400)
            provision.assert_not_called()
        self.assertFalse(self.cloud.with_name(self.cloud.name + ".spaces").exists())
