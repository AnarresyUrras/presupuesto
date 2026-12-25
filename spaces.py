"""Financial space metadata; no financial database access."""
from contextlib import contextmanager
from users import UserStore
from auth import token_digest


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

            conn.execute("""CREATE TABLE IF NOT EXISTS active_spaces (
                session_digest TEXT PRIMARY KEY REFERENCES user_sessions(digest) ON DELETE CASCADE,
                space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE
            )""")

            conn.execute("""CREATE TABLE IF NOT EXISTS space_members (
                space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                PRIMARY KEY (space_id, user_id)
            )""")
            conn.execute("CREATE INDEX IF NOT EXISTS space_members_user ON space_members(user_id)")
            conn.execute("""CREATE TRIGGER IF NOT EXISTS shared_members_only
                BEFORE INSERT ON space_members
                WHEN NOT EXISTS (SELECT 1 FROM spaces WHERE id = NEW.space_id
                    AND kind = 'shared' AND owner_id <> NEW.user_id)
                BEGIN SELECT RAISE(ABORT, 'Invalid membership'); END""")

    @staticmethod
    def _space_role(conn, user_id, space_id):
        row = conn.execute("""SELECT CASE WHEN p.owner_id = ? THEN 'owner'
                WHEN p.kind = 'shared' AND EXISTS (
                    SELECT 1 FROM space_members m WHERE m.space_id = p.id AND m.user_id = ?
                ) THEN 'member' END
                FROM spaces p WHERE p.id = ?""", (user_id, user_id, space_id)).fetchone()
        return row[0] if row else None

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
                        """SELECT p.id, p.kind, p.name FROM spaces p
                        WHERE p.owner_id = ? OR (p.kind = 'shared' AND EXISTS (
                            SELECT 1 FROM space_members m WHERE m.space_id = p.id AND m.user_id = ?
                        )) ORDER BY p.kind, p.id""", (user_id, user_id))]

    def _session_owner(self, conn, token):
        if not isinstance(token, str) or len(token) != 43 or not token.isascii():
            raise ValueError("Session unavailable")
        row = conn.execute("""SELECT s.user_id FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.digest = ? AND s.expires > ? AND u.verified = 1""",
            (token_digest(token), int(self.clock()))).fetchone()
        if row is None:
            raise ValueError("Session unavailable")
        return row[0]

    def select_space(self, token, space_id):
        if type(space_id) is not int or not 0 < space_id <= 9223372036854775807:
            raise ValueError("Space unavailable")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user_id = self._session_owner(conn, token)
            if self._space_role(conn, user_id, space_id) is None:
                raise ValueError("Space unavailable")
            conn.execute("""INSERT INTO active_spaces(session_digest, space_id) VALUES (?, ?)
                ON CONFLICT(session_digest) DO UPDATE SET space_id = excluded.space_id""",
                (token_digest(token), space_id))

    def active_space(self, token):
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user_id = self._session_owner(conn, token)
            row = conn.execute("""SELECT p.id FROM active_spaces a
                JOIN spaces p ON p.id = a.space_id
                WHERE a.session_digest = ?""",
                (token_digest(token),)).fetchone()
            if row and self._space_role(conn, user_id, row[0]) is not None:
                return row[0]
            conn.execute("""INSERT INTO spaces(owner_id, kind, name)
                SELECT ?, 'personal', 'Personal'
                WHERE NOT EXISTS (SELECT 1 FROM spaces WHERE owner_id = ? AND kind = 'personal')""",
                (user_id, user_id))
            return conn.execute("SELECT id FROM spaces WHERE owner_id = ? AND kind = 'personal'",
                                (user_id,)).fetchone()[0]

    def create_shared_space_for_session(self, token, name):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
            raise ValueError("Invalid space name")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user_id = self._session_owner(conn, token)
            return conn.execute("INSERT INTO spaces(owner_id, kind, name) VALUES (?, 'shared', ?)",
                                (user_id, name.strip())).lastrowid

    def session_spaces(self, token):
        """Return a consistent authorized snapshot, including the personal default."""
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user_id = self._session_owner(conn, token)
            conn.execute("""INSERT INTO spaces(owner_id, kind, name)
                SELECT ?, 'personal', 'Personal'
                WHERE NOT EXISTS (SELECT 1 FROM spaces WHERE owner_id = ? AND kind = 'personal')""",
                (user_id, user_id))
            rows = [{"id": row[0], "kind": row[1], "name": row[2]}
                    for row in conn.execute(
                        """SELECT p.id, p.kind, p.name FROM spaces p
                        WHERE p.owner_id = ? OR (p.kind = 'shared' AND EXISTS (
                            SELECT 1 FROM space_members m WHERE m.space_id = p.id AND m.user_id = ?
                        )) ORDER BY p.kind, p.id""", (user_id, user_id))]
            selected = conn.execute("SELECT space_id FROM active_spaces WHERE session_digest = ?",
                                    (token_digest(token),)).fetchone()
            active = next(row["id"] for row in rows if row["kind"] == "personal")
            if selected and any(row["id"] == selected[0] for row in rows):
                active = selected[0]
            return {"spaces": rows, "active_space_id": active}

    @contextmanager
    def authorized_financial_space(self, token, space_id, *, require_shared=False):
        """Serialize financial access with membership and session revocation."""
        if type(space_id) is not int or not 0 < space_id <= 9223372036854775807:
            raise ValueError("Space unavailable")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user_id = self._session_owner(conn, token)
            role = self._space_role(conn, user_id, space_id)
            if role is None:
                raise ValueError("Space unavailable")
            if require_shared and not conn.execute("SELECT 1 FROM spaces WHERE id=? AND kind='shared'", (space_id,)).fetchone():
                raise ValueError("Shared space required")
            yield role
