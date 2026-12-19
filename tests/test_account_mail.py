import json
import unittest
from unittest.mock import patch
from urllib.error import URLError
from account_mail import send_account_email


class AccountMailTests(unittest.TestCase):
    def setUp(self):
        settings = patch.dict("os.environ", {
            "PRESUPUESTO_MAIL_API_KEY": "synthetic-key",
            "PRESUPUESTO_MAIL_FROM": "Presupuesto <test@example.test>",
            "PRESUPUESTO_ORIGIN": "https://example.test",
        })
        settings.start()
        self.addCleanup(settings.stop)

    @patch("account_mail.urlopen")
    def test_verification_and_reset_links(self, send):
        send.return_value.__enter__.return_value.status = 200
        for purpose in ("verify", "reset"):
            send_account_email("alice@example.test", "synthetic-token", purpose)
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.resend.com/emails")
            self.assertEqual(request.get_header("Authorization"), "Bearer synthetic-key")
            payload = json.loads(request.data)
            self.assertEqual(payload["to"], ["alice@example.test"])
            self.assertIn("https://example.test/" + purpose + "#token=synthetic-token", payload["text"])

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
