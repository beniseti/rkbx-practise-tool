"""Correo (opcional): solo para recuperar la contraseña. Sin SMTP configurado no se envía nada
y la contraseña la restablece el administrador (`python -m rkbx_cloud reset-password`)."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from .settings import Settings

log = logging.getLogger(__name__)


def enabled(s: Settings) -> bool:
    return bool(s.smtp_host and s.smtp_from)


def send(s: Settings, to: str, subject: str, body: str) -> bool:
    if not enabled(s):
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
            smtp.send_message(msg)
        return True
    except Exception:  # noqa: BLE001
        log.exception("No se pudo enviar el correo a %s", to)
        return False
