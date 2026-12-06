"""Firmas de código (signatures.json): se generan con una "versión" de Rekordbox simulada y se
resuelven en otra donde el código y las globales se han movido."""

import json
import random
import struct

import pytest

from rkbx_practice.memory import DeckReader, FakeMemory, OffsetTable, load_offsets_dir
from rkbx_practice.memory.signatures import (SignatureSet, find_all, load_signatures, parse_pe,
                                             parse_pattern)
from rkbx_practice.offset_detect.memscan import FakeProcessMemory
from rkbx_practice.offset_detect.sigmaker import decode_at, make_signatures
from rkbx_practice.offset_detect.wizard import check_signatures, make_signatures_file

TEXT_RVA = 0x1000
HEAP = 0x30000000
STR = 0x38000000


def _rnd(tag: str, n: int) -> bytes:
    """Bytes "de código" fijos para un bloque (iguales en todas las versiones)."""
    r = random.Random(tag)
    return bytes(r.randrange(256) for _ in range(n))


class Console:
    def __init__(self):
        self.log = []

    def say(self, text):
        self.log.append(text)


def build(variant: str, *, base=0x140000000, extra_bpm_copy=False, drop_lea=False):
    """Módulo PE falso con código que usa las globales; `variant` cambia direcciones y relleno."""
    rng = random.Random(variant)
    shift = {"A": 0, "B": 0x1237}[variant[0]]
    data_rva = 0x8000 if variant[0] == "A" else 0x9000
    g = {                                        # RVA de cada global
        "fader": data_rva + 0x100 + shift % 0x400,
        "eq": data_rva + 0x800 + (shift * 3) % 0x300 // 8 * 8,
        "bpm": data_rva + 0x1200 + (shift * 5) % 0x200 // 8 * 8,
        "list": data_rva + 0x1800 + shift % 0x100 // 8 * 8,
        "master": data_rva + 0x2000 + shift % 0x80,
        "other": data_rva + 0x2800,
    }
    size = data_rva + 0x4000
    m = FakeMemory(module_base=base, module_size=size)
    m.map(base, size)
    m.map(HEAP, 0x10000)
    m.map(STR, 0x1000)

    # Cabeceras PE (mínimas): .text ejecutable y .data.
    m.write(base, b"MZ")
    m.write(base + 0x3C, struct.pack("<I", 0x80))
    m.write(base + 0x80, b"PE\x00\x00" + struct.pack("<HHIIIHH", 0x8664, 2, 0, 0, 0, 0xF0, 0x22))
    opt = bytearray(0xF0)
    struct.pack_into("<H", opt, 0, 0x20B)
    struct.pack_into("<I", opt, 56, size)
    m.write(base + 0x98, bytes(opt))
    text_size = data_rva - TEXT_RVA
    sec = b".text\x00\x00\x00" + struct.pack("<IIII", text_size, TEXT_RVA, text_size, 0x400) + bytes(12) \
        + struct.pack("<I", 0x60000020)
    sec += b".data\x00\x00\x00" + struct.pack("<IIII", 0x4000, data_rva, 0x4000, 0) + bytes(12) \
        + struct.pack("<I", 0xC0000040)
    m.write(base + 0x188, sec)

    # Código: bloques (contexto fijo + instrucción) separados por relleno distinto en cada versión.
    code = bytearray(rng.randbytes(0x40 + (0x333 if variant[0] == "B" else 0)))

    def rip(insn: bytes, target: str | int, imm: bytes = b"", before=b"", after=b"", call=False):
        nonlocal code
        code += before
        if call:   # call rel32: cambia en cada compilación
            code += b"\xE8" + rng.randbytes(4)
        start = TEXT_RVA + len(code)
        t = g[target] if isinstance(target, str) else target
        disp = t - (start + len(insn) + 4 + len(imm))
        code += insn + struct.pack("<i", disp) + imm + after
        code += rng.randbytes(rng.randrange(16, 64))

    after_f = _rnd("fader-after", 16)
    rip(b"\xF2\x0F\x10\x05", "fader", before=_rnd("fader-before", 3), after=after_f, call=True)
    rip(b"\xF2\x0F\x10\x05", "other", before=_rnd("decoy", 9), after=after_f)       # mismo código, otra global
    for _ in range(1 + extra_bpm_copy):
        rip(b"\x48\x8B\x05", "bpm" if _ == 0 else "other", before=_rnd("bpm-before", 12),
            after=b"\x48\x85\xC0\x74\x05" + _rnd("bpm-after", 8))
    if not drop_lea:
        rip(b"\x48\x8D\x0D", "eq", before=_rnd("eq-before", 12), after=_rnd("eq-after", 12))
    rip(b"\xC5\xFB\x10\x05", g["eq"] + 0x20, before=_rnd("vex-before", 12), after=_rnd("vex-after", 12))
    rip(b"\x80\x3D", "master", imm=b"\x00", before=_rnd("cmp-before", 12), after=_rnd("cmp-after", 12))
    # [rcx+rax*8+RVA] con rcx = base de la imagen: la RVA va tal cual.
    code += _rnd("list-before", 12) + b"\x48\x8B\x84\xC1" + struct.pack("<I", g["list"]) + _rnd("list-after", 12)
    code += rng.randbytes(0x80)
    assert len(code) < text_size
    m.write(base + TEXT_RVA, bytes(code))

    # Valores: faders (tabla de f64), EQ (HI/MID/LOW por deck), decks en el montón.
    values = {1: dict(fader=0.25, hi=0.1, mid=0.2, low=0.3, bpm=124.0, pos=12.5),
              2: dict(fader=0.75, hi=0.6, mid=0.7, low=0.8, bpm=128.0, pos=33.0)}
    m.write_ptr(base + g["bpm"], HEAP)
    m.write_ptr(base + g["list"], HEAP + 0x100)
    for n, v in values.items():
        m.write_f64(base + g["fader"] + 8 * (n - 1), v["fader"])
        for k, name in enumerate(("hi", "mid", "low")):
            m.write_f64(base + g["eq"] + 0x18 * (n - 1) + 8 * k, v[name])
        deck = HEAP + 0x1000 * n
        m.write_ptr(HEAP + 8 * (n - 1), deck)
        m.write_f32(deck + 0x1A0, v["bpm"])
        m.write_f64(deck + 0x138, v["pos"])
        m.write_ptr(HEAP + 0x100 + 8 * n, deck + 0x800)
        s = STR + 0x100 * n
        m.write(s, f"C:/PIONEER/USBANLZ/{variant}{n}/ANLZ0000.DAT\x00".encode())
        m.write_ptr(deck + 0x800 + 0x3F0, s)
    m.write(base + g["master"], b"\x01")

    def f(chain, typ, **kw):
        return {"chain": [hex(x) for x in chain], "type": typ, **kw}

    offsets = {"version": "7.2.3" if variant[0] == "A" else "7.3.0", "module": "rekordbox.exe",
               "pointer_size": 8, "decks": {}, "global": {"master_deck": f([g["master"]], "u8")}}
    for n in (1, 2):
        e = g["eq"] + 0x18 * (n - 1)
        offsets["decks"][str(n)] = {
            "fader": f([g["fader"] + 8 * (n - 1)], "f64", map=[0.0, 1.0]),
            "eq_high": f([e], "f64", map=[0.0, 1.0]),
            "eq_mid": f([e + 8], "f64", map=[0.0, 1.0]),
            "eq_low": f([e + 0x10], "f64", map=[0.0, 1.0], _note="tabla EQ"),
            "bpm": f([g["bpm"], 8 * (n - 1), 0x1A0], "f32"),
            "position": f([g["bpm"], 8 * (n - 1), 0x138], "f64"),
            "track_path": f([g["list"], 8 * n, 0x3F0], "ptr_utf8", max_len=512),
        }
    return m, offsets, values


@pytest.fixture(scope="module")
def generated():
    m, offsets, _ = build("A")
    data = make_signatures(m, offsets, "7.2.3", say=lambda s: None)
    return data


def test_decode_common_encodings():
    assert decode_at(b"\xF2\x0F\x10\x05", 3) == [(0, 0)]               # movsd xmm0, [rip+d]
    assert decode_at(b"\x90\x48\x8B\x05", 3) == [(1, 0)]               # mov rax, [rip+d]
    assert decode_at(b"\x48\x8D\x0D", 2) == [(0, 0)]                   # lea rcx, [rip+d]
    assert decode_at(b"\x80\x3D", 1) == [(0, 1)]                       # cmp byte [rip+d], imm8
    assert decode_at(b"\xC7\x05", 1) == [(0, 4)]                       # mov dword [rip+d], imm32
    assert (0, 0) in decode_at(b"\xC5\xFB\x10\x05", 3)                 # vmovsd xmm0, [rip+d]


def test_pe_and_module_size():
    m, _, _ = build("A")
    size, sections = parse_pe(m)
    assert size == m.module_size
    assert [s.name for s in sections if s.executable] == [".text"]


def test_generated_file_shape(generated):
    data = generated
    assert data["min_version"] == "7.0.0" and data["max_version"] is None
    d1, d2 = data["decks"]["1"], data["decks"]["2"]
    assert set(d1) == {"fader", "eq_high", "eq_mid", "eq_low", "bpm", "position", "track_path"}
    assert d1["bpm"]["tail"] == ["0x0", "0x1a0"] and d2["bpm"]["tail"] == ["0x8", "0x1a0"]
    assert d1["eq_low"]["_note"] == "tabla EQ" and d1["eq_low"]["map"] == [0.0, 1.0]
    assert "chain" not in d1["fader"]
    # Fader: el núcleo se repite (señuelo) → el patrón crece hacia atrás y pasa por el call (comodín).
    assert "E8 ?? ?? ?? ??" in d1["fader"]["signatures"][0]["pattern"]
    assert d1["fader"]["signatures"][0]["add"] == "0x0" and d2["fader"]["signatures"][0]["add"] == "0x8"
    # Deck 2 MID: la referencia exacta (VEX) va primero; la lea de la tabla, de alternativa.
    sigs = d2["eq_mid"]["signatures"]
    assert "C5 FB 10 05 ?? ?? ?? ??" in sigs[0]["pattern"] and sigs[0]["add"] == "0x0"
    assert any(s["add"] == "0x20" for s in sigs[1:])
    assert d1["track_path"]["signatures"][0]["kind"] == "rva32"
    cmp_sig = data["global"]["master_deck"]["signatures"][0]
    assert cmp_sig["next"] == cmp_sig["disp"] + 5                  # inmediato tras el desplazamiento
    for entry in [*d1.values(), *d2.values()]:
        for s in entry["signatures"]:
            pat = s["pattern"].split()
            assert pat[0] != "??" and s["disp"] + 4 <= len(pat)
            assert pat[-1] != "??" or s["disp"] + 4 == len(pat)


def _check_reads(m, result, values):
    table = OffsetTable.from_dict(result)
    res = DeckReader(m, table, decks=2).read()
    for i, n in enumerate((1, 2)):
        d, v = res.decks[i], values[n]
        assert abs(d.fader - v["fader"]) < 1e-9
        assert abs(d.eq_low - v["low"]) < 1e-9
        assert abs(d.bpm - v["bpm"]) < 1e-4
        assert abs(d.position_s - v["pos"]) < 1e-9
        assert abs(d.eq_mid - v["mid"]) < 1e-9 and abs(d.eq_high - v["hi"]) < 1e-9
        assert f"USBANLZ/B{n}/" in d.track_path


def test_resolve_in_shifted_version(generated):
    sigset = SignatureSet.from_dict(generated)
    m, expected, values = build("B", base=0x7FF600000000)
    assert sigset.applies_to("7.3.0")
    result, problems = sigset.resolve(m, "7.3.0")
    assert problems == []
    assert result["version"] == "7.3.0" and result["_source"] == "signatures"
    for n in ("1", "2"):
        for name, spec in expected["decks"][n].items():
            assert result["decks"][n][name]["chain"] == spec["chain"], (n, name)
            assert result["decks"][n][name]["type"] == spec["type"]
    assert result["global"]["master_deck"]["chain"] == expected["global"]["master_deck"]["chain"]
    assert result["decks"]["1"]["eq_low"]["_note"] == "tabla EQ"
    _check_reads(m, result, values)


def test_resolve_without_known_module_size_uses_pe_header(generated):
    m, expected, _ = build("B")
    m.module_size = 0
    result, problems = SignatureSet.from_dict(generated).resolve(m, "7.3.0")
    assert problems == [] and result["decks"]["1"]["fader"]["chain"] == expected["decks"]["1"]["fader"]["chain"]


def test_unknown_module_size_is_reported(generated):
    m = FakeMemory(module_size=0)
    m.map(m.module_base, 0x1000)                           # sin cabeceras PE
    result, problems = SignatureSet.from_dict(generated).resolve(m, "7.3.0")
    assert result["decks"] == {} and "tamaño del módulo" in problems[0]


def test_ambiguous_and_not_found(generated):
    m, _, _ = build("B", extra_bpm_copy=True, drop_lea=True)
    result, problems = SignatureSet.from_dict(generated).resolve(m, "7.3.0")
    text = "\n".join(problems)
    assert "deck 1 bpm: firma ambigua (2 direcciones distintas)" in text
    assert "deck 2 position: firma ambigua" in text
    assert "deck 1 eq_high: no se encuentra ninguna firma" in text
    assert "bpm" not in result["decks"]["1"] and "eq_high" not in result["decks"]["1"]
    # Deck 2 MID y LOW tienen otra firma (VEX) que sigue funcionando.
    assert "eq_mid" in result["decks"]["2"] and "eq_low" in result["decks"]["2"]
    assert "fader" in result["decks"]["1"]


def test_version_range():
    s = SignatureSet.from_dict({"min_version": "7.0.0", "decks": {}})
    assert s.applies_to("7.2.3") and s.applies_to("7.10.1.0") and s.applies_to("7")
    assert not s.applies_to("6.8.5") and not s.applies_to("8.0.0") and not s.applies_to(None)
    s = SignatureSet.from_dict({"min_version": "7.1", "max_version": "7.2.10", "decks": {}})
    assert s.applies_to("7.2.3") and s.applies_to("7.2.10.0") and not s.applies_to("7.2.11")
    assert not s.applies_to("7.0.9")
    assert SignatureSet.from_dict({}).applies_to("7.5.0")       # por defecto: 7.x


def test_find_all_across_chunks():
    m = FakeMemory(module_size=0x30000)
    m.map(m.module_base, 0x30000)
    # Patrón a caballo entre dos trozos de lectura.
    import rkbx_practice.memory.signatures as sigmod
    pos = 0x10000 - 3
    m.write(m.module_base + pos, bytes.fromhex("DEADBEEF0102"))
    old = sigmod.CHUNK
    sigmod.CHUNK = 0x10000
    try:
        hits = find_all(m, ["DE AD ?? EF 01"], [(0, 0x30000)])
    finally:
        sigmod.CHUNK = old
    assert [rva for rva, _ in hits["DE AD ?? EF 01"]] == [pos]


def test_invalid_files(tmp_path, caplog):
    assert load_signatures(tmp_path) is None
    (tmp_path / "signatures.json").write_text('{"decks": {"1": {"fader": {"signatures": []}}}}')
    assert load_signatures(tmp_path) is None
    (tmp_path / "signatures.json").write_text(json.dumps({"decks": {"1": {"fader": {
        "type": "f64", "signatures": {"pattern": "48 8B 05 ?? ?? ?? ??", "disp": 3}}}}}))
    s = load_signatures(tmp_path)
    assert s.fields[0].signatures[0].next == 7 and s.fields[0].tail == ()
    with pytest.raises(ValueError):
        parse_pattern("48 XZ")
    # signatures.json no se confunde con una tabla de offsets.
    caplog.clear()
    assert load_offsets_dir(tmp_path) == {}
    assert "inválido" not in caplog.text


def test_wizard_make_and_test(tmp_path):
    mA, offsetsA, _ = build("A")
    (tmp_path / "7.2.3.json").write_text(json.dumps(offsetsA))
    console = Console()
    path = make_signatures_file(console, FakeProcessMemory(mA, mA.module_size), "7.2.3", tmp_path)
    assert path == tmp_path / "signatures.json"
    assert any("Todas las firmas dan las mismas direcciones" in line for line in console.log)
    assert check_signatures(Console(), FakeProcessMemory(mA, mA.module_size), "7.2.3", tmp_path)

    # Otra versión con su propio archivo de offsets correcto → coincide; con uno viejo → difiere.
    mB, offsetsB, _ = build("B")
    (tmp_path / "7.3.0.json").write_text(json.dumps(offsetsB))
    assert check_signatures(Console(), FakeProcessMemory(mB, mB.module_size), "7.3.0", tmp_path)
    console = Console()
    assert not check_signatures(console, FakeProcessMemory(mB, mB.module_size), "7.3.0", tmp_path,
                                from_file=str(tmp_path / "7.2.3.json"))
    assert any("DIFERENTE" in line for line in console.log)

    # Volver a generar mezcla con lo que había (se conservan los campos que ya no se pueden firmar).
    data = json.loads(path.read_text())
    data["decks"]["3"] = {"fader": data["decks"]["1"]["fader"]}
    path.write_text(json.dumps(data))
    make_signatures_file(Console(), FakeProcessMemory(mA, mA.module_size), "7.2.3", tmp_path)
    assert "3" in json.loads(path.read_text())["decks"]
