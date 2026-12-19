"""User identity storage for multi-user authentication."""
import re
import sqlite3
from auth import hash_password, verify_password, new_token, token_digest, SESSION_SECONDS
from auth_store import AuthStore


def normalize_email(email):
    if not isinstance(email, str):
        raise ValueError("Invalid email")
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Invalid email")
    return email


DUMMY_HASH = hash_password(new_token())


class UserStore(AuthStore):
    def __init__(self, path, *args, **kwargs):
        super().__init__(path, *args, **kwargs)
        with self.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                verified INTEGER NOT NULL DEFAULT 0 CHECK (verified IN (0, 1))
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS user_sessions (
                digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                csrf TEXT NOT NULL, expires INTEGER NOT NULL
            )""")

    def register(self, email, password):
        email = normalize_email(email)
        encoded = hash_password(password)
        with self.connection() as conn:
            try:
                cursor = conn.execute("INSERT INTO users (email, password_hash) VALUES (?, ?)",
                                      (email, encoded))
            except sqlite3.IntegrityError:
                raise ValueError("Account unavailable") from None
            return cursor.lastrowid

    def authenticate(self, email, password):
        try:
            email = normalize_email(email)
        except ValueError:
            return None
        with self.connection() as conn:
            row = conn.execute("SELECT id, password_hash, verified FROM users WHERE email = ?",
                               (email,)).fetchone()
        valid = verify_password(password, row[1] if row else DUMMY_HASH)
        if row and valid and row[2]:
            return row[0]
        return None

    def login_session(self, email, password):
        try:
            email = normalize_email(email)
        except ValueError:
            return None
        with self.connection() as conn:
            row = conn.execute("SELECT id, password_hash, verified FROM users WHERE email = ?", (email,)).fetchone()
        valid = verify_password(password, row[1] if row else DUMMY_HASH)
        if not row or not valid or not row[2]:
            return None
        return self.create_user_session(row[0], expected_hash=row[1])

    def create_user_session(self, user_id, expected_hash=None):
        token, csrf = new_token(), new_token()
        now = int(self.clock())
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM users WHERE id = ? AND verified = 1", (user_id,)).fetchone():
                raise ValueError("Account unavailable")
            if expected_hash is not None and not conn.execute(
                "SELECT 1 FROM users WHERE id = ? AND password_hash = ?", (user_id, expected_hash)
            ).fetchone():
                return None
            conn.execute("DELETE FROM user_sessions WHERE expires <= ?", (now,))
            conn.execute("INSERT INTO user_sessions VALUES (?, ?, ?, ?)",
                         (token_digest(token), user_id, csrf, now + SESSION_SECONDS))
        return token, csrf

    def user_session(self, token):
        if not isinstance(token, str) or len(token) != 43 or not token.isascii():
            return None
        with self.connection() as conn:
            row = conn.execute("""SELECT s.user_id, s.csrf FROM user_sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.digest = ? AND s.expires > ? AND u.verified = 1""",
                (token_digest(token), int(self.clock()))).fetchone()
        return row

    def revoke_user_session(self, token):
        if isinstance(token, str) and len(token) == 43 and token.isascii():
            with self.connection() as conn:
                conn.execute("DELETE FROM user_sessions WHERE digest = ?", (token_digest(token),))
