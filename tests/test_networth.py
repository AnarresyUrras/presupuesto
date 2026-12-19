import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app


class NetWorthTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db_patch = patch.object(app, 'DB', str(Path(directory.name) / 'test.db'))
        db_patch.start()
        self.addCleanup(db_patch.stop)
        app.init()

    def tx(self, c, kind, amount, account='', dest='', date='2024-01-01',
           created='2024-01-01T10:00:00'):
        c.execute(
            "INSERT INTO tx(date,kind,amount,account,dest,created) VALUES(?,?,?,?,?,?)",
            (date, kind, amount, account, dest, created))

    def latest(self, c):
        return {name: values[-1] for name, values in app.networth(c)['accounts'].items()}

    def test_empty_database(self):
        with app.db() as c:
            self.assertEqual(self.latest(c), {})
            self.assertEqual(app.networth(c)['unassigned_count'], 0)

    def test_income_and_expense_without_snapshot(self):
        with app.db() as c:
            self.tx(c, 'ingreso', 2500, 'Checking')
            self.tx(c, 'gasto', 50, 'checking')
            self.assertEqual(self.latest(c), {'Checking': 2450})

    def test_transfer_preserves_total(self):
        with app.db() as c:
            self.tx(c, 'ingreso', 2500, 'Checking')
            self.tx(c, 'ahorro', 500, 'Checking', 'Savings')
            self.assertEqual(self.latest(c), {'Checking': 2000, 'Savings': 500})

    def test_snapshot_replaces_prior_movements(self):
        with app.db() as c:
            self.tx(c, 'ingreso', 2500, 'Checking')
            c.execute("INSERT INTO balance(date,account,amount,created) VALUES(?,?,?,?)",
                      ('2024-01-01', 'Checking', 2450, '2024-01-01T12:00:00'))
            self.tx(c, 'gasto', 50, 'Checking', created='2024-01-01T13:00:00')
            self.tx(c, 'ingreso', 100, 'Savings')
            self.assertEqual(self.latest(c), {'Checking': 2400, 'Savings': 100})

    def test_unassigned_records_are_preserved_but_excluded(self):
        with app.db() as c:
            self.tx(c, 'ingreso', 2500, 'Checking')
            self.tx(c, 'gasto', 50)
            self.tx(c, 'ahorro', 100, 'Checking')
            self.assertEqual(self.latest(c), {'Checking': 2500})
            self.assertEqual(app.networth(c)['unassigned_count'], 2)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM tx').fetchone()[0], 3)
            c.execute("UPDATE tx SET account='Checking' WHERE kind='gasto'")
            self.assertEqual(self.latest(c), {'Checking': 2450})

    def test_future_movements_do_not_affect_current_net_worth(self):
        with app.db() as c:
            self.tx(c, 'ingreso', 100, 'Checking', date='9999-01-01')
            self.assertEqual(self.latest(c), {})

    def test_account_validation(self):
        for kind, account, dest in [('gasto', '', ''), ('ingreso', ' ', ''),
                                    ('ahorro', 'A', ''), ('ahorro', 'A', ' a ')]:
            with self.subTest(kind=kind, account=account, dest=dest):
                self.assertFalse(app.assigned(kind, account, dest))
        self.assertTrue(app.assigned('ingreso', 'A', ''))
        self.assertTrue(app.assigned('gasto', 'A', ''))
        self.assertTrue(app.assigned('ahorro', 'A', 'B'))

    def test_unassigned_recurring_rule_does_not_generate(self):
        with app.db() as c:
            c.execute("INSERT INTO rec(kind,category,concept,amount,day,account,dest,start) "
                      "VALUES('gasto','Test','Synthetic',50,1,'','','2024-01')")
            app.generate(c)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM tx').fetchone()[0], 0)

    def test_imported_snapshot_covers_entire_day(self):
        with app.db() as c:
            self.tx(c, 'ingreso', 2500, 'Checking')
            c.execute("INSERT INTO balance(date,account,amount,source) VALUES(?,?,?,'import')",
                      ('2024-01-01', 'Checking', 2450))
            self.tx(c, 'gasto', 50, 'Checking', date='2024-01-02')
            self.assertEqual(self.latest(c), {'Checking': 2400})
