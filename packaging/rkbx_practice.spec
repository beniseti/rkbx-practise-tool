# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: la app de práctica en una CARPETA (no un único .exe): la LGPL de Qt/PySide6 exige
# que sus bibliotecas se puedan sustituir. Se ejecuta con packaging\build.bat.
#
# El complemento de luces NO va dentro: tiene su propio instalador (lights_addon.iss) que copia
# src\rkbx_lights en <app>\addons\lights. Por eso aquí se incluyen los módulos de la biblioteca
# estándar que usa el complemento (el ejecutable solo lleva lo que se importa).
import ast
import pathlib
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = pathlib.Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from rkbx_practice.branding import APP_ID, APP_NAME  # noqa: E402


def stdlib_imports(package_dir: pathlib.Path) -> list[str]:
    names = set()
    for py in package_dir.rglob("*.py"):
        for node in ast.walk(ast.parse(py.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module)
    return sorted(n for n in names if n.split(".")[0] in sys.stdlib_module_names)


datas = [
    (str(ROOT / "config" / "config.json"), "config"),
    (str(ROOT / "data" / "demo_library.json"), "data"),
    (str(ROOT / "src" / "rkbx_practice" / "review" / "review.html"), "rkbx_practice/review"),
    (str(ROOT / "src" / "rkbx_practice" / "review" / "review.en.json"), "rkbx_practice/review"),
    # Fuentes de la ventana (Unbounded, Inter, JetBrains Mono; SIL OFL 1.1, con su OFL.txt)
    (str(ROOT / "src" / "rkbx_practice" / "ui" / "fonts"), "rkbx_practice/ui/fonts"),
    (str(ROOT / "src" / "rkbx_practice" / "ui" / "assets"), "rkbx_practice/ui/assets"),   # cuadrícula del fondo
]
datas += collect_data_files("pyrekordbox")
# Offsets: solo las tablas por versión y las firmas (nunca los *.candidates.json, que pesan decenas
# de MB). Son el punto de partida sin internet; la app instalada pide siempre antes los del servidor.
import re as _re
for _p in sorted((ROOT / "data" / "offsets").glob("*.json")):
    if _re.match(r"^(\d+(?:\.\d+){1,3}|signatures)\.json$", _p.name):
        datas.append((str(_p), "data/offsets"))

hiddenimports = collect_submodules("pyrekordbox") + stdlib_imports(ROOT / "src" / "rkbx_lights")
for optional in ("pymem", "soundcard", "soundfile", "numpy"):
    try:
        __import__(optional)
        hiddenimports.append(optional)
    except ImportError:
        print(f"Aviso: {optional} no está instalado; el programa funcionará sin él")

excludes = [
    "rkbx_lights",                                   # complemento aparte
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia",
    "tkinter", "pytest",
]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,                                   # ventana, sin consola
    icon=str(ROOT / "packaging" / "app.ico") if (ROOT / "packaging" / "app.ico").exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP_ID)
