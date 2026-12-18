import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app


class BaselineTests(unittest.TestCase):
    def test_fresh_database_has_no_personal_records(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(app, 'DB', str(Path(directory) / 'test.db')):
                app.init()
                app.init()
                with app.db() as connection:
                    for table in ('tx', 'rec', 'acct', 'balance', 'budget', 'rule', 'goal'):
                        self.assertEqual(connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0)
                    app.generate(connection)
                    self.assertEqual(connection.execute('SELECT COUNT(*) FROM tx').fetchone()[0], 0)
