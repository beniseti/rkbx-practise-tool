"""Comprobaciones de sentido común de lo que se lee de la memoria (decisión del usuario).

Unos offsets equivocados (otra versión, una firma que encontró un sitio parecido, una cadena que no
sobrevivió a un reinicio) no fallan: leen números sin sentido. Antes de usar un campo se comprueba
que su valor es posible; un campo que lee valores imposibles muchas veces seguidas se **desactiva**
(se queda en «sin dato») y se avisa, en vez de llenar la sesión de transiciones o loops falsos.

Un valor ausente (`None`: deck vacío, puntero nulo) no cuenta como imposible, ni lo que deja
Rekordbox en un deck sin tema (BPM 0, ruta vacía; visto en real con 7.3.0: con la app abierta antes
de cargar ningún tema, BPM y tema quedaban desactivados para siempre). Un campo desactivado se
sigue mirando de vez en cuando y **vuelve a activarse** si lee valores reales varias veces seguidas.
"""

from __future__ import annotations

import math

from .offsets import FieldSpec

# Rango crudo admitido (antes de `map`) para cada campo numérico sin `map`
_RANGES = {
    "bpm": (20.0, 400.0),
    "position": (-5.0, 6 * 3600.0),        # segundos (tras `scale`)
}
_CONTROLS = {"fader", "eq_low", "eq_mid", "eq_high", "gain", "color_fx", "crossfader", "beat_fx_level"}
_ENUMS = {"color_fx_type", "beat_fx_type", "beat_fx_beat", "beat_fx_channel", "master_deck"}


def is_empty(name: str, raw) -> bool:
    """Lo que hay en un deck sin tema: nada, ruta vacía o BPM 0. No prueba que el offset esté mal."""
    if raw is None:
        return True
    if isinstance(raw, str):
        return raw.strip("\x00 \t\r\n") == ""
    if name in ("bpm", "track_id"):
        try:
            return float(raw) == 0.0
        except (TypeError, ValueError):
            return False
    return False


def plausible(name: str, spec: FieldSpec, raw) -> bool:
    """¿Puede ser real este valor leído (crudo, antes de normalizar) para el campo `name`?"""
    if is_empty(name, raw):
        return True
    if isinstance(raw, str):
        if name == "track_path":
            low = raw.lower()
            return "anlz" in low and len(raw) < 1024 and raw.isprintable()
        return raw.isprintable()
    if isinstance(raw, bool):
        return True
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return False
    if math.isnan(v) or math.isinf(v):
        return False
    if name in ("is_master", "beat_fx_on", "fx_on"):
        return v in (0.0, 1.0)
    if name == "track_id":
        return 0 <= v < 2 ** 32
    if name in _ENUMS:
        return v == int(v) and 0 <= v <= 255
    if name in _RANGES:
        lo, hi = _RANGES[name]
        v *= spec.scale
        return lo <= v <= hi
    if name in _CONTROLS:
        if spec.map_range is not None:
            lo, hi = sorted(spec.map_range)
            margin = (hi - lo) * 0.1
            return lo - margin <= v * spec.scale <= hi + margin
        return -0.1 <= v * spec.scale <= 1.1
    return True


class FieldGuard:
    """Cuenta lecturas imposibles seguidas por campo y desactiva los que no se recuperan."""

    def __init__(self, disable_after: int = 100, recover_after: int = 10):
        self.disable_after = disable_after
        self.recover_after = recover_after
        self._bad: dict[str, int] = {}
        self._good: dict[str, int] = {}          # lecturas reales seguidas de un campo desactivado
        self.disabled: dict[str, str] = {}      # campo → motivo (en español)

    def check(self, key: str, name: str, spec: FieldSpec, raw) -> bool:
        """True si el valor se puede usar. `key` identifica el campo (p. ej. «deck1.bpm»)."""
        if key in self.disabled:
            # Desactivado: vuelve si lee valores reales (no vacíos) varias veces seguidas
            if plausible(name, spec, raw) and not is_empty(name, raw):
                n = self._good.get(key, 0) + 1
                if n >= self.recover_after:
                    self.disabled.pop(key, None)
                    self._good.pop(key, None)
                    self._bad.pop(key, None)
                    return True
                self._good[key] = n
            else:
                self._good.pop(key, None)
            return False
        if plausible(name, spec, raw):
            self._bad.pop(key, None)
            return True
        n = self._bad.get(key, 0) + 1
        self._bad[key] = n
        if n >= self.disable_after:
            self.disabled[key] = f"valores imposibles (p. ej. {raw!r})"
        return False

    def disable(self, key: str, reason: str) -> None:
        self.disabled[key] = reason
