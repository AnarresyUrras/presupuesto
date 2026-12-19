"""Authentication primitives for the private cloud application."""
import hashlib
import hmac
import secrets

ITERATIONS = 600_000
SESSION_SECONDS = 12 * 60 * 60


def hash_password(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 1024:
        raise ValueError("Password must contain 12 to 1024 characters")
    salt = secrets.token_bytes(32)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256:{ITERATIONS}:{salt.hex()}:{digest.hex()}"


def verify_password(password, encoded):
    if not isinstance(password, str) or len(password) > 1024:
        return False
    try:
        algorithm, rounds, salt, digest = encoded.split(":")
        if algorithm != "pbkdf2_sha256" or rounds != str(ITERATIONS):
            return False
        salt_bytes = bytes.fromhex(salt)
        expected = bytes.fromhex(digest)
        if len(salt_bytes) != 32 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, ITERATIONS)
        return hmac.compare_digest(actual, expected)
    except (ValueError, AttributeError, TypeError):
        return False


def new_token():
    return secrets.token_urlsafe(32)


def token_digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()
