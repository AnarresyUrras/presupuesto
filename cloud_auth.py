"""Private authentication endpoints; financial routes remain disabled."""
import hmac
import os
from http.cookies import SimpleCookie, CookieError
import sqlite3
from auth import SESSION_SECONDS, new_token
from users import normalize_email
from account_tokens import AccountTokenStore
from spaces import SpaceStore
from invitations import InvitationStore, InvitationRateLimit
from account_mail import send_account_email
from cloud_config import cloud_database_path

COOKIE = "__Host-presupuesto"


def handle_auth(request, environ, method, path):
    try:
        return _handle_auth(request, environ, method, path)
    except (sqlite3.Error, OSError):
        return request.out({"error": "Authentication unavailable"}, status=503)


def _handle_auth(request, environ, method, path):
    if environ.get("wsgi.url_scheme") != "https":
        return request.out({"error": "HTTPS required"}, status=403)
    try:
        db_path = cloud_database_path()
        auth_path = db_path.with_name(db_path.name + ".auth.sqlite")
        if auth_path.resolve() == db_path.resolve():
            raise ValueError("Authentication configuration missing")
        if auth_path.is_symlink():
            raise ValueError("Invalid authentication database path")
        store = AccountTokenStore(auth_path)
    except (ValueError, OSError, sqlite3.Error):
        return request.out({"error": "Authentication unavailable"}, status=503)
    cookie = SimpleCookie()
    try:
        cookie.load(environ.get("HTTP_COOKIE", ""))
    except CookieError:
        cookie = SimpleCookie()
    token = cookie[COOKIE].value if COOKIE in cookie else None
    session = store.user_session(token)
    csrf = session[1] if session else None
    if path == "/session" and method == "GET":
        return request.out({"authenticated": bool(csrf), "csrf": csrf})
    if path == "/api/spaces" and method == "GET":
        if not session:
            return request.out({"error": "Authentication required"}, status=401)
        spaces = SpaceStore(auth_path)
        try:
            return request.out(spaces.session_spaces(token))
        except ValueError:
            return request.out({"error": "Session unavailable"}, status=401)
    if method != "POST":
        return request.out({"error": "Method not allowed"}, status=405)
    origin = os.environ.get("PRESUPUESTO_ORIGIN")
    if not origin or not origin.startswith("https://") or environ.get("HTTP_ORIGIN") != origin:
        return request.out({"error": "Invalid origin"}, status=403)
    if environ.get("CONTENT_TYPE", "").split(";")[0].strip() != "application/json":
        return request.out({"error": "JSON required"}, status=415)
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        if not 0 < length <= 8192:
            raise ValueError("Invalid length")
        body = request.body()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except (ValueError, UnicodeError):
        return request.out({"error": "Invalid request"}, status=400)
    if path in ("/api/spaces", "/api/spaces/active"):
        supplied = environ.get("HTTP_X_CSRF_TOKEN", "")
        if not csrf or not supplied.isascii() or not hmac.compare_digest(csrf, supplied):
            return request.out({"error": "Invalid session or CSRF token"}, status=403)
        spaces = SpaceStore(auth_path)
        try:
            if path == "/api/spaces":
                space_id = spaces.create_shared_space_for_session(token, body.get("name"))
                return request.out({"id": space_id}, status=201)
            spaces.select_space(token, body.get("space_id"))
            return request.out({"active_space_id": body["space_id"]})
        except ValueError:
            return request.out({"error": "Invalid space request"}, status=400)
    if path in ("/api/spaces/invite", "/api/spaces/accept", "/api/spaces/revoke", "/api/spaces/remove-member", "/api/spaces/leave", "/api/spaces/members"):
        supplied = environ.get("HTTP_X_CSRF_TOKEN", "")
        if not csrf or not supplied.isascii() or not hmac.compare_digest(csrf, supplied):
            return request.out({"error": "Invalid session or CSRF token"}, status=403)
        invitations = InvitationStore(auth_path)
        space_id = body.get("space_id")
        try:
            if path == "/api/spaces/members":
                return request.out(invitations.membership_details(token, space_id))
            if path == "/api/spaces/invite":
                email = normalize_email(body.get("email"))
                try:
                    invitation = invitations.issue_invitation(
                        token, space_id, email, address=environ.get("REMOTE_ADDR") or "unknown")
                except InvitationRateLimit:
                    return request.out({"error": "Too many attempts"}, status=429)
                try:
                    send_account_email(email, invitation, "invite")
                except (ValueError, RuntimeError):
                    return request.out({"error": "Invitation delivery unavailable"}, status=503)
                return request.out({"accepted": True}, status=202)
            if path == "/api/spaces/accept":
                return request.out({"id": invitations.accept_invitation(token, body.get("token"))})
            if path == "/api/spaces/revoke":
                invitations.revoke_invitation(token, space_id, body.get("email"))
            elif path == "/api/spaces/remove-member":
                invitations.remove_member(token, space_id, body.get("member_id"))
            elif path == "/api/spaces/leave":
                invitations.leave_space(token, space_id)
            return request.out({"completed": True})
        except ValueError:
            return request.out({"error": "Invalid membership request"}, status=400)
    try:
        rate_email = normalize_email(body.get("email"))
    except ValueError:
        rate_email = None
    address = environ.get("REMOTE_ADDR") or "unknown"
    if path == "/register":
        if os.environ.get("PRESUPUESTO_REGISTRATION_ENABLED") != "true":
            return request.out({"error": "Registration unavailable"}, status=403)
        if not store.reserve_account_attempt(path, address, rate_email if path in ("/register", "/login", "/forgot", "/resend") else None):
            return request.out({"error": "Too many attempts"}, status=429)
        try:
            email = normalize_email(body.get("email"))
        except ValueError:
            return request.out({"error": "Invalid email"}, status=400)
        try:
            user_id = store.register(email, new_token())
        except ValueError:
            user_id = None
        if user_id is not None:
            try:
                send_account_email(email, store.issue(user_id, "verify"), "verify")
            except (ValueError, RuntimeError):
                pass
        return request.out({"verification_required": True}, status=201)
    if path in ("/forgot", "/resend"):
        if not store.reserve_account_attempt(path, address, rate_email if path in ("/register", "/login", "/forgot", "/resend") else None):
            return request.out({"error": "Too many attempts"}, status=429)
        purpose = "reset" if path == "/forgot" else "verify"
        try:
            email = normalize_email(body.get("email"))
            with store.connection() as conn:
                row = conn.execute("SELECT id FROM users WHERE email = ? AND verified = ?",
                                   (email, int(purpose == "reset"))).fetchone()
            if row:
                send_account_email(email, store.issue(row[0], purpose), purpose)
        except (ValueError, RuntimeError):
            pass
        return request.out({"accepted": True})
    if path in ("/verify", "/reset"):
        if not store.reserve_account_attempt(path, address, rate_email if path in ("/register", "/login", "/forgot", "/resend") else None):
            return request.out({"error": "Too many attempts"}, status=429)
        purpose = "verify" if path == "/verify" else "reset"
        try:
            valid = store.consume(body.get("token"), purpose, body.get("password"))
        except ValueError:
            valid = False
        if not valid:
            return request.out({"error": "Invalid or expired request"}, status=400)
        return request.out({"completed": True})
    if path == "/login":
        if not store.reserve_account_attempt(path, address, rate_email if path in ("/register", "/login", "/forgot", "/resend") else None):
            return request.out({"error": "Too many attempts"}, status=429)
        credentials = store.login_session(body.get("email"), body.get("password"))
        if credentials is None:
            return request.out({"error": "Invalid credentials"}, status=401)
        store.revoke_user_session(token)
        token, csrf = credentials
        request.out({"authenticated": True, "csrf": csrf})
        request.response_headers.append(("Set-Cookie", f"{COOKIE}={token}; Path=/; Max-Age={SESSION_SECONDS}; Secure; HttpOnly; SameSite=Strict"))
    elif path == "/logout":
        supplied = environ.get("HTTP_X_CSRF_TOKEN", "")
        if not csrf or not supplied.isascii() or not hmac.compare_digest(csrf, supplied):
            return request.out({"error": "Invalid session or CSRF token"}, status=403)
        store.revoke_user_session(token)
        request.out({"authenticated": False})
        request.response_headers.append(("Set-Cookie", f"{COOKIE}=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict"))
    else:
        request.out({"error": "Method not allowed"}, status=405)
