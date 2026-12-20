"""Mobile browser regression tests using a disposable SQLite database."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright, expect
import app


class MobileE2E(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        database = Path(temp.name) / "synthetic.db"
        db_patch = patch.object(app, "DB", str(database))
        db_patch.start()
        self.addCleanup(db_patch.stop)
        app.init()
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.H)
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
        self.assertEqual(manifest.json()["display"], "standalone")
        for icon in manifest.json()["icons"]:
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


if __name__ == "__main__":
    unittest.main()
