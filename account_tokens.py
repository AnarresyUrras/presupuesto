"""Account verification and recovery tokens."""
from auth import new_token, token_digest, hash_password
from users import UserStore

LIFETIMES = {"verify": 86400, "reset": 1800}


class AccountTokenStore(UserStore):
    def __init__(self, path, *args, **kwargs):
        super().__init__(path, *args, **kwargs)
        with self.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS account_tokens (
                digest TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                purpose TEXT NOT NULL CHECK (purpose IN ('verify', 'reset')),
                expires INTEGER NOT NULL,
                UNIQUE (user_id, purpose)
            )""")

    def issue(self, user_id, purpose):
        if purpose not in LIFETIMES:
            raise ValueError("Invalid purpose")
        token = new_token()
        now = int(self.clock())
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT verified FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None or bool(row[0]) != (purpose == "reset"):
                raise ValueError("Account unavailable")
            conn.execute("DELETE FROM account_tokens WHERE expires <= ? OR (user_id = ? AND purpose = ?)",
                         (now, user_id, purpose))
            conn.execute("INSERT INTO account_tokens VALUES (?, ?, ?, ?)",
                         (token_digest(token), user_id, purpose, now + LIFETIMES[purpose]))
        return token

    def consume(self, token, purpose, password=None):
        if purpose not in LIFETIMES or not isinstance(token, str) or len(token) != 43 or not token.isascii():
            return False
        encoded = hash_password(password)
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""SELECT t.user_id FROM account_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE t.digest = ? AND t.purpose = ? AND t.expires > ?
                AND u.verified = ?""",
                (token_digest(token), purpose, int(self.clock()), int(purpose == "reset"))).fetchone()
            if row is None:
                return False
            user_id = row[0]
            if purpose == "verify":
                conn.execute("UPDATE users SET verified = 1, password_hash = ? WHERE id = ?", (encoded, user_id))
            else:
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (encoded, user_id))
                conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM account_tokens WHERE user_id = ? AND purpose = ?", (user_id, purpose))
            return True

    def reserve_account_attempt(self, operation, address, email=None):
        """Apply independent client and account limits in one transaction."""
        now = int(self.clock())
        keys = [(operation + ":ip:" + str(address), 30)]
        if email is not None:
            keys.append((operation + ":email:" + email, 5))
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""CREATE TABLE IF NOT EXISTS account_attempts (
                scope TEXT NOT NULL, attempted INTEGER NOT NULL
            )""")
            conn.execute("CREATE INDEX IF NOT EXISTS account_attempts_scope ON account_attempts(scope, attempted)")
            conn.execute("DELETE FROM account_attempts WHERE attempted <= ?", (now - 300,))
            for scope, limit in keys:
                if conn.execute("SELECT COUNT(*) FROM account_attempts WHERE scope = ?", (scope,)).fetchone()[0] >= limit:
                    return False
            conn.executemany("INSERT INTO account_attempts VALUES (?, ?)", [(scope, now) for scope, _ in keys])
        return True
