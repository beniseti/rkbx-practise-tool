"""Montaje de las luces, en visual (pedido del usuario: «que sea visual, que no sea muy técnico»).

Cada tira se dibuja como una tira de luz real, partida en sus partes (cada parte = una zona de
los efectos, con su número). Se cambia con botones − / +: cuántas tiras, cuántos puntos de luz y
en cuántas partes se divide cada una. Clic en una parte = se enciende esa parte en las luces.
Se guarda en config.json (`lights.layout`) y se envía al ESP32, que lo recuerda.

Varias placas ESP32 (pedido del usuario): arriba, una ficha por placa (nombre y dirección en la
red) y «＋ Añadir placa»; cada tira elige en qué placa va. Las tiras se ordenan por placa, así las
zonas de cada placa van seguidas.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QScrollArea, QToolButton, QVBoxLayout, QWidget)

from .i18n import tr
from ..lights.layout import (CM_PER_LED, MAX_BOARDS, MAX_LEDS, MAX_SEGMENTS, MAX_STRIPS, MAX_TOTAL_STRIPS,
                             MAX_ZONES, NEW_BOARD, SAFE_PINS, Controller, StripLayout, apply_assignment,
                             default_address, layout_to_config, needs_restart, normalize_layout,
                             suggest_assignment)

PART_COLORS = ["#ff5c5c", "#ffa94d", "#ffd43b", "#69db7c", "#38d9a9", "#4dabf7", "#748ffc", "#da77f2"]


def part_color(zone: int) -> QColor:
    return QColor(PART_COLORS[(zone - 1) % len(PART_COLORS)])


class Stepper(QWidget):
    """«Título  [−] 14 [+]» con botones grandes."""

    changed = Signal(int)

    def __init__(self, title: str, value: int, lo: int, hi: int, tip: str = "", parent=None):
        super().__init__(parent)
        self.lo, self.hi, self._value = lo, hi, value
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        t = QLabel(title)
        t.setProperty("role", "dim")
        self.minus, self.plus = QToolButton(), QToolButton()
        for b, txt in ((self.minus, "−"), (self.plus, "+")):
            b.setText(txt)
            b.setFixedSize(30, 30)
            b.setAutoRepeat(True)
            b.setStyleSheet("font-size:16px; font-weight:bold;")
        # El número es una etiqueta, no una casilla: con el tema Material, la casilla de edición
        # interna heredaba el relleno de los campos de texto y el número no se veía (visto en real).
        # Clic en el número = escribirlo.
        self._title = title
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setMinimumWidth(48)
        self.label.setCursor(Qt.PointingHandCursor)
        self.label.setStyleSheet("font-size:16px; font-weight:bold;")
        self.label.mousePressEvent = lambda _ev: self._type_value()
        self.minus.clicked.connect(lambda: self.set_value(self._value - 1))
        self.plus.clicked.connect(lambda: self.set_value(self._value + 1))
        lay.addWidget(t)
        lay.addWidget(self.minus)
        lay.addWidget(self.label)
        lay.addWidget(self.plus)
        if tip:
            for w in (self, t, self.label):
                w.setToolTip(tip)
        self._sync()

    def value(self) -> int:
        return self._value

    def set_value(self, v: int) -> None:
        v = max(self.lo, min(self.hi, v))
        if v != self._value:
            self._value = v
            self._sync()
            self.changed.emit(v)

    def set_max(self, hi: int) -> None:
        self.hi = max(self.lo, hi)
        if self._value > self.hi:
            self.set_value(self.hi)
        self._sync()

    def _type_value(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        v, ok = QInputDialog.getInt(self, self._title, f"{self._title} ({self.lo}-{self.hi})",
                                    self._value, self.lo, self.hi)
        if ok:
            self.set_value(v)

    def _sync(self) -> None:
        self.label.setText(str(self._value))
        self.minus.setEnabled(self._value > self.lo)
        self.plus.setEnabled(self._value < self.hi)


class StripView(QWidget):
    """Dibujo de una tira: sus partes de colores con el número de zona y los puntos de luz."""

    part_clicked = Signal(int)          # número de zona

    def __init__(self, parent=None):
        super().__init__(parent)
        self.leds, self.segments, self.first_zone, self.scale_leds = 14, 3, 1, 14
        self.setMinimumHeight(58)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Clic en una parte para encenderla en las luces"))
        self._rects: list[tuple[QRectF, int]] = []

    def set_data(self, leds: int, segments: int, first_zone: int, scale_leds: int) -> None:
        self.leds, self.segments, self.first_zone, self.scale_leds = leds, segments, first_zone, scale_leds
        self.update()

    def paintEvent(self, _ev):  # noqa: N802 (Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        gap = 8
        unit = (w - gap * (self.segments - 1) - 4) / max(self.scale_leds, 1)
        dot = max(2.5, min(7.0, unit * 0.32))
        self._rects = []
        x = 2.0
        font = QFont(self.font())
        font.setBold(True)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() + 1)
        p.setFont(font)
        for c in range(self.segments):
            a, b = c * self.leds // self.segments, (c + 1) * self.leds // self.segments
            n = b - a
            zone = self.first_zone + c
            col = part_color(zone)
            rect = QRectF(x, 6, max(n * unit, 14), h - 12)
            self._rects.append((rect, zone))
            bg = QColor(col)
            bg.setAlpha(45)
            p.setPen(QPen(col, 2))
            p.setBrush(bg)
            p.drawRoundedRect(rect, 10, 10)
            for i in range(n):                                     # los puntos de luz
                cx = rect.left() + (i + 0.5) * (rect.width() / n)
                p.setPen(Qt.NoPen)
                glow = QColor(col)
                glow.setAlpha(70)
                p.setBrush(glow)
                p.drawEllipse(QRectF(cx - dot * 1.8, rect.center().y() - dot * 1.8, dot * 3.6, dot * 3.6))
                p.setBrush(col)
                p.drawEllipse(QRectF(cx - dot, rect.center().y() - dot, dot * 2, dot * 2))
            badge = QRectF(rect.left() + 4, rect.top() + 3, 22, 18)          # número de zona
            p.setBrush(QColor(0, 0, 0, 170))
            p.drawRoundedRect(badge, 6, 6)
            p.setPen(QColor("#ffffff"))
            p.drawText(badge, Qt.AlignCenter, str(zone))
            x = rect.right() + gap
        p.end()

    def mousePressEvent(self, ev):  # noqa: N802 (Qt)
        pos = ev.position() if hasattr(ev, "position") else ev.pos()
        for rect, zone in self._rects:
            if rect.contains(pos):
                self.part_clicked.emit(zone)
                return


class BoardDialog(QDialog):
    """Nombre de una placa y dónde encontrarla en la red."""

    def __init__(self, ctl: Controller, number: int, can_remove: bool, parent=None):
        super().__init__(parent)
        self.removed = False
        self._ctl = ctl
        self.setWindowTitle(tr("Placa {n}", n=number))
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(ctl.name)
        self.board_id = QLineEdit(ctl.board_id or "")
        self.board_id.setPlaceholderText(tr("(sin enlazar: usa «Buscar placas»)"))
        self.board_id.setToolTip(tr("Identificador del chip de la placa (sale en el monitor serie al arrancar "
                                    "y en «Buscar placas»). Con él se encuentra en la red aunque cambie de IP."))
        self.address = QLineEdit(", ".join(ctl.address))
        self.address.setToolTip(tr("Opcional: nombre en la red o IP, por si no responde a la búsqueda. "
                                   "Varias, separadas por comas."))
        form.addRow(tr("Nombre"), self.name)
        form.addRow(tr("Identificador"), self.board_id)
        form.addRow(tr("Dirección (opcional)"), self.address)
        lay.addLayout(form)
        hint = QLabel(tr("Todas las placas llevan el mismo programa: cada una se presenta con el "
                         "identificador de su chip y la app la encuentra sola. Con varias placas, todas "
                         "tienen que estar en la Wi-Fi de casa."))
        hint.setWordWrap(True)
        hint.setProperty("role", "dim")
        lay.addWidget(hint)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        if can_remove:
            rm = btns.addButton(tr("Quitar placa"), QDialogButtonBox.DestructiveRole)
            rm.clicked.connect(self._remove)
        lay.addWidget(btns)

    def _remove(self) -> None:
        self.removed = True
        self.accept()

    def controller(self, number: int) -> Controller:
        addr = [a.strip() for a in self.address.text().replace(";", ",").split(",") if a.strip()]
        bid = self.board_id.text().strip().lower() or None
        return replace(self._ctl, name=self.name.text().strip() or tr("Placa {n}", n=number),
                       address=addr or default_address(number - 1),       # conserva su sitio en el escenario
                       board_id=bid)


class FindBoardsDialog(QDialog):
    """«Buscar placas»: las placas que responden en la red y a qué placa de la app va cada una."""

    def __init__(self, controllers: list[Controller], port: int, parent=None):
        super().__init__(parent)
        self.controllers = list(controllers)
        self.port = port
        self.found = []
        self.setWindowTitle(tr("Buscar placas"))
        self.resize(560, 320)
        lay = QVBoxLayout(self)
        intro = QLabel(tr("Placas de luces encendidas en tu red. Elige a qué placa de la app va cada una; "
                          "«💡 Parpadear» la hace destellar para saber cuál es."))
        intro.setWordWrap(True)
        intro.setProperty("role", "dim")
        lay.addWidget(intro)
        self.holder_box = QVBoxLayout()           # aquí va una lista nueva en cada búsqueda
        lay.addLayout(self.holder_box)
        self.holder: QWidget | None = None
        lay.addStretch(1)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        again = btns.addButton(tr("🔍 Buscar otra vez"), QDialogButtonBox.ActionRole)
        again.clicked.connect(self.search)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        self.combos: list[QComboBox] = []
        self.search()

    def search(self) -> None:
        from PySide6.QtWidgets import QApplication
        from ..lights.discovery import discover
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.found = discover(self.port, timeout=1.2)
        finally:
            QApplication.restoreOverrideCursor()
        if self.holder is not None:
            self.holder.setParent(None)
            self.holder.deleteLater()
        self.holder = QWidget()
        self.rows = QVBoxLayout(self.holder)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.holder_box.addWidget(self.holder)
        self.combos = []
        if not self.found:
            msg = QLabel(tr("No ha respondido ninguna placa. ¿Están encendidas y en la misma Wi-Fi que el PC? "
                            "Las placas con un programa anterior no responden: vuelve a subirlo."))
            msg.setWordWrap(True)
            self.rows.addWidget(msg)
            return
        sug = suggest_assignment(self.controllers, [b.id for b in self.found])
        for info, target in zip(self.found, sug):
            row = QHBoxLayout()
            text = f"🔌 {info.id}  ·  {info.ip}  ·  " + tr("{n} tiras", n=info.strips)
            if info.net == "master" or (info.access_point and not info.net):
                text += "  ·  " + tr("maestra (crea la Wi-Fi)")
            elif info.net == "client":
                text += "  ·  " + tr("unida a la maestra")
            row.addWidget(QLabel(text), 1)
            combo = QComboBox()
            combo.addItem(tr("No usar"), None)
            for i, c in enumerate(self.controllers):
                combo.addItem(c.name, i)
            if len(self.controllers) < MAX_BOARDS:
                combo.addItem(tr("Placa nueva"), NEW_BOARD)
            k = combo.findData(target)
            combo.setCurrentIndex(k if k >= 0 else 0)
            self.combos.append(combo)
            row.addWidget(combo)
            blink = QPushButton(tr("💡 Parpadear"))
            blink.setToolTip(tr("Esta placa destella en blanco unos segundos"))
            blink.clicked.connect(lambda _c=False, ip=info.ip: self._blink(ip))
            row.addWidget(blink)
            self.rows.addLayout(row)

    def _blink(self, ip: str) -> None:
        from ..lights.commands import LightCommand
        from ..lights.discovery import send_to
        cmd = LightCommand("strobe", {"color": "blanco", "hz": 4, "dur_ms": 3000, "zones": "all"})
        send_to(ip, self.port, cmd.to_json())

    def result(self) -> list[Controller]:
        pairs = [(info.id, combo.currentData()) for info, combo in zip(self.found, self.combos)]
        return apply_assignment(self.controllers, pairs, lambda n: tr("Placa {n}", n=n))


class StripCard(QFrame):
    """Una tira: nombre, dibujo y botones − / + para puntos de luz y partes."""

    changed = Signal()
    board_changed = Signal()
    removed = Signal(object)
    part_clicked = Signal(int)

    def __init__(self, strip: StripLayout, parent=None):
        super().__init__(parent)
        self._pin = strip.pin
        self._orig = strip            # conserva su sitio en el escenario
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 10)
        top = QHBoxLayout()
        self.title = QLabel()
        self.title.setStyleSheet("font-size:15px; font-weight:bold;")
        top.addWidget(self.title)
        top.addStretch(1)
        self.leds = Stepper(tr("Puntos de luz"), strip.leds, 1, MAX_LEDS,
                            tr("Cuántas luces se pueden encender por separado.\n"
                               "En tiras de 12 V (WS2811), cuenta cada grupo de 3 LEDs como 1."))
        self.parts = Stepper(tr("Partes"), strip.segments, 1, MAX_SEGMENTS,
                             tr("En cuántos trozos iguales se divide la tira.\n"
                                "Cada trozo puede tener su propio efecto."))
        top.addWidget(self.leds)
        top.addSpacing(14)
        top.addWidget(self.parts)
        self.delete = QToolButton()
        self.delete.setText("✕")
        self.delete.setToolTip(tr("Quitar esta tira"))
        self.delete.setFixedSize(30, 30)
        top.addSpacing(8)
        top.addWidget(self.delete)
        lay.addLayout(top)
        self.view = StripView()
        lay.addWidget(self.view)
        bottom = QHBoxLayout()
        self.board_label = QLabel(tr("Va en la placa"))
        self.board_label.setProperty("role", "dim")
        self.board = QComboBox()
        self.board.setToolTip(tr("A qué placa ESP32 va conectado el cable de datos de esta tira"))
        self.board.currentIndexChanged.connect(lambda _i: self.board_changed.emit())
        bottom.addWidget(self.board_label)
        bottom.addWidget(self.board)
        bottom.addStretch(1)
        pin_label = QLabel(tr("Cable de datos en el pin"))
        pin_label.setProperty("role", "dim")
        self.pin = QComboBox()
        for p in SAFE_PINS:
            self.pin.addItem(f"{p}", p)
        self.pin.setToolTip(tr("Pin del ESP32 al que va el cable de datos de esta tira.\n"
                               "Se elige una vez al montarla; si lo cambias, las luces se reinician un momento."))
        if strip.pin in SAFE_PINS:
            self.pin.setCurrentIndex(SAFE_PINS.index(strip.pin))
        self.pin.currentIndexChanged.connect(lambda _i: self.changed.emit())
        bottom.addWidget(pin_label)
        bottom.addWidget(self.pin)
        lay.addLayout(bottom)
        self.leds.changed.connect(lambda _v: self.changed.emit())
        self.parts.changed.connect(lambda _v: self.changed.emit())
        self.delete.clicked.connect(lambda: self.removed.emit(self))
        self.view.part_clicked.connect(self.part_clicked.emit)

    def strip(self) -> StripLayout:
        o, leds = self._orig, self.leds.value()
        length = o.length_cm
        if length is not None and abs(length - o.leds * CM_PER_LED) < 0.05:
            length = None              # largo calculado por los puntos de luz: se recalcula
        board = self.board.currentIndex() if self.board.count() else o.controller
        return replace(o, leds=leds, segments=self.parts.value(), pin=self.pin.currentData(),
                       length_cm=length, controller=max(0, board))

    def set_boards(self, names: list[str], current: int) -> None:
        """Placas que se pueden elegir (el desplegable solo se ve si hay más de una)."""
        self.board.blockSignals(True)
        self.board.clear()
        self.board.addItems(names)
        self.board.setCurrentIndex(min(max(0, current), len(names) - 1))
        self.board.blockSignals(False)
        self.board.setVisible(len(names) > 1)
        self.board_label.setVisible(len(names) > 1)

    def set_taken_pins(self, taken: set[int]) -> None:
        """Pines que usan otras tiras: se ven en gris y no se pueden elegir."""
        model = self.pin.model()
        for i, p in enumerate(SAFE_PINS):
            item = model.item(i)
            item.setEnabled(p not in taken)
            self.pin.setItemText(i, f"{p}" + (tr("  (otra tira)") if p in taken else ""))


class LayoutDialog(QDialog):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle(tr("Mis luces"))
        self.resize(780, 600)
        root = QVBoxLayout(self)
        head = QLabel(tr("Tus tiras de luz"))
        head.setStyleSheet("font-size:18px; font-weight:bold;")
        root.addWidget(head)
        sub = QLabel(tr("Añade tus tiras (hasta 8 por placa) y dile cuántas luces tiene cada una y en cuántas "
                        "partes la quieres dividir. Cada parte de color puede tener su propio efecto. "
                        "Toca una parte para verla encenderse."))
        sub.setWordWrap(True)
        sub.setProperty("role", "dim")
        root.addWidget(sub)

        # placas ESP32
        self.boards_row = QHBoxLayout()
        self.boards_row.setSpacing(6)
        root.addLayout(self.boards_row)

        self.cards_box = QVBoxLayout()
        self.cards_box.setSpacing(10)
        holder = QWidget()
        inner = QVBoxLayout(holder)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.addLayout(self.cards_box)
        self.add_btn = QPushButton(tr("＋  Añadir tira"))
        self.add_btn.setMinimumHeight(46)
        from . import theme
        self.add_btn.setStyleSheet(f"QPushButton {{ border:2px dashed {theme.BORDER}; border-radius:16px; "
                                   f"font-size:15px; color:{theme.TEXT_DIM}; background:transparent; }} "
                                   f"QPushButton:hover {{ border-color:{theme.ACCENT}; color:{theme.ACCENT}; }} "
                                   f"QPushButton:disabled {{ color:{theme.BORDER}; }}")
        self.add_btn.clicked.connect(self._add)
        inner.addWidget(self.add_btn)
        inner.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(holder)
        root.addWidget(scroll, 1)

        self.summary = QLabel()
        self.summary.setProperty("role", "dim")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)

        btns = QHBoxLayout()
        test = QPushButton(tr("✨  Probar en las luces"))
        test.setToolTip(tr("Cada parte se enciende de su color en las luces de verdad (y en el simulador)"))
        test.clicked.connect(self._identify)
        save = QPushButton(tr("Guardar"))
        save.setDefault(True)
        save.setProperty("role", "primary")
        save.clicked.connect(self._save)
        cancel = QPushButton(tr("Cancelar"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(test)
        btns.addStretch(1)
        btns.addWidget(cancel)
        btns.addWidget(save)
        root.addLayout(btns)

        self.cards: list[StripCard] = []
        self.controllers: list[Controller] = list(ctl.lights.controllers)
        self._original = (list(ctl.lights.layout), list(self.controllers))   # para deshacer si se cancela
        for s in ctl.lights.layout:
            self._add_card(s)
        self._show_boards()
        self._refresh()

    # --- placas -----------------------------------------------------------------
    def _show_boards(self) -> None:
        while self.boards_row.count():
            w = self.boards_row.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        title = QLabel(tr("Placas:"))
        title.setProperty("role", "dim")
        self.boards_row.addWidget(title)
        for i, c in enumerate(self.controllers):
            b = QPushButton(f"🔌 {c.name}" + (f" · {c.board_id}" if c.board_id else "") + "  ✎")
            where = c.board_id or ", ".join(c.address) or tr("sin enlazar")
            b.setToolTip(tr("{name}: {address}. Clic para cambiar el nombre o la dirección.",
                            name=c.name, address=where))
            b.clicked.connect(lambda _c=False, k=i: self._edit_board(k))
            self.boards_row.addWidget(b)
        add = QPushButton(tr("＋ Añadir placa"))
        add.setToolTip(tr("Otra placa ESP32 con sus propias tiras (hasta {n})", n=MAX_BOARDS))
        add.setEnabled(len(self.controllers) < MAX_BOARDS)
        add.clicked.connect(self._add_board)
        self.boards_row.addWidget(add)
        find = QPushButton(tr("🔍 Buscar placas"))
        find.setToolTip(tr("Encuentra las placas encendidas en la red y las enlaza con las de la app"))
        find.clicked.connect(self._find_boards)
        self.boards_row.addWidget(find)
        self.boards_row.addStretch(1)
        names = [c.name for c in self.controllers]
        for card in self.cards:
            card.set_boards(names, card.strip().controller)

    def _find_boards(self) -> None:
        dlg = FindBoardsDialog(self.controllers, self.ctl.cfg.lights.esp32_port, self)
        if dlg.exec() != QDialog.Accepted or not dlg.found:
            return
        self.controllers = dlg.result()
        self._show_boards()
        self._refresh()

    def _add_board(self) -> None:
        if len(self.controllers) >= MAX_BOARDS:
            return
        n = len(self.controllers) + 1
        self.controllers.append(Controller(tr("Placa {n}", n=n), default_address(n - 1)))
        self._show_boards()
        self._refresh()

    def _edit_board(self, index: int) -> None:
        dlg = BoardDialog(self.controllers[index], index + 1, len(self.controllers) > 1, self)
        if dlg.exec() != QDialog.Accepted:
            return
        if dlg.removed:
            # sus tiras pasan a la placa anterior (o a la 1); las de placas posteriores bajan un número
            dest = max(0, index - 1)
            strips = []
            for s in self.strips():
                c = s.controller
                c = dest if c == index else (c - 1 if c > index else c)
                strips.append(replace(s, controller=c))
            del self.controllers[index]
            self._rebuild_cards(strips)
        else:
            self.controllers[index] = dlg.controller(index + 1)
        self._show_boards()
        self._refresh()

    # --- tiras ----------------------------------------------------------------
    def _add_card(self, s: StripLayout) -> None:
        card = StripCard(s)
        card.set_boards([c.name for c in self.controllers], s.controller)
        card.changed.connect(self._refresh)
        card.board_changed.connect(self._board_changed)
        card.removed.connect(self._remove)
        card.part_clicked.connect(self._flash_part)
        self.cards.append(card)
        self.cards_box.addWidget(card)

    def _rebuild_cards(self, strips: list[StripLayout]) -> None:
        """Vuelve a crear las tarjetas (ordenadas por placa, como se numeran las zonas)."""
        for c in self.cards:
            c.setParent(None)
            c.deleteLater()
        self.cards = []
        for s in sorted(strips, key=lambda s: s.controller):
            self._add_card(s)

    def _board_changed(self) -> None:
        self._rebuild_cards(self.strips())
        self._refresh()

    def _count(self, board: int) -> int:
        return sum(1 for s in self.strips() if s.controller == board)

    def _add(self) -> None:
        if len(self.cards) >= MAX_TOTAL_STRIPS:
            return
        last = self.cards[-1].strip() if self.cards else StripLayout(14, 3)
        board = last.controller
        if self._count(board) >= MAX_STRIPS:          # placa llena: la siguiente con sitio
            free = [b for b in range(len(self.controllers)) if self._count(b) < MAX_STRIPS]
            if not free:
                return
            board = free[0]
        strips = self.strips() + [StripLayout(last.leds, last.segments, controller=board)]
        new = normalize_layout(layout_to_config(strips, controllers=self.controllers))
        self._rebuild_cards(new)
        self._refresh()

    def _remove(self, card: StripCard) -> None:
        if len(self.cards) <= 1:
            return
        self.cards.remove(card)
        card.setParent(None)
        card.deleteLater()
        self._refresh()

    def strips(self) -> list[StripLayout]:
        return [c.strip() for c in self.cards]

    def _normalized(self) -> list[StripLayout]:
        return normalize_layout(layout_to_config(self.strips(), controllers=self.controllers))

    def _refresh(self) -> None:
        scale = max(c.leds.value() for c in self.cards)
        zone = 1
        used = sum(c.parts.value() for c in self.cards)
        strips = self.strips()
        for i, c in enumerate(self.cards, start=1):
            board = strips[i - 1].controller
            name = self.controllers[board].name if len(self.controllers) > 1 and board < len(self.controllers) else ""
            c.title.setText(tr("Tira {n}", n=i) + (f"  ·  {name}" if name else ""))
            c.set_taken_pins({s.pin for k, s in enumerate(strips) if k != i - 1 and s.controller == board})
            # no más partes que luces ni más de 64 partes en total
            room = MAX_ZONES - (used - c.parts.value())
            c.parts.set_max(min(MAX_SEGMENTS, c.leds.value(), room))
            c.delete.setVisible(len(self.cards) > 1)
            c.view.set_data(c.leds.value(), c.parts.value(), zone, scale)
            zone += c.parts.value()
        n = len(self.cards)
        full = n >= MAX_TOTAL_STRIPS or all(self._count(b) >= MAX_STRIPS for b in range(len(self.controllers)))
        self.add_btn.setEnabled(not full)
        self.add_btn.setText(tr("＋  Añadir tira") if not full else tr("Máximo {n} tiras por placa", n=MAX_STRIPS))
        parts = zone - 1
        text = tr("{n} tira · {parts} partes con efecto propio" if n == 1
                  else "{n} tiras · {parts} partes con efecto propio", n=n, parts=parts)
        if len(self.controllers) > 1:
            text += " · " + tr("{n} placas", n=len(self.controllers))
        # Tiras nuevas o pines cambiados: el ESP32 solo los usa tras guardar (se reinicia).
        if hasattr(self, "_original") and needs_restart(self._original[0], self._normalized()):
            text += "\n⚠ " + tr("Pulsa «Guardar» para que las luces usen las tiras o pines nuevos "
                                "(se reinician un momento). Hasta entonces, probar no las enciende.")
        self.summary.setText(text)

    def reject(self) -> None:  # Cancelar: las luces vuelven al montaje guardado
        strips, controllers = self._original
        if self.ctl.lights.layout != strips or self.ctl.lights.controllers != controllers:
            self.ctl.lights.set_layout(strips, save=False, controllers=controllers)
        super().reject()

    # --- en las luces -----------------------------------------------------------
    def _send_layout(self) -> None:
        # Probar no reinicia las luces: si cambian pines o nº de tiras, se prueba con lo que hay
        # hasta pulsar «Guardar».
        if not needs_restart(self.ctl.lights.layout, self._normalized()):
            self.ctl.lights.set_layout(self.strips(), save=False, controllers=self.controllers)

    def _flash_part(self, zone: int) -> None:
        from ..lights.commands import LightCommand
        self._send_layout()
        color = part_color(zone).name()
        self.ctl.lights.sender.send(LightCommand("flash", {"color": color, "dur_ms": 1200, "zones": str(zone)}))

    def _identify(self) -> None:
        from ..lights.commands import LightCommand
        self._send_layout()
        self.ctl.lights.sender.send(LightCommand("identify", {"dur_ms": 8000}))

    def _save(self) -> None:
        restart = needs_restart(self.ctl.lights.layout, self._normalized())
        ok = self.ctl.lights.set_layout(self.strips(), save=True, controllers=self.controllers)
        if not ok:
            QMessageBox.information(self, tr("Mis luces"),
                                    tr("Guardado. Las luces no han respondido (¿están encendidas y en la "
                                       "misma Wi-Fi?); se les enviará al activar «Luces»."))
        elif restart:
            QMessageBox.information(self, tr("Mis luces"),
                                    tr("Guardado. Como has cambiado pines o el número de tiras, las luces "
                                       "se reinician un momento para usarlos."))
        self.accept()
