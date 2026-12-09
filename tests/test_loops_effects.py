"""Loops deducidos de la posición, Beat FX / Color FX y ganancia (pedido del usuario)."""

from __future__ import annotations

import struct
from datetime import datetime, timedelta

import pytest

from rkbx_practice.config import AppConfig, DetectionConfig
from rkbx_practice.detection import EffectsDetector, LoopDetector
from rkbx_practice.detection.loops import nice_beats
from rkbx_practice.events import BeatFxEvent, ColorFxEvent, LoopEvent
from rkbx_practice.history import load_session
from rkbx_practice.history.recorder import SessionRecorder, summarize
from rkbx_practice.memory import DeckReader, FakeMemory, OffsetTable
from rkbx_practice.state import DeckState, LiveSnapshot, MixerState

BASE_WALL = datetime(2026, 12, 6, 21, 0, 0)
DT = 0.02


def snap(t, pos=None, bpm=128.0, track="T1", playing=True, mixer=None, color=None):
    return LiveSnapshot(t=t, wall=BASE_WALL + timedelta(seconds=t),
                        decks=(DeckState(deck=1, track_id=track, bpm=bpm, position_s=pos,
                                         playing=playing, color_fx=color),),
                        mixer=mixer or MixerState())


def play(detector, positions, t0=0.0):
    """Pasa una lista de posiciones (una por sondeo de 20 ms) y devuelve los eventos."""
    out = []
    for i, p in enumerate(positions):
        out += detector.update(snap(t0 + i * DT, p))
    return out


def loop_positions(start=10.0, loop_s=1.875, repeats=3, before=2.0, after=2.0):
    """Posiciones de un deck que entra en un loop de `loop_s` y sale tras `repeats` vueltas."""
    out, pos = [], start - before
    while pos < start:
        out.append(pos)
        pos += DT
    t_loop = 0.0
    while t_loop < repeats * loop_s:
        out.append(start + (t_loop % loop_s))
        t_loop += DT
    pos = start + loop_s
    for _ in range(int(after / DT)):
        out.append(pos)
        pos += DT
    return out


def test_nice_beats():
    assert nice_beats(3.9) == 4 and nice_beats(0.51) == 0.5 and nice_beats(0.126) == 0.125
    assert nice_beats(3.0) == 3.0          # lejos de una potencia de 2: se deja tal cual


def test_four_beat_loop_detected():
    det = LoopDetector(DetectionConfig())
    events = play(det, loop_positions(loop_s=4 * 60 / 128, repeats=3))
    events += det.flush()
    loops = [e for e in events if isinstance(e, LoopEvent)]
    assert len(loops) == 1
    lp = loops[0]
    assert lp.lengths == (4.0,) and lp.repeats == 3 and lp.deck == 1 and lp.track_id == "T1"
    assert lp.t_start == pytest.approx(2.0, abs=0.06)            # entró en el loop a los 2 s
    assert lp.duration_s == pytest.approx(3 * 1.875, abs=0.1)     # 3 vueltas
    assert lp.start == BASE_WALL + timedelta(seconds=lp.t_start)


def test_loop_halved_keeps_sequence():
    det = LoopDetector(DetectionConfig())
    four, two = 4 * 60 / 128, 2 * 60 / 128
    pos = [10.0 - 1 + i * DT for i in range(50)]
    t = 0.0
    while t < 2 * four:
        pos.append(10.0 + t % four)
        t += DT
    t = 0.0
    while t < 3 * two:
        pos.append(10.0 + t % two)
        t += DT
    pos += [10.0 + two + i * DT for i in range(100)]
    events = play(det, pos) + det.flush()
    loops = [e for e in events if isinstance(e, LoopEvent)]
    assert len(loops) == 1 and loops[0].lengths == (4.0, 2.0)


def test_hot_cue_jumps_are_not_loops():
    """Saltar al mismo hot cue desde sitios distintos (cue juggling) no es un loop."""
    det = LoopDetector(DetectionConfig())
    pos, p = [], 30.0
    for jump_from in (33.0, 31.5, 35.0):
        while p < jump_from:
            pos.append(p)
            p += DT
        p = 30.0
    pos += [30.0 + i * DT for i in range(200)]
    assert not [e for e in play(det, pos) + det.flush() if isinstance(e, LoopEvent)]


def test_loop_closed_when_track_changes():
    det = LoopDetector(DetectionConfig())
    loop_s = 4 * 60 / 128
    events = []
    t = 0.0
    for i in range(400):
        t = i * DT
        events += det.update(snap(t, 10.0 + (t % loop_s)))
    events += det.update(snap(t + DT, 0.0, track="T2"))
    loops = [e for e in events if isinstance(e, LoopEvent)]
    assert len(loops) == 1 and loops[0].track_id == "T1"


def test_beat_fx_and_color_fx():
    det = EffectsDetector(DetectionConfig())
    events = []
    for i in range(300):
        t = i * DT
        on = 1.0 <= t < 3.0
        m = MixerState(beat_fx_on=on, beat_fx_type="Echo", beat_fx_beat="1/2" if t < 2 else "1",
                       beat_fx_level=0.4 + (0.3 if t > 2.5 else 0), beat_fx_channel="1",
                       color_fx_type="Filter")
        color = 0.5 if not 4.0 <= t < 5.0 else 0.5 + 0.4 * (1 - abs(t - 4.5) * 2)
        events += det.update(snap(t, 10 + t, mixer=m, color=color))
    events += det.flush()
    bfx = [e for e in events if isinstance(e, BeatFxEvent)]
    cfx = [e for e in events if isinstance(e, ColorFxEvent)]
    assert len(bfx) == 1
    b = bfx[0]
    assert (b.fx, b.beats, b.channel, b.deck, b.track_id) == ("Echo", ("1/2", "1"), "1", 1, "T1")
    assert b.level_max == pytest.approx(0.7) and b.duration_s == pytest.approx(2.0, abs=0.03)
    assert len(cfx) == 1
    c = cfx[0]
    assert c.fx == "Filter" and c.side == "high" and c.depth_max == pytest.approx(0.8, abs=0.02)


def test_short_touch_is_ignored():
    det = EffectsDetector(DetectionConfig())
    events = []
    for i in range(50):
        m = MixerState(beat_fx_on=(i == 10 or i == 11))       # 40 ms encendido
        events += det.update(snap(i * DT, 10.0, mixer=m))
    assert events + det.flush() == []


def test_offsets_labels_and_reader():
    base = 0x140000000
    mem = FakeMemory(module_base=base)
    mem.map(base, 0x1000)
    mem.write_f64(base + 0x100, 0.75)                  # gain deck 1
    mem.write_f64(base + 0x108, 0.2)                   # color deck 1
    mem.write(base + 0x200, b"\x01")                   # beat fx on
    mem.write(base + 0x204, struct.pack("<i", 3))      # beat fx type
    mem.write(base + 0x208, b"\x02")                   # beat
    mem.write(base + 0x20C, b"\x07")                   # canal sin nombre
    mem.write_f64(base + 0x210, 0.6)                   # level
    table = OffsetTable.from_dict({
        "version": "9.9.9",
        "decks": {"1": {"gain": {"chain": ["0x100"], "type": "f64", "map": [0, 1]},
                        "color_fx": {"chain": ["0x108"], "type": "f64", "map": [0, 1]}}},
        "global": {
            "beat_fx_on": {"chain": ["0x200"], "type": "u8"},
            "beat_fx_type": {"chain": ["0x204"], "type": "i32", "labels": {"3": "Echo"}},
            "beat_fx_beat": {"chain": ["0x208"], "type": "u8", "labels": {"2": "1/2"}},
            "beat_fx_channel": {"chain": ["0x20C"], "type": "u8", "labels": {"0": "1"}},
            "beat_fx_level": {"chain": ["0x210"], "type": "f64", "map": [0, 1]},
        },
    })
    res = DeckReader(mem, table, decks=1).read()
    d = res.decks[0]
    assert d.gain == pytest.approx(0.75) and d.color_fx == pytest.approx(0.2)
    m = res.mixer
    assert (m.beat_fx_on, m.beat_fx_type, m.beat_fx_beat, m.beat_fx_channel) == (True, "Echo", "1/2", "#7")
    assert m.beat_fx_level == pytest.approx(0.6) and not res.errors


def test_recorder_saves_loops_and_fx(tmp_path):
    from rkbx_practice.config import SessionConfig
    r = SessionRecorder(tmp_path, None, SessionConfig())
    r.start("Prueba")
    w = BASE_WALL
    r.handle([
        LoopEvent(1, "T1", w, w + timedelta(seconds=5.6), 0, 5.6, (4.0, 2.0), 5),
        BeatFxEvent("Echo", ("1/2",), "1", 1, "T1", 0.7, w, w + timedelta(seconds=2), 0, 2),
        ColorFxEvent(2, "T2", "Filter", "low", 0.65, w, w + timedelta(seconds=3), 0, 3),
    ])
    data = load_session(r.stop())
    assert data["loops"][0] == {"start": data["loops"][0]["start"], "end": data["loops"][0]["end"],
                                "duration_s": 5.6, "deck": 1, "track_id": "T1", "beats": 4.0,
                                "lengths": [4.0, 2.0], "repeats": 5}
    assert data["beat_fx"][0]["fx"] == "Echo" and data["beat_fx"][0]["level_max"] == 0.7
    assert data["color_fx"][0]["side"] == "low"
    text = summarize(data)
    assert "Loops: 1" in text and "4 → 2 beats" in text and "Echo" in text and "Filter" in text


def test_demo_records_loop_and_effects(library, tmp_path):
    """La fuente de demostración simula un loop, un Beat FX y un barrido del knob COLOR."""
    from rkbx_practice.app import PracticeController
    from rkbx_practice.live import LivePipeline, LivePoller, SnapshotEnricher
    from rkbx_practice.live.demo import DemoSource

    class Clock:
        t = 0.0

        def __call__(self):
            return self.t

        def sleep(self, s):
            self.t += s

    cfg = AppConfig()
    cfg.history.dir = str(tmp_path)
    cfg.session.optimize_time_budget_s = 0.1
    clock = Clock()
    ctl = PracticeController(cfg, library)
    ctl.generate("20", seed=1)

    def next_track():
        s = ctl.session
        return s.suggestion.track if s and s.suggestion else None

    source = DemoSource(library, next_track, track_s=30, blend_s=8, clock=clock)

    class L:
        def on_status(self, s): pass
        def on_snapshot(self, s): ctl.recorder.sample(s)
        def on_events(self, ev):
            ctl.recorder.handle(ev)
            ctl.apply_events(ev)

    poller = LivePoller(cfg, lambda: source, SnapshotEnricher(library), LivePipeline(cfg), L(),
                        clock=clock, sleep=clock.sleep)
    ctl.poller = poller
    cfg.history.require_audio = False   # sin audio en la demo
    ctl.start_recording()
    for _ in range(int(62 / 0.02)):
        clock.t += 0.02
        poller.step()
    data = load_session(ctl.stop_recording())
    assert len(data["loops"]) == 2 and all(lp["beats"] in (2.0, 4.0) for lp in data["loops"])
    assert all(lp["repeats"] == 3 for lp in data["loops"])
    assert len(data["beat_fx"]) == 2 and data["beat_fx"][0]["beats"] == ["1/2", "1"]
    assert len(data["color_fx"]) == 2 and data["color_fx"][0]["side"] == "low"
    assert len(data["transitions"]) == 2        # lo de antes sigue igual


def test_fx_already_on_is_clamped_to_recording_start(tmp_path):
    from datetime import datetime as _dt
    from rkbx_practice.config import SessionConfig
    r = SessionRecorder(tmp_path, None, SessionConfig())
    r.start("Prueba")
    started = _dt.fromisoformat(r._data["started_at"])
    r.handle([BeatFxEvent("Echo", (), "1", 1, "T1", None, started - timedelta(seconds=15),
                          started + timedelta(seconds=5), 0, 20)])
    fx = load_session(r.stop())["beat_fx"][0]
    assert fx["start"] == r_iso(started) and fx["duration_s"] == 5


def r_iso(d):
    from rkbx_practice.history.recorder import _iso
    return _iso(d)


def test_tiny_loops_are_ignored():
    from rkbx_practice.config import DetectionConfig
    from rkbx_practice.detection.loops import LoopDetector, _Active, _DeckState
    det = LoopDetector(DetectionConfig())
    st = _DeckState()
    st.active = _Active(track_id="T", start_pos=1.0, end_pos=1.04, t_start=0, wall_start=BASE_WALL,
                        t_last_jump=0.15, period=0.04, lengths=[0.08], repeats=4)
    out = []
    det._close(1, st, 0.2, (0.2, BASE_WALL), out)
    assert out == []
