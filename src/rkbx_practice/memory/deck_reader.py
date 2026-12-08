"""Lectura del estado de los decks y del mezclador a partir de una tabla de offsets."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace

from ..state import DeckState, MixerState
from .offsets import OffsetTable
from .reader import MemoryAccess, MemoryReadError, read_field
from .validation import FieldGuard

log = logging.getLogger(__name__)

_DECK_ATTR = {
    "track_path": "track_path", "track_id": "track_id", "bpm": "bpm",
    "position": "position_s", "is_master": "is_master", "fader": "fader", "eq_low": "eq_low",
    "eq_mid": "eq_mid", "eq_high": "eq_high", "gain": "gain", "color_fx": "color_fx",
    "fx_on": "beat_fx_on",
}
# Globales de efectos (opcionales) → campo de MixerState
_FX_GLOBALS = ("color_fx_type", "beat_fx_on", "beat_fx_type", "beat_fx_beat", "beat_fx_level",
               "beat_fx_channel")


def _fx_value(name: str, spec, raw):
    if raw is None:
        return None
    if name == "beat_fx_on":
        return bool(raw)
    if spec.labels or name in ("color_fx_type", "beat_fx_type", "beat_fx_channel"):
        return spec.label(raw)
    if name == "beat_fx_beat":              # sin nombres: número de beats
        v = float(raw)
        return f"{v:g}"
    return float(raw)


@dataclass
class ReadResult:
    decks: tuple[DeckState, ...]
    mixer: MixerState
    errors: list[str] = field(default_factory=list)
    fields_read: int = 0
    disabled: tuple[str, ...] = ()        # campos desactivados por leer valores imposibles


class DeckReader:
    def __init__(self, mem: MemoryAccess, table: OffsetTable, decks: int,
                 crossfader_enabled: bool = False, disable_after: int = 100):
        self.mem = mem
        self.table = table
        self.decks = decks
        self.crossfader_enabled = crossfader_enabled
        self.guard = FieldGuard(disable_after)
        self._raw_specs: dict[int, object] = {}

    def _get(self, key: str, name: str, spec):
        """Lee un campo, comprueba que el valor tiene sentido y lo normaliza (`map`, `scale`…).
        Un valor imposible se devuelve como None (y tras muchas seguidas, el campo se desactiva)."""
        raw_spec = self._raw_specs.get(id(spec))
        if raw_spec is None:
            raw_spec = replace(spec, map_range=None, invert=False, scale=1.0)
            self._raw_specs[id(spec)] = raw_spec
        if key in self.guard.disabled:
            # Desactivado: se sigue mirando (sin contar errores) por si vuelve a leer valores reales
            try:
                raw = read_field(self.mem, raw_spec)
            except (MemoryReadError, ValueError, TypeError):
                return None
        else:
            raw = read_field(self.mem, raw_spec)
        if not self.guard.check(key, name, spec, raw):
            return None
        if raw is None or isinstance(raw, (str, bool)):
            return raw
        if spec.map_range is not None or spec.invert or spec.scale != 1.0:
            return spec.normalize(float(raw))
        return raw

    def check_now(self) -> dict[str, str]:
        """Una lectura de prueba al conectar: los campos con valores imposibles se desactivan ya
        (con offsets de una firma o descargados, mejor no usarlos que usar basura)."""
        for n in range(1, self.decks + 1):
            for name, spec in self.table.deck_fields(n).items():
                key = f"deck{n}.{name}"
                try:
                    raw = read_field(self.mem, replace(spec, map_range=None, invert=False, scale=1.0))
                except (MemoryReadError, ValueError, TypeError):
                    continue          # un puntero que aún no existe (deck vacío) no es prueba
                from .validation import plausible
                if not plausible(name, spec, raw):
                    self.guard.disable(key, f"valor imposible al conectar ({raw!r})")
        for name, spec in self.table.globals.items():
            try:
                raw = read_field(self.mem, replace(spec, map_range=None, invert=False, scale=1.0))
            except (MemoryReadError, ValueError, TypeError):
                continue
            from .validation import plausible
            if not plausible(name, spec, raw):
                self.guard.disable(name, f"valor imposible al conectar ({raw!r})")
        return dict(self.guard.disabled)

    def read(self) -> ReadResult:
        errors: list[str] = []
        ok = 0
        master_deck = None
        mspec = self.table.globals.get("master_deck")
        if mspec is not None:
            try:
                raw = self._get("master_deck", "master_deck", mspec)
                if raw is not None:
                    master_deck = int(raw) - mspec.index_base + 1
                ok += 1
            except (MemoryReadError, ValueError, TypeError) as exc:
                errors.append(f"master_deck: {exc}")

        decks = []
        for n in range(1, self.decks + 1):
            values: dict = {"deck": n}
            for name, spec in self.table.deck_fields(n).items():
                try:
                    v = self._get(f"deck{n}.{name}", name, spec)
                    ok += 1
                except (MemoryReadError, ValueError) as exc:
                    errors.append(f"deck{n}.{name}: {exc}")
                    continue
                if name == "track_id" and v is not None:
                    v = str(v) if v != 0 else None
                if name == "fx_on" and v is not None:
                    v = bool(v)
                values[_DECK_ATTR[name]] = v
            if "is_master" not in values and master_deck is not None:
                values["is_master"] = master_deck == n
            if values.get("bpm") is not None and values["bpm"] <= 0:
                values["bpm"] = None
            decks.append(DeckState(**values))

        mixer: dict = {}
        cspec = self.table.globals.get("crossfader")
        if self.crossfader_enabled and cspec is not None:
            try:
                mixer["crossfader"] = self._get("crossfader", "crossfader", cspec)
                ok += 1
            except MemoryReadError as exc:
                errors.append(f"crossfader: {exc}")
        for name in _FX_GLOBALS:
            spec = self.table.globals.get(name)
            if spec is None:
                continue
            try:
                mixer[name] = _fx_value(name, spec, self._get(name, name, spec))
                ok += 1
            except (MemoryReadError, ValueError, TypeError) as exc:
                errors.append(f"{name}: {exc}")
        return ReadResult(tuple(decks), MixerState(**mixer), errors, ok,
                          tuple(sorted(self.guard.disabled)))
