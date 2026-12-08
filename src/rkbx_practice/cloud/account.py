"""Cuenta obligatoria para usar la app (decisión del usuario, diciembre 2026).

Antes de abrir la ventana principal se comprueba la cuenta de la nube (``cloud.url``):

- Sin ``cloud.url`` (copias de desarrollo sin servidor) o con ``RKBX_NO_LOGIN=1``: no se pide cuenta.
- Sin token guardado: hay que entrar (o crear la cuenta y confirmar el correo).
- Con token: se llama a ``/api/v1/me`` con un tiempo de espera corto.
  - Responde: se guarda la hora (``last_check``) y se entra.
  - 401 (token revocado o caducado): se olvida el token y hay que entrar otra vez.
  - Sin red o servidor caído: se entra igual si la última comprobación correcta tiene menos de
    ``OFFLINE_GRACE_DAYS`` (30) días, con un aviso discreto «sin conexión»; si no, hay que entrar.

Solo se usa al abrir la ventana (comando ``ui``): la CLI y los tests no hacen red por esto.
Lógica sin Qt, para poder probarla.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Callable

from .client import CloudClient, CloudError, Credentials, credentials_for

OFFLINE_GRACE_DAYS = 30
CHECK_TIMEOUT_S = 6.0

OK, OFFLINE, LOGIN = "ok", "offline", "login"


@dataclass
class AccountCheck:
    status: str                 # ok | offline | login
    account: dict | None = None
    message: str = ""           # por qué hay que entrar (en español; la ventana lo traduce)
    error: str = ""             # error de red (sin conexión)


def server_url(cfg) -> str:
    return (cfg.cloud.url or "").strip().rstrip("/")


def login_required(cfg, environ=None) -> bool:
    """¿Hay que tener cuenta para abrir la ventana?"""
    env = os.environ if environ is None else environ
    if str(env.get("RKBX_NO_LOGIN", "")).strip().lower() in ("1", "true", "yes", "si", "sí"):
        return False
    return bool(server_url(cfg))


def check_account(cfg, creds: Credentials | None = None, *, now: float | None = None,
                  client_factory: Callable[..., CloudClient] | None = None) -> AccountCheck:
    """Decide si se puede entrar sin pedir la contraseña. Actualiza y guarda las credenciales."""
    creds = creds or credentials_for(cfg)
    now = time.time() if now is None else now
    url = server_url(cfg)
    if not creds.token or not url:
        return AccountCheck(LOGIN)
    if (creds.url or "").rstrip("/") not in ("", url):
        # El token es de otro servidor: no vale aquí.
        return AccountCheck(LOGIN, message="Entra con tu cuenta para seguir.")
    factory = client_factory or CloudClient
    client = factory(url, creds.token, language=getattr(cfg.ui, "language", "es"), timeout=CHECK_TIMEOUT_S)
    try:
        acc = client.me()
    except CloudError as exc:
        if exc.status in (401, 403):
            creds.token = None
            _save(creds)
            return AccountCheck(LOGIN, message="Tu sesión ha caducado o se cerró desde la web. Vuelve a entrar.")
        # Sin red o servidor caído (status None o 5xx): vale la última comprobación correcta.
        if exc.status is None or exc.status >= 500 or exc.status == 429:
            if creds.last_check is not None and 0 <= now - creds.last_check < OFFLINE_GRACE_DAYS * 86400:
                return AccountCheck(OFFLINE, error=str(exc))
            return AccountCheck(LOGIN, error=str(exc),
                                message="Hace más de 30 días que no se comprueba tu cuenta. "
                                        "Conéctate a internet y entra para seguir.")
        return AccountCheck(LOGIN, error=str(exc), message=str(exc))
    creds.url = url
    creds.email = acc.get("email") or creds.email
    creds.last_check = now
    creds.is_admin = acc.get("is_admin") is True
    creds.is_calibrator = acc.get("is_calibrator") is True
    _save(creds)
    return AccountCheck(OK, account=acc)


def remember_login(creds: Credentials, url: str, email: str, token: str, now: float | None = None,
                   account: dict | None = None) -> None:
    """Guarda el token tras entrar con éxito (cuenta comprobada ahora)."""
    creds.url, creds.email, creds.token = url.rstrip("/"), email, token
    creds.last_check = time.time() if now is None else now
    creds.is_admin = (account or {}).get("is_admin") is True
    creds.is_calibrator = (account or {}).get("is_calibrator") is True
    _save(creds)


def forget_login(creds: Credentials) -> None:
    creds.token = None
    creds.last_check = None
    creds.is_admin = False
    creds.is_calibrator = False
    _save(creds)


def can_calibrate(cfg, creds: Credentials | None = None, environ=None) -> bool:
    """«Calibrar Rekordbox» para administradores y calibradores (decisión del usuario, diciembre 2026). Sin cuenta
    obligatoria (desarrollo, `RKBX_NO_LOGIN`) se ve siempre; sin red vale lo recordado de la última vez."""
    if not login_required(cfg, environ):
        return True
    creds = creds or credentials_for(cfg)
    return bool(creds.token) and (creds.is_admin or creds.is_calibrator)


def should_submit_offsets(cfg, creds: Credentials | None = None, environ=None) -> bool:
    """Tras calibrar, un calibrador (no administrador) envía la tabla para revisión."""
    if not login_required(cfg, environ):
        return False
    creds = creds or credentials_for(cfg)
    return bool(creds.token) and creds.is_calibrator and not creds.is_admin


def offline_days_left(creds: Credentials, now: float | None = None) -> int:
    if creds.last_check is None:
        return 0
    now = time.time() if now is None else now
    return max(0, int(OFFLINE_GRACE_DAYS - (now - creds.last_check) / 86400))


def _save(creds: Credentials) -> None:
    try:
        creds.save()
    except OSError:
        pass
