"""Editor de efectos de luces por tema: ver los cambios del tema y asignar efectos."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QToolTip, QVBoxLayout, QWidget)

from rkbx_practice.ui import theme

from rkbx_practice.ui.i18n import tr
from rkbx_practice.library.models import Track
from ..commands import LightCommand, format_params, parse_params, resolve_live
from ..show import LightEvent, LightShow

NO_FX = tr("(ninguno)")

# Nombres para el usuario (pedido: «más amigable»); el nombre técnico va entre paréntesis.
FX_NAMES = {
    "flash": tr("Destello"), "strobe": tr("Estroboscopio"), "color": tr("Color fijo"), "off": tr("Apagón"),
    "pulse": tr("Latido al ritmo"), "breathe": tr("Respiración"), "alternate": tr("Pares / impares"),
    "chase": tr("Persecución"), "wave": tr("Ola"), "twinkle": tr("Destellos sueltos"),
    "rainbow": tr("Arcoíris"), "build": tr("Subida (tensión)"), "prebuild": tr("Carga de las tiras"),
}
MANUAL_MARK = "✋"


def fx_label(name: str) -> str:
    nice = FX_NAMES.get(name)
    return f"{nice} ({name})" if nice else name


def _signature(label: str, fx: str | None, params: dict) -> str:
    return "\x1f".join((label or "", fx or "", format_params(params)))


def fill_fx_combo(combo: QComboBox, effects, current: str | None, with_none: bool = True) -> None:
    if with_none:
        combo.addItem(NO_FX, None)
    for name in effects:
        combo.addItem(fx_label(name), name)
    i = combo.findData(current)
    combo.setCurrentIndex(i if i >= 0 else 0)

# Colores de las frases (inspirados en los de Rekordbox).
PHRASE_COLORS = {
    "intro": "#2f6fd6", "up": "#e0a020", "down": "#7b52d9", "chorus": "#e04545",
    "outro": "#2fa88a", "verse": "#3a9fb0", "bridge": "#c062c0",
}
ENERGY_CHANGE_COLORS = {"drop": "#ffffff", "break": "#7fb0ff"}
ROLE_COLORS = {"intro": "#2f6fd6", "groove": "#7b52d9", "peak": "#e08a20", "breakdown": "#2a4f80",
               "buildup": "#d8c020", "drop": "#e03030", "outro": "#2fa88a"}
# Colores de las 3 bandas como en la forma de onda de 3 bandas de Rekordbox.
BAND_COLORS = {"low": QColor(30, 110, 255, 150), "mid": QColor(255, 160, 40, 120),
               "high": QColor(240, 240, 240, 110)}


def phrase_color(label: str) -> QColor:
    return QColor(PHRASE_COLORS.get(label.lower().split(" ")[0], "#666666"))


class TimelineWidget(QWidget):
    """Línea de tiempo del tema: frases, energía de graves, eventos y cursor de reproducción."""

    beatClicked = Signal(int)
    beatDoubleClicked = Signal(int)

    PHRASE_H = 16
    ROLE_H = 16
    MARGIN = 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.setMouseTracking(True)
        self.analysis = None
        self.events: list[LightEvent] = []
        self.selected_beat: int | None = None
        self.playhead_beat: float | None = None

    # --- datos ---------------------------------------------------------
    def set_data(self, analysis, events: list[LightEvent]) -> None:
        self.analysis = analysis
        self.events = sorted(events, key=lambda e: e.beat)
        self.update()

    def set_selected(self, beat: int | None) -> None:
        self.selected_beat = beat
        self.update()

    def set_playhead(self, beat: float | None) -> None:
        if beat != self.playhead_beat:
            self.playhead_beat = beat
            self.update()

    # --- geometría -------------------------------------------------------
    def _n(self) -> int:
        return len(self.analysis.grid.times) if self.analysis else 0

    def _x(self, beat: float) -> float:
        n = max(self._n(), 1)
        w = self.width() - 2 * self.MARGIN
        return self.MARGIN + (beat - 1) / n * w

    def _beat_at(self, x: float) -> int:
        n = max(self._n(), 1)
        w = max(self.width() - 2 * self.MARGIN, 1)
        return int(min(max(1, round((x - self.MARGIN) / w * n + 1)), n))

    # --- dibujo --------------------------------------------------------
    def paintEvent(self, _ev) -> None:  # noqa: N802 (Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.PANEL))
        if not self.analysis or not self._n():
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(self.rect(), Qt.AlignCenter, tr("Sin análisis"))
            return
        n = self._n()
        top, bottom = self.MARGIN, self.height() - self.MARGIN
        phrase_top = bottom - self.PHRASE_H

        # Rejilla de compases (cada 16 compases, más marcada).
        numbers = self.analysis.grid.beat_numbers
        bar = 0
        for i, num in enumerate(numbers):
            if num != 1:
                continue
            bar += 1
            if bar % 4 != 1:
                continue
            x = self._x(i + 1)
            p.setPen(QPen(QColor("#3a3a3a" if bar % 16 == 1 else "#262626"), 1))
            p.drawLine(QPointF(x, top), QPointF(x, phrase_top))

        # Frases: bandas de color con su nombre.
        phrases = self.analysis.phrases
        f = QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1))
        p.setFont(f)
        for k, ph in enumerate(phrases):
            end = phrases[k + 1].beat if k + 1 < len(phrases) else n + 1
            r = QRectF(self._x(ph.beat), phrase_top, self._x(end) - self._x(ph.beat), self.PHRASE_H)
            p.fillRect(r.adjusted(0, 0, -1, 0), phrase_color(ph.label))
            if r.width() > 34:
                p.setPen(QColor("#ffffff"))
                p.drawText(r.adjusted(3, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, ph.label)

        # Papel de cada sección (estructura musical), en una franja sobre las frases.
        role_top = phrase_top - self.ROLE_H - 2
        from ..structure import ROLE_NAMES_ES
        for sec in getattr(self.analysis, "sections", []) or []:
            r = QRectF(self._x(sec.start), role_top, self._x(sec.end) - self._x(sec.start), self.ROLE_H)
            p.fillRect(r.adjusted(0, 0, -1, 0), QColor(ROLE_COLORS.get(sec.role, "#555555")))
            if r.width() > 40:
                p.setPen(QColor("#000000" if sec.role == "buildup" else "#ffffff"))
                p.drawText(r.adjusted(3, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft,
                           ROLE_NAMES_ES.get(sec.role, sec.role))

        # Energía por bandas (graves, medios, agudos), apiladas desde la franja de papeles.
        bands = getattr(self.analysis, "bands", {}) or {}
        if not bands and self.analysis.beat_energy:
            bands = {"low": self.analysis.beat_energy}
        h = role_top - top - 16
        for name in ("high", "mid", "low"):
            vals = bands.get(name)
            if not vals:
                continue
            path = QPainterPath(QPointF(self._x(1), role_top - 2))
            for i, e in enumerate(vals):
                path.lineTo(QPointF(self._x(i + 1), role_top - 2 - e * h))
            path.lineTo(QPointF(self._x(len(vals)), role_top - 2))
            path.closeSubpath()
            p.fillPath(path, QBrush(BAND_COLORS[name]))

        # Minidrops: franja negra en el hueco sin bombo (ahí habrá apagón).
        for md in getattr(self.analysis, "minidrops", []) or []:
            r = QRectF(self._x(md.dip_start), top + 10, self._x(md.returns) - self._x(md.dip_start),
                       role_top - top - 10)
            p.fillRect(r, QColor(0, 0, 0, 200))
            p.setPen(QPen(QColor("#ff5555"), 1))
            p.drawLine(QPointF(self._x(md.returns), top + 10), QPointF(self._x(md.returns), role_top))

        # Golpes sueltos (picos aislados en partes sin bombo): rayita blanca desde arriba.
        for h in getattr(self.analysis, "hits", []) or []:
            x = self._x(h.beat)
            p.setPen(QPen(QColor(255, 255, 255, 200), 2))
            p.drawLine(QPointF(x, top + 10), QPointF(x, top + 28))

        # Cambios de energía (drop/break): línea fina.
        for c in self.analysis.changes:
            x = self._x(c.beat)
            p.setPen(QPen(QColor(ENERGY_CHANGE_COLORS.get(c.kind, "#ffffff")), 1, Qt.DashLine))
            p.drawLine(QPointF(x, top + 12), QPointF(x, role_top))

        # Eventos con efecto: triángulo arriba (amarillo; seleccionado en blanco).
        for ev in self.events:
            x = self._x(ev.beat)
            sel = ev.beat == self.selected_beat
            color = QColor("#ffffff" if sel else (theme.ROW_STYLES["next"][1] if ev.fx else "#666666"))
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            size = 6 if sel else 4.5
            if ev.source == "manual" and not sel:          # hecho a mano: cian (no se borra al regenerar)
                p.setBrush(QColor("#22E5FF"))
            p.drawPolygon(QPolygonF([QPointF(x - size, top), QPointF(x + size, top), QPointF(x, top + size * 1.6)]))
            if sel:
                p.setPen(QPen(color, 1))
                p.drawLine(QPointF(x, top + 8), QPointF(x, bottom))

        # Cursor de reproducción.
        if self.playhead_beat is not None:
            x = self._x(self.playhead_beat)
            p.setPen(QPen(QColor(theme.MASTER), 2))
            p.drawLine(QPointF(x, top), QPointF(x, bottom))

    # --- ratón ---------------------------------------------------------
    def _near_event(self, x: float) -> LightEvent | None:
        best = min(self.events, key=lambda e: abs(self._x(e.beat) - x), default=None)
        return best if best is not None and abs(self._x(best.beat) - x) <= 6 else None

    def mousePressEvent(self, ev) -> None:  # noqa: N802 (Qt)
        if not self.analysis:
            return
        x = ev.position().x()
        near = self._near_event(x)
        self.beatClicked.emit(near.beat if near else self._beat_at(x))

    def mouseDoubleClickEvent(self, ev) -> None:  # noqa: N802 (Qt)
        if self.analysis:
            self.beatDoubleClicked.emit(self._beat_at(ev.position().x()))

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802 (Qt)
        if not self.analysis:
            return
        x = ev.position().x()
        beat = self._beat_at(x)
        near = self._near_event(x)
        phrase = next((ph.label for ph in reversed(self.analysis.phrases) if ph.beat <= beat), "—")
        sec = next((x for x in getattr(self.analysis, "sections", []) if x.start <= beat < x.end), None)
        if sec is not None:
            phrase = f"{sec.name_es} · graves {sec.low:.2f}"
        t = self.analysis.beat_time(beat)
        text = f"{tr('Compás')} {self.analysis.bar_beat(beat)} · {int(t // 60)}:{t % 60:04.1f} · {phrase}" if t is not None else ""
        if near is not None and near.fx:
            text += f"\nEvento: {near.label} → {fx_label(near.fx)} {format_params(near.params)}"
            if near.source == "manual":
                text += "\n" + MANUAL_MARK + " " + tr("Hecho a mano: no se borra al regenerar")
        elif near is None:
            text += "\n" + tr("Doble clic: añadir un efecto aquí")
        QToolTip.showText(ev.globalPosition().toPoint(), text, self)


class LightsEditor(QDialog):
    COLS = [tr("Compás"), tr("Tiempo"), tr("Sección"), tr("Efecto"), tr("Parámetros"), ""]

    def __init__(self, controller, tracks: list[tuple[str, Track]], parent=None, position_provider=None):
        """`tracks`: [(texto para el desplegable, tema)], el primero es el que suena.
        `position_provider()` → {track_id: posición en segundos} de los temas que suenan."""
        super().__init__(parent)
        self.ctl = controller
        self.mgr = controller.lights
        self.effects = self.mgr.cfg.lights.effects
        self.show: LightShow | None = None
        self.analysis = None
        self.track: Track | None = None
        self.position_provider = position_provider
        self.setWindowTitle(tr("Efectos de luces"))
        self.resize(900, 640)
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.track_combo = QComboBox()
        for label, t in tracks:
            self.track_combo.addItem(label, t.id)
        self.track_combo.currentIndexChanged.connect(self._load_selected)
        top.addWidget(QLabel(tr("Tema:")))
        top.addWidget(self.track_combo, 1)
        lay.addLayout(top)

        self.info = QLabel("")
        self.info.setProperty("role", "dim")
        lay.addWidget(self.info)

        self.timeline = TimelineWidget()
        self.timeline.beatClicked.connect(self._timeline_clicked)
        self.timeline.beatDoubleClicked.connect(self._timeline_double_clicked)
        lay.addWidget(self.timeline)
        from ..structure import ROLE_NAMES_ES
        legend = QLabel("Estructura: " + "  ".join(
            f"<span style='color:{c}'>■</span> {ROLE_NAMES_ES[r]}" for r, c in ROLE_COLORS.items())
            + "<br>Bandas: <span style='color:#1e6eff'>■</span> graves  <span style='color:#ffa028'>■</span> medios"
            + "  <span style='color:#f0f0f0'>■</span> agudos   ·   Frases de Rekordbox: franja inferior"
            + "   <span style='color:#ffe14d'>▼</span> evento   <span style='color:#22e5ff'>▼</span> hecho a mano"
            + "   <span style='color:#ff8a00'>|</span> reproducción"
            + "   <span style='color:#ff5555'>▌</span> minidrop (apagón)"
            + "   <span style='color:#ffffff'>╵</span> golpe (apagón → destello)")
        legend.setProperty("role", "dim")
        lay.addWidget(legend)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader()
        for c in (0, 1, 3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.Fixed)          # «Probar» entero (antes salía cortado)
        self.table.setColumnWidth(5, 96)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)
        self.table.itemSelectionChanged.connect(self._selection_changed)

        # Añadir un efecto (pedido del usuario: «por compases es muy complicado»): la posición se
        # escribe como en Rekordbox («93.2» = compás 93, tiempo 2) o en minutos («2:31.4»), se
        # toma de donde suena ahora o con un clic en la línea de tiempo (doble clic = añadir ya).
        from PySide6.QtWidgets import QFrame
        add_box = QFrame()
        add_box.setObjectName("deckPanel")
        ab = QVBoxLayout(add_box)
        ab.setContentsMargins(12, 8, 12, 8)
        row1 = QHBoxLayout()
        title = QLabel("＋  " + tr("Añadir un efecto"))
        tf = title.font()
        tf.setBold(True)
        title.setFont(tf)
        row1.addWidget(title)
        row1.addSpacing(12)
        row1.addWidget(QLabel(tr("Dónde:")))
        self.pos_edit = QLineEdit()
        self.pos_edit.setPlaceholderText(tr("93.2  o  2:31"))
        self.pos_edit.setToolTip(tr("Compás.tiempo como en Rekordbox («93.2» = compás 93, tiempo 2; «93» = "
                                    "inicio del compás) o minuto:segundo («2:31.4»)."))
        self.pos_edit.setMaximumWidth(110)
        self.pos_edit.textChanged.connect(self._position_changed)
        self.pos_edit.returnPressed.connect(self._add_event)
        row1.addWidget(self.pos_edit)
        for text, delta, tip in (("« " + tr("compás"), -4, tr("Un compás antes")),
                                 ("‹ " + tr("tiempo"), -1, tr("Un tiempo antes")),
                                 (tr("tiempo") + " ›", 1, tr("Un tiempo después")),
                                 (tr("compás") + " »", 4, tr("Un compás después"))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, d=delta: self._nudge(d))
            row1.addWidget(b)
        self.here_btn = QPushButton("📍 " + tr("Donde suena ahora"))
        self.here_btn.setToolTip(tr("La posición del tema que está sonando (redondeada al tiempo más cercano)."))
        self.here_btn.clicked.connect(self._use_playhead)
        row1.addWidget(self.here_btn)
        row1.addStretch(1)
        ab.addLayout(row1)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel(tr("Efecto:")))
        self.add_fx = QComboBox()
        fill_fx_combo(self.add_fx, self.effects, "flash", with_none=False)
        row2.addWidget(self.add_fx)
        self.add_btn = QPushButton("＋ " + tr("Añadir"))
        self.add_btn.setProperty("role", "primary")
        self.add_btn.clicked.connect(self._add_event)
        row2.addWidget(self.add_btn)
        self.pos_info = QLabel("")
        self.pos_info.setProperty("role", "dim")
        row2.addWidget(self.pos_info, 1)
        ab.addLayout(row2)
        lay.addWidget(add_box)

        bottom = QHBoxLayout()
        remove = QPushButton(tr("Quitar"))
        remove.setToolTip(tr("Quita los efectos elegidos en la tabla (también los hechos a mano)."))
        remove.clicked.connect(self._remove_selected)
        regen = QPushButton(tr("Regenerar desde el análisis"))
        regen.setToolTip(tr("Rehace lo generado. Los efectos hechos a mano ({mark}) se conservan.",
                            mark=MANUAL_MARK))
        regen.clicked.connect(self._regenerate)
        save = QPushButton(tr("Guardar"))
        save.setDefault(True)
        save.clicked.connect(self._save)
        bottom.addWidget(remove)
        hint = QLabel(MANUAL_MARK + " " + tr("= hecho a mano (no se borra al regenerar)"))
        hint.setProperty("role", "dim")
        bottom.addWidget(hint)
        bottom.addStretch(1)
        bottom.addWidget(regen)
        bottom.addWidget(save)
        lay.addLayout(bottom)
        self._position_changed("")

        if self.track_combo.count():
            self._load_selected()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_playhead)
        self._timer.start(100)

    # --- carga ----------------------------------------------------------
    def _load_selected(self) -> None:
        tid = self.track_combo.currentData()
        track = self.ctl.library.track(tid) if tid else None
        if track is None:
            return
        self.track = track
        self.analysis = self.mgr.analyze(track)
        self.show = self.mgr.load_or_generate(track)
        if self.show is None:
            self.info.setText(tr("Sin análisis de Rekordbox para este tema (¿está analizado?)."))
            self.table.setRowCount(0)
            self.timeline.set_data(None, [])
            return
        a = self.analysis
        if a is not None:
            roles = [sec.role for sec in a.sections]
            src = {"PWV7": "forma de onda de 3 bandas", "PWV5": "forma de onda (sin bandas)"}.get(
                a.source, "sin forma de onda")
            self.info.setText(f"{len(a.phrases)} frases · {len(a.sections)} secciones "
                              f"({roles.count('drop')} drops, {roles.count('buildup')} subidas, "
                              f"{roles.count('breakdown')} breakdowns, {len(getattr(a, 'hits', []) or [])} golpes) · {src} · "
                              f"archivo: {self.mgr.store.path(track.id)}")
        else:
            self.info.setText(tr("archivo: {path}", path=self.mgr.store.path(track.id)))
        self._fill()

    # --- línea de tiempo ------------------------------------------------
    def _refresh_timeline(self) -> None:
        events = self._collect() if self.table.rowCount() else (self.show.events if self.show else [])
        self.timeline.set_data(self.analysis, events)

    def _timeline_clicked(self, beat: int) -> None:
        for row in range(self.table.rowCount()):
            if int(self.table.item(row, 0).data(Qt.UserRole)) == beat:
                self.table.selectRow(row)
                self.table.scrollToItem(self.table.item(row, 0))
                return
        # Sin evento ahí: se prepara la posición para «Añadir».
        if self.analysis is not None:
            self._set_position(beat)
            self.timeline.set_selected(None)

    def _timeline_double_clicked(self, beat: int) -> None:
        self._set_position(beat)
        self._add_event()

    # --- posición para añadir -------------------------------------------
    def _set_position(self, beat: int) -> None:
        if self.analysis is not None:
            self.pos_edit.setText(self.analysis.bar_beat(beat))

    def _target_beat(self) -> int | None:
        return self.analysis.parse_position(self.pos_edit.text()) if self.analysis is not None else None

    def _position_changed(self, _text: str) -> None:
        beat = self._target_beat()
        self.add_btn.setEnabled(beat is not None)
        if beat is None:
            self.pos_info.setText(tr("Escribe dónde («93.2» o «2:31»), pulsa 📍 o haz clic en la línea de tiempo.")
                                  if not self.pos_edit.text().strip() else tr("Esa posición no existe en el tema."))
            self.timeline.set_selected(None)
            return
        a = self.analysis
        bar, _, tiempo = a.bar_beat(beat).partition(".")
        t = a.beat_time(beat) or 0.0
        sec = next((x for x in getattr(a, "sections", []) or [] if x.start <= beat < x.end), None)
        where = f" · {sec.name_es}" if sec is not None else ""
        taken = self.show is not None and any(e.beat == beat for e in self._collect())
        self.pos_info.setText(tr("Compás {bar}, tiempo {beat} · {mm}:{ss}", bar=bar, beat=tiempo,
                                 mm=int(t // 60), ss=f"{t % 60:04.1f}") + where
                              + ("  ·  " + tr("ya hay un efecto ahí: se sustituye") if taken else ""))
        self.timeline.set_selected(beat)

    def _nudge(self, delta: int) -> None:
        if self.analysis is None:
            return
        beat = self._target_beat() or self._playhead_beat() or 1
        n = len(self.analysis.grid.times)
        self._set_position(min(max(1, beat + delta), max(n, 1)))

    def _playhead_beat(self) -> int | None:
        ph = self.timeline.playhead_beat
        return int(round(ph)) if ph is not None else None

    def _use_playhead(self) -> None:
        beat = self._playhead_beat()
        if beat is None:
            self.pos_info.setText(tr("Este tema no está sonando ahora."))
            return
        self._set_position(beat)

    def _selection_changed(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        beat = int(self.table.item(rows[0], 0).data(Qt.UserRole)) if rows else None
        self.timeline.set_selected(beat)

    def _update_playhead(self) -> None:
        if self.track is None or self.analysis is None or self.position_provider is None:
            self.here_btn.setEnabled(False)
            return
        pos = (self.position_provider() or {}).get(self.track.id)
        self.here_btn.setEnabled(pos is not None)
        if pos is None:
            self.timeline.set_playhead(None)
            return
        nb = self.analysis.grid.nearest_beat(pos)
        if nb is None:
            return
        j, off = nb
        times = self.analysis.grid.times
        period = (times[j + 1] - times[j]) if j + 1 < len(times) else (times[j] - times[j - 1] if j else 0.5)
        self.timeline.set_playhead(j + 1 + (off / period if period else 0))

    def _fill(self) -> None:
        assert self.show is not None
        events = self.show.sorted_events()
        self.table.setRowCount(len(events))
        for row, ev in enumerate(events):
            bar, when = "?", "—"
            if self.analysis is not None:
                bar = self.analysis.bar_beat(ev.beat)
                t = self.analysis.beat_time(ev.beat)
                if t is not None:
                    when = f"{int(t // 60)}:{t % 60:04.1f}"
            manual = ev.source == "manual"
            for col, text in ((0, f"{bar} {MANUAL_MARK}" if manual else bar), (1, when), (2, ev.label)):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, ev.beat)
                if col != 2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if manual:
                    item.setToolTip(MANUAL_MARK + " " + tr("Hecho a mano: no se borra al regenerar"))
                self.table.setItem(row, col, item)
            # Para saber si se cambia a mano un evento generado (pasa a ser «a mano»).
            self.table.item(row, 0).setData(Qt.UserRole + 1, ev.source)
            self.table.item(row, 0).setData(Qt.UserRole + 2, _signature(ev.label, ev.fx, ev.params))
            combo = QComboBox()
            fill_fx_combo(combo, self.effects, ev.fx)
            params = QLineEdit(format_params(ev.params))
            params.setPlaceholderText("color=rojo dur_ms=200")
            combo.currentIndexChanged.connect(lambda _i, c=combo, p=params: self._fx_changed(c.currentData(), p))
            self.table.setCellWidget(row, 3, combo)
            self.table.setCellWidget(row, 4, params)
            test = QPushButton(tr("Probar"))
            test.clicked.connect(lambda _=False, r=row: self._test_row(r))
            self.table.setCellWidget(row, 5, test)
            combo.currentIndexChanged.connect(lambda _i: self._refresh_timeline())
        self._refresh_timeline()

    def _fx_changed(self, name: str | None, params: QLineEdit) -> None:
        if name:
            params.setText(format_params(self.effects.get(name, {})))
        else:
            params.setText("")

    # --- edición --------------------------------------------------------
    def _collect(self) -> list[LightEvent]:
        out = []
        for row in range(self.table.rowCount()):
            beat = int(self.table.item(row, 0).data(Qt.UserRole))
            label = self.table.item(row, 2).text()
            fx = self.table.cellWidget(row, 3).currentData()
            text = self.table.cellWidget(row, 4).text()
            params = parse_params(text)
            source = self.table.item(row, 0).data(Qt.UserRole + 1) or "manual"
            original = self.table.item(row, 0).data(Qt.UserRole + 2)
            # Un evento generado que se cambia a mano pasa a ser «a mano»: regenerar no lo pisa.
            if source != "manual" and original is not None and original != _signature(label, fx, params):
                source = "manual"
            out.append(LightEvent(beat, label, source, fx or None, params))
        return out

    def _add_event(self) -> None:
        if self.show is None or self.analysis is None:
            return
        beat = self._target_beat()
        if beat is None:
            self._position_changed(self.pos_edit.text())
            return
        fx = self.add_fx.currentData() or "flash"
        label = tr("a mano")
        sec = next((x for x in getattr(self.analysis, "sections", []) or [] if x.start <= beat < x.end), None)
        if sec is not None:
            label = f"{sec.name_es} · {tr('a mano')}"
        events = [e for e in self._collect() if e.beat != beat]        # en el mismo sitio: se sustituye
        self.show.events = events + [LightEvent(beat, label, "manual", fx, dict(self.effects.get(fx, {})))]
        self._fill()
        for row in range(self.table.rowCount()):                        # dejarlo elegido para retocarlo
            if int(self.table.item(row, 0).data(Qt.UserRole)) == beat:
                self.table.selectRow(row)
                self.table.scrollToItem(self.table.item(row, 0))
                break
        self.info.setText(tr("Añadido {fx} en el compás {pos}. Pulsa «Guardar» para conservarlo.",
                             fx=fx_label(fx), pos=self.analysis.bar_beat(beat)))

    def _remove_selected(self) -> None:
        if self.show is None:
            return
        rows = {i.row() for i in self.table.selectedIndexes()}
        events = self._collect()
        self.show.events = [e for i, e in enumerate(sorted(events, key=lambda e: e.beat)) if i not in rows]
        self._fill()

    def _regenerate(self) -> None:
        if self.track is None:
            return
        current = LightShow(self.track.id, events=self._collect()) if self.show is not None else None
        n_manual = len(current.manual_events) if current is not None else 0
        if QMessageBox.question(self, tr("Luces"), tr(
                "Se rehace lo generado desde el análisis. Los {n} efectos hechos a mano ({mark}) se "
                "conservan. ¿Regenerar?", n=n_manual, mark=MANUAL_MARK)) != QMessageBox.Yes:
            return
        show = self.mgr.regenerate(self.track, self.analysis, old=current)
        if show is not None:
            self.show = show
            self._fill()

    def _test_row(self, row: int) -> None:
        fx = self.table.cellWidget(row, 3).currentData()
        if not fx:
            return
        bpm = None
        if self.position_provider is not None and self.track is not None:
            bpm = self.track.bpm
        cmd = LightCommand(fx, resolve_live(parse_params(self.table.cellWidget(row, 4).text()), bpm or 128.0))
        ok = self.mgr.sender.send(cmd)
        self.info.setText((tr("Enviado: ") if ok else tr("NO enviado (¿conectado a la Wi-Fi del ESP32?): "))
                          + cmd.to_json().decode())

    def _save(self) -> None:
        if self.show is None:
            return
        self.show.events = self._collect()
        path = self.mgr.save(self.show)
        self.info.setText(tr("Guardado en {path}", path=path))


class LatencyDialog(QDialog):
    """Calibración de la latencia de las luces a oído/vista: metrónomo + ajuste en vivo."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QCheckBox
        self.ctl = controller
        self.engine = controller.lights.engine
        self.cfg = controller.cfg
        self.setWindowTitle(tr("Calibrar latencia de las luces"))
        lay = QVBoxLayout(self)
        help_ = QLabel(tr(
            "1. Pon un tema con bombo claro a sonar (fader arriba) y marca «Metrónomo».\n"
            "2. Las luces darán un destello en cada beat. Mira las luces reales (ESP32) mientras escuchas.\n"
            "3. Si el destello llega DESPUÉS del bombo, sube la latencia; si llega ANTES, bájala.\n"
            "4. Guarda cuando coincidan."))
        help_.setWordWrap(True)
        lay.addWidget(help_)
        self.metro = QCheckBox(tr("Metrónomo (destello en cada beat; silencia los efectos del tema)"))
        self.metro.setChecked(self.engine.metronome)
        self.metro.toggled.connect(self._toggle)
        lay.addWidget(self.metro)
        row = QHBoxLayout()
        self.spin = QSpinBox()
        self.spin.setRange(-500, 1000)
        self.spin.setSingleStep(5)
        self.spin.setSuffix(" ms")
        self.spin.setValue(int(self.cfg.lights.latency_compensation_ms))
        self.spin.valueChanged.connect(self._changed)
        for delta in (-20, -5):
            b = QPushButton(f"{delta}")
            b.clicked.connect(lambda _=False, d=delta: self.spin.setValue(self.spin.value() + d))
            row.addWidget(b)
        row.addWidget(QLabel(tr("Adelanto:")))
        row.addWidget(self.spin)
        for delta in (5, 20):
            b = QPushButton(f"+{delta}")
            b.clicked.connect(lambda _=False, d=delta: self.spin.setValue(self.spin.value() + d))
            row.addWidget(b)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setProperty("role", "dim")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        buttons = QHBoxLayout()
        save = QPushButton(tr("Guardar en config.json"))
        save.clicked.connect(self._save)
        close = QPushButton(tr("Cerrar"))
        close.clicked.connect(self.accept)
        buttons.addStretch(1)
        buttons.addWidget(save)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self._timer = QTimer(self)
        self._timer.timeout.connect(lambda: self.status.setText(self.engine.status))
        self._timer.start(200)

    def _toggle(self, on: bool) -> None:
        self.engine.metronome = on
        if on:
            self.ctl.set_lights_enabled(True)

    def _changed(self, value: int) -> None:
        self.cfg.lights.latency_compensation_ms = int(value)   # se aplica en vivo

    def _save(self) -> None:
        from rkbx_practice.config import DEFAULT_CONFIG_PATH, save_value
        path = self.cfg.source_path or DEFAULT_CONFIG_PATH
        save_value(path, ["lights", "latency_compensation_ms"], int(self.spin.value()))
        self.status.setText(tr("Guardado: {ms} ms en {path}", ms=self.spin.value(), path=path))

    def done(self, r: int) -> None:  # noqa: D401  (al cerrar, apagar el metrónomo)
        self.engine.metronome = False
        super().done(r)
