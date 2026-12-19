"""Cloud entry point. Financial routes remain disabled until authentication lands."""
from http import HTTPStatus
from io import BytesIO
from app import RequestHandlers, BASE
from pathlib import Path
from cloud_auth import handle_auth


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

    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.response_headers.append((name, value))

    def end_headers(self):
        pass


PUBLIC_STATIC = frozenset({
    "/manifest.webmanifest", "/icon.svg", "/icon-192.png", "/icon-512.png",
    "/screenshot-mobile.png", "/screenshot-desktop.png", "/offline.html", "/sw.js",
})


def application(environ, start_response):
    request = WSGIRequest(environ)
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/")
    if method == "GET" and path == "/health":
        request.out({"status": "ok", "financial_access": "disabled"})
    elif method == "GET" and path in PUBLIC_STATIC:
        request.do_GET()
    elif method == "GET" and path in ("/forgot", "/resend", "/verify", "/reset"):
        if environ.get("wsgi.url_scheme") != "https":
            request.out({"error": "HTTPS required"}, status=403)
        else:
            request.out((Path(BASE) / "account_action.html").read_bytes(), "text/html; charset=utf-8")
    elif method == "GET" and path == "/invite":
        if environ.get("wsgi.url_scheme") != "https":
            request.out({"error": "HTTPS required"}, status=403)
        else:
            request.out((Path(BASE) / "invite.html").read_bytes(), "text/html; charset=utf-8")
    elif method == "GET" and path == "/login":
        if environ.get("wsgi.url_scheme") != "https":
            request.out({"error": "HTTPS required"}, status=403)
        else:
            request.out((Path(BASE) / "login.html").read_bytes(), "text/html; charset=utf-8")
    elif path in ("/login", "/logout", "/session", "/register", "/forgot", "/resend", "/verify", "/reset", "/api/spaces", "/api/spaces/active", "/api/spaces/invite", "/api/spaces/accept", "/api/spaces/revoke", "/api/spaces/remove-member", "/api/spaces/leave", "/api/spaces/members"):
        handle_auth(request, environ, method, path)
    else:
        request.out({"error": "Cloud access is disabled pending authentication."}, status=503)
    start_response(
        f"{request.status} {HTTPStatus(request.status).phrase}",
        request.response_headers,
    )
    return [request.wfile.getvalue()]
