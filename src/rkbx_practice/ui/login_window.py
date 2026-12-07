"""Pantalla de inicio: cuenta obligatoria para usar la app (decisión del usuario, diciembre 2026).

Se parece a ``/entrar`` de la web: tarjeta centrada sobre el fondo con cuadrícula y brillos, logo
de barras + «MIXREPLAY», pestañas **Entrar / Crear cuenta**. Tras crear la cuenta hay que confirmar
el correo (el servidor no da token hasta entonces): «Ya lo he confirmado» vuelve a intentarlo y
«Reenviar el correo» pide otro enlace. «He olvidado la contraseña» abre la web.

Al abrir, si ya hay un token guardado, se comprueba la cuenta en segundo plano (ver
``cloud/account.py``: sin red se entra igual durante 30 días). La señal ``accepted`` lleva un
``AccountCheck`` (``ok`` u ``offline``).
"""

from __future__ import annotations

import threading
import webbrowser

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from . import neon, theme
from .i18n import LANGUAGES, language, set_language, tr
from ..branding import APP_NAME
from ..cloud import account as acc
from ..cloud.client import CloudClient, CloudError, credentials_for

MIN_PASSWORD = 8
CARD_W = 460
PAGE_CHECK, PAGE_LOGIN, PAGE_REGISTER, PAGE_CONFIRM = range(4)


class _Task(QObject):
    """Llamada de red en otro hilo; devuelve el resultado o la excepción al hilo de la ventana."""
    done = Signal(object)
    error = Signal(object)

    def run(self, fn, *args) -> None:
        def target():
            try:
                self.done.emit(fn(*args))
            except Exception as exc:  # noqa: BLE001  (CloudError u otro: se muestra)
                self.error.emit(exc)
        threading.Thread(target=target, name="login", daemon=True).start()


def _field(label: str, edit: QLineEdit) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    lay.addWidget(neon.kicker(label))
    edit.setProperty("role", "big")
    lay.addWidget(edit)
    return w


def _big(button: QPushButton, small: bool = False) -> None:
    """Botón grande en píldora (solo con el tema neón; con los demás, el botón normal)."""
    if theme.is_neon():
        button.setStyleSheet("min-height: 24px; border-radius: 20px;" if small
                             else "min-height: 32px; border-radius: 24px; font-size: 12pt;")
    else:
        button.setMinimumHeight(36 if small else 40)


def _msg_label() -> QLabel:
    m = QLabel("")
    m.setWordWrap(True)
    m.setMinimumHeight(20)
    m.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return m


def _say(label: QLabel, text: str, kind: str = "error") -> None:
    label.setText(text)
    label.setProperty("role", kind)
    label.style().unpolish(label)
    label.style().polish(label)


class LoginWindow(QWidget):
    accepted = Signal(object)        # cloud.account.AccountCheck

    def __init__(self, cfg, check_first: bool = True, message: str = ""):
        super().__init__()
        self.cfg = cfg
        self.url = acc.server_url(cfg)
        self.creds = credentials_for(cfg)
        self._pending = (self.creds.email or "", "")      # correo y contraseña a la espera de confirmar
        self._busy = False
        self._tasks: list[_Task] = []
        self.setWindowTitle(APP_NAME)
        self.resize(940, 760)
        self.setMinimumSize(560, 640)
        self._build()
        if check_first and self.creds.token:
            self._check()
        else:
            self._show(PAGE_LOGIN)
            if message:
                _say(self.login_msg, tr(message), "warn")

    # ------------------------------------------------------------------ construcción
    def _build(self) -> None:
        old = self.layout()
        if old is not None:                         # cambio de idioma: se rehace todo
            QWidget().setLayout(old)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        # Con los temas sin pantalla de inicio propia (Rekordbox, Material, Sistema): lo mínimo.
        if theme.is_neon():
            self.setStyleSheet("")
        elif theme.current == "system":          # colores de Windows (paleta del sistema)
            self.setStyleSheet(_FALLBACK_QSS.format(PANEL="palette(base)", BG="palette(window)", BORDER="palette(mid)",
                                                    ACCENT="palette(highlight)", ON="palette(highlighted-text)",
                                                    DIM="palette(dark)"))
        else:
            self.setStyleSheet(_FALLBACK_QSS.format(PANEL=theme.PANEL, BG=theme.BG, BORDER=theme.BORDER,
                                                    ACCENT=theme.ACCENT, ON=theme.ON_ACCENT, DIM=theme.TEXT_DIM))
        self.bg = neon.NeonBackground(glows=[(0.42, 0.42, 0.42, theme.PINK, 0.20),
                                             (0.62, 0.66, 0.36, theme.CYAN, 0.16)])
        outer.addWidget(self.bg)
        root = QVBoxLayout(self.bg)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setObjectName("header")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(24, 18, 24, 18)
        hl.addWidget(neon.brand(26))
        hl.addStretch(1)
        for code in LANGUAGES:
            b = QPushButton(code.upper())
            b.setProperty("role", "chip")
            b.setCheckable(True)
            b.setChecked(code == language())
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, code=code: self._set_language(code))
            hl.addWidget(b)
        root.addWidget(header)

        mid = QHBoxLayout()
        mid.setContentsMargins(16, 24, 16, 24)
        mid.addStretch(1)
        self.card = QFrame()
        self.card.setObjectName("loginCard")
        self.card.setFixedWidth(CARD_W)
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(32, 30, 32, 28)
        cl.setSpacing(18)
        self.title = neon.title(tr("Entra en tu cuenta"), 19)
        cl.addWidget(self.title)
        self.tabs = neon.Segmented([tr("Entrar"), tr("Crear cuenta")])
        self.tabs.group.idClicked.connect(lambda i: self._show(PAGE_LOGIN if i == 0 else PAGE_REGISTER))
        cl.addWidget(self.tabs)
        self.pages = _Pages([self._page_check(), self._page_login(), self._page_register(), self._page_confirm()])
        cl.addWidget(self.pages)
        mid.addWidget(self.card)
        mid.addStretch(1)
        root.addStretch(1)
        root.addLayout(mid)
        root.addStretch(1)
        foot = QLabel(tr("Necesitas una cuenta gratis para usar {app}. Tus sesiones se graban y se revisan "
                         "en tu PC; la nube es opcional.", app=APP_NAME))
        foot.setProperty("role", "dim")
        foot.setAlignment(Qt.AlignCenter)
        foot.setWordWrap(True)
        foot.setContentsMargins(24, 0, 24, 18)
        root.addWidget(foot)

    def _page_check(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.check_label = QLabel(tr("Comprobando tu cuenta…"))
        self.check_label.setProperty("role", "soft")
        self.check_label.setWordWrap(True)
        lay.addWidget(self.check_label)
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setFixedHeight(8)
        lay.addWidget(bar)
        lay.addStretch(1)
        return w

    def _page_login(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.l_email = QLineEdit(self.creds.email or "")
        self.l_email.setPlaceholderText("dj@ejemplo.com")
        self.l_pass = QLineEdit()
        self.l_pass.setEchoMode(QLineEdit.Password)
        lay.addWidget(_field(tr("Correo"), self.l_email))
        lay.addWidget(_field(tr("Contraseña"), self.l_pass))
        self.l_btn = QPushButton(tr("Entrar"))
        self.l_btn.setProperty("role", "cyan")
        _big(self.l_btn)
        self.l_btn.setCursor(Qt.PointingHandCursor)
        self.l_btn.setDefault(True)
        self.l_btn.clicked.connect(lambda: self._login())
        neon.glow(self.l_btn, theme.CYAN)
        lay.addWidget(self.l_btn)
        forgot = QPushButton(tr("He olvidado la contraseña"))
        forgot.setProperty("role", "link")
        forgot.setCursor(Qt.PointingHandCursor)
        forgot.clicked.connect(lambda: self._open_web("/entrar"))
        lay.addWidget(forgot, 0, Qt.AlignLeft)
        self.login_msg = _msg_label()
        lay.addWidget(self.login_msg)
        for e in (self.l_email, self.l_pass):
            e.returnPressed.connect(lambda: self._login())
        return w

    def _page_register(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.r_email = QLineEdit()
        self.r_email.setPlaceholderText("dj@ejemplo.com")
        self.r_pass = QLineEdit()
        self.r_pass.setEchoMode(QLineEdit.Password)
        lay.addWidget(_field(tr("Correo"), self.r_email))
        lay.addWidget(_field(tr("Contraseña (mínimo 8 caracteres)"), self.r_pass))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.r_terms = QCheckBox()
        self.r_terms.setCursor(Qt.PointingHandCursor)
        row.addWidget(self.r_terms, 0, Qt.AlignTop)
        terms = QLabel(tr('Acepto los <a href="{terms}">términos de uso</a> y la <a href="{privacy}">política de '
                          'privacidad</a>. Declaro bajo mi responsabilidad que solo subiré grabaciones de mis propias '
                          'prácticas, que tengo los derechos o licencias de las pistas y que no difundiré enlaces de '
                          'forma pública ni masiva.',
                          terms=self._web_url("/terminos"), privacy=self._web_url("/privacidad")))
        terms.setWordWrap(True)
        terms.setProperty("role", "soft")
        terms.setTextFormat(Qt.RichText)
        terms.setOpenExternalLinks(True)
        terms.setStyleSheet(f"a {{ color: {theme.CYAN}; }}")
        terms.setMinimumWidth(320)
        row.addWidget(terms, 1)
        lay.addLayout(row)
        self.r_btn = QPushButton(tr("Crear cuenta gratis"))
        self.r_btn.setProperty("role", "primary")
        _big(self.r_btn)
        self.r_btn.setCursor(Qt.PointingHandCursor)
        self.r_btn.clicked.connect(self._register)
        neon.glow(self.r_btn, theme.PINK)
        lay.addWidget(self.r_btn)
        small = QLabel(tr("El plan gratis incluye 1 sesión en la nube. Te enviaremos un correo para confirmar "
                          "la cuenta."))
        small.setWordWrap(True)
        small.setProperty("role", "dim")
        lay.addWidget(small)
        self.reg_msg = _msg_label()
        lay.addWidget(self.reg_msg)
        for e in (self.r_email, self.r_pass):
            e.returnPressed.connect(self._register)
        return w

    def _page_confirm(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(neon.kicker(tr("Último paso"), "kickerCyan"))
        self.confirm_text = QLabel("")
        self.confirm_text.setWordWrap(True)
        self.confirm_text.setProperty("role", "soft")
        self.confirm_text.setTextFormat(Qt.RichText)
        self.confirm_text.setFixedWidth(CARD_W - 66)      # ajuste de línea con altura exacta
        lay.addWidget(self.confirm_text)
        self.c_btn = QPushButton(tr("Ya lo he confirmado"))
        self.c_btn.setProperty("role", "primary")
        _big(self.c_btn)
        self.c_btn.setCursor(Qt.PointingHandCursor)
        self.c_btn.clicked.connect(self._confirmed)
        neon.glow(self.c_btn, theme.PINK)
        lay.addWidget(self.c_btn)
        self.resend_btn = QPushButton(tr("Reenviar el correo"))
        _big(self.resend_btn, small=True)
        self.resend_btn.setCursor(Qt.PointingHandCursor)
        self.resend_btn.clicked.connect(self._resend)
        lay.addWidget(self.resend_btn)
        other = QPushButton(tr("Usar otra cuenta"))
        other.setProperty("role", "link")
        other.setCursor(Qt.PointingHandCursor)
        other.clicked.connect(lambda: self._show(PAGE_LOGIN))
        lay.addWidget(other, 0, Qt.AlignLeft)
        self.confirm_msg = _msg_label()
        lay.addWidget(self.confirm_msg)
        return w

    # ------------------------------------------------------------------ navegación
    def _show(self, page: int) -> None:
        self.pages.setCurrentIndex(page)
        self.tabs.setVisible(page in (PAGE_LOGIN, PAGE_REGISTER))
        if page in (PAGE_LOGIN, PAGE_REGISTER):
            self.tabs.set_current(0 if page == PAGE_LOGIN else 1)
        self.title.setText({PAGE_CHECK: tr("Hola de nuevo"), PAGE_LOGIN: tr("Entra en tu cuenta"),
                            PAGE_REGISTER: tr("Crea tu cuenta"), PAGE_CONFIRM: tr("Confirma tu correo")}[page])
        if page == PAGE_CONFIRM:
            email = self._pending[0]
            self.confirm_text.setText(tr("Te hemos enviado un correo a <b>{email}</b>. Abre el enlace que contiene "
                                         "para activar la cuenta (mira también en «Spam») y después pulsa "
                                         "«Ya lo he confirmado».", email=_html(email)))
        focus = {PAGE_LOGIN: self.l_pass if self.l_email.text() else self.l_email,
                 PAGE_REGISTER: self.r_email, PAGE_CONFIRM: self.c_btn}.get(page)
        if focus is not None:
            QTimer.singleShot(0, focus.setFocus)

    def _set_language(self, code: str) -> None:
        if code != language():
            self.cfg.ui.language = code
            if self.cfg.source_path is not None:
                from ..config import save_value
                save_value(self.cfg.source_path, ["ui", "language"], code)
            set_language(code)
        page = self.pages.currentIndex()
        typed = (self.l_email.text(), self.r_email.text())
        self._build()
        self.l_email.setText(typed[0])
        self.r_email.setText(typed[1])
        self._show(page)

    def _web_url(self, path: str) -> str:
        if language() == "en":
            path = {"/terminos": "/en/terms", "/privacidad": "/en/privacy", "/entrar": "/en/login"}.get(path, path)
        return self.url + path

    def _open_web(self, path: str) -> None:
        webbrowser.open(self._web_url(path))

    def _client(self) -> CloudClient:
        return CloudClient(self.url, language=language())

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for b in (self.l_btn, self.r_btn, self.c_btn, self.resend_btn):
            b.setEnabled(not busy)

    def _run(self, fn, *args, ok, fail) -> None:
        t = _Task(self)
        self._tasks.append(t)

        def finish(handler, value):
            self._tasks.remove(t)
            self._set_busy(False)
            handler(value)
        t.done.connect(lambda v: finish(ok, v))
        t.error.connect(lambda e: finish(fail, e))
        self._set_busy(True)
        t.run(fn, *args)

    # ------------------------------------------------------------------ acciones
    def _check(self) -> None:
        self._show(PAGE_CHECK)

        def ok(res):
            if res.status in (acc.OK, acc.OFFLINE):
                self.accepted.emit(res)
                return
            self.creds = credentials_for(self.cfg)
            self._show(PAGE_LOGIN)
            if res.message:
                _say(self.login_msg, tr(res.message), "warn")

        def fail(exc):
            self._show(PAGE_LOGIN)
            _say(self.login_msg, str(exc))
        self._run(acc.check_account, self.cfg, self.creds, ok=ok, fail=fail)

    def _login(self, email: str | None = None, password: str | None = None, msg_label: QLabel | None = None) -> None:
        if self._busy:
            return
        email = (email if email is not None else self.l_email.text()).strip()
        password = password if password is not None else self.l_pass.text()
        msg = msg_label or self.login_msg
        if not (email and password):
            _say(msg, tr("Escribe el correo y la contraseña."))
            return
        _say(msg, tr("Entrando…"), "dim")
        client = self._client()

        def ok(res):
            acc.remember_login(self.creds, self.url, email, res["token"])
            self.accepted.emit(acc.AccountCheck(acc.OK, account=res.get("account") or {}))

        def fail(exc):
            if isinstance(exc, CloudError) and exc.status == 403 and exc.data.get("code") == "email_unconfirmed":
                self._pending = (email, password)
                if self.pages.currentIndex() == PAGE_CONFIRM:
                    _say(self.confirm_msg, tr("Todavía no está confirmada. Abre el enlace del correo (mira también "
                                              "en «Spam») o pide otro."), "warn")
                else:
                    self._show(PAGE_CONFIRM)
                return
            _say(msg, tr("No se pudo entrar: {error}", error=exc))
        self._run(client.login, email, password, None, self.creds.device_id, ok=ok, fail=fail)

    def _register(self) -> None:
        if self._busy:
            return
        email, password = self.r_email.text().strip(), self.r_pass.text()
        if not email or "@" not in email:
            _say(self.reg_msg, tr("Escribe un correo válido."))
            return
        if len(password) < MIN_PASSWORD:
            _say(self.reg_msg, tr("La contraseña debe tener al menos {n} caracteres.", n=MIN_PASSWORD))
            return
        if not self.r_terms.isChecked():
            _say(self.reg_msg, tr("Hay que aceptar los términos de uso y la política de privacidad."))
            return
        _say(self.reg_msg, tr("Creando la cuenta…"), "dim")
        client = self._client()

        def ok(res):
            self._pending = (email, password)
            self.l_email.setText(email)
            if res.get("confirm_email"):
                self._show(PAGE_CONFIRM)
            else:                                   # servidor sin correo: ya está confirmada
                self._login(email, password, self.reg_msg)

        def fail(exc):
            _say(self.reg_msg, tr("No se pudo crear la cuenta: {error}", error=exc))
        self._run(client.register, email, password, ok=ok, fail=fail)

    def _confirmed(self) -> None:
        email, password = self._pending
        if not (email and password):
            self._show(PAGE_LOGIN)
            return
        _say(self.confirm_msg, tr("Comprobando…"), "dim")
        self._login(email, password, self.confirm_msg)

    def _resend(self) -> None:
        if self._busy:
            return
        email, password = self._pending
        if not (email and password):
            self._show(PAGE_LOGIN)
            return
        client = self._client()

        def ok(res):
            if res.get("confirmed"):
                self._login(email, password, self.confirm_msg)
            else:
                _say(self.confirm_msg, tr("Te hemos enviado otro correo a {email}.", email=email), "ok")

        def fail(exc):
            _say(self.confirm_msg, tr("No se pudo reenviar: {error}", error=exc))
        self._run(client.resend_confirmation, email, password, ok=ok, fail=fail)


_FALLBACK_QSS = """
QFrame#loginCard {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#loginCard QWidget {{ background: {PANEL}; }}
QFrame#loginCard QLineEdit {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 4px; padding: 6px; }}
QLabel[role="title"] {{ font-size: 16pt; font-weight: bold; }}
QLabel[role="kicker"], QLabel[role="kickerCyan"] {{ color: {DIM}; font-size: 8pt; }}
QFrame#loginCard QPushButton[role="cyan"], QFrame#loginCard QPushButton[role="primary"] {{
    background: {ACCENT}; color: {ON}; font-weight: bold; border: 1px solid {BORDER}; border-radius: 4px;
    padding: 6px 12px; }}
QFrame#loginCard QPushButton[role="link"] {{ background: transparent; border: none; color: {ACCENT}; text-align: left; }}
"""


class _Pages(QWidget):
    """Como QStackedWidget, pero la altura es la de la página visible (no la de la más alta)."""

    def __init__(self, pages: list[QWidget]):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._pages = pages
        self._current = 0
        for i, w in enumerate(pages):
            lay.addWidget(w)
            w.setVisible(i == 0)

    def setCurrentIndex(self, i: int) -> None:  # noqa: N802 (como Qt)
        self._current = i
        for j, w in enumerate(self._pages):
            w.setVisible(j == i)

    def currentIndex(self) -> int:  # noqa: N802
        return self._current


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
