"""Piezas visuales de la web en la ventana: fondo con cuadrícula y brillos, logo de barras,
etiquetas «kicker» en mono y brillo de los botones principales.

Todo se adapta al tema activo: con ``rekordbox``/``system`` el fondo es liso y no hay brillos.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QWidget)

from . import theme
from ..branding import APP_NAME

GRID_PX = 56


class NeonBackground(QWidget):
    """Fondo de la web: #07060B, cuadrícula de 56 px y, si se piden, brillos de color difuminados.

    `glows` = lista de (x, y, radio, color, opacidad) con x, y y radio relativos al tamaño."""

    def __init__(self, parent=None, glows: list[tuple[float, float, float, str, float]] | None = None):
        super().__init__(parent)
        self.glows = glows or []
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setAutoFillBackground(False)

    def paintEvent(self, _ev) -> None:  # noqa: N802 (Qt)
        p = QPainter(self)
        r = self.rect()
        if theme.current == "system":            # estilo de Windows: el fondo normal de la ventana
            p.fillRect(r, self.palette().window())
            return
        p.fillRect(r, QColor(theme.BG or "#07060B"))
        if not theme.is_neon():
            return
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = r.width(), r.height()
        for gx, gy, gr, color, alpha in self.glows:
            c = QColor(color)
            rad = gr * max(w, h)
            grad = QRadialGradient(QPointF(gx * w, gy * h), rad)
            c0 = QColor(c)
            c0.setAlphaF(alpha)
            c1 = QColor(c)
            c1.setAlphaF(alpha * 0.45)
            c2 = QColor(c)
            c2.setAlphaF(0.0)
            grad.setColorAt(0.0, c0)
            grad.setColorAt(0.45, c1)
            grad.setColorAt(1.0, c2)
            p.fillRect(r, grad)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(QColor(255, 255, 255, 9), 1))
        for x in range(0, w, GRID_PX):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, GRID_PX):
            p.drawLine(0, y, w, y)


class LogoMark(QWidget):
    """Logo de la web: cuatro barras redondeadas cian / magenta de distinta altura."""

    BARS = ((0.40, "cyan"), (1.0, "pink"), (0.65, "cyan"), (0.85, "pink"))

    def __init__(self, height: int = 24, parent=None):
        super().__init__(parent)
        self._h = height
        bar = max(3, round(height / 6))
        gap = max(2, round(height / 8))
        self._bar, self._gap = bar, gap
        self.setFixedSize(4 * bar + 3 * gap, height)

    def paintEvent(self, _ev) -> None:  # noqa: N802 (Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        for i, (frac, which) in enumerate(self.BARS):
            color = QColor(theme.CYAN if which == "cyan" else theme.PINK)
            bh = self._h * frac
            x = i * (self._bar + self._gap)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x, (self._h - bh) / 2, self._bar, bh), self._bar / 2, self._bar / 2)


def brand(height: int = 24, text: str = APP_NAME) -> QWidget:
    """Logo + nombre del producto en mayúsculas (Unbounded), como la cabecera de la web."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(max(8, height // 2))
    lay.addWidget(LogoMark(height))
    name = QLabel(text.upper())
    name.setProperty("role", "brand")
    f = QFont(theme.title_family())
    f.setPixelSize(max(14, int(height * 0.72)))
    f.setWeight(QFont.Bold)
    f.setLetterSpacing(QFont.PercentageSpacing, 104)
    name.setFont(f)
    lay.addWidget(name)
    return w


def kicker(text: str, role: str = "kicker") -> QLabel:
    """Etiqueta pequeña en mono, mayúsculas y espaciada (las «// Planes» de la web)."""
    lab = QLabel(text.upper())
    lab.setProperty("role", role)
    f = QFont(theme.mono_family())
    f.setPointSizeF(8)
    f.setWeight(QFont.DemiBold)
    f.setLetterSpacing(QFont.AbsoluteSpacing, 1.4)
    lab.setFont(f)
    return lab


def title(text: str, size_pt: float = 16, role: str = "title") -> QLabel:
    lab = QLabel(text)
    lab.setProperty("role", role)
    f = QFont(theme.title_family())
    f.setPointSizeF(size_pt)
    f.setWeight(QFont.Bold)
    lab.setFont(f)
    lab.setWordWrap(True)
    return lab


def glow(widget: QWidget, color: str | None = None, radius: int = 26) -> None:
    """Brillo de color alrededor (los botones principales de la web). Solo con el tema neón."""
    if not theme.is_neon():
        widget.setGraphicsEffect(None)
        return
    eff = QGraphicsDropShadowEffect(widget)
    c = QColor(color or theme.PINK)
    c.setAlpha(140)
    eff.setColor(c)
    eff.setBlurRadius(radius)
    eff.setOffset(0, 0)
    widget.setGraphicsEffect(eff)


class Segmented(QFrame):
    """Selector de dos o más opciones como las pestañas de `entrar.html` (fondo hundido, la elegida en cian)."""

    def __init__(self, labels: list[str], parent=None):
        super().__init__(parent)
        self.setObjectName("segmented")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(5, 5, 5, 5)
        lay.setSpacing(5)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        for i, text in enumerate(labels):
            b = QPushButton(text)
            b.setProperty("role", "seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.group.addButton(b, i)
            lay.addWidget(b)
            self.buttons.append(b)
        if self.buttons:
            self.buttons[0].setChecked(True)

    def set_current(self, i: int) -> None:
        self.buttons[i].setChecked(True)

    def current(self) -> int:
        return self.group.checkedId()
