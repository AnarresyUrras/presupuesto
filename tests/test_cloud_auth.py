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
            result = self.request("/register", "POST", {"email": body["email"]})
            self.assertEqual(result["status"], 201)
            self.assertTrue(result["body"]["verification_required"])
            self.assertEqual(self.request("/login", "POST", body)["status"], 401)
            duplicate = self.request("/register", "POST", body)
            self.assertEqual(duplicate["status"], result["status"])
            self.assertEqual(duplicate["body"], result["body"])
            self.assertEqual(mail.call_count, 1)

    @patch("cloud_auth.send_account_email")
    def test_registration_verification_and_login(self, mail):
        with patch.dict("os.environ", {"PRESUPUESTO_REGISTRATION_ENABLED": "true"}):
            body = {"email": "new@example.test", "password": self.password}
            self.assertEqual(self.request("/register", "POST", {"email": body["email"]})["status"], 201)
            email, token, purpose = mail.call_args.args
            self.assertEqual((email, purpose), (body["email"], "verify"))
            self.assertEqual(self.request("/verify", "POST", {"token": token, "password": self.password})["status"], 200)
            self.assertEqual(self.request("/verify", "POST", {"token": token, "password": self.password})["status"], 400)
            self.assertEqual(self.request("/login", "POST", body)["status"], 200)

    @patch("cloud_auth.send_account_email")
    def test_recovery_revokes_existing_session(self, mail):
        body = {"email": self.email, "password": self.password}
        login = self.request("/login", "POST", body)
        cookie = login["headers"]["Set-Cookie"].split(";")[0]
        self.assertEqual(self.request("/forgot", "POST", {"email": self.email})["status"], 200)
        email, token, purpose = mail.call_args.args
        self.assertEqual((email, purpose), (self.email, "reset"))
        new_password = "synthetic-new-password"
        self.assertEqual(self.request("/reset", "POST", {"token": token, "password": new_password})["status"], 200)
        self.assertFalse(self.request("/session", cookie=cookie)["body"]["authenticated"])
        self.assertEqual(self.request("/login", "POST", body)["status"], 401)
        body["password"] = new_password
        self.assertEqual(self.request("/login", "POST", body)["status"], 200)

    @patch("cloud_auth.send_account_email")
    def test_unknown_recovery_has_same_response(self, mail):
        known = self.request("/forgot", "POST", {"email": self.email})
        unknown = self.request("/forgot", "POST", {"email": "missing@example.test"})
        self.assertEqual(known["status"], unknown["status"])
        self.assertEqual(known["body"], unknown["body"])
        self.assertEqual(mail.call_count, 1)

    @patch("cloud_auth.send_account_email")
    def test_resend_invalidates_previous_token(self, mail):
        with patch.dict("os.environ", {"PRESUPUESTO_REGISTRATION_ENABLED": "true"}):
            email = "new@example.test"
            self.assertEqual(self.request("/register", "POST", {"email": email, "password": self.password})["status"], 201)
            old = mail.call_args.args[1]
            self.assertEqual(self.request("/resend", "POST", {"email": email})["status"], 200)
            new = mail.call_args.args[1]
            self.assertNotEqual(old, new)
            self.assertEqual(self.request("/verify", "POST", {"token": old, "password": self.password})["status"], 400)
            self.assertEqual(self.request("/verify", "POST", {"token": new, "password": self.password})["status"], 200)

    @patch("cloud_auth.send_account_email", side_effect=RuntimeError("Synthetic delivery failure"))
    def test_registration_delivery_failure_is_neutral(self, mail):
        with patch.dict("os.environ", {"PRESUPUESTO_REGISTRATION_ENABLED": "true"}):
            result = self.request("/register", "POST", {"email": "new@example.test"})
            self.assertEqual(result["status"], 201)
            self.assertEqual(result["body"], {"verification_required": True})
            self.assertEqual(self.request("/resend", "POST", {"email": "new@example.test"})["status"], 200)
            self.assertEqual(mail.call_count, 2)

    def test_space_api_isolation(self):
        self.assertEqual(self.request("/api/spaces")["status"], 401)
        login = self.request("/login", "POST", {"email": self.email, "password": self.password})
        cookie = login["headers"]["Set-Cookie"].split(";")[0]
        csrf = login["body"]["csrf"]
        initial = self.request("/api/spaces", cookie=cookie)
        self.assertEqual(initial["status"], 200)
        personal = initial["body"]["active_space_id"]
        self.assertEqual(initial["body"]["spaces"], [{"id": personal, "kind": "personal", "name": "Personal"}])
        body = {"name": "Household"}
        self.assertEqual(self.request("/api/spaces", "POST", body, cookie=cookie)["status"], 403)
        self.assertEqual(self.request("/api/spaces", "POST", body, cookie=cookie, csrf=csrf, origin="https://other.test")["status"], 403)
        self.assertEqual(self.request("/api/spaces", cookie=cookie, scheme="http")["status"], 403)
        created = self.request("/api/spaces", "POST", body, cookie=cookie, csrf=csrf)
        self.assertEqual(created["status"], 201)
        shared = created["body"]["id"]
        self.assertEqual(self.request("/api/spaces/active", "POST", {"space_id": shared}, cookie=cookie, csrf=csrf)["status"], 200)
        self.assertEqual(self.request("/api/spaces", cookie=cookie)["body"]["active_space_id"], shared)
        store = UserStore(self.db.with_name(self.db.name + ".auth.sqlite"))
        bob = store.register("bob@example.test", self.password)
        with store.connection() as conn:
            conn.execute("UPDATE users SET verified = 1 WHERE id = ?", (bob,))
        other = self.request("/login", "POST", {"email": "bob@example.test", "password": self.password})
        other_cookie = other["headers"]["Set-Cookie"].split(";")[0]
        other_csrf = other["body"]["csrf"]
        listing = self.request("/api/spaces", cookie=other_cookie)
        self.assertEqual(listing["status"], 200)
        self.assertNotIn(shared, [s["id"] for s in listing["body"]["spaces"]])
        self.assertEqual(self.request("/api/spaces/active", "POST", {"space_id": shared}, cookie=other_cookie, csrf=other_csrf)["status"], 400)
        self.assertEqual(self.request("/api/summary", cookie=cookie)["status"], 503)
        self.assertEqual(self.request("/logout", "POST", {}, cookie=cookie, csrf=csrf)["status"], 200)
        self.assertEqual(self.request("/api/spaces", cookie=cookie)["status"], 401)
        self.assertFalse(self.db.exists())

    @patch("cloud_auth.send_account_email")
    def test_membership_api(self, mail):
        store = UserStore(self.db.with_name(self.db.name + ".auth.sqlite"))
        bob = store.register("bob@example.test", self.password)
        with store.connection() as conn:
            conn.execute("UPDATE users SET verified = 1 WHERE id = ?", (bob,))

        def credentials(email):
            login = self.request("/login", "POST", {"email": email, "password": self.password})
            self.assertEqual(login["status"], 200)
            return {"cookie": login["headers"]["Set-Cookie"].split(";")[0],
                    "csrf": login["body"]["csrf"]}

        owner = credentials(self.email)
        member = credentials("bob@example.test")
        shared = self.request("/api/spaces", "POST", {"name": "Household"}, **owner)["body"]["id"]
        invite = {"space_id": shared, "email": "bob@example.test"}
        self.assertEqual(self.request("/api/spaces/invite", "POST", invite)["status"], 403)
        self.assertEqual(self.request("/api/spaces/invite", "POST", invite, cookie=owner["cookie"])["status"], 403)
        self.assertEqual(self.request("/api/spaces/invite", "POST", invite, origin="https://other.test", **owner)["status"], 403)
        self.assertEqual(self.request("/api/spaces/invite", "POST", invite, scheme="http", **owner)["status"], 403)
        self.assertEqual(self.request("/api/spaces/invite", "POST", invite, **member)["status"], 400)
        mail.assert_not_called()
        sent = self.request("/api/spaces/invite", "POST", invite, **owner)
        self.assertEqual(sent["status"], 202)
        self.assertEqual(sent["body"], {"accepted": True})
        email, token, purpose = mail.call_args.args
        self.assertEqual((email, purpose), ("bob@example.test", "invite"))
        details = self.request("/api/spaces/members", "POST", {"space_id": shared}, **owner)
        self.assertEqual(details["status"], 200)
        self.assertEqual(details["body"]["invitations"][0]["email"], email)
        self.assertNotIn(token, json.dumps(details))
        self.assertEqual(self.request("/api/spaces/accept", "POST", {"token": token}, **owner)["status"], 400)
        self.assertEqual(self.request("/api/spaces/accept", "POST", {"token": token}, **member)["status"], 200)
        self.assertEqual(self.request("/api/spaces/accept", "POST", {"token": token}, **member)["status"], 400)
        self.assertEqual(self.request("/api/spaces/members", "POST", {"space_id": shared}, **member)["body"], {"role": "member"})
        self.assertEqual(self.request("/api/spaces/active", "POST", {"space_id": shared}, **member)["status"], 200)
        remove = {"space_id": shared, "member_id": bob}
        self.assertEqual(self.request("/api/spaces/remove-member", "POST", remove, **member)["status"], 400)
        self.assertEqual(self.request("/api/spaces/remove-member", "POST", remove, **owner)["status"], 200)
        self.assertEqual(self.request("/api/spaces/active", "POST", {"space_id": shared}, **member)["status"], 400)
        self.assertNotEqual(self.request("/api/spaces", cookie=member["cookie"])["body"]["active_space_id"], shared)
        self.assertFalse(self.db.exists())

    @patch("cloud_auth.send_account_email")
    def test_invitation_quota_requires_authorization(self, mail):
        store = UserStore(self.db.with_name(self.db.name + ".auth.sqlite"))
        bob = store.register("bob@example.test", self.password)
        with store.connection() as conn:
            conn.execute("UPDATE users SET verified = 1 WHERE id = ?", (bob,))

        def credentials(email):
            login = self.request("/login", "POST", {"email": email, "password": self.password})
            self.assertEqual(login["status"], 200)
            return {"cookie": login["headers"]["Set-Cookie"].split(";")[0],
                    "csrf": login["body"]["csrf"]}

        owner = credentials(self.email)
        outsider = credentials("bob@example.test")
        shared = self.request("/api/spaces", "POST", {"name": "Household"}, **owner)["body"]["id"]
        body = {"space_id": shared, "email": "bob@example.test"}
        for _ in range(6):
            self.assertEqual(self.request("/api/spaces/invite", "POST", body, **outsider)["status"], 400)
        mail.assert_not_called()
        for _ in range(5):
            self.assertEqual(self.request("/api/spaces/invite", "POST", body, **owner)["status"], 202)
        self.assertEqual(self.request("/api/spaces/invite", "POST", body, **owner)["status"], 429)
        self.assertEqual(mail.call_count, 5)

    def test_session_rotation_and_csrf_binding(self):
        body = {"email": self.email, "password": self.password}
        first = self.request("/login", "POST", body)
        self.assertEqual(first["status"], 200)
        old_cookie = first["headers"]["Set-Cookie"].split(";")[0]
        second = self.request("/login", "POST", body, cookie=old_cookie)
        self.assertEqual(second["status"], 200)
        header = second["headers"]["Set-Cookie"]
        cookie = header.split(";")[0]
        csrf = second["body"]["csrf"]
        self.assertTrue(cookie.startswith("__Host-presupuesto="))
        self.assertNotIn("domain=", header.lower())
        self.assertNotEqual(cookie, old_cookie)
        self.assertNotEqual(csrf, first["body"]["csrf"])
        self.assertFalse(self.request("/session", cookie=old_cookie)["body"]["authenticated"])
        self.assertEqual(self.request("/logout", "POST", {}, cookie=cookie,
                                      csrf=first["body"]["csrf"])["status"], 403)
        self.assertEqual(self.request("/logout", "POST", {}, cookie=cookie,
                                      csrf=csrf, origin="")["status"], 403)
        self.assertTrue(self.request("/session", cookie=cookie)["body"]["authenticated"])
        logout = self.request("/logout", "POST", {}, cookie=cookie, csrf=csrf)
        self.assertEqual(logout["status"], 200)
        self.assertIn("Max-Age=0", logout["headers"]["Set-Cookie"])
        self.assertFalse(self.request("/session", cookie=cookie)["body"]["authenticated"])
