import io
import json
import unittest
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

import app
from wsgi import application


class WSGITests(unittest.TestCase):
    def request(self, path, method="GET"):
        environ = {}
        setup_testing_defaults(environ)
        environ.update(PATH_INFO=path, REQUEST_METHOD=method,
                       CONTENT_LENGTH="0", **{"wsgi.input": io.BytesIO()})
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

    def test_financial_access_is_disabled(self):
        with patch.object(app, "db", side_effect=AssertionError("Database accessed")):
            for method in ("GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS"):
                for path in ("/", "/api/summary", "/api/tx", "/api/wipe", "/api/tx/1"):
                    with self.subTest(method=method, path=path):
                        response = self.request(path, method)
                        self.assertEqual(response["status"], "503 Service Unavailable")
                        self.assertEqual(response["headers"]["Cache-Control"], "no-store")
