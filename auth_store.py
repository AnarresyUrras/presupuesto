"""SQLite-backed authentication state, separate from financial records."""
import sqlite3
import time
from contextlib import contextmanager
from auth import SESSION_SECONDS, new_token, token_digest

WINDOW_SECONDS = 300
MAX_ATTEMPTS = 5


class AuthStore:
    def __init__(self, path, clock=time.time):
        self.path = path
        self.clock = clock
        with self.connection() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires INTEGER NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS login_attempts (attempted INTEGER NOT NULL)")

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            conn.execute('PRAGMA foreign_keys = ON')
            with conn:
                yield conn
        finally:
            conn.close()

    def reserve_login_attempt(self):
        """Atomically reserve an attempt before expensive password verification."""
        now = int(self.clock())
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM login_attempts WHERE attempted <= ?", (now - WINDOW_SECONDS,))
            count = conn.execute("SELECT COUNT(*) FROM login_attempts").fetchone()[0]
            if count >= MAX_ATTEMPTS:
                return False
            conn.execute("INSERT INTO login_attempts VALUES (?)", (now,))
            return True

    def create_session(self):
        token, csrf = new_token(), new_token()
        now = int(self.clock())
        with self.connection() as conn:
            conn.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
            conn.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                         (token_digest(token), csrf, now + SESSION_SECONDS))
        return token, csrf

    def session(self, token):
        if not isinstance(token, str) or len(token) != 43 or not token.isascii():
            return None
        with self.connection() as conn:
            row = conn.execute("SELECT csrf FROM sessions WHERE digest = ? AND expires > ?",
                               (token_digest(token), int(self.clock()))).fetchone()
        return row[0] if row else None

    def revoke(self, token):
        if isinstance(token, str) and len(token) == 43 and token.isascii():
            with self.connection() as conn:
                conn.execute("DELETE FROM sessions WHERE digest = ?", (token_digest(token),))
