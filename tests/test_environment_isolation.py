import unittest
from pathlib import Path

import app


class EnvironmentIsolationTests(unittest.TestCase):
    def test_development_port_is_isolated(self):
        self.assertEqual(app.PORT, 8766)

    def test_development_database_is_local(self):
        project = Path(app.__file__).resolve().parent
        database = Path(app.DB).resolve()

        self.assertEqual(
            database,
            project / "presupuesto.db"
        )
