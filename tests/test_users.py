import tempfile
import unittest
from pathlib import Path
from users import UserStore, normalize_email


class UserTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = UserStore(Path(directory.name) / "auth.sqlite")
        self.password = "synthetic-test-password"

    def test_registration_and_unique_normalized_email(self):
        first = self.store.register(" Alice@Example.test ", self.password)
        second = self.store.register("bob@example.test", self.password)
        self.assertNotEqual(first, second)
        with self.assertRaises(ValueError):
            self.store.register("alice@example.test", self.password)

    def test_unverified_user_cannot_authenticate(self):
        user = self.store.register("alice@example.test", self.password)
        self.assertIsNone(self.store.authenticate("alice@example.test", self.password))
        with self.store.connection() as conn:
            conn.execute("UPDATE users SET verified = 1 WHERE id = ?", (user,))
        self.assertEqual(self.store.authenticate("ALICE@example.test", self.password), user)
        self.assertIsNone(self.store.authenticate("alice@example.test", "wrong"))
        self.assertIsNone(self.store.authenticate("missing@example.test", self.password))

    def test_invalid_email(self):
        for email in (None, "", "alice", "a@b", "a b@example.test"):
            with self.subTest(email=email), self.assertRaises(ValueError):
                normalize_email(email)
