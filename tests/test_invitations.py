import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from invitations import InvitationStore, INVITATION_SECONDS


class InvitationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.now = 100000
        self.store = InvitationStore(Path(directory.name) / "auth.sqlite", clock=lambda: self.now)
        self.alice, self.bob, self.eve = [
            self.store.register(email, "synthetic-password")
            for email in ("alice@example.test", "bob@example.test", "eve@example.test")
        ]
        with self.store.connection() as conn:
            conn.execute("UPDATE users SET verified = 1")
        self.a, self.b, self.e = [
            self.store.create_user_session(user)[0]
            for user in (self.alice, self.bob, self.eve)
        ]
        self.shared = self.store.create_shared_space_for_session(self.a, "Household")

    def invite(self):
        return self.store.issue_invitation(self.a, self.shared, "bob@example.test")

    def test_email_binding_and_single_use(self):
        token = self.invite()
        with self.assertRaises(ValueError):
            self.store.accept_invitation(self.e, token)
        self.assertEqual(self.store.accept_invitation(self.b, token), self.shared)
        with self.assertRaises(ValueError):
            self.store.accept_invitation(self.b, token)
        self.store.select_space(self.b, self.shared)
        self.assertEqual(self.store.active_space(self.b), self.shared)
        self.assertEqual(self.store.membership_details(self.b, self.shared), {"role": "member"})
        details = self.store.membership_details(self.a, self.shared)
        self.assertEqual(details["members"], [{"id": self.bob, "email": "bob@example.test"}])
        self.assertEqual(details["invitations"], [])
        self.assertNotIn(self.store.personal_space(self.alice),
                         [s["id"] for s in self.store.list_spaces(self.bob)])

    def test_owner_only_and_personal_space(self):
        personal = self.store.personal_space(self.alice)
        for session, space in ((self.e, self.shared), (self.a, personal)):
            with self.assertRaises(ValueError):
                self.store.issue_invitation(session, space, "bob@example.test")
        with self.assertRaises(ValueError):
            self.store.membership_details(self.e, self.shared)
        self.store.accept_invitation(self.b, self.invite())
        with self.assertRaises(ValueError):
            self.store.issue_invitation(self.b, self.shared, "eve@example.test")
        with self.assertRaises(ValueError):
            self.store.remove_member(self.b, self.shared, self.bob)
        with self.assertRaises(ValueError):
            self.store.revoke_invitation(self.b, self.shared, "eve@example.test")
        with self.assertRaises(ValueError):
            self.store.leave_space(self.a, self.shared)

    def test_reissue_revoke_and_expiry(self):
        first = self.invite()
        second = self.invite()
        with self.assertRaises(ValueError):
            self.store.accept_invitation(self.b, first)
        self.store.revoke_invitation(self.a, self.shared, "bob@example.test")
        with self.assertRaises(ValueError):
            self.store.accept_invitation(self.b, second)
        third = self.invite()
        self.now += INVITATION_SECONDS
        fresh = self.store.create_user_session(self.bob)[0]
        with self.assertRaises(ValueError):
            self.store.accept_invitation(fresh, third)

    def test_concurrent_acceptance(self):
        token = self.invite()

        def accept(_):
            try:
                return self.store.accept_invitation(self.b, token)
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(accept, range(4)))
        self.assertEqual(results.count(self.shared), 1)
        self.assertEqual(results.count(None), 3)

    def test_remove_and_leave_clear_all_selections(self):
        personal = self.store.personal_space(self.bob)
        other = self.store.create_user_session(self.bob)[0]
        self.store.accept_invitation(self.b, self.invite())
        for session in (self.b, other):
            self.store.select_space(session, self.shared)
        self.store.remove_member(self.a, self.shared, self.bob)
        for session in (self.b, other):
            self.assertEqual(self.store.session_spaces(session)["active_space_id"], personal)
            with self.assertRaises(ValueError):
                self.store.select_space(session, self.shared)
        self.store.accept_invitation(self.b, self.invite())
        self.store.select_space(other, self.shared)
        self.store.leave_space(self.b, self.shared)
        self.assertEqual(self.store.active_space(other), personal)

    def test_pending_account_cannot_accept(self):
        token = self.invite()
        with self.store.connection() as conn:
            conn.execute("UPDATE users SET verified = 0 WHERE id = ?", (self.bob,))
        with self.assertRaises(ValueError):
            self.store.accept_invitation(self.b, token)
