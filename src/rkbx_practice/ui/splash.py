"""Animación de arranque (pedido del usuario: «una animación cuando se ejecuta el programa, antes de
pedirte la cuenta»).

Ventana sin marco con el fondo de la web (cuadrícula y brillos): las cuatro barras del logo crecen
una tras otra, se mueven como un ecualizador mientras se carga la biblioteca de Rekordbox, el nombre
aparece letra a letra y abajo corre una línea cian → magenta. Al terminar la carga (y como pronto
`MIN_SHOW_S` después de empezar) las barras vuelven a la forma del logo, la ventana se funde y se
abre la pantalla de inicio (o la ventana principal si no hace falta cuenta).

La carga de la biblioteca va en un hilo para que la animación no se congele. Se desactiva con
`ui.splash: false` o la variable `RKBX_NO_SPLASH=1`.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Callable

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication

from . import theme
from .i18n import tr
from .neon import LogoMark, NeonBackground
from ..branding import APP_NAME, APP_VERSION

MIN_SHOW_S = 1.8        # lo que dura como poco (la animación completa de entrada)
SETTLE_S = 0.45         # las barras vuelven a la forma del logo
FADE_S = 0.35           # fundido al cerrar
FPS = 60


def enabled(cfg, environ=None) -> bool:
    env = os.environ if environ is None else environ
    if env.get("RKBX_NO_SPLASH") == "1":
        return False
    return bool(getattr(cfg.ui, "splash", True))


def _ease_out(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


class Splash(NeonBackground):
    W, H = 560, 340

    def __init__(self):
        super().__init__(glows=[(0.30, 0.40, 0.55, theme.PINK or "#FF2BD6", 0.20),
                                (0.75, 0.70, 0.50, theme.CYAN or "#22E5FF", 0.16)])
        self.setWindowFlags(Qt.SplashScreen | Qt.FramelessWindowHint)
        self.setWindowTitle(APP_NAME)
        self.setFixedSize(self.W, self.H)
        self.status = tr("Cargando la biblioteca de Rekordbox…")
        self._clock = QElapsedTimer()
        self._clock.start()
        self._done_at: float | None = None       # cuando acabó la carga (y pasó el tiempo mínimo)
        self._on_closed: Callable[[], None] | None = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(int(1000 / FPS))
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.move(g.center().x() - self.W // 2, g.center().y() - self.H // 2)

    # ------------------------------------------------------------------ tiempo
    def elapsed(self) -> float:
        return self._clock.elapsed() / 1000.0

    def set_status(self, text: str) -> None:
        self.status = text
        self.update()

    def finish(self, then: Callable[[], None]) -> None:
        """Termina la animación (respetando el tiempo mínimo), se funde y llama a `then`."""
        self._on_closed = then
        if self._done_at is None:
            self._done_at = max(self.elapsed(), MIN_SHOW_S)

    def _tick(self) -> None:
        t = self.elapsed()
        if self._done_at is not None and t >= self._done_at + SETTLE_S:
            fade = (t - self._done_at - SETTLE_S) / FADE_S
            if fade >= 1.0:
                self._timer.stop()
                then, self._on_closed = self._on_closed, None
                if then is not None:
                    then()            # abrir la siguiente ventana antes de cerrar (sin parpadeo)
                self.close()
                return
            self.setWindowOpacity(1.0 - fade)
        self.update()

    # ------------------------------------------------------------------ dibujo
    def _bar_fracs(self, t: float) -> list[float]:
        out = []
        for i, (frac, _) in enumerate(LogoMark.BARS):
            grow = _ease_out((t - 0.12 * i) / 0.55)                  # entrada escalonada
            live = 0.55 + 0.45 * abs(math.sin(t * (3.1 + 0.7 * i) + i * 1.3))
            if t < 0.7:
                level = 1.0
            else:                                                   # ecualizador, poco a poco
                k = _ease_out((t - 0.7) / 0.4)
                level = 1.0 + k * (live - 1.0)
            if self._done_at is not None and t > self._done_at:     # vuelta a la forma del logo
                s = _ease_out((t - self._done_at) / SETTLE_S)
                level = level + s * (1.0 - level)
            out.append(frac * grow * level)
        return out

    def paintEvent(self, ev) -> None:  # noqa: N802 (Qt)
        super().paintEvent(ev)
        t = self.elapsed()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        cyan, pink = QColor(theme.CYAN or "#22E5FF"), QColor(theme.PINK or "#FF2BD6")
        dim = QColor(theme.TEXT_DIM or "#8A86A0")

        # Borde fino, como las tarjetas de la web
        p.setPen(QPen(QColor(theme.BORDER or "#2A2638"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))

        # Barras del logo (con halo)
        bar_h, bar_w, gap = 78.0, 13.0, 10.0
        total = 4 * bar_w + 3 * gap
        x0, cy = (w - total) / 2, h * 0.36
        p.setPen(Qt.NoPen)
        for i, ((_, which), frac) in enumerate(zip(LogoMark.BARS, self._bar_fracs(t))):
            c = QColor(cyan if which == "cyan" else pink)
            bh = max(0.0, bar_h * frac)
            if bh < bar_w:                      # aún no ha crecido: nada (ni halo plano)
                continue
            x = x0 + i * (bar_w + gap)
            for spread, alpha in ((9, 0.10), (5, 0.18)):
                halo = QColor(c)
                halo.setAlphaF(alpha)
                p.setBrush(halo)
                p.drawRoundedRect(QRectF(x - spread, cy - bh / 2 - spread, bar_w + 2 * spread, bh + 2 * spread),
                                  (bar_w + 2 * spread) / 2, (bar_w + 2 * spread) / 2)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, cy - bh / 2, bar_w, bh), bar_w / 2, bar_w / 2)

        # Nombre, letra a letra
        f = QFont(theme.title_family())
        f.setPixelSize(30)
        f.setWeight(QFont.Bold)
        f.setLetterSpacing(QFont.PercentageSpacing, 106)
        p.setFont(f)
        name = APP_NAME.upper()
        fm = p.fontMetrics()
        x = (w - fm.horizontalAdvance(name)) / 2
        base = cy + bar_h / 2 + 52
        text_c = QColor(theme.TEXT or "#F2F0FA")
        for i, ch in enumerate(name):
            a = _ease_out((t - 0.35 - 0.05 * i) / 0.35)
            c = QColor(text_c)
            c.setAlphaF(a)
            p.setPen(c)
            p.drawText(QPointF(x, base + (1 - a) * 8), ch)
            x += fm.horizontalAdvance(ch)

        # Estado y versión (mono, en gris)
        fm_font = QFont(theme.mono_family())
        fm_font.setPixelSize(11)
        fm_font.setLetterSpacing(QFont.PercentageSpacing, 108)
        p.setFont(fm_font)
        c = QColor(dim)
        c.setAlphaF(_ease_out((t - 0.9) / 0.4))
        p.setPen(c)
        p.drawText(QRectF(0, base + 22, w, 20), Qt.AlignHCenter | Qt.AlignVCenter, self.status.upper())
        p.drawText(QRectF(16, h - 30, w - 32, 18), Qt.AlignRight | Qt.AlignVCenter, f"v{APP_VERSION}")

        # Línea de carga: un trazo cian → magenta que recorre el ancho
        track_y, track_w = h - 46, w * 0.42
        tx = (w - track_w) / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 18))
        p.drawRoundedRect(QRectF(tx, track_y, track_w, 3), 1.5, 1.5)
        if self._done_at is not None and t > self._done_at:
            seg_x, seg_w = tx, track_w * _ease_out((t - self._done_at) / SETTLE_S + 0.3)
        else:
            phase = (t * 0.75) % 1.0
            seg_w = track_w * 0.35
            seg_x = tx - seg_w + phase * (track_w + seg_w)
        grad = QLinearGradient(seg_x, 0, seg_x + seg_w, 0)
        grad.setColorAt(0, cyan)
        grad.setColorAt(1, pink)
        p.save()
        p.setClipRect(QRectF(tx, track_y - 2, track_w, 7))
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(seg_x, track_y, seg_w, 3), 1.5, 1.5)
        p.restore()
        p.end()


def run_with_splash(work: Callable[[], object], splash: Splash | None):
    """Hace `work()` en un hilo mientras la animación sigue moviéndose; devuelve su resultado
    (o relanza su error, cerrando antes la animación)."""
    if splash is None:
        return work()
    box: dict = {}

    def runner() -> None:
        try:
            box["value"] = work()
        except BaseException as exc:  # noqa: BLE001  (SystemExit incluido: se relanza abajo)
            box["error"] = exc

    th = threading.Thread(target=runner, name="startup-load", daemon=True)
    th.start()
    app = QApplication.instance()
    while th.is_alive():
        app.processEvents()
        time.sleep(0.008)
    app.processEvents()
    if "error" in box:
        splash.close()
        raise box["error"]
    return box.get("value")
