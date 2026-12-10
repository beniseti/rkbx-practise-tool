"""Servidor web (cloud/): cuentas, cuotas, subida, límite de 3 h, enlaces privados y Paddle."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from rkbx_cloud import paddle, service  # noqa: E402
from rkbx_cloud.app import create_app  # noqa: E402
from rkbx_cloud.db import CloudSession, User, utcnow  # noqa: E402
from rkbx_cloud.flac import make_header, parse_header  # noqa: E402
from rkbx_cloud.plans import check_pricing  # noqa: E402
from rkbx_cloud.settings import Settings  # noqa: E402

H = {"X-Requested-With": "rkbx"}
SECRET = "whsec_test"


def make_settings(tmp_path, **kw) -> Settings:
    s = Settings(base_url="http://testserver", secret_key="k" * 32,
                 database_url=f"sqlite:///{tmp_path}/db.sqlite", local_storage_dir=str(tmp_path / "st"),
                 cleanup_interval_h=0, paddle_webhook_secret=SECRET,
                 paddle_price_normal="pri_normal", paddle_price_pro="pri_pro",
                 paddle_client_token="test_tok")
    for k, v in kw.items():
        setattr(s, k, v)
    return s


@pytest.fixture
def env(tmp_path):
    s = make_settings(tmp_path)
    app = create_app(s)
    return s, app, TestClient(app)


def register(client, email="dj@example.com", password="secreto123"):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "accept_terms": True})
    assert r.status_code == 201, r.text
    return r


def app_token(client, email="dj@example.com", password="secreto123"):
    r = client.post("/api/v1/auth/token", json={"email": email, "password": password, "name": "PC"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def session_json(stem="session-20261206-210000", duration=600.0):
    import re
    m = re.match(r"session-(\d{4})(\d\d)(\d\d)-", stem)
    day = f"{m[1]}-{m[2]}-{m[3]}" if m else "2026-12-06"
    return {"format_version": 1, "started_at": f"{day}T21:00:00.000", "ended_at": f"{day}T21:10:00.000",
            "source": "Techno", "tracks": [{"at": "2026-12-06T21:00:05.000", "deck": 1, "id": "1",
                                             "title": "A", "artist": "X", "bpm": 128, "camelot": "8A"}],
            "transitions": [], "fader_cuts": [], "bass_swaps": [],
            "audio": {"file": f"{stem}.flac", "started_at": "2026-12-06T21:00:00.000", "duration_s": duration,
                      "peaks_file": f"{stem}.peaks", "peaks_per_s": 20}}


def upload(client, auth, stem="session-20261206-210000", seconds=600, declared=None):
    audio = make_header(44100, 2, 16, int(44100 * seconds)) + b"\0" * 1000
    peaks = bytes(range(200))
    mixer = json.dumps({"decks": 2, "columns": ["t"], "samples": [[0]]}).encode()
    files = {"audio": audio, "peaks": peaks, "mixer": mixer}
    r = client.post("/api/v1/sessions", headers=auth, json={
        "stem": stem, "session": session_json(stem, declared if declared is not None else seconds),
        "files": {k: {"size": len(v), **({"format": "flac"} if k == "audio" else {})} for k, v in files.items()}})
    if r.status_code != 200:
        return r
    out = r.json()
    for kind, target in out["uploads"].items():
        put = client.put(target["url"], content=files[kind], headers=target["headers"])
        assert put.status_code == 200, put.text
    return client.post(f"/api/v1/sessions/{out['id']}/complete", headers=auth)


# ------------------------------------------------------------------ básicos
def test_flac_header_roundtrip():
    info = parse_header(make_header(48000, 2, 16, 48000 * 100))
    assert (info.sample_rate, info.channels, info.bits_per_sample) == (48000, 2, 16)
    assert info.duration_s == 100
    with pytest.raises(ValueError):
        parse_header(b"RIFF" + b"\0" * 60)


def test_pricing_never_below_cost(tmp_path):
    assert check_pricing(make_settings(tmp_path)) == []
    cheap = make_settings(tmp_path, price_pro_eur=1.0)
    problems = check_pricing(cheap)
    assert problems and "Pro" in problems[0]
    with pytest.raises(RuntimeError):
        create_app(cheap)


def test_register_login_and_csrf(env):
    s, app, c = env
    register(c)
    assert c.get("/api/v1/me").json()["plan"] == "free"
    # con cookie, una petición que cambia algo sin la cabecera propia se rechaza (CSRF)
    assert c.post("/api/v1/auth/password", json={"old": "secreto123", "new": "otraclave1"}).status_code == 403
    assert c.post("/api/v1/auth/password", headers=H,
                  json={"old": "secreto123", "new": "otraclave1"}).status_code == 200
    c.post("/api/v1/auth/logout", headers=H)
    assert c.get("/api/v1/me").status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": "dj@example.com", "password": "secreto123"}).status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": "DJ@example.com", "password": "otraclave1"}).status_code == 200
    # registro: términos obligatorios, contraseña mínima, correo único
    assert c.post("/api/v1/auth/register", json={"email": "b@example.com", "password": "secreto123"}).status_code == 400
    assert c.post("/api/v1/auth/register", json={"email": "b@example.com", "password": "corta",
                                                 "accept_terms": True}).status_code == 400
    assert c.post("/api/v1/auth/register", json={"email": "dj@example.com", "password": "secreto123",
                                                 "accept_terms": True}).status_code == 409


def test_pages_render(env):
    s, app, c = env
    home = c.get("/")
    assert "Planes" in home.text and "{{BRAND}}" not in home.text and "MixReplay" in home.text
    # Nada de luces como función actual; solo en «Próximamente» (pedido del usuario, diciembre 2026)
    before_soon = home.text.split('id="proximamente"')[0]
    assert "luces" not in before_soon.lower() and 'id="proximamente"' in home.text
    assert "Crear cuenta" in c.get("/entrar").text
    assert c.get("/static/demo_sessions.json").json()["playlists"]
    plans = c.get("/api/v1/plans").json()
    assert plans["max_app_devices"] == 2 and plans["download_url"] is None
    assert c.get("/cuenta", follow_redirects=False).status_code == 303
    register(c)
    assert c.get("/cuenta").status_code == 200
    assert c.get("/static/style.css").status_code == 200
    assert c.get("/static/../app.py").status_code == 404
    assert "Términos de uso" in c.get("/terminos").text and "BORRADOR" not in c.get("/terminos").text
    r = c.get("/r/")
    assert r.status_code == 200 and 'fetch("api/sessions")' in r.text and "noindex" in r.text


def test_web_icon(env):
    """El icono de la app también en la web (pedido del usuario): favicon y enlaces en cada página."""
    s, app, c = env
    fav = c.get("/favicon.ico")
    assert fav.status_code == 200 and fav.headers["content-type"] == "image/x-icon"
    assert fav.content[:4] == b"\x00\x00\x01\x00"                      # cabecera ICO
    for name in ("icon.png", "apple-touch-icon.png"):
        r = c.get(f"/static/{name}")
        assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    for path in ("/", "/en/", "/entrar", "/terminos", "/retirada"):
        html = c.get(path).text
        assert '<link rel="icon" href="/favicon.ico"' in html and html.index("rel=\"icon\"") < html.index("</head>")
    register(c)
    assert 'rel="apple-touch-icon"' in c.get("/r/").text and 'rel="icon"' in c.get("/cuenta").text


# ------------------------------------------------------------------ subida
def test_upload_review_and_quota(env):
    s, app, c = env
    register(c)
    auth = app_token(c)
    r = upload(c, auth)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert r.json()["duration_s"] == 600
    me = c.get("/api/v1/me", headers=auth).json()
    assert (me["used_sessions"], me["can_upload"]) == (1, False)
    # repetir la misma sesión: ya está
    again = upload(c, auth)
    assert again.status_code == 409 and again.json()["session_id"] == sid
    # plan gratis: 1 sesión
    r2 = upload(c, auth, stem="session-20261207-210000")
    assert r2.status_code == 402
    # revisión del dueño (misma página que en el PC, rutas relativas bajo /r/)
    lst = c.get("/r/api/sessions").json()
    assert lst[0]["id"] == sid and lst[0]["has_audio"]
    data = c.get(f"/r/api/session/{sid}").json()
    assert data["audio"]["file"] == "audio" and data["mixer_file"] == "mixer"
    assert c.get(f"/r/peaks/{sid}").content == bytes(range(200))
    red = c.get(f"/r/audio/{sid}", follow_redirects=False)
    assert red.status_code == 302
    part = c.get(red.headers["location"], headers={"Range": "bytes=0-3"})
    assert part.status_code == 206 and part.content == b"fLaC"
    # URL firmada manipulada
    assert c.get(red.headers["location"].replace("audio.flac", "peaks.peaks")).status_code == 403
    # otro usuario no ve nada
    other = TestClient(app)
    register(other, "otro@example.com")
    assert other.get(f"/r/api/session/{sid}").status_code == 404
    assert other.get(f"/api/v1/sessions/{sid}/download/audio").status_code == 404
    # borrar libera el hueco
    assert c.delete(f"/api/v1/sessions/{sid}", headers=auth).status_code == 200
    assert upload(c, auth, stem="session-20261207-210000").status_code == 200


def _set_plan(app, email, plan):
    with app.state.sessionmaker() as db:
        u = db.query(User).filter(User.email == email).one()
        u.plan_override = plan
        db.commit()


def test_three_hour_limit(env):
    """Planes de pago: 3 h por sesión."""
    s, app, c = env
    register(c)
    _set_plan(app, "dj@example.com", "normal")
    auth = app_token(c)
    r = upload(c, auth, seconds=3 * 3600 + 60)
    assert r.status_code == 422
    # declara menos de lo que dura de verdad: lo detecta la cabecera del FLAC y se descarta
    r = upload(c, auth, seconds=3 * 3600 + 60, declared=600)
    assert r.status_code == 422
    with app.state.sessionmaker() as db:
        assert db.query(CloudSession).count() == 0
    assert upload(c, auth, seconds=3 * 3600).status_code == 200


def test_free_plan_one_hour_limit(env):
    """Decisión del usuario: el plan gratis admite sesiones de 1 h; los de pago, de 3 h."""
    s, app, c = env
    register(c)
    auth = app_token(c)
    r = upload(c, auth, seconds=3600 + 60)
    assert r.status_code == 422 and r.json()["limit_s"] == 3600 and r.json()["plan"] == "free"
    assert "Mejora el plan" in r.json()["error"]
    r = upload(c, auth, seconds=3600 + 60, declared=600)      # el FLAC dice la verdad
    assert r.status_code == 422
    assert upload(c, auth, seconds=3600).status_code == 200
    assert c.get("/api/v1/me", headers=auth).json()["max_session_s"] == 3600
    plans = {p["key"]: p["max_session_s"] for p in c.get("/api/v1/plans").json()["plans"]}
    assert plans == {"free": 3600, "normal": 3 * 3600, "pro": 3 * 3600}


def test_rejects_non_flac_audio(env):
    s, app, c = env
    register(c)
    auth = app_token(c)
    r = c.post("/api/v1/sessions", headers=auth, json={"stem": "session-x", "session": session_json(),
                                                     "files": {"audio": {"size": 10, "format": "ogg"}}})
    assert r.status_code == 415


# ------------------------------------------------------------------ enlaces
GUEST = "ana@example.com"


@pytest.fixture
def share_env(mail_env):
    """Dueño con el correo confirmado, plan Normal y una sesión subida (con SMTP de prueba)."""
    s, app, c, sent = mail_env
    register(c)
    c.post("/api/v1/auth/confirm", json={"token": _confirm_token(sent)})
    _set_plan(app, "dj@example.com", "normal")       # compartir es de los planes de pago
    sid = upload(c, app_token(c)).json()["id"]
    return s, app, c, sent, sid


def new_link(c, sid, guests=(GUEST,), **kw):
    body = {"guests": guests if isinstance(guests, str) else list(guests), "declaration": True, **kw}
    r = c.post(f"/api/v1/sessions/{sid}/shares", headers=H, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def guest_enter(guest, url, password, sent, email=GUEST):
    """Contraseña + correo → código por correo → cookie de invitado."""
    import re
    r = guest.post(f"{url}api/code", headers=H, json={"password": password, "email": email})
    assert r.status_code == 200, r.text
    to, subject, body = sent[-1]
    assert to == email
    code = re.search(r"\b(\d{6})\b", body).group(1)
    r = guest.post(f"{url}api/verify", headers=H, json={"email": email, "code": code})
    assert r.status_code == 200, r.text


def test_share_link_guest_access(share_env):
    """Decisión del usuario: contraseña generada + invitados en lista que verifican su correo con un código."""
    s, app, c, sent, sid = share_env
    link = new_link(c, sid, max_views=2)
    url, pw = link["url"].replace("http://testserver", ""), link["password"]
    assert len(pw) == 14 and link["guests"] == [GUEST]
    assert "password" not in c.get(f"/api/v1/sessions/{sid}/shares", headers=H).json()["shares"][0]
    guest = TestClient(app)
    gate = guest.get(url)
    assert gate.status_code == 200 and "Contraseña del enlace" in gate.text and "api/sessions" not in gate.text
    assert guest.get(f"{url}api/sessions").status_code == 403           # sin verificar, nada
    assert guest.get(f"{url}audio/{sid}", follow_redirects=False).status_code == 403
    assert guest.post(f"{url}api/code", headers=H, json={"password": "nope", "email": GUEST}).status_code == 401
    r = guest.post(f"{url}api/code", headers=H, json={"password": pw, "email": "otro@example.com"})
    assert r.status_code == 403 and "no está invitado" in r.json()["error"]
    guest.post(f"{url}api/code", headers=H, json={"password": pw.upper(), "email": GUEST.upper()})
    assert guest.post(f"{url}api/verify", headers=H, json={"email": GUEST, "code": "000000x"}).status_code == 400
    guest_enter(guest, url, pw, sent)
    assert 'fetch("api/sessions")' in guest.get(url).text                # ya dentro: la página de revisión
    # sin cargar la sesión (visita contada) no hay audio
    assert guest.get(f"{url}audio/{sid}", follow_redirects=False).status_code == 410
    assert guest.get(f"{url}api/sessions").json()[0]["id"] == sid
    assert guest.get(f"{url}api/session/{sid}").status_code == 200          # visita 1
    assert guest.get(f"{url}audio/{sid}", follow_redirects=False).status_code == 302
    assert guest.get(f"{url}peaks/{sid}").status_code == 200
    assert guest.get(f"{url}api/session/{sid}").status_code == 200          # visita 2
    # agotadas: la página dice que no está disponible, pero quien ya la abrió sigue escuchando
    assert guest.get(url).status_code == 410
    assert guest.get(f"{url}audio/{sid}", follow_redirects=False).status_code == 302
    assert TestClient(app).get(f"{url}audio/{sid}", follow_redirects=False).status_code == 403
    assert guest.get(f"{url}api/session/otra").status_code in (404, 410)
    r = guest.get(url)
    assert r.headers["x-robots-tag"].startswith("noindex") and r.headers["referrer-policy"] == "no-referrer"


def test_share_link_rules(share_env):
    s, app, c, sent, sid = share_env
    def post(body):
        return c.post(f"/api/v1/sessions/{sid}/shares", headers=H, json=body)
    assert post({"guests": [GUEST]}).status_code == 400                       # sin la declaración
    assert post({"guests": [], "declaration": True}).status_code == 400
    assert post({"guests": "a@x.com, b@x.com c@x.com;d@x.com,e@x.com,f@x.com", "declaration": True}).status_code == 400
    assert post({"guests": ["no-es-correo"], "declaration": True}).status_code == 400
    link = new_link(c, sid, guests="A@x.com, a@x.com; b@x.com", days=999)       # caducidad máx. 7 días
    assert link["guests"] == ["a@x.com", "b@x.com"]
    from rkbx_cloud.db import ShareLink
    with app.state.sessionmaker() as db:
        row = db.get(ShareLink, link["id"])
        assert (row.expires_at.replace(tzinfo=None) - utcnow().replace(tzinfo=None)).days <= 7
        row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert TestClient(app).get(link["url"].replace("http://testserver", "")).status_code == 410
    # anular
    link2 = new_link(c, sid)
    assert c.delete(f"/api/v1/shares/{link2['id']}", headers=H).status_code == 200
    assert TestClient(app).get(link2["url"].replace("http://testserver", "")).status_code == 410
    assert TestClient(app).get("/s/no-existe/").status_code == 404


def test_share_link_count_limit(share_env):
    s, app, c, sent, sid = share_env
    for _ in range(s.share_max_links_per_session):
        new_link(c, sid)
    assert c.post(f"/api/v1/sessions/{sid}/shares", headers=H,
                  json={"guests": [GUEST], "declaration": True}).status_code == 409


def test_sharing_needs_mail(env):
    s, app, c = env
    register(c)
    _set_plan(app, "dj@example.com", "normal")
    sid = upload(c, app_token(c)).json()["id"]
    r = c.post(f"/api/v1/sessions/{sid}/shares", headers=H, json={"guests": [GUEST], "declaration": True})
    assert r.status_code == 503


def test_takedown_blocks_and_admin_resolves(share_env):
    """Decisión del usuario: la solicitud de retirada bloquea al momento; un admin borra o restaura."""
    s, app, c, sent, sid = share_env
    link = new_link(c, sid)
    url = link["url"].replace("http://testserver", "")
    assert c.get("/retirada").status_code == 200 and c.get("/en/takedown").status_code == 200
    reporter = TestClient(app)
    body = {"name": "Sello X", "email": "legal@sello.example", "url": "https://mixreplay.com" + url,
            "work": "Tema Y, min 3", "good_faith": True, "accurate": True}
    assert reporter.post("/api/v1/takedown", headers=H, json=dict(body, accurate=False)).status_code == 400
    r = reporter.post("/api/v1/takedown", headers=H, json=body)
    assert r.status_code == 200 and r.json()["blocked"] is True
    to_list = [m[0] for m in sent]
    assert "soporte@mixreplay.com" in to_list and "dj@example.com" in to_list
    assert TestClient(app).get(url).status_code == 410                       # enlace anulado al momento
    sess = c.get("/api/v1/sessions", headers=H).json()["sessions"][0]
    assert sess["blocked"] is True                                           # el dueño la sigue viendo
    assert c.post(f"/api/v1/sessions/{sid}/shares", headers=H,
                  json={"guests": [GUEST], "declaration": True}).status_code == 409
    assert c.get("/api/v1/admin/takedowns", headers=H).status_code == 403
    with app.state.sessionmaker() as db:
        db.query(User).filter(User.email == "dj@example.com").one().is_admin = True
        db.commit()
    reqs = c.get("/api/v1/admin/takedowns", headers=H).json()["requests"]
    assert len(reqs) == 1 and reqs[0]["session"]["id"] == sid and reqs[0]["status"] == "open"
    assert c.post(f"/api/v1/admin/takedowns/{reqs[0]['id']}", headers=H, json={"action": "restore"}).status_code == 200
    assert c.get("/api/v1/sessions", headers=H).json()["sessions"][0]["blocked"] is False
    new_link(c, sid)                                                         # se puede volver a compartir
    # otra solicitud → borrar la sesión
    reporter.post("/api/v1/takedown", headers=H, json=body | {"url": "https://mixreplay.com" + url})
    r2 = reporter.post("/api/v1/takedown", headers=H, json=body | {"url": "/s/no-existe-aaaaaaaaaaaa/"})
    assert r2.json()["blocked"] is False
    open_ = [x for x in c.get("/api/v1/admin/takedowns", headers=H).json()["requests"] if x["status"] == "open"]
    target = next(x for x in open_ if x["session"])
    assert c.post(f"/api/v1/admin/takedowns/{target['id']}", headers=H, json={"action": "remove"}).status_code == 200
    assert c.get("/api/v1/sessions", headers=H).json()["sessions"] == []


# ------------------------------------------------------------------ Paddle
def webhook(c, event: dict, secret=SECRET):
    raw = json.dumps(event).encode()
    return c.post("/api/paddle/webhook", content=raw,
                  headers={"Paddle-Signature": paddle.sign_for_tests(secret, raw), "Content-Type": "application/json"})


def sub_event(user_id, status, price, occurred, event_id, sub_id="sub_1"):
    return {"event_id": event_id, "event_type": "subscription.updated", "occurred_at": occurred,
            "data": {"id": sub_id, "status": status, "customer_id": "ctm_1",
                     "custom_data": {"user_id": user_id}, "items": [{"price": {"id": price}}],
                     "current_billing_period": {"ends_at": "2027-01-06T00:00:00Z"}}}


def test_paddle_signature():
    raw = b'{"a":1}'
    h = paddle.sign_for_tests("s", raw, ts=1000)
    assert paddle.verify_signature("s", h, raw, now=1000)
    assert not paddle.verify_signature("s", h, raw + b" ", now=1000)
    assert not paddle.verify_signature("otro", h, raw, now=1000)
    assert not paddle.verify_signature("s", h, raw, now=5000)       # demasiado antiguo


def test_paddle_plans_downgrade_and_grace(env):
    s, app, c = env
    register(c)
    auth = app_token(c)
    me = c.get("/api/v1/me", headers=auth).json()
    uid = me["user_id"]
    assert c.post("/api/paddle/webhook", content=b"{}", headers={"Paddle-Signature": "ts=1;h1=x"}).status_code == 401
    assert webhook(c, sub_event(uid, "active", "pri_normal", "2026-12-01T10:00:00Z", "evt_1")).status_code == 200
    assert c.get("/api/v1/me", headers=auth).json()["plan"] == "normal"
    for i in range(3):
        assert upload(c, auth, stem=f"session-2026120{i + 1}-210000").status_code == 200
    # mismo evento repetido y evento antiguo que llega tarde: no cambian nada
    webhook(c, sub_event(uid, "active", "pri_normal", "2026-12-01T10:00:00Z", "evt_1"))
    webhook(c, sub_event(uid, "active", "pri_pro", "2026-12-02T10:00:00Z", "evt_2"))
    assert c.get("/api/v1/me", headers=auth).json()["plan"] == "pro"
    webhook(c, sub_event(uid, "active", "pri_normal", "2026-11-30T10:00:00Z", "evt_old"))
    assert c.get("/api/v1/me", headers=auth).json()["plan"] == "pro"
    # no se puede borrar la cuenta con la suscripción activa
    assert c.post("/api/v1/account/delete", headers=H, json={"password": "secreto123"}).status_code == 409
    # cancelada: vuelve a Gratis (1 sesión) con 3 subidas → solo lectura y fecha de borrado
    webhook(c, sub_event(uid, "canceled", "pri_pro", "2026-12-05T10:00:00Z", "evt_3"))
    me = c.get("/api/v1/me", headers=auth).json()
    assert me["plan"] == "free" and me["over_limit"] and me["delete_after"]
    assert upload(c, auth, stem="session-20261210-210000").status_code == 402
    store = app.state.storage
    with app.state.sessionmaker() as db:
        assert service.cleanup(s, db, store)["deleted_over_limit"] == 0          # aún en gracia
        later = utcnow() + timedelta(days=s.grace_days + 1)
        assert service.cleanup(s, db, store, now=later)["deleted_over_limit"] == 2
        left = db.query(CloudSession).all()
        assert [x.stem for x in left] == ["session-20261203-210000"]            # se queda la más reciente
        user = db.get(User, uid)
        assert user.over_limit_since is None
    assert len(list((Path(s.local_storage_dir) / "u" / uid).iterdir())) == 1
    # ya sin suscripción activa se puede borrar la cuenta (y sus archivos). La limpieza «60 días
    # después» también caducó la sesión del navegador: se vuelve a entrar.
    c.post("/api/v1/auth/login", json={"email": "dj@example.com", "password": "secreto123"})
    assert c.post("/api/v1/account/delete", headers=H, json={"password": "secreto123"}).status_code == 200
    assert not (Path(s.local_storage_dir) / "u" / uid).exists()


def test_stale_uploads_are_cleaned(env):
    s, app, c = env
    register(c)
    auth = app_token(c)
    r = c.post("/api/v1/sessions", headers=auth, json={"stem": "session-a", "session": session_json(),
                                                     "files": {"peaks": {"size": 10}}})
    assert r.status_code == 200
    with app.state.sessionmaker() as db:
        assert service.cleanup(s, db, app.state.storage)["stale_uploads"] == 0
        out = service.cleanup(s, db, app.state.storage, now=utcnow() + timedelta(hours=s.stale_upload_hours + 1))
        assert out["stale_uploads"] == 1


def test_complete_requires_all_files(env):
    s, app, c = env
    register(c)
    auth = app_token(c)
    r = c.post("/api/v1/sessions", headers=auth, json={"stem": "session-a", "session": session_json(),
                                                     "files": {"peaks": {"size": 10}}}).json()
    assert c.post(f"/api/v1/sessions/{r['id']}/complete", headers=auth).status_code == 409
    t = r["uploads"]["peaks"]
    assert c.put(t["url"], content=b"x" * 11, headers=t["headers"]).status_code == 400   # tamaño distinto
    assert c.put(t["url"], content=b"x" * 10, headers={"Content-Type": "text/plain"}).status_code == 400
    assert c.put(t["url"], content=b"x" * 10, headers=t["headers"]).status_code == 200
    assert c.post(f"/api/v1/sessions/{r['id']}/complete", headers=auth).status_code == 200


def test_app_tokens_revocable(env):
    s, app, c = env
    register(c)
    auth = app_token(c)
    toks = c.get("/api/v1/tokens").json()["tokens"]
    assert len(toks) == 1 and toks[0]["name"] == "PC"
    assert c.delete(f"/api/v1/tokens/{toks[0]['id']}", headers=H).status_code == 200
    assert TestClient(app).get("/api/v1/me", headers=auth).status_code == 401


def test_s3_storage_presigned_urls():
    pytest.importorskip("boto3")
    from rkbx_cloud.storage import S3Storage
    st = S3Storage("https://cuenta.r2.cloudflarestorage.com", "rkbx", "auto", "AK", "SK")
    up = st.upload_target("u/1/2/audio.flac", "audio/flac", 100, 600)
    assert up["method"] == "PUT" and up["headers"] == {"Content-Type": "audio/flac"}
    assert up["url"].startswith("https://cuenta.r2.cloudflarestorage.com/rkbx/u/1/2/audio.flac?")
    assert "X-Amz-Signature=" in up["url"] and "X-Amz-Expires=600" in up["url"]
    down = st.download_url("u/1/2/audio.flac", 3600, "audio/flac", "s.flac")
    assert "response-content-disposition=attachment" in down and "X-Amz-Expires=3600" in down


def test_two_devices_max(env):
    # Decisión del usuario: la cuenta solo se activa en 2 PCs con la app; el tercero se rechaza,
    # el mismo PC puede volver a entrar sin ocupar otro hueco y desconectar libera el hueco.
    s, app, c = env
    register(c)

    def login(device):
        return c.post("/api/v1/auth/token", json={"email": "dj@example.com", "password": "secreto123",
                                                 "device_id": device})
    assert login("pc-1").status_code == 200
    assert login("pc-2").status_code == 200
    third = login("pc-3")
    assert third.status_code == 409 and "2 equipos" in third.json()["error"]
    again = login("pc-1")                                       # mismo PC: sustituye su conexión
    assert again.status_code == 200
    toks = c.get("/api/v1/tokens").json()
    assert toks["max_devices"] == 2 and len(toks["tokens"]) == 2
    # el navegador no cuenta
    c.post("/api/v1/auth/login", json={"email": "dj@example.com", "password": "secreto123"})
    pc2 = next(t for t in c.get("/api/v1/tokens").json()["tokens"])
    assert c.delete(f"/api/v1/tokens/{pc2['id']}", headers=H).status_code == 200
    assert login("pc-3").status_code == 200


def test_same_pc_with_other_device_id(env):
    # Visto en real: el mismo PC llegaba con otro identificador (app instalada y desde el código,
    # reinstalación) y daba «máximo de equipos». El nombre del equipo que envía la app también vale.
    s, app, c = env
    register(c)

    def login(device, name):
        return c.post("/api/v1/auth/token", json={"email": "dj@example.com", "password": "secreto123",
                                                 "device_id": device, "name": name})
    assert login("a", "App de escritorio (PC-SALON)").status_code == 200
    assert login("b", "App de escritorio (PORTATIL)").status_code == 200
    assert login("c", "App de escritorio (PC-SALON)").status_code == 200   # mismo PC, otro id
    assert login("d", "App de escritorio (OTRO)").status_code == 409
    c.post("/api/v1/auth/login", json={"email": "dj@example.com", "password": "secreto123"})
    assert len(c.get("/api/v1/tokens").json()["tokens"]) == 2


def test_landing_demo_comes_from_the_session_engine():
    """La demo de la landing está generada con el motor real y la biblioteca de ejemplo."""
    import importlib.util
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("make_landing_demo", root / "cloud/tools/make_landing_demo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from rkbx_practice.library.memory_library import InMemoryLibrary
    lib = InMemoryLibrary.load_json(root / "data" / "demo_library.json")
    saved = json.loads((root / "cloud/rkbx_cloud/web/demo_sessions.json").read_text(encoding="utf-8"))
    node = next(n for n in lib._nodes.values() if n.name == "Warmup")
    assert mod.run(lib.tracks_of(node.id), 4, True, "moderate") == saved["playlists"]["Warmup"]["4|moderate|0"]
    # sin mitad/doble tempo (por defecto en la demo) no hay saltos de 64 a 124 BPM
    default = saved["playlists"]["Warmup"]["4|moderate|0"]["tracks"]
    assert all(t.get("mult", 1.0) == 1.0 for t in default)


def test_public_demo(env):
    """Un administrador elige una de sus sesiones como demo: se ve en /demo sin enlace ni cuenta."""
    s, app, c = env
    register(c)
    auth = app_token(c)
    sid = upload(c, auth).json()["id"]
    assert c.get("/api/v1/demo").json() == {"available": False, "url": None}
    assert c.get("/demo/", follow_redirects=False).status_code == 303
    assert c.post(f"/api/v1/sessions/{sid}/demo", headers=H).status_code == 403      # no es admin
    with app.state.sessionmaker() as db:
        db.query(User).one().is_admin = True
        db.commit()
    assert c.post(f"/api/v1/sessions/{sid}/demo", headers=H).status_code == 200
    assert c.get("/api/v1/sessions").json()["sessions"][0]["is_demo"]
    guest = TestClient(app)
    page = guest.get("/demo/")
    assert page.status_code == 200 and "noindex" in page.text and 'fetch("api/sessions")' in page.text
    assert guest.get("/api/v1/demo").json()["available"]
    assert guest.get("/demo/api/sessions").json()[0]["id"] == sid
    assert guest.get(f"/demo/api/session/{sid}").json()["mixer_file"] == "mixer"
    assert guest.get(f"/demo/audio/{sid}", follow_redirects=False).status_code == 302
    assert guest.get("/demo/api/session/otra").status_code == 404
    # la demo no se borra aunque sobren sesiones tras bajar de plan
    with app.state.sessionmaker() as db:
        assert service.cleanup(s, db, app.state.storage, now=utcnow() + timedelta(days=999))["deleted_over_limit"] == 0
    c.post("/api/v1/auth/login", json={"email": "dj@example.com", "password": "secreto123"})
    assert c.delete("/api/v1/demo", headers=H).status_code == 200
    assert guest.get("/demo/api/sessions").status_code == 404


def test_share_links_only_on_paid_plans(mail_env):
    """Decisión del usuario: los enlaces privados son solo de los planes de pago."""
    s, app, c, sent = mail_env
    register(c)
    c.post("/api/v1/auth/confirm", json={"token": _confirm_token(sent)})
    auth = app_token(c)
    sid = upload(c, auth).json()["id"]
    r = c.post(f"/api/v1/sessions/{sid}/shares", headers=H, json={"guests": [GUEST], "declaration": True})
    assert r.status_code == 402 and "planes de pago" in r.json()["error"]
    assert c.get("/api/v1/me", headers=auth).json()["can_share"] is False
    plans = {p["key"]: p["share_links"] for p in c.get("/api/v1/plans").json()["plans"]}
    assert plans == {"free": False, "normal": True, "pro": True}
    # con plan de pago se puede; si vuelve al gratis, el enlace deja de funcionar (y vuelve al pagar)
    _set_plan(app, "dj@example.com", "pro")
    link = new_link(c, sid)
    url = link["url"].replace("http://testserver", "")
    guest = TestClient(app)
    assert guest.get(url).status_code == 200
    _set_plan(app, "dj@example.com", "free")
    assert guest.get(url).status_code == 410
    assert c.get(f"/api/v1/sessions/{sid}/shares", headers=H).json()["shares"][0]["state"] == "paused"
    _set_plan(app, "dj@example.com", "pro")
    assert guest.get(url).status_code == 200


def test_logged_in_home_goes_to_review(env):
    """Decisión del usuario: con la sesión iniciada, la portada lleva a la revisión de sesiones."""
    s, app, c = env
    assert c.get("/", follow_redirects=False).status_code == 200          # sin cuenta: landing
    register(c)
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/r/"
    assert c.get("/?web=1", follow_redirects=False).status_code == 200    # «Ver la web»
    r = c.get("/en/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/en/r/"
    assert 'href="/?web=1"' in c.get("/cuenta").text


# ------------------------------------------------------------ confirmación del correo
@pytest.fixture
def mail_env(tmp_path, monkeypatch):
    """Servidor con SMTP: las cuentas nuevas tienen que confirmar el correo."""
    from rkbx_cloud import mail
    sent = []
    monkeypatch.setattr(mail, "send", lambda s, to, subject, body: sent.append((to, subject, body)) or True)
    s = make_settings(tmp_path, smtp_host="smtp.example", smtp_from="no-reply@example.com")
    app = create_app(s)
    return s, app, TestClient(app), sent


def _confirm_token(sent):
    import re
    return re.search(r"confirm=([\w-]+)", sent[-1][2]).group(1)


def test_new_account_must_confirm_email(mail_env):
    s, app, c, sent = mail_env
    assert register(c).json()["confirm_email"] is True
    assert len(sent) == 1 and sent[0][0] == "dj@example.com" and "soporte@mixreplay.com" in sent[0][2]
    me = c.get("/api/v1/me", headers=H).json()
    assert me["email_confirmed"] is False and me["support_email"] == "soporte@mixreplay.com"
    # sin confirmar: entra en la web, pero no conecta la app ni sube
    r = c.post("/api/v1/auth/token", json={"email": "dj@example.com", "password": "secreto123", "name": "PC"})
    assert r.status_code == 403 and r.json()["code"] == "email_unconfirmed"
    assert c.post("/api/v1/sessions", headers=H, json={}).status_code == 403
    # reenviar anula el enlace anterior
    old = _confirm_token(sent)
    assert c.post("/api/v1/auth/confirm/resend", headers=H).status_code == 200
    new = _confirm_token(sent)
    assert c.post("/api/v1/auth/confirm", json={"token": old}).status_code == 400
    assert c.post("/api/v1/auth/confirm", json={"token": new}).status_code == 200
    assert c.get("/api/v1/me", headers=H).json()["email_confirmed"] is True
    app_token(c)                                         # ahora sí
    assert c.post("/api/v1/auth/confirm", json={"token": new}).status_code == 400   # un solo uso


def test_resend_confirmation_from_app_login(mail_env):
    """La app aún no tiene token: reenvía el correo con correo y contraseña."""
    s, app, c, sent = mail_env
    register(c)
    c.cookies.clear()
    body = {"email": "dj@example.com", "password": "secreto123"}
    assert c.post("/api/v1/auth/confirm/resend-login", json={**body, "password": "mala"}).status_code == 401
    n = len(sent)
    r = c.post("/api/v1/auth/confirm/resend-login", json=body)
    assert r.status_code == 200 and r.json() == {"ok": True} and len(sent) == n + 1
    assert c.post("/api/v1/auth/confirm", json={"token": _confirm_token(sent)}).status_code == 200
    r = c.post("/api/v1/auth/confirm/resend-login", json=body)
    assert r.json() == {"ok": True, "confirmed": True} and len(sent) == n + 1
    app_token(c)


def test_password_reset_confirms_email(mail_env):
    s, app, c, sent = mail_env
    register(c)
    c.post("/api/v1/auth/forgot", json={"email": "dj@example.com"})
    import re
    tok = re.search(r"reset=([\w-]+)", sent[-1][2]).group(1)
    assert c.post("/api/v1/auth/reset", json={"token": tok, "password": "nuevaclave1"}).status_code == 200
    app_token(c, password="nuevaclave1")


def test_unconfirmed_accounts_are_deleted(mail_env):
    s, app, c, sent = mail_env
    register(c)
    register(c, email="ok@example.com")
    c.post("/api/v1/auth/confirm", json={"token": _confirm_token(sent)})
    from sqlalchemy import select
    with app.state.sessionmaker() as db:
        out = service.cleanup(s, db, app.state.storage, now=utcnow() + timedelta(days=8))
        assert out["unconfirmed_users"] == 1
        assert [u.email for u in db.scalars(select(User)).all()] == ["ok@example.com"]


def test_without_smtp_accounts_are_confirmed(env):
    s, app, c = env
    assert register(c).json()["confirm_email"] is False
    app_token(c)


def test_old_database_gets_column(tmp_path):
    """Una base creada antes de la confirmación: se añade la columna y las cuentas quedan confirmadas."""
    import sqlite3
    db = tmp_path / "old.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE users (id VARCHAR(32) PRIMARY KEY, email VARCHAR(320), password_hash VARCHAR(255), "
                "created_at TIMESTAMP, terms_accepted_at TIMESTAMP, is_admin BOOLEAN, plan_override VARCHAR(16), "
                "paddle_customer_id VARCHAR(64), over_limit_since TIMESTAMP)")
    con.execute("INSERT INTO users VALUES ('u1','old@example.com','x','2026-01-01 00:00:00',NULL,0,NULL,NULL,NULL)")
    con.commit(); con.close()
    from rkbx_cloud.db import make_engine, make_sessionmaker
    Session = make_sessionmaker(make_engine(f"sqlite:///{db}"))
    with Session() as s:
        assert s.get(User, "u1").email_confirmed_at is not None


def test_legal_pages_not_indexed(env):
    """Términos y privacidad llevan los datos del titular: fuera de los buscadores (pedido del usuario)."""
    s, app, c = env
    for path in ("/terminos", "/privacidad", "/en/terms", "/en/privacy"):
        r = c.get(path)
        assert r.status_code == 200 and r.headers["x-robots-tag"] == "noindex, nofollow"
        assert '<meta name="robots" content="noindex, nofollow">' in r.text and 'rel="alternate"' not in r.text
        # los datos del titular y el correo no van escritos en el HTML (se montan con /static/legal.js)
        assert "03210475C" not in r.text and "Robledal" not in r.text and "soporte@" not in r.text
        assert 'src="/static/legal.js"' in r.text
    import base64, re
    x = re.findall(r'data-x="x([^"]+)"', c.get("/terminos").text)
    assert "03210475C" in base64.b64decode(x[0][::-1]).decode()
    assert c.get("/static/legal.js").status_code == 200
    assert "noindex" not in c.get("/").text.split("</head>")[0]


# ------------------------------------------------------------------ calibradores
def test_calibrator_submits_offsets(tmp_path):
    s = make_settings(tmp_path, offset_submissions_dir=str(tmp_path / "subs"))
    app = create_app(s)
    c = TestClient(app)
    register(c)
    H = app_token(c)
    table = {"version": "7.1.4", "module": "rekordbox.exe",
             "decks": {"1": {"bpm": {"chain": ["0x1", "0x2"], "type": "f32"}}},
             "global": {"crossfader": {"chain": ["0x3"], "type": "f32"}}}
    me = c.get("/api/v1/me", headers=H).json()
    assert me["is_calibrator"] is False and me["can_calibrate"] is False
    assert c.post("/api/v1/offsets/submit", headers=H, json={"offsets": table}).status_code == 403
    with app.state.sessionmaker() as db:
        db.query(User).one().is_calibrator = True
        db.commit()
    me = c.get("/api/v1/me", headers=H).json()
    assert me["is_calibrator"] is True and me["can_calibrate"] is True and me["is_admin"] is False
    for bad in ({"version": "../x", "decks": {}}, {"version": "signatures", "decks": {}}, {"version": "7.1.4"}, []):
        assert c.post("/api/v1/offsets/submit", headers=H, json={"offsets": bad}).status_code == 400
    r = c.post("/api/v1/offsets/submit", headers=H, json={"offsets": table, "note": "DDJ-400"})
    assert r.status_code == 200, r.text
    files = list((tmp_path / "subs" / "7.1.4").glob("*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["offsets"] == table and saved["note"] == "DDJ-400" and saved["submitted_by"] == "dj@example.com"
    assert saved["fields"] == ["bpm:1", "crossfader"]
    assert not (Path(s.offsets_dir) / "7.1.4.json").exists()        # nunca se publica solo


def test_set_calibrator_cli(tmp_path, capsys):
    from rkbx_cloud.__main__ import main
    s = make_settings(tmp_path)
    c = TestClient(create_app(s))
    register(c)
    import os
    os.environ["DATABASE_URL"] = s.database_url
    try:
        assert main(["set-calibrator", "dj@example.com"]) == 0
        assert "calibrador" in capsys.readouterr().out
        assert c.get("/api/v1/me", headers=app_token(c)).json()["is_calibrator"] is True
    finally:
        del os.environ["DATABASE_URL"]


# ------------------------------------------------------------------ panel de administración
def test_admin_panel(tmp_path):
    s = make_settings(tmp_path, offset_submissions_dir=str(tmp_path / "subs"), offsets_dir=str(tmp_path / "offs"))
    app = create_app(s)
    c = TestClient(app)
    register(c)
    H = app_token(c)
    other = TestClient(app)
    register(other, "otro@example.com")
    H2 = app_token(other, "otro@example.com")
    assert c.get("/api/v1/admin/metrics", headers=H).status_code == 403
    assert c.get("/admin", follow_redirects=False).status_code == 303
    with app.state.sessionmaker() as db:
        db.query(User).filter(User.email == "dj@example.com").one().is_admin = True
        db.commit()
    m = c.get("/api/v1/admin/metrics", headers=H).json()
    assert m["users"] == 2 and m["signups_7d"] == 2 and m["by_plan"]["free"] == 2 and len(m["signups_per_day"]) == 30
    page = c.get("/admin", headers=H)
    assert page.status_code == 200 and "Panel de administración" in page.text
    users = c.get("/api/v1/admin/users?q=otro", headers=H).json()
    assert users["total"] == 1
    uid = users["users"][0]["id"]
    r = c.post(f"/api/v1/admin/users/{uid}", headers=H, json={"plan": "pro", "is_calibrator": True})
    assert r.status_code == 200 and r.json()["plan"] == "pro" and r.json()["is_calibrator"] is True
    assert c.get("/api/v1/admin/users?role=calibrator", headers=H).json()["total"] == 1
    m = c.get("/api/v1/admin/metrics", headers=H).json()
    assert m["by_plan"]["pro"] == 1 and m["mrr_eur"] == 0          # el plan puesto a mano no se cobra
    assert c.post(f"/api/v1/admin/users/{uid}", headers=H, json={"plan": "gold"}).status_code == 400
    me_id = c.get("/api/v1/admin/users?q=dj@", headers=H).json()["users"][0]["id"]
    assert c.post(f"/api/v1/admin/users/{me_id}", headers=H, json={"is_admin": False}).status_code == 400
    # el calibrador envía y el administrador aprueba
    table = {"version": "7.1.4", "decks": {"1": {"bpm": {"chain": ["0x1"], "type": "f32"}}}}
    assert other.post("/api/v1/offsets/submit", headers=H2, json={"offsets": table}).status_code == 200
    assert c.post("/api/v1/offsets/submit", headers=H, json={"offsets": table, "note": "dup"}).status_code == 200
    subs = c.get("/api/v1/admin/offsets", headers=H).json()["submissions"]
    assert len(subs) == 2
    subs = [x for x in subs if x["submitted_by"] == "otro@example.com"]
    cmp = c.get("/api/v1/admin/offsets/compare/7.1.4", headers=H).json()
    assert len(cmp["columns"]) == 2 and cmp["rows"] == [
        {"field": "deck 1 · bpm", "values": ["f32 0x1", "f32 0x1"], "agree": True, "differ": False}]
    path = f"/api/v1/admin/offsets/7.1.4/{subs[0]['id']}"
    assert c.get(path, headers=H).json() == table
    assert c.get("/api/v1/admin/offsets/..%2f/x", headers=H).status_code == 404
    assert c.post(path, headers=H, json={"action": "approve"}).status_code == 200
    published = json.loads((tmp_path / "offs" / "7.1.4.json").read_text(encoding="utf-8"))
    assert published["decks"] == table["decks"]
    assert c.get("/api/v1/offsets", headers=H).json()  # la lista pública sigue funcionando
    assert c.get("/api/v1/admin/offsets", headers=H).json()["submissions"] == []   # el duplicado se cierra
    # versión ya validada: nadie puede volver a enviarla (ni conseguir otra recompensa por ella)
    r = other.post("/api/v1/offsets/submit", headers=H2, json={"offsets": table})
    assert r.status_code == 409 and r.json()["code"] == "already_published"
    assert c.get("/api/v1/admin/metrics", headers=H2).status_code == 403


# ------------------------------------------------------------------ códigos Fundador
def test_founder_codes(tmp_path):
    from datetime import datetime, timezone
    from rkbx_cloud import founder
    s = make_settings(tmp_path, offset_submissions_dir=str(tmp_path / "subs"), offsets_dir=str(tmp_path / "offs"))
    app = create_app(s)
    c = TestClient(app)
    register(c)
    H = app_token(c)
    with app.state.sessionmaker() as db:
        db.query(User).one().is_admin = True
        db.commit()
    assert c.get("/api/v1/founder").json() == {"started": False, "start": None, "end": None, "active": True,
                                               "months": 6}
    code = c.post("/api/v1/admin/founder", headers=H, json={"plan": "pro", "months": 3, "max_uses": 1}).json()
    assert code["code"].startswith("FUND-")
    promo = c.get("/api/v1/founder").json()
    assert promo["started"] and promo["active"]
    start, end = datetime.fromisoformat(promo["start"]), datetime.fromisoformat(promo["end"])
    assert 181 <= (end - start).days <= 184                                   # 6 meses
    other = TestClient(app)
    register(other, "f@example.com")
    H2 = app_token(other, "f@example.com")
    r = other.post("/api/v1/founder/redeem", headers=H2, json={"code": code["code"].lower()})
    assert r.status_code == 200 and r.json()["plan"] == "pro"
    me = other.get("/api/v1/me", headers=H2).json()
    assert me["plan"] == "pro" and me["promo"]["plan"] == "pro"
    assert other.post("/api/v1/founder/redeem", headers=H2, json={"code": code["code"]}).status_code == 409
    assert other.post("/api/v1/founder/redeem", headers=H2, json={"code": "FUND-NOPE-NOPE"}).status_code == 404
    assert c.get("/api/v1/admin/metrics", headers=H).json()["mrr_eur"] == 0     # regalado: no se cobra
    # aprobar una calibración crea un código de recompensa
    table = {"version": "7.1.4", "decks": {"1": {"bpm": {"chain": ["0x1"], "type": "f32"}}}}
    with app.state.sessionmaker() as db:
        db.query(User).filter(User.email == "f@example.com").one().is_calibrator = True
        db.commit()
    other.post("/api/v1/offsets/submit", headers=H2, json={"offsets": table})
    sub = c.get("/api/v1/admin/offsets", headers=H).json()["submissions"][0]
    res = c.post(f"/api/v1/admin/offsets/7.1.4/{sub['id']}", headers=H, json={"action": "approve"}).json()
    assert res["reward_code"].startswith("FUND-")
    codes = c.get("/api/v1/admin/founder", headers=H).json()["codes"]
    assert {x["reason"] for x in codes} == {"feedback", "calibration"}
    # pasados los 6 meses: ni se crean ni se canjean
    with app.state.sessionmaker() as db:
        later = founder.add_months(datetime.now(timezone.utc), 7)
        assert founder.promo_status(s, db, later)["active"] is False
        u = db.query(User).filter(User.email == "dj@example.com").one()
        import pytest as _p
        with _p.raises(service.ServiceError):
            founder.redeem(s, db, u, res["reward_code"], now=later)
        with _p.raises(service.ServiceError):
            founder.create_code(s, db, "normal", 1, now=later)


def test_profile_saved(env):
    s, app, c = env
    register(c)
    H = app_token(c)
    assert c.get("/api/v1/me", headers=H).json()["profile"] is None
    assert c.post("/api/v1/me/profile", headers=H, json={"decks": 5, "level": "pro"}).status_code == 400
    r = c.post("/api/v1/me/profile", headers=H, json={"decks": 4, "level": "beginner", "controller": "DDJ-FLX4"})
    assert r.status_code == 200
    assert c.get("/api/v1/me", headers=H).json()["profile"]["decks"] == 4
    with app.state.sessionmaker() as db:
        db.query(User).one().is_admin = True
        db.commit()
    m = c.get("/api/v1/admin/metrics", headers=H).json()
    assert m["levels"] == {"beginner": 1} and m["controllers"] == {"DDJ-FLX4": 1} and m["decks"] == {"4": 1}


# ------------------------------------------------------------------ origen de las visitas (UTM)
def test_utm_sources(tmp_path):
    s = make_settings(tmp_path, download_url="https://dl.example.com/setup.exe")
    app = create_app(s)
    c = TestClient(app)
    r = c.get("/?utm_source=Reddit&utm_campaign=lanzamiento", headers={"Accept-Language": "es"})
    assert r.status_code == 200 and c.cookies.get("rkbx_src") == "reddit"
    c.get("/?utm_source=otro")                                  # el primero se queda
    assert c.cookies.get("rkbx_src") == "reddit"
    r = c.get("/descargar", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "https://dl.example.com/setup.exe"
    register(c)
    plain = TestClient(app)
    plain.get("/descargar?utm_source=<bad>", follow_redirects=False)
    register(plain, "otro@example.com")
    with app.state.sessionmaker() as db:
        db.query(User).filter(User.email == "dj@example.com").one().is_admin = True
        db.commit()
    m = c.get("/api/v1/admin/metrics", headers=app_token(c)).json()
    rows = {r["source"]: r for r in m["sources"]}
    assert rows["reddit"]["downloads"] == 1 and rows["reddit"]["signups"] == 1
    assert rows[""]["downloads"] == 1 and rows[""]["signups"] == 1


def test_downloads_dir(tmp_path):
    d = tmp_path / "dl"
    d.mkdir()
    (d / "MixReplay-Setup-1.0.0.exe").write_bytes(b"MZ123")
    c = TestClient(create_app(make_settings(tmp_path, downloads_dir=str(d))))
    r = c.get("/descargas/MixReplay-Setup-1.0.0.exe")
    assert r.status_code == 200 and r.content == b"MZ123" and "attachment" in r.headers["content-disposition"]
    assert c.get("/descargas/..%2fdb.sqlite").status_code == 404
    assert c.get("/descargas/nope.exe").status_code == 404


def test_session_state_and_sandbox_billing_admin_only(env):
    """`/api/v1/session` nunca da 401; en sandbox los pagos solo se activan para administradores."""
    s, app, c = env
    assert s.paddle_env == "sandbox"
    r = c.get("/api/v1/session")
    assert r.status_code == 200 and r.json()["logged_in"] is False
    assert c.get("/api/v1/billing/config").json()["enabled"] is False          # anónimo
    plans_ = {p["key"]: p for p in c.get("/api/v1/plans").json()["plans"]}
    assert plans_["normal"]["available"] is False                               # landing: «Próximamente»
    register(c)
    H = app_token(c)
    assert c.get("/api/v1/session", headers=H).json()["logged_in"] is True
    assert c.get("/api/v1/billing/config", headers=H).json()["enabled"] is False
    with app.state.sessionmaker() as db:
        db.query(User).one().is_admin = True
        db.commit()
    cfg = c.get("/api/v1/billing/config", headers=H).json()
    assert cfg["enabled"] is True and cfg["test"] is True
    s.paddle_env = "production"
    cfg = TestClient(app).get("/api/v1/billing/config").json()
    assert cfg["enabled"] is True and cfg["test"] is False


def test_sync_plan_rereads_subscription(env, monkeypatch, capsys):
    # Visto en real: la suscripción se guardó sin plan (precios que no cuadraban con .env) y la cuenta
    # se quedaba en «Gratis». `sync-plan` vuelve a pedirla a Paddle y la aplica.
    from rkbx_cloud import paddle
    from rkbx_cloud.__main__ import _db, _sync_plan
    from rkbx_cloud.db import Subscription, User
    from sqlalchemy import select
    s, app, c = env
    register(c)
    s.paddle_api_key = "pdl_live_x"
    S = _db(s)
    with S() as db:
        user = db.scalar(select(User))
        db.add(Subscription(id="sub_1", user_id=user.id, status="active", price_ids=["pri_viejo"], plan=None))
        db.commit()
    monkeypatch.setattr(paddle, "request", lambda *a, **k: {"data": {
        "id": "sub_1", "status": "active", "items": [{"price": {"id": "pri_normal"}}],
        "current_billing_period": {"ends_at": "2027-01-06T23:16:00Z"},
        "scheduled_change": {"action": "cancel"}}})
    with S() as db:
        user = db.scalar(select(User))
        assert _sync_plan(s, db, user) == 0
    assert "plan normal" in capsys.readouterr().out
    me = c.get("/api/v1/me").json()
    assert me["plan"] == "normal" and me["subscription"]["scheduled_change"] == "cancel"
