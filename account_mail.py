"""Transactional account email via the Resend HTTPS API."""
import json
import logging
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"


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
    else:
        raise ValueError("Invalid purpose")
    link = origin.rstrip("/") + path + "#" + urlencode({"token": token})
    payload = {"from": sender, "to": [email], "subject": subject,
               "text": message + "\n\n" + link + "\n\nSi no solicitaste este correo, puedes ignorarlo."}
    request = Request(RESEND_URL, data=json.dumps(payload).encode("utf-8"),
                      headers={"Authorization": "Bearer " + key,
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
