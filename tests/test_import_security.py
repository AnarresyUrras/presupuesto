import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

import app


class ImportRequest(app.RequestHandlers):
    path = "/api/import"

    def __init__(self, data):
        self.payload = {"data": data}

    def body(self):
        return self.payload

    def out(self, data, ct="application/json", status=200):
        self.result = (status, data)


class ImportSecurityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        context = app.financial_database(str(Path(temp.name) / "test.db"))
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        app.init()
        with app.db() as c:
            c.execute("INSERT INTO tx(date,kind,category,concept,amount,source) VALUES(?,?,?,?,?,?)",
                      ("2025-01-01", "ingreso", "Salary", "Old import", 300, "resumen:2025"))
            c.execute("INSERT INTO tx(date,kind,category,concept,amount) VALUES(?,?,?,?,?)",
                      ("2025-01-02", "gasto", "Food", "Manual", 20))
            c.execute("INSERT INTO balance(date,account,amount,source) VALUES(?,?,?,?)",
                      ("2025-01-01", "Test account", 500, "import"))

    def snapshot(self):
        with app.db() as c:
            return tuple(tuple(tuple(r) for r in c.execute(f"SELECT * FROM {table} ORDER BY id"))
                         for table in ("tx", "balance"))

    def workbook(self, amount=100, empty_year=False, wide=False):
        wb = Workbook()
        ws = wb.active
        ws.title = "2025"
        ws.append(["INCOME"])
        ws.append(["Salary", amount])
        if empty_year:
            wb.create_sheet("2026").append(["INCOME"])
        if wide:
            ws.cell(3, 257, "unexpected")
        buf = io.BytesIO()
        wb.save(buf)
        wb.close()
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def request(self, data):
        handler = ImportRequest(data)
        handler.do_POST()
        return handler.result

    def assert_rejected_without_writes(self, data):
        before = self.snapshot()
        status, response = self.request(data)
        self.assertEqual(status, 400)
        self.assertIn("error", response)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_base64(self):
        self.assert_rejected_without_writes("!!!")

    def test_compressed_size_limit(self):
        data = self.workbook()
        with patch.object(app, "MAX_XLSX_BYTES", 100):
            self.assert_rejected_without_writes(data)

    def test_uncompressed_size_limit(self):
        data = self.workbook()
        with patch.object(app, "MAX_XLSX_UNCOMPRESSED", 100):
            self.assert_rejected_without_writes(data)

    def test_worksheet_column_limit(self):
        self.assert_rejected_without_writes(self.workbook(wide=True))

    def test_non_finite_amount(self):
        self.assert_rejected_without_writes(self.workbook(amount="9" * 400))

    def test_empty_annual_sheet(self):
        self.assert_rejected_without_writes(self.workbook(amount=0))

    def test_mixed_valid_and_empty_annual_sheets(self):
        self.assert_rejected_without_writes(self.workbook(empty_year=True))

    def test_valid_replacement_preserves_manual_rows_and_balances(self):
        before = self.snapshot()
        status, result = self.request(self.workbook())
        self.assertEqual(status, 200)
        self.assertEqual(result["n"], 1)
        with app.db() as c:
            values = [tuple(r) for r in c.execute("SELECT source,amount FROM tx ORDER BY source")]
        self.assertEqual(values, [("manual", 20), ("resumen:2025", 100)])
        self.assertEqual(self.snapshot()[1], before[1])


if __name__ == "__main__":
    unittest.main()

