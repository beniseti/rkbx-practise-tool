import json
import socket
from pathlib import Path
import time

import pytest

from rkbx_practice.config import AppConfig, DetectionConfig, MixerConfig
from rkbx_lights.config import LightsConfig, ensure_config


def load_config(path=None):
    """Configuración de la app con la sección de luces ya convertida (como al cargar el complemento)."""
    from rkbx_practice.config import load_config as _load
    cfg = _load(path)
    ensure_config(cfg)
    return cfg


def lights_app_config() -> AppConfig:
    cfg = AppConfig()
    ensure_config(cfg)
    return cfg
from rkbx_practice.library.anlz import BeatGrid
from rkbx_lights.analysis import (Phrase, TrackAnalysis, detect_changes, energy_per_beat,
                                           phrase_label)
from rkbx_lights.commands import LightCommand, format_params, parse_params
from rkbx_lights.engine import LightsEngine
from rkbx_lights.show import FORMAT_VERSION, LightEvent, LightShow, ShowStore, generate_show
from rkbx_lights.udp import UdpSender

from helpers import deck, snap

GRID = BeatGrid.uniform(120.0, n_beats=400)      # 0.5 s por beat, compás cada 2 s


def energy_profile():
    # 64 beats flojos, 64 fuertes (drop en el beat 65), 64 flojos (break en 129), resto fuerte.
    return [0.2] * 64 + [0.9] * 64 + [0.2] * 64 + [0.9] * 208


def test_phrase_labels():
    assert phrase_label(1, 5) == "Chorus"
    assert phrase_label(2, 9) == "Chorus"
    assert phrase_label(3, 3) == "Verse 1"
    assert phrase_label(1, 99) == "Frase 99"


def test_energy_per_beat_and_changes():
    samples = []
    for e in energy_profile():
        samples += [e] * 75                       # 150 columnas/s × 0.5 s por beat
    energy = energy_per_beat(samples, GRID)
    assert len(energy) == 400 and max(energy) == pytest.approx(1.0)
    changes = detect_changes(GRID, energy)
    assert [(c.beat, c.kind) for c in changes] == [(65, "drop"), (129, "break"), (193, "drop")]


def test_bar_beat():
    a = TrackAnalysis(grid=GRID)
    assert a.bar_beat(1) == "1.1" and a.bar_beat(4) == "1.4" and a.bar_beat(5) == "2.1"


def analysis():
    from rkbx_lights.analysis import EnergyChange
    return TrackAnalysis(grid=GRID, phrases=[Phrase(1, "Intro"), Phrase(33, "Verse 1"), Phrase(65, "Chorus"),
                                             Phrase(129, "Down")],
                         changes=[EnergyChange(65, "drop", 4.5)])


# Tema sintético de techno: (frase, desde, hasta, graves, medios, agudos) por beat, a 120 BPM.
TECHNO = [("Intro", 1, 33, .55, .30, .20), ("Chorus", 33, 97, .90, .50, .60),
          ("Down", 97, 129, .05, .40, .30), ("Up", 129, 161, .05, None, None),
          ("Chorus", 161, 225, 1.0, .60, .70), ("Outro", 225, 257, .50, .30, .20)]


def techno_samples(n_beats=256):
    cols = {"low": [], "mid": [], "high": []}
    for _label, a, b, lo, mi, hi in TECHNO:
        for beat in range(a, b):
            if mi is None:                     # subida: medios y agudos crecen
                k = (beat - a) / (b - a)
                m, h = .3 + .5 * k, .2 + .7 * k
            else:
                m, h = mi, hi
            for _ in range(75):               # 150 columnas/s × 0.5 s
                cols["low"].append(lo)
                cols["mid"].append(m)
                cols["high"].append(h)
    return cols


def techno_analysis(with_phrases=True):
    from rkbx_lights.analysis import build_analysis
    grid = BeatGrid.uniform(120.0, n_beats=256)
    phrases = [Phrase(a, label) for label, a, *_ in TECHNO] if with_phrases else []
    return build_analysis(grid, phrases, techno_samples(), "PWV7")


def test_structure_roles_with_phrases():
    a = techno_analysis()
    assert [(s.start, s.role) for s in a.sections] == [
        (1, "intro"), (33, "peak"), (97, "breakdown"), (129, "buildup"), (161, "drop"), (225, "outro")]


def test_structure_roles_without_phrases():
    a = techno_analysis(with_phrases=False)
    roles = [(s.start, s.role) for s in a.sections]
    assert (97, "buildup") in roles or (97, "breakdown") in roles
    assert (161, "drop") in roles
    assert roles[-1][1] == "outro"


def test_up_then_chorus_is_drop_even_without_bands():
    from rkbx_lights.analysis import build_analysis
    grid = BeatGrid.uniform(128.0, n_beats=128)
    a = build_analysis(grid, [Phrase(1, "Intro"), Phrase(33, "Up"), Phrase(65, "Chorus")], {}, "")
    assert [s.role for s in a.sections] == ["intro", "buildup", "drop"]


def test_generate_show_from_structure(tmp_path):
    from rkbx_lights.palette import palette_for
    a = techno_analysis()
    pal = palette_for("8A", "1001")
    show = generate_show("1001", "A - B", a, LightsConfig().rules, pal)
    ev = {e.beat: e for e in show.events}
    assert ev[1].fx == "wave" and ev[1].params["color"] == pal["primary"]   # mismos tonos del tema
    assert ev[33].fx in {"pulse", "alternate", "wave", "chase"} and ev[33].params["bpm"] == "live"
    assert ev[97].fx == "twinkle"
    assert ev[129].fx == "build" and ev[129].params["dur_ms"] == 12500      # 25 beats a 120 BPM
    assert ev[154].fx == "strobe" and ev[154].params["dur_ms"] == 2000      # compás antes del apagón
    assert ev[158].fx == "off" and ev[158].label == "Apagón"                # apagón 3 beats antes del drop
    drop = next(x for x in a.sections if x.role == "drop")
    assert drop.tier == "hard"                                              # vuelve el bombo a tope tras el break
    assert ev[161].fx == "chase" and ev[161].params["color"] == pal["accent"]   # fuerte: acento en movimiento
    assert 162 not in ev
    assert ev[225].fx == "wave"
    store = ShowStore(tmp_path)
    store.save(show)
    again = store.load("1001")
    assert [(e.beat, e.fx, e.params) for e in again.events] == [(e.beat, e.fx, e.params) for e in show.events]
    assert json.loads(store.path("1001").read_text())["format_version"] == FORMAT_VERSION


def test_drop_intensity_tiers_and_variants():
    from rkbx_lights.analysis import build_analysis
    from rkbx_lights.show import effective_rules
    from rkbx_lights.structure import tier_for
    assert (tier_for(0.3), tier_for(0.6), tier_for(0.9)) == ("soft", "medium", "hard")
    # Dos drops fuertes en el mismo tema → variantes distintas.
    grid = BeatGrid.uniform(128.0, n_beats=192)
    phrases = [Phrase(1, "Intro"), Phrase(33, "Up"), Phrase(65, "Chorus"), Phrase(97, "Up"), Phrase(129, "Chorus")]
    a = build_analysis(grid, phrases, {}, "")
    drops = [x for x in a.sections if x.role == "drop"]
    assert [x.occurrence for x in drops] == [0, 1]
    ev = {e.beat: e for e in generate_show("1", "", a, {}).events}
    r = effective_rules({})
    key = f"drop_{drops[0].tier}"
    assert ev[65].fx == r[key][0]["fx"] and ev[129].fx == r[key][1]["fx"]


def test_palette_from_camelot():
    from rkbx_lights.palette import apply_palette, palette_for
    p8, p9, p8b = palette_for("8A"), palette_for("9A"), palette_for("8B")
    assert p8 != p9 and p8["primary"].startswith("#") and len(p8["primary"]) == 7
    assert palette_for("8A") == p8                                        # estable
    assert palette_for(None, "123") == palette_for(None, "123")           # sin tonalidad: por ID
    assert apply_palette({"color": "$accent", "x": 1}, p8) == {"color": p8["accent"], "x": 1}


def test_config_rules_override_defaults():
    from rkbx_lights.show import effective_rules
    r = effective_rules({"Drop": {"fx": "rainbow", "params": {"dur_ms": 8000}}, "Chorus": {"fx": "x"},
                         "peak_hard": [{"fx": "chase"}, {"fx": "wave"}]})
    assert all(r[f"drop_{t}"][0]["fx"] == "rainbow" for t in ("soft", "medium", "hard"))
    assert "chorus" not in r and r["groove"][0]["fx"] == "alternate"
    assert [x["fx"] for x in r["peak_hard"]] == ["chase", "wave"]


def test_live_bpm_is_resolved_when_sending():
    from rkbx_lights.commands import resolve_live
    assert resolve_live({"bpm": "live", "color": "rojo"}, 131.234) == {"bpm": 131.23, "color": "rojo"}
    assert resolve_live({"bpm": "live"}, None) == {}


def test_params_text():
    assert parse_params("color=rojo dur_ms=200 speed=1.5") == {"color": "rojo", "dur_ms": 200, "speed": 1.5}
    assert parse_params("color=rojo, zones=1,5,9") == {"color": "rojo", "zones": "1,5,9"}
    assert format_params({"color": "rojo", "dur_ms": 200}) == "color=rojo dur_ms=200"


def no_sync(sent):
    return [c for c in sent if c.fx != "sync"]


def make_engine(latency_ms=0):
    show = LightShow("A", events=[LightEvent(9, "Chorus", "phrase", "strobe", {"dur_ms": 1000}),
                                  LightEvent(17, "Down", "phrase", None),
                                  LightEvent(33, "drop", "energy", "flash", {"color": "rojo"})])
    sent = []
    cfg = LightsConfig(enabled=True, latency_compensation_ms=latency_ms)
    eng = LightsEngine(cfg, MixerConfig(), DetectionConfig(),
                       shows=lambda tid: show if tid == "A" else None,
                       grids=lambda p: GRID, send=sent.append, track_bpm=lambda tid: 120.0)
    return eng, sent


def play(eng, t0, t1, pos0, fader2=0.0, dt=0.02, jumped_at=None):
    fired = []
    t = t0
    while t <= t1 + 1e-9:
        pos = pos0 + (t - t0)
        d1 = deck(1, fader=1.0, track="A", pos=pos).with_(jumped=jumped_at is not None and abs(t - jumped_at) < 1e-6)
        fired += eng.update(snap(t, [d1, deck(2, fader=fader2, track="B", pos=0)]))
        t = round(t + dt, 6)
    return fired


def test_engine_fires_events_in_order():
    eng, sent = make_engine()
    fired = play(eng, 0.0, 20.0, pos0=0.0)
    assert [e.beat for e in fired] == [9, 33]             # el 17 no tiene efecto
    # Al engancharse aún no ha llegado ningún efecto de fondo: primero el efecto básico.
    sent = no_sync(sent)
    assert sent[0].fx == "wave"
    assert sent[1:] == [LightCommand("strobe", {"dur_ms": 1000}), LightCommand("flash", {"color": "rojo"})]
    assert eng.lead_deck == 1


def test_engine_latency_compensation():
    eng, sent = make_engine(latency_ms=100)
    fired_at = []
    t = 0.0
    while t <= 5.0:
        ev = eng.update(snap(t, [deck(1, fader=1.0, track="A", pos=t), deck(2, fader=0.0, track="B")]))
        if ev:
            fired_at.append(t)
        t = round(t + 0.02, 6)
    assert fired_at and fired_at[0] == pytest.approx(4.0 - 0.1, abs=0.021)   # beat 9 = 4.0 s


def test_engine_does_not_fire_after_jump():
    eng, sent = make_engine()
    play(eng, 0.0, 1.0, pos0=0.0)
    # Salto (hot cue) de 1 s a 20 s: los eventos 9 y 33 quedan detrás o delante, ninguno se dispara de golpe.
    fired = eng.update(snap(1.02, [deck(1, fader=1.0, track="A", pos=20.0).with_(jumped=True),
                                   deck(2, fader=0.0, track="B")]))
    assert fired == [] and all(c.fx == "wave" for c in sent)   # solo el efecto básico, ningún evento


def test_engine_basic_effect_until_events_are_loaded():
    sent = []
    shows = {"A": None}
    eng = LightsEngine(LightsConfig(enabled=True), MixerConfig(), DetectionConfig(),
                       shows=lambda tid: shows.get(tid), grids=lambda p: GRID, send=sent.append,
                       track_bpm=lambda tid: 120.0)
    play(eng, 0.0, 1.0, pos0=0.0)
    assert [c.fx for c in sent] == ["wave"] and sent[0].params["bpm"] == 120.0   # una sola vez
    assert "efecto básico" in eng.status
    # Se carga el archivo: se pasa al efecto de la sección actual (el fondo del beat 1).
    shows["A"] = LightShow("A", events=[LightEvent(1, "Intro", "structure", "breathe", {"color": "azul"}),
                                        LightEvent(9, "Groove", "structure", "alternate", {"bpm": "live"})])
    play(eng, 1.02, 5.0, pos0=1.02)
    assert [c.fx for c in no_sync(sent)] == ["wave", "breathe", "alternate"]


def test_engine_idle_when_nothing_sounds():
    eng, sent = make_engine()
    for i in range(5):
        eng.update(snap(i * 0.02, [deck(1, fader=0.0, track="A", pos=0), deck(2, fader=0.0, track="B")]))
    assert [c.fx for c in sent] == ["twinkle"]
    assert "reposo" in eng.status


def test_engine_catch_up_sends_current_background_after_jump():
    sent = []
    show = LightShow("A", events=[LightEvent(1, "Intro", "structure", "wave", {}),
                                  LightEvent(9, "Subida", "structure", "build", {"dur_ms": 4000}),
                                  LightEvent(17, "Drop", "structure", "chase", {"beats": 0.5}),
                                  LightEvent(33, "Breakdown", "structure", "twinkle", {})])
    eng = LightsEngine(LightsConfig(enabled=True), MixerConfig(), DetectionConfig(),
                       shows=lambda tid: show, grids=lambda p: GRID, send=sent.append,
                       track_bpm=lambda tid: 120.0)
    play(eng, 0.0, 0.5, pos0=0.0)
    assert [c.fx for c in sent] == ["wave"]
    # Hot cue a mitad de la subida (beat ~12): se repite el último FONDO (wave), no el build.
    eng.update(snap(0.52, [deck(1, fader=1.0, track="A", pos=5.6).with_(jumped=True), deck(2, fader=0.0, track="B")]))
    assert [c.fx for c in sent] == ["wave"]
    # Salto al drop (beat ~20): se pone su fondo (chase) sin esperar al siguiente evento.
    eng.update(snap(0.54, [deck(1, fader=1.0, track="A", pos=9.6).with_(jumped=True), deck(2, fader=0.0, track="B")]))
    assert [c.fx for c in sent] == ["wave", "chase"]


def test_engine_follows_lead_deck():
    eng, sent = make_engine()
    # El deck 2 (tema B, sin archivo) tiene el fader más alto: no se envía nada del tema A.
    fired = play(eng, 0.0, 10.0, pos0=0.0, fader2=1.0)
    assert eng.lead_deck == 2 or fired == []


def test_engine_disabled():
    eng, sent = make_engine()
    eng.enabled = False
    assert play(eng, 0.0, 20.0, pos0=0.0) == [] and sent == []


def test_udp_sender_reaches_receiver():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(2)
    port = rx.getsockname()[1]
    tx = UdpSender("127.0.0.1", port)
    assert tx.send(LightCommand("flash", {"color": "rojo", "dur_ms": 200}))
    data, _ = rx.recvfrom(1024)
    assert json.loads(data) == {"fx": "flash", "color": "rojo", "dur_ms": 200}
    tx.close()
    rx.close()


def test_manager_generates_in_background(library, tmp_path):
    from rkbx_practice.library.anlz import BeatGridCache
    from rkbx_lights.manager import LightsManager
    cfg = lights_app_config()
    cfg.lights.events_dir = str(tmp_path)
    sent = []

    class Sender:
        def send(self, cmd):
            sent.append(cmd)

    mgr = LightsManager(cfg, library, BeatGridCache(), sender=Sender(), analyzer=lambda p: analysis())
    assert mgr.cached_show("1001") is None          # primera vez: se genera en segundo plano
    for _ in range(100):
        if mgr.cached_show("1001") is not None:
            break
        time.sleep(0.01)
    show = mgr.cached_show("1001")
    assert show is not None and show.track_id == "1001"
    assert ShowStore(tmp_path).load("1001") is not None


def _read_sse(resp, n, timeout=3.0):
    msgs, buf = [], b""
    deadline = time.time() + timeout
    while len(msgs) < n and time.time() < deadline:
        line = resp.fp.readline()
        if line.startswith(b"data: "):
            msgs.append(json.loads(line[6:]))
    return msgs


def test_simulator_udp_to_browser_stream():
    import http.client
    import threading
    from rkbx_lights.simulator import LightSimulator
    sim = LightSimulator(udp_port=0, http_port=0, effects={"flash": {"dur_ms": 200}})
    sim.start()
    try:
        host, port = sim.http_addr
        c = http.client.HTTPConnection(host, port, timeout=5)
        c.request("GET", "/")
        r = c.getresponse()
        assert r.status == 200 and b"Simulador de luces" in r.read()
        c.request("GET", "/config")
        cfg = json.loads(c.getresponse().read())
        assert cfg["effects"] == {"flash": {"dur_ms": 200}}

        sse = http.client.HTTPConnection(host, port, timeout=5)
        sse.request("GET", "/events")
        resp = sse.getresponse()
        assert resp.getheader("Content-Type") == "text/event-stream"
        for _ in range(50):                       # esperar a que el cliente quede suscrito
            if sim._clients:
                break
            time.sleep(0.02)
        tx = UdpSender("127.0.0.1", sim.udp_addr[1])
        tx.send(LightCommand("flash", {"color": "rojo", "dur_ms": 200}))
        c.request("POST", "/send", body=json.dumps({"fx": "strobe", "dur_ms": 500}),
                  headers={"Content-Type": "application/json"})
        assert c.getresponse().status == 200
        msgs = _read_sse(resp, 2)
        assert [m["cmd"]["fx"] for m in msgs] == ["flash", "strobe"]
        assert msgs[0]["origin"] == "udp" and msgs[1]["origin"] == "prueba"
        tx.close()
    finally:
        sim.stop()


def test_sender_multiple_targets():
    rx1, rx2 = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
    for rx in (rx1, rx2):
        rx.bind(("127.0.0.1", 0))
        rx.settimeout(2)
    tx = UdpSender("127.0.0.1", rx1.getsockname()[1])
    tx.add_target("127.0.0.1", rx2.getsockname()[1])
    tx.send(LightCommand("off"))
    assert json.loads(rx1.recvfrom(100)[0]) == {"fx": "off"}
    assert json.loads(rx2.recvfrom(100)[0]) == {"fx": "off"}
    for s in (rx1, rx2, tx):
        s.close()


def test_engine_status_explains_why_nothing_is_sent():
    eng, sent = make_engine()
    eng.enabled = False
    eng.update(snap(0, [deck(1, fader=1.0, track="A", pos=0)]))
    assert "desactivadas" in eng.status
    eng.enabled = True
    eng.update(snap(0, [deck(1, fader=0.0, track="A", pos=0), deck(2, fader=0.0, track="B")]))
    assert "faders" in eng.status
    eng.update(snap(0.1, [deck(1, fader=0.0, track="A", pos=0), deck(2, fader=1.0, track="B", pos=0)]))
    assert "preparando" in eng.status                      # el tema B no tiene archivo
    play(eng, 1.0, 2.0, pos0=0.0)
    assert "próximo: Chorus → strobe" in eng.status


def test_old_show_files_are_regenerated_keeping_manual(library, tmp_path):
    from rkbx_practice.library.anlz import BeatGridCache
    from rkbx_lights.manager import LightsManager
    cfg = lights_app_config()
    cfg.lights.events_dir = str(tmp_path)

    class Sender:
        def send(self, cmd):
            pass

    old = {"format_version": 1, "track_id": "1001", "events": [{"beat": 5, "label": "Chorus", "source": "phrase",
                                                                 "fx": "strobe", "params": {}}]}
    (tmp_path / "1001.json").write_text(json.dumps(old))
    mgr = LightsManager(cfg, library, BeatGridCache(), sender=Sender(), analyzer=lambda p: techno_analysis())
    show = mgr.load_or_generate(library.track("1001"))
    assert show.format_version == FORMAT_VERSION and any(e.fx == "build" for e in show.events)
    old["events"].append({"beat": 9, "label": "manual", "source": "manual", "fx": "flash", "params": {}})
    (tmp_path / "1001.json").write_text(json.dumps(old))
    mgr._shows.clear()
    show = mgr.load_or_generate(library.track("1001"))
    assert show.format_version == FORMAT_VERSION                      # se regenera…
    assert [(e.beat, e.fx) for e in show.manual_events] == [(9, "flash")]   # …y lo de a mano se queda


def test_expand_zones_3x3():
    from rkbx_lights.commands import expand_zones
    assert expand_zones("all") == list(range(1, 10))
    assert expand_zones("impares") == [1, 3, 5, 7, 9]
    assert expand_zones("even") == [2, 4, 6, 8]
    assert expand_zones("strip:2") == [4, 5, 6]
    assert expand_zones("seccion:3") == [3, 6, 9]
    assert expand_zones("1,5,9,12") == [1, 5, 9]
    assert expand_zones([2, 8]) == [2, 8]


def test_cli_regenerate_keeps_manual(library, tmp_path, monkeypatch):
    from rkbx_practice import cli
    from rkbx_lights import manager as mgr_mod
    monkeypatch.setattr(mgr_mod, "read_track_analysis", lambda p: techno_analysis())
    monkeypatch.setattr(mgr_mod.LightsManager.__init__, "__defaults__", (None, lambda p: techno_analysis()))
    cfg_path = tmp_path / "config" / "config.json"
    cfg_path.parent.mkdir()
    cfg_path.write_text(json.dumps({"lights": {"events_dir": str(tmp_path / "lights")}}))
    store = ShowStore(tmp_path / "lights")
    store.save(LightShow("1001", events=[LightEvent(9, "mío", "manual", "flash", {})]))
    lib_json = str(Path(__file__).parent / "fixtures" / "library.json")
    assert cli.main(["--config", str(cfg_path), "--library-json", lib_json,
                     "lights", "regenerate", "--playlist", "Favoritos"]) == 0
    # Regenerado, pero el evento a mano se conserva (solo se borra a mano, en el editor).
    s1 = store.load("1001")
    assert s1.format_version == FORMAT_VERSION and any(e.source != "manual" for e in s1.events)
    assert [(e.beat, e.label) for e in s1.manual_events] == [(9, "mío")]
    assert store.load("1002").format_version == FORMAT_VERSION                   # regenerado
    assert cli.main(["--config", str(cfg_path), "--library-json", lib_json,
                     "lights", "regenerate", "--playlist", "Favoritos", "--force"]) == 0
    assert [(e.beat, e.label) for e in store.load("1001").manual_events] == [(9, "mío")]   # también con --force


def test_regenerate_keeps_manual_events():
    """Regenerar desde el análisis nunca borra los eventos a mano; en el mismo beat gana el de a mano."""
    a = techno_analysis()
    gen = generate_show("1", "", a)
    taken = gen.sorted_events()[0].beat
    old = LightShow("1", events=[LightEvent(taken, "mío", "manual", "strobe", {"hz": 8}),
                                 LightEvent(7, "otro", "manual", "flash", {}),
                                 LightEvent(taken + 1, "viejo", "phrase", "color", {})])
    new = generate_show("1", "", a).keep_manual_from(old)
    by_beat = {}
    for e in new.events:
        by_beat.setdefault(e.beat, []).append(e)
    assert [e.label for e in by_beat[taken]] == ["mío"]                 # el de a mano sustituye al generado
    assert by_beat[7][0].fx == "flash" and by_beat[7][0].source == "manual"
    assert not any(e.label == "viejo" for e in new.events)              # lo generado antes sí se rehace
    old_v = LightShow("1", events=list(old.events), format_version=1)
    assert old_v.outdated                                                # se regenera aunque tenga a mano


def test_drop_hit_can_be_reenabled():
    a = techno_analysis()
    rules = {"drop_hit": {"fx": "flash", "params": {"color": "blanco", "dur_ms": 400}},
             "blackout": {"fx": "off", "params": {}, "beats": 2}}
    ev = {e.beat: e for e in generate_show("1", "", a, rules).events}
    assert ev[159].fx == "off" and ev[161].fx == "flash" and ev[162].fx == "chase"   # apagón de 2 beats


def test_default_backgrounds_always_move():
    """Pedido del usuario: las luces nunca se quedan estáticas (salvo el apagón antes del drop)."""
    from rkbx_lights.show import effective_rules
    moving = {"wave", "twinkle", "alternate", "chase", "pulse", "build", "prebuild", "strobe", "flash", "rainbow"}
    r = effective_rules(LightsConfig().rules)
    for key, variants in r.items():
        for rule in variants:
            if key in ("blackout", "mini_blackout", "hit_blackout", "drop_hit") or not rule.get("fx"):
                continue
            assert rule["fx"] in moving, key
            assert "zones" not in rule["params"], key      # ninguna zona se queda sin efecto


def test_engine_sends_bar_sync_and_beat_phase():
    sent = []
    show = LightShow("A", events=[LightEvent(1, "Intro", "structure", "wave", {"bpm": "live"}),
                                  LightEvent(9, "Groove", "structure", "alternate", {"bpm": "live"})])
    eng = LightsEngine(LightsConfig(enabled=True), MixerConfig(), DetectionConfig(),
                       shows=lambda tid: show, grids=lambda p: GRID, send=sent.append,
                       track_bpm=lambda tid: 120.0)
    play(eng, 0.0, 6.0, pos0=0.0)
    syncs = [c for c in sent if c.fx == "sync"]
    assert len(syncs) >= 2 and syncs[0].params == {"bpm": 120.0, "phase": 0.0}   # un sync por compás
    alt = next(c for c in sent if c.fx == "alternate")
    assert alt.params["phase"] == 0.0                     # el evento cae justo en el beat


def test_engine_schedules_events_at_exact_time():
    sent, scheduled = [], []
    show = LightShow("A", events=[LightEvent(9, "Chorus", "structure", "strobe", {"dur_ms": 500})])
    eng = LightsEngine(LightsConfig(enabled=True), MixerConfig(), DetectionConfig(),
                       shows=lambda tid: show, grids=lambda p: GRID, send=sent.append,
                       track_bpm=lambda tid: 120.0, schedule=lambda d, fn: scheduled.append((d, fn)),
                       poll_s=0.02)
    # Sondeos cada 20 ms; el beat 9 está en 4.000 s. En el sondeo de 3.99 s ya se programa
    # para dentro de 10 ms en vez de esperar al sondeo de 4.01 s.
    play(eng, 0.0, 3.99, pos0=0.0, dt=0.03)
    assert not any(c.fx == "strobe" for c in sent)          # no se envía antes de tiempo
    for d, fn in scheduled:
        fn()
    assert any(c.fx == "strobe" for c in sent)
    assert any(abs(d - 0.01) < 1e-6 for d, _ in scheduled)  # programado para los 4.000 s exactos


def test_engine_metronome_flashes_every_beat_and_mutes_events():
    eng, sent = make_engine()
    eng.metronome = True
    play(eng, 0.0, 6.0, pos0=0.0)
    flashes = [c for c in sent if c.fx == "flash" and c.params.get("dur_ms") == 80]
    assert 10 <= len(flashes) <= 13                         # ~12 beats en 6 s a 120 BPM
    assert not any(c.fx == "strobe" for c in sent)          # los eventos del tema no suenan
    assert "Calibración" in eng.status


def test_save_value_keeps_rest_of_config(tmp_path):
    from rkbx_practice.config import save_value
    p = tmp_path / "config" / "config.json"
    p.parent.mkdir()
    p.write_text(json.dumps({"rekordbox": {"decks": 2}, "lights": {"esp32_port": 4210}}))
    save_value(p, ["lights", "latency_compensation_ms"], 85)
    cfg = load_config(p)
    assert cfg.lights.latency_compensation_ms == 85 and cfg.lights.esp32_port == 4210
    assert cfg.rekordbox.decks == 2 and cfg.source_path == p
    # se guarda aparte (config.local.json): config.json queda como en git y «git pull» no choca
    assert "latency_compensation_ms" not in p.read_text()
    assert json.loads((p.parent / "config.local.json").read_text())["lights"]["latency_compensation_ms"] == 85


def test_json_diff_and_deep_merge():
    from rkbx_practice.config import deep_merge, json_diff
    base = {"ui": {"theme": "system", "language": "es"}, "lights": {"esp32_port": 4210}}
    mine = {"ui": {"theme": "system", "language": "en", "light_view": True}, "lights": {"esp32_port": 4210}}
    d = json_diff(base, mine)
    assert d == {"ui": {"language": "en", "light_view": True}}
    assert deep_merge({"ui": {"theme": "neon", "language": "es"}}, d) == {
        "ui": {"theme": "neon", "language": "en", "light_view": True}}


def test_start_simulator_reuses_running_one(library, tmp_path):
    from rkbx_practice.library.anlz import BeatGridCache
    from rkbx_lights.manager import LightsManager
    from rkbx_lights.simulator import LightSimulator
    running = LightSimulator(udp_port=0, http_port=0)
    running.start()                                       # «lights simulate» ya abierto
    try:
        cfg = lights_app_config()
        cfg.lights.events_dir = str(tmp_path)
        cfg.lights.simulator_port = running.udp_addr[1]
        cfg.lights.simulator_http_port = running.http_addr[1]
        mgr = LightsManager(cfg, library, BeatGridCache())
        url = mgr.start_simulator()                       # antes: OSError y nada enviado
        assert mgr.external_simulator and str(running.http_addr[1]) in url
        assert ("127.0.0.1", running.udp_addr[1]) in mgr.sender.targets
        mgr.sender.send(LightCommand("flash", {}))
        for _ in range(50):
            if running.received:
                break
            time.sleep(0.02)
        assert running.received and running.received[0]["cmd"]["fx"] == "flash"
    finally:
        running.stop()


def test_paused_deck_with_fader_up_does_not_lead():
    eng, sent = make_engine()
    # Deck 2 con el fader arriba pero parado; deck 1 sonando con el fader a la mitad.
    for i in range(10):
        t = i * 0.02
        eng.update(snap(t, [deck(1, fader=0.5, track="A", pos=t),
                            deck(2, fader=1.0, track="B", pos=30.0, playing=False)]))
    assert eng.lead_deck == 1
    # Nada sonando (deck 1 también parado): reposo, aunque el fader 2 siga arriba.
    eng.update(snap(1.0, [deck(1, fader=0.5, track="A", pos=0.2, playing=False),
                          deck(2, fader=1.0, track="B", pos=30.0, playing=False)]))
    assert eng.lead_deck is None and "reposo" in eng.status


def test_minidrops_blackout_then_new_effect():
    from rkbx_lights.analysis import build_analysis
    grid = BeatGrid.uniform(128.0, n_beats=192)
    beat_s = 60 / 128
    low, mid, high = [], [], []
    for c in range(int(192 * beat_s * 150)):        # 150 columnas por segundo, sin desfase
        b = int(c / 150 / beat_s) + 1
        lo = 0.9
        if 1 <= b <= 32:
            lo = 0.5                                # intro
        if 63 <= b <= 64 or 125 <= b <= 128:
            lo = 0.05                               # minidrops: 2 y 4 beats sin bombo
        low.append(lo)
        mid.append(0.5)
        high.append(0.6)
    phrases = [Phrase(1, "Intro"), Phrase(33, "Chorus"), Phrase(97, "Chorus")]
    a = build_analysis(grid, phrases, {"low": low, "mid": mid, "high": high}, "PWV7")
    assert [(m.dip_start, m.returns) for m in a.minidrops] == [(63, 65), (125, 129)]
    ev = {e.beat: e for e in generate_show("1", "", a, {}).events}
    assert ev[63].fx == "off" and ev[125].fx == "off"                     # apagón en el hueco
    assert ev[65].fx == "chase" and ev[129].fx == "alternate"            # efecto distinto cada vez
    assert "Minidrop" in ev[65].label


def test_udp_sender_resolves_names_and_dedupes():
    calls = []

    def fake(host, port):
        calls.append(host)
        return {"rkbx-luces.local": "127.0.0.1"}.get(host)

    tx = UdpSender(["rkbx-luces.local", "127.0.0.1", "nope.local"], 4210, resolver=fake, background=False)
    assert set(calls) == {"rkbx-luces.local", "nope.local"}
    assert tx.targets == [("127.0.0.1", 4210)]          # misma IP: una sola vez
    assert "rkbx-luces.local=127.0.0.1:4210" in tx.describe()
    assert "nope.local (buscando…)" in tx.describe()
    tx.add_target("127.0.0.1", 4211)
    assert tx.targets == [("127.0.0.1", 4210), ("127.0.0.1", 4211)]
    tx.remove_target("127.0.0.1", 4211)
    assert tx.targets == [("127.0.0.1", 4210)]
    tx.close()


def test_udp_sender_unresolved_name_sends_nothing():
    tx = UdpSender("rkbx-luces.local", 4210, resolver=lambda h, p: None, background=False,
                   broadcast_fallback=False)
    assert tx.targets == []
    assert tx.send(LightCommand("flash", {})) is False
    tx.close()


def test_udp_sender_broadcasts_when_board_not_found():
    """Visto en real: la placa no aparecía y la tira no cambiaba → difusión a toda la red."""
    tx = UdpSender(["auto", "rkbx-luces.local", "192.168.4.1"], 4210, resolver=lambda h, p: None,
                   background=False, discoverer=lambda p: [], broadcasts=lambda: ["127.255.255.255"])
    assert ("127.255.255.255", 4210) in tx.targets and ("192.168.4.1", 4210) in tx.targets
    assert tx.missing_boards() == [0] and "difusión" in tx.describe()
    assert tx.send(LightCommand("flash", {})) is True
    # encontrada: ya sin difusión
    from rkbx_lights.discovery import BoardInfo
    tx._discoverer = lambda p: [BoardInfo("a1b2c3", "127.0.0.1")]
    tx.resolve_now()
    assert tx.targets == [("127.0.0.1", 4210), ("192.168.4.1", 4210)]
    # varias placas: el montaje de una placa perdida no se difunde (llegaría a las demás)
    tx.set_groups([["id:a1b2c3"], ["id:ffffff"]])
    assert tx.targets_for(1) == [] and ("127.255.255.255", 4210) in tx.targets_for("boards")
    tx.close()


def test_chained_buildups_use_one_prebuild_then_final_build():
    """Pedido del usuario: varias subidas seguidas → un «prebuild» que carga los LEDs hasta la
    última subida, que hace el «build»; luego pre-drop y apagón (3 beats por defecto)."""
    from rkbx_lights.analysis import build_analysis
    grid = BeatGrid.uniform(120.0, n_beats=160)
    phrases = [Phrase(1, "Intro"), Phrase(17, "Up"), Phrase(49, "Up"), Phrase(81, "Up"), Phrase(113, "Chorus")]
    a = build_analysis(grid, phrases, {}, "")
    assert [s.role for s in a.sections] == ["intro", "buildup", "buildup", "buildup", "drop"]
    ev = {e.beat: e for e in generate_show("1", "", a, {}).events}
    assert ev[17].fx == "prebuild" and ev[17].params["dur_ms"] == 32000     # 64 beats hasta la última subida
    assert 49 not in ev                                                     # sin builds repetidos
    assert ev[81].fx == "build" and ev[81].params["dur_ms"] == 12500        # build final hasta el pre-drop
    assert ev[106].fx == "strobe" and ev[110].fx == "off"                   # pre-drop y apagón (3 beats)
    assert ev[113].fx is not None and ev[113].fx != "off"                   # drop en movimiento


def test_up_down_up_is_not_a_prebuild_chain():
    """Pedido del usuario: Up → Down → Up no es una cadena; el prebuild solo con Up → Up → Chorus."""
    from rkbx_lights.analysis import build_analysis
    grid = BeatGrid.uniform(120.0, n_beats=160)
    phrases = [Phrase(1, "Intro"), Phrase(17, "Up"), Phrase(49, "Down"), Phrase(81, "Up"), Phrase(113, "Chorus")]
    a = build_analysis(grid, phrases, {}, "")
    ev = {e.beat: e for e in generate_show("1", "", a, {}).events}
    assert all(e.fx != "prebuild" for e in ev.values())
    assert ev[81].fx == "build" and ev[106].fx == "strobe" and ev[110].fx == "off"   # la última, completa
    # Up → Up sin drop detrás: tampoco es cadena
    phrases = [Phrase(1, "Intro"), Phrase(17, "Up"), Phrase(49, "Up"), Phrase(81, "Down"), Phrase(113, "Outro")]
    ev = {e.beat: e for e in generate_show("1", "", build_analysis(grid, phrases, {}, ""), {}).events}
    assert all(e.fx != "prebuild" for e in ev.values())


def test_layout_normalize_limits_and_old_format():
    from rkbx_lights.layout import StripLayout, normalize_layout, total_zones, zone_table
    old = normalize_layout({"strips": 3, "sections_per_strip": 3, "leds_per_section": 5})
    assert [(s.leds, s.segments, s.pin) for s in old] == [(15, 3, 25), (15, 3, 26), (15, 3, 27)]
    lay = normalize_layout({"strips": [{"leds": 20, "segments": 4}, {"leds": 2, "segments": 5},
                                       {"leds": 9999, "segments": 1}, {"leds": 10, "segments": 2}]})
    assert [(s.leds, s.segments) for s in lay] == [(20, 4), (2, 2), (1000, 1), (10, 2)]
    assert total_zones(lay) == 9
    assert zone_table([StripLayout(14, 3)]) == [(1, 1, 1, 4), (2, 1, 2, 5), (3, 1, 3, 5)]   # como el ESP32
    many = normalize_layout({"strips": [{"leds": 300, "segments": 8}] * 9})
    assert len(many) == 8 and total_zones(many) == 64                    # hasta 8 tiras


def test_layout_pins_are_valid_and_unique():
    from rkbx_lights.layout import SAFE_PINS, StripLayout, free_pins, needs_restart, normalize_layout
    lay = normalize_layout({"strips": [{"leds": 10, "segments": 1, "pin": 32},
                                       {"leds": 10, "segments": 1, "pin": 32},     # repetido
                                       {"leds": 10, "segments": 1, "pin": 2},      # pin de arranque: no
                                       {"leds": 10, "segments": 1}]})
    pins = [s.pin for s in lay]
    assert pins[0] == 32 and len(set(pins)) == 4 and all(p in SAFE_PINS for p in pins)
    assert pins[1] == 26 and pins[2] == 27 and pins[3] == 14             # los de fábrica de su posición
    assert 32 not in free_pins(lay, 1) and 32 in free_pins(lay, 0)
    assert not needs_restart(lay, [StripLayout(50, 4, s.pin) for s in lay])   # luces/partes: al momento
    assert needs_restart(lay, lay[:3])                                    # menos tiras: reinicia
    assert needs_restart(lay, [StripLayout(10, 1, 33)] + lay[1:])         # otro pin: reinicia


def test_expand_zones_with_free_layout():
    from rkbx_lights.commands import expand_zones
    from rkbx_lights.layout import StripLayout
    lay = [StripLayout(10, 2), StripLayout(20, 4), StripLayout(6, 3), StripLayout(8, 1)]
    assert expand_zones("strip:2", layout=lay) == [3, 4, 5, 6]
    assert expand_zones("section:3", layout=lay) == [5, 9]
    assert expand_zones("odd", layout=lay) == [1, 3, 5, 7, 9]
    assert expand_zones("all", layout=lay) == list(range(1, 11))


def test_set_layout_saves_config_and_sends_command(library, tmp_path):
    from rkbx_practice.library.anlz import BeatGridCache
    from rkbx_lights.layout import StripLayout
    from rkbx_lights.manager import LightsManager
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"lights": {"events_dir": str(tmp_path / "l")}}), encoding="utf-8")
    cfg = load_config(cfg_path)
    sent = []

    class Sender:
        def send(self, cmd):
            sent.append(cmd)
            return True

    mgr = LightsManager(cfg, library, BeatGridCache(), sender=Sender(), analyzer=lambda p: None)
    assert mgr.set_layout([StripLayout(20, 4), StripLayout(14, 3)]) is True
    assert sent[-1].fx == "layout"
    sent_strips = json.loads(sent[-1].to_json())["strips"]
    assert [(s["leds"], s["segments"], s["pin"]) for s in sent_strips] == [(20, 4, 25), (14, 3, 26)]
    assert sent_strips[0]["x"] == 0.5 and sent_strips[0]["len"] == 0.25        # 20 × 5 cm en sala de 4 m
    saved = json.loads((tmp_path / "config.local.json").read_text(encoding="utf-8"))
    assert {k: saved["lights"]["layout"]["strips"][0][k] for k in ("leds", "segments", "pin")} == {
        "leds": 20, "segments": 4, "pin": 25}
    assert saved["lights"]["layout"]["stage"] == {"width_m": 4.0, "depth_m": 3.0}
    original = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert original == {"lights": {"events_dir": str(tmp_path / "l")}}   # config.json no se toca
    assert load_config(cfg_path).lights.layout["strips"][0]["leds"] == 20
    assert [(s.leds, s.segments, s.pin) for s in mgr.layout] == [(20, 4, 25), (14, 3, 26)]


def test_set_brightness_sends_and_saves(library, tmp_path):
    from rkbx_practice.library.anlz import BeatGridCache
    from rkbx_lights.manager import LightsManager
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"lights": {"events_dir": str(tmp_path / "l")}}), encoding="utf-8")
    cfg = load_config(cfg_path)
    sent = []

    class Sender:
        def send(self, cmd):
            sent.append(cmd)
            return True

    mgr = LightsManager(cfg, library, BeatGridCache(), sender=Sender(), analyzer=lambda p: None)
    assert cfg.lights.brightness == 100
    assert mgr.set_brightness(30) is True
    assert json.loads(sent[-1].to_json()) == {"fx": "brightness", "level": 30, "flash": 100}
    assert load_config(cfg_path).lights.brightness == 30          # guardado en config.local.json
    mgr.set_brightness(250, save=False)
    assert json.loads(sent[-1].to_json())["level"] == 100          # se limita a 0-100
    # destellos (flash, strobe, golpe del drop): su propia intensidad, en el mismo comando
    assert mgr.set_flash_brightness(80) is True
    assert json.loads(sent[-1].to_json()) == {"fx": "brightness", "level": 100, "flash": 80}
    assert load_config(cfg_path).lights.flash_brightness == 80


def test_layout_change_resends_current_effect():
    """Tras cambiar el montaje (zonas vacías o ESP32 reiniciado) se vuelve a mandar el efecto actual."""
    sent = []
    show = LightShow("A", events=[LightEvent(1, "Intro", "structure", "wave", {"bpm": "live"})])
    eng = LightsEngine(LightsConfig(enabled=True), MixerConfig(), DetectionConfig(),
                       shows=lambda tid: show, grids=lambda p: GRID, send=sent.append,
                       track_bpm=lambda tid: 120.0)
    play(eng, 0.0, 3.0, pos0=0.0)
    waves = [c for c in sent if c.fx == "wave"]
    assert len(waves) == 1
    eng.resync()
    play(eng, 3.0, 3.5, pos0=3.0)
    assert len([c for c in sent if c.fx == "wave"]) == 2              # reenviado una sola vez más


def test_layout_geometry_defaults_and_points():
    from rkbx_lights.layout import normalize_layout, stage_points
    lay = normalize_layout({"strips": [{"leds": 14, "segments": 3},
                                       {"leds": 20, "segments": 2, "x": 0.8, "y": 0.2, "angle": 90,
                                        "reverse": True, "length_cm": 100}],
                            "stage": {"width_m": 5, "depth_m": 4}})
    assert (lay[0].x, round(lay[0].y, 3), lay[0].angle, lay[0].length_cm) == (0.5, 0.333, 0.0, 70.0)
    assert (lay[1].x, lay[1].y, lay[1].angle, lay[1].reverse) == (0.8, 0.2, 90.0, True)
    (ax, ay), (bx, by) = stage_points(lay[0], (5.0, 4.0))
    assert (round(ax, 2), round(bx, 2)) == (2.15, 2.85)                 # entrada a la izquierda
    (ax, ay), (bx, by) = stage_points(lay[1], (5.0, 4.0))
    assert round(ay, 2) == 1.3 and round(by, 2) == 0.3                  # vertical, entra por abajo


def test_simulator_gets_layout_with_stage_geometry():
    from rkbx_lights.simulator import _norm
    p = _norm({"strips": [{"leds": 20, "segments": 2, "x": 0.25, "angle": 180, "reverse": True}],
               "stage": {"width_m": 5, "depth_m": 2.5}})
    assert p["aspect"] == 0.5
    s = p["strips"][0]
    assert (s["x"], s["angle"], s["rev"], s["len"]) == (0.25, 180.0, True, 0.2)   # 100 cm / 5 m


def test_shapes_match_firmware_geometry():
    """Mismos puntos que el firmware (esp32/test_host/test_core.cpp, «formas»)."""
    import math
    from rkbx_lights.layout import StripLayout, shape_local, strip_path
    circ = StripLayout(40, 4, shape="circle")
    r = 0.6 / (2 * math.pi)
    for t, (u, v) in ((0.0, (0, r)), (0.25, (-r, 0)), (0.5, (0, -r))):
        cu, cv = shape_local(circ, t, 0.6)
        assert abs(cu - u) < 1e-6 and abs(cv - v) < 1e-6
    arc = StripLayout(20, 2, shape="arc")                       # 180° por defecto, hacia arriba
    assert shape_local(arc, 0.5, 0.6)[1] < shape_local(arc, 0.0, 0.6)[1]
    ele = StripLayout(20, 2, shape="corner")                    # esquina en L (90°) centrada
    assert [round(x, 4) for x in shape_local(ele, 0.0, 1.0)] == [-0.25, -0.25]
    assert [round(x, 4) for x in shape_local(ele, 1.0, 1.0)] == [0.25, 0.25]
    box = StripLayout(20, 4, shape="rect")                      # marco 0,4 × 0,2
    assert [round(x, 4) for x in shape_local(box, 0.0, 1.2)] == [-0.2, -0.1]
    assert [round(x, 4) for x in shape_local(box, 0.5, 1.2)] == [0.2, 0.1]
    rev = StripLayout(20, 4, shape="rect", reverse=True)
    assert [round(x, 4) for x in shape_local(rev, 1.0, 1.2)] == [-0.2, -0.1]
    # dibujo: la esquina y el marco se dibujan por sus vértices
    ele = StripLayout(20, 2, x=0.5, y=0.5, length_cm=100, shape="corner")
    assert len(strip_path(ele, (4.0, 3.0))) == 3
    assert len(strip_path(StripLayout(20, 4, x=0.5, y=0.5, length_cm=120, shape="rect"), (4.0, 3.0))) == 5


def test_shape_saved_and_sent_in_layout():
    from rkbx_lights.layout import layout_command, layout_to_config, normalize_layout
    lay = normalize_layout({"strips": [{"leds": 20, "segments": 2, "shape": "arc", "bend": -90},
                                       {"leds": 14, "segments": 3, "shape": "nope"}]})
    assert (lay[0].shape, lay[0].bend_deg, lay[1].shape) == ("arc", -90.0, "line")
    assert normalize_layout(layout_to_config(lay)) == lay
    p = layout_command(lay, (4.0, 3.0)).params["strips"]
    assert p[0]["shape"] == "arc" and p[0]["bend"] == -90.0 and "shape" not in p[1]


def test_several_boards_group_strips_and_number_zones():
    from rkbx_lights.layout import (board_commands, controllers_from, layout_to_config,
                                             needs_restart, normalize_layout)
    raw = {"controllers": [{"name": "Cabina"}, {"name": "Pared", "address": "192.168.1.60"}],
           "strips": [{"leds": 9, "segments": 3, "controller": 1, "pin": 25},
                      {"leds": 14, "segments": 3}, {"leds": 14, "segments": 2, "controller": 0},
                      {"leds": 6, "segments": 1, "controller": 7}]}       # placa que no existe → la 1
    ctls = controllers_from(raw, ["rkbx-luces.local"])
    assert [c.name for c in ctls] == ["Cabina", "Pared"]
    assert ctls[0].address == ["rkbx-luces.local"] and ctls[1].address == ["192.168.1.60"]
    lay = normalize_layout(raw)
    assert [(s.controller, s.segments) for s in lay] == [(0, 3), (0, 2), (0, 1), (1, 3)]
    assert [s.pin for s in lay] == [25, 26, 27, 25]          # cada placa con sus pines
    cmds = dict(board_commands(lay, (4.0, 3.0), 2))
    b1, b2 = cmds[0].params, cmds[1].params
    assert len(b1["strips"]) == 3 and b1["zone0"] == 0 and len(b2["strips"]) == 1 and b2["zone0"] == 6
    assert b2["segs"] == [3, 2, 1, 3] and len(b2["cx"]) == 9 and all(0 <= x <= 1000 for x in b2["cx"])
    assert dict(board_commands(lay, (4.0, 3.0), 1))[0].params.get("zone0") is None   # una placa
    # pasar una tira a otra placa obliga a reiniciar
    from dataclasses import replace
    moved = normalize_layout(layout_to_config(lay[:2] + [replace(lay[2], controller=1)] + lay[3:],
                                              controllers=ctls))
    assert needs_restart(lay, moved)
    cfg = layout_to_config(lay, controllers=ctls)
    assert cfg["controllers"] == [{"name": "Cabina", "address": ["rkbx-luces.local"]},
                                  {"name": "Pared", "address": ["192.168.1.60"]}]


def test_udp_sender_groups_send_layout_to_each_board():
    import socket
    from rkbx_lights.commands import LightCommand
    from rkbx_lights.udp import UdpSender
    socks = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(3)]
    for s in socks:
        s.bind(("127.0.0.1", 0))
        s.settimeout(1.0)
    ports = [s.getsockname()[1] for s in socks]
    # mismo puerto para todas las placas en real; aquí, una IP de bucle distinta por placa
    tx = UdpSender("127.0.0.1", ports[0], background=False)
    tx.set_groups([["127.0.0.1"], ["127.0.0.2"]])
    assert tx.targets_for(0) == [("127.0.0.1", ports[0])] and tx.targets_for(1) == [("127.0.0.2", ports[0])]
    tx.add_target("127.0.0.1", ports[2])
    assert tx.targets_for("extra") == [("127.0.0.1", ports[2])]
    assert tx.send(LightCommand("flash"), group="extra")
    assert socks[2].recvfrom(2048)[0].startswith(b'{"fx":"flash"')
    assert ("127.0.0.1", ports[2]) in tx.targets and len(tx.targets) == 3
    assert " | " in tx.describe()
    for s in socks:
        s.close()
    tx.close()


def test_manager_sends_each_board_its_strips(library, tmp_path):
    from rkbx_practice.library.anlz import BeatGridCache
    from rkbx_lights.layout import Controller, StripLayout
    from rkbx_lights.manager import LightsManager
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"lights": {"events_dir": str(tmp_path / "l")}}), encoding="utf-8")
    cfg = load_config(cfg_path)
    sent = []

    class Sender:
        groups = [[]]

        def send(self, cmd, group=None):
            sent.append((group, cmd))
            return True

        def set_groups(self, groups):
            self.groups = groups

    mgr = LightsManager(cfg, library, BeatGridCache(), sender=Sender(), analyzer=lambda p: None)
    ctls = [Controller("A", ["a.local"]), Controller("B", ["b.local"])]
    assert mgr.set_layout([StripLayout(14, 3, controller=1), StripLayout(14, 3)], save=True, controllers=ctls)
    assert mgr.sender.groups == [["a.local"], ["b.local"]]
    layouts = [(g, c.params) for g, c in sent if c.fx == "layout"]
    assert [g for g, _ in layouts] == [0, 1, "extra"]
    assert layouts[1][1]["zone0"] == 3 and len(layouts[2][1]["strips"]) == 2      # simulador: todo
    assert [c.name for c in mgr.controllers] == ["A", "B"]
    saved = json.loads((tmp_path / "config.local.json").read_text(encoding="utf-8"))
    assert saved["lights"]["layout"]["strips"][1]["controller"] == 1


def test_board_position_on_stage_is_saved():
    from rkbx_lights.layout import Controller, controllers_from, layout_to_config, normalize_layout
    ctls = [Controller("Cabina", ["rkbx-luces.local", "192.168.4.1"], 0.1, 0.9), Controller("Pared", ["b.local"])]
    cfg = layout_to_config(normalize_layout({}), controllers=ctls)
    assert cfg["controllers"][0] == {"name": "Cabina", "x": 0.1, "y": 0.9}
    back = controllers_from(cfg)
    assert back[0].position(0, 2) == (0.1, 0.9)
    assert back[1].position(1, 2) == (2 / 3, 0.92)            # sin posición: en fila abajo


def test_align_offsets():
    from rkbx_lights.layout import align_offsets as _align

    def align_offsets(b, mode, stage):                       # redondeado (decimales de coma flotante)
        return [(round(x, 6) + 0.0, round(y, 6) + 0.0) for x, y in _align(b, mode, stage)]
    boxes = [(0.5, 1.0, 1.5, 1.2), (2.0, 0.4, 2.4, 2.0)]
    assert align_offsets(boxes, "top", (4, 3)) == ([(0, -0.6), (0, 0)])
    assert align_offsets(boxes, "bottom", (4, 3)) == ([(0, 0.8), (0, 0)])
    assert align_offsets(boxes, "left", (4, 3)) == ([(0, 0), (-1.5, 0)])
    assert align_offsets(boxes, "right", (4, 3)) == ([(0.9, 0), (0, 0)])
    dx = [round(x, 6) for x, _ in align_offsets(boxes, "hcenter", (4, 3))]
    assert dx == [0.45, -0.75]                             # centro común: 1,45
    assert align_offsets([(0.5, 1.0, 1.5, 1.2)], "bottom", (4, 3))[0][1] == (3 - 1.2)   # contra la pared
    assert align_offsets([], "top", (4, 3)) == []


def test_stage_objects_saved_and_kept(library, tmp_path):
    from rkbx_practice.library.anlz import BeatGridCache
    from rkbx_lights.layout import StageObject, layout_to_config, normalize_layout, stage_objects
    from rkbx_lights.manager import LightsManager
    from rkbx_lights.simulator import _norm
    booth = StageObject("booth", 0.5, 0.2, 90)
    assert booth.size == (1.6, 0.7)
    xs = [round(x, 3) for x, _ in booth.corners((4.0, 3.0))]
    assert min(xs) == round(2.0 - 0.35, 3) and max(xs) == round(2.0 + 0.35, 3)   # girada 90°
    raw = layout_to_config(normalize_layout({}), objects=[booth, StageObject("speaker", 0.1, 0.9, width_m=0.5)])
    raw["objects"].append({"kind": "nave", "x": 0.5})                                  # desconocido: fuera
    objs = stage_objects(raw)
    assert [o.kind for o in objs] == ["booth", "speaker"] and objs[1].size == (0.5, 0.4)
    assert [o["kind"] for o in _norm(raw)["objects"]] == ["booth", "speaker"]
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"lights": {"events_dir": str(tmp_path / "l"), "layout": raw}}), encoding="utf-8")
    cfg = load_config(cfg_path)

    class Sender:
        def send(self, cmd):
            return True

    mgr = LightsManager(cfg, library, BeatGridCache(), sender=Sender(), analyzer=lambda p: None)
    mgr.set_layout(mgr.layout, save=False)                     # otras ventanas no los pierden
    assert [o.kind for o in mgr.objects] == ["booth", "speaker"]


def test_room_grows_to_fit():
    from rkbx_lights.layout import room_to_fit
    assert room_to_fit([(0.5, 0.5, 3.0, 2.0)], (4.0, 3.0)) is None              # cabe
    assert room_to_fit([(0.5, 0.5, 5.0, 2.0)], (4.0, 3.0)) == (0.0, 0.0, 5.2, 3.0)   # por la derecha
    dx, dy, w, d = room_to_fit([(-1.0, 0.5, 3.0, 3.5)], (4.0, 3.0))               # izquierda y abajo
    assert (round(dx, 3), dy, w, d) == (1.2, 0.0, 5.2, 3.7)
    assert room_to_fit([], (4.0, 3.0)) is None


def test_discover_boards_and_send_by_id():
    import socket
    import threading
    from rkbx_lights.commands import LightCommand
    from rkbx_lights.discovery import BoardInfo, discover, parse_reply
    from rkbx_lights.layout import Controller, controller_targets
    from rkbx_lights.udp import UdpSender
    # una «placa» de mentira que responde a hello como el firmware
    board = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    board.bind(("127.0.0.1", 0))
    board.settimeout(2.0)
    port = board.getsockname()[1]

    def answer():
        data, addr = board.recvfrom(256)
        if b'"hello"' in data:
            board.sendto(b'{"rkbx":"luces","id":"A1B2C3","host":"rkbx-luces-a1b2c3.local",'
                         b'"ip":"127.0.0.1","strips":3,"zones":9,"zone0":0,"ap":false}', addr)
    t = threading.Thread(target=answer)
    t.start()
    found = discover(port, timeout=1.0, targets=["127.0.0.1"])
    t.join()
    board.close()
    assert found == [BoardInfo("a1b2c3", "127.0.0.1", "rkbx-luces-a1b2c3.local", 3, 9, False)]
    assert parse_reply(b"basura", "1.2.3.4") is None
    m = parse_reply(b'{"rkbx":"luces","id":"0a0b0c","ip":"192.168.4.1","ap":true,"net":"master"}', "x")
    c = parse_reply(b'{"rkbx":"luces","id":"0d0e0f","ip":"192.168.4.2","ap":false,"net":"client"}', "x")
    assert (m.net, m.access_point, c.net) == ("master", True, "client")
    assert parse_reply(b'{"rkbx":"luces","id":"ff0011","ip":"0.0.0.0"}', "10.0.0.7").ip == "10.0.0.7"
    # envío por identificador (aunque cambie la IP) y «auto» con una sola placa
    assert controller_targets([Controller("A", ["rkbx-luces.local"])]) == [["auto", "rkbx-luces.local"]]
    two = [Controller("A", [], board_id="a1b2c3"), Controller("B", ["192.168.1.9"])]
    assert controller_targets(two) == [["id:a1b2c3"], ["192.168.1.9"]]
    boards = [BoardInfo("a1b2c3", "127.0.0.1"), BoardInfo("ffeedd", "127.0.0.2")]
    tx = UdpSender("x", 4210, background=False, groups=controller_targets(two),
                   discoverer=lambda p: boards, resolver=lambda h, p: None)
    assert tx.targets_for(0) == [("127.0.0.1", 4210)] and tx.targets_for(1) == [("192.168.1.9", 4210)]
    tx.broadcast_fallback = False
    tx.set_groups([["auto"]])                        # dos placas respondiendo: «auto» no adivina
    assert tx.targets == []
    assert tx.send(LightCommand("flash")) is False
    tx.close()


def test_found_boards_are_assigned_to_app_boards():
    from rkbx_lights.layout import NEW_BOARD, Controller, apply_assignment, suggest_assignment
    ctls = [Controller("Cabina", ["rkbx-luces.local"]), Controller("Pared", [], board_id="bbbbbb")]
    ids = ["aaaaaa", "bbbbbb", "cccccc"]
    sug = suggest_assignment(ctls, ids)
    assert sug == [0, 1, NEW_BOARD]                 # la ya enlazada se queda; la libre, a la placa 1
    out = apply_assignment(ctls, list(zip(ids, sug)))
    assert [(c.name, c.board_id) for c in out] == [("Cabina", "aaaaaa"), ("Pared", "bbbbbb"), ("Placa 3", "cccccc")]
    # mover un identificador a otra placa lo quita de la anterior
    out2 = apply_assignment(out, [("aaaaaa", 1)])
    assert [c.board_id for c in out2] == [None, "aaaaaa", "cccccc"]
    full = [Controller(f"P{i}", [], board_id=f"{i:06d}") for i in range(4)]
    assert suggest_assignment(full, ["zzzzzz"]) == [None]                 # ya hay 4 placas


def test_simulator_test_buttons_also_go_to_the_lights():
    import urllib.request
    from rkbx_lights.simulator import LightSimulator
    sim = LightSimulator(udp_port=0, http_port=0)
    sent = []
    sim.forward = lambda cmd: sent.append(cmd) or True
    sim.start()
    try:
        req = urllib.request.Request(sim.url + "send", data=b'{"fx":"flash","color":"rojo"}',
                                     headers={"Content-Type": "application/json"})
        body = json.loads(urllib.request.urlopen(req, timeout=5).read())
        assert body == {"forwarded": True}
        assert sent == [{"fx": "flash", "color": "rojo"}]
        assert sim.received[-1]["forwarded"] is True and sim.received[-1]["origin"] == "prueba"
    finally:
        sim.stop()


def test_forward_to_boards_skips_the_simulator():
    from rkbx_lights.commands import LightCommand
    from rkbx_lights.udp import UdpSender
    tx = UdpSender("127.0.0.1", 4210, background=False, groups=[["127.0.0.1"], ["127.0.0.2"]])
    tx.add_target("127.0.0.1", 4211)
    assert tx.targets_for("boards") == [("127.0.0.1", 4210), ("127.0.0.2", 4210)]
    assert ("127.0.0.1", 4211) in tx.targets
    assert tx.send(LightCommand("off"), group="boards")
    tx.close()


def test_parse_position_bar_beat_and_time():
    """Posiciones como las escribe el usuario: «93», «93.2» (compás.tiempo) o «2:31.4»."""
    a = techno_analysis()                      # 120 BPM, 4/4, desde 0 s: beat n en (n-1)·0,5 s
    assert a.parse_position("1") == 1 and a.parse_position("1.1") == 1
    assert a.parse_position("2") == 5 and a.parse_position("2.3") == 7
    assert a.parse_position("40.4") == 160 and a.bar_beat(160) == "40.4"
    assert a.parse_position("0:02") == 5                   # 2 s = beat 5
    assert a.parse_position("1:00,2") == 121
    for bad in ("", "abc", "2.5", "2.0", "999", "1.2.3", "-1"):
        assert a.parse_position(bad) is None, bad


def stab_analysis(hit_beats, low_in_up=0.05):
    """Tema techno con golpes secos (stabs) en la subida (Up, beats 129-160): en esos beats un
    pico alto al caer el beat que se apaga en seguida, como en la captura del usuario."""
    from rkbx_lights.analysis import build_analysis
    cols = techno_samples()
    for beat in hit_beats:
        c0 = (beat - 1) * 75                   # 75 columnas por beat
        for k in range(14):                    # ~90 ms de golpe
            for band in ("mid", "high"):
                cols[band][c0 + k] = 1.0
    grid = BeatGrid.uniform(120.0, n_beats=256)
    phrases = [Phrase(a, label) for label, a, *_ in TECHNO]
    return build_analysis(grid, phrases, cols, "PWV7")


def test_detect_hits_in_buildup():
    """Golpes sueltos en una subida sin bombo: se encuentran; sin golpes, ninguno."""
    assert techno_analysis().hits == []                       # la subida normal no tiene golpes
    a = stab_analysis([133, 135, 136, 139])
    assert [h.beat for h in a.hits] == [133, 135, 136, 139]
    # En una parte con bombo (Chorus) los golpes no cuentan: cada beat ya es un pico.
    assert stab_analysis([40, 44]).hits == []



def test_hits_ignore_rhythm_in_buildup():
    """Visto por el usuario («detecta demasiado»): una caja o charles en cada beat de la subida no
    son golpes sueltos, aunque cada uno sea un pico seco; tampoco un pico flojo."""
    from rkbx_lights.analysis import build_analysis
    cols = techno_samples()
    for beat in range(129, 161):                 # caja seca en todos los beats de la subida
        c0 = (beat - 1) * 75
        for k in range(10):
            cols["high"][c0 + k] = 0.9
    a = build_analysis(BeatGrid.uniform(120.0, n_beats=256), [Phrase(x, l) for l, x, *_ in TECHNO], cols, "PWV7")
    assert a.hits == []
    weak = stab_analysis([])
    cols2 = techno_samples()
    for k in range(14):                          # pico que apenas destaca
        cols2["high"][(133 - 1) * 75 + k] = 0.55
    a2 = build_analysis(BeatGrid.uniform(120.0, n_beats=256), [Phrase(x, l) for l, x, *_ in TECHNO], cols2, "PWV7")
    assert weak.hits == [] and a2.hits == []


def test_hits_generate_blackout_flash_and_restore():
    a = stab_analysis([133, 135, 136, 139])
    show = generate_show("1", "", a)
    ev = {e.beat: e for e in show.events}
    assert ev[132].fx == "off"                                  # apagón el beat antes
    assert all(ev[b].fx == "flash" for b in (133, 135, 136, 139))
    assert ev[140].fx == "build" and 0 < ev[140].params["dur_ms"] < ev[129].params["dur_ms"]  # vuelve la subida
    # No pisan el pre-drop ni el apagón antes del drop (beats 154-160).
    late = stab_analysis([156, 159])
    ev2 = {e.beat: e for e in generate_show("1", "", late).events}
    assert ev2[154].fx == "strobe" and ev2[158].fx == "off" and 156 not in ev2 and 159 not in ev2


def test_learn_hit_params_from_manual_points():
    """«Ahora no detecto ninguno, hay 4, mira mis puntos manuales»: con golpes más flojos que los
    umbrales, aprender de los marcados hace que se encuentren (y no todo lo demás)."""
    from rkbx_lights.analysis import build_analysis
    from rkbx_lights.structure import detect_hits, learn_hit_params
    cols = techno_samples()
    for beat in (130, 132, 135, 137):            # golpes flojos (pico 0,65: por debajo de 0,75)
        for k in range(14):
            cols["high"][(beat - 1) * 75 + k] = 0.65
    a = build_analysis(BeatGrid.uniform(120.0, n_beats=256), [Phrase(x, l) for l, x, *_ in TECHNO], cols, "PWV7")
    assert a.hits == []
    learned = learn_hit_params(a, [130, 132, 135, 137])
    found = [h.beat for h in detect_hits(a, learned)]
    assert {130, 132, 135, 137} <= set(found) and len(found) <= 6


def test_cli_lights_hits_learn(tmp_path, monkeypatch):
    from rkbx_practice import cli
    cfg_path = tmp_path / "config" / "config.json"
    cfg_path.parent.mkdir()
    cfg_path.write_text(json.dumps({"lights": {"events_dir": str(tmp_path / "lights")}}))
    store = ShowStore(tmp_path / "lights")
    store.save(LightShow("1001", events=[LightEvent(b, "golpe", "manual", "flash", {}) for b in (133, 136)]))
    import rkbx_lights.manager as M
    lib_json = str(Path(__file__).parent / "fixtures" / "library.json")
    args = ["--config", str(cfg_path), "--library-json", lib_json, "lights", "hits", "1001", "--learn"]
    # Puntos sin golpe debajo: no se aprende nada (no se dejan los umbrales por los suelos).
    monkeypatch.setattr(M.LightsManager, "analyze", lambda self, t: stab_analysis([]))
    with pytest.raises(SystemExit):
        cli.main(args)
    assert not (tmp_path / "config" / "config.local.json").exists()
    monkeypatch.setattr(M.LightsManager, "analyze", lambda self, t: stab_analysis([133, 136]))
    assert cli.main(args) == 0
    saved = json.loads((tmp_path / "config" / "config.local.json").read_text())
    assert "min_peak" in saved["lights"]["hit_detection"]


def test_regenerating_outdated_file_keeps_a_backup(library, tmp_path):
    """Al regenerar un archivo antiguo se guarda una copia (por si había eventos generados cambiados
    a mano, que antes no se marcaban como «a mano»)."""
    from rkbx_practice.library.anlz import BeatGridCache
    from rkbx_lights.manager import LightsManager
    cfg = lights_app_config()
    cfg.lights.events_dir = str(tmp_path)
    old = {"format_version": 10, "track_id": "1001",
           "events": [{"beat": 133, "label": "Up", "source": "structure", "fx": "flash", "params": {}}]}
    (tmp_path / "1001.json").write_text(json.dumps(old))

    class Sender:
        def send(self, cmd):
            pass

    mgr = LightsManager(cfg, library, BeatGridCache(), sender=Sender(), analyzer=lambda p: techno_analysis())
    assert mgr.load_or_generate(library.track("1001")).format_version == FORMAT_VERSION
    backups = mgr.store.backups("1001")
    assert len(backups) == 1 and backups[0].events[0].beat == 133


def test_cli_lights_hits_dump(tmp_path, monkeypatch, capsys):
    from rkbx_practice import cli
    import rkbx_lights.manager as M
    cfg_path = tmp_path / "config" / "config.json"
    cfg_path.parent.mkdir()
    cfg_path.write_text(json.dumps({"lights": {"events_dir": str(tmp_path / "lights")}}))
    monkeypatch.setattr(M.LightsManager, "analyze", lambda self, t: stab_analysis([133]))
    lib_json = str(Path(__file__).parent / "fixtures" / "library.json")
    assert cli.main(["--config", str(cfg_path), "--library-json", lib_json, "lights", "hits", "1001",
                     "--beats", "34.1", "--dump", "33-34"]) == 0
    out = capsys.readouterr().out
    assert "×secc" in out and "✋   34.1" in out and "33.4" in out
