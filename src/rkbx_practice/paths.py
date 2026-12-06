"""Carpetas de la app según cómo se ejecute.

- **Desde el código** (``python -m rkbx_practice``): todo dentro del proyecto, como siempre
  (`config/`, `history/`, `data/`).
- **Instalada** (ejecutable de PyInstaller en Archivos de programa, que no deja escribir):
  - ajustes propios y token de la nube en ``%APPDATA%\\<APP_ID>``;
  - grabaciones en ``Música\\<APP_NAME>`` y, si no hay carpeta Música, en ``Documentos\\<APP_NAME>``
    (decisión del usuario);
  - complementos (p. ej. luces) en ``<carpeta de la app>\\addons`` o ``%APPDATA%\\<APP_ID>\\addons``.

``RKBX_INSTALLED=1`` fuerza el modo instalado sin empaquetar (para probarlo).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .branding import APP_ID, APP_NAME

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Carpetas conocidas de Windows (SHGetKnownFolderPath): siguen a OneDrive o a una carpeta movida.
FOLDERID_MUSIC = "{4BD8D571-6D19-48D3-BE97-422220080E43}"
FOLDERID_DOCUMENTS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def installed_mode() -> bool:
    return is_frozen() or os.environ.get("RKBX_INSTALLED") == "1"


def app_dir() -> Path:
    """Carpeta del programa (la del .exe instalado, o la raíz del proyecto)."""
    return Path(sys.executable).resolve().parent if is_frozen() else PROJECT_ROOT


def resource_dir() -> Path:
    """Donde están config/ y data/ que vienen con el programa (solo lectura si está instalado)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", app_dir()))
    return PROJECT_ROOT


def user_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_ID


def user_offsets_dir() -> Path:
    """Donde se guardan los offsets calibrados o descargados (se puede escribir).

    Desde el código, `data/offsets` del proyecto (como siempre); instalada, `%APPDATA%\\<APP_ID>\\offsets`
    (la carpeta del programa es de solo lectura)."""
    return user_data_dir() / "offsets" if installed_mode() else PROJECT_ROOT / "data" / "offsets"


def _known_folder(guid: str) -> Path | None:
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        g = GUID()
        ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(guid), ctypes.byref(g))
        out = ctypes.c_wchar_p()
        ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out))
        path = Path(out.value) if out.value else None
        ctypes.windll.ole32.CoTaskMemFree(out)
        return path
    except Exception:  # noqa: BLE001
        return None


def music_dir() -> Path | None:
    p = _known_folder(FOLDERID_MUSIC) or Path.home() / "Music"
    return p if p.is_dir() else None


def documents_dir() -> Path:
    return _known_folder(FOLDERID_DOCUMENTS) or Path.home() / "Documents"


def recordings_dir() -> Path:
    """Grabaciones: Música\\<APP_NAME>; si no hay carpeta Música, Documentos\\<APP_NAME>."""
    music = music_dir()
    return (music if music is not None else documents_dir()) / APP_NAME


def addon_dirs() -> list[Path]:
    return [app_dir() / "addons", user_data_dir() / "addons"]
