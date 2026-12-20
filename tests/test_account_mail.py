import json
import unittest
from unittest.mock import patch
from urllib.error import URLError
from account_mail import send_account_email, NoRedirectHandler
from urllib.request import Request
from urllib.error import HTTPError


class AccountMailTests(unittest.TestCase):
    def setUp(self):
        settings = patch.dict("os.environ", {
            "PRESUPUESTO_MAIL_API_KEY": "synthetic-key",
            "PRESUPUESTO_MAIL_FROM": "test@example.test",
            "PRESUPUESTO_ORIGIN": "https://example.test",
        })
        settings.start()
        self.addCleanup(settings.stop)

    @patch("account_mail.urlopen")
    def test_verification_and_reset_links(self, send):
        send.return_value.__enter__.return_value.status = 201
        for purpose in ("verify", "reset"):
            send_account_email("alice@example.test", "synthetic-token", purpose)
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.brevo.com/v3/smtp/email")
            self.assertEqual(request.get_header("Api-key"), "synthetic-key")
            payload = json.loads(request.data)
            self.assertEqual(payload["to"], [{"email": "alice@example.test"}])
            self.assertEqual(payload["sender"], {"name": "Presupuesto", "email": "test@example.test"})
            self.assertIsNone(request.get_header("Authorization"))
            self.assertIn("https://example.test/" + purpose + "#token=synthetic-token", payload["textContent"])

    @patch("account_mail.urlopen")
    def test_missing_configuration_fails_closed(self, send):
        with patch.dict("os.environ", {"PRESUPUESTO_MAIL_API_KEY": ""}):
            with self.assertRaises(ValueError):
                send_account_email("alice@example.test", "token", "verify")
        send.assert_not_called()

    @patch("account_mail.urlopen", side_effect=URLError("synthetic failure"))
    def test_network_error_is_generic(self, send):
        with self.assertRaisesRegex(RuntimeError, "^Mail delivery unavailable$"):
            send_account_email("alice@example.test", "token", "reset")

    @patch("account_mail.urlopen", side_effect=URLError("private-token-and-email@example.test"))
    def test_transport_logs_do_not_disclose_sensitive_data(self, send):
        with self.assertLogs("account_mail", level="WARNING") as logs:
            with self.assertRaises(RuntimeError):
                send_account_email("alice@example.test", "synthetic-token", "reset")
        self.assertEqual(logs.output, ["WARNING:account_mail:Account mail transport failure"])

    @patch("account_mail.urlopen")
    def test_invitation_link(self, send):
        send.return_value.__enter__.return_value.status = 201
        send_account_email("bob@example.test", "synthetic-token", "invite")
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.brevo.com/v3/smtp/email")
        payload = json.loads(request.data)
        self.assertEqual(payload["to"], [{"email": "bob@example.test"}])
        self.assertIn("https://example.test/invite#token=synthetic-token", payload["textContent"])
        self.assertIn("siete días", payload["textContent"])
        self.assertIn("invitado", payload["subject"])

    def test_redirect_handler_rejects_all_redirects(self):
        handler = NoRedirectHandler()
        request = Request("https://api.brevo.com/v3/smtp/email",
                          data=b"synthetic", headers={"api-key": "synthetic-key"})
        for code in (301, 302, 303, 307, 308):
            with self.subTest(code=code):
                self.assertIsNone(handler.redirect_request(
                    request, None, code, "Redirect", {},
                    "https://other.example.test/"))

    @patch("account_mail.urlopen", side_effect=HTTPError(
        "https://api.brevo.com/v3/smtp/email", 302, "Redirect", {}, None))
    def test_redirect_response_is_generic_failure(self, send):
        with self.assertRaisesRegex(RuntimeError, "^Mail delivery unavailable$"):
            send_account_email("alice@example.test", "synthetic-token", "reset")
        send.assert_called_once()
