"""Configurar la cuenta de Paddle con su API (`python -m rkbx_cloud paddle check|setup`).

`check` solo comprueba; `setup` crea lo que falte y nunca cambia ni archiva lo que ya existe:

- Producto «<BRAND_NAME> Cloud» (marcado con `custom_data.app`).
- Un precio mensual en euros por plan de pago, con el importe de `PRICE_*_EUR`, **IVA incluido**
  (`tax_mode: internal`) y cantidad 1 (marcado con `custom_data.plan`). Si en `.env` hay un precio
  con otro importe, se crea uno nuevo: el antiguo sigue valiendo para quien ya pagaba con él
  (`plans.plan_for_price` reconoce la marca).
- Destino de avisos `BASE_URL/api/paddle/webhook` con los eventos `subscription.*`; su secreto
  es `PADDLE_WEBHOOK_SECRET`.

Lo que la API no permite (client-side token, enlace de pago por defecto, aprobación del dominio,
verificación de la cuenta) se indica como pasos a mano.
"""

from __future__ import annotations

import ipaddress
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import paddle
from .paddle import PaddleError
from .plans import APP_TAG, FREE, ORDER, check_pricing, plans
from .settings import Settings

SUBSCRIPTION_EVENTS = ("subscription.created", "subscription.updated", "subscription.activated",
                       "subscription.canceled", "subscription.past_due", "subscription.paused",
                       "subscription.resumed", "subscription.trialing", "subscription.imported")
REQUIRED_EVENTS = ("subscription.created", "subscription.updated", "subscription.canceled")
ENV_KEYS = {"normal": "PADDLE_PRICE_NORMAL", "pro": "PADDLE_PRICE_PRO"}
PERMISSIONS_HINT = ("la API key necesita permisos de lectura y escritura en Productos, Precios, "
                    "Notificaciones y Suscripciones, y de escritura en Sesiones del portal del cliente")


@dataclass
class Report:
    lines: list[tuple[str, str]] = field(default_factory=list)   # (ok|info|warn|err|todo, texto)
    env: dict[str, str] = field(default_factory=dict)            # valores para .env
    created: list[str] = field(default_factory=list)

    def add(self, level: str, text: str) -> None:
        self.lines.append((level, text))

    @property
    def errors(self) -> list[str]:
        return [t for lv, t in self.lines if lv == "err"]


def cents(eur: float) -> str:
    return str(int(round(eur * 100)))


def fmt_eur(amount: str | None) -> str:
    try:
        return f"{int(amount) / 100:.2f} €"
    except (TypeError, ValueError):
        return str(amount)


def webhook_url(s: Settings) -> str:
    return f"{s.base_url.rstrip('/')}/api/paddle/webhook"


def is_public_https(url: str) -> bool:
    """Paddle solo puede avisar a una dirección https de internet."""
    u = urllib.parse.urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or host == "localhost" or host.endswith((".local", ".localhost")):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local)
    except ValueError:
        return "." in host and not host.endswith(".example.com") and host != "example.com"


def price_problems(price: dict, amount: str, product_id: str | None = None) -> list[tuple[str, str]]:
    """Diferencias entre un precio de Paddle y lo que espera el servidor: (err|warn, texto)."""
    out = []
    if price.get("status") != "active":
        out.append(("err", "está archivado"))
    up = price.get("unit_price") or {}
    if up.get("currency_code") != "EUR":
        out.append(("err", f"la moneda es {up.get('currency_code')} (debe ser EUR)"))
    if str(up.get("amount")) != amount:
        out.append(("err", f"cuesta {fmt_eur(up.get('amount'))} y en .env pone {fmt_eur(amount)}"))
    bc = price.get("billing_cycle") or {}
    if bc.get("interval") != "month" or int(bc.get("frequency") or 0) != 1:
        out.append(("err", "no es un pago mensual"))
    mode = price.get("tax_mode")
    if mode == "external":
        out.append(("err", "el IVA se suma al precio (tax_mode external); la web anuncia precios con IVA incluido"))
    elif mode != "internal":
        out.append(("warn", f"tax_mode {mode}: comprueba en Paddle que los precios de la cuenta incluyen el IVA"))
    if price.get("trial_period"):
        out.append(("warn", "tiene periodo de prueba: durante la prueba el plan ya está activo sin pagar"))
    if product_id and price.get("product_id") != product_id:
        out.append(("warn", f"es de otro producto ({price.get('product_id')})"))
    return out


def _event_names(setting: dict) -> set[str]:
    return {e.get("name") if isinstance(e, dict) else e for e in setting.get("subscribed_events") or []}


class _Api:
    def __init__(self, s: Settings, opener):
        self.s, self.opener = s, opener

    def __call__(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
        return paddle.request(self.s.paddle_env, self.s.paddle_api_key, method, path, body, params,
                              opener=self.opener)

    def list(self, path: str, params: dict | None = None) -> list[dict]:
        return paddle.list_all(self.s.paddle_env, self.s.paddle_api_key, path, params, opener=self.opener)


def run(s: Settings, create: bool = False, tax_category: str = "standard",
        opener=urllib.request.urlopen) -> Report:
    """`create=False` = `paddle check`; `create=True` = `paddle setup`."""
    r = Report()
    env = s.paddle_env
    if env not in ("sandbox", "production"):
        r.add("err", f"PADDLE_ENV debe ser sandbox o production (pone «{env}»)")
        return r
    r.add("info", f"Entorno: {env} ({paddle.api_base(env)})")
    r.env["PADDLE_ENV"] = env

    for name, value in (("PADDLE_API_KEY", s.paddle_api_key), ("PADDLE_CLIENT_TOKEN", s.paddle_client_token)):
        other = paddle.env_of_key(value)
        if value and other and other != env:
            r.add("err", f"{name} es de {other} y PADDLE_ENV es {env}: en Paddle sandbox y producción "
                         "son cuentas distintas, con claves, precios y avisos propios")
    if not s.paddle_client_token:
        r.add("todo", "Falta PADDLE_CLIENT_TOKEN (el pago en la web lo necesita): Paddle → Developer tools → "
                      "Authentication → Client-side tokens → New client-side token")
    if not s.paddle_api_key:
        r.add("err", "Falta PADDLE_API_KEY: Paddle → Developer tools → Authentication → API keys → "
                     f"New API key ({PERMISSIONS_HINT})")
        return r
    if r.errors:
        return r

    api = _Api(s, opener)
    try:
        available = {e.get("name") for e in api.list("/event-types")}
    except PaddleError as e:
        hint = f" ({PERMISSIONS_HINT})" if e.status in (401, 403) else ""
        r.add("err", f"La API de Paddle no acepta la API key: {e}{hint}")
        return r
    except OSError as e:
        r.add("err", f"No se pudo conectar con {paddle.api_base(env)}: {e}")
        return r
    r.add("ok", "API key válida")

    try:
        _product_and_prices(s, r, api, create, tax_category)
        _webhook(s, r, api, create, available)
    except PaddleError as e:
        hint = f" ({PERMISSIONS_HINT})" if e.status in (401, 403) else ""
        r.add("err", f"Paddle respondió {e.status}: {e}{hint}")
        return r

    for problem in check_pricing(s):
        r.add("err", problem)

    pay_link = f"{s.base_url.rstrip('/')}/cuenta"
    r.add("todo", f"Paddle → Checkout → Checkout settings → Default payment link: {pay_link}")
    if env == "production":
        r.add("todo", "Paddle → Checkout → Website approval: pide la aprobación de tu dominio "
                      "(sin ella el pago no se abre en producción)")
        r.add("todo", "Completa la verificación de la cuenta y los datos de cobro (Business account → Payouts)")
    else:
        r.add("info", "Tarjeta de prueba del sandbox: 4242 4242 4242 4242, CVC 100, cualquier fecha futura")
    return r


def _product_and_prices(s: Settings, r: Report, api: _Api, create: bool, tax_category: str) -> None:
    paid = [plans(s)[k] for k in ORDER if k != FREE]
    configured: dict[str, dict] = {}
    for pl in paid:
        if not pl.paddle_price_id:
            continue
        try:
            configured[pl.key] = api("GET", f"/prices/{pl.paddle_price_id}").get("data") or {}
        except PaddleError as e:
            if e.status != 404:
                raise
            r.add("err", f"{ENV_KEYS[pl.key]}={pl.paddle_price_id} no existe en {s.paddle_env}")
    ids = [p.paddle_price_id for p in paid if p.paddle_price_id]
    if len(ids) != len(set(ids)):
        r.add("err", "PADDLE_PRICE_NORMAL y PADDLE_PRICE_PRO son el mismo precio")

    # Producto: el de los precios configurados o el marcado por un `setup` anterior
    product = None
    for price in configured.values():
        if price.get("product_id"):
            product = api("GET", f"/products/{price['product_id']}").get("data")
            break
    if product is None:
        product = next((x for x in api.list("/products", {"status": "active", "per_page": 200})
                        if (x.get("custom_data") or {}).get("app") == APP_TAG), None)
    if product is None and create:
        product = api("POST", "/products", {"name": f"{s.brand_name} Cloud", "tax_category": tax_category,
                                            "custom_data": {"app": APP_TAG}}).get("data")
        r.created.append(f"producto {product['id']}")
        r.add("ok", f"Producto creado: {product['name']} ({product['id']}, impuesto {tax_category})")
    elif product is None:
        r.add("err", "No hay producto en Paddle para las suscripciones (lo crea `paddle setup`)")
        return
    else:
        state = "" if product.get("status") == "active" else " — ARCHIVADO"
        r.add("ok" if not state else "err", f"Producto: {product.get('name')} ({product['id']}){state}")

    existing = None
    for pl in paid:
        amount = cents(pl.price_eur)
        key = ENV_KEYS[pl.key]
        price = configured.get(pl.key)
        if price:
            problems = price_problems(price, amount, product["id"])
            errs = [t for lv, t in problems if lv == "err"]
            for lv, t in problems:
                if lv == "warn" or not create:
                    r.add(lv, f"Precio {pl.label} ({price['id']}): {t}")
            if not errs:
                r.env[key] = price["id"]
                r.add("ok", f"Precio {pl.label}: {fmt_eur(amount)}/mes con IVA ({price['id']})")
                continue
            if not create:
                continue
            r.add("warn", f"El precio {pl.label} de .env ({price['id']}) no sirve: {'; '.join(errs)}. "
                          "Se usa otro; el antiguo sigue valiendo para quien ya pagaba con él")
        if existing is None:
            existing = api.list("/prices", {"product_id": product["id"], "status": "active", "per_page": 200})
        match = next((x for x in existing if (x.get("custom_data") or {}).get("plan") == pl.key
                      and not [1 for lv, _ in price_problems(x, amount) if lv == "err"]), None)
        if match is None and create:
            match = api("POST", "/prices", {
                "product_id": product["id"], "name": pl.label,
                "description": f"{pl.label}: {pl.max_sessions} sesiones en la nube, pago mensual",
                "unit_price": {"amount": amount, "currency_code": "EUR"},
                "billing_cycle": {"interval": "month", "frequency": 1},
                "tax_mode": "internal", "quantity": {"minimum": 1, "maximum": 1},
                "custom_data": {"app": APP_TAG, "plan": pl.key}}).get("data")
            existing.append(match)
            r.created.append(f"precio {pl.label} {match['id']}")
            r.add("ok", f"Precio {pl.label} creado: {fmt_eur(amount)}/mes con IVA ({match['id']})")
        elif match is not None:
            r.add("ok" if create else "err",
                  f"Precio {pl.label}: {fmt_eur(amount)}/mes con IVA ({match['id']})"
                  + ("" if create else f" — ponlo en {key}"))
        else:
            r.add("err", f"Falta {key}: no hay precio de {fmt_eur(amount)}/mes para el plan {pl.label} "
                         "(lo crea `paddle setup`)")
        if match is not None:
            r.env[key] = match["id"]


def _webhook(s: Settings, r: Report, api: _Api, create: bool, available: set[str]) -> None:
    url = webhook_url(s)
    if not is_public_https(url):
        r.add("warn", f"Avisos (webhooks): BASE_URL={s.base_url} no es una dirección https pública y Paddle "
                      "no puede avisar ahí. Sin avisos los planes no se activan: repite esto cuando el "
                      "servidor esté publicado con su dominio")
        return
    events = [e for e in SUBSCRIPTION_EVENTS if not available or e in available]
    found = [x for x in api("GET", "/notification-settings").get("data") or []
             if (x.get("destination") or "").rstrip("/") == url]
    setting = next((x for x in found if x.get("active")), found[0] if found else None)
    if setting is None:
        if not create:
            r.add("err", f"No hay destino de avisos para {url} (lo crea `paddle setup`)")
            return
        body = {"description": f"{s.brand_name}: suscripciones", "destination": url, "type": "url",
                "subscribed_events": events, "api_version": 1, "include_sensitive_fields": False,
                "traffic_source": "all" if s.paddle_env == "sandbox" else "platform"}
        setting = api("POST", "/notification-settings", body).get("data")
        r.created.append(f"destino de avisos {setting['id']}")
        r.add("ok", f"Destino de avisos creado: {url} ({len(events)} eventos de suscripción)")
    else:
        missing = [e for e in REQUIRED_EVENTS if e not in _event_names(setting)]
        if missing or not setting.get("active"):
            if create:
                names = sorted(_event_names(setting) | set(events))
                setting = api("PATCH", f"/notification-settings/{setting['id']}",
                              {"subscribed_events": names, "active": True}).get("data") or setting
                r.add("ok", f"Destino de avisos actualizado: {url} (activo, con los eventos de suscripción)")
            else:
                if missing:
                    r.add("err", f"El destino de avisos {url} no recibe: {', '.join(missing)}")
                if not setting.get("active"):
                    r.add("err", f"El destino de avisos {url} está desactivado")
        else:
            r.add("ok", f"Destino de avisos: {url} ({setting['id']})")
    secret = setting.get("endpoint_secret_key")
    if secret:
        r.env["PADDLE_WEBHOOK_SECRET"] = secret
        if s.paddle_webhook_secret and s.paddle_webhook_secret != secret:
            r.add("err", "PADDLE_WEBHOOK_SECRET no coincide con el secreto del destino de avisos "
                         "(los avisos se rechazarían con «firma no válida»)")
        elif not s.paddle_webhook_secret:
            r.add("err" if not create else "info", "Falta PADDLE_WEBHOOK_SECRET en .env")


# ---------------------------------------------------------------- archivo .env
def load_env_file(path: str | Path) -> dict[str, str]:
    """Lee un .env sencillo (CLAVE=valor; `#` = comentario) y lo pone en `os.environ`."""
    values = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip().removeprefix("export ").strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        values[k] = v
    os.environ.update(values)
    return values


def update_env_file(path: str | Path, values: dict[str, str]) -> list[str]:
    """Cambia (o añade al final) las claves de un .env conservando el resto. Devuelve las cambiadas."""
    p = Path(path)
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    changed, done = [], set()
    for i, line in enumerate(lines):
        k = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if k in values and k not in done:
            done.add(k)
            if line.split("=", 1)[1].strip() != values[k]:
                lines[i] = f"{k}={values[k]}"
                changed.append(k)
    for k, v in values.items():
        if k not in done:
            lines.append(f"{k}={v}")
            changed.append(k)
    if changed:
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    return changed
