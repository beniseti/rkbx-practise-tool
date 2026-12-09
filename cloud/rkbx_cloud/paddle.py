"""Paddle Billing: firma de los webhooks, llamadas a la API y portal del cliente.

Paddle hace de vendedor (merchant of record): cobra, emite la factura y declara el IVA de cada
país. Aquí solo se recibe el estado de las suscripciones y se calcula el plan de cada usuario.
La configuración de la cuenta (producto, precios, avisos) la hace `paddle_setup.py`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

log = logging.getLogger(__name__)

ACTIVE_STATUSES = {"active", "trialing", "past_due"}   # past_due: Paddle sigue reintentando el cobro
SIGNATURE_TOLERANCE_S = 300


def api_base(env: str) -> str:
    return "https://api.paddle.com" if env == "production" else "https://sandbox-api.paddle.com"


def env_of_key(value: str | None) -> str | None:
    """Entorno que indica el prefijo de una clave (API key o client-side token), si lo indica."""
    if not value:
        return None
    if value.startswith(("pdl_sdbx_", "test_")):
        return "sandbox"
    if value.startswith(("pdl_live_", "live_")):
        return "production"
    return None


class PaddleError(Exception):
    def __init__(self, status: int, message: str, code: str | None = None):
        super().__init__(message)
        self.status, self.code = status, code


def request(env: str, api_key: str, method: str, path: str, body: dict | None = None,
            params: dict | None = None, opener=urllib.request.urlopen) -> dict:
    """Llamada a la API de Paddle; un error de Paddle se convierte en `PaddleError` con su detalle."""
    base = api_base(env)
    url = path if path.startswith(base + "/") else base + path
    if not url.startswith(base + "/"):
        raise ValueError(f"Dirección fuera de la API de Paddle: {path}")   # nunca enviar la clave a otro sitio
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                 method=method,
                                 headers={"Authorization": f"Bearer {api_key}",
                                          "Content-Type": "application/json",
                                          "Accept": "application/json"})
    try:
        with opener(req, timeout=20) as res:
            raw = res.read().decode()
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode()).get("error") or {}
        except (ValueError, AttributeError):
            err = {}
        detail = err.get("detail") or str(e.reason or e.code)
        fields = "; ".join(f"{x.get('field')}: {x.get('message')}" for x in err.get("errors") or [])
        raise PaddleError(e.code, detail + (f" ({fields})" if fields else ""), err.get("code")) from None
    return json.loads(raw) if raw.strip() else {}


def list_all(env: str, api_key: str, path: str, params: dict | None = None,
             opener=urllib.request.urlopen) -> list[dict]:
    """Todas las páginas de un listado (`meta.pagination.next`)."""
    out: list[dict] = []
    url, query = path, dict(params or {})
    for _ in range(100):
        data = request(env, api_key, "GET", url, params=query or None, opener=opener)
        out += data.get("data") or []
        pag = (data.get("meta") or {}).get("pagination") or {}
        if not pag.get("has_more") or not pag.get("next"):
            break
        url, query = pag["next"], None
    return out


def verify_signature(secret: str, header: str | None, raw_body: bytes,
                     now: float | None = None) -> bool:
    """Cabecera `Paddle-Signature: ts=…;h1=…` = HMAC-SHA256 de `ts:cuerpo` con el secreto."""
    if not secret or not header:
        return False
    parts = dict(p.split("=", 1) for p in header.split(";") if "=" in p)
    ts, h1 = parts.get("ts"), parts.get("h1")
    if not ts or not h1:
        return False
    try:
        if abs((now or time.time()) - int(ts)) > SIGNATURE_TOLERANCE_S:
            return False
    except ValueError:
        return False
    expected = hmac.new(secret.encode(), ts.encode() + b":" + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, h1)


def sign_for_tests(secret: str, raw_body: bytes, ts: int | None = None) -> str:
    ts = int(ts or time.time())
    h1 = hmac.new(secret.encode(), str(ts).encode() + b":" + raw_body, hashlib.sha256).hexdigest()
    return f"ts={ts};h1={h1}"


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def portal_url(env: str, api_key: str, customer_id: str, subscription_ids: list[str],
               opener=urllib.request.urlopen) -> str | None:
    """Enlace al portal de Paddle donde el cliente cambia el método de pago o cancela."""
    data = request(env, api_key, "POST", f"/customers/{customer_id}/portal-sessions",
                   {"subscription_ids": subscription_ids}, opener=opener)
    return ((data.get("data") or {}).get("urls") or {}).get("general", {}).get("overview")


def change_plan(env: str, api_key: str, subscription_id: str, price_id: str,
                opener=urllib.request.urlopen) -> dict:
    """Cambia el precio de una suscripción activa (subir o bajar de Normal a Pro), prorrateado."""
    path = f"/subscriptions/{subscription_id}"
    current = (request(env, api_key, "GET", path, opener=opener).get("data") or {})
    if current.get("scheduled_change"):
        # Paddle no deja cambiar los precios con una cancelación programada: se quita antes
        request(env, api_key, "PATCH", path, {"scheduled_change": None}, opener=opener)
    return request(env, api_key, "PATCH", path,
                   {"items": [{"price_id": price_id, "quantity": 1}],
                    "proration_billing_mode": "prorated_immediately"}, opener=opener)
