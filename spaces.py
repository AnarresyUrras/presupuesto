"""Financial space metadata; no financial database access."""
from users import UserStore


class SpaceStore(UserStore):
    def __init__(self, path, *args, **kwargs):
        super().__init__(path, *args, **kwargs)
        with self.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS spaces (
                id INTEGER PRIMARY KEY,
                owner_id INTEGER NOT NULL REFERENCES users(id),
                kind TEXT NOT NULL CHECK (kind IN ('personal', 'shared')),
                name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 100)
            )""")
            conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_personal_space
                ON spaces(owner_id) WHERE kind = 'personal'""")

    @staticmethod
    def _require_verified(conn, user_id):
        if not conn.execute("SELECT 1 FROM users WHERE id = ? AND verified = 1",
                            (user_id,)).fetchone():
            raise ValueError("Account unavailable")

    def personal_space(self, user_id):
        """Provision exactly one personal space on first authenticated use."""
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._require_verified(conn, user_id)
            conn.execute("""INSERT INTO spaces(owner_id, kind, name)
                SELECT ?, 'personal', 'Personal'
                WHERE NOT EXISTS (SELECT 1 FROM spaces WHERE owner_id = ? AND kind = 'personal')""",
                (user_id, user_id))
            return conn.execute("SELECT id FROM spaces WHERE owner_id = ? AND kind = 'personal'",
                                (user_id,)).fetchone()[0]

    def create_shared_space(self, user_id, name):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
            raise ValueError("Invalid space name")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._require_verified(conn, user_id)
            return conn.execute("INSERT INTO spaces(owner_id, kind, name) VALUES (?, 'shared', ?)",
                                (user_id, name.strip())).lastrowid

    def list_spaces(self, user_id):
        self.personal_space(user_id)
        with self.connection() as conn:
            self._require_verified(conn, user_id)
            return [{"id": row[0], "kind": row[1], "name": row[2]}
                    for row in conn.execute(
                        "SELECT id, kind, name FROM spaces WHERE owner_id = ? ORDER BY kind, id",
                        (user_id,))]
