import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults
from users import UserStore
from wsgi import application


class CloudAuthTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "synthetic.db"
        self.password = "synthetic-test-password"
        self.origin = "https://example.test"
        settings = patch.dict("os.environ", {
            "PRESUPUESTO_CLOUD_DB": str(self.db),
            "PRESUPUESTO_ORIGIN": self.origin,
        })
        settings.start()
        self.addCleanup(settings.stop)
        self.email = 'alice@example.test'
        store = UserStore(self.db.with_name(self.db.name + '.auth.sqlite'))
        user = store.register(self.email, self.password)
        with store.connection() as conn:
            conn.execute('UPDATE users SET verified = 1 WHERE id = ?', (user,))

    def request(self, path, method="GET", body=None, cookie="", csrf="", origin=None, scheme="https"):
        data = json.dumps(body).encode() if body is not None else b""
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=path, REQUEST_METHOD=method,
                   CONTENT_LENGTH=str(len(data)), CONTENT_TYPE="application/json",
                   HTTP_COOKIE=cookie, HTTP_X_CSRF_TOKEN=csrf,
                   HTTP_ORIGIN=self.origin if origin is None else origin)
        env.update({"wsgi.input": io.BytesIO(data), "wsgi.url_scheme": scheme})
        result = {}
        def start_response(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        result["body"] = json.loads(b"".join(application(env, start_response)))
        return result

    def test_login_session_and_logout(self):
        login = self.request("/login", "POST", {"email": self.email, "password": self.password})
        self.assertEqual(login["status"], 200)
        header = login["headers"]["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, header)
        cookie = header.split(";")[0]
        csrf = login["body"]["csrf"]
        self.assertTrue(self.request("/session", cookie=cookie)["body"]["authenticated"])
        self.assertEqual(self.request("/logout", "POST", {}, cookie=cookie)["status"], 403)
        self.assertEqual(self.request("/logout", "POST", {}, cookie=cookie, csrf=csrf)["status"], 200)
        self.assertFalse(self.request("/session", cookie=cookie)["body"]["authenticated"])
        self.assertFalse(self.db.exists())

    def test_reject_insecure_and_cross_origin_login(self):
        body = {"email": self.email, "password": self.password}
        self.assertEqual(self.request("/login", "POST", body, scheme="http")["status"], 403)
        self.assertEqual(self.request("/login", "POST", body, origin="https://other.test")["status"], 403)
        self.assertEqual(self.request("/login", "POST", {"email": self.email, "password": "wrong"})["status"], 401)

    def test_financial_routes_still_blocked_after_login(self):
        login = self.request("/login", "POST", {"email": self.email, "password": self.password})
        cookie = login["headers"]["Set-Cookie"].split(";")[0]
        self.assertEqual(self.request("/api/summary", cookie=cookie)["status"], 503)
        self.assertFalse(self.db.exists())

    def test_registration_disabled_by_default(self):
        with patch.dict("os.environ", {"PRESUPUESTO_REGISTRATION_ENABLED": "false"}):
            result = self.request("/register", "POST", {"email": "new@example.test", "password": self.password})
        self.assertEqual(result["status"], 403)

    @patch("cloud_auth.send_account_email")
    def test_registration_requires_verification(self, mail):
        with patch.dict("os.environ", {"PRESUPUESTO_REGISTRATION_ENABLED": "true"}):
            body = {"email": "new@example.test", "password": self.password}
            result = self.request("/register", "POST", body)
            self.assertEqual(result["status"], 201)
            self.assertTrue(result["body"]["verification_required"])
            self.assertEqual(self.request("/login", "POST", body)["status"], 401)
            self.assertEqual(self.request("/register", "POST", body)["status"], 400)
