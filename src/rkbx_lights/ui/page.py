"""Módulo Luces de la ventana (complemento): pestaña, menú «Luces» y panel lateral.

La ventana principal llama a :class:`LightsUi` a través de ``rkbx_practice.addons``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDockWidget, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSlider, QVBoxLayout, QWidget)

from rkbx_practice.state import LiveSnapshot
from rkbx_practice.ui.i18n import tr
from rkbx_practice.ui.main_window import _field_grid


class LightsPage(QWidget):
    def __init__(self, ui: "LightsUi"):
        super().__init__()
        win = ui.win
        self.ui = ui
        self.win = win
        self.ctl = win.ctl
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        self.toggle = QPushButton()
        self.toggle.setProperty("role", "bigToggle")
        self.toggle.setCheckable(True)
        self.toggle.clicked.connect(ui.set_lights)
        root.addWidget(self.toggle)
        hint = QLabel(tr("Las luces siguen la música que suena en Rekordbox."))
        hint.setProperty("role", "dim")
        hint.setWordWrap(True)
        root.addWidget(hint)

        # Intensidad máxima (pedido del usuario: en sitios muy oscuros mucha luz molesta).
        bright = QFrame()
        bright.setObjectName("deckPanel")
        bl = QVBoxLayout(bright)
        bl.setContentsMargins(14, 10, 14, 10)
        row = QHBoxLayout()
        title = QLabel("🔆  " + tr("Intensidad máxima"))
        f = title.font()
        f.setBold(True)
        title.setFont(f)
        self.bright_label = QLabel()
        row.addWidget(title)
        row.addStretch(1)
        row.addWidget(self.bright_label)
        bl.addLayout(row)
        srow = QHBoxLayout()
        self.bright = QSlider(Qt.Horizontal)
        self.bright.setRange(5, 100)
        self.bright.setSingleStep(5)
        self.bright.setPageStep(10)
        self.bright.setValue(max(5, int(win.cfg.lights.brightness)))
        self.bright.setToolTip(tr("Baja la intensidad en sitios oscuros: mucha luz deslumbra y apaga el ambiente."))
        srow.addWidget(self.bright, 1)
        for pct, label in ((15, "🌙"), (50, "◐"), (100, "☀")):
            b = QPushButton(label)
            b.setToolTip(tr("Poner al {pct} %", pct=pct))
            b.setFixedWidth(44)
            b.clicked.connect(lambda _c=False, pct=pct: self.bright.setValue(pct))
            srow.addWidget(b)
        bl.addLayout(srow)
        hint2 = QLabel(tr("Baja la intensidad en sitios oscuros: mucha luz deslumbra y apaga el ambiente."))
        hint2.setProperty("role", "dim")
        hint2.setWordWrap(True)
        bl.addWidget(hint2)
        # Destellos (flash, strobe, golpe del drop): pueden lucir más que la intensidad general.
        frow = QHBoxLayout()
        ftitle = QLabel("⚡  " + tr("Destellos (flash, strobe y golpe del drop)"))
        ftitle.setFont(f)
        self.flash_label = QLabel()
        frow.addWidget(ftitle)
        frow.addStretch(1)
        frow.addWidget(self.flash_label)
        bl.addLayout(frow)
        self.flash = QSlider(Qt.Horizontal)
        self.flash.setRange(5, 100)
        self.flash.setSingleStep(5)
        self.flash.setPageStep(10)
        self.flash.setValue(max(5, int(win.cfg.lights.flash_brightness)))
        self.flash.setToolTip(tr("Los destellos nunca quedan por debajo de la intensidad máxima."))
        bl.addWidget(self.flash)
        hint3 = QLabel(tr("Con el fondo suave, los destellos a tope destacan más. "
                          "Nunca quedan por debajo de la intensidad máxima."))
        hint3.setProperty("role", "dim")
        hint3.setWordWrap(True)
        bl.addWidget(hint3)
        root.addWidget(bright)
        # Se envía al soltar o tras 150 ms sin mover (no saturar el ESP32 ni su memoria).
        self._bright_timer = QTimer(self)
        self._bright_timer.setSingleShot(True)
        self._bright_timer.setInterval(150)
        self._bright_timer.timeout.connect(self._send_brightness)
        self.bright.valueChanged.connect(self._brightness_moved)
        self._show_brightness(self.bright.value())
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.setInterval(150)
        self._flash_timer.timeout.connect(
            lambda: self.ctl.lights.set_flash_brightness(self.flash.value(), save=True))
        self.flash.valueChanged.connect(self._flash_moved)
        self._show_flash(self.flash.value())

        box = QFrame()
        box.setObjectName("deckPanel")
        grid = QGridLayout(box)
        self.fields = _field_grid(grid, 0, ["Ahora", "Último efecto", "Destino"])
        for v in self.fields.values():
            v.setWordWrap(True)
        root.addWidget(box)

        tiles = QGridLayout()
        tiles.setSpacing(8)
        items = [
            ("🎚  " + tr("Efectos por tema"), tr("Mira y cambia qué efecto sale en cada parte de una canción."),
             ui.show_lights_editor),
            ("💡  " + tr("Mis tiras"), tr("Cuántas tiras tienes, sus luces y en cuántas partes se dividen."),
             ui.show_layout),
            ("🗺  " + tr("Escenario"), tr("Dónde está cada tira en la sala, vista desde arriba."),
             ui.show_stage),
            ("🖥  " + tr("Simulador"), tr("Ver las luces en el navegador, sin el ESP32."), ui.open_simulator),
            ("⏱  " + tr("Latencia"), tr("Ajustar el retraso para que las luces vayan con el bombo."),
             ui.show_latency),
            ("👁  " + tr("Ver luces aquí"), tr("Las luces en un lateral de esta ventana, sin abrir el navegador."),
             lambda: ui.set_light_view(True)),
        ]
        for i, (title, desc, fn) in enumerate(items):
            b = QPushButton(f"{title}\n{desc}")
            b.setProperty("role", "tile")
            b.setMinimumHeight(58)
            b.clicked.connect(fn)
            tiles.addWidget(b, i // 2, i % 2)
        root.addLayout(tiles)
        root.addStretch(1)
        self.set_enabled_state(win.cfg.lights.enabled)

    def _show_brightness(self, v: int) -> None:
        self.bright_label.setText(f"{v} %")

    def _brightness_moved(self, v: int) -> None:
        self._show_brightness(v)
        self._bright_timer.start()

    def _show_flash(self, v: int) -> None:
        self.flash_label.setText(f"{v} %")

    def _flash_moved(self, v: int) -> None:
        self._show_flash(v)
        self._flash_timer.start()

    def _send_brightness(self) -> None:
        self.ctl.lights.set_brightness(self.bright.value(), save=True)

    def set_enabled_state(self, on: bool) -> None:
        self.toggle.blockSignals(True)
        self.toggle.setChecked(on)
        self.toggle.blockSignals(False)
        self.toggle.setText(("💡  " + tr("Luces encendidas") + "  ·  " + tr("Apagar luces")) if on
                            else ("○  " + tr("Luces apagadas") + "  ·  " + tr("Encender luces")))

    def refresh(self, snap: LiveSnapshot | None) -> None:
        lights = self.ctl._lights
        if lights is None:
            return
        eng = lights.engine
        status = eng.status
        lead = eng.lead_deck
        if snap is not None and lead is not None:
            d = snap.deck(lead)
            if d is not None:
                t = self.win.library.track(d.track_id) if d.track_id else None
                if d.track_id in lights.problems:
                    status = tr("Deck {deck}: sin luces: {why}", deck=lead, why=lights.problems[d.track_id])
                elif t is not None:
                    status = tr("Deck {deck}", deck=lead) + f": {t.display}\n{status}"
        self.fields["Ahora"].setText(status if eng.enabled else "—")
        if eng.last_sent is not None:
            ev, _t = eng.last_sent
            self.fields["Último efecto"].setText(f"{ev.label} → {ev.fx}")
        describe = getattr(lights.sender, "describe", None)
        dest = tr("enviados {n} a {dest}", n=lights.sender.sent, dest=describe() if describe else "")
        if lights.sender.errors:
            dest += " · " + tr("{n} errores de envío", n=lights.sender.errors)
        self.fields["Destino"].setText(dest)


class LightsUi:
    """Lo que el complemento añade a la ventana principal."""

    def __init__(self, win):
        self.win = win
        self.act_lights = None
        self.act_view = None
        self._light_dock: QDockWidget | None = None
        self.page = LightsPage(self)
        if win.cfg.lights.enabled or win.module == "lights":
            self.set_lights(True)
        if win.cfg.ui.light_view:
            QTimer.singleShot(300, lambda: self.set_light_view(True))

    # --- enganches de la ventana ---------------------------------------------
    def build_menu(self, mb) -> None:
        act = self.win._action
        m = mb.addMenu(tr("&Luces"))
        self.act_lights = act(m, "&Activar luces", self.set_lights, "Ctrl+L", checkable=True)
        self.act_lights.setChecked(bool(self.win.ctl._lights and self.win.ctl._lights.engine.enabled))
        m.addSeparator()
        act(m, "&Efectos por tema…", self.show_lights_editor, "Ctrl+E")
        act(m, "&Mis tiras…", self.show_layout)
        act(m, "Es&cenario…", self.show_stage)
        act(m, "&Simulador (navegador)", self.open_simulator)
        act(m, "&Latencia…", self.show_latency)
        m.addSeparator()
        self.act_view = act(m, "&Ver luces en la ventana (lateral)", self.set_light_view, "Ctrl+Shift+L",
                            checkable=True)

    def refresh(self, snap) -> None:
        self.page.refresh(snap)
        lights = self.win.ctl._lights
        if lights is not None and lights.engine.enabled and lights.engine.last_sent is not None:
            ev, t_sent = lights.engine.last_sent
            if t_sent != getattr(self, "_last_light_shown", None):
                self._last_light_shown = t_sent
                self.win.statusBar().showMessage(tr("Luces: {label} → {fx}", label=ev.label, fx=ev.fx), 3000)

    def take_over(self, old: "LightsUi") -> None:
        """Ventana rehecha (p. ej. otro idioma): sigue igual que la anterior."""
        if self.win.ctl._lights is not None:
            self.set_lights(self.win.ctl._lights.engine.enabled)

    def close(self) -> None:
        if self.win.ctl._lights is not None:
            self.win.ctl._lights.stop_simulator()

    # --- acciones ---------------------------------------------------------------
    def set_lights(self, on: bool) -> None:
        self.win.ctl.set_lights_enabled(on)
        if self.act_lights is not None:
            self.act_lights.blockSignals(True)
            self.act_lights.setChecked(on)
            self.act_lights.blockSignals(False)
        self.page.set_enabled_state(on)

    def show_layout(self) -> None:
        from .layout_dialog import LayoutDialog
        LayoutDialog(self.win.ctl, self.win).exec()

    def show_stage(self) -> None:
        from .stage_dialog import StageDialog
        StageDialog(self.win.ctl, self.win).exec()

    def show_latency(self) -> None:
        from .lights_editor import LatencyDialog
        LatencyDialog(self.win.ctl, self.win).exec()

    def open_simulator(self) -> None:
        import webbrowser
        try:
            url = self.win.ctl.lights.start_simulator()
        except OSError as exc:
            QMessageBox.warning(self.win, tr("Simulador"), tr("No se pudo abrir el simulador: {error}", error=exc))
            return
        webbrowser.open(url)
        self.set_lights(True)                       # abrir el simulador sin luces no sirve de nada
        extra = (tr(" (ya estaba abierto aparte: se usa ese; si sus botones no llegan a las luces, "
                    "ciérralo y vuelve a pulsar «Simulador»)") if self.win.ctl.lights.external_simulator else "")
        self.win.statusBar().showMessage(tr("Simulador en {url}{extra} · luces activadas", url=url, extra=extra), 8000)

    def set_light_view(self, on: bool) -> None:
        """Panel lateral con las luces (el simulador dentro de la ventana, solo los efectos)."""
        if on and self._light_dock is None:
            try:
                from PySide6.QtWebEngineWidgets import QWebEngineView
            except ImportError:
                QMessageBox.information(self.win, tr("Luces"), tr(
                    "Esta instalación de PySide6 no incluye el navegador integrado (QtWebEngine). "
                    "Se abre el simulador en el navegador."))
                self._sync_view(False)
                self.open_simulator()
                return
            try:
                url = self.win.ctl.lights.start_simulator()
            except OSError as exc:
                QMessageBox.warning(self.win, tr("Simulador"), tr("No se pudo abrir el simulador: {error}", error=exc))
                self._sync_view(False)
                return
            from PySide6.QtCore import QUrl
            view = QWebEngineView()
            view.setUrl(QUrl(url + "?embed=1"))
            dock = QDockWidget(tr("Luces en directo"), self.win)
            dock.setObjectName("lightView")
            dock.setWidget(view)
            dock.setMinimumWidth(220)
            # Al cerrar el panel con su ✕ se recuerda; al minimizar o cerrar la app, no.
            dock.visibilityChanged.connect(lambda visible: self._sync_view(
                visible, save=self.win.isVisible() and not self.win.isMinimized() and not getattr(self.win, "_closing", False)))
            self.win.addDockWidget(Qt.RightDockWidgetArea, dock)
            self._light_dock = dock
            # Hacer sitio al panel solo si no lo hay ya (antes se sumaban 320 px cada vez que se
            # rehacía la ventana, p. ej. al cambiar de idioma, y la ventana crecía sin parar).
            if self.win.width() < 800:
                self.win.resize(800, self.win.height())
        if self._light_dock is not None:
            self._light_dock.setVisible(on)
        if on:
            self.set_lights(True)
        self._sync_view(on, save=True)

    def _sync_view(self, on: bool, save: bool = False) -> None:
        if self.act_view is not None:
            self.act_view.blockSignals(True)
            self.act_view.setChecked(on)
            self.act_view.blockSignals(False)
        if save and self.win.cfg.ui.light_view != on:
            self.win.cfg.ui.light_view = on
            if self.win.cfg.source_path is not None:
                from rkbx_practice.config import save_value
                save_value(self.win.cfg.source_path, ["ui", "light_view"], on)

    def show_lights_editor(self) -> None:
        from .lights_editor import LightsEditor
        tracks, seen = [], set()
        snap = self.win._last_snapshot
        if snap is not None:
            for d in snap.decks:
                t = self.win.library.track(d.track_id) if d.track_id else None
                if t is not None and t.id not in seen:
                    seen.add(t.id)
                    tracks.append((tr("Deck {deck}", deck=d.deck) + f": {t.display}", t))
        if self.win.ctl.session is not None:
            for t, _ in self.win.ctl.session.entries():
                if t.id not in seen:
                    seen.add(t.id)
                    tracks.append((t.display, t))
        if not tracks:
            QMessageBox.information(self.win, tr("Luces"), tr("Carga un tema en un deck o genera una sesión primero."))
            return

        def positions():
            snap = self.win._last_snapshot
            if snap is None:
                return {}
            return {d.track_id: d.position_s for d in snap.decks
                    if d.track_id and d.position_s is not None}

        LightsEditor(self.win.ctl, tracks, self.win, position_provider=positions).exec()

