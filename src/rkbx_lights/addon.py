"""Enganche del complemento de luces con la app (ver ``rkbx_practice/addons.py``)."""

from __future__ import annotations

import logging

from .config import ensure_config

log = logging.getLogger(__name__)

ID = "lights"
NAME = "Luces"
ICON = "💡"


def setup(cfg) -> None:
    ensure_config(cfg)
    from rkbx_practice import paths
    if paths.installed_mode():
        # Instalada: los archivos de efectos por tema van con los datos del usuario.
        from pathlib import Path
        if not Path(cfg.lights.events_dir).is_absolute():
            cfg.lights.events_dir = str(paths.user_data_dir() / "lights")
    from .i18n_en import EN as LIGHTS_EN
    from rkbx_practice.ui import i18n
    for k, v in LIGHTS_EN.items():
        i18n.EN.setdefault(k, v)


class LightsExtension:
    """Lo que el complemento añade al controlador: ``ctl.lights`` (motor y envío) y
    ``ctl.set_lights_enabled``. El gestor (abre un socket UDP) se crea al usarlo."""

    provides = ("lights", "_lights", "set_lights_enabled")

    def __init__(self, ctl):
        self.ctl = ctl
        self._lights = None

    @property
    def lights(self):
        if self._lights is None:
            from .manager import LightsManager
            self._lights = LightsManager(self.ctl.cfg, self.ctl.library, self.ctl.grids)
        return self._lights

    def set_lights_enabled(self, on: bool) -> None:
        self.lights.engine.enabled = on
        if on:
            self.lights.send_layout()     # el ESP32 siempre con el montaje de config.json
            self.lights.send_brightness()

    def on_snapshot(self, snap) -> None:
        lights = self._lights
        if lights is None or not lights.engine.enabled:
            return
        try:
            lights.engine.update(snap)
        except Exception as exc:  # noqa: BLE001  (las luces nunca deben parar el bucle)
            log.exception("Error en el motor de luces")
            lights.engine.status = f"Error en el motor de luces: {exc!r} (ver consola)"

    def on_live_start(self) -> None:
        if self.ctl.cfg.lights.enabled:
            self.set_lights_enabled(True)


def attach(ctl) -> None:
    setup(ctl.cfg)
    ext = LightsExtension(ctl)
    ctl.extensions[ID] = ext
    ctl.snapshot_hooks.append(ext.on_snapshot)
    ctl.live_start_hooks.append(ext.on_live_start)


def register_cli(sub) -> None:
    from .cli import register
    register(sub)


def before_app() -> None:
    """El navegador integrado (panel lateral de luces) debe cargarse antes de la QApplication."""
    try:
        from PySide6.QtCore import QCoreApplication, Qt
        QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
        import PySide6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        pass


def install_ui(window):
    from .ui.page import LightsUi
    return LightsUi(window)
