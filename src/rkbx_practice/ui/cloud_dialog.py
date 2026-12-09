"""Cuenta en la nube desde la ventana: ver el plan, salir de la cuenta y subir sesiones.

Menú Archivo → «Cuenta en la nube…» (o el chip de la cuenta en la cabecera). En el Histórico,
«☁ Subir a la nube». Con `cloud.auto_upload` cada sesión se sube al parar la grabación.

La cuenta es obligatoria (pantalla de inicio, ``login_window.py``): aquí ya se ha entrado, así que
«Salir de la cuenta» vuelve a la pantalla de inicio (`on_logout`). El formulario de entrar solo
aparece sin cuenta obligatoria (``RKBX_NO_LOGIN=1``, copias de desarrollo).
"""

from __future__ import annotations

import threading
import webbrowser

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from . import neon, theme
from .i18n import tr
from ..config import AppConfig


class _Worker(QObject):
    """Ejecuta una llamada de red en otro hilo y devuelve el resultado al hilo de la ventana."""
    progress = Signal(str, float)
    finished = Signal(object)
    failed = Signal(str)

    def run(self, fn, *args) -> None:
        def target():
            try:
                self.finished.emit(fn(*args))
            except Exception as exc:  # noqa: BLE001  (CloudError u otro: se muestra)
                self.failed.emit(str(exc))
        threading.Thread(target=target, name="cloud", daemon=True).start()


class CloudUploader(QObject):
    """Sube una sesión sin bloquear la ventana. Señales: progress(texto, 0..1), done(dict), failed(texto)."""
    progress = Signal(str, float)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, cfg: AppConfig, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.busy = False

    def start(self, json_path) -> None:
        from ..cloud import upload_session
        self.busy = True
        w = _Worker(self)
        w.finished.connect(self._ok)
        w.failed.connect(self._err)
        w.run(upload_session, self.cfg, json_path, lambda text, frac: self.progress.emit(text, frac))

    def _ok(self, out) -> None:
        self.busy = False
        self.done.emit(out)

    def _err(self, msg: str) -> None:
        self.busy = False
        self.failed.emit(msg)


def logged_in(cfg: AppConfig) -> bool:
    from ..cloud.client import credentials_for
    c = credentials_for(cfg)
    return bool(c.token and (c.url or cfg.cloud.url))


class CloudDialog(QDialog):
    def __init__(self, cfg: AppConfig, parent=None, on_logout=None, account_state=None):
        super().__init__(parent)
        from ..cloud.client import credentials_for
        self.cfg = cfg
        self.creds = credentials_for(cfg)
        self.on_logout = on_logout          # cuenta obligatoria: salir = volver a la pantalla de inicio
        self.account_state = account_state
        self.setWindowTitle(tr("Cuenta en la nube"))
        self.resize(520, 0)
        lay = QVBoxLayout(self)
        lay.setSizeConstraint(QVBoxLayout.SetMinimumSize)   # que nunca se aplasten los campos
        if theme.is_neon():
            lay.setContentsMargins(24, 20, 24, 18)
            lay.setSpacing(12)
            lay.addWidget(neon.kicker(tr("Tu cuenta"), "kickerCyan"))
            lay.addWidget(neon.title(tr("Cuenta en la nube"), 15))
        intro = QLabel(tr("Sube tus sesiones grabadas para revisarlas desde cualquier navegador y "
                          "compartirlas de forma privada."))
        intro.setWordWrap(True)
        intro.setProperty("role", "soft")
        lay.addWidget(intro)
        self.form_box = QWidget()
        form = QFormLayout(self.form_box)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        # El servidor es siempre el mismo (decisión del usuario): sale de cloud.url en config.json
        self.server = (cfg.cloud.url or self.creds.url or "").strip().rstrip("/")
        self.email = QLineEdit(self.creds.email or "")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        form.addRow(tr("Correo"), self.email)
        form.addRow(tr("Contraseña"), self.password)
        lay.addWidget(self.form_box)
        self.info_box = QFrame()
        self.info_box.setObjectName("card")
        il = QVBoxLayout(self.info_box)
        il.setContentsMargins(16, 12, 16, 12)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        il.addWidget(self.info)
        lay.addWidget(self.info_box)
        self.info_box.setVisible(False)          # vacía no se enseña (antes quedaba una tarjeta en blanco)
        self.auto = QCheckBox(tr("Subir cada sesión al parar la grabación"))
        self.auto.setChecked(cfg.cloud.auto_upload)
        self.auto.toggled.connect(self._set_auto)
        lay.addWidget(self.auto)
        row = QHBoxLayout()
        self.login_btn = QPushButton(tr("Entrar"))
        self.login_btn.setProperty("role", "primary")
        self.login_btn.clicked.connect(self._login)
        neon.glow(self.login_btn)
        self.logout_btn = QPushButton(tr("Salir de la cuenta"))
        self.logout_btn.clicked.connect(self._logout)
        self.web_btn = QPushButton(tr("🌐 Abrir mi cuenta"))
        self.web_btn.setToolTip(tr("Plan, sesiones en la nube, enlaces para compartir y pagos"))
        self.web_btn.clicked.connect(self._open_web)
        close = QPushButton(tr("Cerrar"))
        close.clicked.connect(self.accept)
        for b in (self.login_btn, self.logout_btn, self.web_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self._worker = _Worker(self)
        self._refresh_buttons()
        if self.creds.token:
            self._load_me()

    # ------------------------------------------------------------------
    def _info(self, text: str) -> None:
        self.info.setText(text)
        self.info_box.setVisible(bool(text))
        QTimer.singleShot(0, self._fit_info)

    def _fit_info(self) -> None:
        """La etiqueta con ajuste de línea no siempre pide su altura: se fija según el ancho."""
        w = self.info.width() if self.info.width() > 100 else 440
        self.info.setMinimumHeight(self.info.heightForWidth(w))

    def _refresh_buttons(self, busy: bool = False) -> None:
        on = bool(self.creds.token)
        # Con cuenta obligatoria ya se ha entrado: no hay formulario (otra cuenta = salir y entrar).
        self.form_box.setVisible(not on and self.on_logout is None)
        self.login_btn.setVisible(not on and self.on_logout is None)
        self.login_btn.setEnabled(not busy)
        self.login_btn.setText(tr("Entrar"))
        self.logout_btn.setEnabled(on and not busy)
        self.logout_btn.setVisible(on)
        self.web_btn.setEnabled(bool(self.server))
        self.auto.setEnabled(on)

    def _show_account(self, acc: dict) -> None:
        txt = tr("Conectado como {email} · plan {plan} · {used} de {max} sesiones · hasta {h:g} h cada una",
                 email=acc.get("email", ""), plan=acc.get("plan_label", "?"), used=acc.get("used_sessions", 0),
                 max=acc.get("max_sessions", 0), h=(acc.get("max_session_s") or 0) / 3600)
        if acc.get("over_limit"):
            txt += "\n" + tr("Tienes más sesiones de las que permite tu plan: no puedes subir más.")
        self._info(txt)

    def _load_me(self) -> None:
        from ..cloud.client import client_for
        self._info(tr("Comprobando la cuenta…"))
        w = _Worker(self)
        w.finished.connect(self._show_account)
        w.failed.connect(lambda m: self._info(
            tr("Conectado como {email}.", email=self.creds.email or "") + "\n" +
            tr("No se pudo comprobar la cuenta: {error}", error=m)))
        try:
            w.run(client_for(self.cfg, self.creds).me)
        except Exception as exc:  # noqa: BLE001
            self._info(str(exc))

    def _login(self) -> None:
        from ..cloud import CloudClient
        url, email, pw = self.server, self.email.text().strip(), self.password.text()
        if not url:
            self._info(tr("La nube no está configurada en esta copia de la app (cloud.url)."))
            return
        if not (email and pw):
            self._info(tr("Escribe el correo y la contraseña."))
            return
        self._info(tr("Entrando…"))
        self._refresh_buttons(busy=True)
        client = CloudClient(url, language=self.cfg.ui.language)

        def done(res):
            from ..cloud.account import remember_login
            remember_login(self.creds, url, email, res["token"], account=res.get("account"))
            self.password.clear()
            self._refresh_buttons()
            self._show_account(res.get("account") or {})

        def fail(msg):
            self._refresh_buttons()
            self._info(tr("No se pudo entrar: {error}", error=msg))
        w = _Worker(self)
        w.finished.connect(done)
        w.failed.connect(fail)
        w.run(client.login, email, pw, None, self.creds.device_id)

    def _logout(self) -> None:
        if self.on_logout is not None:            # cuenta obligatoria: vuelve a la pantalla de inicio
            self.accept()
            self.on_logout()
            return
        from ..cloud.client import client_for
        try:
            client_for(self.cfg, self.creds).logout()
        except Exception:  # noqa: BLE001  (sin red: se olvida el token igualmente)
            pass
        self.creds.token = None
        self.creds.save()
        self._info(tr("Sesión cerrada en este PC."))
        self._refresh_buttons()

    def _set_auto(self, on: bool) -> None:
        self.cfg.cloud.auto_upload = on
        if self.cfg.source_path is not None:
            from ..config import save_value
            save_value(self.cfg.source_path, ["cloud", "auto_upload"], on)

    def _open_web(self) -> None:
        if self.server:
            webbrowser.open(self.server + "/cuenta")
