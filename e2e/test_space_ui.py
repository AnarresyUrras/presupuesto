"""Browser contract tests with synthetic HTTP responses, not production data."""
import json
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright, expect
from frontend_assets import FRONTEND_STATIC


def serve_app_asset(route, path):
    if path == "/vendor/chartjs/chart.umd.js":
        filename, mime = "vendor/chartjs/chart.umd.js", "application/javascript"
    elif path in FRONTEND_STATIC:
        filename, mime = FRONTEND_STATIC[path]
    else:
        return False
    route.fulfill(path=Path(__file__).resolve().parents[1] / filename, content_type=mime)
    return True


class SpaceUI(unittest.TestCase):
    def test_switch_and_pin_space_across_tabs(self):
        html = (Path(__file__).resolve().parents[1] / "index.html").read_text(
            encoding="utf-8").replace("<html", '<html data-cloud="true"', 1)
        active = 1
        requests = []
        reject_switch = False

        def respond(route):
            nonlocal active
            request = route.request
            path = request.url.split("https://example.test", 1)[-1].split("?")[0]
            if serve_app_asset(route, path):
                return
            if path == "/":
                route.fulfill(content_type="text/html", body=html)
                return
            if path == "/session":
                result = {"authenticated": True, "csrf": "synthetic-token"}
            elif path == "/api/spaces":
                result = {"active_space_id": active, "spaces": [
                    {"id": 1, "kind": "personal", "name": "Personal"},
                    {"id": 2, "kind": "shared", "name": "Shared"}]}
            elif path == "/api/spaces/active":
                self.assertEqual(request.headers.get("x-csrf-token"), "synthetic-token")
                if reject_switch:
                    route.fulfill(status=503, content_type="application/json",
                                  body=json.dumps({"error": "Unavailable"}))
                    return
                active = request.post_data_json["space_id"]
                result = {"active_space_id": active}
            elif path.startswith("/api/"):
                space = request.headers.get("x-space-id")
                requests.append((space, request.headers.get("x-csrf-token")))
                result = {"dates": [], "accounts": {}} if path == "/api/networth" else []
            else:
                route.fulfill(status=404, body="")
                return
            route.fulfill(content_type="application/json", body=json.dumps(result))

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                context = browser.new_context(service_workers="block")
                context.route("https://example.test/**", respond)
                context.route("https://cdn.jsdelivr.net/**", lambda route: route.abort())
                first = context.new_page()
                first.goto("https://example.test/")
                expect(first.locator("#dashboardWorthValue")).to_be_visible()
                expect(first.locator("#cloudSpaceSelect")).to_have_value("1")
                second = context.new_page()
                second.goto("https://example.test/")
                expect(second.locator("#dashboardWorthValue")).to_be_visible()
                second.wait_for_function("async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                second.locator("#cloudSpaceSelect").select_option("2")
                expect(second.locator("#cloudSpaceSelect")).to_have_value("2")
                expect(second.locator("#dashboardWorthValue")).to_be_visible()
                self.assertEqual(active, 2)
                expect(first.locator("#cloudSpaceSelect")).to_have_value("1")
                requests.clear()
                first.evaluate("async () => (await import('/frontend/core/api.js')).api('summary')")
                self.assertIn(("1", "synthetic-token"), requests)
                requests.clear()
                second.evaluate("async () => (await import('/frontend/core/api.js')).api('summary')")
                self.assertIn(("2", "synthetic-token"), requests)

                # Hold a real browser fetch until the selector has rejected switching.
                second.wait_for_function("async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                second.evaluate("""async () => {
                    const {api} = await import('/frontend/core/api.js');
                    const original = window.fetch;
                    window.fetch = (...args) => new Promise(resolve => {
                        window.releasePending = () => resolve(original(...args));
                    });
                    window.pendingSummary = api('summary');
                }""")
                second.locator("#cloudSpaceSelect").select_option("1")
                expect(second.locator("#cloudSpaceError")).to_be_visible()
                expect(second.locator("#cloudSpaceSelect")).to_have_value("2")
                self.assertEqual(active, 2)
                second.evaluate("async () => { releasePending(); await pendingSummary; }")
                second.reload()
                expect(second.locator("#dashboardWorthValue")).to_be_visible()
                second.wait_for_function("async () => (await import('/frontend/core/api.js')).cloudPending === 0")

                reject_switch = True
                second.locator("#cloudSpaceSelect").select_option("1")
                expect(second.locator("#cloudSpaceError")).to_contain_text(
                    "No se pudo cambiar de espacio")
                expect(second.locator("#cloudSpaceSelect")).to_have_value("2")
                expect(second.locator("#cloudSpaceSelect")).to_be_enabled()
                self.assertEqual(active, 2)
                requests.clear()
                second.evaluate("async () => (await import('/frontend/core/api.js')).api('summary')")
                self.assertIn(("2", "synthetic-token"), requests)
            finally:
                browser.close()

    def test_management_and_logout(self):
        html = (Path(__file__).resolve().parents[1] / "index.html").read_text(
            encoding="utf-8").replace("<html", '<html data-cloud="true"', 1)
        spaces = [{"id": 1, "kind": "personal", "name": "Personal"}]
        active = 1
        members = [{"id": 8, "email": "member@example.test"}]
        invitations = []
        calls = []

        def respond(route):
            nonlocal active
            request = route.request
            path = request.url.split("https://example.test", 1)[-1].split("?")[0]
            if serve_app_asset(route, path):
                return
            if path in ("/", "/login"):
                route.fulfill(content_type="text/html",
                              body=html if path == "/" else "<h1>Login</h1>")
                return
            body = request.post_data_json if request.method == "POST" else {}
            if request.method == "POST":
                self.assertEqual(request.headers.get("x-csrf-token"), "synthetic-token")
                calls.append((path, body))
            if path == "/session":
                result = {"authenticated": True, "csrf": "synthetic-token"}
            elif path == "/api/spaces" and request.method == "GET":
                result = {"active_space_id": active, "spaces": spaces}
            elif path == "/api/spaces":
                spaces.append({"id": 2, "kind": "shared", "name": body["name"]})
                result = {"id": 2}
            elif path == "/api/spaces/active":
                active = body["space_id"]
                result = {"active_space_id": active}
            elif path == "/api/spaces/members":
                result = {"role": "owner", "members": members, "invitations": invitations}
            elif path == "/api/spaces/invite":
                invitations.append({"email": body["email"], "expires": 9999999999})
                result = {"accepted": True}
            elif path == "/api/spaces/revoke":
                invitations.clear()
                result = {"completed": True}
            elif path == "/api/spaces/remove-member":
                members.clear()
                result = {"completed": True}
            elif path == "/logout":
                result = {"authenticated": False}
            elif path.startswith("/api/"):
                result = {"dates": [], "accounts": {}} if path == "/api/networth" else []
            else:
                route.fulfill(status=404, body="")
                return
            route.fulfill(content_type="application/json", body=json.dumps(result))

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                context = browser.new_context(service_workers="block")
                context.route("https://example.test/**", respond)
                context.route("https://cdn.jsdelivr.net/**", lambda route: route.abort())
                page = context.new_page()
                page.goto("https://example.test/")
                expect(page.locator("#cloudSpaceSelect")).to_have_value("1")
                page.wait_for_function("async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                page.get_by_role("button", name="Gestionar espacios").click()
                payload = '<img src=x onerror="window.syntheticXss=1">'
                page.locator("#cloudSpaceName").fill(payload)
                page.get_by_role("button", name="Crear espacio").click()
                expect(page.locator("#cloudSpaceSelect option[value='2']")).to_have_text(payload + " · Compartido")
                expect(page.locator("#cloudSpaceSelect img")).to_have_count(0)
                self.assertIsNone(page.evaluate("window.syntheticXss"))
                expect(page.locator("#cloudSpaceSelect")).to_have_value("1")
                page.wait_for_function("async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                page.locator("#cloudSpaceSelect").select_option("2")
                expect(page.locator("#cloudSpaceSelect")).to_have_value("2")
                expect(page.locator("#dashboardWorthValue")).to_be_visible()
                page.get_by_role("button", name="Gestionar espacios").click()
                expect(page.locator("#cloudMemberList")).to_contain_text("member@example.test")
                page.locator("#cloudInviteEmail").fill("guest@example.test")
                page.get_by_role("button", name="Enviar invitación").click()
                expect(page.locator("#cloudInvitationList")).to_contain_text("guest@example.test")
                page.wait_for_function("async () => !(await import('/frontend/features/spaces.js')).cloudMembershipBusy && (await import('/frontend/core/api.js')).cloudManagementPending === 0")
                page.get_by_role("button", name="Revocar invitación").click()
                page.locator("#cloudMemberConfirm").get_by_role("button", name="Cancelar").click()
                self.assertFalse(any(path == "/api/spaces/revoke" for path, _ in calls))
                page.get_by_role("button", name="Revocar invitación").click()
                page.locator("#cloudMemberConfirmYes").click()
                expect(page.locator("#cloudInvitationList")).not_to_contain_text("guest@example.test")
                page.wait_for_function("async () => !(await import('/frontend/features/spaces.js')).cloudMembershipBusy && (await import('/frontend/core/api.js')).cloudManagementPending === 0")
                page.get_by_role("button", name="Eliminar miembro").click()
                page.locator("#cloudMemberConfirmYes").click()
                expect(page.locator("#cloudMemberList")).not_to_contain_text("member@example.test")
                page.wait_for_function("async () => !(await import('/frontend/features/spaces.js')).cloudMembershipBusy && (await import('/frontend/core/api.js')).cloudManagementPending === 0 && (await import('/frontend/core/api.js')).cloudPending === 0")
                page.locator("#cloudLogout").click()
                page.wait_for_url("https://example.test/login")
                self.assertIn(("/logout", {}), calls)
                self.assertIn(("/api/spaces/remove-member", {"space_id": 2, "member_id": 8}), calls)
            finally:
                browser.close()

    def test_member_leaves_and_loses_access(self):
        html = (Path(__file__).resolve().parents[1] / "index.html").read_text(
            encoding="utf-8").replace("<html", '<html data-cloud="true"', 1)
        active = 2
        joined = True
        calls = []

        def respond(route):
            nonlocal active, joined
            request = route.request
            path = request.url.split("https://example.test", 1)[-1].split("?")[0]
            if serve_app_asset(route, path):
                return
            if path == "/":
                route.fulfill(content_type="text/html", body=html)
                return
            if path == "/session":
                result = {"authenticated": True, "csrf": "synthetic-token"}
            elif path == "/api/spaces":
                spaces = [{"id": 1, "kind": "personal", "name": "Personal"}]
                if joined:
                    spaces.append({"id": 2, "kind": "shared", "name": "Household"})
                result = {"active_space_id": active, "spaces": spaces}
            elif path == "/api/spaces/members":
                result = {"role": "member"}
            elif path == "/api/spaces/leave":
                self.assertEqual(request.headers.get("x-csrf-token"), "synthetic-token")
                calls.append(request.post_data_json)
                joined = False
                active = 1
                result = {"completed": True}
            elif path.startswith("/api/"):
                if not joined and request.headers.get("x-space-id") == "2":
                    route.fulfill(status=400, content_type="application/json",
                                  body=json.dumps({"error": "Space unavailable"}))
                    return
                result = {"dates": [], "accounts": {}} if path == "/api/networth" else []
            else:
                route.fulfill(status=404, body="")
                return
            route.fulfill(content_type="application/json", body=json.dumps(result))

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                context = browser.new_context(service_workers="block")
                context.route("https://example.test/**", respond)
                context.route("https://cdn.jsdelivr.net/**", lambda route: route.abort())
                stale = context.new_page()
                stale.goto("https://example.test/")
                expect(stale.locator("#cloudSpaceSelect")).to_have_value("2")
                stale.wait_for_function("async () => (await import('/frontend/core/api.js')).cloudPending === 0")
                page = context.new_page()
                page.goto("https://example.test/")
                expect(page.locator("#cloudSpaceSelect")).to_have_value("2")
                page.get_by_role("button", name="Gestionar espacios").click()
                expect(page.locator("#cloudLeave")).to_be_visible()
                expect(page.locator("#cloudInviteForm")).to_be_hidden()
                expect(page.get_by_role("button", name="Eliminar miembro")).to_have_count(0)
                page.locator("#cloudLeave").click()
                page.locator("#cloudMemberConfirm").get_by_role("button", name="Cancelar").click()
                self.assertEqual(calls, [])
                page.locator("#cloudLeave").click()
                page.locator("#cloudMemberConfirmYes").click()
                expect(page.locator("#cloudSpaceSelect")).to_have_value("1")
                expect(page.locator("#cloudSpaceSelect option[value='2']")).to_have_count(0)
                self.assertEqual(calls, [{"space_id": 2}])
                stale.evaluate("async () => (await import('/frontend/core/api.js')).api('summary').catch(() => null)")
                expect(stale.locator("#dashboardWorthValue")).to_have_count(0)
                expect(stale.get_by_text("El acceso al espacio ya no está disponible.")).to_be_visible()
            finally:
                browser.close()
