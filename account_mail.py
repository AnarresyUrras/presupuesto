"""Transactional account email via the Brevo HTTPS API."""
import json
import logging
import os
from urllib.request import Request, HTTPRedirectHandler, build_opener
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit

logger = logging.getLogger(__name__)

BREVO_URL = "https://api.brevo.com/v3/smtp/email"


class NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, timeout):
    return build_opener(NoRedirectHandler()).open(request, timeout=timeout)


def send_account_email(email, token, purpose):
    key = os.environ.get("PRESUPUESTO_MAIL_API_KEY")
    sender = os.environ.get("PRESUPUESTO_MAIL_FROM")
    origin = os.environ.get("PRESUPUESTO_ORIGIN", "")
    parsed = urlsplit(origin)
    if not key or not sender or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        logger.warning("Account mail configuration unavailable")
        raise ValueError("Mail configuration unavailable")
    if purpose == "verify":
        subject = "Verifica tu correo en Presupuesto"
        message = "Verifica tu dirección de correo. El enlace caduca en 24 horas."
        path = "/verify"
    elif purpose == "reset":
        subject = "Restablece tu contraseña de Presupuesto"
        message = "Restablece tu contraseña. El enlace caduca en 30 minutos."
        path = "/reset"
    elif purpose == "invite":
        subject = "Te han invitado a un espacio compartido en Presupuesto"
        message = ("Has recibido una invitación a un espacio compartido. "
                   "Inicia sesión con esta dirección de correo o verifica una cuenta nueva "
                   "antes de aceptar. El enlace caduca en siete días.")
        path = "/invite"
    else:
        raise ValueError("Invalid purpose")
    link = origin.rstrip("/") + path + "#" + urlencode({"token": token})
    payload = {"sender": {"name": "Presupuesto", "email": sender}, "to": [{"email": email}], "subject": subject,
               "textContent": message + "\n\n" + link + "\n\nSi no solicitaste este correo, puedes ignorarlo."}
    request = Request(BREVO_URL, data=json.dumps(payload).encode("utf-8"),
                      headers={"api-key": key,
                               "Accept": "application/json",
                               "Content-Type": "application/json",
                               "User-Agent": "Presupuesto/1.0"}, method="POST")
    try:
        with urlopen(request, timeout=10) as response:
            if not 200 <= response.status < 300:
                logger.warning("Account mail rejected: status=%s", response.status)
                raise RuntimeError("Mail delivery unavailable")
    except HTTPError as error:
        logger.warning("Account mail rejected: status=%s", error.code)
        raise RuntimeError("Mail delivery unavailable") from None
    except (URLError, OSError):
        logger.warning("Account mail transport failure")
        raise RuntimeError("Mail delivery unavailable") from None
