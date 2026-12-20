"""Synthetic space database provisioning tests."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sqlite3
import unittest
from unittest.mock import patch

from space_database import provision_space_database, space_database_path


class SpaceDatabaseTests(unittest.TestCase):
    def test_provision_isolated_and_idempotent(self):
        with TemporaryDirectory() as directory:
            cloud = Path(directory) / "cloud.sqlite"
            first = provision_space_database(cloud, 1)
            second = provision_space_database(cloud, 2)
            self.assertNotEqual(first, second)
            for path in (first, second):
                conn = sqlite3.connect(path)
                try:
                    self.assertIsNotNone(conn.execute(
                        "SELECT name FROM sqlite_master WHERE name='tx'").fetchone())
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM tx").fetchone()[0], 0)
                finally:
                    conn.close()
            conn = sqlite3.connect(first)
            try:
                with conn:
                    conn.execute("INSERT INTO tx(date,kind,amount) VALUES ('2026-01-01','income',100)")
            finally:
                conn.close()
            self.assertEqual(provision_space_database(cloud, 1), first)
            for path, expected in ((first, 1), (second, 0)):
                conn = sqlite3.connect(path)
                try:
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM tx").fetchone()[0], expected)
                finally:
                    conn.close()
            self.assertFalse(cloud.exists())

    def test_invalid_ids_and_directory_at_database_path(self):
        with TemporaryDirectory() as directory:
            cloud = Path(directory) / "cloud.sqlite"
            for value in (True, None, "../other", 0, -1, 2**63):
                with self.assertRaises(ValueError):
                    space_database_path(cloud, value)
            path = space_database_path(cloud, 1)
            path.mkdir()
            with self.assertRaises(ValueError):
                provision_space_database(cloud, 1)

    def test_failed_initialization_does_not_publish_database(self):
        with TemporaryDirectory() as directory:
            cloud = Path(directory) / "cloud.sqlite"
            path = space_database_path(cloud, 1)
            with patch("space_database.init", side_effect=RuntimeError("Synthetic failure")):
                with self.assertRaises(RuntimeError):
                    provision_space_database(cloud, 1)
            self.assertFalse(path.exists())
            self.assertEqual(list(path.parent.iterdir()), [])
            self.assertTrue(provision_space_database(cloud, 1).is_file())

    @unittest.skipUnless(os.name == "posix", "POSIX permissions required")
    def test_rejects_non_private_space_directory(self):
        with TemporaryDirectory() as directory:
            cloud = Path(directory) / "cloud.sqlite"
            root = cloud.with_name(cloud.name + ".spaces")
            root.mkdir()
            root.chmod(0o755)
            with self.assertRaises(ValueError):
                provision_space_database(cloud, 1)
            self.assertEqual(list(root.iterdir()), [])
            root.chmod(0o700)
            self.assertTrue(provision_space_database(cloud, 1).is_file())
