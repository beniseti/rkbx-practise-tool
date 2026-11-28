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
"""

from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from . import theme
from .i18n import tr
from .layout_dialog import part_color
from ..lights.layout import CM_PER_LED, StripLayout, align_offsets, strip_path, strip_point

PAD = 28
BOARD_COLORS = ["#4dabf7", "#ffa94d", "#69db7c", "#da77f2"]
BOARD_W, BOARD_H = 58, 30
SHAPE_NAMES = [("line", "Recta"), ("arc", "Arco"), ("circle", "Círculo"), ("corner", "Esquina en L"),
               ("rect", "Rectángulo")]


def _samples(st: StripLayout, t0: float, t1: float) -> list[float]:
    """Valores de t para dibujar un trozo de la tira (más puntos si es curva o dobla)."""
    n = 2 if st.shape == "line" else max(3, int(48 * (t1 - t0)) + 2)
    return [t0 + (t1 - t0) * i / (n - 1) for i in range(n)]


class StageCanvas(QWidget):
    """La sala desde arriba. Clic = elegir tira; arrastrar = moverla; rueda = girarla."""

    selected_changed = Signal(int)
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
        self.setMinimumSize(420, 320)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    # --- geometría ----------------------------------------------------------------
    def _scale(self) -> tuple[float, float, float]:
        w, d = self.stage
        s = min((self.width() - 2 * PAD) / w, (self.height() - 2 * PAD) / d)
        ox = (self.width() - s * w) / 2
        oy = (self.height() - s * d) / 2
        return s, ox, oy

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
        c = self.to_px(*self.board_pos(i))
        return QRectF(c.x() - BOARD_W / 2, c.y() - BOARD_H / 2, BOARD_W, BOARD_H)

    def _hit_board(self, p: QPointF) -> int | None:
        for i in reversed(range(len(self.boards))):
            if self._board_rect(i).adjusted(-4, -4, 4, 4).contains(p):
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
            p.drawText(r, Qt.AlignCenter, "ESP32")
            p.setPen(col)
            p.drawText(QRectF(r.center().x() - 70, r.bottom() + 1, 140, 16), Qt.AlignCenter, b.name)
        p.end()

    # --- ratón --------------------------------------------------------------------
    # --- selección (Ctrl+clic = varias) y arrastre ------------------------------------
    def selection(self) -> list[tuple[str, int]]:
        return [("strip", i) for i in sorted(self.sel_strips)] + [("board", i) for i in sorted(self.sel_boards)]

    def select_all(self) -> None:
        self.sel_strips = set(range(len(self.strips)))
        self.sel_boards = set(range(len(self.boards)))
        self.update()

    def _center(self, kind: str, i: int) -> tuple[float, float]:
        if kind == "board":
            return self.board_pos(i)
        st = self.strips[i]
        return st.x * self.stage[0], st.y * self.stage[1]

    def _move_to(self, kind: str, i: int, cx: float, cy: float) -> None:
        """Pone el centro del elemento en (cx, cy) metros (dentro de la sala)."""
        w, d = self.stage
        x, y = round(min(1.0, max(0.0, cx / w)), 4), round(min(1.0, max(0.0, cy / d)), 4)
        if kind == "board":
            self.boards[i] = replace(self.boards[i], x=x, y=y)
        else:
            self.strips[i] = replace(self.strips[i], x=x, y=y)

    def mousePressEvent(self, ev):  # noqa: N802 (Qt)
        pos = ev.position()
        add = bool(ev.modifiers() & Qt.ControlModifier)
        hb = self._hit_board(pos)
        hit = None if hb is not None else self._hit(pos)
        if hb is None and hit is None:
            if not add:                                  # clic en vacío: solo la tira del panel
                self.sel_strips, self.sel_boards = {self.selected}, set()
                self.update()
            return
        kind, idx = ("board", hb) if hb is not None else ("strip", hit)
        group = self.sel_boards if kind == "board" else self.sel_strips
        if add:                                          # Ctrl+clic: añadir o quitar de la selección
            if idx in group and len(self.sel_strips) + len(self.sel_boards) > 1:
                group.discard(idx)
                self.update()
                return
            group.add(idx)
        elif idx not in group:                           # clic normal: solo ese
            self.sel_strips, self.sel_boards = set(), set()
            (self.sel_boards if kind == "board" else self.sel_strips).add(idx)
        if kind == "strip" and idx != self.selected:
            self.selected = idx
            self.selected_changed.emit(idx)
        # arrastrar: se mueve todo lo elegido junto
        mx, my = self.to_m(pos)
        self._drag = (mx, my)
        self._drag_from = {k: self._center(*k) for k in self.selection()}
        self.setCursor(Qt.ClosedHandCursor)
        self.update()

    def mouseMoveEvent(self, ev):  # noqa: N802 (Qt)
        if self._drag is None:
            over = self._hit_board(ev.position()) is not None or self._hit(ev.position()) is not None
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
        if self._drag is not None:
            moved_strips = any(k == "strip" for k, _ in self._drag_from)
            self._drag, self._drag_from = None, {}
            self.setCursor(Qt.OpenHandCursor)
            if moved_strips:                             # mover solo placas no cambia los efectos
                self.committed.emit()

    # --- alinear ------------------------------------------------------------------------
    def _bbox(self, kind: str, i: int) -> tuple[float, float, float, float]:
        """(izquierda, arriba, derecha, abajo) en metros."""
        if kind == "board":
            s, _, _ = self._scale()
            cx, cy = self.board_pos(i)
            hw, hh = BOARD_W / 2 / s, BOARD_H / 2 / s
            return cx - hw, cy - hh, cx + hw, cy + hh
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
        self.update()
        moved = any(k == "strip" for k, _ in items)
        if moved:
            self.moved.emit()
            self.committed.emit()
        return moved

    def wheelEvent(self, ev):  # noqa: N802 (Qt)
        if not self.strips:
            return
        step = 5 if ev.modifiers() & Qt.ShiftModifier else 15
        self.rotate(step if ev.angleDelta().y() < 0 else -step)

    def rotate(self, deg: float) -> None:
        st = self.strips[self.selected]
        self.strips[self.selected] = replace(st, angle=round((st.angle + deg) % 360, 1))
        self.moved.emit()
        self.committed.emit()
        self.update()


class StageDialog(QDialog):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle(tr("Escenario"))
        self.resize(920, 660)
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

        body = QHBoxLayout()
        self.canvas = StageCanvas()
        self.canvas.strips = list(ctl.lights.layout)
        self.canvas.stage = ctl.lights.stage
        self.canvas.boards = list(ctl.lights.controllers)
        body.addWidget(self.canvas, 1)

        side = QFrame()
        side.setObjectName("card")
        side.setFixedWidth(250)
        sl = QVBoxLayout(side)
        self.sel_label = QLabel()
        self.sel_label.setStyleSheet("font-size:15px; font-weight:bold;")
        sl.addWidget(self.sel_label)
        self.board_info = QLabel()
        self.board_info.setProperty("role", "dim")
        self.board_info.setWordWrap(True)
        self.board_info.setToolTip(tr("Se cambia en «Mis tiras…»"))
        sl.addWidget(self.board_info)
        rot = QGridLayout()
        for k, (text, deg, tip) in enumerate([("⟲ 15°", -15, tr("Girar a la izquierda")),
                                              ("⟳ 15°", 15, tr("Girar a la derecha")),
                                              ("⟲ 90°", -90, tr("Girar a la izquierda")),
                                              ("⟳ 90°", 90, tr("Girar a la derecha"))]):
            b = QPushButton(text)
            b.setToolTip(tip + "\n" + tr("También con la rueda del ratón (Mayús = de 5 en 5)"))
            b.clicked.connect(lambda _c=False, g=deg: self.canvas.rotate(g))
            rot.addWidget(b, k // 2, k % 2)
        sl.addLayout(rot)
        self.angle_label = QLabel()
        self.angle_label.setProperty("role", "dim")
        sl.addWidget(self.angle_label)
        self.flip = QPushButton(tr("⇄  Cambiar el sentido"))
        self.flip.setToolTip(tr("El cable de datos entra por el otro extremo (la flecha cambia de lado)"))
        self.flip.clicked.connect(self._flip)
        sl.addWidget(self.flip)
        sl.addSpacing(8)
        sl.addWidget(QLabel(tr("Forma")))
        self.shape = QComboBox()
        for key, name in SHAPE_NAMES:
            self.shape.addItem(tr(name), key)
        self.shape.currentIndexChanged.connect(self._shape_changed)
        sl.addWidget(self.shape)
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
            sl.addWidget(w)
        sl.addSpacing(8)
        sl.addWidget(QLabel(tr("Largo de la tira")))
        self.length = QSpinBox()
        self.length.setRange(5, 2000)
        self.length.setSuffix(" cm")
        self.length.valueChanged.connect(self._length_changed)
        sl.addWidget(self.length)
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
        hint = QLabel(tr("Mayús al arrastrar = encajar cada 10 cm. Ctrl+clic = elegir varias (tiras y placas) "
                         "para moverlas o alinearlas juntas."))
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
        self.canvas.moved.connect(self._show_selected)
        self.canvas.committed.connect(self._send)
        self._show_selected()
        QShortcut(QKeySequence.SelectAll, self, self.canvas.select_all)

    # --- tira elegida -------------------------------------------------------------------
    def _current(self) -> StripLayout:
        return self.canvas.strips[self.canvas.selected]

    def _set_current(self, st: StripLayout) -> None:
        self.canvas.strips[self.canvas.selected] = st
        self.canvas.update()

    def _show_selected(self) -> None:
        st = self._current()
        self.sel_label.setText(tr("Tira {n}", n=self.canvas.selected + 1))
        boards = self.canvas.boards
        name = boards[st.controller].name if 0 <= st.controller < len(boards) else "?"
        self.board_info.setText(tr("Conectada a {board} · pin {pin}", board=name, pin=st.pin))
        self.angle_label.setText(tr("Girada {deg}°", deg=f"{st.angle:g}"))
        widgets = (self.length, self.shape, self.bend, self.split, self.ratio)
        for w in widgets:
            w.blockSignals(True)
        self.length.setValue(int(round(st.length_cm or st.leds * CM_PER_LED)))
        self.shape.setCurrentIndex([k for k, _ in SHAPE_NAMES].index(st.shape))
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

    def _shape_changed(self, _i=None) -> None:
        self._set_current(replace(self._current(), shape=self.shape.currentData(), bend=None))
        self._show_selected()
        self._send()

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
        self.canvas.stage = (self.room_w.value(), self.room_d.value())
        self.canvas.update()
        self._send()

    # --- en las luces -------------------------------------------------------------------
    def _send(self) -> None:
        """Probar en vivo (sin guardar): el simulador y el ESP32 usan ya la nueva posición."""
        self.ctl.lights.set_layout(self.canvas.strips, save=False, stage=self.canvas.stage)

    def _test_wave(self) -> None:
        from ..lights.commands import LightCommand
        self._send()
        self.ctl.lights.sender.send(LightCommand("wave", {"color": "#4dabf7", "color2": "#da77f2",
                                                          "bpm": 120, "beats": 4, "zones": "all"}))

    def _test_chase(self) -> None:
        from ..lights.commands import LightCommand
        self._send()
        self.ctl.lights.sender.send(LightCommand("chase", {"color": "#ffa94d", "bpm": 120, "beats": 1,
                                                           "zones": "all"}))

    def reject(self) -> None:  # Cancelar: las luces vuelven a donde estaban
        strips, stage = self._original
        if (self.canvas.strips, self.canvas.stage) != (strips, stage):
            self.ctl.lights.set_layout(strips, save=False, stage=stage)
        super().reject()

    def _save(self) -> None:
        self.ctl.lights.set_layout(self.canvas.strips, save=True, stage=self.canvas.stage,
                                   controllers=self.canvas.boards)   # con la posición de cada placa
        self.accept()
