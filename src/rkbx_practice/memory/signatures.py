"""Firmas de código (patrones AOB) para encontrar los offsets en versiones nuevas de Rekordbox.

Las variables globales de `rekordbox.exe` (base de las cadenas de punteros) se mueven en cada
compilación, pero el código x64 que las usa (instrucciones con dirección relativa a RIP como
``movsd xmm0, [rip+disp32]``, ``mov rax, [rip+disp32]`` o ``lea rcx, [rip+disp32]``) cambia mucho
menos. Una firma es un trozo de ese código con comodines (``??``) en los bytes que cambian: se
busca en la imagen del módulo, se lee el ``disp32`` de la instrucción y se calcula la dirección de
la global. El resto de la cadena (desplazamientos dentro de estructuras: ``0x0, 0x2b0, 0x1a0``) se
conserva tal cual (``tail``) y se comprueba que se pueda leer.

Solo biblioteca estándar (la app debe funcionar sin numpy). Solo LEE memoria.

Archivo ``signatures.json`` (en una carpeta de offsets, p. ej. ``data/offsets/signatures.json``):

```json
{
  "format": 1,
  "module": "rekordbox.exe",
  "pointer_size": 8,
  "min_version": "7.0.0",
  "max_version": null,
  "decks": {
    "1": {
      "fader": {
        "type": "f64", "map": [0.0, 1.0],
        "tail": [],
        "signatures": [
          {"pattern": "48 83 EC 28 F2 0F 10 05 ?? ?? ?? ?? 66 0F 2F C1",
           "disp": 8, "next": 12, "kind": "rip", "add": "0x0"},
          {"pattern": "...", "disp": 3, "next": 7, "kind": "rip", "add": "0x8"}
        ]
      },
      "bpm": {"type": "f32", "tail": ["0x0", "0x2b0", "0x1a0"], "signatures": [...]}
    }
  },
  "global": {"crossfader": {...}}
}
```

- ``min_version`` / ``max_version``: rango de versiones (incluidas) en que se prueban las firmas.
  ``max_version: null`` = cualquier versión con el mismo número principal que ``min_version``
  (por defecto solo 7.x). Sin ``min_version`` se toma ``7.0.0``.
- ``decks`` → ``"1"``..``"4"`` → campo, y ``global`` → campo: los mismos nombres que en
  ``<versión>.json`` (`memory/offsets.py`).
- Cada campo lleva ``signatures`` (lista de alternativas: gana la PRIMERA cuyo resultado sea
  único; también se admite un solo objeto), ``tail`` (resto de la cadena, en hex o entero; vacío
  para una variable global leída directamente) y las claves de lectura de ``<versión>.json``, que
  se copian tal cual al resultado (``type``, ``map``, ``labels``, ``max_len``, ``scale``,
  ``invert``, ``index_base``, ``_note``…).
- Cada firma: ``pattern`` (bytes en hex separados por espacios; ``??`` = cualquier byte),
  ``disp`` (posición, dentro del patrón, de los 4 bytes del desplazamiento), ``next`` (posición
  del final de la instrucción, por defecto ``disp + 4``; distinta si la instrucción lleva un
  inmediato detrás, p. ej. ``cmp byte [rip+d], 1``), ``kind`` y ``add`` (por defecto 0: se suma
  al destino, p. ej. elemento de una tabla: fader del deck 2 = base de la tabla + 8).
  ``kind``: ``rip`` (por defecto; destino = dirección del final de la instrucción + disp32 con
  signo), ``rva32`` (los 4 bytes son ya la dirección relativa al módulo, típico de
  ``mov eax, [rbx+rcx*4+RVA]`` con rbx = base de la imagen) o ``abs64`` (8 bytes con la dirección
  absoluta; se le resta la base del módulo).
- Un patrón que aparece varias veces vale si todas las apariciones llevan al mismo destino; si
  llevan a destinos distintos es ambiguo y se prueba la alternativa siguiente.

Se busca solo en las secciones ejecutables (se leen las cabeceras PE de la memoria); si no se
pueden leer, en toda la imagen. Se generan con ``python -m tools.offset_detect --make-signatures``
y se comprueban con ``--test-signatures``.
"""

from __future__ import annotations

import json
import logging
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

from .offsets import normalize_version
from .reader import MemoryReadError, resolve_chain

log = logging.getLogger(__name__)

SIGNATURES_FILE = "signatures.json"
DEFAULT_MIN_VERSION = "7.0.0"
IMAGE_SCN_MEM_EXECUTE = 0x20000000
KINDS = {"rip": 4, "rva32": 4, "abs64": 8}
# Claves propias de las firmas (no se copian a la tabla de offsets).
_SIG_KEYS = {"signatures", "tail"}
CHUNK = 4 * 1024 * 1024
SUBCHUNK = 64 * 1024


class SignatureError(ValueError):
    pass


def version_tuple(version: str | None) -> tuple[int, ...] | None:
    v = normalize_version(version)
    if v is None:
        return None
    parts = [int(p) for p in v.split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _int(value) -> int:
    if isinstance(value, bool):
        raise SignatureError(f"Número inválido: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip(), 0)
        except ValueError:
            pass
    raise SignatureError(f"Número inválido: {value!r}")


def parse_pattern(text: str) -> tuple[bytes, tuple[bool, ...]]:
    """``"48 8B ?? 05"`` → (bytes, máscara: True = byte fijo)."""
    out, mask = bytearray(), []
    for tok in str(text).split():
        if tok in ("?", "??"):
            out.append(0)
            mask.append(False)
        elif re.fullmatch(r"[0-9A-Fa-f]{2}", tok):
            out.append(int(tok, 16))
            mask.append(True)
        else:
            raise SignatureError(f"Byte inválido en el patrón: {tok!r}")
    if not any(mask):
        raise SignatureError("Patrón vacío o solo con comodines")
    return bytes(out), tuple(mask)


def format_pattern(data: bytes, mask) -> str:
    return " ".join(f"{b:02X}" if m else "??" for b, m in zip(data, mask))


def pattern_regex(text: str) -> re.Pattern:
    data, mask = parse_pattern(text)
    return re.compile(b"".join(re.escape(bytes([b])) if m else b"." for b, m in zip(data, mask)), re.DOTALL)


@dataclass(frozen=True)
class Signature:
    pattern: str
    disp: int
    next: int
    kind: str = "rip"
    add: int = 0

    @property
    def length(self) -> int:
        return len(self.pattern.split())

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "Signature":
        if not isinstance(data, dict) or "pattern" not in data:
            raise SignatureError(f"{name}: falta 'pattern'")
        pattern = " ".join(str(data["pattern"]).split()).upper()
        n = len(parse_pattern(pattern)[0])
        kind = data.get("kind", "rip")
        if kind not in KINDS:
            raise SignatureError(f"{name}: 'kind' desconocido {kind!r}")
        disp = _int(data.get("disp", 0))
        nxt = _int(data.get("next", disp + 4))
        if disp < 0 or disp + KINDS[kind] > n:
            raise SignatureError(f"{name}: 'disp' fuera del patrón")
        return cls(pattern=pattern, disp=disp, next=nxt, kind=kind, add=_int(data.get("add", 0)))

    def to_dict(self) -> dict:
        d = {"pattern": self.pattern, "disp": self.disp, "next": self.next}
        if self.kind != "rip":
            d["kind"] = self.kind
        d["add"] = hex(self.add)
        return d

    def target(self, match_rva: int, matched: bytes, module_base: int) -> int:
        """RVA de la variable (antes de ``add``) para una aparición en ``match_rva``."""
        raw = matched[self.disp:self.disp + KINDS[self.kind]]
        if self.kind == "rip":
            return match_rva + self.next + struct.unpack("<i", raw)[0]
        if self.kind == "rva32":
            return struct.unpack("<I", raw)[0]
        return struct.unpack("<Q", raw)[0] - module_base


@dataclass
class FieldSignature:
    deck: int | None          # None = global
    name: str
    signatures: list[Signature]
    tail: tuple[int, ...]
    spec: dict                # claves de lectura (type, map, labels…), se copian tal cual

    @property
    def label(self) -> str:
        return f"deck {self.deck} {self.name}" if self.deck is not None else f"global {self.name}"

    @classmethod
    def from_dict(cls, deck: int | None, name: str, data: dict) -> "FieldSignature":
        label = f"deck {deck} {name}" if deck is not None else f"global {name}"
        if not isinstance(data, dict):
            raise SignatureError(f"{label}: debe ser un objeto")
        sigs = data.get("signatures")
        if isinstance(sigs, dict):
            sigs = [sigs]
        if not sigs:
            raise SignatureError(f"{label}: falta 'signatures'")
        return cls(deck=deck, name=name,
                   signatures=[Signature.from_dict(f"{label} #{i}", s) for i, s in enumerate(sigs)],
                   tail=tuple(_int(x) for x in data.get("tail") or ()),
                   spec={k: v for k, v in data.items() if k not in _SIG_KEYS})


# ---------------------------------------------------------------------------
# Imagen del módulo: cabeceras PE y lectura por bloques
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Section:
    name: str
    rva: int
    size: int
    characteristics: int

    @property
    def executable(self) -> bool:
        return bool(self.characteristics & IMAGE_SCN_MEM_EXECUTE)


def _read(mem, address: int, size: int) -> bytes | None:
    try:
        data = mem.read_bytes(address, size)
    except (MemoryReadError, OSError, ValueError):
        return None
    except Exception:  # noqa: BLE001  (pymem y otros lanzan varios tipos)
        return None
    return data if data is not None and len(data) == size else None


def parse_pe(mem) -> tuple[int, list[Section]] | None:
    """(SizeOfImage, secciones) leídos de las cabeceras PE en memoria; None si no son válidas."""
    base = mem.module_base
    dos = _read(mem, base, 0x40)
    if not dos or dos[:2] != b"MZ":
        return None
    e_lfanew = struct.unpack_from("<I", dos, 0x3C)[0]
    if not 0 < e_lfanew < 0x10000:
        return None
    hdr = _read(mem, base + e_lfanew, 24)
    if not hdr or hdr[:4] != b"PE\x00\x00":
        return None
    n_sections, = struct.unpack_from("<H", hdr, 6)
    opt_size, = struct.unpack_from("<H", hdr, 20)
    opt = _read(mem, base + e_lfanew + 24, opt_size) if opt_size else None
    image_size = 0
    if opt and len(opt) >= 60:
        image_size = struct.unpack_from("<I", opt, 56)[0]   # SizeOfImage (PE32 y PE32+)
    table = _read(mem, base + e_lfanew + 24 + opt_size, 40 * n_sections) if n_sections else b""
    if table is None or n_sections > 96:
        return None
    sections = []
    for i in range(n_sections):
        raw = table[40 * i:40 * (i + 1)]
        name = raw[:8].rstrip(b"\x00").decode("ascii", "replace")
        vsize, vaddr, rawsize = struct.unpack_from("<III", raw, 8)
        chars, = struct.unpack_from("<I", raw, 36)
        sections.append(Section(name, vaddr, vsize or rawsize, chars))
    return image_size, sections


def module_size_of(mem) -> int:
    size = int(getattr(mem, "module_size", 0) or 0)
    if size:
        return size
    pe = parse_pe(mem)
    return pe[0] if pe else 0


def scan_ranges(mem) -> tuple[list[tuple[int, int]], int]:
    """Zonas donde buscar (rva, tamaño): secciones ejecutables, o toda la imagen. + tamaño."""
    size = module_size_of(mem)
    pe = parse_pe(mem)
    if pe:
        ranges = [(s.rva, s.size) for s in pe[1] if s.executable and s.size > 0]
        if size:
            ranges = [(r, min(n, size - r)) for r, n in ranges if r < size]
        if ranges:
            return ranges, size
    return ([(0, size)] if size else []), size


def iter_readable(mem, rva: int, size: int, chunk: int = CHUNK):
    """Trozos legibles (rva, bytes) de [rva, rva+size). Los ilegibles se saltan (por subbloques)."""
    end = rva + size
    pos = rva
    while pos < end:
        n = min(chunk, end - pos)
        data = _read(mem, mem.module_base + pos, n)
        if data is not None:
            yield pos, data
        else:
            sub = pos
            while sub < pos + n:
                m = min(SUBCHUNK, pos + n - sub)
                piece = _read(mem, mem.module_base + sub, m)
                if piece is not None:
                    yield sub, piece
                sub += m
        pos += n


def find_all(mem, patterns: list[str], ranges: list[tuple[int, int]] | None = None) -> dict[str, list[tuple[int, bytes]]]:
    """Todas las apariciones (rva, bytes) de cada patrón, incluidas las que se solapan.

    Un solo recorrido de la imagen; los trozos se leen con solape (longitud del patrón más largo)
    para no perder apariciones en los bordes.
    """
    uniq = list(dict.fromkeys(patterns))
    compiled = {p: pattern_regex(p) for p in uniq}
    found: dict[str, dict[int, bytes]] = {p: {} for p in uniq}
    if not uniq:
        return {}
    if ranges is None:
        ranges, _ = scan_ranges(mem)
    overlap = max(len(p.split()) for p in uniq) - 1
    for rva0, size in ranges:
        carry_rva, carry = None, b""
        for rva, data in iter_readable(mem, rva0, size):
            if carry and carry_rva + len(carry) == rva:
                buf, base = carry + data, carry_rva
            else:
                buf, base = data, rva
            for p, rx in compiled.items():
                hits = found[p]
                m = rx.search(buf)
                while m:
                    hits.setdefault(base + m.start(), m.group())
                    m = rx.search(buf, m.start() + 1)
            carry = buf[-overlap:] if overlap else b""
            carry_rva = base + len(buf) - len(carry)
    return {p: sorted(found[p].items()) for p in uniq}


# ---------------------------------------------------------------------------
# Conjunto de firmas
# ---------------------------------------------------------------------------
@dataclass
class SignatureSet:
    min_version: str = DEFAULT_MIN_VERSION
    max_version: str | None = None
    module: str = "rekordbox.exe"
    pointer_size: int = 8
    fields: list[FieldSignature] = field(default_factory=list)
    source: Path | None = None

    @classmethod
    def from_dict(cls, data: dict, source: Path | None = None) -> "SignatureSet":
        if not isinstance(data, dict):
            raise SignatureError("El archivo debe ser un objeto JSON")
        min_v = data.get("min_version") or DEFAULT_MIN_VERSION
        max_v = data.get("max_version")
        if version_tuple(min_v) is None or (max_v is not None and version_tuple(max_v) is None):
            raise SignatureError("min_version / max_version inválidas")
        fields_: list[FieldSignature] = []
        for key, entries in (data.get("decks") or {}).items():
            deck = int(key)
            if not 1 <= deck <= 4:
                raise SignatureError(f"Deck fuera de rango: {deck}")
            for name, entry in (entries or {}).items():
                if not name.startswith("_"):
                    fields_.append(FieldSignature.from_dict(deck, name, entry))
        for name, entry in (data.get("global") or {}).items():
            if not name.startswith("_"):
                fields_.append(FieldSignature.from_dict(None, name, entry))
        ps = int(data.get("pointer_size", 8))
        if ps not in (4, 8):
            raise SignatureError("pointer_size debe ser 4 u 8")
        return cls(min_version=normalize_version(min_v) or DEFAULT_MIN_VERSION,
                   max_version=normalize_version(max_v) if max_v else None,
                   module=data.get("module", "rekordbox.exe"), pointer_size=ps, fields=fields_,
                   source=source)

    def applies_to(self, version: str | None) -> bool:
        v = version_tuple(version)
        lo = version_tuple(self.min_version)
        if v is None or lo is None or v < lo:
            return False
        if self.max_version is None:
            return v[0] == lo[0]
        hi = version_tuple(self.max_version)
        return hi is not None and v <= hi

    def resolve(self, mem, version: str) -> tuple[dict, list[str]]:
        """Busca las firmas en la imagen de ``mem`` → (datos de ``<versión>.json``, problemas)."""
        out = {"version": normalize_version(version) or version, "module": self.module,
               "pointer_size": self.pointer_size, "_source": "signatures", "decks": {}, "global": {}}
        problems: list[str] = []
        ranges, size = scan_ranges(mem)
        if not size or not ranges:
            return out, ["no se conoce el tamaño del módulo: no se pueden buscar las firmas"]
        hits = find_all(mem, [s.pattern for f in self.fields for s in f.signatures], ranges)
        for f in self.fields:
            rva, problem = self._resolve_field(f, hits, mem.module_base, size)
            if rva is None:
                problems.append(f"{f.label}: {problem}")
                continue
            chain = (rva,) + f.tail
            try:
                base_ok = _read(mem, mem.module_base + rva, mem.pointer_size) is not None
                if base_ok and f.tail:
                    resolve_chain(mem, chain)           # puntero nulo = deck vacío: vale
            except MemoryReadError:
                base_ok = False
            if not base_ok:
                problems.append(f"{f.label}: la dirección encontrada (módulo+0x{rva:x}) no se puede leer")
                continue
            entry = dict(f.spec)
            entry["chain"] = [hex(x) for x in chain]
            if f.deck is None:
                out["global"][f.name] = entry
            else:
                out["decks"].setdefault(str(f.deck), {})[f.name] = entry
        return out, problems

    @staticmethod
    def _resolve_field(f: FieldSignature, hits: dict, module_base: int, size: int) -> tuple[int | None, str]:
        ambiguous = 0
        for sig in f.signatures:
            targets = set()
            for rva, data in hits.get(sig.pattern, ()):
                t = sig.target(rva, data, module_base) + sig.add
                if 0 <= t < size:
                    targets.add(t)
            if len(targets) == 1:
                return targets.pop(), ""
            if len(targets) > 1:
                ambiguous = max(ambiguous, len(targets))
        if ambiguous:
            return None, f"firma ambigua ({ambiguous} direcciones distintas)"
        return None, "no se encuentra ninguna firma"


def load_signatures(directory: str | Path) -> SignatureSet | None:
    """Lee ``<directory>/signatures.json``. None si no existe o no es válido (se registra)."""
    path = Path(directory) / SIGNATURES_FILE
    if not path.is_file():
        return None
    try:
        return SignatureSet.from_dict(json.loads(path.read_text(encoding="utf-8")), source=path)
    except (OSError, ValueError, TypeError) as exc:
        log.error("Archivo de firmas inválido %s: %s", path, exc)
        return None
