"""Dibujo del paso actual del asistente de calibración.

Pedido del usuario (diciembre 2026): «que el asistente sea más visual, que no sea texto, sino que
muestre el knob o el fader como debe estar». A partir de :class:`offset_detect.visual.StepVisual`
se pinta una mesa genérica (diseño propio, sin imitar ninguna controladora de marca) con el control
que hay que tocar resaltado y llevado, con una animación que se repite, a la posición pedida:
fader de canal, knobs (TRIM, EQ HI/MID/LOW, COLOR, LEVEL/DEPTH), crossfader, slider de tempo,
cargar un tema en un deck, play/pausa, MASTER, Beat FX y la pantalla del deck cuando hay que
escribir lo que muestra. Debajo, una frase corta con la posición («al mínimo», «arriba del todo»).
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme
from .i18n import tr
from ..offset_detect.visual import StepVisual

CYCLE_S = 2.6          # una vuelta de la animación: movimiento + espera en la posición pedida
MOVE_S = 1.2
MIXER_KNOBS = ("TRIM", "HI", "MID", "LOW", "COLOR")
KNOB_NAMES = {"TRIM": "TRIM", "HI": "EQ HI", "MID": "EQ MID", "LOW": "EQ LOW", "COLOR": "COLOR",
              "LEVEL": "LEVEL/DEPTH"}


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _c(name: str, alpha: int | None = None) -> QColor:
    c = QColor(getattr(theme, name) or "#888888")
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def _start(target: float) -> float:
    """Desde dónde empieza la animación para llegar a `target`."""
    if target >= 0.99:
        return 0.1
    if target <= 0.01:
        return 0.9
    return 0.05


def caption(v: StepVisual | None) -> str:
    """Frase corta con la posición pedida (también la usan los tests)."""
    if v is None:
        return ""
    n = v.deck or 1
    if v.kind in ("fader", "knob", "crossfader"):
        pos = {"fader": {1.0: tr("arriba del todo"), 0.0: tr("abajo del todo"), 0.5: tr("a la mitad")},
               "knob": {1.0: tr("al máximo"), 0.0: tr("al mínimo"), 0.5: tr("en el centro")},
               "crossfader": {1.0: tr("a la derecha (B)"), 0.0: tr("a la izquierda (A)"),
                              0.5: tr("en el centro")}}[v.kind].get(v.target if v.target is not None else -1, "")
        if v.kind == "fader":
            return tr("Fader del deck {n}: {pos}", n=n, pos=pos)
        if v.kind == "crossfader":
            return tr("Crossfader: {pos}", pos=pos)
        if v.control == "LEVEL":
            return tr("Beat FX LEVEL/DEPTH: {pos}", pos=pos)
        if v.pairs:
            names = {1.0: tr("al máximo"), 0.0: tr("al mínimo"), 0.5: tr("en el centro")}
            return " · ".join(tr("{knob} del deck {n}: {pos}", knob=KNOB_NAMES.get(v.control, v.control), n=d,
                                 pos=names.get(tg if tg is not None else -1, "")) for d, tg in v.pairs)
        return tr("{knob} del deck {n}: {pos}", knob=KNOB_NAMES.get(v.control, v.control), n=n, pos=pos)
    if v.kind == "pitch":
        if v.target:
            return tr("Tempo del deck {n}: muévelo un poco (p. ej. +3 %)", n=n)
        return tr("Tempo del deck {n}: 0 %", n=n)
    if v.kind == "load":
        what = {"un tema": tr("un tema"), "OTRO tema": tr("OTRO tema"),
                "PRIMER tema": tr("el PRIMER tema")}.get(v.label, v.label)
        return tr("Deck {n} ← {what}", n=n, what=what)
    if v.kind == "play":
        return tr("Deck {n}: ▶ unos segundos y luego ⏸", n=n)
    if v.kind == "master":
        return tr("Deck {n}: MASTER", n=n)
    if v.kind == "button":
        return tr("Beat FX: encendido") if v.target else tr("Beat FX: apagado")
    if v.kind == "select":
        return tr("Pulsa uno y escribe su nombre") if v.label == "?" else tr("Elige «{name}»", name=v.label)
    if v.kind == "type":
        return (tr("Escribe el BPM que muestra el deck {n}", n=n) if v.control == "BPM"
                else tr("Escribe el tiempo que muestra el deck {n}", n=n))
    return ""


def badges(v: StepVisual) -> list[str]:
    texts = {"zero_pitch": tr("tempo a 0 %"), "move_pitch": tr("mueve el tempo"),
             "keep_pitch": tr("no toques el tempo"), "play": tr("▶ play y ⏸"),
             "type_bpm": tr("escribe el BPM"), "type_time": tr("escribe el tiempo"),
             "hands_off": tr("no toques el otro deck")}
    return [texts[a] for a in v.also if a in texts]


class StepPicture(QWidget):
    """Dibujo animado del control del paso actual (oculto si el paso no tiene dibujo)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.visual: StepVisual | None = None
        self._t0 = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self.setFixedSize(250, 215)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def show_step(self, visual: StepVisual | None) -> None:
        self.visual = visual
        self._t0 = time.monotonic()
        if visual is not None:
            self._timer.start(33)
        else:
            self._timer.stop()
        self.update()

    def _elapsed(self) -> float:
        return (time.monotonic() - self._t0) % CYCLE_S

    def _progress(self) -> float:
        return _ease(self._elapsed() / MOVE_S)

    def _anim(self, target: float | None, start: float | None = None) -> float:
        target = 0.5 if target is None else target
        s = _start(target) if start is None else start
        return s + (target - s) * self._progress()

    # --- pintar -----------------------------------------------------------------------------
    def paintEvent(self, _ev) -> None:  # noqa: N802 (Qt)
        v = self.visual
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(_c("BORDER"), 1))
        p.setBrush(_c("PANEL_2"))
        p.drawRoundedRect(r, 14, 14)
        cap_h = 40.0
        if v is None:
            # En reposo: la mesa quieta y una pista de lo que saldrá aquí.
            idle = StepVisual(kind="fader", deck=1, target=0.0)
            self._t0 = time.monotonic() - MOVE_S
            p.setOpacity(0.35)
            self._draw_mixer(p, r.adjusted(12, 12, -12, -cap_h - 4), idle)
            p.setOpacity(1.0)
            p.setPen(_c("TEXT"))
            p.setFont(self._font(9, bold=True))
            p.drawText(QRectF(r.left() + 8, r.bottom() - cap_h, r.width() - 16, cap_h - 4),
                       Qt.AlignCenter | Qt.TextWordWrap,
                       tr("Aquí se dibuja cada paso al calibrar"))
            p.end()
            return
        area = r.adjusted(12, 12, -12, -cap_h - 4)
        extra = badges(v)
        if extra:
            area.setBottom(area.bottom() - 26)
            self._draw_badges(p, QRectF(r.left() + 8, area.bottom() + 4, r.width() - 16, 22), extra)
        draw = getattr(self, f"_draw_{v.kind}", None)
        if draw is not None:
            draw(p, area, v)
        p.setPen(_c("TEXT"))
        p.setFont(self._font(9.5, bold=True))
        p.drawText(QRectF(r.left() + 8, r.bottom() - cap_h, r.width() - 16, cap_h - 4),
                   Qt.AlignCenter | Qt.TextWordWrap, caption(v))
        p.end()

    def _font(self, size: float, bold: bool = False, mono: bool = True) -> QFont:
        f = QFont(theme.mono_family() if mono else theme.ui_family())
        f.setPointSizeF(size)
        f.setBold(bold)
        return f

    def _draw_badges(self, p: QPainter, rect: QRectF, texts: list[str]) -> None:
        p.setFont(self._font(7.5, bold=True))
        fm = p.fontMetrics()
        widths = [fm.horizontalAdvance(t) + 14 for t in texts]
        x = rect.center().x() - (sum(widths) + 4 * (len(widths) - 1)) / 2
        for t, w in zip(texts, widths):
            pill = QRectF(max(rect.left(), x), rect.top(), w, rect.height())
            p.setPen(QPen(_c("MASTER"), 1))
            p.setBrush(_c("MASTER", 40))
            p.drawRoundedRect(pill, 11, 11)
            p.setPen(_c("TEXT"))
            p.drawText(pill, Qt.AlignCenter, t)
            x += w + 4

    def _knob(self, p: QPainter, c: QPointF, rad: float, value: float, active: bool) -> None:
        rect = QRectF(c.x() - rad, c.y() - rad, 2 * rad, 2 * rad)
        p.setPen(Qt.NoPen)
        p.setBrush(_c("BG"))
        p.drawEllipse(rect)
        a = -135 + 270 * value                       # grados desde las 12, en el sentido del reloj
        if active:                                   # arco desde el centro hasta la posición
            p.setPen(QPen(_c("MASTER"), 3, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawArc(rect.adjusted(-4, -4, 4, 4), 90 * 16, int(-a * 16))
        p.setPen(QPen(_c("ACCENT") if active else _c("LINE3"), 2 if active else 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rect)
        ra = math.radians(a)
        end = QPointF(c.x() + (rad - 2) * math.sin(ra), c.y() - (rad - 2) * math.cos(ra))
        p.setPen(QPen(_c("MASTER") if active else _c("SOFT"), 3 if active else 2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(c, end)

    def _deck_box(self, p: QPainter, rect: QRectF, deck: int, active: bool, spin: float = 0.0,
                  screen: str = "") -> QPointF:
        """Un deck: título, pantalla y plato. Devuelve el centro del plato."""
        p.setPen(QPen(_c("ACCENT") if active else _c("BORDER"), 1.5 if active else 1))
        p.setBrush(_c("PANEL"))
        p.drawRoundedRect(rect, 10, 10)
        p.setPen(_c("ACCENT") if active else _c("TEXT_DIM"))
        p.setFont(self._font(8, bold=True))
        p.drawText(QRectF(rect.left(), rect.top() + 4, rect.width(), 14), Qt.AlignCenter, f"DECK {deck}")
        scr = QRectF(rect.left() + 8, rect.top() + 21, rect.width() - 16, 18)
        p.setPen(QPen(_c("LINE3"), 1))
        p.setBrush(_c("BG"))
        p.drawRoundedRect(scr, 4, 4)
        if screen:
            p.setPen(_c("TEXT"))
            p.setFont(self._font(7.5))
            p.drawText(scr.adjusted(4, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft,
                       p.fontMetrics().elidedText(screen, Qt.ElideRight, int(scr.width() - 8)))
        rad = min(rect.width() / 2 - 10, (rect.bottom() - scr.bottom() - 10) / 2)
        c = QPointF(rect.center().x(), scr.bottom() + 6 + rad)
        p.setPen(QPen(_c("LINE3"), 1))
        p.setBrush(_c("BG"))
        p.drawEllipse(c, rad, rad)
        p.drawEllipse(c, rad * 0.35, rad * 0.35)
        ra = math.radians(spin)
        p.setPen(QPen(_c("ACCENT") if active else _c("SOFT"), 2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(c.x() + rad * 0.4 * math.sin(ra), c.y() - rad * 0.4 * math.cos(ra)),
                   QPointF(c.x() + rad * 0.9 * math.sin(ra), c.y() - rad * 0.9 * math.cos(ra)))
        return c

    # --- escenas ----------------------------------------------------------------------------
    def _draw_mixer(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        decks = {d: tg for d, tg in v.pairs} if v.pairs else {v.deck: v.target}
        n = 4 if max(d or 1 for d in decks) > 2 else 2
        order = list(decks)

        def anim(d):
            # Con dos decks se mueve primero uno y después el otro (mitad del tiempo cada uno).
            if len(order) < 2:
                return self._anim(decks[d])
            tg = 0.5 if decks[d] is None else decks[d]
            s0 = _start(tg)
            pr = self._progress()
            k = min(1.0, pr * 2) if order.index(d) == 0 else max(0.0, pr * 2 - 1)
            return s0 + (tg - s0) * k
        gap = 8.0
        legend = 40.0 if n > 2 else 0.0              # con 4 decks no caben los nombres en cada canal
        left = area.left() + legend
        sw = (area.width() - legend - gap * (n - 1)) / n
        head = 18.0
        fader_h = area.height() * 0.34
        knob_zone = area.height() - head - fader_h
        step = knob_zone / len(MIXER_KNOBS)
        rad = max(6.0, min(step * 0.4, sw * 0.18, 14.0))
        # Orden de los canales como en la mesa de Rekordbox: con 4 decks, 3 · 1 · 2 · 4
        for i, d in enumerate((3, 1, 2, 4) if n == 4 else range(1, n + 1)):
            strip = QRectF(left + i * (sw + gap), area.top(), sw, area.height())
            here = d in decks
            p.setPen(QPen(_c("ACCENT") if here else _c("BORDER"), 1.5 if here else 1))
            p.setBrush(_c("PANEL"))
            p.drawRoundedRect(strip, 8, 8)
            p.setPen(_c("ACCENT") if here else _c("TEXT_DIM"))
            p.setFont(self._font(7.5, bold=True))
            p.drawText(QRectF(strip.left(), strip.top() + 3, sw, 14), Qt.AlignCenter, f"DECK {d}")
            for j, name in enumerate(MIXER_KNOBS):
                cy = strip.top() + head + step * (j + 0.5)
                active = here and v.kind == "knob" and v.control == name
                p.setPen(_c("TEXT") if active else _c("TEXT_DIM"))
                p.setFont(self._font(7 if active else 6.5, bold=active))
                if legend:
                    cx = strip.center().x()
                    if i == 0 or active:
                        p.setPen(_c("TEXT") if v.kind == "knob" and v.control == name else _c("TEXT_DIM"))
                        p.drawText(QRectF(area.left(), cy - 7, legend - 4, 14), Qt.AlignVCenter | Qt.AlignRight,
                                   name)
                else:
                    cx = strip.right() - rad * 1.3 - 6
                    p.drawText(QRectF(strip.left() + 3, cy - 7, cx - rad * 1.3 - strip.left() - 8, 14),
                               Qt.AlignVCenter | Qt.AlignRight, name)
                # El knob que hay que tocar, más grande.
                self._knob(p, QPointF(cx, cy), rad * 1.3 if active else rad,
                           anim(d) if active else 0.5, active)
            active = here and v.kind == "fader"
            slot = QRectF(strip.center().x() - 2.5, strip.top() + head + knob_zone + 4, 5, fader_h - 14)
            p.setPen(Qt.NoPen)
            p.setBrush(_c("BG"))
            p.drawRoundedRect(slot, 2, 2)
            val = anim(d) if active else 0.7
            cy = slot.bottom() - val * slot.height()
            cap = QRectF(strip.center().x() - sw * 0.27, cy - 6, sw * 0.54, 12)
            if active:
                p.setBrush(_c("MASTER", 60))
                p.drawRoundedRect(cap.adjusted(-4, -4, 4, 4), 6, 6)
            p.setPen(QPen(_c("MASTER") if active else _c("LINE3"), 1.5))
            p.setBrush(_c("MASTER") if active else _c("SOFT"))
            p.drawRoundedRect(cap, 3, 3)

    _draw_fader = _draw_mixer

    def _draw_knob(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        if v.control == "LEVEL":
            self._draw_beatfx(p, area, v)
        else:
            self._draw_mixer(p, area, v)

    def _draw_crossfader(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        slot = QRectF(area.left() + 30, area.center().y() - 3, area.width() - 60, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(_c("BG"))
        p.drawRoundedRect(slot, 3, 3)
        p.setPen(_c("TEXT_DIM"))
        p.setFont(self._font(11, bold=True))
        p.drawText(QRectF(area.left(), slot.center().y() - 10, 26, 20), Qt.AlignCenter, "A")
        p.drawText(QRectF(area.right() - 26, slot.center().y() - 10, 26, 20), Qt.AlignCenter, "B")
        p.setPen(QPen(_c("LINE3"), 1))
        for k in range(5):
            x = slot.left() + slot.width() * k / 4
            p.drawLine(QPointF(x, slot.top() - 14), QPointF(x, slot.top() - 8))
        x = slot.left() + self._anim(v.target) * slot.width()
        cap = QRectF(x - 9, slot.center().y() - 18, 18, 36)
        p.setPen(Qt.NoPen)
        p.setBrush(_c("MASTER", 60))
        p.drawRoundedRect(cap.adjusted(-5, -5, 5, 5), 8, 8)
        p.setPen(QPen(_c("MASTER"), 1.5))
        p.setBrush(_c("MASTER"))
        p.drawRoundedRect(cap, 4, 4)

    def _draw_pitch(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        self._deck_box(p, QRectF(area.left(), area.top(), area.width() * 0.62, area.height()), v.deck or 1, True)
        slot = QRectF(area.right() - area.width() * 0.2, area.top() + 10, 6, area.height() - 20)
        p.setPen(Qt.NoPen)
        p.setBrush(_c("BG"))
        p.drawRoundedRect(slot, 3, 3)
        mid = slot.center().y()
        p.setPen(QPen(_c("ACCENT"), 2))
        p.drawLine(QPointF(slot.left() - 10, mid), QPointF(slot.right() + 10, mid))
        p.setPen(_c("TEXT_DIM"))
        p.setFont(self._font(9, bold=True))
        p.drawText(QRectF(slot.right() + 6, slot.top() - 4, 20, 16), Qt.AlignCenter, "−")
        p.drawText(QRectF(slot.right() + 6, slot.bottom() - 12, 20, 16), Qt.AlignCenter, "+")
        p.drawText(QRectF(slot.right() + 10, mid - 8, 20, 16), Qt.AlignCenter, "0")
        target = v.target or 0.0
        val = self._anim(target, 0.03 if target == 0 else 0.0)
        y = mid + (val / 0.08) * (slot.height() / 2)      # en Pioneer, abajo = más rápido (+)
        cap = QRectF(slot.center().x() - 14, y - 6, 28, 12)
        p.setPen(Qt.NoPen)
        p.setBrush(_c("MASTER", 60))
        p.drawRoundedRect(cap.adjusted(-4, -4, 4, 4), 6, 6)
        p.setBrush(_c("MASTER"))
        p.drawRoundedRect(cap, 3, 3)
        p.setPen(_c("TEXT"))
        p.setFont(self._font(8, bold=True))
        p.drawText(QRectF(cap.left() - 52, y - 8, 46, 16), Qt.AlignRight | Qt.AlignVCenter,
                   f"{val * 100:+.1f} %" if abs(val) > 0.0005 else "0 %")

    def _draw_load(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        deck = QRectF(area.right() - area.width() * 0.5, area.top(), area.width() * 0.5, area.height())
        prog = self._progress()
        done = prog >= 0.999
        self._deck_box(p, deck, v.deck or 1, done, screen=v.label.strip("«»") if done else "")
        card_w, card_h = area.width() * 0.46, 46.0
        x0, x1 = area.left(), deck.left() + 8
        card = QRectF(x0 + (x1 - x0) * prog, deck.top() + 24, card_w, card_h)
        if not done:
            p.setPen(QPen(_c("LINE3"), 1, Qt.DashLine))
            p.drawLine(QPointF(area.left() + card_w * 0.5, card.center().y()),
                       QPointF(deck.left() - 4, card.center().y()))
        p.setOpacity(max(0.0, min(1.0, (1.0 - prog) / 0.2)))     # se desvanece al llegar al deck
        p.setPen(QPen(_c("MASTER"), 1.5))
        p.setBrush(_c("PANEL"))
        p.drawRoundedRect(card, 8, 8)
        p.setPen(_c("MASTER"))
        p.setFont(self._font(14, bold=True, mono=False))
        p.drawText(QRectF(card.left() + 4, card.top(), 22, card_h), Qt.AlignCenter, "♪")
        p.setPen(_c("TEXT"))
        p.setFont(self._font(8, bold=True, mono=False))
        label = {"un tema": tr("un tema"), "OTRO tema": tr("OTRO tema"),
                 "PRIMER tema": tr("el PRIMER tema")}.get(v.label, v.label.strip("«»"))
        p.drawText(card.adjusted(28, 4, -6, -4), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, label)
        p.setOpacity(1.0)

    def _draw_play(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        t = self._elapsed()
        playing = t < CYCLE_S * 0.62
        c = self._deck_box(p, QRectF(area.left(), area.top(), area.width() * 0.62, area.height()),
                           v.deck or 1, True, spin=(t * 200.0) if playing else CYCLE_S * 0.62 * 200.0)
        bx = area.right() - area.width() * 0.17
        for k, (sym, lit) in enumerate((("CUE", False), ("▶" if playing else "⏸", True))):
            bc = QPointF(bx, c.y() - 26 + 52 * k)
            p.setPen(QPen(_c("MASTER") if lit else _c("LINE3"), 1.5))
            p.setBrush(_c("MASTER", 70) if lit else _c("PANEL"))
            p.drawEllipse(bc, 20, 20)
            p.setPen(_c("TEXT"))
            p.setFont(self._font(8 if sym == "CUE" else 12, bold=True))
            p.drawText(QRectF(bc.x() - 20, bc.y() - 20, 40, 40), Qt.AlignCenter, sym)

    def _draw_master(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        deck = QRectF(area.left() + area.width() * 0.2, area.top(), area.width() * 0.6, area.height())
        self._deck_box(p, deck, v.deck or 1, True)
        pill = QRectF(deck.center().x() - 36, deck.bottom() - 26, 72, 20)
        blink = self._elapsed() % 0.8 < 0.55
        p.setPen(QPen(_c("MASTER"), 1.5))
        p.setBrush(_c("MASTER") if blink else _c("PANEL"))
        p.drawRoundedRect(pill, 10, 10)
        p.setPen(_c("ON_ACCENT") if blink else _c("TEXT"))
        p.setFont(self._font(7.5, bold=True))
        p.drawText(pill, Qt.AlignCenter, "MASTER")

    def _draw_beatfx(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        title = "SOUND COLOR FX" if v.control == "COLOR FX" else "BEAT FX"
        p.setPen(QPen(_c("ACCENT"), 1.5))
        p.setBrush(_c("PANEL"))
        p.drawRoundedRect(area, 10, 10)
        p.setPen(_c("ACCENT"))
        p.setFont(self._font(8, bold=True))
        p.drawText(QRectF(area.left(), area.top() + 6, area.width(), 14), Qt.AlignCenter, title)
        scr = QRectF(area.left() + 14, area.top() + 26, area.width() - 28, 30)
        select = v.kind == "select"
        p.setPen(QPen(_c("MASTER") if select else _c("LINE3"), 1.5 if select else 1))
        p.setBrush(_c("BG"))
        p.drawRoundedRect(scr, 5, 5)
        if select:
            p.setPen(_c("TEXT"))
            p.setFont(self._font(11, bold=True))
            tag = {"BEAT": "BEAT ", "CH": "CH "}.get(v.control, "")
            p.drawText(scr, Qt.AlignCenter, tag + v.label if self._elapsed() % 0.9 < 0.6 or v.label != "?" else "")
        if v.control == "COLOR FX":                    # fila de botones de efecto, uno encendido
            for k in range(4):
                bc = QPointF(area.left() + area.width() * (k + 1) / 5, area.bottom() - 40)
                lit = k == 1
                p.setPen(QPen(_c("MASTER") if lit else _c("LINE3"), 1.5))
                p.setBrush(_c("MASTER", 90) if lit else _c("BG"))
                p.drawEllipse(bc, 13, 13)
            return
        kc = QPointF(area.left() + area.width() * 0.32, area.bottom() - 42)
        level = v.kind == "knob"
        self._knob(p, kc, 20, self._anim(v.target) if level else 0.5, level)
        p.setPen(_c("TEXT") if level else _c("TEXT_DIM"))
        p.setFont(self._font(6.5, bold=level))
        p.drawText(QRectF(kc.x() - 40, kc.y() + 22, 80, 12), Qt.AlignCenter, "LEVEL/DEPTH")
        bc = QPointF(area.left() + area.width() * 0.7, kc.y())
        button = v.kind == "button"
        on = button and bool(v.target) and self._elapsed() % 0.8 < 0.55
        p.setPen(QPen(_c("MASTER") if button else _c("LINE3"), 2 if button else 1))
        p.setBrush(_c("MASTER") if on else _c("BG"))
        p.drawEllipse(bc, 20, 20)
        p.setPen(_c("ON_ACCENT") if on else (_c("TEXT") if button else _c("TEXT_DIM")))
        p.setFont(self._font(6.5, bold=True))
        p.drawText(QRectF(bc.x() - 20, bc.y() - 20, 40, 40), Qt.AlignCenter, "ON/OFF")

    _draw_button = _draw_beatfx
    _draw_select = _draw_beatfx

    def _draw_type(self, p: QPainter, area: QRectF, v: StepVisual) -> None:
        scr = QRectF(area.left() + 6, area.center().y() - 40, area.width() - 12, 80)
        p.setPen(QPen(_c("ACCENT"), 1.5))
        p.setBrush(_c("BG"))
        p.drawRoundedRect(scr, 10, 10)
        p.setPen(_c("TEXT_DIM"))
        p.setFont(self._font(8, bold=True))
        p.drawText(QRectF(scr.left() + 10, scr.top() + 6, scr.width() - 20, 14), Qt.AlignLeft,
                   f"DECK {v.deck or 1} · " + ("BPM" if v.control == "BPM" else tr("TIEMPO")))
        p.setPen(_c("ACCENT"))
        p.setFont(self._font(22, bold=True))
        value = "128.00" if v.control == "BPM" else "0:07.4"
        if self._elapsed() % 1.0 < 0.5:
            value = value[:-1] + "?"
        p.drawText(scr.adjusted(0, 16, 0, 0), Qt.AlignCenter, value)
