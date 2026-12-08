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
TRK = 0x2F000000          # objetos "del tema cargado" (por debajo del montón: salen primero al escanear)


class FakeRekordbox:
    global_fader = False      # si True, la posición del fader también vive en una global del módulo
    values_in_deck = True     # si False, BPM y posición solo están en el objeto del tema (+0x58)

    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        m = FakeMemory(module_base=BASE)
        m.map(BASE, MOD_SIZE)
        m.map(HEAP, 0x20000)
        m.map(STR, 0x20000)
        m.map(TRK, 0x20000)
        self.m = m
        self.str_next = STR
        self.trk_next = TRK
        self.track_obj = {}
        self.last_touched = 1      # deck cuyo BPM se tocó el último (copia global en módulo+0x6200)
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

    def load(self, n, addr=None, text=None):
        """Carga un tema (nuevo, o el de `addr`). Como Rekordbox, guarda también el ANTERIOR (+0x48).

        Cada carga crea además un objeto "del tema" con COPIAS del BPM (+0x10) y la posición (+0x18):
        el deck lo enlaza en +0x58 (camino estable) y un puntero estático de trabajo (módulo+0x6100)
        apunta al último cargado, de cualquier deck. Es la copia "temporal" que encontraba el asistente:
        está en una dirección más baja y su cadena es la más corta, pero deja de valer en cuanto se
        carga un tema en otro deck."""
        prev = getattr(self, "current", {}).get(n)
        obj = self.trk_next
        self.trk_next += 0x100
        self.track_obj[n] = obj
        self.m.write_ptr(HEAP + 0x1000 * n + 0x58, obj)
        self.m.write_ptr(BASE + 0x6100, obj)
        self.state[n]["pos"] = 0.0
        if text is not None:                     # un tema concreto (set de calibración): ruta nueva en memoria
            addr = self._new_string(text)
        elif addr is None:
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
            if self.values_in_deck:
                self.m.write_f32(d + 0x20, s["bpm"])
                self.m.write_f64(d + 0x28, s["pos"])
            self.m.write_f32(d + 0x30, s["fader"])
            self.m.write_f32(d + 0x50, s["fader"] ** 3)   # ganancia con curva "logarítmica"
            if self.global_fader:
                self.m.write_f64(BASE + 0x7000 + 8 * (n - 1), s["fader"])
            self.m.write_f32(d + 0x34, s["eq"])
            self.m.write(d + 0x38, bytes([1 if self.master == n else 0]))
            self.m.write_f32(self.track_obj[n] + 0x10, s["bpm"])
            self.m.write_f64(self.track_obj[n] + 0x18, s["pos"])
        self.m.write(HEAP + 0x60, bytes([self.master - 1]))
        self.m.write_f32(BASE + 0x6200, self.state[self.last_touched]["bpm"])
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
        if "pitch" in t:                         # p. ej. «carga un tema en el deck 2 y mueve su pitch»
            s["bpm"] = round(rb.rng.uniform(118, 135), 2)
            rb.last_touched = n
        if "play" in t:
            s["pos"] += 4.0
        rb.flush()

    def ask_float(self, text):
        rb, t = self.rb, text.lower()
        n = self._deck(t)
        s = rb.state[n]
        if "carga otro tema" in t or "carga un tema" in t:
            rb.load(n)
        if "bpm" in t:
            s["bpm"] = round(rb.rng.uniform(118, 135), 2)
            rb.last_touched = n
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
    # el deck, la copia del tema y la global con el último BPM tocado: todas siguen el pitch
    assert c.addresses.tolist() == [rb.track_obj[1] + 0x10, HEAP + 0x1020, BASE + 0x6200]


def test_pointer_chain_search():
    rb = FakeRekordbox()
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    pmap = PointerMap.build(mem)
    chains = find_chains(mem, pmap, HEAP + 0x2030)   # fader deck 2
    assert [0x5000, 0x20, 0x30] in chains
    assert resolve(mem, chains[0]) == HEAP + 0x2030


def test_bpm_and_position_skip_temporary_copies(tmp_path):
    """Visto en real: el asistente usaba la PRIMERA dirección con el BPM (o la posición) y su cadena
    más corta, que a menudo es una copia temporal: funcionaba al calibrar y dejaba de valer al cargar
    otro tema. Ahora busca cadenas para todas las direcciones y se queda con las que siguen leyendo
    el dato tras cargar otro tema en el deck, cargar en el otro deck y mover el pitch."""
    rb = FakeRekordbox(seed=12)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = ScriptedConsole(rb)
    out = run(mem, "7.3.0", [1], ["bpm", "position"], console, tmp_path)
    data = json.loads(out.read_text())
    d1 = data["decks"]["1"]
    assert d1["bpm"]["chain"] == ["0x5000", "0x10", "0x20"]           # ni [0x6100, 0x10] ni [0x6200]
    assert d1["position"]["chain"] == ["0x5000", "0x10", "0x28"]      # mismo objeto que el BPM
    assert d1["position"]["type"] == "f64"

    # Más tarde: se carga un tema en el deck 2 y se mueve su pitch; el deck 1 se sigue leyendo bien.
    rb.load(2)
    rb.state[2]["bpm"], rb.last_touched = 100.0, 2
    rb.state[1]["pos"] = 33.0
    rb.flush()
    d = DeckReader(rb.m, OffsetTable.from_dict(data), decks=1).read().decks[0]
    assert abs(d.bpm - rb.state[1]["bpm"]) < 1e-3 and abs(d.position_s - 33.0) < 1e-6

    # Las cadenas temporales no quedan ni entre las candidatas para --recheck.
    from rkbx_practice.offset_detect.wizard import candidates_path, load_candidates
    cands = load_candidates(candidates_path(tmp_path, "7.3.0"))
    for key in ("bpm:1", "position:1"):
        assert not any(c[0] in ("0x6100", "0x6200") for c in cands[key]["chains"])
    assert any("copias del tema anterior" in line for line in console.log)
    assert any("se descartan" in line and "usar el deck 2" in line for line in console.log)   # la global


def test_bpm_and_position_in_object_created_with_each_track(tmp_path):
    """Si el dato solo vive en un objeto que se crea con cada tema, ninguna dirección se mantiene al
    cambiar de tema: se vuelve a escanear con el tema nuevo y se comprueban las cadenas con otro cambio
    de tema, el otro deck y el pitch. Gana el camino deck → objeto del tema, no el puntero de trabajo."""
    rb = FakeRekordbox(seed=14)
    rb.values_in_deck = False
    rb.flush()
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = ScriptedConsole(rb)
    out = run(mem, "7.3.1", [1], ["bpm", "position"], console, tmp_path)
    d1 = json.loads(out.read_text())["decks"]["1"]
    assert d1["bpm"]["chain"] == ["0x5000", "0x10", "0x58", "0x10"]
    assert d1["position"]["chain"] == ["0x5000", "0x10", "0x58", "0x18"]
    # El BPM sale de la búsqueda completa; la posición, junto al BPM (mismo objeto).
    assert sum("debe de estar en un objeto que se crea" in line for line in console.log) == 1
    assert any("encontrada por deducción" in line for line in console.log)
    rb.load(1)
    rb.load(2)                                   # el puntero de trabajo pasa al deck 2
    rb.state[1].update(bpm=124.5, pos=12.0)
    rb.flush()
    d = DeckReader(rb.m, OffsetTable.from_dict(json.loads(out.read_text())), decks=1).read().decks[0]
    assert abs(d.bpm - 124.5) < 1e-3 and abs(d.position_s - 12.0) < 1e-6


def test_stable_search_reports_failure(tmp_path, monkeypatch):
    """Sin ninguna cadena que aguante, no se guarda nada y se dice cómo seguir."""
    from rkbx_practice.offset_detect import wizard
    monkeypatch.setitem(wizard.SEARCH, "max_depth", 1)          # demasiado poco hondo para el simulado
    rb = FakeRekordbox(seed=15)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = ScriptedConsole(rb)
    out = run(mem, "7.3.2", [1], ["bpm"], console, tmp_path)
    assert not out.exists() or "bpm" not in json.loads(out.read_text()).get("decks", {}).get("1", {})
    assert any("ninguna cadena de punteros sigue funcionando" in line for line in console.log)


def test_find_chains_multi_matches_single():
    from rkbx_practice.offset_detect.pointerscan import find_chains_multi
    rb = FakeRekordbox(seed=13)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    pmap = PointerMap.build(mem)
    t1, t2 = rb.track_obj[1] + 0x10, rb.track_obj[2] + 0x10     # el deck 2 se cargó el último
    targets = [HEAP + 0x1020, HEAP + 0x2030, t1, t2, BASE + 0x6200]
    multi = find_chains_multi(mem, pmap, targets, max_depth=4)
    for t in targets:
        assert multi[t], hex(t)
        assert all(resolve(mem, c) == t for c in multi[t])
        assert multi[t][0] == find_chains(mem, pmap, t)[0]
    # Los caminos compartidos (gestor → deck) no se pierden aunque otra dirección pasara antes por ellos.
    assert [0x5000, 0x10, 0x58, 0x10] in multi[t1] and [0x5000, 0x20, 0x58, 0x10] in multi[t2]
    assert [0x6100, 0x10] in multi[t2]
    assert multi[BASE + 0x6200][0] == [0x6200]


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


def test_calibration_tries_nearby_version_first(tmp_path):
    """Decisión del usuario: sin offsets de 7.3.12 se prueban primero los de 7.3.2 (misma serie).
    Si cada dirección sigue valiendo, se guarda tras unas pocas acciones, sin búsqueda completa."""
    fields = ["track_path", "bpm", "position", "fader", "eq_low"]
    rb = FakeRekordbox(seed=21)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    run(mem, "7.3.2", [1], fields, ScriptedConsole(rb), tmp_path)
    old = json.loads((tmp_path / "7.3.2.json").read_text())["decks"]["1"]
    console = ScriptedConsole(rb)
    out = run(mem, "7.3.12", [], [], console, tmp_path, plan=[(f, 1) for f in fields])
    new = json.loads(out.read_text())["decks"]["1"]
    for f in fields:
        assert new[f]["chain"] == old[f]["chain"]
        assert "7.3.2" in new[f]["_note"]
    assert sum("vale la de Rekordbox 7.3.2" in line for line in console.log) == len(fields)
    assert not any("búsqueda completa" in line or "mapa de punteros" in line for line in console.log)
    # Aun así, BPM y posición se comprueban con otro tema y el otro deck (no se sabe cómo se calibró allí).
    assert any("tras usar el deck 2" in line for line in console.log)
    table = OffsetTable.from_dict(json.loads(out.read_text()))
    rb.state[1].update(bpm=127.0, pos=20.0, fader=0.6)
    rb.flush()
    d = DeckReader(rb.m, table, decks=1).read().decks[0]
    assert abs(d.bpm - 127.0) < 1e-3 and abs(d.position_s - 20.0) < 1e-6 and abs(d.fader - 0.6) < 1e-6


def test_wrong_nearby_address_falls_back_to_full_search(tmp_path):
    """Si la dirección de la otra versión no vale (o es una copia temporal), se busca como siempre."""
    (tmp_path / "7.3.2.json").write_text(json.dumps({
        "version": "7.3.2", "decks": {"1": {
            "bpm": {"chain": ["0x6200"], "type": "f32"},                       # «último BPM tocado»
            "fader": {"chain": ["0x5000", "0x10", "0x44"], "type": "f32", "map": [0.0, 1.0]}}}}))
    rb = FakeRekordbox(seed=22)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = ScriptedConsole(rb)
    out = run(mem, "7.3.12", [], [], console, tmp_path, plan=[("bpm", 1), ("fader", 1)])
    d1 = json.loads(out.read_text())["decks"]["1"]
    assert d1["bpm"]["chain"] == ["0x5000", "0x10", "0x20"] and "_note" not in d1["bpm"]
    assert d1["fader"]["chain"] == ["0x5000", "0x10", "0x30"]
    assert sum("ninguna dirección probada encaja" in line for line in console.log) == 2
    assert any("se descartan" in line and "usar el deck 2" in line for line in console.log)


def test_nearby_version_disabled_or_other_series(tmp_path):
    from rkbx_practice.offset_detect.wizard import nearby_from_dir
    (tmp_path / "7.2.3.json").write_text(json.dumps(
        {"version": "7.2.3", "decks": {"1": {"bpm": {"chain": ["0x6200"], "type": "f32"}}}}))
    (tmp_path / "7.3.2.candidates.json").write_text("{}")
    assert nearby_from_dir(tmp_path, "7.3.12") is None                   # otra serie
    assert nearby_from_dir(tmp_path, "7.2.30")[0] == "7.2.3"
    rb = FakeRekordbox(seed=23)
    console = ScriptedConsole(rb)
    run(FakeProcessMemory(rb.m, MOD_SIZE), "7.2.30", [], [], console, tmp_path, plan=[("fader", 1)],
        find_nearby=False)
    assert not any("misma serie" in line or "de Rekordbox 7.2.3 " in line for line in console.log)


def test_rank_stable_prefers_nearby_offsets():
    from rkbx_practice.offset_detect.wizard import rank_stable
    pool = [([0x5000, 0x10, 0x20], "f32", {}), ([0x5800, 0x18, 0x2b0, 0x1a0], "f64", {})]
    assert rank_stable(pool, "bpm", 1, {}, None)[0][0] == [0x5000, 0x10, 0x20]
    hints = [[0x58d38c8, 0x18, 0x2b0, 0x1a0]]                             # solo cambia la dirección del módulo
    assert rank_stable(pool, "bpm", 1, {}, None, hints)[0][0] == [0x5800, 0x18, 0x2b0, 0x1a0]


# --- Set fijo de temas para calibrar ------------------------------------------------------------
from rkbx_practice.offset_detect.tracks import CalTrack, TrackSet, from_config, problem  # noqa: E402

SET = [CalTrack("Alpha", "DJ A", 124.0, "pioneer/usbanlz/p001/0000aaaa", "1"),
       CalTrack("Beta", "DJ B", 128.0, "pioneer/usbanlz/p002/0000bbbb", "2"),
       CalTrack("Gamma", "", 131.5, "pioneer/usbanlz/p003/0000cccc", "3")]


class TrackConsole(ScriptedConsole):
    """El usuario carga el tema del set que se le nombra; el BPM del deck = BPM del tema × pitch."""

    def __init__(self, rb, tracks=SET):
        super().__init__(rb)
        self.by_name = {t.name: t for t in tracks}
        self.pitch = {1: 1.0, 2: 1.0}
        self.cur = {}
        self.asked = []

    def _bpm(self, n):
        if n in self.cur:
            self.rb.state[n]["bpm"] = round(self.cur[n].bpm * self.pitch[n], 2)

    def _load_named(self, text):
        m = re.search(r"Carga («.+?») en el deck (\d)", text)
        if not m:
            return None
        t, n = self.by_name[m.group(1)], int(m.group(2))
        folder = t.anlz.split("usbanlz/")[1].upper()
        self.rb.load(n, text=f"C:/share/PIONEER/USBANLZ/{folder}/ANLZ0000.DAT")
        self.cur[n] = t
        if "0 %" in text:
            self.pitch[n] = 1.0
        if "mueve" in text and "pitch" in text:
            self.pitch[n] = round(self.pitch[n] + self.rb.rng.uniform(0.02, 0.05), 4)
            self.rb.last_touched = n
        self._bpm(n)
        if "play" in text:
            self.rb.state[n]["pos"] += 4.0
        return n

    def action(self, text):
        if self._load_named(text) is not None:
            self.rb.flush()
            return
        t = text.lower()
        if "pitch" in t:
            n = self._deck(t)
            self.pitch[n] = 1.0 if "0 %" in t and "deja" in t else round(
                self.pitch[n] + self.rb.rng.uniform(0.02, 0.05), 4)
            self.rb.last_touched = n
            self._bpm(n)
            self.rb.flush()
            return
        super().action(text)

    def ask_float(self, text):
        self.asked.append(text)
        if self._load_named(text) is not None:
            self.rb.flush()
            text = text.split(",", 1)[1]            # «…, reprodúcelo unos segundos, PAUSA y escribe el tiempo…»
        return super().ask_float(text)


def test_track_set_rules():
    assert problem(SET) is None and problem(SET[:2]) is None
    assert "entre 2 y 3" in problem(SET[:1])
    assert "BPM distintos" in problem([SET[0], CalTrack("Otra", "", 124.5)])
    assert "no tiene BPM" in problem([SET[0], CalTrack("Sin analizar")])
    assert from_config([t.to_dict() for t in SET]) == SET
    assert from_config([SET[0].to_dict(), {"title": "x", "bpm": 124.2}]) == []      # no sirve → sin set
    ts = TrackSet(SET)
    assert ts.next(1) == SET[0]
    ts.load(1, SET[0])
    ts.load(2, SET[1])
    assert ts.next(1) == SET[2] and ts.next(2) == SET[2]
    assert SET[1].path_matches("C:\\x\\PIONEER\\USBANLZ\\P002\\0000BBBB\\ANLZ0000.EXT")


def test_fixed_tracks_find_bpm_without_typing(tmp_path):
    """Pedido del usuario: con el set fijo, el BPM se busca con el valor de cada tema y no se escribe
    nada; la ruta del tema se reconoce por su ruta de análisis exacta."""
    rb = FakeRekordbox(seed=31)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = TrackConsole(rb)
    out = run(mem, "7.3.5", [1], ["track_path", "bpm"], console, tmp_path, tracks=SET)
    d1 = json.loads(out.read_text())["decks"]["1"]
    assert d1["bpm"]["chain"] == ["0x5000", "0x10", "0x20"]
    assert d1["track_path"]["chain"] == ["0x5000", "0x10", "0x40"]
    assert not any("bpm" in q.lower() for q in console.asked)              # no se escribió ningún BPM
    assert any("copias del tema anterior" in line for line in console.log)
    assert any("se descartan" in line and "usar el deck 2" in line for line in console.log)
    rb.load(2)
    rb.state[2]["bpm"], rb.last_touched = 99.0, 2
    rb.flush()
    d = DeckReader(rb.m, OffsetTable.from_dict(json.loads(out.read_text())), decks=1).read().decks[0]
    assert abs(d.bpm - rb.state[1]["bpm"]) < 1e-3 and "USBANLZ" in d.track_path


def test_fixed_tracks_bpm_in_object_created_with_each_track(tmp_path):
    rb = FakeRekordbox(seed=32)
    rb.values_in_deck = False
    rb.flush()
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    console = TrackConsole(rb)
    out = run(mem, "7.3.6", [1], ["bpm", "position"], console, tmp_path, tracks=SET)
    d1 = json.loads(out.read_text())["decks"]["1"]
    assert d1["bpm"]["chain"] == ["0x5000", "0x10", "0x58", "0x10"]
    assert d1["position"]["chain"] == ["0x5000", "0x10", "0x58", "0x18"]
    assert not any("bpm" in q.lower() for q in console.asked)


def test_fixed_tracks_not_found_falls_back_to_typing(tmp_path):
    """Si el BPM del tema no aparece (pitch movido, BPM variable…), se sigue escribiendo el BPM."""
    rb = FakeRekordbox(seed=33)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    wrong = [CalTrack("Alpha", "DJ A", 90.0, SET[0].anlz), CalTrack("Beta", "DJ B", 95.0, SET[1].anlz)]

    class Liar(TrackConsole):                    # el deck no muestra el BPM de la biblioteca
        def _bpm(self, n):
            self.rb.state[n]["bpm"] = round(self.rb.rng.uniform(118, 135), 2)

    console = Liar(rb, wrong)
    out = run(mem, "7.3.7", [1], ["bpm"], console, tmp_path, tracks=wrong)
    assert json.loads(out.read_text())["decks"]["1"]["bpm"]["chain"] == ["0x5000", "0x10", "0x20"]
    assert any("No aparece el BPM" in line for line in console.log)
    assert any("bpm" in q.lower() for q in console.asked)


def test_fixed_tracks_in_deduction_and_recheck(tmp_path):
    from rkbx_practice.offset_detect.wizard import candidates_path, load_candidates, recheck
    rb = FakeRekordbox(seed=34)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    run(mem, "7.3.8", [1], ["track_path", "bpm"], TrackConsole(rb), tmp_path, tracks=SET)
    console = TrackConsole(rb)
    run(mem, "7.3.8", [], [], console, tmp_path, plan=[("track_path", 2), ("bpm", 2)], tracks=SET)
    d2 = json.loads((tmp_path / "7.3.8.json").read_text())["decks"]["2"]
    assert d2["bpm"]["chain"] == ["0x5000", "0x20", "0x20"] and d2["track_path"]["chain"] == ["0x5000", "0x20", "0x40"]
    assert sum("encontrada por deducción" in line for line in console.log) == 2
    assert not console.asked
    console = TrackConsole(rb)
    recheck(console, mem, "7.3.8", tmp_path, ["bpm", "track_path"], [1, 2], tracks=SET)
    cands = load_candidates(candidates_path(tmp_path, "7.3.8"))
    assert cands["bpm:1"]["chains"][0] == ["0x5000", "0x10", "0x20"]
    assert not console.asked


def test_position_is_tried_next_to_the_bpm(tmp_path):
    """Visto por el usuario en 7.3: la cadena del BPM sobrevive al reinicio y la de la posición no.
    Con el BPM del deck ya calibrado, la posición se busca primero en su mismo objeto."""
    rb = FakeRekordbox(seed=31)
    mem = FakeProcessMemory(rb.m, MOD_SIZE)
    run(mem, "7.3.5", [1], ["bpm"], ScriptedConsole(rb), tmp_path)
    bpm = json.loads((tmp_path / "7.3.5.json").read_text())["decks"]["1"]["bpm"]["chain"]
    console = ScriptedConsole(rb)
    run(mem, "7.3.5", [], [], console, tmp_path, plan=[("position", 1)])
    pos = json.loads((tmp_path / "7.3.5.json").read_text())["decks"]["1"]["position"]
    assert pos["chain"][:-1] == bpm[:-1] and pos["type"] == "f64"
    assert any("encontrada por deducción" in line for line in console.log)
    assert not any("búsqueda completa" in line for line in console.log)


def test_rank_prefers_shape_of_other_version():
    """Visto en 7.3.0: la cadena buena tenía la forma de 7.2.3 ([base, 0x0, 0x2b0→0x2c0, 0x1a0]) y se
    eligió otra más corta que no sobrevivió al reinicio."""
    from rkbx_practice.offset_detect.wizard import rank_stable
    good = [0x6035020, 0x0, 0x2c0, 0x1a0]
    short = [0x6214440, 0x4d8, 0x3f8]
    pool = [(short, "f64", {}), (good, "f32", {})]
    ranked = rank_stable(pool, "bpm", 1, {}, None, shapes=[[0x58d38c8, 0x0, 0x2b0, 0x1a0]])
    assert ranked[0][0] == good
    assert rank_stable(pool, "bpm", 1, {}, None, shapes=[])[0][0] == short


def test_shape_hints_read_other_versions(tmp_path):
    from rkbx_practice.offset_detect.wizard import shape_hints
    (tmp_path / "7.2.3.json").write_text(json.dumps({"decks": {"1": {"bpm": {"chain": ["0x10", "0x0", "0x2b0", "0x1a0"]}}}}))
    (tmp_path / "7.3.0.json").write_text(json.dumps({"decks": {"1": {"bpm": {"chain": ["0x99"]}}}}))
    assert shape_hints(tmp_path, "7.3.0", "bpm", 1) == [[0x10, 0x0, 0x2b0, 0x1a0]]


def test_label_more_drops_candidates_that_repeat_values():
    from rkbx_practice.offset_detect import wizard

    class Con:
        answers = ["Spiral", "Mt Delay", ""]
        def say(self, t): pass
        def ask(self, t): return self.answers.pop(0)

    values = {0x10: [5, 5], 0x20: [3, 4]}       # 0x10 da 5 a los dos: es el malo
    calls = {0x10: 0, 0x20: 0}

    def fake_read(mem, addr, dt):
        v = values[addr][calls[addr]]
        calls[addr] += 1
        return v
    orig = wizard.read_scalar
    wizard.read_scalar = fake_read
    try:
        picks = [(0x10, "u8", {"labels": {"0": "Delay"}}), (0x20, "u8", {"labels": {"0": "Delay"}})]
        out = wizard.label_more(Con(), None, picks, "?")
    finally:
        wizard.read_scalar = orig
    assert [p[0] for p in out] == [0x20]
    assert out[0][2]["labels"] == {"0": "Delay", "3": "Spiral", "4": "Mt Delay"}
