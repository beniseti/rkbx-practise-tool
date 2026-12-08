"""Elegir el set fijo de temas para calibrar (pedido del usuario, diciembre 2026).

2 o 3 temas de la biblioteca, ya analizados, con BPM fijo y distintos entre sí. Con ellos el
asistente nombra en cada paso el tema que hay que cargar y no hace falta escribir el BPM
(``offset_detect/tracks.py``). Se guardan en ``rekordbox.calibration_tracks`` (config.local.json).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHeaderView, QLabel, QLineEdit, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from .i18n import tr
from ..offset_detect.tracks import MAX_TRACKS, MIN_TRACKS, CalTrack, problem

MAX_ROWS = 400            # filas que se enseñan a la vez (con la búsqueda se llega al resto)


def problem_text(tracks: list[CalTrack]) -> str | None:
    """`tracks.problem`, traducido."""
    if problem(tracks) is None:
        return None
    if not MIN_TRACKS <= len(tracks) <= MAX_TRACKS:
        return tr("Elige entre 2 y 3 temas.")
    for t in tracks:
        if not 20.0 <= t.bpm <= 400.0:
            return tr("{name} no tiene BPM (analízalo en Rekordbox).", name=t.name)
    return tr("Los temas deben tener BPM distintos (al menos 1 BPM de diferencia).")


class CalTracksDialog(QDialog):
    def __init__(self, library, chosen: list[CalTrack] | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Temas de calibración"))
        self.resize(640, 560)
        self.all = sorted((t for t in library.all_tracks() if t.bpm),
                          key=lambda t: (t.title.casefold(), t.artist.casefold()))
        self.by_id = {str(t.id): t for t in self.all}
        self.chosen: list[CalTrack] = list(chosen or [])
        lay = QVBoxLayout(self)
        hint = QLabel(tr("Elige 2 o 3 temas ya analizados, con BPM fijo y distintos entre sí (al menos 1 BPM "
                         "de diferencia). Tenlos a mano, por ejemplo en una playlist: el asistente te dirá cuál "
                         "cargar en cada paso y no tendrás que escribir el BPM."))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Buscar por título o artista…"))
        self.search.textChanged.connect(self.refill)
        lay.addWidget(self.search)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("Título"), tr("Artista"), "BPM"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.verticalHeader().setVisible(False)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.itemChanged.connect(self._toggled)
        lay.addWidget(self.table, 1)
        self.chosen_label = QLabel()
        self.chosen_label.setWordWrap(True)
        lay.addWidget(self.chosen_label)
        self.problem_label = QLabel()
        self.problem_label.setWordWrap(True)
        self.problem_label.setProperty("role", "dim")
        lay.addWidget(self.problem_label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.refill()

    def _is_chosen(self, track) -> bool:
        return any(c.id == str(track.id) for c in self.chosen)

    def refill(self) -> None:
        q = self.search.text().strip().casefold()
        rows = [t for t in self.all if self._is_chosen(t)]
        rows += [t for t in self.all if not self._is_chosen(t)
                 and (not q or q in t.title.casefold() or q in t.artist.casefold())][:MAX_ROWS]
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for r, t in enumerate(rows):
            it = QTableWidgetItem(t.title)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if self._is_chosen(t) else Qt.Unchecked)
            it.setData(Qt.UserRole, str(t.id))
            self.table.setItem(r, 0, it)
            self.table.setItem(r, 1, QTableWidgetItem(t.artist))
            self.table.setItem(r, 2, QTableWidgetItem(f"{t.bpm:.2f}"))
        self.table.blockSignals(False)
        self._update()

    def _toggled(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        track = self.by_id.get(item.data(Qt.UserRole))
        if track is None:
            return
        if item.checkState() == Qt.Checked and not self._is_chosen(track):
            if len(self.chosen) >= MAX_TRACKS:
                self.table.blockSignals(True)
                item.setCheckState(Qt.Unchecked)
                self.table.blockSignals(False)
                self.problem_label.setText(tr("Como mucho {n} temas: quita uno antes.", n=MAX_TRACKS))
                return
            self.chosen.append(CalTrack.from_track(track))
        elif item.checkState() == Qt.Unchecked:
            self.chosen = [c for c in self.chosen if c.id != str(track.id)]
        self._update()

    def _update(self) -> None:
        self.chosen_label.setText(
            tr("Elegidos: {list}", list=", ".join(f"{c.name} ({c.bpm:.2f})" for c in self.chosen))
            if self.chosen else tr("Aún no has elegido ningún tema."))
        why = problem_text(self.chosen)
        if why is None and any(not c.anlz for c in self.chosen):
            why = tr("Algún tema no tiene ruta de análisis: la ruta del tema se calibrará como siempre.")
            ok = True
        else:
            ok = why is None
        self.problem_label.setText(why or "")
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(ok)

    def result_tracks(self) -> list[CalTrack]:
        return list(self.chosen)
