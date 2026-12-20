"""Mobile browser regression tests using a disposable SQLite database."""
import datetime
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError, expect, sync_playwright,
)
import app


class MobileTestHandler(app.H):
    """Serve a test-only service worker update without changing on-disk assets."""

    def do_GET(self):
        source = getattr(self.server, "service_worker_source", None)
        if self.path == "/sw.js" and source is not None:
            return self.out(source, "application/javascript")
        return super().do_GET()


class MobileE2E(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        database = Path(temp.name) / "synthetic.db"
        db_patch = patch.object(app, "DB", str(database))
        db_patch.start()
        self.addCleanup(db_patch.stop)
        app.init()
        server = ThreadingHTTPServer(("127.0.0.1", 0), MobileTestHandler)
        self.server = server
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.pw = sync_playwright().start()
        self.addCleanup(self.pw.stop)
        self.browser = self.pw.chromium.launch()
        self.addCleanup(self.browser.close)

    def page(self, width):
        context = self.browser.new_context(
            viewport={"width": width, "height": 844},
            is_mobile=True, has_touch=True, device_scale_factor=1,
        )
        self.addCleanup(context.close)
        page = context.new_page()
        page.goto(self.url)
        return page

    def assert_no_overflow(self, page):
        self.assertTrue(page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        ))

    def create_movement(self, page, date, kind, concept, amount, account, dest=""):
        page.get_by_role("button", name="Movimientos", exact=True).click()
        page.get_by_role("button", name="Nuevo movimiento").click()
        page.locator("#fd").fill(date)
        page.locator("#fk").select_option(kind)
        page.locator("#fn").fill(concept)
        page.locator("#fc").fill("Synthetic category")
        page.locator("#fx").fill(account)
        if dest:
            page.locator("#fy").fill(dest)
        page.locator("#fa").fill(str(amount))
        page.get_by_role("button", name="Guardar movimiento").click()
        expect(page.locator("#movementForm")).not_to_be_visible()
        expect(page.locator("#tb")).to_contain_text(concept)

    def read_api(self, page, endpoint):
        response = page.request.get(self.url + "/api/" + endpoint)
        self.assertTrue(response.ok)
        return response.json()

    def test_module_bootstrap_has_no_global_financial_functions(self):
        context = self.browser.new_context(service_workers="block")
        self.addCleanup(context.close)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(self.url)
        expect(page.locator("#dashboardWorthValue")).to_be_visible()
        for asset, mime in (("/frontend/app.js", "application/javascript"),
                            ("/frontend/styles.css", "text/css")):
            response = page.request.get(self.url + asset)
            self.assertTrue(response.ok)
            self.assertTrue(response.headers["content-type"].startswith(mime))
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(page.evaluate("typeof window.api"), "undefined")
        self.assertEqual(page.evaluate("typeof window.tab"), "undefined")
        self.assertEqual(page.locator("script:not([src])").count(), 0)
        self.assertEqual(page.locator("style").count(), 0)
        self.assertEqual(errors, [])

    def test_mobile_navigation_and_closed_forms(self):
        for width in (360, 390, 430):
            with self.subTest(width=width):
                page = self.page(width)
                for name, section in (
                    ("Inicio", "d"), ("Movimientos", "m"),
                    ("Presupuesto", "b"), ("Patrimonio", "p"), ("Más", "i"),
                ):
                    page.get_by_role("navigation").get_by_role(
                        "button", name=name, exact=True
                    ).click()
                    expect(page.locator("#" + section)).to_be_visible()
                    expect(page.locator("nav button[aria-current=page]")).to_have_text(name)
                    self.assert_no_overflow(page)
                    self.assertEqual(page.locator("details.entry-disclosure[open]").count(), 0)
                page.get_by_role("button", name="Objetivos", exact=True).click()
                expect(page.locator("#o")).to_be_visible()
                page.get_by_role("button", name="← Más", exact=True).click()
                expect(page.locator("#i")).to_be_visible()
                page.close()

    def test_stored_movement_html_is_rendered_as_text(self):
        page = self.page(390)
        payload = '<img src=x onerror="window.syntheticXss=1">'
        page.get_by_role("button", name="Movimientos", exact=True).click()
        page.get_by_role("button", name="Nuevo movimiento").click()
        page.locator("#fk").select_option("ingreso")
        page.locator("#fn").fill(payload)
        page.locator("#fc").fill("Synthetic category")
        page.locator("#fx").fill("Synthetic account")
        page.locator("#fa").fill("10")
        page.get_by_role("button", name="Guardar movimiento").click()
        expect(page.locator("#tb")).to_contain_text(payload)
        page.reload()
        page.get_by_role("button", name="Movimientos", exact=True).click()
        expect(page.locator("#tb")).to_contain_text(payload)
        expect(page.locator("#tb img")).to_have_count(0)
        page.locator("#tb .movement-item").filter(has_text=payload).click()
        expect(page.locator("#movementDetailBody")).to_contain_text(payload)
        expect(page.locator("#movementDetailBody img")).to_have_count(0)
        self.assertIsNone(page.evaluate("window.syntheticXss"))

    def test_recurring_fields_render_html_as_text(self):
        page = self.page(390)
        payload = '<img src=x onerror="window.syntheticXss=1">'
        page.route("**/api/rec", lambda route: route.fulfill(json=[{
            "id": 1, "kind": payload, "category": payload,
            "concept": payload, "amount": 10, "day": payload,
            "account": payload, "dest": payload, "start": payload,
        }]))
        page.get_by_role("button", name="Más", exact=True).click()
        page.locator("#settingsHub").get_by_role(
            "button", name="Movimientos recurrentes").click()
        expect(page.locator("#rl")).to_contain_text(payload)
        expect(page.locator("#rl img")).to_have_count(0)
        self.assertEqual(page.locator("#rl").inner_text().count(payload), 7)
        self.assertIsNone(page.evaluate("window.syntheticXss"))

    def test_category_options_render_html_as_text(self):
        page = self.page(390)
        payload = '</option><img src=x onerror="window.syntheticXss=1">'
        page.route("**/api/cats", lambda route: route.fulfill(json=[payload]))
        page.evaluate("async () => (await import('/frontend/core/catalog.js')).cats()")
        expect(page.locator("#cs option")).to_have_text(payload)
        expect(page.locator("#dl option")).to_have_attribute("value", payload)
        expect(page.locator("#cs img, #dl img")).to_have_count(0)
        self.assertIsNone(page.evaluate("window.syntheticXss"))

    def test_chartjs_is_local_and_works_without_external_network(self):
        context = self.browser.new_context(service_workers="block")
        self.addCleanup(context.close)
        external = []

        def intercept(route):
            if route.request.url.startswith(self.url + "/"):
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        context.route("**/*", intercept)
        page = context.new_page()
        with page.expect_response(
            lambda response: response.url == self.url + "/vendor/chartjs/chart.umd.js"
        ) as loaded:
            page.goto(self.url)
        self.assertTrue(loaded.value.ok)
        self.assertEqual(page.evaluate("Chart.version"), "4.4.1")
        result = page.evaluate("""() => {
            const canvas = document.createElement('canvas');
            document.body.append(canvas);
            const chart = new Chart(canvas, {
                type: 'bar',
                data: {labels: ['Synthetic'], datasets: [{data: [10]}]},
                options: {animation: false, responsive: false}
            });
            const rendered = Chart.getChart(canvas) === chart &&
                chart.getDatasetMeta(0).data.length === 1;
            chart.destroy();
            canvas.remove();
            return rendered;
        }""")
        self.assertTrue(result)
        self.assertEqual(external, [])

    def test_dashboard_monthly_overview(self):
        page = self.page(360)
        expect(page.locator("#dashboardWorthValue")).to_contain_text("0,00")
        expect(page.locator("#dashboardAnalytics")).not_to_have_attribute("open", "")
        page.get_by_role("button", name="Registrar movimiento", exact=True).first.click()
        expect(page.locator("#movementForm")).to_be_visible()
        page.locator("#fk").select_option("ingreso")
        page.locator("#fn").fill("Synthetic dashboard income")
        page.locator("#fc").fill("Test category")
        page.locator("#fx").fill("Test bank")
        page.locator("#fa").fill("2500")
        page.get_by_role("button", name="Guardar movimiento").click()
        expect(page.locator("#tb")).to_contain_text("Synthetic dashboard income")
        page.get_by_role("button", name="Inicio", exact=True).click()
        expect(page.locator("#dashboardIncome")).to_contain_text("2.500,00")
        expect(page.locator("#dashboardWorthValue")).to_contain_text("2.500,00")
        expect(page.locator("#dashboardRate")).to_have_text("100 %")
        expect(page.locator("#dashboardRecent")).to_contain_text("Synthetic dashboard income")
        page.locator("#d").get_by_role("button", name="Mes anterior").click()
        expect(page.locator("#dashboardIncome")).to_contain_text("0,00")
        expect(page.locator("#dashboardRecent")).to_contain_text("Sin movimientos")
        page.locator("#d").get_by_role("button", name="Mes siguiente").click()
        expect(page.locator("#dashboardIncome")).to_contain_text("2.500,00")
        self.assert_no_overflow(page)

    def test_recurring_budget_and_month_override(self):
        page = self.page(360)
        page.get_by_role("button", name="Presupuesto", exact=True).click()
        expect(page.locator("#bl")).to_contain_text("Sin presupuestos")
        page.get_by_role("button", name="Nuevo presupuesto", exact=True).first.click()
        page.locator("#budgetCategory").fill("Synthetic food")
        page.locator("#budgetAmount").fill("300")
        page.locator("#budgetMode").select_option("monthly")
        page.get_by_role("button", name="Guardar presupuesto").click()
        expect(page.locator("#budgetAvailable")).to_contain_text("300,00")
        page.locator("#b").get_by_role("button", name="Mes siguiente").click()
        expect(page.locator("#bl")).to_contain_text("Recurrente")
        page.locator("#bl summary").click()
        page.get_by_role("button", name="Modificar solo este mes").click()
        page.locator("#budgetAmount").fill("450")
        page.get_by_role("button", name="Guardar presupuesto").click()
        expect(page.locator("#budgetAvailable")).to_contain_text("450,00")
        page.locator("#b").get_by_role("button", name="Mes siguiente").click()
        expect(page.locator("#budgetAvailable")).to_contain_text("300,00")
        self.assert_no_overflow(page)

    def test_movements_and_net_worth_persist(self):
        page = self.page(390)
        page.get_by_role("button", name="Movimientos", exact=True).click()
        expect(page.locator("#movementForm")).not_to_be_visible()
        expect(page.locator("#tb")).to_contain_text("Sin movimientos")
        for kind, concept, amount, account, dest in (
            ("ingreso", "Synthetic salary", "2500", "Test bank", ""),
            ("gasto", "Synthetic groceries", "50", "Test bank", ""),
            ("ahorro", "Synthetic transfer", "500", "Test bank", "Test investment"),
        ):
            page.get_by_role("button", name="Nuevo movimiento").click()
            expect(page.locator("#movementForm")).to_be_visible()
            page.locator("#fk").select_option(kind)
            page.locator("#fn").fill(concept)
            page.locator("#fc").fill("Test category")
            page.locator("#fx").fill(account)
            if dest:
                page.locator("#fy").fill(dest)
            page.locator("#fa").fill(amount)
            page.get_by_role("button", name="Guardar movimiento").click()
            expect(page.locator("#movementForm")).not_to_be_visible()
            expect(page.locator("#tb")).to_contain_text(concept)
        expect(page.locator("#tb table")).to_have_count(0)
        expect(page.locator("#tb .movement-item")).to_have_count(3)
        expect(page.locator("#tb")).to_contain_text("Test bank → Test investment")
        page.locator("#movementSearch").fill("groceries")
        expect(page.locator("#tb .movement-item")).to_have_count(1)
        page.locator("#movementSearch").fill("")
        page.locator("#movementKind").select_option("ingreso")
        expect(page.locator("#tb .movement-item")).to_have_count(1)
        page.locator("#movementKind").select_option("")
        self.assert_no_overflow(page)
        page.reload()
        page.get_by_role("button", name="Movimientos", exact=True).click()
        expect(page.locator("#tb .movement-item")).to_have_count(3)
        page.get_by_role("button", name="Patrimonio", exact=True).click()
        expect(page.locator("#pk")).to_contain_text("2.450,00")
        page.get_by_role("button", name="Movimientos", exact=True).click()
        page.locator("#movementAccountFilter").select_option("Test investment")
        expect(page.locator("#tb .movement-item")).to_have_count(1)
        page.locator("#movementAccountFilter").select_option("")
        page.locator("#tb .movement-item").filter(has_text="Synthetic groceries").click()
        page.get_by_role("button", name="Editar movimiento").click()
        expect(page.locator("#fa")).to_have_value("50")
        page.locator("#fa").fill("75")
        page.get_by_role("button", name="Guardar movimiento").click()
        expect(page.locator("#tb")).to_contain_text("75,00")
        expect(page.locator("#tb .movement-item")).to_have_count(3)
        page.get_by_role("button", name="Patrimonio", exact=True).click()
        expect(page.locator("#pk")).to_contain_text("2.425,00")
        page.get_by_role("button", name="Movimientos", exact=True).click()
        page.locator("#tb .movement-item").filter(has_text="Synthetic groceries").click()
        page.get_by_role("button", name="Eliminar movimiento", exact=True).click()
        page.get_by_role("button", name="Cancelar", exact=True).click()
        expect(page.locator("#movementDetail")).to_be_visible()
        page.get_by_role("button", name="Eliminar movimiento", exact=True).click()
        page.get_by_role("button", name="Eliminar definitivamente").click()
        expect(page.locator("#tb .movement-item")).to_have_count(2)
        page.get_by_role("button", name="Patrimonio", exact=True).click()
        expect(page.locator("#pk")).to_contain_text("2.500,00")
        self.assert_no_overflow(page)


    def test_investment_valuation_and_transfer_reconciliation(self):
        page = self.page(430)
        expect(page.locator("#dashboardWorthValue")).to_be_visible()
        today = datetime.date.today()
        initial = (today - datetime.timedelta(days=2)).isoformat()
        transfer = (today - datetime.timedelta(days=1)).isoformat()
        self.create_movement(page, initial, "ingreso", "Synthetic income", 2000,
                             "synthetic bank")
        page.get_by_role("button", name="Patrimonio", exact=True).click()
        expect(page.locator("#pk")).to_contain_text("2.000,00")
        page.get_by_role("button", name="Nueva cuenta").click()
        page.locator("#ba").fill("synthetic etf")
        page.locator("#wealthType").select_option("investment")
        page.get_by_role("button", name="Guardar cuenta").click()
        account = page.locator("#pa .card").filter(has_text="synthetic etf")
        expect(account).to_contain_text("Inversión")
        expect(account).to_contain_text("0,00")

        def valuation(date, amount, total):
            account.get_by_role("button", name="Actualizar valoración").click()
            dialog = page.locator("#wealthValueForm")
            expect(dialog).to_be_visible()
            self.assert_no_overflow(page)
            page.locator("#bd").fill(date)
            page.locator("#bv").fill(str(amount))
            dialog.get_by_role("button", name="Guardar", exact=True).click()
            expect(dialog).not_to_be_visible()
            expect(page.locator("#pk")).to_contain_text(total)

        valuation(initial, 1000, "3.000,00")
        expect(account).to_contain_text("1.000,00")
        self.create_movement(page, transfer, "ahorro", "Synthetic investment transfer",
                             200, "synthetic bank", "synthetic etf")
        summary = self.read_api(page, "summary")
        page.get_by_role("button", name="Patrimonio", exact=True).click()
        expect(account).to_contain_text("1.200,00")
        expect(page.locator("#pa .card").filter(has_text="synthetic bank")).to_contain_text("1.800,00")
        expect(page.locator("#pk")).to_contain_text("3.000,00")
        valuation(today.isoformat(), 1250, "3.050,00")
        expect(account).to_contain_text("Variación de mercado entre valoraciones: 50,00")
        valuation(today.isoformat(), 1150, "2.950,00")
        expect(account).to_contain_text("Variación de mercado entre valoraciones: -50,00")
        self.assertEqual(self.read_api(page, "summary"), summary)

        page.reload()
        expect(page.locator("#dashboardWorthValue")).to_be_visible()
        page.get_by_role("button", name="Patrimonio", exact=True).click()
        expect(page.locator("#pk")).to_contain_text("2.950,00")
        expect(account).to_contain_text("1.150,00")
        page.get_by_text("Historial de saldos y valoraciones", exact=True).click()
        history = page.locator("#pl .card")
        expect(history).to_have_count(2)
        expect(history.first).to_contain_text(today.isoformat())
        expect(history.first).to_contain_text("1.150,00")
        expect(history.last).to_contain_text("1.000,00")
        records = self.read_api(page, "valuation")
        self.assertEqual(sorted((r["date"], r["amount"]) for r in records),
                         [(initial, 1000), (today.isoformat(), 1150)])
        self.assert_no_overflow(page)

    def test_goal_contribution_limit_and_withdrawal(self):
        page = self.page(360)
        expect(page.locator("#dashboardWorthValue")).to_be_visible()
        self.create_movement(page, datetime.date.today().isoformat(), "ingreso",
                             "Synthetic income", 1000, "synthetic bank")
        original_summary = self.read_api(page, "summary")

        def open_goals():
            page.get_by_role("button", name="Más", exact=True).click()
            page.get_by_role("button", name="Objetivos", exact=True).click()

        open_goals()
        expect(page.locator("#gl")).to_contain_text("Todavía no tienes objetivos")
        page.get_by_role("button", name="Nuevo objetivo", exact=True).click()
        page.locator("#gn").fill("Synthetic goal")
        page.locator("#gt").fill("500")
        page.locator("#goalAccount").select_option("synthetic bank")
        page.get_by_role("button", name="Guardar objetivo").click()
        goal = page.locator("#gl .card").filter(has_text="Synthetic goal")
        progress = page.locator("#goalSummary .dashboard-value")
        expect(goal).to_contain_text("Cuenta preferida: synthetic bank")
        expect(progress).to_contain_text("0,00")

        def start_adjustment(limit):
            goal.get_by_role("button", name="Aportar / retirar").click()
            expect(page.locator("#movementForm")).to_be_visible()
            expect(page.locator("#fk")).to_have_value("goal_in")
            expect(page.locator("#movementGoalLimit")).to_contain_text(limit)
            expect(page.locator("#fx")).to_have_value("synthetic bank")
            expect(page.locator("#movementGoal option:checked")).to_have_text("Synthetic goal")
            self.assert_no_overflow(page)

        def save_adjustment(amount):
            page.locator("#fa").fill(str(amount))
            page.get_by_role("button", name="Guardar movimiento").click()

        start_adjustment("500,00")
        save_adjustment(300)
        expect(page.locator("#movementForm")).not_to_be_visible()
        expect(page.locator("#tb")).to_contain_text("Aportación a objetivo")
        open_goals()
        expect(progress).to_contain_text("300,00")
        expect(goal).to_contain_text("Faltan 200,00")
        start_adjustment("200,00")
        save_adjustment(201)
        expect(page.locator("#txerror")).to_contain_text(
            "La aportación supera el importe pendiente del objetivo.")
        expect(page.locator("#movementForm")).to_be_visible()
        self.assertEqual(len(self.read_api(page, "goal_allocation")), 1)
        save_adjustment(200)
        expect(page.locator("#movementForm")).not_to_be_visible()
        expect(page.locator("#tb .movement-item")).to_have_count(3)
        open_goals()
        expect(progress).to_contain_text("500,00")
        expect(goal).to_contain_text("Conseguido")

        start_adjustment("0,00")
        page.locator("#fk").select_option("goal_out")
        expect(page.locator("#movementGoalLimit")).not_to_be_visible()
        expect(page.locator("#movementGoal option:checked")).to_have_text("Synthetic goal")
        save_adjustment(100)
        expect(page.locator("#movementForm")).not_to_be_visible()
        expect(page.locator("#tb")).to_contain_text("Retirada de objetivo")
        expect(page.locator("#tb .movement-item")).to_have_count(4)

        page.reload()
        expect(page.locator("#dashboardWorthValue")).to_be_visible()
        open_goals()
        expect(progress).to_contain_text("400,00")
        expect(goal).to_contain_text("80 %")
        expect(goal).to_contain_text("Faltan 100,00")
        self.assert_no_overflow(page)
        allocations = self.read_api(page, "goal_allocation")
        self.assertEqual(sorted(a["amount"] for a in allocations), [-100, 200, 300])
        self.assertTrue(all(a["account"] == "synthetic bank" for a in allocations))
        self.assertEqual(self.read_api(page, "summary"), original_summary)
        page.get_by_role("button", name="Patrimonio", exact=True).click()
        expect(page.locator("#pk")).to_contain_text("1.000,00")
        self.assert_no_overflow(page)

    def test_settings_navigation_and_cancel_destructive_actions(self):
        page = self.page(360)
        page.get_by_role("button", name="Más", exact=True).click()
        for title, panel in (
            ("Movimientos recurrentes", "rec"), ("Categorías", "cats"),
            ("Reglas automáticas", "rules"), ("Importar Excel", "import"),
            ("Gestión de datos", "data"),
        ):
            page.locator("#settingsHub").get_by_role("button", name=title, exact=False).click()
            expect(page.locator("#settings-" + panel)).to_be_visible()
            expect(page.locator("#settingsHub")).not_to_be_visible()
            self.assert_no_overflow(page)
            page.get_by_role("button", name="← Más", exact=True).click()
        page.locator("#settingsHub").get_by_role("button", name="Gestión de datos").click()
        page.locator("#settings-data summary").click()
        page.get_by_role("button", name="Borrar todo", exact=True).click()
        expect(page.locator("#settingsConfirm")).to_be_visible()
        with page.expect_event("request", predicate=lambda r: r.url.endswith("/api/summary")):
            page.locator("#settingsConfirm").get_by_role("button", name="Cancelar").click()
            page.get_by_role("button", name="Inicio", exact=True).click()
        expect(page.locator("#settingsConfirm")).not_to_be_visible()

    def test_pwa_offline_and_cache_isolation(self):
        page = self.page(390)
        expect(page.locator("main")).to_be_visible()
        manifest = page.request.get(self.url + "/manifest.webmanifest")
        self.assertTrue(manifest.ok)
        metadata = manifest.json()
        self.assertEqual(metadata["display"], "standalone")
        self.assertEqual(metadata["start_url"], "/")
        self.assertEqual(metadata["scope"], "/")
        self.assertTrue(metadata["name"] and metadata["short_name"])
        self.assertTrue({"192x192", "512x512"} <= {i["sizes"] for i in metadata["icons"]})
        expect(page.locator('link[rel="manifest"]')).to_have_attribute("href", "/manifest.webmanifest")
        self.assertTrue(page.evaluate("window.isSecureContext"))
        for icon in metadata["icons"]:
            response = page.request.get(self.url + icon["src"])
            self.assertTrue(response.ok)
            self.assertEqual(response.headers["content-type"], "image/png")
            self.assertTrue(response.body().startswith(bytes([137, 80, 78, 71])))
        page.evaluate("navigator.serviceWorker.ready")
        page.reload()
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        response = page.request.get(self.url + "/api/summary")
        self.assertEqual(response.headers["cache-control"], "no-store")
        paths = page.evaluate("""async () => {
            const cache = await caches.open('presupuesto-offline-v1');
            return (await cache.keys()).map(request => new URL(request.url).pathname);
        }""")
        self.assertEqual(paths, ["/offline.html"])
        self.server.shutdown()
        self.server.server_close()
        page.reload()
        expect(page.get_by_role("heading", name="Sin conexión")).to_be_visible()
        restarted = ThreadingHTTPServer(("127.0.0.1", self.server.server_port), app.H)
        self.addCleanup(restarted.server_close)
        thread = threading.Thread(target=restarted.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(restarted.shutdown)
        page.get_by_role("link", name="Reintentar").click()
        expect(page.locator("main")).to_be_visible()

    def test_service_worker_update_cleans_only_stale_offline_caches(self):
        page = self.page(390)
        page.evaluate("navigator.serviceWorker.ready")
        page.reload()
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        old_cache = "presupuesto-offline-v1"
        new_cache = "presupuesto-offline-test-v2"
        stale_cache = "presupuesto-offline-stale-test"
        unrelated_cache = "unrelated-test-cache"
        page.evaluate("""async ([stale, unrelated]) => {
            await caches.open(stale);
            const cache = await caches.open(unrelated);
            await cache.put('/synthetic-marker', new Response('keep'));
        }""", [stale_cache, unrelated_cache])

        # Simulate the next deployment with the actual worker code and a new cache version.
        source = (Path(app.BASE) / "sw.js").read_bytes()
        self.assertEqual(source.count(old_cache.encode()), 1)
        self.server.service_worker_source = source.replace(old_cache.encode(), new_cache.encode())
        page.evaluate("""async () => {
            const registration = await navigator.serviceWorker.getRegistration();
            await registration.update();
        }""")
        page.wait_for_function("""async () => {
            const registration = await navigator.serviceWorker.getRegistration();
            return registration.waiting?.state === 'installed';
        }""")
        self.assertEqual(set(page.evaluate("caches.keys()")),
                         {old_cache, new_cache, stale_cache, unrelated_cache})

        # This worker deliberately waits for existing clients to close before activating.
        # Allow a bounded retry if the new navigation races the activation.
        context = page.context
        page.close()
        for attempt in range(3):
            page = context.new_page()
            page.goto(self.url)
            try:
                page.wait_for_function("""async ([old, current, stale, unrelated]) => {
                    const registration = await navigator.serviceWorker.getRegistration();
                    const names = await caches.keys();
                    return navigator.serviceWorker.controller?.state === 'activated' &&
                        !registration.waiting && names.includes(current) &&
                        !names.includes(old) && !names.includes(stale) && names.includes(unrelated);
                }""", arg=[old_cache, new_cache, stale_cache, unrelated_cache], timeout=3000)
                break
            except PlaywrightTimeoutError:
                page.close()
                if attempt == 2:
                    raise
        expect(page.locator("main")).to_be_visible()
        self.assertEqual(set(page.evaluate("caches.keys()")), {new_cache, unrelated_cache})
        self.assertEqual(page.evaluate("""async name => {
            const cache = await caches.open(name);
            return (await cache.keys()).map(request => new URL(request.url).pathname);
        }""", new_cache), ["/offline.html"])
        self.assertEqual(page.evaluate("""async name => {
            const cache = await caches.open(name);
            return (await cache.match('/synthetic-marker')).text();
        }""", unrelated_cache), "keep")


if __name__ == "__main__":
    unittest.main()
