"""Primera vez que se entra con la cuenta (pedido del usuario): cuántos decks usa (elección visual: 2, 3 o 4),
qué controladora usa (detectada en los dispositivos del PC si se puede) y su nivel de DJ. Los decks se guardan
en ``config.local.json``; el perfil va al servidor para conocer a los usuarios (``POST /api/v1/me/profile``)."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QToolButton, QVBoxLayout)

from .i18n import tr

log = logging.getLogger(__name__)

LEVELS = [("beginner", "Principiante", "Estoy empezando"),
          ("amateur", "Amateur", "Pincho por afición"),
          ("pro", "Profesional", "Pincho en clubes o eventos")]
DECK_HINTS = {2: "Lo habitual (DDJ-FLX4, DDJ-400…)", 3: "Dos decks y uno de apoyo",
              4: "Mesas de 4 canales"}


def decks_pixmap(n: int, size: QSize = QSize(168, 84)) -> QPixmap:
    """Dibujo de n platos (diseño propio, como los de la revisión)."""
    pm = QPixmap(size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    w, h = size.width(), size.height()
    gap = 6
    d = min(h - 8, (w - gap * (n + 1)) / n)
    x0 = (w - (n * d + (n - 1) * gap)) / 2
    for i in range(n):
        r = QRectF(x0 + i * (d + gap), (h - d) / 2, d, d)
        color = QColor("#22E5FF") if i % 2 == 0 else QColor("#FF2BD6")
        p.setPen(QPen(color, 2.2))
        p.setBrush(QColor("#14111F"))
        p.drawEllipse(r)
        p.setPen(QPen(QColor("#2A2638"), 1))
        for k in (0.72, 0.5):
            p.drawEllipse(r.center(), d * k / 2, d * k / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(r.center(), d * 0.08, d * 0.08)
    p.end()
    return pm


class ProfileDialog(QDialog):
    """Tres preguntas cortas. ``result_profile()`` → {decks, controller, detected, level} o None."""
    controllers_found = Signal(object)

    def __init__(self, parent=None, decks: int = 2, detector=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Cuéntanos un poco de ti"))
        self.setMinimumWidth(760)
        from . import neon, theme
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(10)
        if theme.is_neon():
            lay.addWidget(neon.kicker(tr("Bienvenida"), "kickerCyan"))
            lay.addWidget(neon.title(tr("Cuéntanos un poco de ti"), 15))
        intro = QLabel(tr("Tres preguntas rápidas para preparar la app (y conocerte un poco). Puedes cambiar los "
                          "decks cuando quieras en Ver → Decks."))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        # --- decks (visual) ---
        lay.addWidget(QLabel("<b>1. " + tr("¿Cuántos decks usas?") + "</b>"))
        row = QHBoxLayout()
        self.decks_group = QButtonGroup(self)
        for n in (2, 3, 4):
            b = QToolButton()                     # dibujo arriba y texto debajo
            b.setText(f"{n} decks\n{tr(DECK_HINTS[n])}")
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            b.setIcon(QIcon(decks_pixmap(n)))
            b.setIconSize(QSize(168, 84))
            b.setMinimumSize(220, 160)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setStyleSheet("QToolButton { padding: 10px; border-radius: 16px; border: 1px solid #3A3550;"
                            " background: #14111F; color: #F4F2FF; font-weight: 600; }"
                            "QToolButton:checked { border: 2px solid #22E5FF; background: #102530; }")
            self.decks_group.addButton(b, n)
            row.addWidget(b)
        if self.decks_group.button(decks) is not None:
            self.decks_group.button(decks).setChecked(True)
        lay.addLayout(row)
        lay.addSpacing(10)

        # --- controladora ---
        lay.addWidget(QLabel("<b>2. " + tr("¿Qué controladora usas casi siempre?") + "</b>"))
        self.controller = QComboBox()
        self.controller.setEditable(True)
        from ..devices import COMMON_CONTROLLERS
        self._common = [tr(x) if x == "Otra" else x for x in COMMON_CONTROLLERS]
        self.controller.addItems(self._common)
        self.controller.setCurrentIndex(-1)
        self.controller.lineEdit().setPlaceholderText(tr("Elige o escribe el modelo"))
        lay.addWidget(self.controller)
        self.detect_label = QLabel("… " + tr("Buscando controladoras conectadas al PC…"))
        self.detect_label.setProperty("role", "dim")
        lay.addWidget(self.detect_label)
        self.detected = ""

        # --- nivel ---
        lay.addWidget(QLabel("<b>3. " + tr("¿Qué nivel de DJ tienes?") + "</b>"))
        grid = QGridLayout()
        self.level_group = QButtonGroup(self)
        for i, (key, name, hint) in enumerate(LEVELS):
            b = QToolButton()
            b.setText(f"{tr(name)}\n{tr(hint)}")
            b.setToolButtonStyle(Qt.ToolButtonTextOnly)
            b.setCheckable(True)
            b.setMinimumSize(220, 72)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setStyleSheet("QToolButton { padding: 10px; border-radius: 14px; border: 1px solid #3A3550;"
                            " background: #14111F; color: #F4F2FF; font-weight: 600; }"
                            "QToolButton:checked { border: 2px solid #FF2BD6; background: #2A1030; }")
            b.setProperty("level", key)
            self.level_group.addButton(b, i)
            grid.addWidget(b, 0, i)
        lay.addLayout(grid)
        self.level_group.buttonToggled.connect(lambda *_: self._update())
        self.decks_group.buttonToggled.connect(lambda *_: self._update())

        brow = QHBoxLayout()
        self.skip_btn = QPushButton(tr("Ahora no"))
        self.skip_btn.clicked.connect(self.reject)
        self.ok_btn = QPushButton(tr("Guardar y empezar"))
        self.ok_btn.setProperty("role", "primary")
        self.ok_btn.clicked.connect(self.accept)
        brow.addStretch(1)
        brow.addWidget(self.skip_btn)
        brow.addWidget(self.ok_btn)
        lay.addLayout(brow)
        self._update()

        from ..devices import detect_controllers
        self.controllers_found.connect(self._on_found)
        det = detector or detect_controllers
        threading.Thread(target=lambda: self.controllers_found.emit(det()), daemon=True,
                         name="detect-controllers").start()

    def _on_found(self, found) -> None:
        if found:
            self.detected = found[0]
            for name in reversed(found):
                if self.controller.findText(name) < 0:
                    self.controller.insertItem(0, name)
            if not self.controller.currentText():
                self.controller.setCurrentText(found[0])
            self.detect_label.setText("✅ " + tr("Detectada en tu PC: {name}", name=", ".join(found)))
        elif found is None:
            self.detect_label.setText(tr("No se pudo buscar en los dispositivos del PC: elígela de la lista."))
        else:
            self.detect_label.setText(tr("No hay ninguna controladora conectada ahora: elígela de la lista."))

    def _update(self) -> None:
        self.ok_btn.setEnabled(self.decks_group.checkedId() in (2, 3, 4) and self.level_group.checkedButton()
                               is not None)

    def result_profile(self) -> dict | None:
        b = self.level_group.checkedButton()
        if b is None or self.decks_group.checkedId() not in (2, 3, 4):
            return None
        return {"decks": self.decks_group.checkedId(), "controller": self.controller.currentText().strip(),
                "detected": self.detected, "level": b.property("level")}


def needs_profile(account: dict | None) -> bool:
    return isinstance(account, dict) and bool(account) and not account.get("profile")


def ask_profile(cfg, parent=None, detector=None) -> dict | None:
    """Enseña el cuestionario; guarda los decks en local y el perfil en el servidor (sin bloquear si falla)."""
    dlg = ProfileDialog(parent, decks=cfg.rekordbox.decks, detector=detector)
    if dlg.exec() != QDialog.Accepted:
        return None
    prof = dlg.result_profile()
    if prof is None:
        return None
    cfg.rekordbox.decks = prof["decks"]
    if cfg.source_path is not None:
        from ..config import save_value
        try:
            save_value(cfg.source_path, ["rekordbox", "decks"], prof["decks"])
        except OSError:
            log.exception("No se pudo guardar el número de decks")

    def send():
        try:
            from ..cloud.client import client_for
            client = client_for(cfg)
            client.timeout = 8
            client.set_profile(prof)
        except Exception:  # noqa: BLE001 - sin red: se volverá a preguntar la próxima vez
            log.warning("No se pudo enviar el perfil", exc_info=True)
    threading.Thread(target=send, daemon=True, name="send-profile").start()
    return prof
