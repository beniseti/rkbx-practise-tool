"""Generador de firmas de código (`signatures.json`) a partir de un `<versión>.json` que funciona.

Para cada campo cuya cadena empieza en una variable global del módulo, busca en las secciones
ejecutables de `rekordbox.exe` las instrucciones x64 que la usan:

- relativas a RIP: ``[prefijos][REX] opcode ModRM(mod=00, rm=101) disp32 [inmediato]``, p. ej.
  ``F2 0F 10 05 d32`` (movsd xmm0, [rip+d]), ``48 8B 05 d32`` (mov rax, [rip+d]),
  ``48 8D 0D d32`` (lea rcx, [rip+d]), ``80 3D d32 00`` (cmp byte [rip+d], 0), también con VEX
  (``C5 FB 10 05 d32``);
- con la RVA como desplazamiento (tablas indexadas con la base de la imagen en un registro):
  ``F2 0F 10 84 C1 d32`` (movsd xmm0, [rcx+rax*8+RVA]) → firma ``rva32``.

Se aceptan las que apuntan a la dirección exacta o a poco antes (tabla: base + elemento → ``add``,
alineado al tamaño del valor), prefiriendo las RIP-relativas (las ``rva32`` pueden salir de datos
mezclados con el código) y, entre ellas, las exactas. Con los bytes de alrededor se hace un patrón (el desplazamiento y otros
``call``/``jmp`` rel32 y disp32 RIP de alrededor como comodines) que crece hasta que todas sus
apariciones en las secciones ejecutables llevan a la misma dirección. Se guardan varias
alternativas por campo. Solo LEE memoria (numpy solo aquí, no en la app).
"""

from __future__ import annotations

import bisect
import json
import re
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from rkbx_practice.memory.signatures import (SIGNATURES_FILE, SignatureSet, find_all, format_pattern,
                                             iter_readable, scan_ranges, version_tuple)

WINDOW = 0x100            # una referencia vale si apunta como mucho WINDOW bytes antes del campo
MAX_BEFORE = 40           # bytes de contexto máximos antes / después de la instrucción
MAX_AFTER = 40
GROW = 4
MAX_TRIES = 10            # referencias probadas por campo
MIN_FIXED = 8             # bytes fijos mínimos de un patrón (menos = puede aparecer por casualidad)
TYPE_SIZE = {"f64": 8, "f32": 4, "i32": 4, "u32": 4}
MAX_CANDIDATES = 200000   # apariciones del núcleo que se siguen al crecer el patrón
SCAN_CHUNK = 8 * 1024 * 1024


# ---------------------------------------------------------------------------
# Decodificación mínima de instrucciones x64 con operando de memoria
# ---------------------------------------------------------------------------
_ONE_IMM0 = set(range(0x00, 0x04)) | set(range(0x08, 0x0C)) | set(range(0x10, 0x14)) | \
    set(range(0x18, 0x1C)) | set(range(0x20, 0x24)) | set(range(0x28, 0x2C)) | set(range(0x30, 0x34)) | \
    set(range(0x38, 0x3C)) | {0x63, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89, 0x8A, 0x8B, 0x8D, 0x8F,
                              0xD0, 0xD1, 0xD2, 0xD3, 0xFE, 0xFF} | set(range(0xD8, 0xE0))
_ONE_IMM1 = {0x80, 0x83, 0xC6, 0x6B, 0xC0, 0xC1}
_ONE_IMMZ = {0x81, 0xC7, 0x69}            # imm32 (imm16 con prefijo 66)
_TWO_IMM0 = set(range(0x10, 0x18)) | set(range(0x28, 0x30)) | set(range(0x40, 0x50)) | \
    set(range(0x51, 0x70)) | {0x7E, 0x7F, 0xAF, 0xB6, 0xB7, 0xBE, 0xBF, 0xA3, 0xAB, 0xB3, 0xBB,
                              0xB0, 0xB1, 0xC0, 0xC1} | set(range(0x90, 0xA0)) | set(range(0xD0, 0xFF))
_TWO_IMM1 = {0x70, 0xC2, 0xC4, 0xC5, 0xC6, 0xBA}
OPCODES_ONE = _ONE_IMM0 | _ONE_IMM1 | _ONE_IMMZ | {0xF6, 0xF7}
OPCODES_TWO = _TWO_IMM0 | _TWO_IMM1


def _one_imm(op: int, reg: int, has66: bool) -> int | None:
    if op in _ONE_IMM0:
        return 0
    if op in _ONE_IMM1:
        return 1
    if op in _ONE_IMMZ:
        return 2 if has66 else 4
    if op == 0xF6:
        return 1 if reg in (0, 1) else 0
    if op == 0xF7:
        return (2 if has66 else 4) if reg in (0, 1) else 0
    return None


def _two_imm(op: int) -> int | None:
    if op in _TWO_IMM0:
        return 0
    if op in _TWO_IMM1:
        return 1
    return None


def _legacy_start(buf, p: int) -> tuple[int, bool]:
    """Retrocede sobre REX y prefijos 66/F2/F3 delante del opcode en `p`."""
    if p >= 1 and 0x40 <= buf[p - 1] <= 0x4F:
        p -= 1
    has66 = False
    for _ in range(2):
        if p >= 1 and buf[p - 1] in (0x66, 0xF2, 0xF3):
            has66 = has66 or buf[p - 1] == 0x66
            p -= 1
    return p, has66


def decode_at(buf, mpos: int) -> list[tuple[int, int]]:
    """Posibles (inicio de instrucción, tamaño del inmediato) con el ModRM en `mpos`."""
    out = []
    reg = (buf[mpos] >> 3) & 7
    if mpos >= 3 and buf[mpos - 3] == 0xC5 and buf[mpos - 1] in OPCODES_TWO:          # VEX de 2 bytes
        out.append((mpos - 3, _two_imm(buf[mpos - 1])))
    if mpos >= 4 and buf[mpos - 4] == 0xC4 and (buf[mpos - 3] & 0x1F) == 1 and buf[mpos - 1] in OPCODES_TWO:
        out.append((mpos - 4, _two_imm(buf[mpos - 1])))                                  # VEX de 3 bytes
    if mpos >= 2 and buf[mpos - 2] == 0x0F and buf[mpos - 1] in OPCODES_TWO:
        start, _ = _legacy_start(buf, mpos - 2)
        out.append((start, _two_imm(buf[mpos - 1])))
    elif mpos >= 1 and buf[mpos - 1] in OPCODES_ONE:
        start, has66 = _legacy_start(buf, mpos - 1)
        imm = _one_imm(buf[mpos - 1], reg, has66)
        if imm is not None:
            out.append((start, imm))
    return out


def _is_rip_ref(buf, j: int) -> bool:
    """¿Hay un ModRM RIP-relativo en `j` (con opcode conocido delante)?"""
    return (buf[j] & 0xC7) == 0x05 and bool(decode_at(buf, j))


def context_mask(buf, a: int, b: int, s: int, end: int, disp: int, disp_len: int = 4) -> list[bool]:
    """Máscara (True = byte fijo) de buf[a:b]; la instrucción firmada es buf[s:end].

    Comodines: el desplazamiento de la instrucción y, en el contexto, rel32 de call/jmp/jcc y
    disp32 de otras instrucciones RIP-relativas (cambian de una compilación a otra).
    """
    mask = [True] * (b - a)
    for k in range(disp, disp + disp_len):
        mask[k - a] = False

    def wild(x: int) -> None:
        # Solo si el campo de 4 bytes no pisa la instrucción firmada; se recorta a [a, b).
        if x + 4 <= s or end <= x:
            for k in range(max(x, a), min(x + 4, b)):
                mask[k - a] = False

    # Desde unos bytes antes de `a`: un call que empieza fuera puede dejar su rel32 dentro.
    for j in list(range(max(0, a - 5), s)) + list(range(end, b)):
        v = buf[j]
        if v in (0xE8, 0xE9):
            wild(j + 1)
        elif v == 0x0F and j + 1 < len(buf) and 0x80 <= buf[j + 1] <= 0x8F:
            wild(j + 2)
        elif (v & 0xC7) == 0x05 and j >= 1 and _is_rip_ref(buf, j):
            wild(j + 1)
    return mask


# ---------------------------------------------------------------------------
# Imagen de código
# ---------------------------------------------------------------------------
@dataclass
class CodeSection:
    rva: int
    data: bytes


def read_code(acc) -> tuple[list[CodeSection], int]:
    """Secciones ejecutables (o la imagen entera) en memoria; lo ilegible queda a cero."""
    ranges, size = scan_ranges(acc)
    out = []
    for rva, n in ranges:
        buf = bytearray(n)
        for at, data in iter_readable(acc, rva, n):
            buf[at - rva:at - rva + len(data)] = data
        out.append(CodeSection(rva, bytes(buf)))
    return out, size


@dataclass(frozen=True)
class Ref:
    sec: int          # índice de sección
    start: int        # inicio de la instrucción (en la sección)
    disp: int         # posición del desplazamiento (en la sección)
    end: int          # fin de la instrucción (en la sección)
    kind: str         # rip | rva32
    target: int       # RVA a la que apunta


def _scan_chunk(sec: "CodeSection", si: int, arr: np.ndarray, off: int, near, bases_for, refs) -> None:
    n = len(arr)
    if n < 8:
        return
    data = sec.data
    u32 = (arr[:n - 3].astype(np.uint32) | (arr[1:n - 2].astype(np.uint32) << 8)
           | (arr[2:n - 1].astype(np.uint32) << 16) | (arr[3:].astype(np.uint32) << 24))
    # RIP-relativas: ModRM (mod=00, rm=101) justo antes del desplazamiento.
    cand = np.nonzero((arr[:n - 4] & 0xC7) == 0x05)[0] + 1
    base_t = sec.rva + off + cand.astype(np.int64) + 4 + u32[cand].view(np.int32).astype(np.int64)
    for imm in (0, 1, 2, 4):
        for i in (cand[near(base_t + imm)] + off).tolist():
            t = sec.rva + i + 4 + imm + struct.unpack_from("<i", data, i)[0]
            for start, k in decode_at(data, i - 1):
                if k == imm:
                    for b in bases_for(t):
                        refs[b].add(Ref(si, start, i, i + 4 + imm, "rip", t))
                    break
    # RVA como desplazamiento: [reg+reg*k+RVA] (mod=10, rm=100 + SIB).
    val = u32.astype(np.int64)
    for i in (np.nonzero(near(val))[0] + off).tolist():
        if i < 2 or i + 4 > len(data):
            continue
        t = struct.unpack_from("<I", data, i)[0]
        # Solo con SIB ([base+índice*k+RVA]): es como MSVC indexa tablas globales con la base de la
        # imagen en un registro. [reg+disp32] sin índice suele ser un campo de estructura o de pila.
        if (data[i - 2] & 0xC7) != 0x84:
            continue
        mpos = i - 2
        for start, k in decode_at(data, mpos):
            if k is not None:
                for b in bases_for(t):
                    refs[b].add(Ref(si, start, i, i + 4 + k, "rva32", t))
                break


def find_refs(code: list[CodeSection], bases: list[int], window: int = WINDOW) -> dict[int, list[Ref]]:
    """Instrucciones que apuntan a cada base (o hasta `window` bytes antes)."""
    B = np.array(sorted(set(bases)), dtype=np.int64)
    sorted_bases = B.tolist()
    refs: dict[int, set[Ref]] = {b: set() for b in sorted_bases}
    if not sorted_bases:
        return {}

    def bases_for(t: int) -> list[int]:
        lo = bisect.bisect_left(sorted_bases, t)
        hi = bisect.bisect_right(sorted_bases, t + window)
        return sorted_bases[lo:hi]

    def near(t: np.ndarray) -> np.ndarray:
        j = np.searchsorted(B, t, side="left")
        ok = j < len(B)
        jj = np.minimum(j, len(B) - 1)
        return ok & (B[jj] - t >= 0) & (B[jj] - t <= window)

    for si, sec in enumerate(code):
        full = np.frombuffer(sec.data, dtype=np.uint8)
        for off in range(0, len(full), SCAN_CHUNK):
            _scan_chunk(sec, si, full[off:off + SCAN_CHUNK + 16], off, near, bases_for, refs)
    return {b: sorted(r, key=lambda x: (x.kind != "rip", b - x.target, x.sec, x.start))
            for b, r in refs.items()}


# ---------------------------------------------------------------------------
# Construcción de patrones
# ---------------------------------------------------------------------------
def _regex(data: bytes, mask: list[bool]) -> re.Pattern:
    return re.compile(b"".join(re.escape(bytes([b])) if m else b"." for b, m in zip(data, mask)), re.DOTALL)


def _target(code: list[CodeSection], sec: int, start: int, ref: Ref) -> int:
    """Destino de una aparición del núcleo de `ref` que empieza en `start`."""
    d = start + (ref.disp - ref.start)
    data = code[sec].data
    if ref.kind == "rip":
        return code[sec].rva + start + (ref.end - ref.start) + struct.unpack_from("<i", data, d)[0]
    return struct.unpack_from("<I", data, d)[0]


def build_signature(code: list[CodeSection], ref: Ref) -> dict | None:
    """Patrón único (todas sus apariciones → mismo destino) alrededor de `ref`, o None."""
    data = code[ref.sec].data
    core = data[ref.start:ref.end]
    core_mask = [not (ref.disp - ref.start <= k < ref.disp - ref.start + 4) for k in range(len(core))]
    rx = _regex(core, core_mask)
    cands = []
    for si, sec in enumerate(code):
        m = rx.search(sec.data)
        while m:
            cands.append((si, m.start()))
            if len(cands) > MAX_CANDIDATES:
                return None
            m = rx.search(sec.data, m.start() + 1)
    before = after = 0
    turn = 0
    while True:
        a, b = ref.start - before, ref.end + after
        mask = context_mask(data, a, b, ref.start, ref.end, ref.disp)
        rx = _regex(data[a:b], mask)
        cands = [(si, st) for si, st in cands
                 if st - before >= 0 and rx.match(code[si].data, st - before)]
        # Más estricto que al resolver: TODAS las apariciones (también las que apuntan fuera del
        # módulo) deben llevar al mismo sitio, y con bastantes bytes fijos.
        targets = {_target(code, si, st, ref) for si, st in cands}
        if targets == {ref.target} and sum(mask) >= MIN_FIXED:
            break
        grew = False
        for _ in range(2):
            if turn % 2 == 0 and before < MAX_BEFORE and ref.start - before - GROW >= 0:
                before += GROW
                grew = True
            elif turn % 2 == 1 and after < MAX_AFTER and ref.end + after + GROW <= len(data):
                after += GROW
                grew = True
            turn += 1
            if grew:
                break
        if not grew:
            return None
    # Sin comodines al principio ni al final (búsqueda más rápida).
    lead = next(k for k, m in enumerate(mask) if m)
    trail = len(mask) - next(k for k, m in enumerate(reversed(mask)) if m)
    trail = max(trail, ref.disp + 4 - a)        # el desplazamiento se queda dentro del patrón
    pat = format_pattern(data[a + lead:a + trail], mask[lead:trail])
    disp = ref.disp - a - lead
    sig = {"pattern": pat, "disp": disp, "next": ref.end - a - lead}
    if ref.kind != "rip":
        sig["kind"] = ref.kind
    sig["matches"] = len(cands)
    return sig


# ---------------------------------------------------------------------------
# Archivo signatures.json
# ---------------------------------------------------------------------------
def _ints(chain) -> list[int]:
    return [x if isinstance(x, int) else int(str(x), 0) for x in chain]


def iter_fields(offsets: dict):
    """(deck o None, nombre, spec) de un `<versión>.json`."""
    for d, fields in sorted((offsets.get("decks") or {}).items(), key=lambda kv: int(kv[0])):
        for name, spec in fields.items():
            if not name.startswith("_") and isinstance(spec, dict) and spec.get("chain"):
                yield int(d), name, spec
    for name, spec in (offsets.get("global") or {}).items():
        if not name.startswith("_") and isinstance(spec, dict) and spec.get("chain"):
            yield None, name, spec


def _label(deck, name) -> str:
    return f"deck {deck} {name}" if deck is not None else f"global {name}"


def make_signatures(acc, offsets: dict, version: str, alternatives: int = 3, say=print,
                    existing: dict | None = None) -> dict:
    """Datos de `signatures.json` con las firmas de todos los campos posibles (mezclados con `existing`)."""
    code, size = read_code(acc)
    if not code or not size:
        raise RuntimeError("No se pueden leer las secciones de código del módulo")
    say(f"Código: {len(code)} sección(es), {sum(len(c.data) for c in code) / 1e6:.1f} MB")
    fields = []
    for deck, name, spec in iter_fields(offsets):
        chain = _ints(spec["chain"])
        if not 0 <= chain[0] < size:
            say(f"  {_label(deck, name)}: la cadena no empieza en el módulo (se omite)")
            continue
        fields.append((deck, name, spec, chain))
    refs = find_refs(code, [c[0] for _, _, _, c in fields])
    cache: dict[Ref, dict | None] = {}
    v = version_tuple(version) or (7, 0, 0)
    data = dict(existing or {})
    data.setdefault("format", 1)
    data.setdefault("module", offsets.get("module", "rekordbox.exe"))
    data.setdefault("pointer_size", offsets.get("pointer_size", 8))
    old_min = version_tuple(data.get("min_version"))
    new_min = (v[0], 0, 0)
    data["min_version"] = ".".join(map(str, min(old_min, new_min) if old_min else new_min))
    data.setdefault("max_version", None)
    data.setdefault("decks", {})
    data.setdefault("global", {})
    for deck, name, spec, chain in fields:
        base = chain[0]
        # Un elemento de tabla está alineado a su tamaño (puntero si la cadena sigue).
        align = int(offsets.get("pointer_size", 8)) if len(chain) > 1 else TYPE_SIZE.get(spec.get("type"), 1)
        usable = [r for r in refs.get(base, []) if (base - r.target) % align == 0]
        options = []
        for ref in usable[:MAX_TRIES]:
            if ref not in cache:
                cache[ref] = build_signature(code, ref)
            sig = cache[ref]
            if sig is None:
                continue
            s = {k: v for k, v in sig.items() if k != "matches"}
            s["add"] = hex(base - ref.target)
            if all(o[0]["pattern"] != s["pattern"] for o in options):
                options.append((s, (ref.kind != "rip", base - ref.target, len(s["pattern"].split()))))
        options.sort(key=lambda o: o[1])
        found = [o[0] for o in options[:alternatives]]
        n_refs = len(usable)
        if not found:
            say(f"  ✗ {_label(deck, name)}: sin firma ({n_refs} instrucciones encontradas)")
            continue
        entry = {k: v for k, v in spec.items() if k != "chain"}
        entry["tail"] = [hex(x) for x in chain[1:]]
        entry["signatures"] = found
        if deck is None:
            data["global"][name] = entry
        else:
            data["decks"].setdefault(str(deck), {})[name] = entry
        best = found[0]
        say(f"  ✓ {_label(deck, name)}: {len(found)} firma(s); la mejor: {best['pattern']} "
            f"(+{best['add']})")
    return data


def compare(offsets: dict, resolved: dict, problems: list[str], sigset: SignatureSet) -> tuple[bool, list[str]]:
    """Compara lo resuelto con las cadenas de `offsets`. (todo bien, líneas para mostrar)."""
    lines, ok = [], True
    want = {(d, n): _ints(s["chain"]) for d, n, s in iter_fields(offsets)}
    got = {(d, n): _ints(s["chain"]) for d, n, s in iter_fields(resolved)}
    for f in sigset.fields:
        key = (f.deck, f.name)
        label = _label(f.deck, f.name)
        fmt = lambda c: "[" + ", ".join(hex(x) for x in c) + "]"  # noqa: E731
        if key not in got:
            ok = False
            reason = next((p.split(": ", 1)[1] for p in problems if p.startswith(label + ":")), "no resuelto")
            lines.append(f"  ✗ {label}: {reason}")
        elif key not in want:
            lines.append(f"  · {label}: {fmt(got[key])} (no está en el archivo de offsets)")
        elif got[key] == want[key]:
            lines.append(f"  ✓ {label}: {fmt(got[key])}")
        else:
            ok = False
            lines.append(f"  ✗ {label}: DIFERENTE\n      firmas:  {fmt(got[key])}\n      offsets: {fmt(want[key])}")
    for p in problems:
        if not any(p.startswith(_label(f.deck, f.name) + ":") for f in sigset.fields):
            ok = False
            lines.append(f"  ✗ {p}")
    return ok, lines


def write_signatures(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


__all__ = ["make_signatures", "compare", "find_refs", "build_signature", "decode_at", "read_code",
           "write_signatures", "load_json", "SIGNATURES_FILE", "find_all"]
