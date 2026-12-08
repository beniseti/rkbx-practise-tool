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


BASIC_D1 = [("track_path", 1), ("bpm", 1), ("position", 1), ("fader", 1), ("eq_low", 1)]


def test_calibrate_saves_each_step_and_probe(env):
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
    assert not hasattr(dlg, "save_btn")                       # ya no hay «Guardar»: se guarda al momento
    # La tabla sabe qué hay: el BPM del deck 2 está; al abrir se marca lo básico que falta (decks 1-2)
    assert dlg._cell("bpm", 2).text().startswith("✓") and not dlg._cell("fader", 1).text().startswith("✓")
    plan = dlg.selected_plan()
    assert ("fader", 1) in plan and ("bpm", 2) not in plan and ("crossfader", None) not in plan
    dlg.mark_missing()                                        # botón «Marcar lo que falta»: todo
    assert ("eq_high", 2) in dlg.selected_plan() and ("crossfader", None) not in dlg.selected_plan()

    dlg.set_selection(BASIC_D1)                               # solo lo básico del deck 1
    seen, result, loop = _drive(dlg, ScriptedConsole(rb))
    dlg.start()
    loop.exec()
    assert result == ["done"], dlg.log_view.toPlainText()[-2000:]
    assert any("fader" in s for s in seen)

    dest = user_dir / f"{VERSION}.json"
    out = json.loads(dest.read_text())
    assert out["decks"]["1"]["bpm"]["chain"] == ["0x5000", "0x10", "0x20"]
    assert out["decks"]["1"]["fader"]["chain"] == ["0x5000", "0x10", "0x30"]
    assert out["decks"]["2"]["bpm"]["chain"] == ["0x5000", "0x20", "0x20"]      # se conserva
    # Pedido del usuario: tras el deck 1, se intentan los demás decks (deducidos y comprobados)
    assert out["decks"]["2"]["fader"]["chain"] == ["0x5000", "0x20", "0x30"]
    assert "encontrada por deducción" in dlg.log_view.toPlainText()
    assert out["global"]["crossfader"]["chain"] == ["0x1234"]
    assert out["_source"] == "calibrated"            # ya no cuenta como hallado con firmas
    assert (user_dir / f"{VERSION}.candidates.json").exists()
    assert saved == [dest]                            # reconecta una vez, al terminar
    assert dlg._cell("fader", 1).text().startswith("✓") and dlg.probe_btn.isEnabled() and dlg.recheck_btn.isEnabled()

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

    # «Comprobar tras reiniciar»: repite acciones con lo guardado y escribe al momento.
    seen, result, loop = _drive(dlg, ScriptedConsole(rb))
    dlg.set_selection(BASIC_D1)
    dlg.start_recheck()
    loop.exec()
    assert result == ["done"]
    assert any("cadenas estables" in line for line in dlg.log_view.toPlainText().splitlines())
    assert json.loads(dest.read_text())["decks"]["1"]["fader"]["chain"] == ["0x5000", "0x10", "0x30"]
    assert len(saved) == 2
    dlg.done(0)


def test_cancel_keeps_finished_steps(env):
    """Decisión del usuario: lo que ya terminó se guarda aunque se cancele después."""
    cfg, rb, mem, user_dir, _cfg_dir = env
    saved = []
    dlg = _dialog(cfg, rb, mem, on_saved=saved.append)
    seen, result, loop = _drive(dlg, ScriptedConsole(rb), cancel_on="fader")
    dlg.set_selection(BASIC_D1)
    dlg.start()
    loop.exec()
    assert result == ["cancelled"]
    assert dlg.start_btn.isEnabled()
    out = json.loads((user_dir / f"{VERSION}.json").read_text())
    assert set(out["decks"]["1"]) == {"track_path", "bpm", "position"}        # antes del fader
    assert saved == [user_dir / f"{VERSION}.json"]
    assert "guardado" in dlg.step_label.text()
    dlg.done(0)


def test_nothing_selected_does_not_start(env, monkeypatch):
    cfg, rb, mem, user_dir, _cfg_dir = env
    dlg = _dialog(cfg, rb, mem)
    from rkbx_practice.ui import calibrate_dialog
    shown = []
    monkeypatch.setattr(calibrate_dialog.QMessageBox, "information", lambda *a: shown.append(a))
    dlg.clear_marks()
    dlg.start()
    assert shown and not dlg.running()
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


def test_step_picture_follows_the_wizard(env):
    """Pedido del usuario: el paso se ve dibujado (el control en la posición pedida), no solo en texto."""
    cfg, rb, mem, _user_dir, _cfg_dir = env
    dlg = _dialog(cfg, rb, mem)
    pictures = []
    dlg.step_shown.connect(lambda kind, text: pictures.append(dlg.picture.visual))
    seen, result, loop = _drive(dlg, ScriptedConsole(rb))
    dlg.set_selection([("fader", 1)])
    dlg.start()
    loop.exec()
    assert result == ["done"]
    assert pictures and all(v is not None for v in pictures)
    assert {(v.kind, v.target) for v in pictures} >= {("fader", 1.0), ("fader", 0.0), ("fader", 0.5)}
    assert dlg.picture.visual is None             # al terminar, dibujo en reposo
    from rkbx_practice.ui.step_picture import caption
    assert caption(pictures[0]).startswith("Fader del deck 1")
    dlg.picture.show_step(pictures[0])
    dlg.picture.grab()                            # se pinta sin errores
    dlg.done(0)


def test_choose_calibration_tracks(env, library, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialogButtonBox
    from rkbx_practice.ui.cal_tracks_dialog import CalTracksDialog
    cfg, rb, mem, _user_dir, _cfg_dir = env
    cfg.source_path = tmp_path / "config" / "config.json"
    dlg = _dialog(cfg, rb, mem, library=library)
    assert dlg.tracks_btn.isEnabled() and not dlg.tracks_clear_btn.isEnabled()
    assert "Sin temas fijos" in dlg.tracks_label.text()

    pick = CalTracksDialog(library, [], dlg)
    ok = pick.buttons.button(QDialogButtonBox.Ok)
    assert not ok.isEnabled()
    pick.search.setText("o")
    rows = [pick.table.item(r, 0) for r in range(pick.table.rowCount())]
    bpms = {}
    for it in rows:                               # tres temas con BPM distintos
        t = pick.by_id[it.data(Qt.UserRole)]
        if all(abs(t.bpm - b) >= 1 for b in bpms.values()):
            bpms[t.id] = t.bpm
            it.setCheckState(Qt.Checked)
        if len(bpms) == 3:
            break
    assert len(pick.result_tracks()) == 3 and ok.isEnabled()
    extra = next(it for it in (pick.table.item(r, 0) for r in range(pick.table.rowCount()))
                 if it.data(Qt.UserRole) not in bpms)
    extra.setCheckState(Qt.Checked)                       # un cuarto: no se deja
    assert len(pick.result_tracks()) == 3 and "Como mucho" in pick.problem_label.text()

    dlg.set_tracks(pick.result_tracks())
    saved = json.loads((tmp_path / "config" / "config.local.json").read_text())
    assert [t["id"] for t in saved["rekordbox"]["calibration_tracks"]] == list(bpms)
    assert "Se usan" in dlg.tracks_label.text() and dlg.tracks_clear_btn.isEnabled()
    assert all(t.anlz.startswith("pioneer/usbanlz/") for t in dlg.calibration_tracks()
               if library.track(t.id).analysis_path)
    dlg.set_tracks([])
    assert dlg.calibration_tracks() == [] and "Sin temas fijos" in dlg.tracks_label.text()
    dlg.done(0)


def test_calibration_uses_the_fixed_tracks(env):
    """Con el set elegido, la ventana se lo pasa al asistente: se nombra el tema y no se escribe el BPM."""
    from tests.test_offset_detect import SET, TrackConsole
    cfg, rb, mem, user_dir, _cfg_dir = env
    cfg.rekordbox.calibration_tracks = [t.to_dict() for t in SET]
    dlg = _dialog(cfg, rb, mem)
    script = TrackConsole(rb)
    seen, result, loop = _drive(dlg, script)
    dlg.set_selection([("track_path", 1), ("bpm", 1)])
    dlg.start()
    loop.exec()
    assert result == ["done"], dlg.log_view.toPlainText()[-2000:]
    out = json.loads((user_dir / f"{VERSION}.json").read_text())
    assert out["decks"]["1"]["bpm"]["chain"] == ["0x5000", "0x10", "0x20"]
    assert any("«Alpha — DJ A»" in s for s in seen) and not script.asked
    dlg.done(0)


def _wait(cond, seconds=5.0):
    import time
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert cond()


def test_simple_mode_rekordbox_closed(env):
    cfg, rb, mem, user_dir, cfg_dir = env
    from rkbx_practice.ui.calibrate_dialog import CalibrateDialog

    def closed():
        raise RuntimeError("no está abierto")
    dlg = CalibrateDialog(cfg, memory_factory=closed, access_factory=lambda: rb.m, simple=True,
                          controller_detector=lambda: ["DDJ-400"])
    _wait(lambda: dlg._ctl_checked)
    assert "❌" in dlg.rb_check.text() and not dlg.start_btn.isEnabled()
    dlg.close()


def test_simple_mode_for_calibrators(env):
    cfg, rb, mem, user_dir, cfg_dir = env
    found = []
    dlg = _dialog(cfg, rb, mem, simple=True, controller_detector=lambda: list(found))
    assert dlg.simple and dlg.simple_intro.isVisibleTo(dlg) and not dlg._grid_box.isVisibleTo(dlg)
    assert not dlg.log_view.isVisibleTo(dlg) and not dlg.recheck_btn.isVisibleTo(dlg)
    _wait(lambda: dlg._ctl_checked)
    assert not dlg.start_btn.isEnabled() and "❌" in dlg.ctl_check.text()     # sin controladora no se empieza
    found.append("DDJ-FLX4")
    dlg._ctl_checked = False
    dlg._check_controllers()
    _wait(lambda: dlg._ctl_checked)
    assert "DDJ-FLX4" in dlg.ctl_check.text() and "✅" in dlg.rb_check.text()
    assert dlg.start_btn.isEnabled() and len(dlg.selected_plan()) > 5          # todo lo que falta
    dlg.details_btn.setChecked(True)
    assert dlg.log_view.isVisibleTo(dlg)
    dlg.advanced_cb.setChecked(True)
    assert not dlg.simple and dlg._grid_box.isVisibleTo(dlg)
    dlg.close()
    # versión ya publicada (offsets incluidos o descargados): un calibrador no la vuelve a calibrar
    (cfg_dir / f"{VERSION}.json").write_text(json.dumps({"version": VERSION, "decks": {}}), encoding="utf-8")
    dlg = _dialog(cfg, rb, mem, simple=True, controller_detector=lambda: None)
    assert dlg.published and not dlg.start_btn.isEnabled() and "ya funciona" in dlg.version_label.text()
    dlg.close()
