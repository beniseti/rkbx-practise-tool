"""El asistente de offsets contra un "Rekordbox" simulado en memoria falsa."""

import json
import random
import re
import struct

import numpy as np
import pytest

from rkbx_practice.memory import DeckReader, FakeMemory, OffsetTable
from rkbx_practice.offset_detect.memscan import FakeProcessMemory, approx, find_strings, first_scan, refine
from rkbx_practice.offset_detect.pointerscan import PointerMap, find_chains, resolve
from rkbx_practice.offset_detect.wizard import parse_time_or_float, run

BASE = 0x140000000
MOD_SIZE = 0x10000
HEAP = 0x30000000
STR = 0x38000000


class FakeRekordbox:
    global_fader = False      # si True, la posición del fader también vive en una global del módulo

    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        m = FakeMemory(module_base=BASE)
        m.map(BASE, MOD_SIZE)
        m.map(HEAP, 0x20000)
        m.map(STR, 0x20000)
        self.m = m
        self.str_next = STR
        # módulo+0x5000 -> gestor (HEAP); gestor+0x10*n -> deck n (HEAP+0x1000*n)
        m.write_ptr(BASE + 0x5000, HEAP)
        for n in (1, 2):
            m.write_ptr(HEAP + 0x10 * n, HEAP + 0x1000 * n)
        # Ruido: floats aleatorios y rutas ANLZ del navegador que no cambian.
        for i in range(400):
            m.write_f32(HEAP + 0x8000 + i * 4, self.rng.uniform(0, 200))
        for i in range(5):
            addr = self._new_string(f"C:/share/PIONEER/USBANLZ/zz{i}/ANLZ0000.DAT")
            m.write_ptr(HEAP + 0x9000 + i * 8, addr)
        self.state = {n: {"bpm": 120.0 + n, "pos": 0.0, "fader": 0.0, "eq": 0.5, "track": 0} for n in (1, 2)}
        self.master = 1
        self.loads = 0
        for n in (1, 2):
            self.load(n)
        self.flush()

    def _new_string(self, text):
        addr = self.str_next
        data = text.encode() + b"\x00"
        self.m.write(addr, data)
        self.str_next += (len(data) + 15) // 16 * 16
        return addr

    def load(self, n, addr=None):
        """Carga un tema (nuevo, o el de `addr`). Como Rekordbox, guarda también el ANTERIOR (+0x48)."""
        prev = getattr(self, "current", {}).get(n)
        if addr is None:
            self.loads += 1
            path = f"C:/share/PIONEER/USBANLZ/{self.loads:03x}/track{self.loads}/ANLZ0000.DAT"
            addr = self._new_string(path)
        self.current = getattr(self, "current", {})
        self.current[n] = addr
        self.m.write_ptr(HEAP + 0x1000 * n + 0x40, addr)
        if prev is not None:
            self.m.write_ptr(HEAP + 0x1000 * n + 0x48, prev)
        return addr

    def flush(self):
        for n, s in self.state.items():
            d = HEAP + 0x1000 * n
            self.m.write_f32(d + 0x20, s["bpm"])
            self.m.write_f64(d + 0x28, s["pos"])
            self.m.write_f32(d + 0x30, s["fader"])
            self.m.write_f32(d + 0x50, s["fader"] ** 3)   # ganancia con curva "logarítmica"
            if self.global_fader:
                self.m.write_f64(BASE + 0x7000 + 8 * (n - 1), s["fader"])
            self.m.write_f32(d + 0x34, s["eq"])
            self.m.write(d + 0x38, bytes([1 if self.master == n else 0]))
        self.m.write(HEAP + 0x60, bytes([self.master - 1]))
        for i in range(400):   # el ruido cambia en cada acción
            if self.rng.random() < 0.3:
                self.m.write_f32(HEAP + 0x8000 + i * 4, self.rng.uniform(0, 200))


class ScriptedConsole:
    def __init__(self, rb: FakeRekordbox):
        self.rb = rb
        self.log = []

    def say(self, text):
        self.log.append(text)

    def _deck(self, text):
        m = re.search(r"deck (\d)", text)
        return int(m.group(1)) if m else 1

    def action(self, text):
        rb, t = self.rb, text.lower()
        n = self._deck(t)
        s = rb.state[n]
        if "primer tema" in t:
            rb.load(n, addr=self.first[n])
        elif "carga otro tema" in t:
            rb.load(n)
        elif "carga un tema" in t:
            self.first = getattr(self, "first", {})
            self.first[n] = rb.load(n)
        elif "fader" in t:
            s["fader"] = 0.0 if "baja" in t else 1.0 if "sube" in t else 0.47
        elif "eq de graves" in t:
            s["eq"] = 0.0 if "mínimo" in t else 1.0 if "máximo" in t else 0.5
        elif "master" in t:
            rb.master = n
        rb.flush()

    def ask_float(self, text):
        rb, t = self.rb, text.lower()
        n = self._deck(t)
        s = rb.state[n]
        if "bpm" in t:
            s["bpm"] = round(rb.rng.uniform(118, 135), 2)
            rb.flush()
            return s["bpm"]
        if "tiempo" in t:
            s["pos"] += rb.rng.uniform(3, 9)
            rb.flush()
            return round(s["pos"], 1)
        raise AssertionError(text)


def test_parse_time():
    assert parse_time_or_float("1:05.3") == 65.3
    assert parse_time_or_float("128.5") == 128.5
    assert parse_time_or_float("0:07") == 7


def test_scan_and_refine():
    rb = FakeRekordbox()
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    c = first_scan(mem, "f32", approx(121.0, 0.01), save_as="a")
    assert HEAP + 0x1020 in c.addresses.tolist()
    rb.state[1]["bpm"] = 127.5
    rb.flush()
    c = refine(mem, c, lambda v, s: np.abs(v - 127.5) < 0.01)
    assert c.addresses.tolist() == [HEAP + 0x1020]


def test_pointer_chain_search():
    rb = FakeRekordbox()
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    pmap = PointerMap.build(mem)
    chains = find_chains(mem, pmap, HEAP + 0x2030)   # fader deck 2
    assert [0x5000, 0x20, 0x30] in chains
    assert resolve(mem, chains[0]) == HEAP + 0x2030


def test_find_strings():
    rb = FakeRekordbox()
    found = find_strings(FakeProcessMemory(rb.m, MOD_SIZE), "USBANLZ")
    assert len(found) == 7    # 5 de ruido + 2 decks


def test_wizard_end_to_end(tmp_path):
    rb = FakeRekordbox(seed=3)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = ScriptedConsole(rb)
    out = run(mem, "7.2.20", [1, 2], ["track_path", "bpm", "position", "fader", "eq_low", "is_master"],
              console, tmp_path)
    data = json.loads(out.read_text())
    assert data["version"] == "7.2.20"
    d1 = data["decks"]["1"]
    assert d1["bpm"]["chain"] == ["0x5000", "0x10", "0x20"]
    assert d1["fader"]["chain"] == ["0x5000", "0x10", "0x30"]
    assert d1["track_path"]["type"] == "ptr_utf8"
    assert data["decks"]["2"]["eq_low"]["chain"] == ["0x5000", "0x20", "0x34"]
    assert data["decks"]["2"]["is_master"]["chain"] == ["0x5000", "0x20", "0x38"]
    assert data["global"]["master_deck"]["chain"] == ["0x5000", "0x60"]

    # El archivo generado funciona con el lector de la app.
    table = OffsetTable.from_dict(data)
    rb.state[2].update(fader=0.8, eq=0.25, bpm=126.0)
    rb.master = 2
    rb.flush()
    res = DeckReader(rb.m, table, decks=2).read()
    d2 = res.decks[1]
    assert abs(d2.fader - 0.8) < 1e-6 and abs(d2.eq_low - 0.25) < 1e-6 and abs(d2.bpm - 126.0) < 1e-4
    assert d2.is_master is True and res.decks[0].is_master is False
    assert "USBANLZ" in d2.track_path


def test_recheck_discards_chain_broken_by_restart(tmp_path):
    from rkbx_practice.offset_detect.wizard import candidates_path, load_candidates, recheck
    rb = FakeRekordbox(seed=4)
    # Puntero estático "trampa": cadena más corta hacia el deck 1 que no sobrevive a un reinicio.
    rb.m.write_ptr(BASE + 0x6000, HEAP + 0x1000)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = ScriptedConsole(rb)
    out = run(mem, "7.2.3", [1], ["fader"], console, tmp_path)
    first = json.loads(out.read_text())["decks"]["1"]["fader"]["chain"]
    assert first == ["0x6000", "0x30"]                  # la trampa gana por ser más corta
    cands = load_candidates(candidates_path(tmp_path, "7.2.3"))["fader:1"]["chains"]
    assert ["0x5000", "0x10", "0x30"] in cands

    rb.m.write_ptr(BASE + 0x6000, HEAP + 0x8000)        # "reinicio": la trampa apunta a ruido
    recheck(console, mem, "7.2.3", tmp_path, ["fader"], [1])
    data = json.loads(out.read_text())
    assert data["decks"]["1"]["fader"]["chain"] == ["0x5000", "0x10", "0x30"]
    assert data["decks"]["1"]["fader"]["map"] == [0.0, 1.0]


def test_rerun_after_restart_keeps_only_common_chains(tmp_path):
    from rkbx_practice.offset_detect.wizard import candidates_path, load_candidates
    rb = FakeRekordbox(seed=5)
    rb.m.write_ptr(BASE + 0x6000, HEAP + 0x1000)          # trampa
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = ScriptedConsole(rb)
    run(mem, "7.2.3", [1], ["fader"], console, tmp_path)
    assert len(load_candidates(candidates_path(tmp_path, "7.2.3"))["fader:1"]["chains"]) >= 2
    rb.m.write_ptr(BASE + 0x6000, HEAP + 0x8000)          # reinicio: la trampa se rompe
    out = run(mem, "7.2.3", [1], ["fader"], console, tmp_path)
    chains = load_candidates(candidates_path(tmp_path, "7.2.3"))["fader:1"]["chains"]
    assert ["0x5000", "0x10", "0x30"] in chains
    assert not any(c[0] == "0x6000" for c in chains)     # la trampa no sobrevive
    assert json.loads(out.read_text())["decks"]["1"]["fader"]["chain"] == ["0x5000", "0x10", "0x30"]


def test_anchor_search_finds_path_from_stable_object():
    from rkbx_practice.offset_detect.pointerscan import anchor_objects
    rb = FakeRekordbox(seed=6)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    pmap = PointerMap.build(mem)
    anchors = anchor_objects(mem, [0x5000, 0x10, 0x20])        # cadena "estable" del BPM del deck 1
    assert [a for a, _ in anchors] == [HEAP, HEAP + 0x1000]
    chains = find_chains(mem, pmap, HEAP + 0x1030, max_depth=3, anchors=anchors, anchors_only=True)
    assert chains[0] == [0x5000, 0x10, 0x30]
    assert all(c[0] == 0x5000 for c in chains)
    assert resolve(mem, chains[0]) == HEAP + 0x1030


def test_log_curve_fader_candidate_is_kept(tmp_path):
    from rkbx_practice.offset_detect.wizard import candidates_path, load_candidates
    rb = FakeRekordbox(seed=7)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    run(mem, "7.2.3", [1], ["fader"], ScriptedConsole(rb), tmp_path)
    chains = load_candidates(candidates_path(tmp_path, "7.2.3"))["fader:1"]["chains"]
    assert ["0x5000", "0x10", "0x30"] in chains     # posición lineal
    assert ["0x5000", "0x10", "0x50"] in chains     # ganancia: a media carrera 0.47³ ≈ 10 % del rango


def test_static_global_candidate_is_preferred(tmp_path):
    rb = FakeRekordbox(seed=8)
    rb.global_fader = True
    rb.flush()
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = ScriptedConsole(rb)
    out = run(mem, "7.2.3", [1], ["fader"], console, tmp_path)
    spec = json.loads(out.read_text())["decks"]["1"]["fader"]
    assert spec["chain"] == ["0x7000"] and spec["type"] == "f64"
    assert any("[GLOBAL, estable]" in line for line in console.log)


def test_watch_reports_changes():
    from rkbx_practice.offset_detect.wizard import watch
    rb = FakeRekordbox(seed=9)
    rb.global_fader = True
    rb.flush()
    mem = FakeProcessMemory(rb.m, MOD_SIZE)

    class C(ScriptedConsole):
        pass

    console = C(rb)
    import threading
    calls = {"n": 0}
    orig = mem.read

    def read(a, n):
        calls["n"] += 1
        if calls["n"] == 2:              # entre la 1.ª y la 2.ª lectura se mueve el fader del deck 2
            rb.state[2]["fader"] = 0.7
            rb.flush()
        return orig(a, n)

    mem.read = read
    watch(console, mem, 0x7000, 0x7020, interval=0, iterations=2)
    assert any("módulo+0x7008" in l and "0.7" in l for l in console.log)


def test_track_path_ignores_previous_track_slot(tmp_path):
    rb = FakeRekordbox(seed=10)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    out = run(mem, "7.2.3", [1, 2], ["track_path"], ScriptedConsole(rb), tmp_path)
    data = json.loads(out.read_text())
    assert data["decks"]["1"]["track_path"]["chain"] == ["0x5000", "0x10", "0x40"]   # no 0x48 (anterior)
    assert data["decks"]["2"]["track_path"]["chain"] == ["0x5000", "0x20", "0x40"]


def test_compare_decks_finds_index_only_pairs(tmp_path):
    from rkbx_practice.offset_detect.wizard import compare_decks, save_candidates, candidates_path
    save_candidates(candidates_path(tmp_path, "7.2.3"), {
        "position:1": {"field": "position", "deck": 1, "type": "f64", "chains": [
            ["0x58d38c8", "0x50", "0x90", "0x138"], ["0x58d38c8", "0x0", "0x2b0", "0x1b8"]]},
        "position:2": {"field": "position", "deck": 2, "type": "f64", "chains": [
            ["0x58d38c8", "0x550", "0xf0"], ["0x58d38c8", "0x8", "0x2b0", "0x1b8"]]},
    })
    console = ScriptedConsole(FakeRekordbox())
    pairs = compare_decks(console, tmp_path, "7.2.3", "position")
    assert pairs == [(["0x58d38c8", "0x0", "0x2b0", "0x1b8"], ["0x58d38c8", "0x8", "0x2b0", "0x1b8"])]


def test_wizard_saves_each_field_and_keeps_it_after_cancel(tmp_path):
    """Pedido del usuario: cada dato se guarda en cuanto termina; cancelar no pierde lo hecho.
    Con un plan (dato, deck) se calibra solo lo elegido, y recalibrar sustituye."""
    rb = FakeRekordbox(seed=5)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)

    class Cancel(Exception):
        pass

    class Stop(ScriptedConsole):
        def action(self, text):
            if "fader" in text.lower():
                raise Cancel()              # el usuario cancela al llegar al fader
            super().action(text)

    saved = []
    with pytest.raises(Cancel):
        run(mem, "7.2.21", [], [], Stop(rb), tmp_path, plan=[("bpm", 2), ("fader", 2)],
            on_saved=lambda p, items: saved.append([f.field for f in items]))
    data = json.loads((tmp_path / "7.2.21.json").read_text())
    assert saved == [["bpm"]]
    assert list(data["decks"]) == ["2"] and list(data["decks"]["2"]) == ["bpm"]     # solo lo elegido
    assert data["decks"]["2"]["bpm"]["chain"] == ["0x5000", "0x20", "0x20"]

    # Otro día: solo el fader del deck 2; el BPM guardado se conserva
    run(mem, "7.2.21", [], [], ScriptedConsole(rb), tmp_path, plan=[("fader", 2)])
    data = json.loads((tmp_path / "7.2.21.json").read_text())
    assert set(data["decks"]["2"]) == {"bpm", "fader"}
    assert data["decks"]["2"]["fader"]["chain"] == ["0x5000", "0x20", "0x30"]


def test_make_plan_keeps_old_order():
    from rkbx_practice.offset_detect.wizard import make_plan
    assert make_plan([1, 2], ["bpm", "eq_low", "crossfader", "is_master"]) == [
        ("bpm", 1), ("eq_low", 1), ("bpm", 2), ("eq_low", 2), ("is_master", 1), ("is_master", 2),
        ("crossfader", None)]


def test_other_decks_are_deduced_and_checked(tmp_path):
    """Pedido del usuario: tras el deck 1, los demás decks se deducen (mismo dato a un paso fijo) y se
    comprueban con unas pocas acciones en vez de repetir la búsqueda completa."""
    rb = FakeRekordbox(seed=7)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    run(mem, "7.2.22", [1], ["track_path", "bpm", "position", "fader", "eq_low"], ScriptedConsole(rb), tmp_path)
    console = ScriptedConsole(rb)
    run(mem, "7.2.22", [], [], console, tmp_path,
        plan=[(f, 2) for f in ("track_path", "bpm", "position", "fader", "eq_low")])
    data = json.loads((tmp_path / "7.2.22.json").read_text())
    d2 = data["decks"]["2"]
    assert d2["bpm"]["chain"] == ["0x5000", "0x20", "0x20"] and d2["fader"]["chain"] == ["0x5000", "0x20", "0x30"]
    assert d2["eq_low"]["chain"] == ["0x5000", "0x20", "0x34"] and d2["position"]["chain"] == ["0x5000", "0x20", "0x28"]
    assert "USBANLZ" in DeckReader(rb.m, OffsetTable.from_dict(data), decks=2).read().decks[1].track_path
    assert sum("encontrada por deducción" in line for line in console.log) == 5
    assert not any("búsqueda completa" in line for line in console.log)


def test_deduction_falls_back_to_full_search(tmp_path, monkeypatch):
    from rkbx_practice.offset_detect import wizard
    monkeypatch.setattr(wizard, "DEDUCE_STRIDES", [0x8])      # ningún paso encaja en el simulado
    rb = FakeRekordbox(seed=8)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    run(mem, "7.2.23", [1], ["fader"], ScriptedConsole(rb), tmp_path)
    console = ScriptedConsole(rb)
    run(mem, "7.2.23", [], [], console, tmp_path, plan=[("fader", 2)])
    data = json.loads((tmp_path / "7.2.23.json").read_text())
    assert data["decks"]["2"]["fader"]["chain"] == ["0x5000", "0x20", "0x30"]
    assert any("búsqueda completa" in line for line in console.log)
