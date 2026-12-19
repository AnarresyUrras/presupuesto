import datetime
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class BudgetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p = patch.object(app, "DB", str(Path(temp.name) / "test.db"))
        p.start()
        self.addCleanup(p.stop)
        app.init()

    def save(self, month, mode, amount=None, category="Food"):
        with app.db() as c:
            app.save_budget(c, dict(category=category, month=month, mode=mode, amount=amount))

    def amount(self, month):
        with app.db() as c:
            rows = app.effective_budgets(c, month)
        return rows[0]["amount"] if rows else None

    def test_schedule_and_override(self):
        self.save("2026-12", "monthly", 300)
        self.assertIsNone(self.amount("2026-11"))
        self.assertEqual(self.amount("2027-01"), 300)
        self.save("2027-02", "once", 450, "food")
        self.assertEqual(self.amount("2027-02"), 450)
        self.assertEqual(self.amount("2027-03"), 300)
        self.save("2027-03", "monthly", 350)
        self.assertEqual(self.amount("2026-12"), 300)
        self.assertEqual(self.amount("2027-04"), 350)
        self.save("2027-05", "end")
        self.assertIsNone(self.amount("2027-05"))
        self.assertEqual(self.amount("2027-04"), 350)

    def test_one_off_and_reset(self):
        self.save("2027-01", "once", 100)
        self.assertIsNone(self.amount("2027-02"))
        self.save("2027-01", "reset")
        self.assertIsNone(self.amount("2027-01"))

    def test_skip_and_restore(self):
        self.save("2027-01", "monthly", 100)
        self.save("2027-02", "skip")
        self.assertEqual(self.amount("2027-02"), 0)
        self.assertEqual(self.amount("2027-03"), 100)
        self.save("2027-02", "reset")
        self.assertEqual(self.amount("2027-02"), 100)

    def test_invalid_inputs(self):
        for month, mode, amount in (("2027-13", "once", 1), ("2027-01", "once", -1),
                                    ("2027-01", "monthly", True), ("2027-01", "bad", 10)):
            with self.assertRaises(ValueError):
                self.save(month, mode, amount)
        self.assertIsNone(self.amount("2027-01"))

    def test_legacy_migration_is_idempotent(self):
        with app.db() as c:
            c.execute("DELETE FROM budget_migration")
            c.execute("INSERT INTO budget VALUES('Food', 200)")
        app.init()
        month = datetime.date.today().strftime("%Y-%m")
        self.assertEqual(self.amount(month), 200)
        self.save(month, "monthly", 250)
        app.init()
        self.assertEqual(self.amount(month), 250)
        with app.db() as c:
            self.assertEqual(c.execute("SELECT amount FROM budget").fetchone()[0], 200)
