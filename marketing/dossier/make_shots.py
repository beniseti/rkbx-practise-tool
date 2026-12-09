"""Capturas reales de la ventana de MixReplay con el modo demo (sin Rekordbox).

Uso: PYTHONPATH=src QT_QPA_PLATFORM=offscreen RKBX_NO_LOGIN=1 RKBX_NO_SPLASH=1 RKBX_ADDONS=none \
     python marketing/dossier/make_shots.py <carpeta_historico>
Guarda las capturas en marketing/dossier/shots/ y deja una sesión grabada en <carpeta_historico>.
"""
import sys
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication, QComboBox

from rkbx_practice.app import PracticeController
from rkbx_practice.config import load_config
from rkbx_practice.library import load_library
from rkbx_practice.ui import main_window as mw

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "shots"
hist = Path(sys.argv[1])

cfg = load_config(ROOT / "config" / "config.json")
cfg.ui.language = "en"
cfg.ui.always_on_top = False
cfg.history.dir = str(hist)
cfg.history.require_audio = False
cfg.audio.enabled = False
cfg.session.wildcard_probability = 0.0
lib = load_library(cfg, ROOT / "data" / "demo_library.json")
ctl = PracticeController(cfg, lib)
ctl.use_demo_source(track_s=24.0, blend_s=8.0)
app = mw.ensure_app(cfg)
win = mw.open_main_window(cfg, lib, ctl)
win.resize(1180, 1000)
for w in QApplication.topLevelWidgets():
    w.setAttribute(Qt.WA_DontShowOnScreen, False)

def grab(name):
    app.processEvents()
    win.grab().save(str(OUT / f"{name}.png"))
    print("captura", name, flush=True)

def gen():
    p = win.practice
    i = p.source_combo.findText("Peak", Qt.MatchContains)
    if i >= 0:
        p.source_combo.setCurrentIndex(i)
    p.generate()
    if not ctl.recorder.recording:
        win.set_recording(True)

def stop():
    win.set_recording(False)
    app.processEvents()
    print("sesión guardada", flush=True)
    app.quit()

QTimer.singleShot(1500, lambda: grab("01_inicio"))
QTimer.singleShot(2500, gen)
QTimer.singleShot(14000, lambda: grab("02_sesion"))
QTimer.singleShot(62000, lambda: grab("03_en_vivo"))
QTimer.singleShot(100000, lambda: grab("04_transicion"))
QTimer.singleShot(150000, stop)
app.exec()
