"""User identity storage for multi-user authentication."""
import re
import sqlite3
from auth import hash_password, verify_password
from auth_store import AuthStore


def normalize_email(email):
    if not isinstance(email, str):
        raise ValueError("Invalid email")
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Invalid email")
    return email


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
        if row and verify_password(password, row[1]) and row[2]:
            return row[0]
        return None
