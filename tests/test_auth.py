import unittest

from auth import hash_password, verify_password, new_token, token_digest


class AuthTests(unittest.TestCase):
    def test_password_hashes_use_unique_salts(self):
        password = "synthetic-test-password"
        first = hash_password(password)
        second = hash_password(password)
        self.assertNotEqual(first, second)
        self.assertNotIn(password, first)
        self.assertTrue(verify_password(password, first))
        self.assertTrue(verify_password(password, second))
        self.assertFalse(verify_password("incorrect-password", first))

    def test_invalid_password_and_hash(self):
        with self.assertRaises(ValueError):
            hash_password("short")
        for value in ("", "invalid", None, "pbkdf2_sha256:1:00:00"):
            self.assertFalse(verify_password("synthetic-test-password", value))
        self.assertFalse(verify_password("x" * 1025, "invalid"))

    def test_tokens_are_unique_and_digest_is_stable(self):
        first, second = new_token(), new_token()
        self.assertNotEqual(first, second)
        self.assertEqual(len(token_digest(first)), 64)
        self.assertEqual(token_digest(first), token_digest(first))
        self.assertNotEqual(token_digest(first), token_digest(second))
