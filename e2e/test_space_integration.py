"""End-to-end space isolation using real HTTPS and disposable SQLite files."""
import os
import ssl
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from wsgiref.simple_server import make_server

import trustme
from playwright.sync_api import sync_playwright, expect
from invitations import InvitationStore
from wsgi import application


def wait_for_condition(page, expression, timeout=10):
    """Poll via privileged evaluation, not the page's CSP-restricted eval."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if page.evaluate(expression):
            return
        time.sleep(0.05)
    raise AssertionError(f"Condition not met: {expression}")


class SpaceIntegration(unittest.TestCase):
    def test_financial_data_stays_in_selected_space(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "synthetic.sqlite"
            store = InvitationStore(db.with_name(db.name + ".auth.sqlite"))
            user = store.register("alice@example.test", "synthetic-password")
            with store.connection() as conn:
                conn.execute("UPDATE users SET verified = 1 WHERE id = ?", (user,))
            guest = store.register("guest@example.test", "synthetic-password")
            with store.connection() as conn:
                conn.execute("UPDATE users SET verified = 1 WHERE id = ?", (guest,))
            personal = store.personal_space(user)
            shared = store.create_shared_space(user, "Household")

            def adapter(environ, start_response):
                environ["wsgi.url_scheme"] = "https"
                if environ.get("HTTP_ORIGIN") == origin:
                    environ["HTTP_ORIGIN"] = "https://example.test"
                return application(environ, start_response)

            with make_server("127.0.0.1", 0, adapter) as server:
                tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                trustme.CA().issue_cert("127.0.0.1").configure_cert(tls)
                server.socket = tls.wrap_socket(server.socket, server_side=True)
                origin = f"https://127.0.0.1:{server.server_port}"
                with patch("cloud_auth.send_account_email") as mail, patch.dict(os.environ, {
                    "PRESUPUESTO_CLOUD_DB": str(db),
                    "PRESUPUESTO_ORIGIN": "https://example.test",
                    "PRESUPUESTO_FINANCIAL_ENABLED": "true",
                    "PRESUPUESTO_UI_ENABLED": "true",
                }):
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        with sync_playwright() as pw:
                            browser = pw.chromium.launch()
                            try:
                                context = browser.new_context(ignore_https_errors=True,
                                                              service_workers="block")
                                context.route("https://cdn.jsdelivr.net/**", lambda route: route.abort())
                                page = context.new_page()
                                page.goto(origin + "/login")
                                # Playwright evaluation is privileged; DOM-inserted scripts
                                # must still obey the actual response CSP.
                                page.evaluate("""() => {
                                    window.syntheticViolations = [];
                                    document.addEventListener('securitypolicyviolation', event => {
                                        window.syntheticViolations.push(event.effectiveDirective);
                                    });
                                    const script = document.createElement('script');
                                    script.textContent = 'window.syntheticXss = true';
                                    document.body.append(script);
                                    const button = document.createElement('button');
                                    button.type = 'button';
                                    button.setAttribute('onclick', 'window.syntheticHandler = true');
                                    document.body.append(button);
                                    button.click();
                                    button.remove();
                                }""")
                                wait_for_condition(page, "() => syntheticViolations.length >= 2")
                                self.assertIsNone(page.evaluate("window.syntheticXss"))
                                self.assertIsNone(page.evaluate("window.syntheticHandler"))
                                page.locator("#email").fill("alice@example.test")
                                page.locator("#password").fill("synthetic-password")
                                page.locator("#submit").click()
                                page.wait_for_url(origin + "/")
                                expect(page.locator("#dashboardWorthValue")).to_be_visible()
                                expect(page.locator("#cloudSpaceSelect")).to_have_value(str(personal))
                                page.evaluate("""() => {
                                    window.syntheticViolations = [];
                                    document.addEventListener('securitypolicyviolation', event => {
                                        window.syntheticViolations.push(event.effectiveDirective);
                                    });
                                    const script = document.createElement('script');
                                    script.textContent = 'window.syntheticXss = true';
                                    document.body.append(script);
                                    const button = document.createElement('button');
                                    button.type = 'button';
                                    button.setAttribute('onclick', 'window.syntheticHandler = true');
                                    document.body.append(button);
                                    button.click();
                                    button.remove();
                                }""")
                                wait_for_condition(page, "() => syntheticViolations.length >= 2")
                                self.assertIsNone(page.evaluate("window.syntheticXss"))
                                self.assertIsNone(page.evaluate("window.syntheticHandler"))
                                self.assertIn("script-src-elem", page.evaluate("window.syntheticViolations"))
                                self.assertIn("script-src-attr", page.evaluate("window.syntheticViolations"))
                                self.assertEqual(page.evaluate("Chart.version"), "4.4.1")
                                for space, amount, formatted in (
                                    (personal, 100, "100,00"), (shared, 200, "200,00")
                                ):
                                    wait_for_condition(page, "async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                                    if page.locator("#cloudSpaceSelect").input_value() != str(space):
                                        page.locator("#cloudSpaceSelect").select_option(str(space))
                                        expect(page.locator("#cloudSpaceSelect")).to_have_value(str(space))
                                        expect(page.locator("#dashboardWorthValue")).to_be_visible()
                                    expect(page.locator("#dashboardIncome")).to_contain_text("0,00")
                                    page.get_by_role("button", name="Registrar movimiento", exact=True).first.click()
                                    page.locator("#fk").select_option("ingreso")
                                    page.locator("#fn").fill("Synthetic income")
                                    page.locator("#fc").fill("Test category")
                                    page.locator("#fx").fill("Test bank")
                                    page.locator("#fa").fill(str(amount))
                                    page.get_by_role("button", name="Guardar movimiento").click()
                                    expect(page.locator("#tb")).to_contain_text("Synthetic income")
                                    page.get_by_role("button", name="Inicio", exact=True).click()
                                    expect(page.locator("#dashboardIncome")).to_contain_text(formatted)
                                wait_for_condition(page, "async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                                page.locator("#cloudSpaceSelect").select_option(str(personal))
                                expect(page.locator("#cloudSpaceSelect")).to_have_value(str(personal))
                                expect(page.locator("#dashboardIncome")).to_contain_text("100,00")
                                wait_for_condition(page, "async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                                page.locator("#cloudSpaceSelect").select_option(str(shared))
                                expect(page.locator("#dashboardIncome")).to_contain_text("200,00")
                                page.get_by_role("button", name="Gestionar espacios").click()
                                expect(page.locator("#cloudInviteForm")).to_be_visible()
                                page.locator("#cloudInviteEmail").fill("guest@example.test")
                                page.get_by_role("button", name="Enviar invitación").click()
                                expect(page.locator("#cloudInvitationList")).to_contain_text("guest@example.test")
                                token = mail.call_args.args[1]
                                guest_context = browser.new_context(ignore_https_errors=True,
                                                                    service_workers="block")
                                guest_context.route("https://cdn.jsdelivr.net/**", lambda route: route.abort())
                                guest_page = guest_context.new_page()
                                guest_page.goto(origin + "/login")
                                guest_page.locator("#email").fill("guest@example.test")
                                guest_page.locator("#password").fill("synthetic-password")
                                guest_page.locator("#submit").click()
                                guest_page.wait_for_url(origin + "/")
                                expect(guest_page.locator("#cloudSpaceSelect")).to_be_visible()
                                guest_page.goto(origin + "/invite#token=" + token)
                                expect(guest_page.locator("#accept")).to_be_enabled()
                                guest_page.locator("#accept").click()
                                expect(guest_page.locator("#status")).to_contain_text("Invitación aceptada")
                                guest_page.goto(origin + "/")
                                expect(guest_page.locator("#cloudSpaceSelect")).to_be_visible()
                                wait_for_condition(guest_page, "async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                                guest_page.locator("#cloudSpaceSelect").select_option(str(shared))
                                expect(guest_page.locator("#dashboardIncome")).to_contain_text("200,00")
                                page.get_by_role("button", name="Cerrar", exact=True).click()
                                page.get_by_role("button", name="Gestionar espacios").click()
                                expect(page.locator("#cloudMemberList")).to_contain_text("guest@example.test")
                                page.get_by_role("button", name="Eliminar miembro").click()
                                page.locator("#cloudMemberConfirmYes").click()
                                expect(page.locator("#cloudMemberList")).not_to_contain_text("guest@example.test")
                                guest_page.evaluate("async () => (await import('/frontend/core/api.js')).api('summary').catch(() => null)")
                                expect(guest_page.locator("#dashboardWorthValue")).to_have_count(0)
                                guest_page.reload()
                                expect(guest_page.locator("#cloudSpaceSelect")).to_have_value(str(store.personal_space(guest)))
                                expect(guest_page.locator("#dashboardIncome")).to_contain_text("0,00")
                                guest_context.close()
                                self.assertFalse(db.exists())
                            finally:
                                browser.close()
                    finally:
                        server.shutdown()
                        thread.join()
