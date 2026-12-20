import io
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

import app
from wsgi import application
from frontend_assets import FRONTEND_STATIC


class WSGITests(unittest.TestCase):
    def request(self, path, method="GET", scheme="http"):
        environ = {}
        setup_testing_defaults(environ)
        environ.update(PATH_INFO=path, REQUEST_METHOD=method,
                       CONTENT_LENGTH="0", **{"wsgi.input": io.BytesIO(), "wsgi.url_scheme": scheme})
        result = {}

        def start_response(status, headers, exc_info=None):
            result.update(status=status, headers=dict(headers))
            return lambda data: None

        response = validator(application)(environ, start_response)
        try:
            result["body"] = b"".join(response)
        finally:
            response.close()
        return result

    def test_health_and_manifest_without_database(self):
        with patch.object(app, "db", side_effect=AssertionError("Database accessed")):
            health = self.request("/health")
            self.assertEqual(health["status"], "200 OK")
            self.assertEqual(json.loads(health["body"])["financial_access"], "disabled")
            manifest = self.request("/manifest.webmanifest")
            self.assertEqual(manifest["status"], "200 OK")
            self.assertEqual(json.loads(manifest["body"])["display"], "standalone")
            self.assertEqual(manifest["headers"]["Cache-Control"], "no-store")

    def test_local_chartjs_without_database(self):
        expected = (Path(app.BASE) / "vendor/chartjs/chart.umd.js").read_bytes()
        with patch.dict("os.environ", {"PRESUPUESTO_FINANCIAL_ENABLED": "false"}), \
                patch.object(app, "db", side_effect=AssertionError("Database accessed")):
            response = self.request("/vendor/chartjs/chart.umd.js", scheme="https")
            self.assertEqual(response["status"], "200 OK")
            self.assertEqual(response["headers"]["Content-Type"], "application/javascript")
            self.assertEqual(response["headers"]["Cache-Control"], "no-store")
            self.assertEqual(response["body"], expected)
            self.assertIn(b"Chart.js v4.4.1", expected)
            self.assertEqual(self.request("/vendor/chartjs/LICENSE.md", scheme="https")["status"],
                             "503 Service Unavailable")

    def test_account_pages_have_unique_script_nonces(self):
        nonces = set()
        for path in ("/login", "/forgot", "/resend", "/verify", "/reset", "/invite"):
            for _ in range(2):
                with self.subTest(path=path):
                    response = self.request(path, scheme="https")
                    self.assertEqual(response["status"], "200 OK")
                    policy = response["headers"]["Content-Security-Policy"]
                    match = re.search(r"script-src 'nonce-([A-Za-z0-9_-]+)';", policy)
                    self.assertIsNotNone(match)
                    nonce = match.group(1)
                    self.assertNotIn(nonce, nonces)
                    nonces.add(nonce)
                    scripts = re.findall(rb"<script[^>]*>", response["body"])
                    self.assertEqual(scripts, [f'<script nonce="{nonce}">'.encode()])
                    self.assertIn("default-src 'none'", policy)
                    self.assertIn("img-src 'self'", [part.strip() for part in policy.split(";")])
                    self.assertIn("frame-ancestors 'none'", policy)
                    self.assertEqual(response["headers"]["Cache-Control"], "no-store")

    def test_login_icon_is_served_without_database(self):
        with patch.object(app, "db", side_effect=AssertionError("Database accessed")):
            login = self.request("/login", scheme="https")
            self.assertIn(b'src="/icon-192.png"', login["body"])
            icon = self.request("/icon-192.png", scheme="https")
            self.assertEqual(icon["status"], "200 OK")
            self.assertEqual(icon["headers"]["Content-Type"], "image/png")
            self.assertEqual(icon["body"], (Path(app.BASE) / "icon-192.png").read_bytes())

    def test_financial_page_uses_only_same_origin_external_scripts(self):
        with patch.dict("os.environ", {
            "PRESUPUESTO_FINANCIAL_ENABLED": "true",
            "PRESUPUESTO_UI_ENABLED": "true",
        }), patch.object(app, "db", side_effect=AssertionError("Database accessed")):
            response = self.request("/", scheme="https")
            self.assertEqual(response["status"], "200 OK")
            policy = response["headers"]["Content-Security-Policy"]
            self.assertIn("script-src 'self';", policy)
            self.assertNotIn("'unsafe-eval'", policy)
            self.assertNotIn("'unsafe-inline'", next(
                part for part in policy.split(";") if part.strip().startswith("script-src")
            ))
            self.assertIn("style-src 'self' 'unsafe-inline';", policy)
            self.assertIn("frame-ancestors 'none'", policy)
            self.assertEqual(response["headers"]["Cache-Control"], "no-store")
            self.assertEqual(re.findall(rb"<script[^>]*>", response["body"]), [
                b'<script src="/vendor/chartjs/chart.umd.js">',
                b'<script type="module" src="/frontend/app.js">',
            ])
            self.assertNotIn(b"<style>", response["body"])
            self.assertIn(b'href="/frontend/styles.css"', response["body"])
            self.assertNotRegex(response["body"], rb"\son[a-z]+\s*=")

    def test_application_assets_are_explicit_and_never_access_database(self):
        root = Path(app.BASE)
        expected = {"/" + path.relative_to(root).as_posix()
                    for path in (root / "frontend").rglob("*") if path.is_file()}
        self.assertEqual(set(FRONTEND_STATIC), expected)
        with patch.dict("os.environ", {"PRESUPUESTO_FINANCIAL_ENABLED": "false"}), \
                patch.object(app, "db", side_effect=AssertionError("Database accessed")):
            for path, (filename, mime) in FRONTEND_STATIC.items():
                with self.subTest(path=path):
                    response = self.request(path, scheme="https")
                    self.assertEqual(response["status"], "200 OK")
                    self.assertEqual(response["headers"]["Content-Type"], mime)
                    self.assertEqual(response["headers"]["Cache-Control"], "no-store")
                    self.assertEqual(response["body"], (root / filename).read_bytes())
            for path in ("/frontend/", "/frontend/unknown.js", "/frontend/../app.py",
                         "/frontend/../presupuesto.db", "/frontend_assets.py"):
                self.assertEqual(self.request(path, scheme="https")["status"],
                                 "503 Service Unavailable")

    def test_financial_access_is_disabled(self):
        with patch.object(app, "db", side_effect=AssertionError("Database accessed")):
            for method in ("GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS"):
                for path in ("/", "/api/summary", "/api/tx", "/api/wipe", "/api/tx/1"):
                    with self.subTest(method=method, path=path):
                        response = self.request(path, method)
                        self.assertEqual(response["status"], "503 Service Unavailable")
                        self.assertEqual(response["headers"]["Cache-Control"], "no-store")

    def test_cloud_ui_requires_both_flags_and_https(self):
        with patch.object(app, "db", side_effect=AssertionError("Database accessed")):
            for financial, ui in (("false", "false"), ("true", "false"), ("false", "true")):
                with self.subTest(financial=financial, ui=ui), patch.dict("os.environ", {
                    "PRESUPUESTO_FINANCIAL_ENABLED": financial,
                    "PRESUPUESTO_UI_ENABLED": ui,
                }):
                    self.assertEqual(self.request("/", scheme="https")["status"],
                                     "503 Service Unavailable")
            with patch.dict("os.environ", {
                "PRESUPUESTO_FINANCIAL_ENABLED": "true",
                "PRESUPUESTO_UI_ENABLED": "true",
            }):
                self.assertEqual(self.request("/")["status"], "403 Forbidden")
                response = self.request("/", scheme="https")
                self.assertEqual(response["status"], "200 OK")
                self.assertIn(b'<html data-cloud="true"', response["body"])
                self.assertEqual(response["headers"]["Cache-Control"], "no-store")
                self.assertIn("text/html", response["headers"]["Content-Type"])

    def test_replacement_response_discards_previous_output(self):
        def late_failure(request, environ, method, path):
            request.out({"private": "synthetic financial data"})
            request.send_header("X-Previous-Response", "discard")
            request.out({"error": "Financial service unavailable"}, status=503)

        with patch.dict("os.environ", {"PRESUPUESTO_FINANCIAL_ENABLED": "true"}), \
                patch("wsgi.handle_financial", side_effect=late_failure):
            response = self.request("/api/summary", scheme="https")
        self.assertEqual(response["status"], "503 Service Unavailable")
        self.assertEqual(json.loads(response["body"]),
                         {"error": "Financial service unavailable"})
        self.assertNotIn("X-Previous-Response", response["headers"])
        self.assertEqual(response["headers"]["Cache-Control"], "no-store")
