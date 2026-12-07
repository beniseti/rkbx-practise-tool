"""Pantalla de inicio (cuenta obligatoria) de punta a punta: Qt sin pantalla + servidor real (uvicorn).

Crear cuenta → «Te hemos enviado un correo» → «Ya lo he confirmado» sin confirmar (sigue esperando)
→ se confirma con el enlace del correo → «Ya lo he confirmado» entra. Y al volver a abrir, entra
solo con el token guardado.
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("fastapi")
uvicorn = pytest.importorskip("uvicorn")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:  # PySide6 sin instalar o sin las bibliotecas del sistema
    pytest.skip("PySide6 no disponible", allow_module_level=True)

from rkbx_cloud import mail  # noqa: E402
from rkbx_cloud.app import create_app  # noqa: E402
from rkbx_cloud.settings import Settings  # noqa: E402

from rkbx_practice.cloud import account  # noqa: E402
from rkbx_practice.cloud.client import Credentials  # noqa: E402
from rkbx_practice.config import AppConfig  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def server(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(mail, "send", lambda s, to, subject, body: sent.append((to, subject, body)) or True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    s = Settings(base_url=base, secret_key="k" * 32, database_url=f"sqlite:///{tmp_path}/db.sqlite",
                 local_storage_dir=str(tmp_path / "st"), cleanup_interval_h=0,
                 smtp_host="smtp.example", smtp_from="no-reply@example.com")
    srv = uvicorn.Server(uvicorn.Config(create_app(s), host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield base, sent
    srv.should_exit = True
    th.join(5)


def wait(app, cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def make_cfg(tmp_path, url):
    cfg = AppConfig()
    cfg.cloud.url = url
    cfg.cloud.credentials_file = str(tmp_path / "cloud.local.json")
    return cfg


def test_register_confirm_and_enter(app, server, tmp_path):
    from rkbx_practice.ui.login_window import PAGE_CONFIRM, LoginWindow
    url, sent = server
    cfg = make_cfg(tmp_path, url)
    lw = LoginWindow(cfg)
    got = []
    lw.accepted.connect(got.append)
    lw.tabs.buttons[1].click()
    lw.r_email.setText("dj@example.com")
    lw.r_pass.setText("secreto123")
    lw.r_btn.click()                                   # sin aceptar los términos: no se envía
    assert "términos" in lw.reg_msg.text() and not sent
    lw.r_terms.setChecked(True)
    lw.r_btn.click()
    assert wait(app, lambda: lw.pages.currentIndex() == PAGE_CONFIRM)
    assert "dj@example.com" in lw.confirm_text.text() and len(sent) == 1

    lw.c_btn.click()                                   # aún sin confirmar
    assert wait(app, lambda: "confirmada" in lw.confirm_msg.text())
    assert not got

    lw.resend_btn.click()
    assert wait(app, lambda: len(sent) == 2)
    token = re.search(r"confirm=([\w-]+)", sent[-1][2]).group(1)
    import urllib.request
    urllib.request.urlopen(urllib.request.Request(f"{url}/api/v1/auth/confirm", data=json.dumps(
        {"token": token}).encode(), headers={"Content-Type": "application/json"}))

    lw.c_btn.click()
    assert wait(app, lambda: bool(got))
    assert got[0].status == account.OK
    creds = Credentials.load(cfg.cloud.credentials_file)
    assert creds.token and creds.last_check and creds.email == "dj@example.com"
    lw.close()

    # Al volver a abrir: entra solo con el token guardado (comprobación en segundo plano).
    lw2 = LoginWindow(cfg)
    got2 = []
    lw2.accepted.connect(got2.append)
    assert wait(app, lambda: bool(got2))
    assert got2[0].status == account.OK
    lw2.close()


def test_wrong_password_and_offline(app, server, tmp_path):
    from rkbx_practice.ui.login_window import PAGE_LOGIN, LoginWindow
    url, _sent = server
    cfg = make_cfg(tmp_path, url)
    lw = LoginWindow(cfg)
    assert lw.pages.currentIndex() == PAGE_LOGIN       # sin token: directamente el formulario
    lw.l_email.setText("nadie@example.com")
    lw.l_pass.setText("mala-clave")
    lw.l_btn.click()
    assert wait(app, lambda: "No se pudo entrar" in lw.login_msg.text())
    lw.close()

    # Sin red, con una comprobación reciente: entra igual (sin conexión).
    creds = Credentials.load(cfg.cloud.credentials_file)
    creds.url, creds.email, creds.token, creds.last_check = "http://127.0.0.1:9", "dj@example.com", "t", time.time()
    creds.save()
    cfg.cloud.url = "http://127.0.0.1:9"                # puerto cerrado
    lw = LoginWindow(cfg)
    got = []
    lw.accepted.connect(got.append)
    assert wait(app, lambda: bool(got))
    assert got[0].status == account.OFFLINE
    lw.close()


def test_main_window_after_login_and_logout(app, tmp_path, monkeypatch):
    """Entrar abre la ventana principal; «Salir de la cuenta» la cierra y vuelve a la pantalla de inicio."""
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from rkbx_practice.app import PracticeController
    from rkbx_practice.library import InMemoryLibrary
    from rkbx_practice.ui import main_window as mw
    cfg = make_cfg(tmp_path, "http://127.0.0.1:9")    # sin servidor: entra «sin conexión»
    cfg.history.dir = str(tmp_path / "history")
    creds = Credentials.load(cfg.cloud.credentials_file)
    creds.url, creds.email, creds.token, creds.last_check = "http://127.0.0.1:9", "dj@example.com", "t", time.time()
    creds.save()
    lib = InMemoryLibrary.load_json(Path(__file__).parent / "fixtures" / "library.json")
    ctl = PracticeController(cfg, lib)
    ctl.use_demo_source()
    lw = mw.show_login(cfg, lib, ctl)
    assert wait(app, lambda: isinstance(getattr(app, "_main_window", None), mw.MainWindow)
                and app._main_window.isVisible())
    win = app._main_window
    assert win.account_state.status == account.OFFLINE and win.account_btn.isVisible()
    assert not lw.isVisible()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    win.logout_to_login()
    assert wait(app, lambda: not win.isVisible())
    assert app._login_window is not None and app._login_window.isVisible()
    assert Credentials.load(cfg.cloud.credentials_file).token is None
    assert ctl.poller is None                          # la lectura en vivo se paró
    app._login_window.close()


def test_login_not_required_without_server_or_with_env(monkeypatch):
    cfg = AppConfig()
    cfg.cloud.url = None
    assert account.login_required(cfg) is False
    cfg.cloud.url = "https://mixreplay.example"
    monkeypatch.setenv("RKBX_NO_LOGIN", "1")
    assert account.login_required(cfg) is False
