"""Ventana «Calibrar Rekordbox» (menú Opciones) contra el "Rekordbox" simulado del asistente."""

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("numpy")
try:
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
except ImportError:  # PySide6 sin instalar o sin las bibliotecas del sistema (libEGL…)
    pytest.skip("PySide6 no disponible", allow_module_level=True)

from rkbx_practice import paths
from rkbx_practice.config import AppConfig
from rkbx_practice.offset_detect.memscan import FakeProcessMemory
from tests.test_offset_detect import MOD_SIZE, FakeRekordbox, ScriptedConsole

VERSION = "7.2.99"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def env(tmp_path, monkeypatch, app):
    user_dir = tmp_path / "user_offsets"
    cfg_dir = tmp_path / "cfg_offsets"
    cfg_dir.mkdir()
    monkeypatch.setattr(paths, "user_offsets_dir", lambda: user_dir)
    cfg = AppConfig()
    cfg.rekordbox.offsets_dir = str(cfg_dir)
    rb = FakeRekordbox(seed=11)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    mem.version = lambda: VERSION + ".0"
    return cfg, rb, mem, user_dir, cfg_dir


def _dialog(cfg, rb, mem, **kw):
    from rkbx_practice.ui.calibrate_dialog import CalibrateDialog
    return CalibrateDialog(cfg, memory_factory=lambda: mem, access_factory=lambda: rb.m, **kw)


def _drive(dlg, script, cancel_on=None):
    """Responde a cada paso como lo haría el usuario y espera a que termine."""
    seen = []

    def on_step(kind, text):
        seen.append(text)
        if cancel_on is not None and cancel_on in text:
            dlg.cancel()
            return
        if kind == "action":
            script.action(text)
            dlg.done_btn.click()
        else:
            dlg.answer_edit.setText(str(script.ask_float(text)))
            dlg.accept_btn.click()

    dlg.step_shown.connect(on_step)
    result = []
    loop = QEventLoop()
    dlg.finished_run.connect(lambda how: (result.append(how), loop.quit()))
    QTimer.singleShot(120_000, loop.quit)
    return seen, result, loop


def test_calibrate_test_and_save(env):
    cfg, rb, mem, user_dir, cfg_dir = env
    # Offsets anteriores (configurados) con campos que no se calibran ahora: deben conservarse.
    (cfg_dir / f"{VERSION}.json").write_text(json.dumps({
        "version": VERSION, "module": "rekordbox.exe", "pointer_size": 8,
        "decks": {"2": {"bpm": {"chain": ["0x5000", "0x20", "0x20"], "type": "f32"}}},
        "global": {"crossfader": {"chain": ["0x1234"], "type": "f32"}},
        "_source": "signatures"}), encoding="utf-8")
    saved = []
    dlg = _dialog(cfg, rb, mem, on_saved=saved.append, probe_seconds=1.0)
    assert dlg.version == VERSION and dlg.start_btn.isEnabled()
    assert not dlg.save_btn.isEnabled()

    for c in dlg.deck_checks:
        c.setChecked(c is dlg.deck_checks[0])          # solo el deck 1
    seen, result, loop = _drive(dlg, ScriptedConsole(rb))
    dlg.start()
    loop.exec()
    assert result == ["done"], dlg.log_view.toPlainText()[-2000:]
    assert any("fader" in s for s in seen)

    # Resultado en la carpeta temporal; los offsets reales no cambian hasta «Guardar».
    tmp_file = dlg.work_dir / f"{VERSION}.json"
    data = json.loads(tmp_file.read_text())
    assert data["decks"]["1"]["fader"]["chain"] == ["0x5000", "0x10", "0x30"]
    assert data["decks"]["2"]["bpm"]["chain"] == ["0x5000", "0x20", "0x20"]      # copiado
    assert not user_dir.exists()
    assert dlg.save_btn.isEnabled() and dlg.probe_btn.isEnabled()

    # «Probar»: la tabla muestra los valores en vivo y cambian al mover el fader.
    dlg.toggle_probe()
    rows = [dlg.probe_table.verticalHeaderItem(r).text() for r in range(dlg.probe_table.rowCount())]
    fader_row = rows.index("Fader")
    rb.state[1]["fader"] = 0.8
    rb.flush()
    dlg._probe_tick()
    assert dlg.probe_table.item(fader_row, 0).text() == "80 %"
    bpm_row = rows.index("BPM")
    assert dlg.probe_table.item(bpm_row, 0).text() == f"{rb.state[1]['bpm']:.2f}"
    assert "Crossfader" in rows
    dlg._stop_probe()

    # «Guardar»: mezcla en la carpeta del usuario y pide reconectar.
    dest = dlg.save()
    assert dest == user_dir / f"{VERSION}.json"
    out = json.loads(dest.read_text())
    assert out["decks"]["1"]["bpm"]["chain"] == ["0x5000", "0x10", "0x20"]
    assert out["decks"]["2"]["bpm"]["chain"] == ["0x5000", "0x20", "0x20"]
    assert out["global"]["crossfader"]["chain"] == ["0x1234"]
    assert out["_source"] == "calibrated"            # ya no cuenta como hallado con firmas
    assert (user_dir / f"{VERSION}.candidates.json").exists()
    assert saved == [dest]
    assert not dlg.save_btn.isEnabled() and dlg.recheck_btn.isEnabled()

    # «Comprobar tras reiniciar»: repite acciones con lo guardado y deja algo que guardar.
    seen, result, loop = _drive(dlg, ScriptedConsole(rb))
    dlg.chk_basic.setChecked(False)
    dlg.chk_cross.setChecked(True)          # sin candidatas de crossfader: no pide nada
    dlg.chk_basic.setChecked(True)
    dlg.start_recheck()
    loop.exec()
    assert result == ["done"]
    assert any("cadenas estables" in line for line in dlg.log_view.toPlainText().splitlines())
    dlg.save()
    assert json.loads(dest.read_text())["decks"]["1"]["fader"]["chain"] == ["0x5000", "0x10", "0x30"]
    work = dlg.work_dir
    dlg.done(0)
    assert not work.exists()


def test_cancel_stops_without_saving(env):
    cfg, rb, mem, user_dir, _cfg_dir = env
    dlg = _dialog(cfg, rb, mem)
    seen, result, loop = _drive(dlg, ScriptedConsole(rb), cancel_on="fader")
    dlg.chk_basic.setChecked(True)
    dlg.start()
    loop.exec()
    assert result == ["cancelled"]
    assert not dlg.save_btn.isEnabled() and dlg.start_btn.isEnabled()
    assert dlg.save() is None
    assert not user_dir.exists()
    dlg.done(0)


def test_unavailable_disables_start(env):
    from rkbx_practice.ui.calibrate_dialog import CalibrateDialog, CalibrationUnavailable
    cfg, *_ = env

    def no_rekordbox():
        raise CalibrationUnavailable("Rekordbox no está abierto")
    dlg = CalibrateDialog(cfg, memory_factory=no_rekordbox)
    assert not dlg.start_btn.isEnabled() and not dlg.recheck_btn.isEnabled()
    assert "Rekordbox no está abierto" in dlg.version_label.text()
    dlg.done(0)


def test_main_window_has_options_menu(env, library):
    from rkbx_practice.app import PracticeController
    from rkbx_practice.ui.main_window import MainWindow
    cfg, *_ = env
    ctl = PracticeController(cfg, library)
    win = MainWindow(cfg, library, ctl)
    titles = [a.text() for a in win.menuBar().actions()]
    assert "&Opciones" in titles
    assert titles.index("&Ver") < titles.index("&Opciones") < titles.index("&Idioma")
    menu = next(a.menu() for a in win.menuBar().actions() if a.text() == "&Opciones")
    assert [a.text() for a in menu.actions()] == ["&Calibrar Rekordbox…"]
    win._handover = True
    win.close()


def test_poller_reconnect_reloads_source():
    from rkbx_practice.live.enrich import SnapshotEnricher  # noqa: F401  (solo para el tipo)
    from rkbx_practice.live.poller import LivePoller
    from rkbx_practice.live.sources import ScriptedSource
    from rkbx_practice.state import DeckState, MixerState

    made = []

    def factory():
        src = ScriptedSource([((DeckState(1), DeckState(2)), MixerState())])
        made.append(src)
        return src

    class Nop:
        def __getattr__(self, name):
            return lambda *a, **k: []

    statuses = []

    class L:
        def on_status(self, s):
            statuses.append(s.message)

        def on_snapshot(self, s):
            pass

        def on_events(self, e):
            pass

    p = LivePoller(AppConfig(), factory, Nop(), Nop(), L(), sleep=lambda s: None)
    p.step()
    assert len(made) == 1 and made[0].connected
    p.reconnect()
    p.step()                     # cierra la fuente y vuelve a conectar (offsets recargados)
    assert not made[0].connected and "Recargando offsets…" in statuses
    assert len(made) == 2 and made[1].connected
