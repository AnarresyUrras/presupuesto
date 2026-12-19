"""Browser contract tests with synthetic HTTP responses, not production data."""
import json
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright, expect


class SpaceUI(unittest.TestCase):
    def test_switch_and_pin_space_across_tabs(self):
        html = (Path(__file__).resolve().parents[1] / "index.html").read_text(
            encoding="utf-8").replace("<html", '<html data-cloud="true"', 1)
        active = 1
        requests = []

        def respond(route):
            nonlocal active
            request = route.request
            path = request.url.split("https://example.test", 1)[-1].split("?")[0]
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
                second.wait_for_function("cloudPending === 0")
                second.locator("#cloudSpaceSelect").select_option("2")
                expect(second.locator("#cloudSpaceSelect")).to_have_value("2")
                expect(second.locator("#dashboardWorthValue")).to_be_visible()
                self.assertEqual(active, 2)
                expect(first.locator("#cloudSpaceSelect")).to_have_value("1")
                requests.clear()
                first.evaluate("api('summary')")
                self.assertIn(("1", "synthetic-token"), requests)
                requests.clear()
                second.evaluate("api('summary')")
                self.assertIn(("2", "synthetic-token"), requests)
            finally:
                browser.close()
