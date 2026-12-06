"""Paddle Billing: firma de los webhooks y portal del cliente (gestionar o cancelar la suscripción).

Paddle hace de vendedor (merchant of record): cobra, emite la factura y declara el IVA de cada
país. Aquí solo se recibe el estado de las suscripciones y se calcula el plan de cada usuario.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import urllib.request
from datetime import datetime

log = logging.getLogger(__name__)

ACTIVE_STATUSES = {"active", "trialing", "past_due"}   # past_due: Paddle sigue reintentando el cobro
SIGNATURE_TOLERANCE_S = 300


def api_base(env: str) -> str:
    return "https://api.paddle.com" if env == "production" else "https://sandbox-api.paddle.com"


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
    body = json.dumps({"subscription_ids": subscription_ids}).encode()
    req = urllib.request.Request(f"{api_base(env)}/customers/{customer_id}/portal-sessions",
                                 data=body, method="POST",
                                 headers={"Authorization": f"Bearer {api_key}",
                                          "Content-Type": "application/json"})
    with opener(req, timeout=15) as res:
        data = json.loads(res.read().decode())
    return ((data.get("data") or {}).get("urls") or {}).get("general", {}).get("overview")


def change_plan(env: str, api_key: str, subscription_id: str, price_id: str,
                opener=urllib.request.urlopen) -> dict:
    """Cambia el precio de una suscripción activa (subir o bajar de Normal a Pro), prorrateado."""
    body = json.dumps({"items": [{"price_id": price_id, "quantity": 1}],
                       "proration_billing_mode": "prorated_immediately"}).encode()
    req = urllib.request.Request(f"{api_base(env)}/subscriptions/{subscription_id}", data=body,
                                 method="PATCH",
                                 headers={"Authorization": f"Bearer {api_key}",
                                          "Content-Type": "application/json"})
    with opener(req, timeout=15) as res:
        return json.loads(res.read().decode())
