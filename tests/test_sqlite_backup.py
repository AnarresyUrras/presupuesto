import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing

from sqlite_backup import backup, restore, verify, fingerprint, main


class SQLiteBackupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.live = self.root / "live"
        self.live.mkdir(mode=0o700)
        self.cloud = self.live / "cloud.sqlite"
        self.auth = self.live / "cloud.sqlite.auth.sqlite"
        self.spaces = self.live / "cloud.sqlite.spaces"
        self.spaces.mkdir(mode=0o700)
        self.space = self.spaces / "space-1.sqlite"
        self.second = self.spaces / "space-2.sqlite"
        self.bundle = self.root / "backup"
        self.restored = self.root / "restored"
        self.make_db(self.auth, "account fixture")
        self.make_db(self.space, "movement fixture")
        self.make_db(self.second, "second space fixture")

    def make_db(self, path, value):
        with closing(sqlite3.connect(path)) as c, c:
            c.execute("CREATE TABLE fixture(value TEXT)")
            c.execute("INSERT INTO fixture VALUES (?)", (value,))

    def values(self, path):
        with closing(sqlite3.connect(path)) as c:
            return c.execute("SELECT value FROM fixture ORDER BY rowid").fetchall()

    def create_backup(self):
        return backup(self.cloud, self.bundle, offline_confirmed=True)

    def test_round_trip_preserves_all_databases_and_source(self):
        originals = {p: fingerprint(p) for p in (self.auth, self.space, self.second)}
        self.assertEqual(self.create_backup(), 3)
        self.assertEqual(len(verify(self.bundle)["files"]), 3)
        result = restore(self.bundle, self.restored, offline_confirmed=True)
        self.assertEqual(result, self.restored / self.cloud.name)
        for original, digest in originals.items():
            copy = self.restored / original.relative_to(self.live)
            self.assertEqual(self.values(original), self.values(copy))
            self.assertEqual(fingerprint(original), digest)

    def test_real_application_schema_and_space_isolation_after_restore(self):
        import app
        from invitations import InvitationStore
        from space_database import provision_space_database

        source = self.root / "app"
        source.mkdir(mode=0o700)
        cloud = source / "app.sqlite"
        store = InvitationStore(source / "app.sqlite.auth.sqlite")
        users = [store.register(email, "synthetic-password")
                 for email in ("alice@example.test", "bob@example.test")]
        with store.connection() as conn:
            conn.execute("UPDATE users SET verified=1")
        sessions = [store.create_user_session(user)[0] for user in users]
        spaces = [store.personal_space(user) for user in users]
        for space, value in zip(spaces, (100, 200)):
            path = provision_space_database(cloud, space)
            with app.financial_database(path), app.db() as conn:
                conn.execute("INSERT INTO tx(date,kind,category,concept,amount,account) "
                             "VALUES(?,?,?,?,?,?)",
                             ("2025-01-01", "ingreso", "Test", "Synthetic", value, "Cash"))
        backup(cloud, self.bundle, offline_confirmed=True)
        recovered = restore(self.bundle, self.restored, offline_confirmed=True)
        recovered_store = InvitationStore(recovered.with_name(recovered.name + ".auth.sqlite"))
        for token, space, amount in zip(sessions, spaces, (100, 200)):
            with recovered_store.authorized_financial_space(token, space):
                with app.financial_database(provision_space_database(recovered, space)), app.db() as conn:
                    self.assertEqual(conn.execute("SELECT SUM(amount) FROM tx").fetchone()[0], amount)
        with self.assertRaises(ValueError):
            with recovered_store.authorized_financial_space(sessions[0], spaces[1]):
                self.fail("Cross-space access was granted")

    def test_existing_base_database_is_included(self):
        self.make_db(self.cloud, "optional base fixture")
        self.assertEqual(self.create_backup(), 4)
        result = restore(self.bundle, self.restored, offline_confirmed=True)
        self.assertEqual(self.values(result), [("optional base fixture",)])

    def test_backup_captures_committed_wal_not_uncommitted_rows(self):
        with closing(sqlite3.connect(self.space)) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("INSERT INTO fixture VALUES ('committed wal')")
            conn.commit()
            conn.execute("INSERT INTO fixture VALUES ('uncommitted')")
            self.assertEqual(self.create_backup(), 3)
            conn.rollback()
        result = restore(self.bundle, self.restored, offline_confirmed=True)
        self.assertEqual(self.values(result.with_name(result.name + ".spaces") / self.space.name),
                         [("movement fixture",), ("committed wal",)])

    def test_no_overwriting_backup_or_restore(self):
        self.bundle.mkdir()
        (self.bundle / "sentinel").write_text("keep")
        with self.assertRaises(FileExistsError):
            self.create_backup()
        self.assertEqual((self.bundle / "sentinel").read_text(), "keep")
        another = self.root / "another"
        backup(self.cloud, another, offline_confirmed=True)
        self.restored.mkdir()
        (self.restored / "sentinel").write_text("keep")
        with self.assertRaises(FileExistsError):
            restore(another, self.restored, offline_confirmed=True)
        self.assertEqual((self.restored / "sentinel").read_text(), "keep")

    def test_requires_offline_confirmation(self):
        with self.assertRaises(ValueError):
            backup(self.cloud, self.bundle)
        self.assertFalse(self.bundle.exists())
        self.create_backup()
        with self.assertRaises(ValueError):
            restore(self.bundle, self.restored)
        self.assertFalse(self.restored.exists())

    def test_corruption_detected_before_restore(self):
        self.create_backup()
        file = self.bundle / self.auth.name
        with file.open("ab") as stream:
            stream.write(b"corruption")
        with self.assertRaises(ValueError):
            verify(self.bundle)
        with self.assertRaises(ValueError):
            restore(self.bundle, self.restored, offline_confirmed=True)
        self.assertFalse(self.restored.exists())

    def test_invalid_source_leaves_no_partial_backup(self):
        self.space.write_bytes(b"not sqlite")
        with self.assertRaises(sqlite3.Error):
            self.create_backup()
        self.assertFalse(self.bundle.exists())
        self.assertEqual(self.space.read_bytes(), b"not sqlite")

    def test_missing_auth_and_unexpected_space_file_are_rejected(self):
        self.auth.unlink()
        with self.assertRaises(ValueError):
            self.create_backup()
        self.make_db(self.auth, "account fixture")
        (self.spaces / "unknown.sqlite").write_bytes(b"unknown")
        with self.assertRaises(ValueError):
            self.create_backup()
        self.assertFalse(self.bundle.exists())

    def test_path_traversal_and_extra_files_are_rejected(self):
        self.create_backup()
        p = self.bundle / "manifest.json"
        original = p.read_text()
        manifest = json.loads(original)
        manifest["files"][0]["path"] = "../outside.sqlite"
        p.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            verify(self.bundle)
        p.write_text(original)
        (self.bundle / "extra").write_text("unexpected")
        with self.assertRaises(ValueError):
            verify(self.bundle)

    def test_restore_cannot_modify_backup_directory(self):
        self.create_backup()
        with self.assertRaises(ValueError):
            restore(self.bundle, self.bundle / "nested", offline_confirmed=True)
        verify(self.bundle)

    def test_cli_returns_failure_without_confirmation(self):
        self.assertEqual(main(["backup", str(self.cloud), str(self.bundle)]), 1)
        self.assertFalse(self.bundle.exists())


if __name__ == "__main__":
    unittest.main()
