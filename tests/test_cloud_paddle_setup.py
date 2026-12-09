"""`python -m rkbx_cloud paddle check|setup` contra una API de Paddle simulada en memoria."""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.parse

from rkbx_cloud import paddle
from rkbx_cloud import paddle_setup as ps
from rkbx_cloud.plans import APP_TAG, monthly_cost_eur, plan_for_price, plans
from rkbx_cloud.settings import Settings

API_KEY = "pdl_sdbx_apikey_test"


class FakePaddle:
    """Lo justo de la API de Paddle Billing para productos, precios y destinos de avisos."""

    def __init__(self):
        self.products, self.prices, self.notifications = {}, {}, {}
        self.calls: list[tuple[str, str]] = []
        self.n = 0

    def _id(self, prefix):
        self.n += 1
        return f"{prefix}_{self.n:04d}"

    def __call__(self, req, timeout=None):
        assert req.get_header("Authorization") == f"Bearer {API_KEY}"
        url = urllib.parse.urlparse(req.full_url)
        assert url.netloc == "sandbox-api.paddle.com"
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        body = json.loads(req.data.decode()) if req.data else None
        method, path = req.get_method(), url.path
        self.calls.append((method, path))
        status, data = self.route(method, path, q, body)
        if status >= 400:
            raw = json.dumps({"error": {"type": "request_error", "code": "not_found", "detail": data}}).encode()
            raise urllib.error.HTTPError(req.full_url, status, "error", {}, io.BytesIO(raw))
        return io.BytesIO(json.dumps({"data": data, "meta": {"pagination": {"has_more": False}}}).encode())

    def route(self, method, path, q, body):
        parts = path.strip("/").split("/")
        if parts == ["event-types"]:
            return 200, [{"name": n} for n in ps.SUBSCRIPTION_EVENTS + ("transaction.completed",)]
        if parts[0] == "products":
            if method == "POST":
                p = {"id": self._id("pro"), "status": "active", **body}
                self.products[p["id"]] = p
                return 201, p
            if len(parts) == 2:
                return (200, self.products[parts[1]]) if parts[1] in self.products else (404, "no existe")
            return 200, [p for p in self.products.values() if p["status"] == q.get("status", p["status"])]
        if parts[0] == "prices":
            if method == "POST":
                p = {"id": self._id("pri"), "status": "active", **body}
                self.prices[p["id"]] = p
                return 201, p
            if len(parts) == 2:
                return (200, self.prices[parts[1]]) if parts[1] in self.prices else (404, "no existe")
            return 200, [p for p in self.prices.values()
                         if p["product_id"] == q.get("product_id") and p["status"] == q.get("status")]
        if parts[0] == "notification-settings":
            if method == "POST":
                n = {"id": self._id("ntfset"), "active": True, "endpoint_secret_key": "pdl_ntfset_secret",
                     **body, "subscribed_events": [{"name": e} for e in body["subscribed_events"]]}
                self.notifications[n["id"]] = n
                return 201, n
            if method == "PATCH":
                n = self.notifications[parts[1]]
                n.update(body)
                n["subscribed_events"] = [{"name": e} for e in body.get("subscribed_events", [])]
                return 200, n
            return 200, list(self.notifications.values())
        return 404, "ruta desconocida"


def settings(**kw) -> Settings:
    s = Settings(base_url="https://mixreplay.com", paddle_env="sandbox", paddle_api_key=API_KEY,
                 paddle_client_token="test_abc")
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def apply(s: Settings, env: dict) -> Settings:
    s.paddle_price_normal = env.get("PADDLE_PRICE_NORMAL", s.paddle_price_normal)
    s.paddle_price_pro = env.get("PADDLE_PRICE_PRO", s.paddle_price_pro)
    s.paddle_webhook_secret = env.get("PADDLE_WEBHOOK_SECRET", s.paddle_webhook_secret)
    return s


def test_setup_from_scratch_then_check_is_clean():
    api, s = FakePaddle(), settings()
    before = ps.run(s, create=False, opener=api)
    assert before.errors and not api.products                     # check no crea nada

    r = ps.run(s, create=True, opener=api)
    assert not r.errors, r.lines
    (product,) = api.products.values()
    assert product["name"] == "MixReplay Cloud" and product["custom_data"] == {"app": APP_TAG}
    by_plan = {p["custom_data"]["plan"]: p for p in api.prices.values()}
    assert by_plan["normal"]["unit_price"] == {"amount": "399", "currency_code": "EUR"}
    assert by_plan["pro"]["unit_price"] == {"amount": "999", "currency_code": "EUR"}
    for p in by_plan.values():
        assert p["tax_mode"] == "internal"                        # precios con IVA incluido
        assert p["billing_cycle"] == {"interval": "month", "frequency": 1}
        assert p["quantity"] == {"minimum": 1, "maximum": 1}
    (ntf,) = api.notifications.values()
    assert ntf["destination"] == "https://mixreplay.com/api/paddle/webhook"
    assert set(e["name"] for e in ntf["subscribed_events"]) == set(ps.SUBSCRIPTION_EVENTS)
    assert ntf["traffic_source"] == "all"                         # sandbox: también los simulados
    assert r.env == {"PADDLE_ENV": "sandbox", "PADDLE_PRICE_NORMAL": by_plan["normal"]["id"],
                     "PADDLE_PRICE_PRO": by_plan["pro"]["id"], "PADDLE_WEBHOOK_SECRET": "pdl_ntfset_secret"}

    apply(s, r.env)
    n_objects = (len(api.products), len(api.prices), len(api.notifications))
    again = ps.run(s, create=True, opener=api)                    # repetirlo no duplica nada
    assert not again.errors and not again.created
    assert (len(api.products), len(api.prices), len(api.notifications)) == n_objects
    check = ps.run(s, create=False, opener=api)
    assert not check.errors, check.lines
    assert any("Default payment link: https://mixreplay.com/cuenta" in t for _, t in check.lines)


def test_setup_without_env_reuses_marked_objects():
    """Si se pierde el .env, `setup` encuentra lo creado antes por su marca y no lo duplica."""
    api = FakePaddle()
    first = ps.run(settings(), create=True, opener=api)
    second = ps.run(settings(), create=True, opener=api)
    assert not second.created and second.env == first.env
    check = ps.run(settings(), create=False, opener=api)          # sin .env: dice qué poner
    assert any("ponlo en PADDLE_PRICE_NORMAL" in t for t in check.errors)


def test_price_change_creates_new_price_and_old_one_keeps_its_plan():
    api, s = FakePaddle(), settings()
    apply(s, ps.run(s, create=True, opener=api).env)
    old = s.paddle_price_normal
    s.price_normal_eur = 4.99
    check = ps.run(s, create=False, opener=api)
    assert any("cuesta 3.99 € y en .env pone 4.99 €" in t for t in check.errors)
    r = ps.run(s, create=True, opener=api)
    assert not r.errors and r.env["PADDLE_PRICE_NORMAL"] != old
    assert api.prices[r.env["PADDLE_PRICE_NORMAL"]]["unit_price"]["amount"] == "499"
    assert api.prices[old]["status"] == "active"                  # nunca archiva lo que existe
    apply(s, r.env)
    # quien ya pagaba con el precio antiguo sigue en Normal (marca custom_data.plan)
    assert plan_for_price(s, [old], [api.prices[old]]) == "normal"
    assert plan_for_price(s, ["pri_otro"], [{"id": "pri_otro", "custom_data": {"plan": "pro"}}]) is None


def test_existing_webhook_gets_missing_events_and_secret_mismatch_is_reported():
    api, s = FakePaddle(), settings()
    api.notifications["ntfset_x"] = {"id": "ntfset_x", "active": False, "endpoint_secret_key": "pdl_ntfset_real",
                                     "destination": "https://mixreplay.com/api/paddle/webhook",
                                     "subscribed_events": [{"name": "transaction.completed"}]}
    s.paddle_webhook_secret = "otro"
    check = ps.run(s, create=False, opener=api)
    assert any("no recibe: subscription.created" in t for t in check.errors)
    assert any("está desactivado" in t for t in check.errors)
    assert any("no coincide" in t for t in check.errors)
    r = ps.run(s, create=True, opener=api)
    n = api.notifications["ntfset_x"]
    assert n["active"] and {"subscription.created", "transaction.completed"} <= {e["name"] for e in n["subscribed_events"]}
    assert len(api.notifications) == 1 and r.env["PADDLE_WEBHOOK_SECRET"] == "pdl_ntfset_real"


def test_local_base_url_skips_webhook_and_wrong_keys_stop_early():
    api = FakePaddle()
    r = ps.run(settings(base_url="http://127.0.0.1:8000"), create=True, opener=api)
    assert not api.notifications and not r.errors
    assert any("no es una dirección https pública" in t for lv, t in r.lines if lv == "warn")
    assert not ps.is_public_https("https://practica.example.com/api/paddle/webhook")

    api = FakePaddle()
    r = ps.run(settings(paddle_api_key="pdl_live_apikey_x"), create=True, opener=api)
    assert r.errors and not api.calls                             # clave de producción en sandbox
    r = ps.run(settings(paddle_client_token="live_x"), create=True, opener=api)
    assert any("PADDLE_CLIENT_TOKEN es de production" in t for t in r.errors)


def test_unknown_price_in_env_and_api_errors():
    api = FakePaddle()
    r = ps.run(settings(paddle_price_normal="pri_de_produccion"), create=False, opener=api)
    assert any("pri_de_produccion no existe en sandbox" in t for t in r.errors)

    def refuse(req, timeout=None):
        raw = json.dumps({"error": {"code": "forbidden", "detail": "API key is not valid"}}).encode()
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(raw))
    r = ps.run(settings(), create=True, opener=refuse)
    assert any("API key is not valid" in t and "permisos" in t for t in r.errors)


def test_request_never_sends_key_outside_paddle():
    try:
        paddle.request("sandbox", API_KEY, "GET", "https://ejemplo.com/products", opener=FakePaddle())
    except ValueError:
        pass
    else:
        raise AssertionError("debía negarse")


def test_env_file_roundtrip(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# Paddle\nPADDLE_ENV=sandbox\nPADDLE_PRICE_NORMAL=\nBASE_URL='https://x.com'\n", encoding="utf-8")
    monkeypatch.delenv("BASE_URL", raising=False)
    assert ps.load_env_file(f)["BASE_URL"] == "https://x.com"
    changed = ps.update_env_file(f, {"PADDLE_ENV": "sandbox", "PADDLE_PRICE_NORMAL": "pri_1",
                                     "PADDLE_WEBHOOK_SECRET": "pdl_s"})
    assert changed == ["PADDLE_PRICE_NORMAL", "PADDLE_WEBHOOK_SECRET"]
    assert f.read_text(encoding="utf-8").splitlines() == [
        "# Paddle", "PADDLE_ENV=sandbox", "PADDLE_PRICE_NORMAL=pri_1", "BASE_URL='https://x.com'",
        "PADDLE_WEBHOOK_SECRET=pdl_s"]


def test_pricing_counts_worst_case_vat():
    s = Settings()
    c = monthly_cost_eur(s, plans(s)["normal"])
    assert abs(c["vat"] - (3.99 - 3.99 / 1.27)) < 1e-3
    assert c["total"] > c["storage"] + c["fee"]


def test_change_plan_removes_scheduled_cancel_first():
    import io, json as _json
    from rkbx_cloud import paddle
    calls = []

    class Res(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def opener(req, timeout=None):
        body = _json.loads(req.data) if req.data else None
        calls.append((req.get_method(), body))
        if req.get_method() == "GET":
            return Res(_json.dumps({"data": {"id": "sub_1", "scheduled_change": {"action": "cancel"}}}).encode())
        return Res(_json.dumps({"data": {"id": "sub_1"}}).encode())

    paddle.change_plan("sandbox", "k", "sub_1", "pri_pro", opener=opener)
    assert calls[1] == ("PATCH", {"scheduled_change": None})
    assert calls[2][1]["items"] == [{"price_id": "pri_pro", "quantity": 1}]
