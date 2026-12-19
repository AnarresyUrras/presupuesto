"""Capture PWA installation screenshots without accessing personal data."""
import tempfile
import threading
import datetime
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect
import app

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, patch.object(app, "DB", str(Path(temp) / "synthetic.db")):
        app.init()
        with app.db() as connection:
            today = datetime.date.today().isoformat()
            for kind, category, concept, amount in (
                ("ingreso", "Salario", "Ingreso mensual", 2800),
                ("gasto", "Vivienda", "Alquiler", 850),
                ("gasto", "Alimentación", "Supermercado", 120),
                ("gasto", "Transporte", "Abono mensual", 60),
            ):
                connection.execute(
                    "INSERT INTO tx(date,kind,category,concept,amount,account) VALUES(?,?,?,?,?,?)",
                    (today, kind, category, concept, amount, "Cuenta de ejemplo"),
                )
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.H)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                for name, width, height in (("mobile", 390, 844), ("desktop", 1280, 800)):
                    page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                    page.goto(f"http://127.0.0.1:{server.server_port}")
                    expect(page.locator("#dashboardIncome")).to_contain_text("2.800,00")
                    page.screenshot(path=str(ROOT / f"screenshot-{name}.png"), animations="disabled")
                    page.close()
                browser.close()
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
