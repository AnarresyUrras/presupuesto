import tempfile
import unittest
from pathlib import Path
from auth import SESSION_SECONDS
from auth_store import AuthStore, MAX_ATTEMPTS, WINDOW_SECONDS


class AuthStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "auth.sqlite"
        self.now = 10000
        self.store = AuthStore(self.path, lambda: self.now)

    def test_session_persists_and_expires(self):
        token, csrf = self.store.create_session()
        other = AuthStore(self.path, lambda: self.now)
        self.assertEqual(other.session(token), csrf)
        self.now += SESSION_SECONDS
        self.assertIsNone(other.session(token))

    def test_revocation_and_invalid_tokens(self):
        token, csrf = self.store.create_session()
        self.assertEqual(self.store.session(token), csrf)
        self.store.revoke(token)
        self.assertIsNone(self.store.session(token))
        for invalid in (None, "", "é" * 43, "x" * 43):
            self.assertIsNone(self.store.session(invalid))

    def test_throttle_shared_between_instances(self):
        other = AuthStore(self.path, lambda: self.now)
        for _ in range(MAX_ATTEMPTS):
            self.assertTrue(self.store.reserve_login_attempt())
        self.assertFalse(other.reserve_login_attempt())
        self.now += WINDOW_SECONDS
        self.assertTrue(other.reserve_login_attempt())
