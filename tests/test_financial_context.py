"""Verify database binding is isolated and restored after failures."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

import app


class FinancialContextTests(unittest.TestCase):
    def test_nested_context_restores_default_after_failure(self):
        with TemporaryDirectory() as directory:
            default = Path(directory) / "default.sqlite"
            outer = Path(directory) / "outer.sqlite"
            inner = Path(directory) / "inner.sqlite"

            def current():
                with app.db() as conn:
                    return Path(conn.execute("PRAGMA database_list").fetchone()[2])

            with patch.object(app, "DB", default):
                self.assertEqual(current(), default)
                with app.financial_database(outer):
                    self.assertEqual(current(), outer)
                    with self.assertRaises(RuntimeError):
                        with app.financial_database(inner):
                            self.assertEqual(current(), inner)
                            raise RuntimeError("Synthetic failure")
                    self.assertEqual(current(), outer)
                self.assertEqual(current(), default)

    def test_concurrent_contexts_do_not_share_records(self):
        with TemporaryDirectory() as directory:
            barrier = Barrier(2, timeout=10)
            paths = [Path(directory) / f"space-{i}.sqlite" for i in range(2)]

            def worker(index):
                with app.financial_database(paths[index]):
                    with app.db() as conn:
                        conn.execute("CREATE TABLE sample(value INTEGER)")
                        conn.execute("INSERT INTO sample VALUES (?)", (index,))
                    barrier.wait()
                    with app.db() as conn:
                        return [row[0] for row in conn.execute("SELECT value FROM sample")]

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(list(pool.map(worker, range(2))), [[0], [1]])
