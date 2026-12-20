"""Cloud entry point with opt-in isolated financial API."""
import os
import json
import math
import secrets
from http import HTTPStatus
from io import BytesIO
from app import RequestHandlers, BASE
from pathlib import Path
from cloud_auth import handle_auth
from cloud_financial import financial_route, handle_financial


class WSGIRequest(RequestHandlers):
    """Adapt shared handlers to a WSGI response."""

    def __init__(self, environ):
        self.path = environ.get("PATH_INFO", "/")
        if environ.get("QUERY_STRING"):
            self.path += "?" + environ["QUERY_STRING"]
        self.headers = {"Content-Length": environ.get("CONTENT_LENGTH") or "0"}
        self.rfile = environ["wsgi.input"]
        self.wfile = BytesIO()
        self.status = 500
        self.response_headers = []

    def body(self):
        if hasattr(self, "_parsed_body"):
            return self._parsed_body
        def reject_constant(value):
            raise ValueError("Non-finite JSON number")
        def finite_float(value):
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("Non-finite JSON number")
            return number
        length = int(self.headers["Content-Length"])
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError("Incomplete request body")
        try:
            body = json.loads(raw.decode("utf-8"), parse_constant=reject_constant,
                              parse_float=finite_float)
        except RecursionError:
            raise ValueError("JSON nesting too deep") from None
        if not isinstance(body, dict):
            raise ValueError("JSON object required")
        # Bound container nesting independently of the Python recursion limit.
        def check_depth(value, depth=1):
            if isinstance(value, (dict, list)):
                if depth > 32:
                    raise ValueError("JSON nesting too deep")
                for child in (value.values() if isinstance(value, dict) else value):
                    check_depth(child, depth + 1)
        check_depth(body)
        self._parsed_body = body
        return body

    def send_response(self, status):
        # A replacement response must discard any previously buffered output.
        self.wfile = BytesIO()
        self.response_headers.clear()
        self.status = status

    def send_header(self, name, value):
        self.response_headers.append((name, value))

    def end_headers(self):
        pass


PUBLIC_STATIC = frozenset({
    "/vendor/chartjs/chart.umd.js",
    "/frontend/styles.css",
    "/manifest.webmanifest", "/icon.svg", "/icon-192.png", "/icon-512.png",
    "/screenshot-mobile.png", "/screenshot-desktop.png", "/offline.html", "/sw.js",
})


def serve_account_page(request, filename):
    nonce = secrets.token_urlsafe(24)
    page = (Path(BASE) / filename).read_text(encoding="utf-8")
    page = page.replace("<script>", f'<script nonce="{nonce}">')
    request.out(page.encode("utf-8"), "text/html; charset=utf-8")
    request.send_header(
        "Content-Security-Policy",
        f"default-src 'none'; script-src 'nonce-{nonce}'; "
        "style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )


def application(environ, start_response):
    request = WSGIRequest(environ)
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/")
    enabled = os.environ.get("PRESUPUESTO_FINANCIAL_ENABLED") == "true"
    if method == "GET" and path == "/health":
        request.out({"status": "ok", "financial_access": "enabled" if enabled else "disabled"})
    elif method == "GET" and path in PUBLIC_STATIC:
        request.do_GET()
    elif method == "GET" and path in ("/forgot", "/resend", "/verify", "/reset"):
        if environ.get("wsgi.url_scheme") != "https":
            request.out({"error": "HTTPS required"}, status=403)
        else:
            serve_account_page(request, "account_action.html")
    elif method == "GET" and path == "/invite":
        if environ.get("wsgi.url_scheme") != "https":
            request.out({"error": "HTTPS required"}, status=403)
        else:
            serve_account_page(request, "invite.html")
    elif method == "GET" and path == "/login":
        if environ.get("wsgi.url_scheme") != "https":
            request.out({"error": "HTTPS required"}, status=403)
        else:
            serve_account_page(request, "login.html")
    elif path in ("/login", "/logout", "/session", "/register", "/forgot", "/resend", "/verify", "/reset", "/api/spaces", "/api/spaces/active", "/api/spaces/invite", "/api/spaces/accept", "/api/spaces/revoke", "/api/spaces/remove-member", "/api/spaces/leave", "/api/spaces/members"):
        handle_auth(request, environ, method, path)
    elif method == "GET" and path == "/" and enabled and os.environ.get("PRESUPUESTO_UI_ENABLED") == "true":
        if environ.get("wsgi.url_scheme") != "https":
            request.out({"error": "HTTPS required"}, status=403)
        else:
            page = (Path(BASE) / "index.html").read_text(encoding="utf-8")
            page = page.replace("<html", '<html data-cloud="true"', 1)
            nonce = secrets.token_urlsafe(24)
            page = page.replace("<script>", f'<script nonce="{nonce}">')
            request.out(page.encode("utf-8"), "text/html; charset=utf-8")
            request.send_header(
                "Content-Security-Policy",
                f"default-src 'none'; script-src 'self' 'nonce-{nonce}'; "
                "style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
                "manifest-src 'self'; worker-src 'self'; base-uri 'none'; "
                "form-action 'self'; frame-ancestors 'none'"
            )
    elif enabled and financial_route(method, path):
        handle_financial(request, environ, method, path)
    else:
        request.out({"error": "Cloud access is disabled or route unavailable."}, status=503)
    start_response(
        f"{request.status} {HTTPStatus(request.status).phrase}",
        request.response_headers,
    )
    return [request.wfile.getvalue()]
