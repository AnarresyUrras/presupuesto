import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from spaces import SpaceStore
from auth import SESSION_SECONDS


class SpaceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.now = 100000
        self.store = SpaceStore(Path(directory.name) / "auth.sqlite", clock=lambda: self.now)
        self.alice = self.store.register("alice@example.test", "synthetic-password")
        self.bob = self.store.register("bob@example.test", "synthetic-password")
        with self.store.connection() as conn:
            conn.execute("UPDATE users SET verified = 1")
        self.a, _ = self.store.create_user_session(self.alice)
        self.b, _ = self.store.create_user_session(self.bob)

    def test_concurrent_personal_provisioning(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(self.store.personal_space, [self.alice] * 8))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(self.store.list_spaces(self.alice)), 1)

    def test_session_selection_and_ownership(self):
        other, _ = self.store.create_user_session(self.alice)
        personal = self.store.session_spaces(self.a)["active_space_id"]
        shared = self.store.create_shared_space_for_session(self.a, "Household")
        self.store.select_space(self.a, shared)
        self.assertEqual(self.store.session_spaces(self.a)["active_space_id"], shared)
        self.assertEqual(self.store.session_spaces(other)["active_space_id"], personal)
        with self.assertRaises(ValueError):
            self.store.select_space(self.b, shared)
        self.assertNotIn(shared, [s["id"] for s in self.store.session_spaces(self.b)["spaces"]])

    def test_revocation_and_expiry(self):
        shared = self.store.create_shared_space_for_session(self.a, "Household")
        self.store.select_space(self.a, shared)
        self.store.revoke_user_session(self.a)
        with self.store.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM active_spaces").fetchone()[0], 0)
        self.now += SESSION_SECONDS
        for token in (self.a, self.b):
            with self.assertRaises(ValueError):
                self.store.session_spaces(token)
            with self.assertRaises(ValueError):
                self.store.select_space(token, shared)
            with self.assertRaises(ValueError):
                self.store.create_shared_space_for_session(token, "Denied")

    def test_unverified_and_invalid_input(self):
        pending = self.store.register("pending@example.test", "synthetic-password")
        with self.assertRaises(ValueError):
            self.store.personal_space(pending)
        for name in ("", " ", "x" * 101, None):
            with self.assertRaises(ValueError):
                self.store.create_shared_space_for_session(self.a, name)
        for value in (True, "1", -1, 2**64, None):
            with self.assertRaises(ValueError):
                self.store.select_space(self.a, value)
