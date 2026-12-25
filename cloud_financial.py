"""Cloud financial API: explicit target, authorization and isolated storage."""
import hmac
from http.cookies import SimpleCookie, CookieError
import os
import re
import sqlite3

from app import financial_database
from cloud_auth import COOKIE
from cloud_config import cloud_database_path, authentication_database_path
from spaces import SpaceStore
from space_database import provision_space_database
from n26_import import handle_n26

N26_ROUTES = frozenset(("/api/n26/preview", "/api/n26/commit"))

GET_ROUTES = frozenset("/api/" + name for name in (
    "summary", "tx", "cats", "tags", "unassigned", "networth", "budget",
    "goal_allocation", "goal", "balance", "rule", "rec", "valuation"))
POST_ROUTES = frozenset("/api/" + name for name in (
    "tx", "assign_accounts", "import", "wipe", "budget", "balance", "rule",
    "apply_rules", "goal", "goal_add", "account_type", "valuation", "acct",
    "rec", "rename"))


def financial_route(method, path):
    return ((method == "GET" and path in GET_ROUTES)
            or (method == "POST" and path in POST_ROUTES | N26_ROUTES)
            or (method == "PUT" and re.fullmatch(r"/api/tx/[0-9]+", path))
            or (method == "DELETE" and re.fullmatch(
                r"/api/(tx|balance|rule|goal|rec|valuation)/[0-9]+", path)))


def handle_financial(request, environ, method, path):
    if not financial_route(method, path):
        return request.out({"error": "Unknown financial route"}, status=404)
    if environ.get("wsgi.url_scheme") != "https":
        return request.out({"error": "HTTPS required"}, status=403)
    if method != "GET" and environ.get("QUERY_STRING"):
        return request.out({"error": "Query parameters are not allowed for writes"}, status=400)
    if method != "GET":
        origin = os.environ.get("PRESUPUESTO_ORIGIN")
        if not origin or not origin.startswith("https://") or environ.get("HTTP_ORIGIN") != origin:
            return request.out({"error": "Invalid origin"}, status=403)
    try:
        raw_id = environ.get("HTTP_X_SPACE_ID", "")
        if not re.fullmatch(r"[1-9][0-9]{0,18}", raw_id):
            raise ValueError()
        space_id = int(raw_id)
        if space_id > 9223372036854775807:
            raise ValueError()
    except ValueError:
        return request.out({"error": "Explicit space ID required"}, status=400)
    if method in ("POST", "PUT"):
        if environ.get("CONTENT_TYPE", "").split(";")[0].strip() != "application/json":
            return request.out({"error": "JSON required"}, status=415)
        try:
            length = int(environ.get("CONTENT_LENGTH") or "0")
            if not 0 < length <= (8 * 1024 * 1024 if path == "/api/import" or path in N26_ROUTES else 65536):
                raise ValueError()
        except ValueError:
            return request.out({"error": "Invalid body length"}, status=400)
    if method in ("POST", "PUT"):
        try:
            request.body()
        except (ValueError, UnicodeError):
            return request.out({"error": "Invalid JSON request"}, status=400)
    try:
        cloud_path = cloud_database_path()
        auth_path = authentication_database_path(cloud_path)
        store = SpaceStore(auth_path)
        cookie = SimpleCookie()
        cookie.load(environ.get("HTTP_COOKIE", ""))
        token = cookie[COOKIE].value if COOKIE in cookie else None
        session = store.user_session(token)
        if not session:
            return request.out({"error": "Authentication required"}, status=401)
        supplied = environ.get("HTTP_X_CSRF_TOKEN", "")
        if not supplied.isascii() or not hmac.compare_digest(session[1], supplied):
            return request.out({"error": "Invalid CSRF token"}, status=403)
        with store.authorized_financial_space(token, space_id, require_shared=path in N26_ROUTES):
            database = provision_space_database(cloud_path, space_id)
            with financial_database(database):
                if path in N26_ROUTES:
                    return handle_n26(request, path)
                getattr(request, "do_" + method)()
    except (ValueError, CookieError):
        return request.out({"error": "Space or request unavailable"}, status=400)
    except (sqlite3.Error, OSError):
        return request.out({"error": "Financial service unavailable"}, status=503)
    except (KeyError, TypeError, OverflowError):
        return request.out({"error": "Invalid financial request"}, status=400)
