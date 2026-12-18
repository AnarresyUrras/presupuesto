import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class DatabaseLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        self.path = Path(self.directory.name) / "test.db"
        self.patcher = patch.object(app, "DB", str(self.path))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

        with app.db() as connection:
            connection.execute(
                "CREATE TABLE example (value TEXT)"
            )

    def test_connection_is_closed(self):
        with app.db() as connection:
            connection.execute("SELECT 1")

        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")

    def test_successful_transaction_is_committed(self):
        with app.db() as connection:
            connection.execute(
                "INSERT INTO example VALUES (?)", ("test",)
            )

        with app.db() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM example"
            ).fetchone()[0]

        self.assertEqual(count, 1)

    def test_failed_transaction_is_rolled_back(self):
        with self.assertRaises(RuntimeError):
            with app.db() as connection:
                connection.execute(
                    "INSERT INTO example VALUES (?)", ("test",)
                )
                raise RuntimeError("Simulated failure")

        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")

        with app.db() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM example"
            ).fetchone()[0]

        self.assertEqual(count, 0)
