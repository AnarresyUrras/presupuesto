"""Single-use invitations for verified accounts in shared spaces."""
from auth import new_token, token_digest
from spaces import SpaceStore
from users import normalize_email

INVITATION_SECONDS = 7 * 86400


class InvitationRateLimit(Exception):
    pass


class InvitationStore(SpaceStore):
    def __init__(self, path, *args, **kwargs):
        super().__init__(path, *args, **kwargs)
        with self.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS space_invitations (
                digest TEXT PRIMARY KEY,
                space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                email TEXT NOT NULL,
                expires INTEGER NOT NULL,
                UNIQUE (space_id, email)
            )""")

    @staticmethod
    def _require_shared_owner(conn, user_id, space_id):
        if type(space_id) is not int or not 0 < space_id <= 9223372036854775807:
            raise ValueError("Space unavailable")
        row = conn.execute("""SELECT name FROM spaces
            WHERE id = ? AND owner_id = ? AND kind = 'shared'""",
            (space_id, user_id)).fetchone()
        if row is None:
            raise ValueError("Space unavailable")
        return row[0]

    def issue_invitation(self, session_token, space_id, email, *, address=None):
        email = normalize_email(email)
        token = new_token()
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            owner = self._session_owner(conn, session_token)
            self._require_shared_owner(conn, owner, space_id)
            if conn.execute("""SELECT 1 FROM users u WHERE u.email = ?
                AND (u.id = ? OR EXISTS (SELECT 1 FROM space_members m
                    WHERE m.space_id = ? AND m.user_id = u.id))""",
                (email, owner, space_id)).fetchone():
                raise ValueError("Invitation unavailable")
            now = int(self.clock())
            if address is not None:
                # Reserve quota only after authorization, in the same transaction.
                conn.execute("""CREATE TABLE IF NOT EXISTS account_attempts (
                    scope TEXT NOT NULL, attempted INTEGER NOT NULL
                )""")
                conn.execute("CREATE INDEX IF NOT EXISTS account_attempts_scope ON account_attempts(scope, attempted)")
                conn.execute("DELETE FROM account_attempts WHERE attempted <= ?", (now - 300,))
                keys = [("invite:ip:" + str(address), 30),
                        ("invite:owner:" + str(owner), 30),
                        ("invite:recipient:" + str(owner) + ":" + email, 5)]
                for scope, limit in keys:
                    if conn.execute("SELECT COUNT(*) FROM account_attempts WHERE scope = ?", (scope,)).fetchone()[0] >= limit:
                        raise InvitationRateLimit()
                conn.executemany("INSERT INTO account_attempts VALUES (?, ?)",
                                 [(scope, now) for scope, _ in keys])
            conn.execute("DELETE FROM space_invitations WHERE expires <= ?", (now,))
            conn.execute("""INSERT INTO space_invitations(digest, space_id, email, expires)
                VALUES (?, ?, ?, ?) ON CONFLICT(space_id, email)
                DO UPDATE SET digest = excluded.digest, expires = excluded.expires""",
                (token_digest(token), space_id, email, now + INVITATION_SECONDS))
        return token

    def accept_invitation(self, session_token, invitation_token):
        if not isinstance(invitation_token, str) or len(invitation_token) != 43 or not invitation_token.isascii():
            raise ValueError("Invitation unavailable")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user_id = self._session_owner(conn, session_token)
            row = conn.execute("""SELECT i.space_id FROM space_invitations i
                JOIN users u ON u.email = i.email
                JOIN spaces p ON p.id = i.space_id
                WHERE i.digest = ? AND i.expires > ? AND u.id = ?
                AND p.kind = 'shared' AND p.owner_id <> u.id""",
                (token_digest(invitation_token), int(self.clock()), user_id)).fetchone()
            if row is None:
                raise ValueError("Invitation unavailable")
            conn.execute("INSERT INTO space_members(space_id, user_id) VALUES (?, ?)",
                         (row[0], user_id))
            conn.execute("DELETE FROM space_invitations WHERE digest = ?", (token_digest(invitation_token),))
            return row[0]

    def revoke_invitation(self, session_token, space_id, email):
        email = normalize_email(email)
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            owner = self._session_owner(conn, session_token)
            self._require_shared_owner(conn, owner, space_id)
            conn.execute("DELETE FROM space_invitations WHERE space_id = ? AND email = ?",
                         (space_id, email))

    @staticmethod
    def _remove_membership(conn, space_id, user_id):
        removed = conn.execute("DELETE FROM space_members WHERE space_id = ? AND user_id = ?",
                               (space_id, user_id)).rowcount
        if not removed:
            raise ValueError("Membership unavailable")
        conn.execute("""DELETE FROM active_spaces WHERE space_id = ?
            AND session_digest IN (SELECT digest FROM user_sessions WHERE user_id = ?)""",
            (space_id, user_id))
        conn.execute("""DELETE FROM space_invitations WHERE space_id = ?
            AND email = (SELECT email FROM users WHERE id = ?)""", (space_id, user_id))

    def remove_member(self, session_token, space_id, member_id):
        if type(member_id) is not int or not 0 < member_id <= 9223372036854775807:
            raise ValueError("Membership unavailable")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            owner = self._session_owner(conn, session_token)
            self._require_shared_owner(conn, owner, space_id)
            self._remove_membership(conn, space_id, member_id)

    def leave_space(self, session_token, space_id):
        if type(space_id) is not int or not 0 < space_id <= 9223372036854775807:
            raise ValueError("Space unavailable")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user_id = self._session_owner(conn, session_token)
            if self._space_role(conn, user_id, space_id) != "member":
                raise ValueError("Membership unavailable")
            self._remove_membership(conn, space_id, user_id)

    def membership_details(self, session_token, space_id):
        if type(space_id) is not int or not 0 < space_id <= 9223372036854775807:
            raise ValueError("Space unavailable")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user_id = self._session_owner(conn, session_token)
            role = self._space_role(conn, user_id, space_id)
            if role is None:
                raise ValueError("Space unavailable")
            result = {"role": role}
            if role == "owner":
                result["members"] = [
                    {"id": row[0], "email": row[1]}
                    for row in conn.execute("""SELECT u.id, u.email FROM space_members m
                        JOIN users u ON u.id = m.user_id WHERE m.space_id = ?
                        ORDER BY u.id""", (space_id,))
                ]
                result["invitations"] = [
                    {"email": row[0], "expires": row[1]}
                    for row in conn.execute("""SELECT email, expires FROM space_invitations
                        WHERE space_id = ? AND expires > ? ORDER BY email""",
                        (space_id, int(self.clock())))
                ]
            return result
