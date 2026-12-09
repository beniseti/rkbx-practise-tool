"""Ventana principal (PySide6): flotante, siempre visible, redimensionable y compactable.

Pedido del usuario: menú arriba al estilo Windows, multidioma (español/inglés) y separado por
módulos:

- **Práctica**: sesión (probar las canciones: lista, sugerencias, tachado) y grabación.
- Módulos de los **complementos** instalados (p. ej. Luces, que se instala aparte): cada uno
  añade su pestaña y su menú (ver ``rkbx_practice/addons.py``). Un módulo se puede abrir solo
  (`ui.module: "lights"` o `ui --module lights`).
"""

from __future__ import annotations

import copy
import logging
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QBrush, QColor, QFont, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                               QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QTabWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import neon, theme
from .i18n import LANGUAGES, language, set_language, tr
from ..branding import APP_NAME, APP_VERSION
from ..app import PracticeController
from ..config import STRICTNESS_LEVELS, AppConfig
from ..events import BassSwap, CutBurst, TrackLoaded, TransitionEvent
from ..library.memory_library import InMemoryLibrary
from ..library.models import NodeKind
from ..state import ConnectionMode, ConnectionStatus, LiveSnapshot

log = logging.getLogger(__name__)

STRICTNESS_LABELS = {"strict": "Estricto", "moderate": "Moderado", "relaxed": "Relajado"}
MODE_COLORS = {ConnectionMode.FULL: "#4caf50", ConnectionMode.LIMITED: "#ff9800",
               ConnectionMode.DISCONNECTED: "#e53935"}
NEON_MODE_COLORS = {ConnectionMode.FULL: "#3DFFA2", ConnectionMode.LIMITED: "#FFC83D",
                    ConnectionMode.DISCONNECTED: "#FF4D6D"}
BASE_MODULES = ("all", "practice")


def available_modules() -> tuple[str, ...]:
    from .. import addons
    return BASE_MODULES + tuple(a.ID for a in addons.loaded() if hasattr(a, "install_ui"))


class LiveBridge(QObject):
    """Pasa los avisos del hilo de sondeo al hilo de la interfaz (señales en cola)."""

    status_changed = Signal(object)
    snapshot = Signal(object)
    events = Signal(object)

    def on_status(self, status: ConnectionStatus) -> None:
        self.status_changed.emit(status)

    def on_snapshot(self, snap: LiveSnapshot) -> None:
        self.snapshot.emit(snap)

    def on_events(self, events) -> None:
        self.events.emit(list(events))


def _field_grid(parent_layout: QGridLayout, row0: int, names: list[str]) -> dict[str, QLabel]:
    """Filas «Nombre: valor» alineadas. Devuelve las etiquetas de valor (por nombre en español)."""
    values = {}
    for i, name in enumerate(names):
        if theme.is_neon():
            k = neon.kicker(tr(name))
            k.setContentsMargins(0, 3, 8, 0)
        else:
            k = QLabel(tr(name))
            k.setProperty("role", "dim")
        v = QLabel("—")
        v.setTextInteractionFlags(Qt.TextSelectableByMouse)
        parent_layout.addWidget(k, row0 + i, 0, alignment=Qt.AlignTop)
        parent_layout.addWidget(v, row0 + i, 1)
        values[name] = v
    parent_layout.setColumnStretch(1, 1)
    return values


class SuggestionPanel(QFrame):
    """Siguiente sugerencia con campos estructurados: Tema, BPM, Clave."""

    def __init__(self):
        super().__init__()
        self.setObjectName("suggestionPanel")
        lay = QGridLayout(self)
        if theme.is_neon():
            lay.setContentsMargins(18, 14, 18, 14)
            lay.setVerticalSpacing(6)
        else:
            lay.setContentsMargins(10, 6, 10, 6)
        self.header = QLabel(tr("Genera una sesión para empezar"))
        self.header.setObjectName("sugHeader")
        if theme.is_neon():
            f = QFont(theme.title_family())
            f.setPointSizeF(11.5)
            f.setWeight(QFont.DemiBold)
        else:
            f = QFont()
            f.setPointSize(f.pointSize() + 2)
            f.setBold(True)
        self.header.setFont(f)
        lay.addWidget(self.header, 0, 0, 1, 2)
        self.fields = _field_grid(lay, 1, ["Tema", "BPM", "Clave"])
        big = QFont()
        big.setPointSize(big.pointSize() + 2)
        big.setBold(True)
        for v in self.fields.values():
            v.setFont(big)
            v.setWordWrap(True)
        if theme.is_neon():
            mono = QFont(theme.mono_family())
            mono.setPointSizeF(12)
            mono.setBold(True)
            self.fields["BPM"].setFont(mono)
            self.fields["BPM"].setStyleSheet(f"color: {theme.CYAN};")
            self.fields["Clave"].setFont(mono)
        self.set_color("next")

    def set_color(self, color: str) -> None:
        """`color` es una clave de theme.ROW_STYLES o un color de fondo."""
        bg, fg = theme.ROW_STYLES.get(color, (color, "#ffffff"))
        if theme.is_neon():
            # Neón: contorno del color del estado y un velo de ese color, como `.plan.current` de la web.
            self.setStyleSheet(f"#suggestionPanel {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
                               f" stop:0 {bg}, stop:0.55 {theme.PANEL}); border: 1px solid {fg};"
                               f" border-radius: 20px; }}"
                               f" QLabel {{ color: {theme.TEXT}; }}"
                               f" QLabel#sugHeader {{ color: {fg}; }}")
            return
        self.setStyleSheet(f"#suggestionPanel {{ background: {theme.PANEL}; border: 1px solid {theme.BORDER};"
                           f" border-left: 6px solid {fg}; border-radius: 3px; }}"
                           f" QLabel {{ color: {theme.TEXT}; }}"
                           f" QLabel#sugHeader {{ color: {fg}; }}")

    def show_message(self, text: str) -> None:
        self.header.setText(text)
        for v in self.fields.values():
            v.setText("—")

    def show_track(self, header: str, title: str, bpm: str, key: str) -> None:
        self.header.setText(header)
        self.fields["Tema"].setText(title)
        self.fields["BPM"].setText(bpm)
        self.fields["Clave"].setText(key)


class DeckWidget(QFrame):
    def __init__(self, deck: int):
        super().__init__()
        self.deck = deck
        self.setObjectName("deckPanel")
        lay = QGridLayout(self)
        if theme.is_neon():
            lay.setContentsMargins(16, 12, 16, 14)
            lay.setVerticalSpacing(6)
        else:
            lay.setContentsMargins(8, 6, 8, 6)
        head = QHBoxLayout()
        num = QLabel((tr("DECK {n}", n=deck)) if theme.is_neon() else str(deck))
        num.setProperty("role", "deckNum")
        self.master = QLabel("MASTER")
        self.master.setProperty("role", "master")
        self.master.setVisible(False)
        self.bpm = QLabel("—")
        self.bpm.setProperty("role", "bpm")
        head.addWidget(num, 0, Qt.AlignVCenter)
        head.addWidget(self.master, 0, Qt.AlignVCenter)
        head.addStretch(1)
        head.addWidget(self.bpm, 0, Qt.AlignVCenter)
        lay.addLayout(head, 0, 0, 1, 2)
        self.fields = _field_grid(lay, 1, ["Tema", "Clave"])
        self.fields["Tema"].setWordWrap(True)
        self.fields["Tema"].setMinimumWidth(120)
        self.fader = QProgressBar()
        self.fader.setRange(0, 100)
        self.fader.setTextVisible(False)
        self.fader.setFixedHeight(8 if theme.is_neon() else 6)
        self.fader.setToolTip(tr("Fader de canal"))
        lay.addWidget(self.fader, 3, 0, 1, 2)

    def update_state(self, title: str, bpm: float | None, key: str, fader: float | None,
                     master: bool | None):
        self.fields["Tema"].setText(title)
        self.bpm.setText(f"{bpm:.2f}" if bpm else "—")
        self.fields["Clave"].setText(key)
        color = theme.camelot_color(key)
        self.fields["Clave"].setStyleSheet(f"color: {color}; font-weight: bold;" if color else "")
        self.fader.setValue(int(round((fader or 0.0) * 100)))
        self.master.setVisible(bool(master))


class HistoryDialog(QDialog):
    """Sesiones grabadas: lista a la izquierda, resumen a la derecha."""

    def __init__(self, cfg: AppConfig, parent=None, open_review=None):
        super().__init__(parent)
        self._open_review = open_review
        from ..history import list_sessions, load_session, summarize
        self._load, self._summarize = load_session, summarize
        self.setWindowTitle(tr("Histórico de sesiones"))
        self.resize(900, 580)
        lay = QVBoxLayout(self)
        if theme.is_neon():
            lay.setContentsMargins(20, 18, 20, 16)
            lay.setSpacing(12)
            lay.addWidget(neon.kicker(tr("Tus grabaciones"), "kickerCyan"))
            lay.addWidget(neon.title(tr("Histórico de sesiones"), 15))
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(12)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)   # borrar varias (Ctrl/Mayús)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        mono = QFont(theme.mono_family() if theme.is_neon() else "Consolas")
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSizeF(9)
        self.text.setFont(mono)
        split.addWidget(self.list)
        split.addWidget(self.text)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        split.setSizes([320, 540])
        lay.addWidget(split, 1)
        listen = QPushButton(tr("🎧 Escuchar en el navegador"))
        listen.setProperty("role", "primary")
        neon.glow(listen)
        listen.setToolTip(tr("Abre la página de revisión: forma de onda de la sesión con transiciones, "
                             "fader cuts y bass swaps; clic para escuchar desde ese punto"))
        listen.clicked.connect(self._listen)
        row = QHBoxLayout()
        row.addWidget(listen)
        self.cfg = cfg
        self.upload_btn = QPushButton(tr("☁ Subir a la nube"))
        self.upload_btn.setToolTip(tr("Sube la sesión elegida (audio sin pérdida y marcas) a tu cuenta para "
                                      "revisarla en cualquier navegador o compartirla de forma privada"))
        self.upload_btn.clicked.connect(self._upload)
        row.addWidget(self.upload_btn)
        self.tracklist_btn = QPushButton(tr("📋 Copiar tracklist"))
        self.tracklist_btn.setToolTip(tr("Copia la lista de temas con sus tiempos, lista para pegar en "
                                         "Mixcloud o SoundCloud junto con el archivo de audio"))
        self.tracklist_btn.clicked.connect(self._copy_tracklist)
        row.addWidget(self.tracklist_btn)
        self.delete_btn = QPushButton(tr("🗑 Borrar"))
        self.delete_btn.setToolTip(tr("Borra de este PC las sesiones elegidas (datos y audio). "
                                      "Ctrl o Mayús + clic para elegir varias"))
        self.delete_btn.clicked.connect(self._delete)
        row.addWidget(self.delete_btn)
        row.addStretch(1)
        close = QPushButton(tr("Cerrar"))
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
        self.cloud_label = QLabel("")
        self.cloud_label.setWordWrap(True)
        self.cloud_label.setOpenExternalLinks(True)
        self.cloud_bar = QProgressBar()
        self.cloud_bar.setRange(0, 1000)
        self.cloud_bar.setFixedHeight(8)
        self.cloud_bar.hide()
        lay.addWidget(self.cloud_bar)
        lay.addWidget(self.cloud_label)
        from .cloud_dialog import CloudUploader
        self.uploader = CloudUploader(cfg, self)
        self.uploader.progress.connect(self._up_progress)
        self.uploader.done.connect(self._up_done)
        self.uploader.failed.connect(self._up_failed)
        from ..cloud.client import credentials_for
        uploaded = credentials_for(cfg).uploaded
        for path in list_sessions(cfg.resolve_path(cfg.history.dir)):
            try:
                data = load_session(path)
                label = (f"{data.get('started_at', '')[:16].replace('T', ' ')}  ·  "
                         f"{data.get('source') or '—'}  ·  {len(data.get('transitions', []))} trans.")
            except Exception:  # noqa: BLE001
                label = tr("{path} (ilegible)", path=path.name)
            if path.stem in uploaded:
                label = "☁ " + label
            item = QListWidgetItem(label)
            item.setToolTip(label)
            item.setData(Qt.UserRole, str(path))
            self.list.addItem(item)
        self.list.currentItemChanged.connect(self._select)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.text.setPlainText(tr("Todavía no hay sesiones grabadas.\n\n"
                                      "Pulsa «Iniciar grabación» para grabar una."))
            listen.setEnabled(False)           # sin sesiones no hay nada que escuchar ni subir
            self.upload_btn.setEnabled(False)

    def _copy_tracklist(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        from ..history.recorder import build_tracklist, tracklist_text
        try:
            data = self._load(item.data(Qt.UserRole))
        except Exception:  # noqa: BLE001
            return
        text = tracklist_text(data.get("tracklist") or build_tracklist(data))
        if not text:
            self.cloud_label.setText(tr("Esta sesión no tiene temas identificados."))
            return
        QApplication.clipboard().setText(text)
        self.cloud_label.setText(tr("Tracklist copiada. El audio está en {path}",
                                    path=str(Path(item.data(Qt.UserRole)).parent)))

    def _delete(self) -> None:
        items = self.list.selectedItems()
        if not items:
            return
        if len(items) == 1:
            msg = tr("¿Borrar esta sesión y su audio de este PC? No se puede deshacer.\n\n{name}",
                     name=items[0].text())
        else:
            msg = tr("¿Borrar {n} sesiones y su audio de este PC? No se puede deshacer.", n=len(items))
        if QMessageBox.question(self, tr("Borrar sesión"), msg) != QMessageBox.Yes:
            return
        from ..history.recorder import delete_session
        for item in items:
            delete_session(item.data(Qt.UserRole))
            self.list.takeItem(self.list.row(item))
        if not self.list.count():
            self.text.setPlainText(tr("Todavía no hay sesiones grabadas.\n\n"
                                      "Pulsa «Iniciar grabación» para grabar una."))

    def _listen(self) -> None:
        import webbrowser
        if self._open_review is None:
            return
        try:
            url = self._open_review()
        except OSError as exc:
            QMessageBox.warning(self, tr("Revisión"), tr("No se pudo abrir la página de revisión: {error}",
                                                         error=exc))
            return
        item = self.list.currentItem()
        if item is not None:
            from pathlib import Path as _P
            url += f"?s={_P(item.data(Qt.UserRole)).stem}"
        webbrowser.open(url)

    def _upload(self) -> None:
        from .cloud_dialog import CloudDialog, logged_in
        item = self.list.currentItem()
        if item is None or self.uploader.busy:
            return
        if not logged_in(self.cfg):
            CloudDialog(self.cfg, self).exec()
            if not logged_in(self.cfg):
                return
        self._uploading = item
        self.upload_btn.setEnabled(False)
        self.cloud_bar.setValue(0)
        self.cloud_bar.show()
        self.cloud_label.setText(tr("Preparando…"))
        self.uploader.start(item.data(Qt.UserRole))

    def _up_progress(self, text: str, frac: float) -> None:
        self.cloud_bar.setValue(int(frac * 1000))
        self.cloud_label.setText(text)

    def _up_done(self, out: dict) -> None:
        self.upload_btn.setEnabled(True)
        self.cloud_bar.hide()
        url = out.get("review_url", "")
        msg = tr("Ya estaba en la nube.") if out.get("already") else tr("Subida.")
        self.cloud_label.setText(f'{msg} <a href="{url}">{tr("Revisar en la web")}</a>')
        item = getattr(self, "_uploading", None)
        if item is not None and not item.text().startswith("☁"):
            item.setText("☁ " + item.text())

    def _up_failed(self, msg: str) -> None:
        self.upload_btn.setEnabled(True)
        self.cloud_bar.hide()
        self.cloud_label.setText(tr("No se pudo subir: {error}", error=msg))

    def _select(self, item, _prev=None) -> None:
        if item is None:
            return
        try:
            self.text.setPlainText(self._summarize(self._load(item.data(Qt.UserRole))))
        except Exception as exc:  # noqa: BLE001
            self.text.setPlainText(tr("No se pudo leer la sesión: {error}", error=exc))


# ---------------------------------------------------------------------------
# Módulo Práctica: probar las canciones (sesión) y grabación
# ---------------------------------------------------------------------------
class PracticePage(QWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        cfg, library = win.cfg, win.library
        self.ctl, self.cfg, self.library = win.ctl, cfg, library
        self._record_started: float | None = None
        self._auto_stop_msg: str | None = None
        root = QVBoxLayout(self)
        neon_on = theme.is_neon()
        root.setContentsMargins(2, 4, 2, 4) if neon_on else root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(12 if neon_on else 6)

        # --- selector de carpeta/playlist, ajustes y grabación ----------
        if neon_on:                       # tarjeta como `.card` de la web
            self.settings_box = QFrame()
            self.settings_box.setObjectName("card")
            outer = QVBoxLayout(self.settings_box)
            outer.setContentsMargins(16, 14, 16, 16)
            outer.setSpacing(10)
            outer.addWidget(neon.kicker(tr("Sesión de práctica"), "kickerCyan"))
            grid_host = QWidget()
            outer.addWidget(grid_host)
            sl = QGridLayout(grid_host)
            sl.setHorizontalSpacing(8)
            sl.setVerticalSpacing(8)
        else:
            self.settings_box = QWidget()
            sl = QGridLayout(self.settings_box)
        sl.setContentsMargins(0, 0, 0, 0)
        self.source_combo = QComboBox()
        for r in library.tree():
            for depth, node in r.walk():
                prefix = "    " * depth + ("📁 " if node.kind == NodeKind.FOLDER else "")
                self.source_combo.addItem(prefix + node.name, node.id)
        self.generate_button = QPushButton(tr("Generar sesión"))
        self.generate_button.setProperty("role", "primary")
        self.generate_button.clicked.connect(self.generate)
        neon.glow(self.generate_button)
        self.tolerance = QDoubleSpinBox()
        self.tolerance.setRange(0.5, 20.0)
        self.tolerance.setSingleStep(0.5)
        self.tolerance.setSuffix(tr(" % BPM"))
        self.tolerance.setValue(cfg.session.bpm_tolerance_pct)
        self.camelot_check = QCheckBox(tr("Camelot"))
        self.camelot_check.setChecked(cfg.session.camelot_enabled)
        self.strictness = QComboBox()
        for s in STRICTNESS_LEVELS:
            self.strictness.addItem(tr(STRICTNESS_LABELS[s]), s)
        self.strictness.setCurrentIndex(STRICTNESS_LEVELS.index(cfg.session.camelot_strictness))
        self.camelot_check.toggled.connect(self.strictness.setEnabled)
        self.strictness.setEnabled(cfg.session.camelot_enabled)
        sl.addWidget(self.source_combo, 0, 0, 1, 3)
        sl.addWidget(self.generate_button, 0, 3)
        sl.addWidget(self.tolerance, 1, 0)
        sl.addWidget(self.camelot_check, 1, 1)
        sl.addWidget(self.strictness, 1, 2)
        root.addWidget(self.settings_box)

        rec_row = QHBoxLayout()
        self.rec_button = QPushButton(tr("● Iniciar grabación"))
        self.rec_button.setCheckable(True)
        if neon_on:
            self.rec_button.setProperty("role", "rec")
            self.rec_button.setStyleSheet("min-height: 24px; border-radius: 20px;")
        self.rec_button.clicked.connect(win.set_recording)
        rec_row.addWidget(self.rec_button, 1)
        # Tras generar se ocultan los ajustes (pedido del usuario); este botón los vuelve a mostrar.
        self.show_settings_button = QPushButton(tr("⚙ Cambiar sesión"))
        self.show_settings_button.clicked.connect(lambda: self._set_settings_visible(True))
        self.show_settings_button.setVisible(False)
        rec_row.addWidget(self.show_settings_button)
        root.addLayout(rec_row)

        # --- sugerencia y lista ------------------------------------------
        self.suggestion = SuggestionPanel()
        root.addWidget(self.suggestion)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["#", tr("Tema"), tr("BPM"), tr("Camelot")])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.cellClicked.connect(self._row_clicked)
        self.table.setToolTip(tr("Verde: cargado (clic para destachar) · Amarillo: siguiente · "
                                 "Naranja: comodín · Rojo: te lo saltaste"))
        if neon_on:
            self.table.verticalHeader().setDefaultSectionSize(28)
            self.list_box = QFrame()
            self.list_box.setObjectName("card")
            ll = QVBoxLayout(self.list_box)
            ll.setContentsMargins(10, 12, 10, 8)
            ll.setSpacing(6)
            head = QHBoxLayout()
            head.setContentsMargins(6, 0, 6, 0)
            head.addWidget(neon.kicker(tr("Lista de la sesión")))
            head.addStretch(1)
            for state, label in (("loaded", "cargado"), ("next", "siguiente"), ("wildcard", "comodín"),
                                 ("skipped", "saltado")):
                dot = QLabel("● " + tr(label))
                dot.setStyleSheet(f"color: {theme.ROW_STYLES[state][1]}; font-size: 8pt;")
                head.addWidget(dot)
            ll.addLayout(head)
            ll.addWidget(self.table)
            root.addWidget(self.list_box, 1)
        else:
            self.list_box = self.table
            root.addWidget(self.table, 1)
        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        if neon_on:
            self.info_label.setProperty("role", "warn")
        else:
            self.info_label.setStyleSheet("color: #ff9800;")
        root.addWidget(self.info_label)

        # --- decks -------------------------------------------------------
        decks_box = QWidget()
        dl = QGridLayout(decks_box)
        dl.setContentsMargins(0, 0, 0, 0)
        if neon_on:
            dl.setSpacing(10)
        self.deck_widgets = {}
        for n in range(1, cfg.rekordbox.decks + 1):
            w = DeckWidget(n)
            self.deck_widgets[n] = w
            dl.addWidget(w, (n - 1) // 2, (n - 1) % 2)
        root.addWidget(decks_box)

    def status(self, msg: str, ms: int = 4000) -> None:
        self.win.statusBar().showMessage(msg, ms)

    # --- sesión ----------------------------------------------------------
    def _current_settings(self):
        s = copy.deepcopy(self.cfg.session)
        s.bpm_tolerance_pct = float(self.tolerance.value())
        s.camelot_enabled = self.camelot_check.isChecked()
        s.camelot_strictness = self.strictness.currentData()
        return s

    def generate(self) -> None:
        node_id = self.source_combo.currentData()
        if node_id is None:
            return
        if self.ctl.session is not None and self.ctl.session.struck:
            ans = QMessageBox.question(self, tr("Nueva sesión"),
                                       tr("Se perderá el tachado de la sesión actual. ¿Continuar?"))
            if ans != QMessageBox.Yes:
                return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            loaded, loaded_deck = self.win.currently_loaded()
            session = self.ctl.generate(node_id, self._current_settings(),
                                        loaded=loaded, loaded_deck=loaded_deck)
        finally:
            QApplication.restoreOverrideCursor()
        if session.excluded:
            names = ", ".join(t.display for t, _ in session.excluded[:5])
            more = "…" if len(session.excluded) > 5 else ""
            self.info_label.setText(tr("{n} tema(s) sin analizar (sin BPM o tonalidad) excluidos: {names}",
                                       n=len(session.excluded), names=names + more))
        else:
            self.info_label.setText("")
        self.win.statusBar().clearMessage()   # el aviso anterior («… no está en la sesión») ya no vale
        self.refresh_session()
        # Pedido del usuario: con la sesión generada, ocultar los ajustes y empezar a grabar.
        self._set_settings_visible(False)
        if not self.ctl.recorder.recording:
            self.win.set_recording(True)

    def _set_settings_visible(self, visible: bool) -> None:
        self.settings_box.setVisible(visible)
        self.show_settings_button.setVisible(not visible)

    def refresh_session(self) -> None:
        s = self.ctl.session
        if s is None:
            self.table.setRowCount(0)
            return
        sug = s.suggestion
        entries = s.entries()
        ids = [t.id for t, _ in entries]
        current_ids = [self.table.item(r, 1).data(Qt.UserRole) if self.table.item(r, 1) else None
                       for r in range(self.table.rowCount())]
        rebuild = ids != current_ids      # solo al generar una sesión nueva
        if rebuild:
            self.table.setRowCount(0)
            self.table.setRowCount(len(entries))
        for row, (track, struck) in enumerate(entries):
            cells = [str(row + 1), track.display, f"{track.bpm:.1f}" if track.bpm else "—", track.camelot_str]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text) if rebuild else self.table.item(row, col)
                item.setData(Qt.UserRole, track.id)
                font = item.font()
                font.setStrikeOut(False)
                item.setFont(font)
                item.setBackground(QBrush())
                item.setForeground(QBrush())
                # Verde = ya cargado (tachado) · amarillo = siguiente sugerencia (naranja si es
                # comodín) · rojo = sugerencia que te saltaste (sigue disponible).
                state = None
                if struck:
                    font = item.font()
                    font.setStrikeOut(True)
                    item.setFont(font)
                    state = "loaded"
                elif sug is not None and track.id == sug.track.id:
                    state = "wildcard" if sug.is_wildcard else "next"
                elif s.is_skipped(track.id):
                    state = "skipped"
                if state:
                    bg, fg = theme.ROW_STYLES[state]
                    item.setBackground(QBrush(QColor(bg)))
                    item.setForeground(QBrush(QColor(fg)))
                elif col == 3 and theme.camelot_color(text):
                    item.setForeground(QBrush(QColor(theme.camelot_color(text))))
                if col in (0, 2, 3):
                    item.setTextAlignment(Qt.AlignCenter)
                if rebuild:
                    self.table.setItem(row, col, item)
        if sug is not None and rebuild:
            row = next((i for i, (t, _) in enumerate(entries) if t.id == sug.track.id), None)
            if row is not None:
                self.table.scrollToItem(self.table.item(row, 1), QAbstractItemView.EnsureVisible)
        self._refresh_suggestion()

    def _refresh_suggestion(self) -> None:
        s = self.ctl.session
        if s is None:
            self.suggestion.set_color("next")
            self.suggestion.show_message(tr("Genera una sesión para empezar"))
            return
        sug = s.suggestion
        if sug is None:
            self.suggestion.set_color("loaded")
            self.suggestion.show_message(tr("¡Sesión completada!"))
            return
        t = sug.track
        header = tr("🃏 COMODÍN (fuera de orden, compatible)") if sug.is_wildcard else tr("Siguiente")
        key = t.camelot_str
        if sug.from_anchor is not None and sug.from_anchor.key is not None:
            key += f"  ({sug.from_anchor.key.label_es})"
        self.suggestion.set_color("wildcard" if sug.is_wildcard else "next")
        self.suggestion.show_track(header, t.display, f"{t.bpm:.1f}" if t.bpm else "—", key)

    def _row_clicked(self, row: int, _col: int) -> None:
        s = self.ctl.session
        item = self.table.item(row, 1)
        if s is None or item is None:
            return
        tid = item.data(Qt.UserRole)
        if s.is_struck(tid):
            s.unstrike(tid)
            self.status(tr("Destachado: {title}", title=item.text()))
            self.refresh_session()

    # --- en vivo -----------------------------------------------------------
    def on_events(self, events) -> None:
        unknown = self.ctl.apply_events(events)
        loaded = [e for e in events if isinstance(e, TrackLoaded)]
        if loaded:
            self.refresh_session()
            s = self.ctl.session
            for ev in loaded:
                t = self.library.track(ev.track_id) if ev.track_id else None
                if t is None:
                    continue
                if s is not None and s.contains(t.id):
                    msg = tr("Deck {deck}: tachado «{title}»", deck=ev.deck, title=t.display)
                else:
                    msg = tr("Deck {deck}: «{title}» no está en la sesión (no se tacha)",
                             deck=ev.deck, title=t.display)
                self.status(msg, 6000)
        for ev in unknown:
            self.status(tr("Deck {deck}: tema no encontrado en master.db ({path})",
                           deck=ev.deck, path=ev.track_path), 8000)
        for ev in events:
            if isinstance(ev, TransitionEvent):
                self.status(tr("Transición {a}→{b} ({s:.1f} s)", a=ev.out_deck, b=ev.in_deck,
                               s=ev.duration_s), 5000)
            elif isinstance(ev, CutBurst):
                self.status(tr("Fader cuts en deck {deck}: {n}", deck=ev.deck, n=ev.count))
            elif isinstance(ev, BassSwap):
                self.status(tr("Bass swap {a}→{b}", a=ev.from_deck, b=ev.to_deck))

    def refresh(self, snap: LiveSnapshot | None) -> None:
        if snap is not None:
            for d in snap.decks:
                w = self.deck_widgets.get(d.deck)
                if w is None:
                    continue
                t = self.library.track(d.track_id) if d.track_id else None
                title = t.display if t else (tr("(no está en la biblioteca)") if d.track_path else "—")
                w.update_state(title, d.bpm, t.camelot_str if t else "—", d.fader, d.is_master)
        self._refresh_recording()

    # --- grabación -----------------------------------------------------------
    def _refresh_recording(self) -> None:
        reason = self.ctl.auto_stop_reason
        if reason == "silence":
            self._auto_stop_msg = tr("Grabación parada sola: {mins:g} min sin sonido "
                                     "(cortada donde dejó de sonar)",
                                     mins=self.cfg.audio.auto_stop_silence_s / 60)
            self.win.set_recording(False)               # guarda la sesión (cortada)
            return
        if reason == "limit":
            self._auto_stop_msg = tr("Grabación parada sola: duración máxima de {h:g} h",
                                     h=self.cfg.audio.max_duration_s / 3600)
            self.win.set_recording(False)
            return
        if not (self.ctl.recorder.recording and self._record_started is not None):
            return
        c = self.ctl.recorder.counts()
        secs = int(time.monotonic() - self._record_started)
        clock = f"{secs // 60:02d}:{secs % 60:02d}"
        audio = self.ctl.audio
        if audio is None:
            a_txt = tr("audio desactivado (audio.enabled)")
        elif audio.error:
            a_txt = tr("SIN AUDIO: {error}", error=audio.error)
        elif audio.level_db is None or audio.started_wall is None:
            a_txt = tr("audio: esperando a que suene algo (aún no se graba)")
        elif audio.silence_s >= 10:
            left = max(0, self.cfg.audio.auto_stop_silence_s - audio.silence_s)
            a_txt = tr("audio: {s:.0f} s sin sonido (se para sola en {left:.0f} s)", s=audio.silence_s,
                       left=left)
        else:
            a_txt = tr("audio {db:.0f} dB", db=audio.level_db) + (tr(" (silencio)") if audio.level_db < -60 else "")
        no_audio = audio is not None and audio.error
        left = self.ctl.recording_remaining_s
        self.rec_button.setText(tr("■ Parar grabación {t} (sin audio)" if no_audio else "■ Parar grabación {t}",
                                   t=clock)
                                + (tr(" · se para en {m} min", m=int(left // 60) + 1)
                                   if left is not None and left <= 300 else ""))
        self.rec_button.setToolTip(tr("Temas {tracks} · transiciones {tr} · cuts {cuts} · bass swaps {swaps} · {audio}",
                                      tracks=c.get("tracks", 0), tr=c.get("transitions", 0),
                                      cuts=c.get("fader_cuts", 0), swaps=c.get("bass_swaps", 0), audio=a_txt))

    def recording_changed(self, on: bool) -> None:
        """Lo llama la ventana al empezar o parar la grabación."""
        self.rec_button.blockSignals(True)
        self.rec_button.setChecked(on)
        self.rec_button.blockSignals(False)
        if on:
            self._record_started = time.monotonic()
            audio = self.ctl.audio
            if audio is not None and audio.error:
                self.status(tr("Grabando sesión SIN AUDIO: {error}", error=audio.error), 15000)
            elif audio is not None:
                self.status(tr("Grabando sesión y audio ({device})…", device=audio.device_name), 5000)
            else:
                self.status(tr("Grabando sesión…"), 3000)
        else:
            self._record_started = None
            self._set_settings_visible(True)      # pedido del usuario: al parar, ajustes otra vez
            self.rec_button.setText(tr("● Iniciar grabación"))
            self.rec_button.setToolTip("")

    def saved(self, path) -> None:
        msg, self._auto_stop_msg = self._auto_stop_msg, None
        if path:
            self.status((msg + " · " if msg else "") + tr("Sesión guardada en {path}", path=path),
                        20000 if msg else 10000)
            if self.cfg.cloud.auto_upload:
                self._auto_upload(path)
            else:
                self._offer_upload(path)
        elif self.cfg.history.require_audio:
            self.status((msg + " · " if msg else "")
                        + tr("No se ha guardado la sesión: no se grabó audio"), 15000)

    def _offer_upload(self, path) -> None:
        """Al acabar de grabar (sin subida automática): ventana para subirla a la nube o, si el
        plan está lleno, para mejorarlo. Consulta la cuenta en segundo plano; sin red no pregunta."""
        from .cloud_dialog import _Worker, logged_in
        if not logged_in(self.cfg):
            return
        from ..cloud.client import client_for
        w = _Worker(self)
        w.finished.connect(lambda me: self._ask_upload(path, me))
        w.failed.connect(lambda m: log.info("No se pudo consultar la cuenta: %s", m))
        w.run(lambda: client_for(self.cfg).me())

    def _ask_upload(self, path, me) -> None:
        if not isinstance(me, dict):
            return
        used, limit = int(me.get("used_sessions") or 0), int(me.get("max_sessions") or 0)
        if limit and used >= limit:
            box = QMessageBox(self)
            box.setWindowTitle(tr("Plan lleno"))
            box.setText(tr("Sesión guardada en el PC. Tu plan de la nube está lleno ({used} de {max} "
                           "sesiones): mejora el plan para guardar más sesiones en la nube.",
                           used=used, max=limit))
            pay = box.addButton(tr("Mejorar el plan"), QMessageBox.AcceptRole)
            box.addButton(tr("Ahora no"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is pay:
                self._open_account_web()
            return
        if me.get("can_upload") is False:
            return
        ans = QMessageBox.question(
            self, tr("Subir a la nube"),
            tr("¿Subir esta sesión a la nube? Usas {used} de {max} sesiones de tu plan.",
               used=used, max=limit or "∞"))
        if ans == QMessageBox.Yes:
            self._auto_upload(path)

    def _open_account_web(self) -> None:
        import webbrowser
        from ..cloud.client import credentials_for
        server = (self.cfg.cloud.url or credentials_for(self.cfg).url or "").strip().rstrip("/")
        if server:
            webbrowser.open(server + ("/en/account" if language() == "en" else "/cuenta"))

    def _auto_upload(self, path) -> None:
        """Subida automática a la nube al parar la grabación (`cloud.auto_upload`)."""
        from .cloud_dialog import CloudUploader, logged_in
        if not logged_in(self.cfg):
            self.status(tr("No se subió a la nube: no has iniciado sesión (Archivo → Cuenta en la nube…)"), 15000)
            return
        if getattr(self, "_uploader", None) is None:
            self._uploader = CloudUploader(self.cfg, self)
            self._uploader.progress.connect(lambda text, _f: self.status(tr("Nube: {text}", text=text), 5000))
            self._uploader.done.connect(lambda out: self.status(
                tr("Sesión subida a la nube: {url}", url=out.get("review_url", "")), 20000))
            self._uploader.failed.connect(lambda m: self.status(tr("No se pudo subir a la nube: {error}", error=m),
                                                                30000))
        if self._uploader.busy:
            self.status(tr("Ya se está subiendo otra sesión; sube esta desde el Histórico."), 15000)
            return
        self._uploader.start(path)

    def set_compact(self, compact: bool) -> None:
        for w in (self.settings_box, self.list_box, self.info_label):
            w.setVisible(not compact)


# ---------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, cfg: AppConfig, library: InMemoryLibrary, controller: PracticeController,
                 module: str | None = None):
        super().__init__()
        self.cfg = cfg
        self.library = library
        self.ctl = controller
        modules = available_modules()
        self.module = module if module in modules else (cfg.ui.module if cfg.ui.module in modules else "all")
        self._last_snapshot: LiveSnapshot | None = None
        self._compact = False

        from .. import addons
        solo = addons.get(self.module) if self.module not in BASE_MODULES else None
        self.setWindowTitle(APP_NAME if solo is None else f"{APP_NAME} — " + tr(solo.NAME))
        if cfg.ui.always_on_top:
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(500, 800)
        self.account_state = None          # cloud.account.AccountCheck (si hay cuenta obligatoria)

        neon_on = theme.is_neon()
        central = neon.NeonBackground(glows=[(0.0, 0.0, 0.55, theme.PINK, 0.10),
                                             (1.0, 1.0, 0.5, theme.CYAN, 0.08)])
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 10, 14, 12) if neon_on else root.setContentsMargins(8, 6, 8, 8)
        root.setSpacing(10 if neon_on else 6)
        self.setCentralWidget(central)
        # Cabecera como la de la web: logo + nombre, estado de Rekordbox y cuenta.
        self.header = QWidget()
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(2, 0, 0, 0)
        hl.setSpacing(8)
        if neon_on:
            hl.addWidget(neon.brand(20))
            hl.addStretch(1)
        self.conn_label = QLabel(tr("● Buscando Rekordbox…"))
        self.conn_label.setWordWrap(not neon_on)
        if neon_on:
            self.conn_label.setProperty("role", "pill")
        hl.addWidget(self.conn_label, 0 if neon_on else 1)
        self.account_btn = QPushButton("")
        self.account_btn.setProperty("role", "chip")
        self.account_btn.setCursor(Qt.PointingHandCursor)
        self.account_btn.clicked.connect(self.show_cloud)
        self.account_btn.hide()
        hl.addWidget(self.account_btn)
        root.addWidget(self.header)

        self.practice = PracticePage(self) if self.module in ("all", "practice") else None
        self.tabs = QTabWidget()
        if self.practice is not None:
            self.tabs.addTab(self.practice, "🎧  " + tr("Práctica"))
        # Complementos: cada uno con su pestaña y su menú
        self.addon_uis: dict[str, object] = {}
        for ad in addons.loaded():
            if hasattr(ad, "install_ui") and self.module in ("all", ad.ID):
                try:
                    ui = ad.install_ui(self)
                except Exception:  # noqa: BLE001  (un complemento roto no impide abrir la ventana)
                    log.exception("No se pudo abrir el módulo %s", ad.ID)
                    continue
                self.addon_uis[ad.ID] = ui
                self.tabs.addTab(ui.page, f"{getattr(ad, 'ICON', '')}  {tr(ad.NAME)}")
        self.tabs.tabBar().setVisible(self.tabs.count() > 1)
        root.addWidget(self.tabs, 1)

        self._build_menu()
        self.statusBar().showMessage(tr("Listo"))

        # Refresco a ~10 Hz (el sondeo va a 50 Hz).
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(100)
        if cfg.ui.start_compact:
            self.toggle_compact()

    # --- menú ------------------------------------------------------------------
    def _action(self, menu, text: str, slot=None, shortcut: str | None = None, checkable: bool = False,
                tip: str | None = None) -> QAction:
        act = QAction(tr(text), self)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
        act.setCheckable(checkable)
        if tip:
            act.setStatusTip(tr(tip))
        if slot is not None:
            act.triggered.connect(slot)
        menu.addAction(act)
        return act

    def _build_menu(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu(tr("&Archivo"))
        self._action(m, "Cuenta en la &nube…", self.show_cloud)
        if self._login_required():
            self._action(m, "Salir de la &cuenta…", self.logout_to_login)
        m.addSeparator()
        self._action(m, "&Salir", self.close, "Ctrl+Q")

        if self.practice is not None:
            m = mb.addMenu(tr("&Práctica"))
            self._action(m, "&Generar sesión", self.practice.generate, "Ctrl+G")
            self.act_record = self._action(m, "Iniciar / parar &grabación", self.set_recording, "Ctrl+R",
                                           checkable=True)
            m.addSeparator()
            self._action(m, "&Histórico…", self.show_history, "Ctrl+H")
            self._action(m, "&Escuchar grabaciones (navegador)", self.open_review)
        else:
            self.act_record = None

        for ui in self.addon_uis.values():
            ui.build_menu(mb)

        m = mb.addMenu(tr("&Ver"))
        if self.tabs.count() > 1:
            for i in range(self.tabs.count()):
                act = QAction(tr("Módulo {name}", name=self.tabs.tabText(i).strip()), self)
                act.setShortcut(QKeySequence(f"Ctrl+{i + 1}"))
                act.triggered.connect(lambda _c=False, i=i: self.tabs.setCurrentIndex(i))
                m.addAction(act)
            m.addSeparator()
        self.act_compact = self._action(m, "&Compactar", self.toggle_compact, "Ctrl+M", checkable=True)
        top = self._action(m, "Siempre &visible", self.set_always_on_top, checkable=True)
        top.setChecked(self.cfg.ui.always_on_top)
        m.addSeparator()
        tm = m.addMenu(tr("&Tema"))
        tgroup = QActionGroup(self)
        for code, label in (("neon", "Neón"), ("system", "Sistema (Windows)")):
            act = QAction(tr(label), self, checkable=True)
            act.setChecked(code == theme.current)
            act.triggered.connect(lambda _c=False, code=code: self.change_theme(code))
            tgroup.addAction(act)
            tm.addAction(act)
        dm = m.addMenu(tr("&Decks"))
        dgroup = QActionGroup(self)
        for n in (2, 3, 4):
            act = QAction(tr("{n} decks").format(n=n), self, checkable=True)
            act.setChecked(n == self.cfg.rekordbox.decks)
            act.triggered.connect(lambda _c=False, n=n: self.change_decks(n))
            dgroup.addAction(act)
            dm.addAction(act)

        # Solo administradores (decisión del usuario): para el resto el menú no aparece.
        self.options_menu = mb.addMenu(tr("&Opciones"))
        self.calibrate_act = self._action(self.options_menu, "&Calibrar Rekordbox…", self.show_calibrate,
                                          tip="Busca los offsets de tu versión de Rekordbox, pruébalos y guárdalos")
        self._update_admin_menu()

        m = mb.addMenu(tr("&Idioma"))
        group = QActionGroup(self)
        for code, name in LANGUAGES.items():
            act = QAction(name, self, checkable=True)
            act.setChecked(code == language())
            act.triggered.connect(lambda _c=False, code=code: self.change_language(code))
            group.addAction(act)
            m.addAction(act)

        m = mb.addMenu(tr("Ay&uda"))
        self._action(m, "&Acerca de…", self.about)

    # --- acciones ---------------------------------------------------------------
    def set_recording(self, on: bool) -> None:
        if self.practice is None or on == self.ctl.recorder.recording:
            self._sync_record(self.ctl.recorder.recording)
            return
        if on:
            self.ctl.start_recording()
            self._sync_record(True)
        else:
            path = self.ctl.stop_recording()
            self._sync_record(False)
            self.practice.saved(path)

    def _sync_record(self, on: bool) -> None:
        if self.act_record is not None:
            self.act_record.blockSignals(True)
            self.act_record.setChecked(on)
            self.act_record.blockSignals(False)
        if self.practice is not None:
            self.practice.recording_changed(on)

    def _login_required(self) -> bool:
        from ..cloud.account import login_required
        return login_required(self.cfg)

    def show_cloud(self) -> None:
        from .cloud_dialog import CloudDialog
        dlg = CloudDialog(self.cfg, self, on_logout=self.logout_to_login if self._login_required() else None,
                          account_state=self.account_state)
        dlg.exec()

    def _update_admin_menu(self) -> None:
        from ..cloud.account import can_calibrate
        allowed = can_calibrate(self.cfg)
        self.options_menu.menuAction().setVisible(allowed)
        self.calibrate_act.setEnabled(allowed)

    def set_account_state(self, state) -> None:
        """Cuenta comprobada al abrir (ok) o sin conexión (offline): chip de la cabecera."""
        self.account_state = state
        self._update_admin_menu()
        if state is None:
            self.account_btn.hide()
            return
        from ..cloud.account import OFFLINE, offline_days_left
        from ..cloud.client import credentials_for
        creds = credentials_for(self.cfg)
        offline = state.status == OFFLINE
        email = (state.account or {}).get("email") or creds.email or ""
        if offline:
            self.account_btn.setText(tr("⚠ Sin conexión"))
            self.account_btn.setToolTip(tr("No se pudo comprobar la cuenta ({error}). Puedes seguir usando la app "
                                           "sin conexión {days} días más.", error=state.error,
                                           days=offline_days_left(creds)))
            self.statusBar().showMessage(tr("Sin conexión: la cuenta no se pudo comprobar; la app funciona igual."),
                                         10000)
        else:
            self.account_btn.setText("● " + email if email else tr("Cuenta"))
            self.account_btn.setToolTip(tr("Cuenta en la nube: plan, subida automática y salir de la cuenta"))
        self.account_btn.setProperty("offline", "true" if offline else "false")
        self.account_btn.style().unpolish(self.account_btn)
        self.account_btn.style().polish(self.account_btn)
        self.account_btn.show()

    def logout_to_login(self) -> None:
        """Sale de la cuenta y vuelve a la pantalla de inicio.

        La ventana se cierra como siempre (guarda la grabación en curso y para la lectura en vivo) y
        aparece la pantalla de inicio; al entrar de nuevo se abre una ventana nueva."""
        rec = self.ctl.recorder.recording
        text = tr("Saldrás de la cuenta en este PC y volverás a la pantalla de inicio.")
        if rec:
            text += "\n\n" + tr("La grabación en curso se parará y se guardará.")
        if QMessageBox.question(self, tr("Salir de la cuenta"), text) != QMessageBox.Yes:
            return
        from ..cloud.account import forget_login
        from ..cloud.client import client_for, credentials_for
        creds = credentials_for(self.cfg)
        try:                                       # revocar el token en el servidor (sin esperar)
            client = client_for(self.cfg, creds)
            client.timeout = 5
            import threading
            threading.Thread(target=lambda: _quiet(client.logout), daemon=True).start()
        except Exception:  # noqa: BLE001  (sin token o sin servidor: se olvida igualmente)
            pass
        forget_login(creds)
        show_login(self.cfg, self.library, self.ctl, self.module, check_first=False)
        self.close()

    def show_calibrate(self) -> None:
        from ..cloud.account import can_calibrate
        if not can_calibrate(self.cfg):
            return
        from .calibrate_dialog import CalibrateDialog
        saved: list[Path] = []

        def on_saved(path):
            # Al guardar, la lectura en vivo se reconecta y carga los offsets nuevos.
            saved.append(Path(path))
            self.ctl.reconnect_live()

        CalibrateDialog(self.cfg, self, on_saved=on_saved, library=getattr(self.ctl, "library", None)).exec()
        if saved:
            self.offer_offsets_submit(saved[-1])

    def offer_offsets_submit(self, path: Path) -> None:
        """Calibradores: envía la tabla calibrada al equipo para revisarla y publicarla para todos."""
        from ..cloud.account import should_submit_offsets
        if not should_submit_offsets(self.cfg):
            return
        from PySide6.QtWidgets import QInputDialog
        note, ok = QInputDialog.getMultiLineText(
            self, tr("Enviar la calibración"),
            tr("¿Enviar los offsets de Rekordbox {version} para revisarlos? Si están bien, se publicarán "
               "para todos los usuarios.\n\nNota opcional (controladora, qué datos has calibrado, dudas…):",
               version=path.stem))
        if not ok:
            return
        try:
            import json
            from ..cloud.client import client_for
            table = json.loads(path.read_text(encoding="utf-8"))
            client_for(self.cfg).submit_offsets(table, note)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, tr("Enviar la calibración"),
                                tr("No se pudo enviar: {error}. El archivo sigue guardado en {path}.",
                                   error=exc, path=path))
            return
        QMessageBox.information(self, tr("Enviar la calibración"),
                                tr("¡Gracias! Hemos recibido la calibración de Rekordbox {version}. "
                                   "Te avisaremos cuando esté revisada.", version=path.stem))

    def show_history(self) -> None:
        HistoryDialog(self.cfg, self, open_review=self.ctl.open_review).exec()

    def open_review(self) -> None:
        import webbrowser
        try:
            webbrowser.open(self.ctl.open_review())
        except OSError as exc:
            QMessageBox.warning(self, tr("Revisión"), tr("No se pudo abrir la página de revisión: {error}",
                                                         error=exc))

    def toggle_compact(self) -> None:
        self._compact = not self._compact
        self.act_compact.blockSignals(True)
        self.act_compact.setChecked(self._compact)
        self.act_compact.blockSignals(False)
        if self.practice is not None:
            self.practice.set_compact(self._compact)
        self.tabs.tabBar().setVisible(self.tabs.count() > 1 and not self._compact)
        if self._compact:
            self.resize(self.width(), self.minimumSizeHint().height())

    def set_always_on_top(self, on: bool) -> None:
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()

    def change_language(self, code: str) -> None:
        if code == language():
            return
        from ..config import save_value
        self.cfg.ui.language = code
        if self.cfg.source_path is not None:
            save_value(self.cfg.source_path, ["ui", "language"], code)
        set_language(code)
        # Se rehace la ventana con el idioma nuevo dentro de la misma app (antes se relanzaba el
        # programa y fallaba con «python -m rkbx_practice»). La lectura en vivo, la sesión, la
        # grabación y las luces siguen sin cortes.
        QTimer.singleShot(0, self.rebuild)

    def rebuild(self) -> "MainWindow":
        """Crea una ventana nueva (p. ej. con otro idioma) que toma el relevo de esta."""
        new = MainWindow(self.cfg, self.library, self.ctl, module=self.module)
        bridge = getattr(self, "_bridge", None)
        if bridge is not None:
            for sig, name in ((bridge.status_changed, "on_status"), (bridge.snapshot, "on_snapshot"),
                              (bridge.events, "on_events")):
                try:
                    sig.disconnect(getattr(self, name))
                except (RuntimeError, TypeError):
                    pass
                sig.connect(getattr(new, name))
            new._bridge = bridge
        new._last_snapshot = self._last_snapshot
        for addon_id, ui in new.addon_uis.items():
            old = self.addon_uis.get(addon_id)
            if hasattr(ui, "take_over"):
                ui.take_over(old)
        new.conn_label.setText(self.conn_label.text())
        new.conn_label.setToolTip(self.conn_label.toolTip())
        new.set_account_state(self.account_state)
        if new.practice is not None:
            if self.practice is not None:
                new.practice.source_combo.setCurrentIndex(self.practice.source_combo.currentIndex())
                new.practice.info_label.setText(self.practice.info_label.text())
                new.practice._record_started = self.practice._record_started
            new.practice.refresh_session()
            if self.ctl.recorder.recording:
                started = new.practice._record_started
                new._sync_record(True)
                new.practice._record_started = started or new.practice._record_started
        if self.tabs.currentIndex() < new.tabs.count():
            new.tabs.setCurrentIndex(self.tabs.currentIndex())
        new.setGeometry(self.geometry())
        QApplication.instance()._main_window = new     # mantener viva la ventana nueva
        new.show()
        self._handover = True
        self.close()
        return new

    def change_theme(self, name: str) -> None:
        """Cambia el tema al momento y lo guarda (ui.theme)."""
        app = QApplication.instance()
        theme.install(app, name)
        if self.practice is not None:              # colores que se pintan desde el código
            self.practice.suggestion.setStyleSheet("")
            self.practice.refresh_session()
            self.practice._refresh_suggestion()
        self.cfg.ui.theme = name
        if self.cfg.source_path is not None:
            from ..config import save_value
            save_value(self.cfg.source_path, ["ui", "theme"], name)
        # Lo que se monta según el tema (tarjetas, cabecera, brillos) se rehace sin cortar nada.
        QTimer.singleShot(0, self.rebuild)

    def change_decks(self, n: int) -> None:
        """Número de decks (rekordbox.decks, 2-4). La lectura en vivo se monta al arrancar: hace falta reabrir."""
        if n == self.cfg.rekordbox.decks:
            return
        if self.cfg.source_path is not None:
            from ..config import save_value
            save_value(self.cfg.source_path, ["rekordbox", "decks"], n)
        QMessageBox.information(self, tr("Decks"),
                                tr("Guardado: {n} decks. Cierra y vuelve a abrir la app para usarlos.").format(n=n))

    def about(self) -> None:
        QMessageBox.about(self, tr("Acerca de"), f"{APP_NAME} {APP_VERSION}\n\n" +
                          tr("Asistente de práctica para Rekordbox: sesiones y grabación de mezclas."))

    # --- en vivo -----------------------------------------------------------------
    def currently_loaded(self):
        """Tema que está sonando (deck master; si no, el de fader más alto)."""
        snap = self._last_snapshot
        if snap is None:
            return None, None
        decks = [d for d in snap.decks if d.track_id and self.library.track(d.track_id)]
        if not decks:
            return None, None
        playing = [x for x in decks if x.playing is not False] or decks
        d = next((x for x in playing if x.is_master), None) or max(
            playing, key=lambda x: (x.playing is True, x.fader or 0.0))
        return self.library.track(d.track_id), d.deck

    def on_status(self, status: ConnectionStatus) -> None:
        color = (NEON_MODE_COLORS if theme.is_neon() else MODE_COLORS)[status.mode]
        version = f" {status.version}" if status.version else ""
        text = tr("Rekordbox{version} — {mode}", version=version, mode=tr(status.mode.label_es))
        if getattr(status, "offsets_from", None):
            # Offsets de otra versión de la misma serie (offset_store, paso 4): que se vea que son de prueba
            text += tr(" · offsets de {other}, de prueba", other=status.offsets_from)
        self.conn_label.setText(f"<span style='color:{color}'>●</span> " + text)
        self.conn_label.setToolTip(status.message)
        if status.message:
            self.statusBar().showMessage(status.message, 8000)

    def on_snapshot(self, snap: LiveSnapshot) -> None:
        self._last_snapshot = snap

    def on_events(self, events) -> None:
        if self.practice is not None:
            self.practice.on_events(events)
        else:
            self.ctl.apply_events(events)

    def _refresh(self) -> None:
        snap = self._last_snapshot
        if self.practice is not None:
            self.practice.refresh(snap)
        for ui in self.addon_uis.values():
            ui.refresh(snap)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt)
        self._closing = True
        if getattr(self, "_handover", False):      # relevo por otra ventana: no parar nada
            self._timer.stop()
            super().closeEvent(event)
            return
        if self.ctl.recorder.recording:
            path = self.ctl.stop_recording()
            log.info("Grabación guardada al cerrar: %s", path)
        self.ctl.stop_live()
        for ui in self.addon_uis.values():
            try:
                ui.close()
            except Exception:  # noqa: BLE001
                log.exception("Error al cerrar un módulo")
        super().closeEvent(event)


def _quiet(fn) -> None:
    try:
        fn()
    except Exception:  # noqa: BLE001
        pass


def open_main_window(cfg: AppConfig, library: InMemoryLibrary, ctl: PracticeController,
                     module: str | None = None, account_state=None) -> MainWindow:
    """Abre la ventana principal y la lectura en vivo (al arrancar o tras entrar en la cuenta)."""
    app = QApplication.instance()
    win = MainWindow(cfg, library, ctl, module=module)
    bridge = LiveBridge()
    bridge.status_changed.connect(win.on_status)
    bridge.snapshot.connect(win.on_snapshot)
    bridge.events.connect(win.on_events)
    win._bridge = bridge  # mantener viva la referencia
    app._main_window = win
    win.set_account_state(account_state)
    ctl.start_live(bridge)
    win.show()
    return win


def show_login(cfg: AppConfig, library: InMemoryLibrary, ctl: PracticeController, module: str | None = None,
               check_first: bool = True, message: str = ""):
    """Pantalla de inicio (cuenta obligatoria). Al entrar abre la ventana principal."""
    from .login_window import LoginWindow
    app = QApplication.instance()
    lw = LoginWindow(cfg, check_first=check_first, message=message)

    def accepted(state) -> None:
        # Primera vez con la cuenta: decks, controladora y nivel (pedido del usuario)
        from .profile_dialog import ask_profile, needs_profile
        if needs_profile(getattr(state, "account", None)):
            lw.hide()
            ask_profile(cfg)
        open_main_window(cfg, library, ctl, module, account_state=state)
        lw.close()
        if getattr(app, "_login_window", None) is lw:
            app._login_window = None
    lw.accepted.connect(accepted)
    app._login_window = lw
    lw.show()
    return lw


def ensure_app(cfg: AppConfig) -> QApplication:
    """QApplication con idioma, estilo y tema (una sola vez; la animación de arranque la crea antes)."""
    set_language(cfg.ui.language)
    app = QApplication.instance()
    if app is None:
        from .. import addons
        addons.call_all("before_app")      # p. ej. el navegador integrado del complemento de luces
        app = QApplication([])
    if not getattr(app, "_rkbx_ready", False):
        app.setStyle("Fusion")
        app.setApplicationName(APP_NAME)
        theme.install(app, cfg.ui.theme)
        icon = Path(__file__).resolve().parent / "assets" / "app_icon.png"
        if icon.is_file():                  # icono de todas las ventanas y de la barra de tareas
            from PySide6.QtGui import QIcon
            app.setWindowIcon(QIcon(str(icon)))
        app._rkbx_ready = True
    return app


def start_splash(cfg: AppConfig):
    """Muestra la animación de arranque (si está activada) y la deja en la aplicación."""
    from . import splash
    app = ensure_app(cfg)
    if not splash.enabled(cfg):
        return None
    sp = splash.Splash()
    sp.show()
    app.processEvents()
    app._splash = sp
    return sp


def run_ui(cfg: AppConfig, library: InMemoryLibrary, controller: PracticeController | None = None,
           module: str | None = None) -> int:
    """Abre la app. Con cuenta obligatoria (``cloud.url`` y sin ``RKBX_NO_LOGIN``), antes la pantalla de inicio."""
    from ..cloud.account import login_required
    app = ensure_app(cfg)
    ctl = controller or PracticeController(cfg, library)

    def first_window() -> None:
        if login_required(cfg):
            show_login(cfg, library, ctl, module)
        else:
            open_main_window(cfg, library, ctl, module)
    sp = getattr(app, "_splash", None)
    if sp is not None:
        app._splash = None
        sp.finish(first_window)      # la animación termina, se funde y abre la ventana
    else:
        first_window()
    return app.exec()
