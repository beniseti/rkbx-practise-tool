"""Diseñador de escenario: dónde está cada tira en la sala, vista desde arriba.

Pedido del usuario: «un diseñador de escenario para ubicar las luces». Se ve la sala con una
cuadrícula de 1 m y cada tira con sus partes de colores (los mismos que en «Mis tiras») y una
flecha en el extremo por donde entra el cable de datos. Se arrastra para moverla, se gira con
los botones o la rueda del ratón y se invierte el sentido. El simulador dibuja las tiras donde
están y los efectos que recorren el espacio (ola, persecución) van de izquierda a derecha de la
sala de verdad. Se guarda en `lights.layout` (x, y, angle, reverse, length_cm + `stage`).

Formas (pedido del usuario): recta, arco, círculo, esquina en L y rectángulo (marco). Cada una con
sus ajustes (curvatura, dónde dobla, proporción) y «hacia el otro lado».

Placas (pedido del usuario: «deben salir también los controladores que tiene cada tira»): cada ESP32
se dibuja como una caja de su color, con un cable discontinuo hasta la entrada de datos de cada una
de sus tiras y el pin. Se arrastra a su sitio (se guarda en `controllers[].x/y`).

Pedidos del usuario («no veo cómo añadir las formas»; «zoom out»; «DJ Booth y Speakers»): barra de
herramientas encima del plano con la forma de la tira elegida, «＋ Cabina DJ», «＋ Altavoz», quitar
y zoom (− / + / ajustar; rueda = zoom, Ctrl+rueda = girar; arrastrar el fondo = desplazar la vista).
La cabina y los altavoces son solo de referencia (`lights.layout.objects`), no cambian los efectos.
"""

from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QDialog, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea, QSpinBox, QToolButton, QVBoxLayout,
                               QWidget)

from rkbx_practice.ui import theme
from rkbx_practice.ui.i18n import tr
from .layout_dialog import part_color
from ..layout import (CM_PER_LED, StageObject, StripLayout, align_offsets, room_to_fit,
                             strip_path, strip_point)

PAD = 28
BOARD_COLORS = ["#4dabf7", "#ffa94d", "#69db7c", "#da77f2"]
BOARD_W_M, BOARD_H_M = 0.30, 0.16     # tamaño de dibujo de una placa (m): encoge al alejar
ROOM_MARGIN = 0.2                       # la sala crece sola dejando este margen (m)
SHAPE_NAMES = [("line", "Recta"), ("arc", "Arco"), ("circle", "Círculo"), ("corner", "Esquina en L"),
               ("rect", "Rectángulo")]
SHAPE_ICONS = {"line": "━", "arc": "◠", "circle": "◯", "corner": "┗", "rect": "▭"}
ZOOM_MIN, ZOOM_MAX = 0.2, 5.0


def _samples(st: StripLayout, t0: float, t1: float) -> list[float]:
    """Valores de t para dibujar un trozo de la tira (más puntos si es curva o dobla)."""
    n = 2 if st.shape == "line" else max(3, int(48 * (t1 - t0)) + 2)
    return [t0 + (t1 - t0) * i / (n - 1) for i in range(n)]


class StageCanvas(QWidget):
    """La sala desde arriba. Clic = elegir; arrastrar = mover; rueda = zoom; Ctrl+rueda = girar;
    arrastrar el fondo = desplazar la vista."""

    selected_changed = Signal(int)
    stage_changed = Signal(float, float)  # la sala ha crecido para que quepa todo
    focus_changed = Signal()  # cambia el elemento del panel (tira u objeto)
    zoom_changed = Signal(float)
    moved = Signal()          # cambia mientras se arrastra (solo dibujo)
    committed = Signal()      # fin de un cambio (se manda a las luces)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.strips: list[StripLayout] = []
        self.stage = (4.0, 3.0)
        self.selected = 0
        self.boards: list = []                           # placas ESP32 (Controller)
        self._drag: tuple[float, float] | None = None   # desplazamiento del clic al centro (m)
        self._drag_from: dict = {}                      # centro de cada elemento al empezar a arrastrar
        self.sel_strips: set[int] = {0}                 # elegidas (Ctrl+clic = varias)
        self.sel_boards: set[int] = set()
        self.objects: list[StageObject] = []             # cabina DJ y altavoces
        self.sel_objects: set[int] = set()
        self.focus: tuple[str, int] = ("strip", 0)       # lo que muestra el panel lateral
        self.zoom = 1.0
        self.pan = QPointF(0, 0)                         # desplazamiento de la vista (px)
        self._panning: QPointF | None = None
        self._pan_moved = False
        self.setMinimumSize(420, 320)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    # --- geometría ----------------------------------------------------------------
    def _scale(self) -> tuple[float, float, float]:
        w, d = self.stage
        s = min((self.width() - 2 * PAD) / w, (self.height() - 2 * PAD) / d) * self.zoom
        ox = (self.width() - s * w) / 2 + self.pan.x()
        oy = (self.height() - s * d) / 2 + self.pan.y()
        return s, ox, oy

    def set_zoom(self, z: float, around: QPointF | None = None) -> None:
        """Zoom (1 = la sala entera); `around` queda quieto en pantalla (el ratón)."""
        z = min(ZOOM_MAX, max(ZOOM_MIN, z))
        if around is not None:
            m = self.to_m(around)
            self.zoom = z
            q = self.to_px(*m)
            self.pan += around - q
        else:
            self.zoom = z
        self.zoom_changed.emit(self.zoom)
        self.update()

    def fit(self) -> None:
        self.pan = QPointF(0, 0)
        self.set_zoom(1.0)

    def to_px(self, x: float, y: float) -> QPointF:
        s, ox, oy = self._scale()
        return QPointF(ox + x * s, oy + y * s)

    def to_m(self, p: QPointF) -> tuple[float, float]:
        s, ox, oy = self._scale()
        return (p.x() - ox) / s, (p.y() - oy) / s

    @property
    def board_names(self) -> list[str]:
        return [b.name for b in self.boards]

    def board_pos(self, i: int) -> tuple[float, float]:
        """Centro de la placa en metros."""
        x, y = self.boards[i].position(i, len(self.boards))
        return x * self.stage[0], y * self.stage[1]

    def _board_rect(self, i: int) -> QRectF:
        s, _, _ = self._scale()
        c = self.to_px(*self.board_pos(i))
        bw = max(22.0, min(64.0, BOARD_W_M * s))
        bh = max(13.0, min(34.0, BOARD_H_M * s))
        return QRectF(c.x() - bw / 2, c.y() - bh / 2, bw, bh)

    def _hit_board(self, p: QPointF) -> int | None:
        for i in reversed(range(len(self.boards))):
            if self._board_rect(i).adjusted(-4, -4, 4, 4).contains(p):
                return i
        return None

    def _hit_object(self, p: QPointF) -> int | None:
        """Cabina o altavoz bajo el punto (el último dibujado primero)."""
        m = self.to_m(p)
        for i in reversed(range(len(self.objects))):
            o = self.objects[i]
            w, d = o.size
            a = math.radians(o.angle)
            dx, dy = m[0] - o.x * self.stage[0], m[1] - o.y * self.stage[1]
            u = math.cos(a) * dx + math.sin(a) * dy
            v = -math.sin(a) * dx + math.cos(a) * dy
            s, _, _ = self._scale()
            tol = 4 / s
            if abs(u) <= w / 2 + tol and abs(v) <= d / 2 + tol:
                return i
        return None

    def _hit(self, p: QPointF) -> int | None:
        """Tira más cercana al punto (si está a menos de 16 px)."""
        best, best_d = None, 16.0
        for i, st in enumerate(self.strips):
            pts = [self.to_px(*q) for q in strip_path(st, self.stage)]
            for a, b in zip(pts, pts[1:]):
                vx, vy = b.x() - a.x(), b.y() - a.y()
                ll = vx * vx + vy * vy or 1.0
                t = max(0.0, min(1.0, ((p.x() - a.x()) * vx + (p.y() - a.y()) * vy) / ll))
                dist = math.hypot(a.x() + t * vx - p.x(), a.y() + t * vy - p.y())
                if dist < best_d:
                    best, best_d = i, dist
        return best

    # --- dibujo -------------------------------------------------------------------
    def paintEvent(self, _ev):  # noqa: N802 (Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s, ox, oy = self._scale()
        w, d = self.stage
        room = QRectF(ox, oy, w * s, d * s)
        p.fillRect(self.rect(), QColor(theme.BG))
        p.fillRect(room, QColor(theme.PANEL))
        # cuadrícula de 1 m
        p.setPen(QPen(QColor(theme.BORDER), 1, Qt.DotLine))
        for i in range(1, int(math.ceil(w))):
            p.drawLine(QPointF(ox + i * s, oy), QPointF(ox + i * s, oy + d * s))
        for j in range(1, int(math.ceil(d))):
            p.drawLine(QPointF(ox, oy + j * s), QPointF(ox + w * s, oy + j * s))
        p.setPen(QPen(QColor(theme.TEXT_DIM), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(room)
        f = QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1))
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_DIM))
        p.drawText(QRectF(ox, oy + d * s + 2, w * s, PAD - 4), Qt.AlignCenter,
                   tr("{w} m de ancho · izquierda → derecha = sentido de la ola", w=f"{w:g}"))

        # cabina del DJ y altavoces (referencia; debajo de las tiras)
        for i, o in enumerate(self.objects):
            self._paint_object(p, o, i in self.sel_objects)

        # cable de datos de cada placa a la entrada de cada una de sus tiras (con el pin)
        for i, st in enumerate(self.strips):
            if not 0 <= st.controller < len(self.boards):
                continue
            col = QColor(BOARD_COLORS[st.controller % len(BOARD_COLORS)])
            a = self.to_px(*self.board_pos(st.controller))
            b = self.to_px(*strip_point(st, 0.0, self.stage))
            pen = QPen(col, 2.5 if i == self.selected else 1.5, Qt.DashLine)
            p.setPen(pen)
            p.drawLine(a, b)
            p.setPen(col)
            mid = QPointF(a.x() + (b.x() - a.x()) * 0.75, a.y() + (b.y() - a.y()) * 0.75)
            p.drawText(QRectF(mid.x() - 40, mid.y() - 16, 80, 14), Qt.AlignCenter,
                       tr("pin {pin}", pin=st.pin))

        zone = 1
        for i, st in enumerate(self.strips):
            sel = i in self.sel_strips
            path = [self.to_px(*q) for q in strip_path(st, self.stage)]
            if sel:                                   # halo de la tira elegida
                p.setPen(QPen(QColor(theme.ACCENT), 16, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.setOpacity(0.35)
                p.drawPolyline(path)
                p.setOpacity(1.0)
            # partes de colores, desde la entrada de datos hasta el final
            for c in range(st.segments):
                t0 = (c * st.leds // st.segments) / st.leds
                t1 = ((c + 1) * st.leds // st.segments) / st.leds
                pts = [self.to_px(*strip_point(st, t, self.stage)) for t in _samples(st, t0, t1)]
                p.setPen(QPen(part_color(zone + c), 8, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
                p.drawPolyline(pts)
            zone += st.segments
            # flecha en la entrada del cable de datos, apuntando hacia dentro de la tira
            a = self.to_px(*strip_point(st, 0.0, self.stage))
            b = self.to_px(*strip_point(st, 0.03, self.stage))
            ang = math.atan2(b.y() - a.y(), b.x() - a.x())
            arrow = QPainterPath()
            tip = QPointF(a.x() + math.cos(ang) * 4, a.y() + math.sin(ang) * 4)
            arrow.moveTo(tip)
            for da in (2.5, -2.5):
                arrow.lineTo(QPointF(tip.x() - math.cos(ang + da) * 12, tip.y() - math.sin(ang + da) * 12))
            arrow.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.TEXT))
            p.drawPath(arrow)
            # nombre de la tira (y su placa, si hay varias) junto al centro
            c = self.to_px(st.x * self.stage[0], st.y * self.stage[1])
            label = tr("Tira {n}", n=i + 1) + (f" · {self.board_names[st.controller]}"
                                               if len(self.board_names) > 1 and st.controller < len(self.board_names) else "")
            off = 22 if st.shape in ("line", "corner") else 0
            p.setPen(QColor(theme.ACCENT if sel else theme.TEXT))
            p.drawText(QRectF(c.x() - 80, c.y() + off - 10, 160, 20), Qt.AlignCenter, label)

        # placas ESP32 (se pueden arrastrar a su sitio)
        for i, b in enumerate(self.boards):
            col = QColor(BOARD_COLORS[i % len(BOARD_COLORS)])
            r = self._board_rect(i)
            if i in self.sel_boards:                  # placa elegida
                p.setPen(QPen(QColor(theme.ACCENT), 6))
                p.setOpacity(0.45)
                p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 8, 8)
                p.setOpacity(1.0)
            bg = QColor(col)
            bg.setAlpha(60)
            p.setPen(QPen(col, 2))
            p.setBrush(bg)
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(theme.TEXT))
            p.drawText(r, Qt.AlignCenter, "ESP32" if r.width() >= 42 else "E")
            p.setPen(col)
            p.drawText(QRectF(r.center().x() - 70, r.bottom() + 1, 140, 16), Qt.AlignCenter, b.name)
        p.end()

    def _paint_object(self, p: QPainter, o: StageObject, sel: bool) -> None:
        pts = [self.to_px(*q) for q in o.corners(self.stage)]
        poly = QPainterPath()
        poly.moveTo(pts[0])
        for q in pts[1:]:
            poly.lineTo(q)
        poly.closeSubpath()
        if sel:
            p.setPen(QPen(QColor(theme.ACCENT), 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setOpacity(0.45)
            p.drawPath(poly)
            p.setOpacity(1.0)
        s, _, _ = self._scale()
        c = self.to_px(o.x * self.stage[0], o.y * self.stage[1])
        w, d = o.size
        a = math.radians(o.angle)

        def local(u, v):                                 # punto del objeto (m, sin girar) → px
            return QPointF(c.x() + (math.cos(a) * u - math.sin(a) * v) * s,
                           c.y() + (math.sin(a) * u + math.cos(a) * v) * s)
        if o.kind == "booth":
            p.setPen(QPen(QColor("#8d8d99"), 2))
            p.setBrush(QColor(60, 60, 72, 200))
            p.drawPath(poly)
            r = min(w * 0.18, d * 0.38) * s                # dos platos y la mesa en medio
            p.setPen(QPen(QColor("#b0b0c0"), 1.5))
            p.setBrush(QColor(30, 30, 36))
            for u in (-w * 0.3, w * 0.3):
                p.drawEllipse(local(u, 0), r, r)
            p.setBrush(QColor(90, 90, 104))
            mixer = [local(-w * 0.08, -d * 0.32), local(w * 0.08, -d * 0.32),
                     local(w * 0.08, d * 0.32), local(-w * 0.08, d * 0.32)]
            mp = QPainterPath()
            mp.moveTo(mixer[0])
            for q in mixer[1:]:
                mp.lineTo(q)
            mp.closeSubpath()
            p.drawPath(mp)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(c.x() - 60, c.y() + d * s / 2 + 2, 120, 16), Qt.AlignCenter, tr("Cabina DJ"))
        else:
            p.setPen(QPen(QColor("#9a9aa6"), 2))
            p.setBrush(QColor(40, 40, 46, 220))
            p.drawPath(poly)
            r = min(w, d) * 0.32 * s                       # cono (y tweeter hacia el frente)
            p.setPen(QPen(QColor("#c8c8d4"), 1.5))
            p.setBrush(QColor(70, 70, 80))
            p.drawEllipse(local(0, d * 0.08), r, r)
            p.drawEllipse(local(0, -d * 0.32), r * 0.3, r * 0.3)
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(QRectF(c.x() - 50, c.y() + d * s / 2 + 2, 100, 16), Qt.AlignCenter, tr("Altavoz"))

    # --- ratón --------------------------------------------------------------------
    # --- selección (Ctrl+clic = varias) y arrastre ------------------------------------
    def selection(self) -> list[tuple[str, int]]:
        return ([("strip", i) for i in sorted(self.sel_strips)] + [("board", i) for i in sorted(self.sel_boards)]
                + [("object", i) for i in sorted(self.sel_objects)])

    def select_all(self) -> None:
        self.sel_strips = set(range(len(self.strips)))
        self.sel_boards = set(range(len(self.boards)))
        self.sel_objects = set(range(len(self.objects)))
        self.update()

    def _groups(self) -> dict:
        return {"strip": self.sel_strips, "board": self.sel_boards, "object": self.sel_objects}

    def _center(self, kind: str, i: int) -> tuple[float, float]:
        if kind == "board":
            return self.board_pos(i)
        it = self.strips[i] if kind == "strip" else self.objects[i]
        return it.x * self.stage[0], it.y * self.stage[1]

    def _move_to(self, kind: str, i: int, cx: float, cy: float) -> None:
        """Pone el centro del elemento en (cx, cy) metros. Puede quedar fuera de la sala un momento:
        al soltar, la sala crece para que quepa (grow_room)."""
        w, d = self.stage
        x, y = round(cx / w, 4), round(cy / d, 4)
        if kind == "board":
            self.boards[i] = replace(self.boards[i], x=x, y=y)
        elif kind == "object":
            self.objects[i] = replace(self.objects[i], x=x, y=y)
        else:
            self.strips[i] = replace(self.strips[i], x=x, y=y)

    def items(self) -> list[tuple[str, int]]:
        return ([("strip", i) for i in range(len(self.strips))] + [("board", i) for i in range(len(self.boards))]
                + [("object", i) for i in range(len(self.objects))])

    def set_room(self, w: float, d: float) -> None:
        """Cambia el tamaño de la sala sin mover nada (las cosas siguen en los mismos metros);
        nunca la deja más pequeña que lo que hay dentro."""
        centers = {k: self._center(*k) for k in self.items()}
        self.stage = (max(0.5, w), max(0.5, d))
        for k, (cx, cy) in centers.items():
            self._move_to(*k, cx, cy)
        self.grow_room()
        self.update()

    def grow_room(self) -> bool:
        """Si algo se sale de la sala, la agranda (y la corre si se sale por arriba o la izquierda)."""
        items = self.items()
        if not items:
            return False
        fit = room_to_fit([self._bbox(*k) for k in items], self.stage, ROOM_MARGIN)
        if fit is None:
            return False
        sx, sy, nw, nd = fit
        centers = {k: self._center(*k) for k in items}
        self.stage = (nw, nd)
        for k, (cx, cy) in centers.items():
            self._move_to(*k, cx + sx, cy + sy)
        self.stage_changed.emit(nw, nd)
        self.update()
        return True

    def add_object(self, kind: str) -> None:
        """Nueva cabina o altavoz en el centro de lo que se ve, ya elegido."""
        cx, cy = self.to_m(QPointF(self.width() / 2, self.height() / 2))
        w, d = self.stage
        self.objects.append(StageObject(kind, round(cx / w, 4), round(cy / d, 4)))
        i = len(self.objects) - 1
        self.grow_room()
        self.sel_strips, self.sel_boards, self.sel_objects = set(), set(), {i}
        self.focus = ("object", i)
        self.focus_changed.emit()
        self.update()

    def remove_selected_objects(self) -> None:
        if not self.sel_objects:
            return
        self.objects = [o for i, o in enumerate(self.objects) if i not in self.sel_objects]
        self.sel_objects = set()
        if self.focus[0] == "object":
            self.focus = ("strip", self.selected)
            self.sel_strips = {self.selected}
        self.focus_changed.emit()
        self.update()

    def mousePressEvent(self, ev):  # noqa: N802 (Qt)
        pos = ev.position()
        if ev.button() == Qt.MiddleButton:               # botón central: desplazar la vista
            self._panning, self._pan_moved = pos, True
            self.setCursor(Qt.SizeAllCursor)
            return
        add = bool(ev.modifiers() & Qt.ControlModifier)
        kind, idx = None, None
        for k, fn in (("board", self._hit_board), ("strip", self._hit), ("object", self._hit_object)):
            idx = fn(pos)
            if idx is not None:
                kind = k
                break
        if kind is None:                                 # fondo: desplazar la vista (o deseleccionar)
            self._panning, self._pan_moved = pos, False
            self._pan_add = add
            self.setCursor(Qt.SizeAllCursor)
            return
        groups = self._groups()
        group = groups[kind]
        if add:                                          # Ctrl+clic: añadir o quitar de la selección
            if idx in group and sum(len(g) for g in groups.values()) > 1:
                group.discard(idx)
                self.update()
                return
            group.add(idx)
        elif idx not in group:                           # clic normal: solo ese
            self.sel_strips, self.sel_boards, self.sel_objects = set(), set(), set()
            self._groups()[kind].add(idx)
        if kind == "strip" and idx != self.selected:
            self.selected = idx
            self.selected_changed.emit(idx)
        if kind in ("strip", "object") and self.focus != (kind, idx):
            self.focus = (kind, idx)
            self.focus_changed.emit()
        # arrastrar: se mueve todo lo elegido junto
        mx, my = self.to_m(pos)
        self._drag = (mx, my)
        self._drag_from = {k: self._center(*k) for k in self.selection()}
        self.setCursor(Qt.ClosedHandCursor)
        self.update()

    def mouseMoveEvent(self, ev):  # noqa: N802 (Qt)
        if self._panning is not None:
            delta = ev.position() - self._panning
            if self._pan_moved or abs(delta.x()) + abs(delta.y()) > 3:
                self._pan_moved = True
                self.pan += delta
                self._panning = ev.position()
                self.update()
            return
        if self._drag is None:
            pos = ev.position()
            over = (self._hit_board(pos) is not None or self._hit(pos) is not None
                    or self._hit_object(pos) is not None)
            self.setCursor(Qt.OpenHandCursor if over else Qt.ArrowCursor)
            return
        mx, my = self.to_m(ev.position())
        dx, dy = mx - self._drag[0], my - self._drag[1]
        snap = bool(ev.modifiers() & Qt.ShiftModifier)    # Mayús = encajar cada 10 cm
        for (kind, i), (cx, cy) in self._drag_from.items():
            nx, ny = cx + dx, cy + dy
            if snap:
                nx, ny = round(nx * 10) / 10, round(ny * 10) / 10
            self._move_to(kind, i, nx, ny)
        if any(k == "strip" for k, _ in self._drag_from):
            self.moved.emit()
        self.update()

    def mouseReleaseEvent(self, _ev):  # noqa: N802 (Qt)
        if self._panning is not None:
            if not self._pan_moved and not getattr(self, "_pan_add", False):   # clic en el fondo
                self.sel_strips, self.sel_boards, self.sel_objects = {self.selected}, set(), set()
                if self.focus[0] != "strip":
                    self.focus = ("strip", self.selected)
                    self.focus_changed.emit()
            self._panning = None
            self.setCursor(Qt.ArrowCursor)
            self.update()
            return
        if self._drag is not None:
            moved_strips = any(k == "strip" for k, _ in self._drag_from)
            self._drag, self._drag_from = None, {}
            self.setCursor(Qt.OpenHandCursor)
            grew = self.grow_room()                      # si se ha sacado algo fuera, la sala crece
            if moved_strips or grew:                     # mover solo placas no cambia los efectos
                self.committed.emit()

    # --- alinear ------------------------------------------------------------------------
    def _bbox(self, kind: str, i: int) -> tuple[float, float, float, float]:
        """(izquierda, arriba, derecha, abajo) en metros."""
        if kind == "board":
            cx, cy = self.board_pos(i)
            hw, hh = BOARD_W_M / 2, BOARD_H_M / 2
            return cx - hw, cy - hh, cx + hw, cy + hh
        if kind == "object":
            pts = self.objects[i].corners(self.stage)
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            return min(xs), min(ys), max(xs), max(ys)
        pts = strip_path(self.strips[i], self.stage, 65)
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def align(self, mode: str) -> bool:
        """Alinea lo elegido: «top», «bottom», «left», «right», «hcenter», «vcenter». Con un solo
        elemento, contra la pared de la sala (o su centro). Devuelve True si movió alguna tira."""
        items = self.selection()
        if not items:
            return False
        boxes = [self._bbox(*k) for k in items]
        for k, (dx, dy) in zip(items, align_offsets(boxes, mode, self.stage)):
            cx, cy = self._center(*k)
            self._move_to(*k, cx + dx, cy + dy)
        grew = self.grow_room()
        self.update()
        moved = any(k == "strip" for k, _ in items) or grew
        if moved:
            self.moved.emit()
            self.committed.emit()
        return moved

    def wheelEvent(self, ev):  # noqa: N802 (Qt)
        up = ev.angleDelta().y() > 0
        if ev.modifiers() & Qt.ControlModifier:          # Ctrl+rueda: girar (Mayús = de 5 en 5)
            step = 5 if ev.modifiers() & Qt.ShiftModifier else 15
            self.rotate(-step if up else step)
            return
        self.set_zoom(self.zoom * (1.15 if up else 1 / 1.15), ev.position())   # rueda: zoom

    def rotate(self, deg: float) -> None:
        """Gira lo elegido (tiras, cabina, altavoces); si no hay nada, la tira del panel."""
        strips = self.sel_strips or ({self.selected} if not self.sel_objects else set())
        for i in strips:
            st = self.strips[i]
            self.strips[i] = replace(st, angle=round((st.angle + deg) % 360, 1))
        for i in self.sel_objects:
            o = self.objects[i]
            self.objects[i] = replace(o, angle=round((o.angle + deg) % 360, 1))
        grew = self.grow_room()                          # una tira girada puede salirse
        self.moved.emit()
        if strips or grew:
            self.committed.emit()
        self.update()


class StageDialog(QDialog):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle(tr("Escenario"))
        # se puede maximizar (pedido del usuario: el plano se quedaba pequeño)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
        screen = self.screen().availableGeometry() if self.screen() else None
        self.resize(min(1280, screen.width() - 40) if screen else 1100,
                    min(860, screen.height() - 60) if screen else 760)
        self._original = (list(ctl.lights.layout), ctl.lights.stage)
        root = QVBoxLayout(self)
        head = QLabel(tr("Dónde está cada tira"))
        head.setStyleSheet("font-size:18px; font-weight:bold;")
        root.addWidget(head)
        sub = QLabel(tr("Tu sala vista desde arriba. Arrastra cada tira a su sitio, gírala y dile por qué "
                        "extremo entra el cable (la flecha). Así la ola y la persecución cruzan la sala "
                        "de izquierda a derecha."))
        sub.setWordWrap(True)
        sub.setProperty("role", "dim")
        root.addWidget(sub)

        self.canvas = StageCanvas()
        self.canvas.strips = list(ctl.lights.layout)
        self.canvas.stage = ctl.lights.stage
        self.canvas.boards = list(ctl.lights.controllers)
        self.canvas.objects = list(ctl.lights.objects)

        # --- barra de herramientas: forma de la tira, cabina/altavoces y zoom --------------
        bar = QHBoxLayout()
        bar.setSpacing(4)
        shape_title = QLabel(tr("Forma de la tira:"))
        shape_title.setProperty("role", "dim")
        bar.addWidget(shape_title)
        self.shape_group = QButtonGroup(self)
        self.shape_group.setExclusive(True)
        self.shape_buttons: dict[str, QToolButton] = {}
        for key, name in SHAPE_NAMES:
            b = QToolButton()
            b.setText(f"{SHAPE_ICONS[key]}  {tr(name)}")
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonTextOnly)
            b.setToolTip(tr("Cambiar la forma de la tira elegida"))
            b.clicked.connect(lambda _c=False, k=key: self._set_shape(k))
            self.shape_group.addButton(b)
            self.shape_buttons[key] = b
            bar.addWidget(b)
        bar.addSpacing(14)
        for text, kind, tip in (("＋ " + tr("Cabina DJ"), "booth", tr("Añadir la cabina del DJ (solo de referencia)")),
                                ("＋ " + tr("Altavoz"), "speaker", tr("Añadir un altavoz (solo de referencia)"))):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, k=kind: self.canvas.add_object(k))
            bar.addWidget(b)
        self.remove_btn = QToolButton()
        self.remove_btn.setText("🗑")
        self.remove_btn.setToolTip(tr("Quitar la cabina o los altavoces elegidos (Supr)"))
        self.remove_btn.clicked.connect(self.canvas.remove_selected_objects)
        bar.addWidget(self.remove_btn)
        bar.addStretch(1)
        zoom_out, zoom_in, fit = QToolButton(), QToolButton(), QToolButton()
        zoom_out.setText("−")
        zoom_in.setText("+")
        fit.setText("⤢")
        zoom_out.setToolTip(tr("Alejar (rueda del ratón)"))
        zoom_in.setToolTip(tr("Acercar (rueda del ratón)"))
        fit.setToolTip(tr("Ver la sala entera (Ctrl+0)"))
        self.zoom_label = QLabel("100 %")
        self.zoom_label.setMinimumWidth(44)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        zoom_out.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom / 1.25))
        zoom_in.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom * 1.25))
        fit.clicked.connect(self.canvas.fit)
        for w in (zoom_out, self.zoom_label, zoom_in, fit):
            bar.addWidget(w)
        root.addLayout(bar)

        body = QHBoxLayout()
        body.addWidget(self.canvas, 1)

        side = QFrame()
        side.setObjectName("card")
        side.setFixedWidth(250)
        sl = QVBoxLayout(side)
        self.sel_label = QLabel()
        self.sel_label.setStyleSheet("font-size:15px; font-weight:bold;")
        sl.addWidget(self.sel_label)
        rot = QGridLayout()
        for k, (text, deg, tip) in enumerate([("⟲ 15°", -15, tr("Girar a la izquierda")),
                                              ("⟳ 15°", 15, tr("Girar a la derecha")),
                                              ("⟲ 90°", -90, tr("Girar a la izquierda")),
                                              ("⟳ 90°", 90, tr("Girar a la derecha"))]):
            b = QPushButton(text)
            b.setToolTip(tip + "\n" + tr("También con Ctrl + rueda del ratón (Mayús = de 5 en 5)"))
            b.clicked.connect(lambda _c=False, g=deg: self.canvas.rotate(g))
            rot.addWidget(b, k // 2, k % 2)
        sl.addLayout(rot)
        self.angle_label = QLabel()
        self.angle_label.setProperty("role", "dim")
        sl.addWidget(self.angle_label)

        # ajustes de la tira elegida
        self.strip_box = QWidget()
        sb = QVBoxLayout(self.strip_box)
        sb.setContentsMargins(0, 0, 0, 0)
        self.board_info = QLabel()
        self.board_info.setProperty("role", "dim")
        self.board_info.setWordWrap(True)
        self.board_info.setToolTip(tr("Se cambia en «Mis tiras…»"))
        sb.addWidget(self.board_info)
        self.flip = QPushButton(tr("⇄  Cambiar el sentido"))
        self.flip.setToolTip(tr("El cable de datos entra por el otro extremo (la flecha cambia de lado)"))
        self.flip.clicked.connect(self._flip)
        sb.addWidget(self.flip)
        self.bend_label = QLabel()
        self.bend = QSpinBox()
        self.bend.setSuffix("°")
        self.bend.valueChanged.connect(self._bend_changed)
        self.split_label = QLabel(tr("Dónde dobla"))
        self.split = QSpinBox()
        self.split.setRange(5, 95)
        self.split.setSuffix(" %")
        self.split.setToolTip(tr("En qué punto del largo de la tira está la esquina (desde la entrada del cable)"))
        self.split.valueChanged.connect(self._split_changed)
        self.ratio_label = QLabel(tr("Proporción (ancho ÷ alto)"))
        self.ratio = QDoubleSpinBox()
        self.ratio.setRange(0.2, 5.0)
        self.ratio.setSingleStep(0.1)
        self.ratio.setDecimals(1)
        self.ratio.valueChanged.connect(self._ratio_changed)
        self.side_flip = QPushButton(tr("⇅  Hacia el otro lado"))
        self.side_flip.setToolTip(tr("La curva o la esquina se dobla hacia el lado contrario"))
        self.side_flip.clicked.connect(self._flip_side)
        for w in (self.bend_label, self.bend, self.split_label, self.split, self.ratio_label, self.ratio,
                  self.side_flip):
            sb.addWidget(w)
        sb.addWidget(QLabel(tr("Largo de la tira")))
        self.length = QSpinBox()
        self.length.setRange(5, 2000)
        self.length.setSuffix(" cm")
        self.length.valueChanged.connect(self._length_changed)
        sb.addWidget(self.length)
        sl.addWidget(self.strip_box)

        # ajustes de la cabina o el altavoz elegido
        self.object_box = QWidget()
        ob = QVBoxLayout(self.object_box)
        ob.setContentsMargins(0, 0, 0, 0)
        ob.addWidget(QLabel(tr("Tamaño (ancho × fondo)")))
        osize = QHBoxLayout()
        self.obj_w, self.obj_d = QDoubleSpinBox(), QDoubleSpinBox()
        for spin in (self.obj_w, self.obj_d):
            spin.setRange(0.1, 10.0)
            spin.setDecimals(2)
            spin.setSingleStep(0.1)
            spin.setSuffix(" m")
            spin.valueChanged.connect(self._object_size_changed)
            osize.addWidget(spin)
        ob.addLayout(osize)
        obj_rm = QPushButton(tr("🗑  Quitar"))
        obj_rm.clicked.connect(self.canvas.remove_selected_objects)
        ob.addWidget(obj_rm)
        sl.addWidget(self.object_box)

        sl.addSpacing(12)
        sl.addWidget(QLabel(tr("Tamaño de la sala")))
        size = QHBoxLayout()
        self.room_w = QDoubleSpinBox()
        self.room_d = QDoubleSpinBox()
        for spin, val, tip in ((self.room_w, self.canvas.stage[0], tr("Ancho (izquierda → derecha)")),
                               (self.room_d, self.canvas.stage[1], tr("Fondo"))):
            spin.setRange(0.5, 50.0)
            spin.setDecimals(1)
            spin.setSingleStep(0.5)
            spin.setSuffix(" m")
            spin.setValue(val)
            spin.setToolTip(tip)
            spin.valueChanged.connect(self._room_changed)
            size.addWidget(spin)
        sl.addLayout(size)
        sl.addWidget(QLabel(tr("Alinear")))
        grid = QGridLayout()
        grid.setSpacing(4)
        aligns = [("⤒", "top", tr("Alinear arriba")), ("⤓", "bottom", tr("Alinear abajo")),
                  ("⇹", "vcenter", tr("Centrar en horizontal (misma altura)")),
                  ("⇤", "left", tr("Alinear a la izquierda")), ("⇥", "right", tr("Alinear a la derecha")),
                  ("⇳", "hcenter", tr("Centrar en vertical (misma columna)"))]
        for k, (icon, mode, tip) in enumerate(aligns):
            b = QPushButton(icon)
            b.setToolTip(tip + "\n" + tr("Con varias elegidas (Ctrl+clic), entre ellas; con una sola, contra la pared."))
            b.setStyleSheet("font-size:16px;")
            b.clicked.connect(lambda _c=False, m=mode: self.canvas.align(m))
            grid.addWidget(b, k // 3, k % 3)
        sl.addLayout(grid)
        sel_all = QPushButton(tr("Elegir todo"))
        sel_all.setToolTip("Ctrl+A")
        sel_all.clicked.connect(self.canvas.select_all)
        sl.addWidget(sel_all)
        sl.addStretch(1)
        hint = QLabel(tr("Rueda = zoom · arrastrar el fondo = mover la vista · Ctrl+rueda = girar · "
                         "Mayús al arrastrar = encajar cada 10 cm · Ctrl+clic = elegir varias."))
        hint.setWordWrap(True)
        hint.setProperty("role", "dim")
        sl.addWidget(hint)
        side_scroll = QScrollArea()                # el panel cabe aunque la ventana sea baja
        side_scroll.setWidget(side)
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QFrame.NoFrame)
        side_scroll.setFixedWidth(270)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(side_scroll)
        root.addLayout(body, 1)

        btns = QHBoxLayout()
        test = QPushButton(tr("🌊  Probar la ola"))
        test.setToolTip(tr("Una ola recorre la sala de izquierda a derecha en las luces (y en el simulador)"))
        test.clicked.connect(self._test_wave)
        test2 = QPushButton(tr("➜  Probar la persecución"))
        test2.clicked.connect(self._test_chase)
        save = QPushButton(tr("Guardar"))
        save.setDefault(True)
        save.setProperty("role", "primary")
        save.clicked.connect(self._save)
        cancel = QPushButton(tr("Cancelar"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(test)
        btns.addWidget(test2)
        btns.addStretch(1)
        btns.addWidget(cancel)
        btns.addWidget(save)
        root.addLayout(btns)

        self.canvas.selected_changed.connect(lambda _i: self._show_selected())
        self.canvas.focus_changed.connect(self._show_selected)
        self.canvas.moved.connect(self._show_selected)
        self.canvas.committed.connect(self._send)
        self.canvas.stage_changed.connect(self._room_grew)
        self.canvas.zoom_changed.connect(lambda z: self.zoom_label.setText(f"{round(z * 100)} %"))
        self._show_selected()
        QShortcut(QKeySequence.SelectAll, self, self.canvas.select_all)
        QShortcut(QKeySequence.Delete, self, self.canvas.remove_selected_objects)
        QShortcut(QKeySequence("Ctrl+0"), self, self.canvas.fit)
        QShortcut(QKeySequence.ZoomIn, self, lambda: self.canvas.set_zoom(self.canvas.zoom * 1.25))
        QShortcut(QKeySequence.ZoomOut, self, lambda: self.canvas.set_zoom(self.canvas.zoom / 1.25))

    # --- elemento elegido ----------------------------------------------------------------
    def _current(self) -> StripLayout:
        return self.canvas.strips[self.canvas.selected]

    def _set_current(self, st: StripLayout) -> None:
        self.canvas.strips[self.canvas.selected] = st
        self.canvas.update()

    def _show_selected(self) -> None:
        kind, idx = self.canvas.focus
        is_obj = kind == "object" and 0 <= idx < len(self.canvas.objects)
        self.strip_box.setVisible(not is_obj)
        self.object_box.setVisible(is_obj)
        if is_obj:
            o = self.canvas.objects[idx]
            self.sel_label.setText(tr("Cabina DJ") if o.kind == "booth" else tr("Altavoz"))
            self.angle_label.setText(tr("Girada {deg}°", deg=f"{o.angle:g}"))
            for spin, v in ((self.obj_w, o.size[0]), (self.obj_d, o.size[1])):
                spin.blockSignals(True)
                spin.setValue(v)
                spin.blockSignals(False)
            for b in self.shape_buttons.values():
                b.setEnabled(False)
            return
        st = self._current()
        for b in self.shape_buttons.values():
            b.setEnabled(True)
        self.shape_buttons[st.shape].setChecked(True)
        self.sel_label.setText(tr("Tira {n}", n=self.canvas.selected + 1))
        boards = self.canvas.boards
        name = boards[st.controller].name if 0 <= st.controller < len(boards) else "?"
        self.board_info.setText(tr("Conectada a {board} · pin {pin}", board=name, pin=st.pin))
        self.angle_label.setText(tr("Girada {deg}°", deg=f"{st.angle:g}"))
        widgets = (self.length, self.bend, self.split, self.ratio)
        for w in widgets:
            w.blockSignals(True)
        self.length.setValue(int(round(st.length_cm or st.leds * CM_PER_LED)))
        if st.shape == "arc":
            self.bend_label.setText(tr("Curvatura"))
            self.bend.setRange(10, 350)
            self.bend.setToolTip(tr("Cuánto se curva: 90° = un cuarto de círculo, 180° = medio círculo"))
        else:
            self.bend_label.setText(tr("Giro de la esquina"))
            self.bend.setRange(10, 170)
            self.bend.setToolTip(tr("90° = esquina en L"))
        self.bend.setValue(int(round(abs(st.bend_deg))))
        self.split.setValue(int(round(st.split * 100)))
        self.ratio.setValue(st.ratio)
        for w in widgets:
            w.blockSignals(False)
        for w in (self.bend_label, self.bend, self.side_flip):
            w.setVisible(st.shape in ("arc", "corner"))
        for w in (self.split_label, self.split):
            w.setVisible(st.shape == "corner")
        for w in (self.ratio_label, self.ratio):
            w.setVisible(st.shape == "rect")

    def _set_shape(self, shape: str) -> None:
        """Forma para la tira elegida (o todas las tiras elegidas con Ctrl+clic)."""
        targets = self.canvas.sel_strips or {self.canvas.selected}
        for i in targets:
            self.canvas.strips[i] = replace(self.canvas.strips[i], shape=shape, bend=None)
        self.canvas.update()
        self._show_selected()
        self._send()

    def _object_size_changed(self, _v=None) -> None:
        kind, idx = self.canvas.focus
        if kind == "object" and 0 <= idx < len(self.canvas.objects):
            self.canvas.objects[idx] = replace(self.canvas.objects[idx], width_m=self.obj_w.value(),
                                               depth_m=self.obj_d.value())
            self.canvas.update()

    def _bend_changed(self, v: int) -> None:
        st = self._current()
        self._set_current(replace(st, bend=float(-v if st.bend_deg < 0 else v)))
        self._send()

    def _flip_side(self) -> None:
        st = self._current()
        self._set_current(replace(st, bend=-st.bend_deg))
        self._send()

    def _split_changed(self, v: int) -> None:
        self._set_current(replace(self._current(), split=v / 100.0))
        self._send()

    def _ratio_changed(self, v: float) -> None:
        self._set_current(replace(self._current(), ratio=float(v)))
        self._send()

    def _flip(self) -> None:
        st = self._current()
        self._set_current(replace(st, reverse=not st.reverse))
        self._send()

    def _length_changed(self, v: int) -> None:
        self._set_current(replace(self._current(), length_cm=float(v)))
        self._send()

    def _room_changed(self, _v=None) -> None:
        self.canvas.set_room(self.room_w.value(), self.room_d.value())
        self._room_grew(*self.canvas.stage)          # no se puede encoger más que lo que hay dentro
        self._send()

    def _room_grew(self, w: float, d: float) -> None:
        for spin, v in ((self.room_w, w), (self.room_d, d)):
            spin.blockSignals(True)
            spin.setValue(v)
            spin.blockSignals(False)

    # --- en las luces -------------------------------------------------------------------
    def _send(self) -> None:
        """Probar en vivo (sin guardar): el simulador y el ESP32 usan ya la nueva posición."""
        self.canvas.grow_room()                       # que nada quede fuera (largo, forma…)
        self.ctl.lights.set_layout(self.canvas.strips, save=False, stage=self.canvas.stage)

    def _test_wave(self) -> None:
        from ..commands import LightCommand
        self._send()
        self.ctl.lights.sender.send(LightCommand("wave", {"color": "#4dabf7", "color2": "#da77f2",
                                                          "bpm": 120, "beats": 4, "zones": "all"}))

    def _test_chase(self) -> None:
        from ..commands import LightCommand
        self._send()
        self.ctl.lights.sender.send(LightCommand("chase", {"color": "#ffa94d", "bpm": 120, "beats": 1,
                                                           "zones": "all"}))

    def reject(self) -> None:  # Cancelar: las luces vuelven a donde estaban
        strips, stage = self._original
        if (self.canvas.strips, self.canvas.stage) != (strips, stage):
            self.ctl.lights.set_layout(strips, save=False, stage=stage)
        super().reject()

    def _save(self) -> None:
        self.canvas.grow_room()
        # con la posición de cada placa, la cabina y los altavoces
        self.ctl.lights.set_layout(self.canvas.strips, save=True, stage=self.canvas.stage,
                                   controllers=self.canvas.boards, objects=self.canvas.objects)
        self.accept()
