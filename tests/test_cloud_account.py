"""Cuenta obligatoria: cuándo se pide entrar (token, sin red, 30 días, 401). Sin red ni Qt."""

from __future__ import annotations

import time

from rkbx_practice.cloud import CloudError, Credentials
from rkbx_practice.cloud import account
from rkbx_practice.config import AppConfig

DAY = 86400.0


def make_cfg(url="https://mixreplay.example"):
    cfg = AppConfig()
    cfg.cloud.url = url
    return cfg


def fake_factory(result=None, error: CloudError | None = None, calls=None):
    class Fake:
        def __init__(self, url, token=None, language="es", timeout=None):
            if calls is not None:
                calls.append((url, token, timeout))

        def me(self):
            if error is not None:
                raise error
            return result
    return Fake


def creds(tmp_path, token="tok", last_check=None, url="https://mixreplay.example"):
    c = Credentials.load(tmp_path / "cloud.local.json")
    c.url, c.email, c.token, c.last_check = url, "dj@example.com", token, last_check
    c.save()
    return c


def test_login_required_rules():
    assert account.login_required(make_cfg(), environ={}) is True
    assert account.login_required(make_cfg(None), environ={}) is False          # sin servidor
    assert account.login_required(make_cfg(), environ={"RKBX_NO_LOGIN": "1"}) is False


def test_no_token_asks_for_login(tmp_path):
    calls = []
    out = account.check_account(make_cfg(), creds(tmp_path, token=None), client_factory=fake_factory(calls=calls))
    assert out.status == account.LOGIN and calls == []            # sin token no hay red


def test_ok_saves_last_check(tmp_path):
    calls = []
    c = creds(tmp_path)
    out = account.check_account(make_cfg(), c, now=1000.0,
                                client_factory=fake_factory({"email": "dj@example.com"}, calls=calls))
    assert out.status == account.OK and out.account["email"] == "dj@example.com"
    assert calls[0][2] == account.CHECK_TIMEOUT_S                  # tiempo de espera corto
    assert Credentials.load(c.path).last_check == 1000.0


def test_401_forgets_token(tmp_path):
    c = creds(tmp_path, last_check=time.time())
    out = account.check_account(make_cfg(), c, client_factory=fake_factory(error=CloudError("no", 401)))
    assert out.status == account.LOGIN and out.message
    assert Credentials.load(c.path).token is None


def test_offline_within_30_days(tmp_path):
    now = 100 * DAY
    c = creds(tmp_path, last_check=now - 29 * DAY)
    out = account.check_account(make_cfg(), c, now=now,
                                client_factory=fake_factory(error=CloudError("sin red")))
    assert out.status == account.OFFLINE
    assert Credentials.load(c.path).token == "tok"                 # se conserva
    # servidor caído (5xx) cuenta como sin conexión
    out = account.check_account(make_cfg(), c, now=now,
                                client_factory=fake_factory(error=CloudError("caído", 502)))
    assert out.status == account.OFFLINE
    assert account.offline_days_left(c, now) == 1


def test_offline_after_30_days_asks_for_login(tmp_path):
    now = 100 * DAY
    c = creds(tmp_path, last_check=now - 31 * DAY)
    out = account.check_account(make_cfg(), c, now=now, client_factory=fake_factory(error=CloudError("sin red")))
    assert out.status == account.LOGIN and "30" in out.message
    c2 = creds(tmp_path, last_check=None)                           # nunca comprobada
    assert account.check_account(make_cfg(), c2, now=now,
                                 client_factory=fake_factory(error=CloudError("x"))).status == account.LOGIN


def test_token_from_another_server_is_not_used(tmp_path):
    c = creds(tmp_path, url="https://otro.example")
    calls = []
    out = account.check_account(make_cfg(), c, client_factory=fake_factory({}, calls=calls))
    assert out.status == account.LOGIN and calls == []


def test_remember_and_forget(tmp_path):
    c = creds(tmp_path, token=None)
    account.remember_login(c, "https://mixreplay.example/", "dj@example.com", "t2", now=5.0)
    c2 = Credentials.load(c.path)
    assert (c2.url, c2.token, c2.last_check) == ("https://mixreplay.example", "t2", 5.0)
    account.forget_login(c2)
    c3 = Credentials.load(c.path)
    assert c3.token is None and c3.last_check is None and c3.device_id == c.device_id


# --- Calibrar Rekordbox: solo administradores ---------------------------------

def test_can_calibrate_rules(tmp_path):
    cfg = make_cfg()
    assert account.can_calibrate(make_cfg(None), creds(tmp_path), environ={}) is True       # sin servidor
    assert account.can_calibrate(cfg, creds(tmp_path), environ={"RKBX_NO_LOGIN": "1"}) is True
    c = creds(tmp_path)
    assert account.can_calibrate(cfg, c, environ={}) is False                               # no admin
    c.is_admin = True
    assert account.can_calibrate(cfg, c, environ={}) is True
    c.token = None
    assert account.can_calibrate(cfg, c, environ={}) is False                               # sin token


def test_check_account_remembers_admin(tmp_path):
    c = creds(tmp_path)
    account.check_account(make_cfg(), c, now=1000.0,
                          client_factory=fake_factory({"email": "dj@example.com", "is_admin": True}))
    assert Credentials.load(c.path).is_admin is True
    account.check_account(make_cfg(), c, now=1001.0,
                          client_factory=fake_factory({"email": "dj@example.com"}))
    assert Credentials.load(c.path).is_admin is False


def test_remember_and_forget_admin(tmp_path):
    c = creds(tmp_path, token=None)
    account.remember_login(c, "https://mixreplay.example", "dj@example.com", "tok",
                           now=5.0, account={"is_admin": True})
    assert Credentials.load(c.path).is_admin is True
    account.forget_login(c)
    loaded = Credentials.load(c.path)
    assert loaded.is_admin is False and not loaded.token


def test_calibrator_can_calibrate_and_submits(tmp_path):
    cfg = make_cfg()
    c = creds(tmp_path)
    c.is_calibrator = True
    assert account.can_calibrate(cfg, c, environ={}) is True
    assert account.should_submit_offsets(cfg, c, environ={}) is True
    c.is_admin = True                                       # el administrador no se lo envía a sí mismo
    assert account.should_submit_offsets(cfg, c, environ={}) is False
    assert account.should_submit_offsets(cfg, creds(tmp_path), environ={"RKBX_NO_LOGIN": "1"}) is False


def test_calibrator_remembered(tmp_path):
    c = creds(tmp_path)
    account.check_account(make_cfg(), c, now=1000.0,
                          client_factory=fake_factory({"email": "dj@example.com", "is_calibrator": True}))
    assert Credentials.load(c.path).is_calibrator is True
    account.forget_login(c)
    assert Credentials.load(c.path).is_calibrator is False
