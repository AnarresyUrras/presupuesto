"""Browser authentication checks using synthetic data and loopback only."""
import os
import ssl
import trustme
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from wsgiref.simple_server import make_server

from playwright.sync_api import sync_playwright, expect
from users import UserStore
from wsgi import application


class AuthBrowserTests(unittest.TestCase):
    @patch("cloud_auth.send_account_email")
    def test_login_and_registration(self, mail):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "synthetic.sqlite"
            store = UserStore(db.with_name(db.name + ".auth.sqlite"))
            password = "synthetic-test-password"
            user = store.register("alice@example.test", password)
            with store.connection() as conn:
                conn.execute("UPDATE users SET verified = 1 WHERE id = ?", (user,))

            def loopback_app(environ, start_response):
                # Simulate trusted TLS termination in this isolated test only.
                environ["wsgi.url_scheme"] = "https"
                return application(environ, start_response)

            with make_server("127.0.0.1", 0, loopback_app) as server:
                tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                trustme.CA().issue_cert("127.0.0.1").configure_cert(tls)
                server.socket = tls.wrap_socket(server.socket, server_side=True)
                origin = f"https://127.0.0.1:{server.server_port}"
                # The application requires an HTTPS configured origin. Rewrite
                # only the actual loopback origin in this test adapter.
                def test_app(environ, start_response):
                    if environ.get("HTTP_ORIGIN") == origin:
                        environ["HTTP_ORIGIN"] = "https://example.test"
                    return loopback_app(environ, start_response)
                server.set_app(test_app)
                with patch.dict(os.environ, {
                    "PRESUPUESTO_CLOUD_DB": str(db),
                    "PRESUPUESTO_ORIGIN": "https://example.test",
                    "PRESUPUESTO_REGISTRATION_ENABLED": "true",
                }):
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        with sync_playwright() as playwright:
                            browser = playwright.chromium.launch()
                            try:
                                page = browser.new_page(viewport={"width": 390, "height": 844}, ignore_https_errors=True)
                                page.goto(origin + "/login")
                                page.get_by_role("button", name="Crear cuenta", exact=True).click()
                                page.locator("#email").fill("new@example.test")
                                expect(page.locator("#password")).to_be_hidden()
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("Si puedes registrarte")
                                token = mail.call_args.args[1]
                                page.goto(origin + "/verify#token=" + token)
                                page.locator("#password").fill(password)
                                page.locator("#confirm").fill("different-password")
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_have_text("Las contraseñas no coinciden.")
                                page.locator("#confirm").fill(password)
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("Correo verificado")
                                page.goto(origin + "/login")
                                page.locator("#email").fill("alice@example.test")
                                page.locator("#password").fill("wrong-password")
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("incorrectos")
                                page.locator("#password").fill(password)
                                with page.expect_response(lambda response: response.url == origin + "/login" and response.request.method == "POST") as login:
                                    page.locator("#submit").click()
                                self.assertEqual(login.value.status, 200)
                                page.wait_for_url(origin + "/")
                                page.goto(origin + "/login")
                                page.get_by_role("link", name="¿Olvidaste tu contraseña?").click()
                                page.locator("#email").fill("alice@example.test")
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("recibirás un correo")
                                reset_token = mail.call_args.args[1]
                                page.goto(origin + "/reset#token=" + reset_token)
                                new_password = "synthetic-recovered-password"
                                page.locator("#password").fill(new_password)
                                page.locator("#confirm").fill(new_password)
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("Contraseña actualizada")
                                # Open a fresh document rather than navigating only its fragment.
                                page.goto("about:blank")
                                page.goto(origin + "/reset#token=" + reset_token)
                                page.locator("#password").fill(new_password)
                                page.locator("#confirm").fill(new_password)
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("No se ha podido completar")
                                page.goto(origin + "/login")
                                page.locator("#email").fill("alice@example.test")
                                page.locator("#password").fill(password)
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("incorrectos")
                                page.locator("#password").fill(new_password)
                                with page.expect_response(lambda response: response.url == origin + "/login" and response.request.method == "POST") as recovered:
                                    page.locator("#submit").click()
                                self.assertEqual(recovered.value.status, 200)
                                page.wait_for_url(origin + "/")
                                page.goto(origin + "/login")
                                page.get_by_role("button", name="Crear cuenta", exact=True).click()
                                page.locator("#email").fill("pending@example.test")
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("Si puedes registrarte")
                                old_token = mail.call_args.args[1]
                                page.get_by_role("link", name="Reenviar correo de verificación").click()
                                page.locator("#email").fill("pending@example.test")
                                page.locator("#submit").click()
                                expect(page.locator("#status")).to_contain_text("recibirás un correo")
                                new_token = mail.call_args.args[1]
                                self.assertNotEqual(old_token, new_token)
                                for token, expected in ((old_token, "No se ha podido completar"), (new_token, "Correo verificado")):
                                    page.goto("about:blank")
                                    page.goto(origin + "/verify#token=" + token)
                                    page.locator("#password").fill(password)
                                    page.locator("#confirm").fill(password)
                                    page.locator("#submit").click()
                                    expect(page.locator("#status")).to_contain_text(expected)
                                from invitations import InvitationStore
                                invitations = InvitationStore(db.with_name(db.name + ".auth.sqlite"))
                                owner_session, _ = invitations.create_user_session(user)
                                shared = invitations.create_shared_space_for_session(owner_session, "Household")
                                invite_token = invitations.issue_invitation(owner_session, shared, "pending@example.test")
                                context = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=True)
                                try:
                                    invite = context.new_page()
                                    invite.goto(origin + "/invite#token=" + invite_token)
                                    expect(invite.locator("#status")).to_contain_text("Inicia sesión")
                                    expect(invite.locator("#accept")).to_be_disabled()
                                    self.assertEqual(invite.url, origin + "/invite")
                                    with invite.expect_popup() as popup:
                                        invite.get_by_role("link", name="Iniciar sesión o registrarme (nueva pestaña)").click()
                                    login_page = popup.value
                                    login_page.locator("#email").fill("pending@example.test")
                                    login_page.locator("#password").fill(password)
                                    with login_page.expect_response(lambda response: response.url == origin + "/login" and response.request.method == "POST") as signed_in:
                                        login_page.locator("#submit").click()
                                    self.assertEqual(signed_in.value.status, 200)
                                    self.assertTrue(any(cookie["name"] == "__Host-presupuesto" for cookie in context.cookies()), "Login did not establish the browser session cookie")
                                    login_page.wait_for_url(origin + "/")
                                    invite.locator("#refresh").click()
                                    expect(invite.locator("#accept")).to_be_enabled()
                                    invite.locator("#accept").click()
                                    expect(invite.locator("#status")).to_contain_text("Invitación aceptada")
                                    expect(invite.locator("#accept")).to_be_disabled()
                                    self.assertEqual(invitations.membership_details(owner_session, shared)["members"][0]["email"], "pending@example.test")
                                finally:
                                    context.close()
                                self.assertFalse(db.exists())
                            finally:
                                browser.close()
                    finally:
                        server.shutdown()
                        thread.join()
