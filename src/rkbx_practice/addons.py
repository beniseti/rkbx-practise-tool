"""Complementos opcionales (decisión del usuario: las luces son un complemento aparte).

Un complemento es un paquete de Python con estos nombres (todos opcionales salvo ``ID``):

- ``ID``, ``NAME``, ``ICON``: identificador («lights»), nombre visible y emoji de su pestaña.
- ``setup(cfg)``: crea su configuración a partir de ``cfg.extra[<sección>]``.
- ``attach(controller)``: se engancha al controlador (``controller.extensions``,
  ``snapshot_hooks``, ``live_start_hooks``).
- ``register_cli(subparsers)``: añade sus órdenes a ``python -m rkbx_practice``.
- ``before_app()``: lo que haya que hacer antes de crear la QApplication.
- ``install_ui(window)``: devuelve un objeto con ``page`` (pestaña), ``build_menu(menubar)``,
  ``refresh(snapshot)``, ``take_over(old_ui)`` y ``close()``.

Dónde se buscan: carpetas ``<app>/addons/<x>/`` y ``%APPDATA%/<app>/addons/<x>/`` con un
``addon.json`` ``{"module": "rkbx_lights"}`` (así los instala su instalador), y los paquetes
conocidos que ya estén importables (al ejecutar desde el código). ``RKBX_ADDONS=none`` los
desactiva todos.
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import sys

from . import paths

log = logging.getLogger(__name__)

KNOWN = ("rkbx_lights",)
_loaded: list | None = None


def _candidates() -> list[str]:
    names: list[str] = []
    for d in paths.addon_dirs():
        if not d.is_dir():
            continue
        for sub in sorted(d.iterdir()):
            meta = sub / "addon.json"
            if not meta.is_file():
                continue
            try:
                module = json.loads(meta.read_text(encoding="utf-8"))["module"]
            except (OSError, ValueError, KeyError):
                log.warning("Complemento con addon.json no válido: %s", sub)
                continue
            if str(sub) not in sys.path:
                sys.path.insert(0, str(sub))
            names.append(module)
    names += [n for n in KNOWN if n not in names]
    return names


def loaded() -> list:
    """Complementos disponibles (se importan una sola vez)."""
    global _loaded
    if _loaded is not None:
        return _loaded
    _loaded = []
    if os.environ.get("RKBX_ADDONS", "").strip().lower() == "none":
        return _loaded
    for name in _candidates():
        try:
            mod = importlib.import_module(name)
        except ImportError:
            continue
        except Exception:  # noqa: BLE001  (un complemento roto no debe impedir abrir la app)
            log.exception("No se pudo cargar el complemento %s", name)
            continue
        if getattr(mod, "ID", None):
            _loaded.append(mod)
    return _loaded


def get(addon_id: str):
    return next((m for m in loaded() if m.ID == addon_id), None)


def call_all(hook: str, *args) -> None:
    for mod in loaded():
        fn = getattr(mod, hook, None)
        if fn is None:
            continue
        try:
            fn(*args)
        except Exception:  # noqa: BLE001
            log.exception("Complemento %s: fallo en %s", mod.ID, hook)


def reset_for_tests() -> None:
    global _loaded
    _loaded = None
