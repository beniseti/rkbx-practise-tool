"""Asistente de offsets: TRIM, COLOR y Beat FX (DDJ-FLX4) contra un "Rekordbox" simulado."""

import json
import re

from tests.test_offset_detect import BASE, HEAP, MOD_SIZE, FakeRekordbox, ScriptedConsole
from rkbx_practice.offset_detect.memscan import FakeProcessMemory
from rkbx_practice.offset_detect.wizard import expand_fields, parse_beat, recheck, run, watch

BEAT_FX = {"Delay": 0, "Echo": 1, "Reverb": 4, "Spiral": 7}
BEATS = {"1/2": 0.5, "1": 1.0, "2": 2.0, "3/4": 0.75}
CHANNELS = {"1": 0, "2": 1, "MASTER": 2}
COLOR_FX = {"FILTER": 3, "ECHO": 0, "PITCH": 2, "NOISE": 1}


class FxRekordbox(FakeRekordbox):
    """Añade TRIM y COLOR (tablas globales f64, como faders/EQ en 7.2.3) y los Beat FX."""

    def __init__(self, seed=0, beat_index=False):
        self.fx = {"gain": {1: 0.5, 2: 0.5}, "color": {1: 0.5, 2: 0.5}, "on": 0, "type": "Delay",
                   "beat": "1", "channel": "1", "level": 0.5, "color_type": "FILTER"}
        self.beat_index = beat_index
        super().__init__(seed)

    def flush(self):
        super().flush()
        if not hasattr(self, "fx"):
            return
        m, fx = self.m, self.fx
        for n in (1, 2):
            m.write_f64(BASE + 0x7100 + 8 * (n - 1), fx["gain"][n])
            m.write_f64(BASE + 0x7200 + 8 * (n - 1), fx["color"][n])
        # Como en 7.3.0: también un «último knob COLOR tocado» (antes en la memoria que los buenos).
        m.write_f64(BASE + 0x71f0, fx.get("last_color", 0.5))
        # Y como en 7.3: un valor que sigue al deck 1 y al 2 (el último que se movió de verdad).
        m.write_f64(BASE + 0x71e8, fx.get("moved_color", 0.5))
        m.write(HEAP + 0x70, bytes([fx["on"]]))
        m.write(BASE + 0x7300, BEAT_FX[fx["type"]].to_bytes(4, "little"))      # i32
        m.write_f32(HEAP + 0x74, BEATS[fx["beat"]])                            # beat en coma flotante
        if self.beat_index:
            m.write(BASE + 0x7310, bytes([list(BEATS).index(fx["beat"])]))     # y un índice u8
        m.write(BASE + 0x7320, bytes([CHANNELS[fx["channel"]]]))
        m.write_f64(BASE + 0x7400, fx["level"])
        m.write(BASE + 0x7330, COLOR_FX[fx["color_type"]].to_bytes(4, "little"))


class FxConsole(ScriptedConsole):
    def __init__(self, rb, more=()):
        super().__init__(rb)
        self.more = list(more)          # opciones que el "usuario" nombra al final
        self.typed = iter(["FILTER", "ECHO", "PITCH"])
        self.asked = []

    def action(self, text):
        rb, t = self.rb, text.lower()
        fx = rb.fx
        pos = 0.0 if ("mínimo" in t or "izquierda" in t) else 1.0 if ("máximo" in t or "derecha" in t) else 0.5
        name = re.search(r"«(.+?)»", text)
        name = name.group(1) if name else None
        if "level/depth" in t:
            fx["level"] = pos
        elif "trim" in t:
            fx["gain"][self._deck(t)] = pos
        elif "knob color" in t and "después" in t:
            # Los dos decks a la vez: «primero el del deck A a X y DESPUÉS el del deck B a Y».
            parts = re.findall(r"deck (\d)[^,]*?(izquierda|derecha|centro)", t)
            for d, where in parts:
                new = {"izquierda": 0.0, "derecha": 1.0}.get(where, 0.5)
                if new != fx["color"][int(d)]:
                    fx["moved_color"] = new
                fx["color"][int(d)] = new
                fx["last_color"] = fx["color"][int(d)]
                rb.flush()
        elif "knob color" in t:
            fx["color"][self._deck(t)] = pos
            fx["last_color"] = pos
        elif "on/off" in t:
            fx["on"] = 1 if "enciende" in t else 0
        elif "el beat «" in t:
            fx["beat"] = name
        elif "el canal «" in t:
            fx["channel"] = name
        elif "beat fx «" in t:
            fx["type"] = name
        elif "sound color fx «" in t:
            fx["color_type"] = name
        else:
            return super().action(text)
        rb.flush()

    def ask(self, text):
        self.asked.append(text)
        if "SOUND COLOR FX DISTINTO" in text:
            name = next(self.typed)
            self.rb.fx["color_type"] = name
            self.rb.flush()
            return name
        if not self.more:
            return ""
        name = self.more.pop(0)
        if "otro efecto" in text:
            self.rb.fx["type"] = name
        elif "otro beat" in text:
            self.rb.fx["beat"] = name
        self.rb.flush()
        return name


def _run(tmp_path, fields, decks=(1,), seed=20, **kw):
    rb = FxRekordbox(seed=seed, **{k: v for k, v in kw.items() if k == "beat_index"})
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = FxConsole(rb, more=kw.get("more", ()))
    out = run(mem, "7.2.3", list(decks), fields, console, tmp_path)
    return rb, mem, console, json.loads(out.read_text())


def test_expand_fields_groups():
    assert expand_fields(["beat_fx"]) == ["beat_fx_on", "beat_fx_type", "beat_fx_beat",
                                          "beat_fx_channel", "beat_fx_level"]
    assert expand_fields(["gain", "sound_color_fx", "color_fx"]) == ["gain", "color_fx", "color_fx_type"]
    assert parse_beat("1/2") == 0.5 and parse_beat("4") == 4.0 and parse_beat("MASTER") is None


def test_gain_and_color_knobs(tmp_path):
    _rb, _mem, console, data = _run(tmp_path, ["gain", "color_fx"], decks=(1, 2))
    for deck, off in ((1, 0), (2, 8)):
        gain = data["decks"][str(deck)]["gain"]
        color = data["decks"][str(deck)]["color_fx"]
        assert gain == {"chain": [hex(0x7100 + off)], "type": "f64", "map": [0.0, 1.0]}
        assert color == {"chain": [hex(0x7200 + off)], "type": "f64", "map": [0.0, 1.0]}
    assert any("[GLOBAL, estable]" in line for line in console.log)


def test_beat_fx_on_flag(tmp_path):
    rb, mem, console, data = _run(tmp_path, ["beat_fx_on", "beat_fx_level"])
    assert data["global"]["beat_fx_on"] == {"chain": ["0x5000", "0x70"], "type": "bool"}
    assert data["global"]["beat_fx_level"]["chain"] == ["0x7400"]
    # Tras "reiniciar", la cadena sigue funcionando.
    recheck(console, mem, "7.2.3", tmp_path, ["beat_fx_on"], None)
    data = json.loads((tmp_path / "7.2.3.json").read_text())
    assert data["global"]["beat_fx_on"]["chain"] == ["0x5000", "0x70"]


def test_beat_fx_type_enum_with_labels(tmp_path):
    rb, mem, console, data = _run(tmp_path, ["beat_fx_type"], more=["Spiral"])
    spec = data["global"]["beat_fx_type"]
    assert spec["chain"] == ["0x7300"] and spec["type"] == "u8"
    assert spec["labels"] == {"0": "Delay", "1": "Echo", "4": "Reverb", "7": "Spiral"}
    assert any("otro efecto" in a for a in console.asked)

    # --recheck: se eligen opciones con nombre y la cadena sigue (con sus labels).
    recheck(console, mem, "7.2.3", tmp_path, ["beat_fx_type"], None)
    spec = json.loads((tmp_path / "7.2.3.json").read_text())["global"]["beat_fx_type"]
    assert spec["chain"] == ["0x7300"] and spec["labels"]["7"] == "Spiral"


def test_beat_fx_beat_float_or_index(tmp_path):
    _rb, _mem, _c, data = _run(tmp_path / "a", ["beat_fx_beat"])
    spec = data["global"]["beat_fx_beat"]
    assert spec == {"chain": ["0x5000", "0x74"], "type": "f32"}       # solo el beat en float: sin labels

    _rb, _mem, _c, data = _run(tmp_path / "b", ["beat_fx_beat"], beat_index=True, more=["3/4"])
    spec = data["global"]["beat_fx_beat"]
    assert spec["chain"] == ["0x7310"] and spec["type"] == "u8"        # el índice entero va primero
    assert spec["labels"] == {"0": "1/2", "1": "1", "2": "2", "3": "3/4"}


def test_channel_and_typed_color_fx(tmp_path):
    rb, mem, console, data = _run(tmp_path, ["beat_fx_channel", "color_fx_type"])
    assert data["global"]["beat_fx_channel"]["labels"] == {"0": "1", "1": "2", "2": "MASTER"}
    spec = data["global"]["color_fx_type"]
    assert spec["chain"] == ["0x7330"]
    assert spec["labels"] == {"3": "FILTER", "0": "ECHO", "2": "PITCH"}
    recheck(console, mem, "7.2.3", tmp_path, ["color_fx_type", "beat_fx_channel"], None)
    data = json.loads((tmp_path / "7.2.3.json").read_text())
    assert data["global"]["color_fx_type"]["chain"] == ["0x7330"]
    assert data["global"]["beat_fx_channel"]["chain"] == ["0x7320"]


def test_watch_integer_type():
    rb = FxRekordbox(seed=21)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = FxConsole(rb)
    calls = {"n": 0}
    orig = mem.read

    def read(a, n):
        calls["n"] += 1
        if calls["n"] == 2:
            rb.fx["channel"] = "MASTER"
            rb.flush()
        return orig(a, n)

    mem.read = read
    watch(console, mem, 0x7300, 0x7340, dtype="u8", interval=0, iterations=2)
    assert any("módulo+0x7320: 0 → 2" in line for line in console.log)


def test_nearby_version_for_global_fields(tmp_path):
    """Los datos globales (Beat FX ON y LEVEL) también prueban primero la dirección de la versión
    cercana; si no está en ese archivo, se buscan como siempre."""
    rb, mem, _console, data = _run(tmp_path, ["beat_fx_on", "beat_fx_level"])
    (tmp_path / "7.2.3.json").rename(tmp_path / "7.2.1.json")
    console = FxConsole(rb)
    out = run(mem, "7.2.4", [], [], console, tmp_path, plan=[("beat_fx_on", None), ("beat_fx_level", None)])
    new = json.loads(out.read_text())["global"]
    assert new["beat_fx_on"]["chain"] == data["global"]["beat_fx_on"]["chain"]
    assert new["beat_fx_level"]["chain"] == data["global"]["beat_fx_level"]["chain"]
    assert sum("vale la de Rekordbox 7.2.1" in line for line in console.log) == 2


def test_color_knobs_of_two_decks_together(tmp_path):
    """Visto en 7.3.0: COLOR de los decks 1 y 2 con la misma cadena (un «último COLOR tocado»). Idea del
    usuario: calibrar los dos a la vez con los knobs en posiciones opuestas."""
    _rb, _mem, console, data = _run(tmp_path, ["color_fx"], decks=(1, 2))
    assert data["decks"]["1"]["color_fx"]["chain"] == [hex(0x7200)]
    assert data["decks"]["2"]["color_fx"]["chain"] == [hex(0x7208)]
    assert any("A LA VEZ" in line for line in console.log)
