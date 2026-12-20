from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import tempfile
import unittest
from pathlib import Path
from account_tokens import AccountTokenStore


class AccountTokenTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.now = 100000
        self.store = AccountTokenStore(Path(directory.name) / "auth.sqlite", clock=lambda: self.now)
        self.password = "synthetic-old-password"
        self.user = self.store.register("alice@example.test", self.password)

    def test_verification_is_single_use_and_purpose_bound(self):
        token = self.store.issue(self.user, "verify")
        self.assertFalse(self.store.consume(token, "reset", "synthetic-new-password"))
        self.assertTrue(self.store.consume(token, "verify", self.password))
        self.assertFalse(self.store.consume(token, "verify", self.password))
        self.assertEqual(self.store.authenticate("alice@example.test", self.password), self.user)

    def test_replacement_and_expiration(self):
        old = self.store.issue(self.user, "verify")
        new = self.store.issue(self.user, "verify")
        self.assertFalse(self.store.consume(old, "verify", self.password))
        self.now += 86400
        self.assertFalse(self.store.consume(new, "verify", self.password))

    def test_reset_revokes_sessions_and_changes_password(self):
        self.store.consume(self.store.issue(self.user, "verify"), "verify", self.password)
        session, _ = self.store.create_user_session(self.user)
        token = self.store.issue(self.user, "reset")
        new_password = "synthetic-new-password"
        self.assertTrue(self.store.consume(token, "reset", new_password))
        self.assertFalse(self.store.consume(token, "reset", new_password))
        self.assertIsNone(self.store.user_session(session))
        self.assertIsNone(self.store.authenticate("alice@example.test", self.password))
        self.assertEqual(self.store.authenticate("alice@example.test", new_password), self.user)

    def test_stale_password_hash_cannot_create_session_after_reset(self):
        self.store.consume(self.store.issue(self.user, "verify"), "verify", self.password)
        with self.store.connection() as conn:
            old_hash = conn.execute("SELECT password_hash FROM users WHERE id = ?", (self.user,)).fetchone()[0]
        self.store.consume(self.store.issue(self.user, "reset"), "reset", "synthetic-new-password")
        self.assertIsNone(self.store.create_user_session(self.user, expected_hash=old_hash))
        self.assertIsNone(self.store.login_session("alice@example.test", self.password))
        self.assertIsNotNone(self.store.login_session("alice@example.test", "synthetic-new-password"))

    def test_verification_replaces_untrusted_registration_password(self):
        token = self.store.issue(self.user, "verify")
        chosen = "mailbox-owner-password"
        self.assertTrue(self.store.consume(token, "verify", chosen))
        self.assertIsNone(self.store.authenticate("alice@example.test", self.password))
        self.assertEqual(self.store.authenticate("alice@example.test", chosen), self.user)

    def test_account_throttle_is_scoped_and_expires(self):
        for _ in range(5):
            self.assertTrue(self.store.reserve_account_attempt("/login", "192.0.2.1", "alice@example.test"))
        self.assertFalse(self.store.reserve_account_attempt("/login", "192.0.2.2", "alice@example.test"))
        self.assertTrue(self.store.reserve_account_attempt("/login", "192.0.2.1", "bob@example.test"))
        self.assertTrue(self.store.reserve_account_attempt("/forgot", "192.0.2.1", "alice@example.test"))
        self.now += 300
        self.assertTrue(self.store.reserve_account_attempt("/login", "192.0.2.1", "alice@example.test"))

    def test_client_throttle_limits_rotating_accounts(self):
        for index in range(30):
            self.assertTrue(self.store.reserve_account_attempt("/login", "192.0.2.1", f"user{index}@example.test"))
        self.assertFalse(self.store.reserve_account_attempt("/login", "192.0.2.1", "other@example.test"))
        self.assertTrue(self.store.reserve_account_attempt("/login", "192.0.2.2", "other@example.test"))

    def test_concurrent_verification_consumes_token_once(self):
        token = self.store.issue(self.user, "verify")
        barrier = Barrier(2)

        def consume(password):
            barrier.wait(timeout=10)
            return self.store.consume(token, "verify", password)

        passwords = ("synthetic-password-one", "synthetic-password-two")
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(consume, passwords))
        self.assertEqual(results.count(True), 1)
        for password, accepted in zip(passwords, results):
            self.assertEqual(self.store.authenticate("alice@example.test", password),
                             self.user if accepted else None)

    def test_concurrent_account_throttle_is_atomic(self):
        barrier = Barrier(8)

        def reserve(index):
            barrier.wait(timeout=10)
            return self.store.reserve_account_attempt(
                "/login", f"192.0.2.{index + 1}", "alice@example.test")

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(reserve, range(8)))
        self.assertEqual(results.count(True), 5)
        self.assertEqual(results.count(False), 3)
