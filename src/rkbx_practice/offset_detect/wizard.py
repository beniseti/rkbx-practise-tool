"""Asistente interactivo para generar `data/offsets/<versión>.json`.

Uso (Windows, con Rekordbox abierto):
    python -m tools.offset_detect                 # todo, deck a deck
    python -m tools.offset_detect --fields bpm fader --decks 1
    python -m tools.offset_detect --validate data/offsets/7.2.20.json
    python -m tools.offset_detect --recheck      # tras reiniciar Rekordbox: deja solo cadenas estables
    python -m tools.offset_detect --fields fx     # TRIM, COLOR y Beat FX de la controladora (DDJ-FLX4)
    python -m tools.offset_detect --watch 0x58b3300 0x58b3500 --watch-type u8   # vigilar una zona
    python -m tools.offset_detect --make-signatures   # firmas de código (signatures.json) desde <versión>.json
    python -m tools.offset_detect --test-signatures   # resuelve signatures.json y lo compara con <versión>.json

El asistente pide UNA acción cada vez y espera a que pulses Enter. Solo LEE la
memoria de Rekordbox: nunca escribe en ella.

Pasos por deck:
  track_path  cargar temas distintos → punteros a la ruta ANLZ que cambian
  bpm         escribir el BPM que muestra el deck tras mover el pitch; después, cargar OTRO tema,
              cargar un tema en el otro deck y mover el pitch otra vez: se quedan las cadenas que
              siguen leyendo el BPM (las copias temporales se descartan; ver `find_stable`)
  position    escribir el tiempo transcurrido mostrado tras reproducir/pausar; después, las mismas
              comprobaciones que el BPM (otro tema, el otro deck, reproducir otro poco)
  fader       fader arriba / abajo / a medias
  eq_low      EQ de graves al mínimo / máximo / centro
  is_master   cambiar el deck MASTER
  gain        TRIM (ganancia) al mínimo / máximo / centro          (opcional)
  color_fx    knob COLOR a la izquierda / derecha / centro           (opcional)
Globales: crossfader (izquierda / derecha / centro).
Globales opcionales (efectos de la controladora):
  color_fx_type   botones de SOUND COLOR FX: pulsar 3 distintos y escribir su nombre → `labels`
  beat_fx_on      Beat FX ON / OFF varias veces (u8 0/1)
  beat_fx_type    elegir Delay, Echo, Reverb… → `labels` (valor → nombre)
  beat_fx_beat    elegir el beat 1/2, 1, 2 → `labels` (o el beat en coma flotante, sin `labels`)
  beat_fx_channel elegir el canal 1, 2, MASTER → `labels`
  beat_fx_level   knob LEVEL/DEPTH al mínimo / máximo / centro
Los opcionales no entran en la ejecución por defecto: se piden con --fields (grupos: `fx` = todos,
`beat_fx` = los beat_fx_*, `sound_color_fx` = color_fx + color_fx_type).
En los enumerados, al final se pueden nombrar más opciones (otro efecto, otro beat…): el asistente
lee el valor y lo añade a `labels`.
Al final se buscan cadenas de punteros estáticas para cada dirección y se
validan con una acción más.

Con un **set fijo de temas** (`tracks.py`, elegido en la ventana de calibración) cada paso nombra el
tema que hay que cargar; el BPM se busca con el valor exacto de cada tema a pitch 0 % y se comprueba
moviendo el pitch sin escribir nada, y la ruta del tema se reconoce por su ruta ANLZ exacta.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .memscan import (Candidates, Memory, approx, changed_scan, find_strings, finite, first_scan, read_values,
                      refine, snapshot)
from .pointerscan import PointerMap, find_chains, find_chains_multi, resolve, to_hex
from .tracks import CalTrack, TrackSet
from ..paths import user_offsets_dir



# ---------------------------------------------------------------------------
# Entrada/salida con el usuario
# ---------------------------------------------------------------------------
class Console:
    def say(self, text: str) -> None:
        print(text)

    def action(self, text: str) -> None:
        input(f"\n>>> {text}\n    Pulsa Enter cuando esté hecho… ")

    def ask(self, text: str) -> str:
        return input(f"\n>>> {text}\n    ").strip()

    def ask_float(self, text: str) -> float:
        while True:
            raw = self.ask(text).replace(",", ".")
            try:
                return parse_time_or_float(raw)
            except ValueError:
                print("    Valor no válido, prueba otra vez (ej.: 128.00 o 1:05.3)")


class _Tracked:
    """Consola que cuenta las veces que el usuario hace algo en Rekordbox.

    Tras cualquier acción, el mapa de punteros guardado deja de valer (Rekordbox ha podido crear o
    mover objetos): visto en real, buscar cadenas con un mapa viejo daba cadenas que ya no llevaban
    al dato (p. ej. `[0x6100, 0x110]` hacia el objeto del tema anterior).
    """

    def __init__(self, inner):
        self.inner = inner
        self.epoch = 0

    def say(self, text: str) -> None:
        self.inner.say(text)

    def action(self, text: str) -> None:
        self.epoch += 1
        self.inner.action(text)

    def ask(self, text: str) -> str:
        self.epoch += 1
        return self.inner.ask(text)

    def ask_float(self, text: str) -> float:
        self.epoch += 1
        return self.inner.ask_float(text)


def parse_time_or_float(raw: str) -> float:
    """`128.5` → 128.5 ; `1:05.3` → 65.3 ; `0:07` → 7."""
    raw = raw.strip()
    if re.fullmatch(r"\d+:\d{1,2}(\.\d+)?", raw):
        m, s = raw.split(":")
        return int(m) * 60 + float(s)
    return float(raw)


@dataclass
class Found:
    field: str
    deck: int | None
    address: int
    dtype: str
    extra: dict


def _summary(c: Candidates) -> str:
    return f"{len(c)} candidatos ({c.dtype})"


def _narrow(console: Console, mem: Memory, cands: list[Candidates], steps, max_rounds: int = 4) -> list[Candidates]:
    """Repite una secuencia de (acción, filtro) hasta dejar pocos candidatos."""
    for _ in range(max_rounds):
        for text, keep, save in steps:
            console.action(text)
            cands = [refine(mem, c, keep, save_as=save) for c in cands]
            console.say("    " + ", ".join(_summary(c) for c in cands))
        if sum(len(c) for c in cands) <= 5:
            break
    return cands


def _pick(console: Console, mem: Memory, cands: list[Candidates], label: str) -> tuple[int, str] | None:
    flat = [(int(a), c.dtype) for c in cands for a in c.addresses.tolist()]
    if not flat:
        console.say(f"    ✗ No se encontró {label}. Puedes repetir este paso más tarde.")
        return None
    if len(flat) > 1:
        console.say(f"    Quedan {len(flat)} candidatos para {label}; se usa el primero. Si al validar "
                    "no funciona, repite este campo con --fields.")
    return flat[0]


# ---------------------------------------------------------------------------
# Pasos por campo
# ---------------------------------------------------------------------------
def _range_picks(console: Console, cands: list[Candidates], label: str, limit: int = 10,
                 mem: Memory | None = None):
    """Todos los candidatos (hasta `limit`) de un control continuo, con su propio `map`.

    Primero los que están DENTRO del módulo (variables globales: estables entre arranques sin
    cadena de punteros; así se encontró el fader en 7.2.3). Se guardan las cadenas de todos:
    tras reiniciar, --recheck se queda con las que funcionan.
    """
    def is_static(a: int) -> bool:
        return mem is not None and mem.module_base <= a < mem.module_base + mem.module_size

    f64_addrs = {int(a) for c in cands if c.dtype == "f64" for a in c.addresses.tolist()}
    items = []
    for c in cands:
        for i, a in enumerate(c.addresses.tolist()):
            # Un f32 en la mitad alta de un f64 candidato es el mismo dato: se omite.
            if c.dtype == "f32" and (int(a) - 4) in f64_addrs:
                continue
            items.append((not is_static(int(a)), c, i, a))
    items.sort(key=lambda x: x[0])
    out = []
    for not_static, c, i, a in items:
        lo, hi = float(c.saved["lo"][i]), float(c.saved["hi"][i])
        mid = float(c.saved["mid"][i]) if "mid" in c.saved else None
        rel = (mid - lo) / (hi - lo) if mid is not None and hi != lo else None
        console.say(f"    candidato {label} 0x{int(a):X} ({c.dtype})"
                    + (" [GLOBAL, estable]" if not not_static else "")
                    + f": mín {lo:.4g} · máx {hi:.4g}"
                    + (f" · a la mitad {mid:.4g} ({rel:.0%} del rango)" if rel is not None else ""))
        out.append((int(a), c.dtype, {"map": [lo, hi]}))
    if not out:
        console.say(f"    ✗ No se encontró {label}.")
    elif len(out) > limit:
        console.say(f"    (hay {len(out)} candidatos; se usan los {limit} primeros)")
    return out[:limit]


def describe_object(console: Console, mem: Memory, pmap: PointerMap, address: int) -> None:
    """Diagnóstico: posibles vtables (punteros al módulo) justo antes de la dirección."""
    import struct
    mod_lo, mod_hi = mem.module_base, mem.module_base + mem.module_size
    start = max(0, address - 0x800) & ~7
    data = mem.read(start, address - start + 8)
    if data is None:
        return
    shown = 0
    for off in range(len(data) - 8, -1, -8):
        v = struct.unpack_from("<Q", data, off)[0]
        if mod_lo <= v < mod_hi:
            count = len(pmap.slots_pointing_to(v))
            console.say(f"      posible vtable a -0x{address - (start + off):X}: módulo+0x{v - mod_lo:X} "
                        f"({count} objetos en memoria la usan)")
            shown += 1
            if shown >= 3:
                break


def scan_bpm(console: Console, mem: Memory, deck: int,
             first: float | None = None) -> tuple[list[tuple[Candidates, dict]], float]:
    """Direcciones con el BPM del deck (escaneo de valores) y el último BPM escrito.

    Con `first` (BPM que muestra ahora el deck) no se pregunta el primero."""
    bpm = first if first is not None else console.ask_float(
        f"Deck {deck}: carga un tema, deja el pitch/tempo en 0 % (tempo original; pulsa en el % para resetearlo) "
        "y escribe el BPM que muestra el deck (p. ej. 128.00)")
    cands = [first_scan(mem, dt, approx(bpm, 0.06), save_as="a") for dt in ("f32", "f64")]
    console.say("    " + ", ".join(_summary(c) for c in cands))
    for i in range(3):
        bpm = console.ask_float(f"Deck {deck}: mueve el slider de pitch/tempo (p. ej. a +3 %) y escribe el nuevo BPM que muestra ({i + 1}/3)")
        cands = [refine(mem, c, lambda v, s, b=bpm: np.abs(v.astype(np.float64) - b) <= 0.06) for c in cands]
        console.say("    " + ", ".join(_summary(c) for c in cands))
        if sum(len(c) for c in cands) <= 3:
            break
    return [(c, {}) for c in cands if len(c)], bpm


POSITION_UNITS = {"s": 1.0, "ms": 1000.0, "samples44k": 44100.0, "samples48k": 48000.0}


def scan_position(console: Console, mem: Memory, deck: int,
                  first: float | None = None) -> tuple[list[tuple[Candidates, dict]], float]:
    """Direcciones con la posición del deck, cada grupo con su `scale` (s, ms o muestras), y el
    último tiempo escrito (en segundos). Con `first` (tiempo que muestra ahora) no se pregunta."""
    t1 = first if first is not None else console.ask_float(
        f"Deck {deck}: reproduce unos segundos, PAUSA y escribe el tiempo transcurrido que muestra el deck (ej. 0:07.4)")
    t = t1
    all_cands, units = [], []
    for unit, k in POSITION_UNITS.items():
        for dt in ("f32", "f64"):
            c = first_scan(mem, dt, approx(t1 * k, 0.15 * k), save_as="a")
            all_cands.append(c)
            units.append(unit)
    for i in range(3):
        t = console.ask_float(f"Deck {deck}: reproduce otro poco, PAUSA y escribe el tiempo transcurrido ({i + 1}/3)")
        all_cands = [refine(mem, c, lambda v, s, tt=t * POSITION_UNITS[u]: np.abs(v.astype(np.float64) - tt)
                            <= 0.15 * POSITION_UNITS[u]) for c, u in zip(all_cands, units)]
        console.say("    " + ", ".join(f"{u}:{len(c)}" for c, u in zip(all_cands, units) if len(c)))
        if sum(len(c) for c in all_cands) <= 3:
            break
    return [(c, {} if u == "s" else {"scale": 1.0 / POSITION_UNITS[u]})
            for c, u in zip(all_cands, units) if len(c)], t


def scan_range_control(console: Console, mem: Memory, what: str, low_text: str, high_text: str,
                       mid_text: str) -> tuple[list[Candidates], dict]:
    """Controles continuos (fader, EQ, crossfader) con escala desconocida."""
    console.action(high_text)
    cands = [first_scan(mem, dt, lambda a: finite(a) & (a > 0.05) & (a < 20000), save_as="hi")
             for dt in ("f32", "f64")]
    console.say("    " + ", ".join(_summary(c) for c in cands))
    steps = [
        (low_text, lambda v, s: v.astype(np.float64) < s["hi"].astype(np.float64) * 0.5 - 1e-6, "lo"),
        (high_text, lambda v, s: np.abs(v.astype(np.float64) - s["hi"]) <= np.abs(s["hi"]) * 0.01 + 1e-6, None),
        (low_text, lambda v, s: np.abs(v.astype(np.float64) - s["lo"]) <= np.abs(s["hi"]) * 0.01 + 1e-6, None),
        # Solo "estrictamente entre mínimo y máximo": con curva logarítmica la ganancia real a
        # media carrera puede estar muy cerca del mínimo (en 7.2.3 el filtro 15–85 % la descartaba).
        (mid_text, lambda v, s: (v > s["lo"] + (s["hi"] - s["lo"]) * 0.002)
         & (v < s["hi"] - (s["hi"] - s["lo"]) * 0.002), "mid"),
    ]
    cands = _narrow(console, mem, cands, steps, max_rounds=3)
    extra = {}
    for c in cands:
        if len(c):
            extra = {"map": [float(c.saved["lo"][0]), float(c.saved["hi"][0])]}
            break
    return cands, extra


# Visto en 7.3.0: el COLOR de los decks 1 y 2 salió con la misma cadena (un valor «último knob COLOR
# tocado»). Idea del usuario: calibrar los dos decks a la vez con los knobs en posiciones opuestas.
PAIRED_FIELDS = {"color_fx"}
PAIRED_TEXTS = {
    "color_fx": ("Gira primero el knob COLOR del deck {a} del todo a la izquierda y DESPUÉS el del "
                 "deck {b} del todo a la derecha",
                 "Gira primero el knob COLOR del deck {b} del todo a la izquierda y DESPUÉS el del "
                 "deck {a} del todo a la derecha",
                 "Pon el knob COLOR del deck {a} en el centro y después el del deck {b} también en el centro"),
}


def scan_range_pair(console: Console, mem: Memory, field: str, a: int, b: int
                    ) -> tuple[list[Candidates], list[Candidates]]:
    """Un control de dos decks a la vez, con los knobs en posiciones opuestas: lo que lee el deck `a`
    tiene que ir al revés que lo que lee el `b`. El último en moverse se turna (b, luego a) y siempre
    queda del todo a la derecha: un valor compartido («último knob tocado») no cambia y cae en los dos."""
    t_ab, t_ba, t_mid = (t.format(a=a, b=b) for t in PAIRED_TEXTS[field])
    # Como en un solo deck, cada deck empieza con su knob a la derecha y solo valores > 0,05:
    # escanear «todo lo finito» (ceros incluidos) era muy lento.
    big = lambda x: finite(x) & (x > 0.05) & (x < 20000)
    console.action(t_ba)                               # a a la derecha
    ca = [first_scan(mem, dt, big, save_as="hi") for dt in ("f32", "f64")]
    console.action(t_ab)                               # b a la derecha, a a la izquierda
    cb = [first_scan(mem, dt, big, save_as="hi") for dt in ("f32", "f64")]
    half = lambda v, s: v.astype(np.float64) < s["hi"].astype(np.float64) * 0.5 - 1e-6
    ca = [refine(mem, c, half, save_as="lo") for c in ca]
    console.say(f"    deck {a}: " + ", ".join(_summary(c) for c in ca)
                + f" · deck {b}: " + ", ".join(_summary(c) for c in cb))

    def near(key):
        return lambda v, s: np.abs(v.astype(np.float64) - s[key]) <= 1e-3 + np.abs(s[key]) * 0.01

    for n in range(3):
        console.action(t_ba)
        ca = [refine(mem, c, near("hi")) for c in ca]
        cb = [refine(mem, c, half if n == 0 else near("lo"), save_as="lo" if n == 0 else None) for c in cb]
        console.action(t_ab)
        ca = [refine(mem, c, near("lo")) for c in ca]
        cb = [refine(mem, c, near("hi")) for c in cb]
        console.say(f"    deck {a}: " + ", ".join(_summary(c) for c in ca)
                    + f" · deck {b}: " + ", ".join(_summary(c) for c in cb))
        if sum(len(c) for c in ca) <= 5 and sum(len(c) for c in cb) <= 5:
            break
    console.action(t_mid)
    between = (lambda v, s: (v > np.minimum(s["lo"], s["hi"]) + np.abs(s["hi"] - s["lo"]) * 0.002)
               & (v < np.maximum(s["lo"], s["hi"]) - np.abs(s["hi"] - s["lo"]) * 0.002))
    ca = [refine(mem, c, between, save_as="mid") for c in ca]
    cb = [refine(mem, c, between, save_as="mid") for c in cb]
    # Visto en real: el COLOR del deck 2 también se movía con el del deck 1. Se mueve cada deck solo,
    # con el otro quieto en el centro: lo que cambia sin que se toque su deck, fuera.
    console.action(f"Gira el knob COLOR del deck {a} del todo a la derecha y después deja el del deck {b} en el centro")
    ca = [refine(mem, c, near("hi")) for c in ca]
    cb = [refine(mem, c, near("mid")) for c in cb]
    console.action(f"Pon el knob COLOR del deck {a} en el centro y después gira el del deck {b} del todo a la izquierda")
    ca = [refine(mem, c, near("mid")) for c in ca]
    cb = [refine(mem, c, near("lo")) for c in cb]
    console.say(f"    deck {a}: " + ", ".join(_summary(c) for c in ca)
                + f" · deck {b}: " + ", ".join(_summary(c) for c in cb))
    return ca, cb


def _pair_for(field: str, deck: int, plan: list, done: set, known: dict) -> int | None:
    """Otro deck del plan con el mismo dato pendiente (primero el siguiente) para calibrarlos juntos."""
    pending = {d for f, d in plan if f == field and d is not None and d != deck and (f, d) not in done}
    for d in (deck + 1, deck - 1, *sorted(pending)):
        if d in pending:
            return d
    return None


def scan_master(console: Console, mem: Memory, decks: int) -> tuple[dict[int, list[Candidates]], list[Candidates]]:
    """Flags por deck (u8 0/1) e índice global del deck master."""
    console.action("Pon el deck 1 como MASTER (botón MASTER del deck 1)")
    per_deck = {d: [first_scan(mem, "u8", lambda a: a <= 1, save_as="m1")] for d in range(1, decks + 1)}
    idx = [first_scan(mem, dt, lambda a: a <= 3, save_as="m1") for dt in ("u8", "i32")]
    for _ in range(3):
        for target in range(1, decks + 1):
            console.action(f"Pon el deck {target} como MASTER")
            for d in per_deck:
                want = 1 if d == target else 0
                per_deck[d] = [refine(mem, c, lambda v, s, w=want: v == w) for c in per_deck[d]]
            idx = [refine(mem, c, lambda v, s, t=target: v == t - 1, save_as=None) for c in idx]
        console.say("    flags: " + ", ".join(f"deck {d}: {len(c[0])}" for d, c in per_deck.items())
                    + f" · índice global: {sum(len(c) for c in idx)}")
        if all(len(c[0]) <= 3 for c in per_deck.values()):
            break
    return per_deck, idx


def _ordered(mem: Memory, cands: list[Candidates]):
    """(estática, Candidates, índice, dirección): primero las globales del módulo, sin duplicados.

    Un i32 en la misma dirección que un u8 candidato es el mismo dato (se prefiere u8: no depende
    de los bytes vecinos); un f32 en la mitad alta de un f64 candidato, también.
    """
    def is_static(a: int) -> bool:
        return mem.module_base <= a < mem.module_base + mem.module_size

    by_type = {dt: {int(a) for c in cands if c.dtype == dt for a in c.addresses.tolist()}
               for dt in ("u8", "f64")}
    rank = {"u8": 0, "bool": 0, "i32": 1, "f32": 2, "f64": 3}
    items = []
    for c in cands:
        for i, a in enumerate(c.addresses.tolist()):
            a = int(a)
            if c.dtype == "i32" and a in by_type["u8"]:
                continue
            if c.dtype == "f32" and (a - 4) in by_type["f64"]:
                continue
            items.append((is_static(a), c, i, a))
    items.sort(key=lambda x: (not x[0], rank.get(x[1].dtype, 9)))
    return items


def scan_flag(console: Console, mem: Memory, on_text: str, off_text: str,
              max_rounds: int = 4) -> list[Candidates]:
    """Botones ON/OFF (u8 0/1): ON → OFF → ON… hasta dejar pocos candidatos."""
    console.action(on_text)
    snap = snapshot(mem)
    console.action(off_text)
    cands = [changed_scan(mem, snap, "u8", lambda a, b: (a == 1) & (b == 0))]
    del snap
    console.say("    " + _summary(cands[0]))
    for _ in range(max_rounds):
        for text, want in ((on_text, 1), (off_text, 0)):
            console.action(text)
            cands = [refine(mem, c, lambda v, s, w=want: v == w) for c in cands]
        console.say("    " + _summary(cands[0]))
        if sum(len(c) for c in cands) <= 5:
            break
    return cands


def _flag_picks(console: Console, mem: Memory, cands: list[Candidates], label: str,
                limit: int = 10) -> list[tuple[int, str, dict]]:
    out = []
    for static, _c, _i, a in _ordered(mem, cands):
        console.say(f"    candidato {label} 0x{a:X} (u8 0/1)" + (" [GLOBAL, estable]" if static else ""))
        out.append((a, "bool", {}))
    if not out:
        console.say(f"    ✗ No se encontró {label}.")
    elif len(out) > limit:
        console.say(f"    (hay {len(out)} candidatos; se usan los {limit} primeros)")
    return out[:limit]


def parse_beat(name: str) -> float | None:
    """`1/2` → 0.5 ; `3/4` → 0.75 ; `2` → 2.0 ; `MASTER` → None."""
    raw = name.strip().replace(",", ".")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", raw)
    try:
        if m:
            return float(m.group(1)) / float(m.group(2))
        return float(raw)
    except (ValueError, ZeroDivisionError):
        return None


# Controles con varias opciones (tipo de efecto, beat, canal). `options` = nombres que se piden en
# orden (None: el usuario elige y escribe el nombre); `float`: el valor puede ser el beat en coma
# flotante (0.5, 1, 2…) en vez de un índice.
ENUM_SPECS: dict[str, dict] = {
    "color_fx_type": {
        "title": "SOUND COLOR FX (tipo)",
        "label": "tipo de Sound Color FX",
        "options": None,
        "ask": "Pulsa en la controladora un botón de SOUND COLOR FX DISTINTO al anterior y escribe "
               "su nombre tal como aparece en el botón o en Rekordbox (p. ej. FILTER) ({i}/{n})",
        "select": "Vuelve a pulsar el botón de SOUND COLOR FX «{name}»",
        "more": "Pulsa otro botón de SOUND COLOR FX y escribe su nombre (Enter para terminar)",
    },
    "beat_fx_type": {
        "title": "BEAT FX (efecto)",
        "label": "tipo de Beat FX",
        "options": ["Delay", "Echo", "Reverb"],
        "select": "Elige el Beat FX «{name}» (con BEAT FX SELECT de la controladora o en la lista "
                  "de Beat FX de Rekordbox)",
        "more": "Elige otro efecto en Rekordbox y escribe su nombre (Enter para terminar)",
    },
    "beat_fx_beat": {
        "title": "BEAT FX (beat)",
        "label": "beat del Beat FX",
        "options": ["1/2", "1", "2"],
        "float": True,
        "select": "Elige el beat «{name}» del Beat FX (botones BEAT ◀ / ▶ de la controladora)",
        "more": "Elige otro beat del Beat FX y escríbelo tal como aparece, p. ej. 3/4 o 4 "
                "(Enter para terminar)",
    },
    "beat_fx_channel": {
        "title": "BEAT FX (canal)",
        "label": "canal del Beat FX",
        "options": ["1", "2", "MASTER"],
        "select": "Elige el canal «{name}» con BEAT FX CH SELECT (el canal al que se aplica el Beat FX)",
        "more": "Elige otro canal del Beat FX y escribe su nombre (Enter para terminar)",
    },
}
ENUM_RANGES = {"u8": (0, 255), "i32": (-1, 1023)}


def _ask_name(console: Console, text: str, taken: list[str]) -> str:
    while True:
        name = console.ask(text)
        if name and name.lower() not in (t.lower() for t in taken):
            return name
        console.say("    Escribe un nombre distinto de los anteriores.")


def scan_enum(console: Console, mem: Memory, spec: dict, n_options: int = 3,
              max_rounds: int = 3) -> tuple[list[Candidates], list[str]]:
    """Controles con varias opciones: el usuario elige A, B, C y luego A, B, C otra vez…

    Se buscan enteros (u8, i32; y f32/f64 si `spec["float"]`) que valen lo mismo cada vez que se
    elige la misma opción y distinto con opciones distintas. Devuelve los candidatos (con el valor
    de cada opción guardado en `saved["opt<i>"]`) y los nombres de las opciones.
    """
    fixed = spec.get("options")
    n = len(fixed) if fixed else n_options
    names: list[str] = []

    def select_first(i: int) -> None:
        if fixed:
            console.action(spec["select"].format(name=fixed[i]))
            names.append(fixed[i])
        else:
            names.append(_ask_name(console, spec["ask"].format(i=i + 1, n=n), names))

    select_first(0)
    snap = snapshot(mem)
    select_first(1)
    dtypes = ["u8", "i32"] + (["f32", "f64"] if spec.get("float") else [])
    cands = []
    for dt in dtypes:
        if dt in ENUM_RANGES:
            lo, hi = ENUM_RANGES[dt]
            keep = lambda a, b, lo=lo, hi=hi: (a >= lo) & (a <= hi) & (b >= lo) & (b <= hi)  # noqa: E731
        else:
            keep = lambda a, b: finite(a) & finite(b) & (a > 0) & (a <= 64) & (b > 0) & (b <= 64)  # noqa: E731
        cands.append(changed_scan(mem, snap, dt, keep, save_old="opt0", save_new="opt1"))
    del snap
    # Valores en coma flotante: deben ser el beat escrito (1/2 → 0.5).
    beats = [parse_beat(x) for x in names]
    cands = [_float_matches(c, beats) for c in cands]
    console.say("    " + ", ".join(_summary(c) for c in cands))
    for i in range(2, n):
        select_first(i)
        beats.append(parse_beat(names[i]))

        def distinct(v, s, i=i):
            m = np.ones(v.shape, bool)
            for k in range(i):
                m &= v != s[f"opt{k}"]
            return m
        cands = [refine(mem, c, distinct, save_as=f"opt{i}") for c in cands]
        cands = [_float_matches(c, beats) for c in cands]
        console.say("    " + ", ".join(_summary(c) for c in cands))
    for _ in range(max_rounds):
        before = cands
        for i, name in enumerate(names):
            console.action(spec["select"].format(name=name))
            cands = [refine(mem, c, lambda v, s, i=i: v == s[f"opt{i}"]) for c in cands]
        console.say("    " + ", ".join(_summary(c) for c in cands))
        if not any(len(c) for c in cands) and any(len(c) for c in before):
            # Visto en real (canal del Beat FX: 16 → 0): una vuelta mal hecha no debe perderlo todo.
            console.say("    en esta vuelta no quedó ninguno: se usan los de la vuelta anterior")
            cands = before
            break
        if sum(len(c) for c in cands) <= 5:
            break
    return cands, names


def _float_matches(c: Candidates, beats: list[float | None]) -> Candidates:
    """Para candidatos f32/f64: se queda con los que valen el beat escrito en cada opción."""
    if c.dtype not in ("f32", "f64") or not len(c):
        return c
    mask = np.ones(len(c), bool)
    for i, b in enumerate(beats):
        key = f"opt{i}"
        if key not in c.saved:
            continue
        if b is None:
            return Candidates(c.dtype, c.addresses[:0], {k: v[:0] for k, v in c.saved.items()})
        mask &= np.abs(c.saved[key].astype(np.float64) - b) <= 1e-3
    return Candidates(c.dtype, c.addresses[mask], {k: v[mask] for k, v in c.saved.items()})


def _enum_picks(console: Console, mem: Memory, cands: list[Candidates], names: list[str], label: str,
                limit: int = 10) -> list[tuple[int, str, dict]]:
    """Candidatos de un control enumerado con sus `labels` (valor → nombre de la opción).

    Primero los enteros (índice → `labels`); un valor en coma flotante (beat) va sin `labels`.
    """
    items = _ordered(mem, cands)
    def big(x) -> bool:
        # Un índice de lista vale 0, 1, 2…; 48/112/144 (visto en real) son bits de otra cosa.
        c, i = x[1], x[2]
        return max(abs(c.saved[f"opt{k}"][i].item()) for k in range(len(names))) > 31
    items.sort(key=lambda x: (x[1].dtype in ("f32", "f64"), big(x), not x[0]))
    out = []
    for static, c, i, a in items:
        values = [c.saved[f"opt{k}"][i].item() for k in range(len(names))]
        shown = ", ".join(f"{n}={v:g}" if isinstance(v, float) else f"{n}={v}" for n, v in zip(names, values))
        console.say(f"    candidato {label} 0x{a:X} ({c.dtype})" + (" [GLOBAL, estable]" if static else "")
                    + f": {shown}")
        if c.dtype in ("f32", "f64"):
            out.append((a, c.dtype, {}))
        else:
            out.append((a, c.dtype, {"labels": {str(int(v)): n for v, n in zip(values, names)}}))
    if not out:
        console.say(f"    ✗ No se encontró {label}.")
    elif len(out) > limit:
        console.say(f"    (hay {len(out)} candidatos; se usan los {limit} primeros)")
    return out[:limit]


def read_scalar(mem: Memory, address: int, dtype: str):
    """Valor actual de una dirección (entero o float), o None si no se puede leer."""
    from .memscan import DTYPES
    dt = DTYPES["u8" if dtype == "bool" else dtype]
    data = mem.read(address, dt.itemsize)
    if data is None:
        return None
    return np.frombuffer(data, dtype=dt)[0].item()


def label_more(console: Console, mem: Memory, picks: list[tuple[int, str, dict]], text: str,
               keep: int = 10) -> list[tuple[int, str, dict]]:
    """Nombra más opciones: el usuario elige otra y escribe su nombre; se lee el valor de cada
    candidato y se añade a sus `labels`. Enter vacío termina.

    Un candidato que da a dos opciones distintas el mismo valor (o a la misma opción dos valores)
    no es el dato bueno: se descarta (visto en real: «Spiral» y «Mt Delay» daban 5 en el primero).
    Devuelve los que quedan (como mucho `keep`); si todos fallan, los que menos fallaron.
    """
    picks = [p for p in picks if "labels" in p[2]]
    if not picks:
        return picks
    faults = [0] * len(picks)
    while True:
        name = console.ask(text)
        if not name:
            break
        shown = False
        for k, (addr, dt, extra) in enumerate(picks):
            v = read_scalar(mem, addr, dt)
            if v is None:
                faults[k] += 1
                continue
            key = str(int(v))
            labels = extra["labels"]
            old = labels.get(key)
            same_name = [x for x, n in labels.items() if n.lower() == name.lower() and x != key]
            if (old and old.lower() != name.lower()) or same_name:
                faults[k] += 1
                continue
            labels[key] = name
            if not shown and faults[k] == 0:
                console.say(f"    valor {key} → «{name}»")
                shown = True
        if not shown:
            console.say("    ⚠ ese valor ya tenía otro nombre en todos los candidatos que quedaban: "
                        "¿estaba ya elegido el efecto al pulsar Enter?")
    best = min(faults)
    good = [p for p, f in zip(picks, faults) if f == best]
    dropped = len(picks) - len(good)
    if dropped:
        console.say(f"    se descartan {dropped} candidatos que repetían valores; quedan {len(good)}"
                    + ("" if best == 0 else " (ninguno sin fallos: revisa los nombres)"))
        first = good[0][2]["labels"]
        console.say("    nombres: " + ", ".join(f"{k}={v}" for k, v in sorted(first.items(), key=lambda x: int(x[0]))))
    return good[:keep]


def _scan_track_path_known(console: Console, mem: Memory, deck: int, decks: int,
                           ts: TrackSet) -> list[tuple[int, bool]]:
    """Con el set de temas: la ruta del tema se reconoce por su ruta ANLZ exacta (la del tema
    anterior, la del otro deck o la del tema elegido en el navegador se descartan solas)."""
    a = ts.next(deck)
    console.action(ts.load(deck, a))
    pmap = PointerMap.build(mem)
    slots: dict[int, bool] = {}
    for addr, (text, utf16) in find_strings(mem, "USBANLZ").items():
        if a.path_matches(text):
            for slot in pmap.slots_pointing_to(addr):
                slots[slot] = utf16
    console.say(f"    {len(slots)} punteros a la ruta de análisis de {a.name}")
    if not slots:
        console.say(f"    ✗ No aparece la ruta de análisis de {a.name}: ¿está cargado en el deck {deck}?")
        return []

    def keep(track: CalTrack, why: str) -> None:
        nonlocal slots
        new = _slot_strings(mem, list(slots))
        slots = {s: u for s, u in slots.items() if s in new and track.path_matches(new[s][0])}
        console.say(f"    {why}: quedan {len(slots)}")

    b = ts.next(deck)
    console.action(ts.load(deck, b))
    keep(b, f"con {b.name}")
    other = 1 if deck != 1 else 2
    if decks > 1 and slots:
        console.action(ts.load(other, ts.next(other), f" (el deck {deck} no se toca)"))
        keep(b, f"tras cargar un tema en el deck {other}")
    if slots:
        console.action(ts.load(deck, a, " otra vez"))
        keep(a, f"con {a.name} otra vez")
    return list(slots.items())


def scan_track_path(console: Console, mem: Memory, deck: int, decks: int,
                    tracks: TrackSet | None = None) -> list[tuple[int, bool]]:
    """Posiciones (slots) que contienen un puntero a la ruta ANLZ del tema del deck."""
    if tracks is not None and tracks.has_paths:
        found = _scan_track_path_known(console, mem, deck, decks, tracks)
        if found:
            return found
        console.say("    Se busca como siempre, con temas cualesquiera.")
    if tracks is not None:
        tracks.forget(deck, 1 if deck != 1 else 2)
    console.action(f"Carga un tema en el deck {deck}")
    pmap = PointerMap.build(mem)
    strings = find_strings(mem, "USBANLZ")
    slots = {}
    for addr, (text, utf16) in strings.items():
        for slot in pmap.slots_pointing_to(addr):
            slots[slot] = (text, utf16)
    console.say(f"    {len(strings)} rutas ANLZ en memoria, {len(slots)} punteros a ellas")
    first = dict(slots)   # valor de cada posición con el PRIMER tema cargado
    for i in range(3):
        console.action(f"Carga OTRO tema distinto en el deck {deck} ({i + 1}/3)")
        new = _slot_strings(mem, list(slots))
        slots = {s: new[s] for s in slots if s in new and new[s][0] != slots[s][0]}
        console.say(f"    {len(slots)} punteros cambiaron")
        if decks > 1:
            other = 1 if deck != 1 else 2
            console.action(f"Carga un tema en el deck {other} (el deck {deck} no se toca)")
            new = _slot_strings(mem, list(slots))
            slots = {s: new[s] for s in slots if s in new and new[s][0] == slots[s][0]}
            console.say(f"    {len(slots)} punteros sin cambios")
        # Rekordbox también guarda el tema ANTERIOR de cada deck (pasa los filtros de arriba).
        # Al volver a cargar el primer tema, solo la posición del tema ACTUAL vuelve a mostrarlo.
        console.action(f"Vuelve a cargar en el deck {deck} el PRIMER tema que cargaste en este paso")
        new = _slot_strings(mem, list(slots))
        slots = {s: new[s] for s in slots if s in new and new[s][0] == first[s][0]}
        console.say(f"    {len(slots)} punteros muestran otra vez el primer tema")
        console.action(f"Carga OTRO tema distinto en el deck {deck}")
        new = _slot_strings(mem, list(slots))
        slots = {s: new[s] for s in slots if s in new and new[s][0] != first[s][0]}
        if len(slots) <= 5:
            break
        first = dict(slots)
    return [(s, utf16) for s, (_t, utf16) in slots.items()]


def _slot_strings(mem: Memory, slots: list[int]) -> dict[int, tuple[str, bool]]:
    import struct
    out = {}
    for s in slots:
        raw = mem.read(s, 8)
        if raw is None:
            continue
        ptr = struct.unpack("<Q", raw)[0]
        for utf16 in (False, True):
            data = mem.read(ptr, 1024)
            if data is None:
                break
            text = data.decode("utf-16-le" if utf16 else "utf-8", errors="ignore").split("\x00")[0]
            if "USBANLZ" in text.upper():
                out[s] = (text, utf16)
                break
    return out


# ---------------------------------------------------------------------------
# Cadenas y archivo final
# ---------------------------------------------------------------------------
def load_anchors(console: Console, mem: Memory, offsets_file: Path, fields: list[str],
                 decks: list[int]) -> list[tuple[int, list[int]]]:
    """Objetos intermedios de las cadenas (estables) de `fields` para los decks indicados."""
    from .pointerscan import anchor_objects
    if not offsets_file.exists():
        console.say(f"No existe {offsets_file}")
        return []
    data = json.loads(offsets_file.read_text(encoding="utf-8"))
    anchors: list[tuple[int, list[int]]] = []
    for deck in decks:
        for field in fields:
            spec = data.get("decks", {}).get(str(deck), {}).get(field) or data.get("global", {}).get(field)
            if not spec:
                console.say(f"    (sin cadena de {field} para el deck {deck}; no se usa como ancla)")
                continue
            objs = anchor_objects(mem, [int(x, 16) for x in spec["chain"]])
            console.say(f"    ancla {field} deck {deck}: {len(objs)} objetos")
            anchors += objs
    if not anchors:
        console.say("No se pudo resolver ninguna ancla (¿hay un tema cargado en el deck?)")
    return anchors


def chain_for(console: Console, mem: Memory, pmap: PointerMap, address: int, label: str) -> list[list[int]]:
    """Todas las cadenas estáticas hacia `address` (la primera es la más corta).

    Solo las que llevan a `address` AHORA (comprobado leyendo la memoria): con un mapa de punteros
    viejo salían cadenas que ya no llegaban al dato."""
    anchors = SEARCH.get("anchors") or []
    chains = find_chains(mem, pmap, address, max_depth=SEARCH["max_depth"], max_offset=SEARCH["max_offset"],
                         max_results=SEARCH["max_results"], max_nodes=SEARCH["max_nodes"],
                         anchors=anchors, anchors_only=bool(anchors))
    chains = [c for c in chains if resolve(mem, c) == address]
    if not chains:
        console.say(f"    ✗ {label}: sin cadena de punteros estática (prueba con más profundidad)")
        return []
    console.say(f"    ✓ {label}: {len(chains)} cadenas; mejor: {to_hex(chains[0])}")
    return chains


# ---------------------------------------------------------------------------
# BPM y posición: cadenas que siguen valiendo (no copias temporales)
# ---------------------------------------------------------------------------
# Visto en real (7.3.0): tras mover el pitch quedaban 148 direcciones con el BPM y el asistente usaba la
# PRIMERA y su cadena más corta, que a menudo era una copia temporal: funcionaba al calibrar y dejaba de
# valer al cargar otro tema (lo mismo con la posición). Ahora:
#  1. escaneo de valores como siempre (BPM moviendo el pitch / tiempo con play-pausa);
#  2. se carga OTRO tema en el deck: se quedan las direcciones que siguen teniendo el dato (objetos que
#     duran; las copias del tema anterior se descartan);
#  3. cadenas de punteros para todas ellas a la vez, con un mapa de punteros recién hecho, y se
#     comprueban LAS CADENAS (no las direcciones): cargar un tema en el otro deck y tocarlo, y volver a
#     mover el pitch / reproducir en este deck. Así caen también los punteros "de trabajo" que apuntan
#     al último tema o deck tocado;
#  4. si nada sirve (el dato vive en un objeto que se crea con cada tema): escaneo otra vez con el tema
#     nuevo, cadenas para todas las direcciones y las mismas comprobaciones más otro cambio de tema.
# Entre las que sobreviven van primero las que repiten la estructura del mismo dato en otro deck, las
# que ya salieron en una calibración anterior y las que comparten objeto con otros datos del deck.
STABLE_TOL = {"bpm": 0.06, "position": 0.25}          # en BPM / segundos, al comprobar cadenas
MIN_CHANGE = {"bpm": 0.1, "position": 1.0}            # el tema nuevo debe dar un valor distinto
MAX_STABLE_TARGETS = 400
MAX_SAVED_CHAINS = 200


def _txt(value) -> str:
    """Los textos que cargan un tema del set se crean al mostrarlos (apuntan qué hay en cada deck)."""
    return value() if callable(value) else value


def _stable_texts(field: str, deck: int, other: int, ts: TrackSet | None = None) -> dict:
    if field == "position" and ts is not None:
        texts = _stable_texts(field, deck, other)
        texts["reload"] = lambda: ts.load(deck, ts.next(deck), ", reprodúcelo unos segundos, PAUSA y escribe "
                                                             "el tiempo transcurrido que muestra el deck")
        texts["other"] = lambda: ts.load(other, ts.next(other), ", dale al play unos segundos y páralo "
                                                                f"(no toques el deck {deck})")
        return texts
    if field == "bpm":
        reload = (f"Deck {deck}: carga OTRO tema en el deck {deck}, a ser posible con un BPM distinto, "
                  "y escribe el BPM que muestra el deck")
        return {"what": "el BPM", "label": "BPM", "reload": reload, "retry": reload,
                "same": "    Es el mismo BPM que antes: así no se distinguen las copias del tema anterior. "
                        "Carga un tema con OTRO BPM.",
                "other": f"Carga un tema en el deck {other} y mueve un poco su pitch/tempo "
                         f"(no toques el deck {deck})",
                "change": f"Deck {deck}: mueve el slider de pitch/tempo y escribe el nuevo BPM que muestra",
                "changed": "mover el pitch"}
    return {"what": "la posición", "label": "posición",
            "reload": f"Deck {deck}: carga OTRO tema en el deck {deck}, reprodúcelo unos segundos, PAUSA y "
                      "escribe el tiempo transcurrido que muestra el deck",
            "retry": f"Deck {deck}: reproduce unos segundos más, PAUSA y escribe el tiempo transcurrido",
            "same": "    Es casi el mismo tiempo que antes: así no se distinguen las copias del tema anterior.",
            "other": f"Carga un tema en el deck {other}, dale al play unos segundos y páralo "
                     f"(no toques el deck {deck})",
            "change": f"Deck {deck}: reproduce otro poco, PAUSA y escribe el tiempo transcurrido",
            "changed": "reproducir otro poco"}


def _stable_targets(mem: Memory, groups: list[tuple[Candidates, dict]]) -> list[tuple[int, str, dict]]:
    """(dirección, tipo, extra) de todos los candidatos, primero las globales del módulo.
    Un f32 en la mitad alta de un f64 candidato es el mismo dato: se omite."""
    f64 = {int(a) for c, _ in groups if c.dtype == "f64" for a in c.addresses.tolist()}
    out, seen = [], set()
    for c, extra in groups:
        for a in c.addresses.tolist():
            a = int(a)
            if (c.dtype == "f32" and a - 4 in f64) or (a, c.dtype) in seen:
                continue
            seen.add((a, c.dtype))
            out.append((a, c.dtype, extra))
    mod_lo, mod_hi = mem.module_base, mem.module_base + mem.module_size
    out.sort(key=lambda t: (not mod_lo <= t[0] < mod_hi, t[0]))
    return out


def _value_at(mem: Memory, address: int, dtype: str, extra: dict) -> float | None:
    v = _num(read_scalar(mem, address, dtype))
    return None if v is None else v * float(extra.get("scale", 1.0) or 1.0)


def _chain_pool(console: Console, mem: Memory, pmap: PointerMap, targets: list[tuple[int, str, dict]],
                label: str) -> list[tuple[list[int], str, dict]]:
    """Cadenas de punteros hacia todas las direcciones (búsqueda conjunta), solo las que llegan ahora."""
    console.say(f"    buscando cadenas de punteros hacia {len(targets)} direcciones (tarda un poco)…")
    anchors = SEARCH.get("anchors") or []
    found = find_chains_multi(mem, pmap, [a for a, _dt, _ex in targets], max_depth=SEARCH["max_depth"],
                              max_offset=SEARCH["max_offset"], max_nodes=SEARCH["max_nodes"] * 2,
                              max_results=100, anchors=anchors, anchors_only=bool(anchors))
    pool, seen = [], set()
    for a, dt, extra in targets:
        for c in found.get(a, []):
            if tuple(c) not in seen and resolve(mem, c) == a:
                seen.add(tuple(c))
                pool.append((c, dt, extra))
    console.say(f"    {len(pool)} cadenas de punteros hacia {label}")
    return pool


def _check_pool(console: Console, mem: Memory, pool: list, want: float, tol: float, why: str) -> list:
    """Se queda con las cadenas que leen `want` (± `tol`) ahora."""
    readers: dict[str, object] = {}
    keep = []
    for c, dt, extra in pool:
        if dt not in readers:
            readers[dt] = _raw_reader(mem, dt)
        v = _num(readers[dt](to_hex(c)))  # type: ignore[operator]
        if v is not None and abs(v * float(extra.get("scale", 1.0) or 1.0) - want) <= tol:
            keep.append((c, dt, extra))
    gone = len(pool) - len(keep)
    console.say(f"    {why}: siguen {len(keep)} de {len(pool)} cadenas"
                + (f" (se descartan {gone})" if gone else ""))
    return keep


def _ask_changed(console: Console, texts: dict, previous: float | None, min_change: float) -> float:
    """Pregunta el valor tras cambiar de tema; si es casi el de antes, pide otro (dos veces como mucho)."""
    v = console.ask_float(_txt(texts["reload"]))
    for _ in range(2):
        if previous is None or abs(v - previous) >= min_change:
            break
        console.say(texts["same"])
        v = console.ask_float(texts["retry"])
    return v


def _check_chains(console: Console, mem: Memory, pool: list, field: str, deck: int, other: int,
                  cur: dict, reload_first: bool, ts: TrackSet | None = None) -> list:
    """Comprobación de las cadenas con acciones que mueven los objetos "de trabajo" de Rekordbox."""
    texts = _stable_texts(field, deck, other, ts)
    tol = STABLE_TOL[field]
    if reload_first and pool:
        cur["v"] = _ask_changed(console, texts, cur["v"], MIN_CHANGE[field])
        pool = _check_pool(console, mem, pool, cur["v"], tol, f"tras cargar otro tema en el deck {deck}")
    if pool:
        console.action(_txt(texts["other"]))
        pool = _check_pool(console, mem, pool, cur["v"], tol, f"tras usar el deck {other}")
    if pool:
        cur["v"] = console.ask_float(texts["change"])
        pool = _check_pool(console, mem, pool, cur["v"], tol, f"tras {texts['changed']}")
    return pool


SHAPE_TOLERANCE = 0x40


def shape_hints(out_dir: Path, version: str, field: str, deck: int) -> list[list[int]]:
    """Cadenas del mismo dato y deck en los archivos de offsets de OTRAS versiones de `out_dir`
    (cualquier serie): solo para ordenar las candidatas por su forma, nunca se usan tal cual."""
    out: list[list[int]] = []
    for p in sorted(Path(out_dir).glob("*.json")):
        if p.name.startswith("_") or p.name.endswith(".candidates.json") or p.stem == version:
            continue
        try:
            spec = json.loads(p.read_text(encoding="utf-8"))["decks"][str(deck)][field]
            out.append([int(x, 16) for x in spec["chain"]])
        except Exception:
            continue
    return out


def _common_prefix(a: list[int], b: list[int]) -> int:
    n = 0
    for x, y in zip(a[:-1], b[:-1]):
        if x != y:
            break
        n += 1
    return n


def rank_stable(pool: list, field: str, deck: int, known: dict, previous: dict | None,
                hints: list[list[int]] | None = None, shapes: list[list[int]] | None = None) -> list:
    """Ordena las cadenas comprobadas: (1) misma estructura que el mismo dato en otro deck (cambia
    un solo desplazamiento, que no es el último), (2) mismos desplazamientos que en una versión
    cercana (`hints`; solo cambia la dirección del módulo), (3) ya salieron en una calibración
    anterior, (4) comparten objeto con otro dato del mismo deck (en 7.2.3 BPM y posición), (5) más
    cortas."""
    prev = {tuple(c) for c in (previous or {}).get("chains", [])}
    tails = {tuple(h[1:]) for h in (hints or []) if len(h) > 1}
    same_field = [[int(x, 16) for x in spec["chain"]] for (f, d), spec in known.items()
                  if f == field and d is not None and d != deck]
    same_deck = [[int(x, 16) for x in spec["chain"]] for (f, d), spec in known.items()
                 if d == deck and f != field]

    def mirror(c: list[int]) -> bool:
        for k in same_field:
            if len(k) == len(c):
                diff = [i for i, (x, y) in enumerate(zip(k, c)) if x != y]
                if len(diff) == 1 and (diff[0] < len(c) - 1 or len(c) == 1):
                    return True
        return False

    def shared(c: list[int]) -> int:
        best = max((_common_prefix(c, k) for k in same_deck), default=0)
        return best if best >= 2 else 0

    def similar(c: list[int]) -> bool:
        """Misma forma que en otra versión (aunque sea de otra serie): mismo número de niveles, mismo
        desplazamiento final y los intermedios casi iguales. Visto en 7.3.0: la buena era
        [base, 0x0, 0x2c0, 0x1a0] (7.2.3: [base, 0x0, 0x2b0, 0x1a0]) y se eligió otra más corta."""
        for k in (shapes if shapes is not None else SEARCH.get("shape_hints", {}).get((field, deck), [])):
            if len(k) == len(c) and len(c) > 1 and k[-1] == c[-1] and all(
                    abs(x - y) <= SHAPE_TOLERANCE for x, y in zip(k[1:-1], c[1:-1])):
                return True
        return False

    return sorted(pool, key=lambda p: (not mirror(p[0]), tuple(p[0][1:]) not in tails, not similar(p[0]),
                                       tuple(to_hex(p[0])) not in prev, -shared(p[0]),
                                       len(p[0]), sum(p[0][1:]), p[0][0]))


def find_stable(console: Console, mem: Memory, field: str, deck: int, get_pmap: Callable[[], PointerMap],
                known: dict, previous: dict | None = None,
                hints: list[list[int]] | None = None,
                tracks: TrackSet | None = None) -> list[tuple[list[int], str, dict]]:
    """BPM o posición de un deck: cadenas comprobadas, de la mejor a la peor (vacío = no encontrado)."""
    other = 2 if deck == 1 else 1
    if field == "bpm" and tracks is not None:
        ranked = _find_stable_bpm_known(console, mem, deck, get_pmap, known, previous, hints, tracks)
        if ranked is not None:
            return ranked
        console.say("    Se sigue escribiendo el BPM que muestra el deck (con temas cualesquiera).")
        tracks.forget(deck, other)
        tracks = None
    texts = _stable_texts(field, deck, other, tracks)
    tol = STABLE_TOL[field]
    scan = scan_bpm if field == "bpm" else scan_position
    groups, last = scan(console, mem, deck)
    targets = _stable_targets(mem, groups)
    if not targets:
        console.say(f"    ✗ No se encontró {texts['what']}. Puedes repetir este paso más tarde.")
        return []
    console.say(f"    {len(targets)} direcciones tienen {texts['what']}. Ahora se comprueba cuáles siguen "
                "valiendo al cambiar de tema (las copias temporales se descartan).")
    cur = {"v": _ask_changed(console, texts, last, MIN_CHANGE[field])}
    kept = [t for t in targets if (v := _value_at(mem, *t)) is not None and abs(v - cur["v"]) <= tol]
    console.say(f"    {len(kept)} direcciones siguen teniendo {texts['what']} con el tema nuevo"
                + (f"; se descartan {len(targets) - len(kept)} (copias del tema anterior)"
                   if len(kept) < len(targets) else ""))
    pool: list = []
    if kept:
        pool = _chain_pool(console, mem, get_pmap(), kept[:MAX_STABLE_TARGETS], texts["label"])
        pool = _check_chains(console, mem, pool, field, deck, other, cur, reload_first=False, ts=tracks)
    if not pool:
        console.say(f"    Ninguna dirección fija sirve: {texts['what']} debe de estar en un objeto que se crea "
                    "con cada tema. Se busca otra vez con el tema cargado ahora.")
        groups, cur["v"] = scan(console, mem, deck, first=cur["v"])
        targets = _stable_targets(mem, groups)[:MAX_STABLE_TARGETS]
        if targets:
            pool = _chain_pool(console, mem, get_pmap(), targets, texts["label"])
            pool = _check_chains(console, mem, pool, field, deck, other, cur, reload_first=True, ts=tracks)
    if not pool:
        console.say(f"    ✗ {texts['label']}: ninguna cadena de punteros sigue funcionando después de cambiar "
                    "de tema. Vuelve a intentarlo; si se repite, hay que buscar más hondo (línea de órdenes: "
                    "--depth 7 --max-offset 0x2000).")
        return []
    ranked = rank_stable(pool, field, deck, known, previous, hints)
    console.say(f"    ✓ {texts['label']}: {len(ranked)} cadenas comprobadas; mejor: {to_hex(ranked[0][0])}")
    return ranked


# --- BPM con el set de temas (sin escribir valores) ---------------------------------------------
ZERO_PITCH = " y deja el pitch/tempo en 0 % (tempo original; pulsa en el % para resetearlo)"
MOVE_PITCH = "Deck {deck}: mueve un poco el slider de pitch/tempo (p. ej. a +3 %)"


def _moved(v, x: float):
    """El BPM cambió con el pitch (y sigue siendo un BPM de ese tema)."""
    d = np.abs(np.asarray(v, dtype=np.float64) - x)
    return (d >= 0.05) & (d <= 0.5 * x)


def _bpm_scan_known(console: Console, mem: Memory, deck: int, ts: TrackSet,
                    change_track: bool) -> list[tuple[Candidates, dict]] | None:
    """Direcciones con el BPM del deck usando el set: el valor exacto del tema a pitch 0 %, el de
    otro tema (`change_track`: caen las copias del anterior) y un movimiento del pitch (caen las que
    guardan el BPM original del tema). None = el BPM del tema no aparece."""
    t = None if change_track else ts.current(deck)
    if t is None:
        t = ts.next(deck)
        console.action(ts.load(deck, t, ZERO_PITCH))
    else:
        console.action(f"Deck {deck}: deja el pitch/tempo en 0 % (tempo original; pulsa en el % para resetearlo)")
    cands = [first_scan(mem, dt, approx(t.bpm, 0.06), save_as="a") for dt in ("f32", "f64")]
    console.say("    " + ", ".join(_summary(c) for c in cands))
    if not any(len(c) for c in cands):
        console.say(f"    ✗ No aparece el BPM de {t.name} ({t.bpm:.2f}): ¿está cargado en el deck {deck} con el "
                    "pitch/tempo a 0 %? Si el tema tiene BPM variable, elige otro en «Temas de calibración».")
        return None
    if change_track:
        n0 = sum(len(c) for c in cands)
        t = ts.next(deck)
        console.action(ts.load(deck, t, " (con el pitch/tempo en 0 %)"))
        cands = [refine(mem, c, lambda v, s, x=t.bpm: np.abs(v.astype(np.float64) - x) <= 0.06) for c in cands]
        n = sum(len(c) for c in cands)
        console.say(f"    {n} direcciones siguen teniendo el BPM con {t.name}"
                    + (f"; se descartan {n0 - n} (copias del tema anterior)" if n < n0 else ""))
        if not n:
            return []
    console.action(MOVE_PITCH.format(deck=deck))
    cands = [refine(mem, c, lambda v, s, x=t.bpm: _moved(v, x)) for c in cands]
    console.say(f"    {sum(len(c) for c in cands)} direcciones cambian con el pitch "
                "(se descartan las que guardan el BPM original del tema)")
    return [(c, {}) for c in cands if len(c)]


def _pool_values(mem: Memory, pool: list) -> list[float | None]:
    readers: dict[str, object] = {}
    out: list[float | None] = []
    for c, dt, extra in pool:
        if dt not in readers:
            readers[dt] = _raw_reader(mem, dt)
        v = _num(readers[dt](to_hex(c)))  # type: ignore[operator]
        out.append(None if v is None else v * float(extra.get("scale", 1.0) or 1.0))
    return out


def _keep_pool(console: Console, mem: Memory, pool: list, before: list, ok, why: str) -> tuple[list, list]:
    """Cadenas cuyo valor nuevo cumple `ok(nuevo, anterior)`, y sus valores nuevos."""
    now = _pool_values(mem, pool)
    keep = [(p, v) for p, b, v in zip(pool, before, now) if v is not None and b is not None and ok(v, b)]
    gone = len(pool) - len(keep)
    console.say(f"    {why}: siguen {len(keep)} de {len(pool)} cadenas" + (f" (se descartan {gone})" if gone else ""))
    return [p for p, _v in keep], [v for _p, v in keep]


def _check_chains_known(console: Console, mem: Memory, pool: list, deck: int, other: int, ts: TrackSet) -> list:
    """Cadenas del BPM con el set, sin escribir nada: (1) un tema en el otro deck y su pitch → no
    cambia; (2) otro tema en este deck sin tocar el pitch → BPM del tema nuevo con el mismo pitch (o
    sin pitch, si Rekordbox lo quita al cargar); (3) mover el pitch → cambia."""
    if not pool:
        return pool
    vals = _pool_values(mem, pool)
    console.action(ts.load(other, ts.next(other), f" y mueve un poco su pitch/tempo (no toques el deck {deck})"))
    pool, vals = _keep_pool(console, mem, pool, vals, lambda v, b: abs(v - b) <= 0.06, f"tras usar el deck {other}")
    if pool:
        before = ts.current(deck)
        t = ts.next(deck)
        console.action(ts.load(deck, t, " (no toques el pitch/tempo)"))
        ratio = t.bpm / before.bpm if before is not None else None
        pool, vals = _keep_pool(
            console, mem, pool, vals,
            lambda v, b: abs(v - t.bpm) <= 0.06 or (ratio is not None and abs(v - b * ratio) <= 0.06),
            f"tras cargar {t.name} en el deck {deck}")
    if pool:
        x = ts.current(deck).bpm
        console.action(f"Deck {deck}: mueve otra vez el slider de pitch/tempo")
        pool, vals = _keep_pool(console, mem, pool, vals, lambda v, b: abs(v - b) >= 0.05 and abs(v - x) <= 0.5 * x,
                                "tras mover el pitch")
    return pool


def _find_stable_bpm_known(console: Console, mem: Memory, deck: int, get_pmap: Callable[[], PointerMap],
                           known: dict, previous: dict | None, hints: list[list[int]] | None,
                           ts: TrackSet) -> list[tuple[list[int], str, dict]] | None:
    """`find_stable` del BPM con el set de temas. None = el BPM del set no aparece en memoria."""
    other = 2 if deck == 1 else 1
    pool: list = []
    for change_track in (True, False):
        groups = _bpm_scan_known(console, mem, deck, ts, change_track)
        if groups is None:
            return None                      # el BPM del tema no está en memoria: el set no sirve aquí
        targets = _stable_targets(mem, groups)[:MAX_STABLE_TARGETS]
        if targets:
            pool = _chain_pool(console, mem, get_pmap(), targets, "BPM")
            pool = _check_chains_known(console, mem, pool, deck, other, ts)
        if pool:
            break
        if change_track:
            console.say("    Ninguna dirección fija sirve: el BPM debe de estar en un objeto que se crea con cada "
                        "tema. Se busca otra vez con el tema cargado ahora.")
    if not pool:
        console.say("    ✗ BPM: ninguna cadena de punteros sigue funcionando después de cambiar de tema. Vuelve a "
                    "intentarlo; si se repite, hay que buscar más hondo (línea de órdenes: --depth 7 "
                    "--max-offset 0x2000).")
        return []
    ranked = rank_stable(pool, "bpm", deck, known, previous, hints)
    console.say(f"    ✓ BPM: {len(ranked)} cadenas comprobadas; mejor: {to_hex(ranked[0][0])}")
    return ranked


def build_offsets(version: str, found: list[Found], chains: dict[tuple, list[int]]) -> dict:
    out: dict = {"version": version, "module": "rekordbox.exe", "pointer_size": 8,
                 "decks": {}, "global": {}}
    done = set()
    for f in found:
        chain = chains.get((f.field, f.deck))
        if chain is None or (f.field, f.deck) in done:
            continue
        done.add((f.field, f.deck))
        spec = {"chain": to_hex(chain), "type": f.dtype, **f.extra}
        if f.deck is None:
            out["global"][f.field] = spec
        else:
            out["decks"].setdefault(str(f.deck), {})[f.field] = spec
    return out


def merge_into_file(path: Path, data: dict) -> None:
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        for d, fields in data["decks"].items():
            old.setdefault("decks", {}).setdefault(d, {}).update(fields)
        old.setdefault("global", {}).update(data["global"])
        data = old
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


class _Access:
    """Adaptador Memory -> MemoryAccess de la app (solo lectura)."""

    def __init__(self, mem: Memory):
        self.mem = mem
        self.module_base = mem.module_base
        self.module_size = getattr(mem, "module_size", 0)
        self.pointer_size = mem.pointer_size

    vtable_scan_sync = True      # --validate: buscar los objetos por vtable al momento

    def regions(self):
        return self.mem.regions()

    def read_bytes(self, a: int, n: int) -> bytes:
        from rkbx_practice.memory.reader import MemoryReadError
        data = self.mem.read(a, n)
        if data is None:
            raise MemoryReadError(hex(a))
        return data


def validate_file(console: Console, mem: Memory, path: Path) -> None:
    from rkbx_practice.memory.offsets import OffsetTable
    from rkbx_practice.memory.reader import read_field
    table = OffsetTable.from_dict(json.loads(path.read_text(encoding="utf-8")))
    acc = _Access(mem)
    for deck in table.supported_decks():
        for name, spec in table.deck_fields(deck).items():
            try:
                console.say(f"  deck {deck} {name:<10} = {read_field(acc, spec)!r}")
            except Exception as exc:  # noqa: BLE001
                console.say(f"  deck {deck} {name:<10} ✗ {exc}")
    for name, spec in table.globals.items():
        try:
            console.say(f"  global {name:<10} = {read_field(acc, spec)!r}")
        except Exception as exc:  # noqa: BLE001
            console.say(f"  global {name:<10} ✗ {exc}")


# Parámetros de la búsqueda de cadenas (ajustables con --depth / --max-offset).
SEARCH = {"max_depth": 6, "max_offset": 0x1000, "max_results": 5000, "max_nodes": 20000}

ALL_FIELDS = ["track_path", "bpm", "position", "fader", "eq_low", "is_master", "crossfader"]
# Opcionales (efectos de la controladora): solo con --fields, para no alargar la ejecución por defecto.
FX_FIELDS = ["gain", "color_fx", "fx_on", "color_fx_type", "beat_fx_on", "beat_fx_type", "beat_fx_beat",
             "beat_fx_channel", "beat_fx_level"]
EQ_FIELDS = ["eq_high", "eq_mid", "eq_low"]
FIELD_GROUPS = {
    "fx": FX_FIELDS,
    "eq": EQ_FIELDS,
    "beat_fx": [f for f in FX_FIELDS if f.startswith("beat_fx_")],
    "sound_color_fx": ["color_fx", "color_fx_type"],
}

# Controles continuos opcionales: (mínimo, máximo, centro, nombre). `{d}` = deck.
RANGE_SCANS = {
    "eq_high": ("Gira el EQ de agudos (HI) del deck {d} al mínimo",
                "Gira el EQ de agudos (HI) del deck {d} al máximo",
                "Pon el EQ de agudos (HI) del deck {d} en el centro", "EQ de agudos"),
    "eq_mid": ("Gira el EQ de medios (MID) del deck {d} al mínimo",
               "Gira el EQ de medios (MID) del deck {d} al máximo",
               "Pon el EQ de medios (MID) del deck {d} en el centro", "EQ de medios"),
    "eq_low": ("Gira el EQ de graves (LOW) del deck {d} al mínimo",
               "Gira el EQ de graves (LOW) del deck {d} al máximo",
               "Pon el EQ de graves (LOW) del deck {d} en el centro", "EQ de graves"),
    "gain": ("Gira el TRIM (ganancia) del deck {d} al mínimo (del todo a la izquierda)",
             "Gira el TRIM (ganancia) del deck {d} al máximo (del todo a la derecha)",
             "Pon el TRIM (ganancia) del deck {d} en el centro", "TRIM"),
    "color_fx": ("Gira el knob COLOR del deck {d} del todo a la izquierda",
                 "Gira el knob COLOR del deck {d} del todo a la derecha",
                 "Pon el knob COLOR del deck {d} en el centro (efecto apagado)", "knob COLOR"),
    "beat_fx_level": ("Gira el knob LEVEL/DEPTH del Beat FX al mínimo (del todo a la izquierda)",
                      "Gira el knob LEVEL/DEPTH del Beat FX al máximo (del todo a la derecha)",
                      "Pon el knob LEVEL/DEPTH del Beat FX en el centro", "LEVEL/DEPTH del Beat FX"),
}
FLAG_TEXTS = {
    "beat_fx_on": ("Enciende el Beat FX (botón BEAT FX ON/OFF: que parpadee/se ilumine)",
                   "Apaga el Beat FX (botón BEAT FX ON/OFF)"),
    # DDJ-FLX4 (visto en real): el ON va por canal; el «apagado» es quitar ese canal con el FX encendido.
    "fx_on": ("Con el Beat FX ENCENDIDO, marca SOLO el canal {d} en los botones de canal del Beat FX",
              "Con el Beat FX ENCENDIDO, marca SOLO otro canal (no el {d})"),
}


def flag_texts(field: str, deck: int | None) -> tuple[str, str]:
    on_t, off_t = FLAG_TEXTS[field]
    return on_t.format(d=deck), off_t.format(d=deck)


def expand_fields(fields: list[str]) -> list[str]:
    """Sustituye los grupos (`fx`, `beat_fx`, `sound_color_fx`) por sus campos, sin repetir."""
    out: list[str] = []
    for f in fields:
        for x in FIELD_GROUPS.get(f, [f]):
            if x not in out:
                out.append(x)
    return out


def _scan_enum_field(console: Console, mem: Memory, field: str) -> list[Found]:
    spec = ENUM_SPECS[field]
    console.say(f"\n===== {spec['title']} =====\nNo toques otros controles mientras tanto.")
    cands, names = scan_enum(console, mem, spec)
    picks = _enum_picks(console, mem, cands, names, spec["label"], limit=40)
    floats = [p for p in picks if "labels" not in p[2]]
    picks = label_more(console, mem, picks, spec["more"]) + floats[:10]
    return [Found(field, None, addr, dt, ex) for addr, dt, ex in picks]


# Datos por deck y globales que sabe buscar el asistente, en el orden en que se piden.
# (EQ LOW antes que HI/MID: de su dirección se deducen las otras dos.)
DECK_FIELDS = ["track_path", "bpm", "position", "fader", "eq_low", "eq_high", "eq_mid", "gain", "color_fx",
               "fx_on", "is_master"]
GLOBAL_FIELDS = ["master_deck", "crossfader", "color_fx_type", "beat_fx_on", "beat_fx_type", "beat_fx_beat",
                 "beat_fx_channel", "beat_fx_level"]


def make_plan(decks: list[int], fields: list[str]) -> list[tuple[str, int | None]]:
    """Lista (dato, deck) a partir de decks × datos (modo de siempre de la línea de órdenes)."""
    plan: list[tuple[str, int | None]] = [(f, d) for d in decks for f in DECK_FIELDS
                                          if f in fields and f != "is_master"]
    if "is_master" in fields and len(decks) > 1:
        plan += [("is_master", d) for d in decks]
    plan += [(f, None) for f in GLOBAL_FIELDS if f in fields and f != "master_deck"]
    return plan


# ---------------------------------------------------------------------------
# Deducir otros decks (pedido del usuario: «después de calibrar el deck 1, que intente todos los decks»)
# ---------------------------------------------------------------------------
# Rekordbox guarda los datos de cada deck en tablas o listas: el mismo dato de otro deck suele estar a
# un paso fijo (7.2.3: faders cada 8 bytes, EQ cada 0x18, la lista de decks cada 8). Se prueban esos
# pasos en cada nivel de la cadena y se COMPRUEBA con 2-3 acciones rápidas; si nada encaja, búsqueda
# completa como siempre.
DEDUCE_STRIDES = [0x8, 0x10, 0x18, 0x20, 0x28, 0x30, 0x40, 0x50, 0x60, 0x80, 0x100]
SAME_DECK_EQ_DELTAS = [-0x10, -0x8, 0x8, 0x10, -0x18, 0x18, -0x20, 0x20]
# Posición dentro del mismo objeto que el BPM del deck (7.2.3: BPM en +0x1a0, posición en +0x138).
# Visto por el usuario en 7.3: la cadena del BPM sobrevive al reinicio y la de la posición no, así que
# se prueba primero la posición junto al BPM ya calibrado (misma cadena, otro desplazamiento final).
POSITION_FROM_BPM = -0x68
POSITION_NEAR_BPM_SPAN = 0x300
POSITION_TYPES = [{"type": "f64"}, {"type": "f64", "scale": 0.001}, {"type": "f32"}]
DEDUCIBLE = {"track_path", "bpm", "position", "fader", "eq_low", "eq_high", "eq_mid", "gain", "color_fx", "fx_on"}
# Datos globales que se pueden comprobar con unas pocas acciones si hay una versión cercana.
NEARBY_GLOBALS = {"crossfader", "beat_fx_level", "beat_fx_on"}
CROSSFADER_TEXTS = ("Lleva el crossfader del todo a la IZQUIERDA (lado A)",
                    "Lleva el crossfader del todo a la DERECHA (lado B)", "Pon el crossfader en el centro")


def deduce_candidates(field: str, deck: int, known: dict) -> list[dict]:
    """Especificaciones candidatas para (dato, deck) a partir de lo ya calibrado en otros decks."""
    out: list[dict] = []
    seen: set[tuple] = {tuple(spec["chain"]) for (f, _d), spec in known.items() if f == field}

    def add(spec: dict, chain: list[int]) -> None:
        h = tuple(hex(x) for x in chain)
        if min(chain) >= 0 and h not in seen:
            seen.add(h)
            out.append(dict(spec, chain=list(h)))

    others = sorted((b for (f, b) in known if f == field and b is not None and b != deck),
                    key=lambda b: (abs(b - deck), b))
    for b in others[:1]:
        spec = known[(field, b)]
        chain = [int(x, 16) for x in spec["chain"]]
        k = deck - b
        idxs = [0] if len(chain) == 1 else range(len(chain) - 1)
        strides = ([1, 2, 4] if field == "fx_on" else []) + DEDUCE_STRIDES   # flags de 1 byte seguidos
        for st in strides:
            for i in idxs:
                c = list(chain)
                c[i] += st * k
                add(spec, c)
    if field in ("eq_high", "eq_mid") and ("eq_low", deck) in known:
        spec = known[("eq_low", deck)]
        chain = [int(x, 16) for x in spec["chain"]]
        order = [-0x10, -0x8] if field == "eq_high" else [-0x8, -0x10]
        for delta in order + [d for d in SAME_DECK_EQ_DELTAS if d not in order]:
            c = list(chain)
            c[-1] += delta
            add(spec, c)
    if field == "position" and ("bpm", deck) in known:
        chain = [int(x, 16) for x in known[("bpm", deck)]["chain"]]
        if len(chain) > 1:
            deltas = sorted(range(-POSITION_NEAR_BPM_SPAN, POSITION_NEAR_BPM_SPAN + 1, 8),
                            key=lambda d: (d != POSITION_FROM_BPM, abs(d), d))
            for kind in POSITION_TYPES:
                for delta in deltas:
                    if delta == 0:
                        continue
                    c = list(chain)
                    c[-1] += delta
                    h = tuple(hex(x) for x in c) + (kind["type"], kind.get("scale", 1))
                    if min(c) >= 0 and h not in seen:
                        seen.add(h)
                        out.append(dict(kind, chain=[hex(x) for x in c]))
    return out


def verify_deduced(console: Console, mem: Memory, field: str, deck: int | None, cands: list[dict],
                   nearby: tuple[str, dict] | None = None, tracks: TrackSet | None = None) -> dict | None:
    """Comprueba con unas pocas acciones cuál de las candidatas lee de verdad (dato, deck).

    `nearby` = (versión, especificación) del mismo dato en una versión cercana de la misma serie
    (decisión del usuario): se prueba la primera. Como no se sabe cómo se calibró allí, con BPM y
    posición se comprueba además que la cadena aguanta un cambio de tema y el otro deck."""
    near_chain = None
    if nearby is not None:
        near_chain = list(nearby[1]["chain"])
        cands = [nearby[1]] + [c for c in cands if list(c["chain"]) != near_chain]
    if not cands:
        return None
    if nearby is None:
        what = f"{len(cands)} direcciones deducidas de otro deck"
    elif len(cands) == 1:
        what = f"la dirección de Rekordbox {nearby[0]}"
    else:
        what = f"{len(cands)} direcciones (la de Rekordbox {nearby[0]} y deducidas de otro deck)"
    console.say(f"    {field}{'' if deck is None else f' (deck {deck})'}: probando {what} (unas pocas acciones)…")
    readers: dict[str, object] = {}

    def read(spec):
        t = spec["type"]
        if t not in readers:
            readers[t] = _raw_reader(mem, t)
        return readers[t](spec["chain"])  # type: ignore[operator]

    alive = list(cands)
    if field == "track_path" and tracks is not None and tracks.has_paths:
        for _ in range(2):                       # dos temas del set: solo vale la ruta exacta de cada uno
            t = tracks.next(deck)
            console.action(tracks.load(deck, t))
            alive = [c for c in alive if t.path_matches(read(c))]
            if not alive:
                break
    elif field == "bpm" and tracks is not None:
        def same(c, x):
            v = _num(read(c))
            return v is not None and abs(v * float(c.get("scale", 1.0) or 1.0) - x) <= 0.06
        t = tracks.next(deck)
        console.action(tracks.load(deck, t, ZERO_PITCH))
        alive = [c for c in alive if same(c, t.bpm)]
        if alive:
            t = tracks.next(deck)
            console.action(tracks.load(deck, t, " (con el pitch/tempo en 0 %)"))
            alive = [c for c in alive if same(c, t.bpm)]
        if alive:
            console.action(MOVE_PITCH.format(deck=deck))
            alive = [c for c in alive if _num(read(c)) is not None
                     and bool(_moved(_num(read(c)) * float(c.get("scale", 1.0) or 1.0), t.bpm))]
        alive = _strict_check(console, mem, field, deck, alive, None, near_chain, tracks)
    elif field == "track_path":
        if tracks is not None:
            tracks.forget(deck)
        console.action(f"Carga un tema en el deck {deck}")
        first = {i: read(c) for i, c in enumerate(alive)}
        console.action(f"Carga OTRO tema distinto en el deck {deck}")
        keep = []
        for i, c in enumerate(alive):
            a, b = first[i], read(c)
            if isinstance(a, str) and isinstance(b, str) and "anlz" in a.lower() and "anlz" in b.lower() and a != b:
                keep.append((i, c))
        if keep:
            # Rekordbox guarda también el tema ANTERIOR del deck: solo la posición del tema actual
            # vuelve a mostrar el primero al recargarlo.
            console.action(f"Vuelve a cargar en el deck {deck} el PRIMER tema que cargaste en este paso")
            keep = [(i, c) for i, c in keep if read(c) == first[i]]
        alive = [c for _i, c in keep]
    elif field == "bpm":
        for n in range(2):
            text = (f"Deck {deck}: con un tema cargado, escribe el BPM que muestra el deck (p. ej. 128.00)" if n == 0
                    else f"Deck {deck}: mueve el slider de pitch/tempo y escribe el nuevo BPM que muestra")
            want = console.ask_float(text)
            alive = [c for c in alive
                     if _num(read(c)) is not None and abs(_num(read(c)) * float(c.get("scale", 1.0) or 1.0) - want) < 0.06]
            if not alive:
                break
        alive = _strict_check(console, mem, field, deck, alive, want, near_chain, tracks)
    elif field == "position":
        for n in range(2):
            text = (f"Deck {deck}: reproduce unos segundos, PAUSA y escribe el tiempo transcurrido que muestra el deck"
                    if n == 0 else f"Deck {deck}: reproduce otro poco, PAUSA y escribe el tiempo transcurrido")
            want = console.ask_float(text)
            alive = [c for c in alive
                     if _num(read(c)) is not None and abs(_num(read(c)) * float(c.get("scale", 1.0) or 1.0) - want) < 0.35]
            if not alive:
                break
        alive = _strict_check(console, mem, field, deck, alive, want, near_chain, tracks)
    elif field in FLAG_TEXTS:
        on_t, off_t = flag_texts(field, deck)
        for text, want_on in ((on_t, True), (off_t, False), (on_t, True)):
            console.action(text)
            alive = [c for c in alive if _num(read(c)) is not None and (_num(read(c)) == 1) == want_on]
    else:
        if field == "fader":
            hi_t, lo_t, mid_t = (f"Sube el fader de canal del deck {deck} del todo",
                                 f"Baja el fader de canal del deck {deck} del todo",
                                 f"Pon el fader de canal del deck {deck} más o menos a la mitad")
        elif field == "crossfader":
            lo_t, hi_t, mid_t = CROSSFADER_TEXTS
        else:
            lo_s, hi_s, mid_s, _label = RANGE_SCANS[field]
            hi_t, lo_t, mid_t = hi_s.format(d=deck), lo_s.format(d=deck), mid_s.format(d=deck)
        vals: dict[int, list] = {i: [] for i in range(len(alive))}
        for text in (hi_t, lo_t, mid_t):
            console.action(text)
            for i, c in enumerate(alive):
                vals[i].append(_num(read(c)))
        keep = []
        for i, c in enumerate(alive):
            v_hi, v_lo, v_mid = vals[i]
            lo, hi = sorted((c.get("map") or [0.0, 1.0])[:2])
            span = hi - lo
            if None in (v_hi, v_lo, v_mid) or span <= 0:
                continue
            ok_hi = abs(v_hi - (c.get("map") or [0, 1])[1]) <= 0.12 * span
            ok_lo = abs(v_lo - (c.get("map") or [0, 1])[0]) <= 0.12 * span
            if ok_hi and ok_lo and lo + 0.03 * span < v_mid < hi - 0.03 * span:
                keep.append(c)
        alive = keep
    if not alive:
        console.say("    ✗ ninguna dirección probada encaja: se hace la búsqueda completa.")
        return None
    if near_chain is not None and list(alive[0]["chain"]) == near_chain:
        console.say(f"    ✓ vale la de Rekordbox {nearby[0]} ({' '.join(alive[0]['chain'])}).")
        spec = {k: v for k, v in alive[0].items() if not k.startswith("_")}
        return dict(spec, _note=f"De Rekordbox {nearby[0]}, comprobada en esta versión al calibrar.")
    console.say(f"    ✓ encontrada por deducción ({' '.join(alive[0]['chain'])}).")
    return alive[0]


def _strict_check(console: Console, mem: Memory, field: str, deck: int, alive: list[dict], want: float | None,
                  near_chain: list[str] | None, tracks: TrackSet | None = None) -> list[dict]:
    """BPM/posición con la cadena de otra versión: también tiene que aguantar otro tema y el otro deck
    (las deducidas de otro deck ya vienen de una cadena comprobada así)."""
    if near_chain is None or not any(list(c["chain"]) == near_chain for c in alive):
        return alive
    pool = [([int(x, 16) for x in c["chain"]], c["type"], c) for c in alive]
    other = 2 if deck == 1 else 1
    if field == "bpm" and tracks is not None:
        pool = _check_chains_known(console, mem, pool, deck, other, tracks)
    else:
        pool = _check_chains(console, mem, pool, field, deck, other, {"v": want}, reload_first=True, ts=tracks)
    return [c for _chain, _dt, c in pool]


def load_known(path: Path) -> dict:
    """(dato, deck) → especificación, de un <versión>.json (deck None = global)."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return known_from_data(data)


def known_from_data(data: dict) -> dict:
    known = {(f, int(d)): spec for d, fields in (data.get("decks") or {}).items() if str(d).isdigit()
             for f, spec in fields.items() if isinstance(spec, dict) and spec.get("chain")}
    known.update({(f, None): spec for f, spec in (data.get("global") or {}).items()
                  if isinstance(spec, dict) and spec.get("chain")})
    return known


def nearby_from_dir(out_dir: Path, version: str) -> tuple[str, dict] | None:
    """(versión, datos) de la versión más cercana de la misma serie que haya en `out_dir`."""
    from ..memory.offset_store import nearby_choices, nearby_local
    local = nearby_local([Path(out_dir)], version)
    for v in nearby_choices(local, [], version):
        return v, local[v][1]
    return None


def run(mem: Memory, version: str, decks: list[int], fields: list[str], console: Console,
        out_dir: Path, plan: list[tuple[str, int | None]] | None = None,
        on_saved: Callable[[Path, list[Found]], None] | None = None,
        nearby: tuple[str, dict] | None = None, find_nearby: bool = True,
        tracks: list[CalTrack] | None = None) -> Path:
    """Busca cada dato del plan y **lo guarda en cuanto termina** (decisión del usuario: no se pierde
    lo hecho si se cancela o falla después). Volver a calibrar un dato lo sustituye.

    `nearby` = (versión, datos de su <versión>.json) de una versión cercana de la misma serie (si no
    se da y `find_nearby`, se busca en `out_dir`): cada dato prueba primero la dirección de esa
    versión con unas pocas acciones (decisión del usuario, diciembre 2026).

    `tracks` = set fijo de temas (`tracks.py`): cada paso nombra el tema que hay que cargar y el BPM
    no se escribe."""
    plan = list(plan) if plan is not None else make_plan(decks, fields)
    console = _Tracked(console)
    out = out_dir / f"{version}.json"
    cand_path = candidates_path(out_dir, version)
    plan_decks = sorted({d for _f, d in plan if d is not None})
    max_deck = max(plan_decks or decks or [2])
    state: dict = {"pmap": None, "pmap_epoch": -1, "found": [], "known": load_known(out)}
    console.say(f"Rekordbox {version} · módulo en 0x{mem.module_base:X} · decks {plan_decks or decks}")
    ts = TrackSet(tracks) if tracks else None
    if ts is not None:
        console.say(f"Temas de calibración: {ts.describe()}. Tenlos a mano (por ejemplo, en una playlist).")
    if nearby is None and find_nearby:
        nearby = nearby_from_dir(out_dir, version)
    near_known: dict = {}
    if nearby is not None and nearby[0] != version:
        near_known = known_from_data(nearby[1])
        console.say(f"Hay offsets de Rekordbox {nearby[0]} (misma serie): cada dato prueba primero su dirección.")
    mod_lo, mod_hi = mem.module_base, mem.module_base + mem.module_size

    def get_pmap() -> PointerMap:
        """Mapa de punteros de la memoria; se rehace si el usuario ha hecho algo desde el anterior."""
        if state["pmap"] is None or state["pmap_epoch"] != console.epoch:
            console.say("    preparando el mapa de punteros de la memoria (tarda un poco)…")
            state["pmap"] = None                 # libera el anterior antes de hacer el nuevo
            state["pmap"] = PointerMap.build(mem)
            state["pmap_epoch"] = console.epoch
        return state["pmap"]

    def taken(field: str, deck: int) -> set[tuple]:
        """Cadenas del mismo dato en OTROS decks: la misma cadena en dos decks lee el mismo sitio
        (visto en 7.3.0: COLOR del deck 1 y del 2 con la misma cadena)."""
        return {tuple(spec["chain"]) for (f, d), spec in state["known"].items()
                if f == field and d is not None and d != deck}

    def commit(items: list[Found]) -> None:
        """Cadenas de punteros de lo encontrado y escritura inmediata en <versión>.json."""
        if not items:
            return
        # Variables globales del módulo: la dirección ya es estable; no hace falta el mapa de punteros.
        only_static = all(mod_lo <= f.address < mod_hi for f in items) and not SEARCH.get("anchors")
        pmap = None if only_static else get_pmap()
        previous_all = load_candidates(cand_path)
        chains: dict[tuple, list[int]] = {}
        candidates: dict[str, dict] = {}
        for f in items:
            label = f"{f.field}" + (f" deck {f.deck}" if f.deck else "")
            if pmap is None:
                all_chains = [[f.address - mod_lo]]
                console.say(f"    ✓ {label}: variable global del módulo ({to_hex(all_chains[0])})")
            else:
                all_chains = chain_for(console, mem, pmap, f.address, label)
            key = cand_key(f.field, f.deck)
            previous = previous_all.get(key)
            if all_chains and previous:
                # Cadenas que también aparecieron en una sesión anterior de Rekordbox = estables.
                old_set = {tuple(c) for c in previous["chains"]}
                common = [c for c in all_chains if tuple(to_hex(c)) in old_set]
                if common and len(common) < len(all_chains):
                    console.say(f"      {len(common)} de ellas ya aparecieron en la búsqueda anterior: se guardan "
                                "solo esas (solo indica estabilidad si reiniciaste Rekordbox entre medias).")
                    all_chains = common
                elif not common:
                    console.say("      ninguna coincide con la sesión anterior: se sustituyen las candidatas.")
            if pmap is not None and (f.field in ("fader", "crossfader") or f.field.startswith("eq_")
                                     or f.field in RANGE_SCANS):
                describe_object(console, mem, pmap, f.address)
            if all_chains and f.deck is not None:
                used = taken(f.field, f.deck)
                kept = [c for c in all_chains if tuple(to_hex(c)) not in used]
                if len(kept) < len(all_chains):
                    console.say("      se descartan las cadenas que ya usa otro deck para este dato "
                                "(leerían el mismo control).")
                all_chains = kept
            if all_chains:
                chains.setdefault((f.field, f.deck), all_chains[0])
                entry = candidates.setdefault(key, {"field": f.field, "deck": f.deck, "type": f.dtype,
                                                    "extra": f.extra, "chains": [], "chain_meta": {}})
                for c in all_chains:
                    h = to_hex(c)
                    entry["chains"].append(h)
                    # Cada dirección candidata tiene su propio tipo y rango.
                    entry["chain_meta"][" ".join(h)] = {"type": f.dtype, "extra": f.extra}
        data = build_offsets(version, items, chains)
        if not data["decks"] and not data["global"]:
            console.say("    ✗ no se encontró ninguna cadena de punteros estable: no se guarda nada de esto.")
            return
        merge_into_file(out, data)
        save_candidates(cand_path, candidates)
        state["found"] += items
        state["known"].update({(f, int(d)): spec for d, fs in data["decks"].items() for f, spec in fs.items()})
        state["known"].update({(f, None): spec for f, spec in data["global"].items()})
        names = sorted({f"{f.field}" + (f" (deck {f.deck})" if f.deck else "") for f in items
                        if (f.field, f.deck) in chains})
        console.say("    ✓ guardado: " + ", ".join(names))
        if on_saved is not None:
            on_saved(out, items)

    def commit_spec(field: str, deck: int | None, spec: dict) -> None:
        """Guarda una cadena ya conocida (deducida o de una versión cercana, y comprobada) sin buscar
        punteros."""
        data = {"version": version, "module": "rekordbox.exe", "pointer_size": 8,
                "decks": {str(deck): {field: spec}} if deck is not None else {},
                "global": {field: spec} if deck is None else {}}
        merge_into_file(out, data)
        extra = {k: v for k, v in spec.items() if k not in ("chain", "type") and not k.startswith("_")}
        save_candidates(cand_path, {cand_key(field, deck): {
            "field": field, "deck": deck, "type": spec["type"], "extra": extra, "chains": [spec["chain"]],
            "chain_meta": {" ".join(spec["chain"]): {"type": spec["type"], "extra": extra}}}})
        state["known"][(field, deck)] = spec
        addr = resolve(mem, [int(x, 16) for x in spec["chain"]]) or 0
        found = Found(field, deck, addr, spec["type"], extra)
        state["found"].append(found)          # el deck master se busca cerca de los demás datos del deck
        console.say(f"    ✓ guardado: {field}" + (f" (deck {deck})" if deck is not None else ""))
        if on_saved is not None:
            on_saved(out, [found])

    def commit_ranked(field: str, deck: int, ranked: list[tuple[list[int], str, dict]]) -> None:
        """Guarda la mejor cadena comprobada en <versión>.json y las demás como candidatas (--recheck)."""
        used = taken(field, deck)
        ranked = [r for r in ranked if tuple(to_hex(r[0])) not in used]
        if not ranked:
            return
        best, dtype, extra = ranked[0]
        spec = {"chain": to_hex(best), "type": dtype, **extra}
        merge_into_file(out, {"version": version, "module": "rekordbox.exe", "pointer_size": 8,
                              "decks": {str(deck): {field: spec}}, "global": {}})
        kept = ranked[:MAX_SAVED_CHAINS]
        save_candidates(cand_path, {cand_key(field, deck): {
            "field": field, "deck": deck, "type": dtype, "extra": extra,
            "chains": [to_hex(c) for c, _dt, _ex in kept],
            "chain_meta": {" ".join(to_hex(c)): {"type": dt, "extra": ex} for c, dt, ex in kept}}})
        state["known"][(field, deck)] = spec
        found = Found(field, deck, resolve(mem, best) or 0, dtype, extra)
        state["found"].append(found)
        console.say(f"    ✓ guardado: {field} (deck {deck})")
        if on_saved is not None:
            on_saved(out, [found])

    # Formas de otras versiones (también de otra serie) para ordenar las candidatas de BPM y posición.
    SEARCH["shape_hints"] = {(f, d): shape_hints(out.parent, version, f, d) for f, d in plan
                             if d is not None and f in ("bpm", "position")}
    done_pairs: set[tuple] = set()
    current_deck = object()
    for field, deck in plan:
        if (field, deck) in done_pairs:
            continue
        if deck is not None and deck != current_deck and field != "is_master":
            console.say(f"\n===== DECK {deck} =====")
            current_deck = deck
        items: list[Found] = []
        near = near_known.get((field, deck))
        if (deck is not None and field in DEDUCIBLE) or (deck is None and field in NEARBY_GLOBALS and near):
            cands = deduce_candidates(field, deck, state["known"]) if deck is not None else []
            spec = verify_deduced(console, mem, field, deck, cands, nearby=(nearby[0], near) if near else None,
                                  tracks=ts)
            if spec is not None:
                commit_spec(field, deck, spec)
                continue
        if field == "track_path":
            slots = scan_track_path(console, mem, deck, max_deck, tracks=ts)
            if slots:
                sl, utf16 = slots[0]
                items.append(Found("track_path", deck, sl, "ptr_utf16" if utf16 else "ptr_utf8", {"max_len": 512}))
        elif field in ("bpm", "position") and deck is not None:
            previous = load_candidates(cand_path).get(cand_key(field, deck))
            hints = [[int(x, 16) for x in near["chain"]]] if near else None
            commit_ranked(field, deck, find_stable(console, mem, field, deck, get_pmap, state["known"], previous,
                                                   hints, tracks=ts))
            continue
        elif field == "fader":
            cands, _extra = scan_range_control(
                console, mem, "fader", f"Baja el fader de canal del deck {deck} del todo",
                f"Sube el fader de canal del deck {deck} del todo",
                f"Pon el fader de canal del deck {deck} más o menos a la mitad")
            items += [Found("fader", deck, a, dt, ex) for a, dt, ex in _range_picks(console, cands, "fader", mem=mem)]
        elif (field in PAIRED_FIELDS and deck is not None and
              (pair := _pair_for(field, deck, plan, done_pairs, state["known"])) is not None):
            label = RANGE_SCANS[field][3]
            console.say(f"\n===== {label.upper()}: DECKS {deck} Y {pair} A LA VEZ =====")
            ca, cb = scan_range_pair(console, mem, field, deck, pair)
            done_pairs.add((field, pair))
            items += [Found(field, deck, a, dt, ex) for a, dt, ex in _range_picks(console, ca, label, mem=mem)]
            items += [Found(field, pair, a, dt, ex)
                      for a, dt, ex in _range_picks(console, cb, f"{label} deck {pair}", mem=mem)]
        elif field in RANGE_SCANS and deck is not None:
            lo_t, hi_t, mid_t, label = RANGE_SCANS[field]
            cands, _extra = scan_range_control(console, mem, field, lo_t.format(d=deck), hi_t.format(d=deck),
                                               mid_t.format(d=deck))
            items += [Found(field, deck, a, dt, ex) for a, dt, ex in _range_picks(console, cands, label, mem=mem)]
        elif field == "is_master":
            continue                       # se busca junto, más abajo
        elif field == "crossfader":
            console.say("\n===== CROSSFADER =====")
            cands, _extra = scan_range_control(console, mem, "crossfader", *CROSSFADER_TEXTS)
            items += [Found("crossfader", None, a, dt, ex)
                      for a, dt, ex in _range_picks(console, cands, "crossfader", mem=mem)]
        elif field in ("color_fx_type", "beat_fx_type", "beat_fx_beat", "beat_fx_channel"):
            items += _scan_enum_field(console, mem, field)
        elif field == "beat_fx_on":
            console.say("\n===== BEAT FX (ON/OFF) =====")
            on_t, off_t = FLAG_TEXTS["beat_fx_on"]
            items += [Found("beat_fx_on", None, a, dt, ex)
                      for a, dt, ex in _flag_picks(console, mem, scan_flag(console, mem, on_t, off_t), "Beat FX ON")]
        elif field == "fx_on" and deck is not None:
            console.say(f"\n===== BEAT FX ENCENDIDO EN EL CANAL {deck} =====")
            on_t, off_t = flag_texts("fx_on", deck)
            items += [Found("fx_on", deck, a, dt, ex)
                      for a, dt, ex in _flag_picks(console, mem, scan_flag(console, mem, on_t, off_t),
                                                   f"Beat FX en el canal {deck}")]
        elif field == "beat_fx_level":
            console.say("\n===== BEAT FX (LEVEL/DEPTH) =====")
            lo_t, hi_t, mid_t, label = RANGE_SCANS["beat_fx_level"]
            cands, _extra = scan_range_control(console, mem, "beat_fx_level", lo_t, hi_t, mid_t)
            items += [Found("beat_fx_level", None, a, dt, ex) for a, dt, ex in _range_picks(console, cands, label, mem=mem)]
        else:
            console.say(f"(no sé buscar «{field}»)")
        commit(items)

    master_decks = [d for f, d in plan if f == "is_master" and d is not None]
    if len(master_decks) > 1:
        console.say("\n===== DECK MASTER =====")
        per_deck, idx = scan_master(console, mem, max(master_decks))
        # Con 2 decks, el flag del deck 2 y un índice global 0/1 son indistinguibles: para cada
        # deck se elige el candidato más cercano a sus otros campos (suelen estar en la misma estructura).
        flags = set()
        items: list[Found] = []
        for d, cands in per_deck.items():
            near = [f.address for f in state["found"] if f.deck == d]
            flat = [(int(a), c.dtype) for c in cands for a in c.addresses.tolist()]
            if near:
                flat.sort(key=lambda x: min(abs(x[0] - a) for a in near))
            pick = _pick(console, mem, [Candidates("u8", np.array([a for a, _ in flat], np.uint64))]
                         if flat else [], f"master deck {d}")
            if pick:
                flags.add(pick[0])
                items.append(Found("is_master", d, pick[0], "bool", {}))
        idx = [Candidates(c.dtype, c.addresses[~np.isin(c.addresses, list(flags))]) for c in idx]
        pick = _pick(console, mem, idx, "índice de deck master")
        if pick:
            items.append(Found("master_deck", None, pick[0], pick[1], {"index_base": 0}))
        commit(items)

    console.say(f"\nTerminado. Lo encontrado está en {out} (y las cadenas candidatas en {cand_path.name}).\n"
                "IMPORTANTE: una cadena puede no sobrevivir a un reinicio de Rekordbox. Cierra y abre "
                "Rekordbox y ejecuta `python -m tools.offset_detect --recheck` para quedarte solo con "
                "las cadenas estables. Repítelo tras otro reinicio para mayor seguridad.")
    return out


# ---------------------------------------------------------------------------
# Candidatas y re-comprobación tras reiniciar Rekordbox
# ---------------------------------------------------------------------------
def cand_key(field: str, deck: int | None) -> str:
    return f"{field}:{deck if deck is not None else 'global'}"


def candidates_path(out_dir: Path, version: str) -> Path:
    return out_dir / f"{version}.candidates.json"


def load_candidates(path: Path) -> dict[str, dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_candidates(path: Path, new: dict[str, dict]) -> None:
    data = load_candidates(path)
    data.update(new)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def _raw_reader(mem: Memory, ftype: str):
    """Lee el valor crudo de una cadena (sin `map`), o None si no se puede."""
    from rkbx_practice.memory.offsets import FieldSpec
    from rkbx_practice.memory.reader import read_field
    acc = _Access(mem)

    def read(chain_hex: list[str]):
        try:
            return read_field(acc, FieldSpec.from_dict("x", {"chain": chain_hex, "type": ftype}))
        except Exception:  # noqa: BLE001
            return None
    return read


def _num(v) -> float | None:
    if v is None or isinstance(v, str):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None


def _filter(chains: list[list[str]], read, keep) -> list[list[str]]:
    return [c for c in chains if keep(read(c))]


RANGE_TEXTS = {
    "fader": ("Sube el fader de canal del deck {d} del todo", "Baja el fader de canal del deck {d} del todo"),
    "eq_low": ("Gira el EQ de graves (LOW) del deck {d} al máximo", "Gira el EQ de graves (LOW) del deck {d} al mínimo"),
    "crossfader": ("Lleva el crossfader del todo a la DERECHA (lado B)", "Lleva el crossfader del todo a la IZQUIERDA (lado A)"),
    **{f: (hi, lo) for f, (lo, hi, _mid, _label) in RANGE_SCANS.items()},
}


def meta_of(cand: dict, chain: list[str]) -> dict:
    """Tipo y extra (map, scale…) de una cadena; cada dirección candidata puede tener los suyos."""
    return cand.get("chain_meta", {}).get(" ".join(chain)) or {"type": cand["type"],
                                                               "extra": cand.get("extra", {})}


def recheck_one(console: Console, mem: Memory, cand: dict, tracks: TrackSet | None = None) -> list[list[str]]:
    """Guía unas acciones y devuelve las cadenas que siguen leyendo valores correctos."""
    field, deck = cand["field"], cand["deck"]
    chains: list[list[str]] = cand["chains"]
    readers: dict[str, object] = {}

    def read(c: list[str]):
        t = meta_of(cand, c)["type"]
        if t not in readers:
            readers[t] = _raw_reader(mem, t)
        return readers[t](c)  # type: ignore[operator]
    d = deck
    console.say(f"\n--- {field}" + (f" deck {d}" if d else "") + f": {len(chains)} cadenas candidatas")
    if field in RANGE_TEXTS:
        hi_t, lo_t = (t.format(d=d) for t in RANGE_TEXTS[field])
        for _ in range(2):
            console.action(hi_t)
            his = {tuple(c): _num(read(c)) for c in chains}
            console.action(lo_t)
            los = {tuple(c): _num(read(c)) for c in chains}
            readable = [(his[tuple(c)], los[tuple(c)]) for c in chains
                        if his[tuple(c)] is not None and los[tuple(c)] is not None]
            console.say(f"    {len(readable)} de {len(chains)} cadenas se pueden leer"
                        + (f"; ejemplos (arriba→abajo): "
                           + ", ".join(f"{h:.3g}→{l:.3g}" for h, l in readable[:5]) if readable else ""))
            keep = []
            for c in chains:
                hi, lo = his[tuple(c)], los[tuple(c)]
                if hi is None or lo is None or hi - lo <= 1e-6:
                    continue
                mp = meta_of(cand, c)["extra"].get("map")
                tol = abs(mp[1] - mp[0]) * 0.02 + 1e-6 if mp else 0.0
                if mp and (abs(hi - mp[1]) > tol or abs(lo - mp[0]) > tol):
                    continue
                keep.append(c)
            chains = keep
            console.say(f"    quedan {len(chains)}")
        if field in PAIRED_FIELDS and d and chains:
            # Visto en 7.3.0: un «último COLOR tocado» sobrevive moviendo solo este deck. Con este en el
            # centro se mueve el del otro deck: la buena no cambia.
            other = d + 1 if d % 2 else d - 1
            console.action(f"Pon el knob COLOR del deck {d} en el centro y después gira el del deck {other} "
                           f"del todo a la derecha")
            keep = []
            for c in chains:
                v = _num(read(c))
                mp = meta_of(cand, c)["extra"].get("map") or [0.0, 1.0]
                mid = (mp[0] + mp[1]) / 2
                if v is not None and abs(v - mid) <= abs(mp[1] - mp[0]) * 0.1:
                    keep.append(c)
            chains = keep
            console.say(f"    sin seguir al deck {other}: quedan {len(chains)}")
    elif field == "bpm" and tracks is not None:
        a = tracks.next(d)
        console.action(tracks.load(d, a, ZERO_PITCH))
        chains = _filter(chains, read, lambda v: _num(v) is not None and abs(_num(v) - a.bpm) <= 0.06)
        console.action(MOVE_PITCH.format(deck=d))
        chains = _filter(chains, read, lambda v: _num(v) is not None and bool(_moved(_num(v), a.bpm)))
        before = {tuple(c): _num(read(c)) for c in chains}
        b = tracks.next(d)
        console.action(tracks.load(d, b, " (no toques el pitch/tempo)"))
        chains = [c for c in chains if _num(read(c)) is not None
                  and (abs(_num(read(c)) - b.bpm) <= 0.06
                       or abs(_num(read(c)) - before[tuple(c)] * b.bpm / a.bpm) <= 0.06)]
        console.say(f"    quedan {len(chains)}")
    elif field == "bpm":
        for i in range(2):
            b = console.ask_float(f"Deck {d}: mueve el pitch y escribe el BPM que muestra ({i + 1}/2)")
            chains = _filter(chains, read, lambda v, b=b: _num(v) is not None and abs(_num(v) - b) <= 0.06)
            console.say(f"    quedan {len(chains)}")
    elif field == "position":
        scale = cand.get("extra", {}).get("scale", 1.0)
        for i in range(2):
            t = console.ask_float(f"Deck {d}: reproduce, PAUSA y escribe el tiempo transcurrido ({i + 1}/2)")
            chains = _filter(chains, read, lambda v, t=t: _num(v) is not None
                             and abs(_num(v) * scale - t) <= 0.15)
            console.say(f"    quedan {len(chains)}")
    elif field == "track_path" and tracks is not None and tracks.has_paths:
        for _ in range(2):
            t = tracks.next(d)
            console.action(tracks.load(d, t))
            chains = [c for c in chains if t.path_matches(read(c))]
        console.say(f"    quedan {len(chains)}")
    elif field == "track_path":
        if tracks is not None:
            tracks.forget(d)
        console.action(f"Carga un tema en el deck {d}")
        before = {tuple(c): read(c) for c in chains}
        console.action(f"Carga OTRO tema distinto en el deck {d}")
        chains = [c for c in chains if isinstance(read(c), str) and "USBANLZ" in read(c).upper()
                  and read(c) != before[tuple(c)]]
        console.say(f"    quedan {len(chains)}")
        # Descarta la posición del tema ANTERIOR: al recargar el primero, solo la actual lo muestra.
        console.action(f"Vuelve a cargar en el deck {d} el PRIMER tema que cargaste en este paso")
        chains = [c for c in chains if read(c) == before[tuple(c)]]
        console.say(f"    quedan {len(chains)}")
    elif field in FLAG_TEXTS:
        on_t, off_t = flag_texts(field, d)
        for text, want in ((on_t, 1), (off_t, 0), (on_t, 1), (off_t, 0)):
            console.action(text)
            chains = _filter(chains, read, lambda v, w=want: _num(v) is not None and int(_num(v)) == w)
        console.say(f"    quedan {len(chains)}")
    elif field in ENUM_SPECS:
        chains = _recheck_enum(console, cand, chains, read)
    elif field in ("is_master", "master_deck"):
        n_decks = 2
        for target in (1, 2, 1):
            console.action(f"Pon el deck {target} como MASTER")
            if field == "is_master":
                want = 1 if target == d else 0
            else:
                want = target - 1
            chains = _filter(chains, read, lambda v, w=want: _num(v) is not None and int(_num(v)) == w)
        console.say(f"    quedan {len(chains)} (con {n_decks} decks)")
    return chains


def _recheck_enum(console: Console, cand: dict, chains: list[list[str]], read) -> list[list[str]]:
    """Elige unas opciones ya nombradas en `labels` (o los beats, si el valor es flotante) y se
    queda con las cadenas que leen el valor de cada una."""
    spec = ENUM_SPECS[cand["field"]]
    names: list[str] = []
    for c in chains:
        for n in meta_of(cand, c)["extra"].get("labels", {}).values():
            if n not in names:
                names.append(n)
    if len(names) < 2:
        names = list(spec.get("options") or [])
    if len(names) < 2:
        console.say("    ✗ no hay opciones con nombre para comprobar; vuelve a ejecutar el asistente.")
        return []
    names = names[:3]
    for name in names + names[:1]:
        console.action(spec["select"].format(name=name))
        keep = []
        for c in chains:
            v = _num(read(c))
            labels = meta_of(cand, c)["extra"].get("labels")
            if v is None:
                continue
            if labels:
                ok = labels.get(str(int(v))) == name
            else:
                b = parse_beat(name)
                ok = b is not None and abs(v - b) <= 1e-3
            if ok:
                keep.append(c)
        chains = keep
        console.say(f"    quedan {len(chains)}")
    return chains


def recheck(console: Console, mem: Memory, version: str, out_dir: Path,
            only: list[str] | None, decks: list[int] | None, tracks: list[CalTrack] | None = None) -> None:
    cpath = candidates_path(out_dir, version)
    cands = load_candidates(cpath)
    if not cands:
        console.say(f"No hay {cpath.name}. Ejecuta antes el asistente (python -m tools.offset_detect).")
        return
    updated: dict[str, dict] = {}
    found: list[Found] = []
    best: dict[tuple, list[int]] = {}
    ts = TrackSet(tracks) if tracks else None
    for key, cand in cands.items():
        if only and cand["field"] not in only:
            continue
        if decks and cand["deck"] is not None and cand["deck"] not in decks:
            continue
        survivors = recheck_one(console, mem, cand, ts)
        if not survivors:
            console.say(f"    ✗ {key}: ninguna cadena sobrevive. Vuelve a ejecutar el asistente para "
                        f"este campo (--fields {cand['field']}).")
            continue
        console.say(f"    ✓ {key}: {len(survivors)} cadenas estables; se usa {survivors[0]}")
        updated[key] = {**cand, "chains": survivors}
        meta = meta_of(cand, survivors[0])
        found.append(Found(cand["field"], cand["deck"], 0, meta["type"], meta["extra"]))
        best[(cand["field"], cand["deck"])] = [int(x, 16) for x in survivors[0]]
    if updated:
        save_candidates(cpath, updated)
        out = out_dir / f"{version}.json"
        merge_into_file(out, build_offsets(version, found, best))
        console.say(f"\nActualizado {out}. Si quieres más seguridad, reinicia Rekordbox y repite --recheck.")


GLOBAL_TYPES = {"f32": "<f4", "f64": "<f8", "u8": "u1", "u16": "<u2", "i32": "<i4"}


def _module_snapshot(mem: Memory, chunk: int = 0x10000) -> dict[int, bytes]:
    out = {}
    for off in range(0, mem.module_size, chunk):
        data = mem.read(mem.module_base + off, min(chunk, mem.module_size - off))
        if data:
            out[off] = data
    return out


def _snap_values(snap: dict[int, bytes], dtype: str) -> dict[int, np.ndarray]:
    dt = np.dtype(GLOBAL_TYPES[dtype])
    return {off: np.frombuffer(b[: len(b) - len(b) % dt.itemsize], dtype=dt).astype(np.float64)
            for off, b in snap.items()}


def watch_vtable(console: Console, mem: Memory, rva: int, offsets: list[int], vtype: str = "f32",
                 seconds: float = 60.0) -> list[int]:
    """Objetos con la vtable módulo+``rva`` y sus valores en ``offsets``, en directo."""
    import struct
    import time as _time
    needle = struct.pack("<Q", mem.module_base + rva)
    objs: list[int] = []
    for base, size in mem.regions():
        if mem.module_base <= base < mem.module_base + mem.module_size:
            continue
        data = mem.read(base, size)
        if not data:
            continue
        pos = data.find(needle)
        while pos != -1 and len(objs) < 16:
            if (base + pos) % 8 == 0:
                objs.append(base + pos)
            pos = data.find(needle, pos + 1)
    console.say(f"Objetos con la vtable módulo+0x{rva:X}: {len(objs)}")
    if not objs:
        return objs
    fmt, size = {"f32": ("<f", 4), "f64": ("<d", 8), "u8": ("<B", 1), "i32": ("<i", 4)}[vtype]
    console.say("Mueve los knobs COLOR (o el control que pruebes) y mira qué columna cambia. "
                f"Se muestra durante {int(seconds)} s; Ctrl+C para salir.")
    end = _time.monotonic() + seconds
    last = None
    try:
        while _time.monotonic() < end:
            row = []
            for o in objs:
                for off in offsets:
                    raw = mem.read(o + off, size)
                    row.append("—" if raw is None else f"{struct.unpack(fmt, raw)[0]:.3f}")
            if row != last:
                console.say("  ".join(f"[{i // len(offsets) + 1}]+0x{offsets[i % len(offsets)]:X}={v}"
                                      for i, v in enumerate(row)))
                last = row
            _time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    return objs


def find_global(console: Console, mem: Memory, lo_text: str, hi_text: str, mid_text: str,
                limit: int = 30) -> list[tuple[int, str, float, float, float]]:
    """Visto en 7.3.0: COLOR y crossfader sin ninguna cadena que aguante el reinicio. Busca solo en el
    módulo (variables globales, como fader/TRIM/EQ) y también enteros (u8/u16/i32, p. ej. MIDI 0-127)."""
    console.action(lo_text)
    lo = _module_snapshot(mem)
    console.action(hi_text)
    hi = _module_snapshot(mem)
    keep = {}
    for dt in GLOBAL_TYPES:
        L, H = _snap_values(lo, dt), _snap_values(hi, dt)
        for off in L:
            if off in H and len(H[off]) == len(L[off]):
                ok = np.isfinite(L[off]) & np.isfinite(H[off]) & (H[off] != L[off]) & (np.abs(H[off]) < 1e6) \
                    & ((np.abs(H[off]) > 1e-12) | (H[off] == 0)) & ((np.abs(L[off]) > 1e-12) | (L[off] == 0))
                for i in np.nonzero(ok)[0]:
                    keep[(off + i * np.dtype(GLOBAL_TYPES[dt]).itemsize, dt)] = (L[off][i], H[off][i])
    console.say(f"    {len(keep)} valores cambian")
    for text, idx in ((lo_text, 0), (hi_text, 1), (lo_text, 0)):
        console.action(text)
        snap = _module_snapshot(mem)
        for (rva, dt), vals in list(keep.items()):
            size = np.dtype(GLOBAL_TYPES[dt]).itemsize
            base = rva - rva % 0x10000
            b = snap.get(base)
            if b is None or rva - base + size > len(b):
                keep.pop((rva, dt)); continue
            v = float(np.frombuffer(b[rva - base: rva - base + size], dtype=GLOBAL_TYPES[dt])[0])
            if abs(v - vals[idx]) > 1e-6 + abs(vals[idx]) * 0.01:
                keep.pop((rva, dt))
        console.say(f"    quedan {len(keep)}")
    console.action(mid_text)
    snap = _module_snapshot(mem)
    out = []
    for (rva, dt), (l, h) in keep.items():
        size = np.dtype(GLOBAL_TYPES[dt]).itemsize
        base = rva - rva % 0x10000
        b = snap.get(base)
        v = float(np.frombuffer(b[rva - base: rva - base + size], dtype=GLOBAL_TYPES[dt])[0])
        if min(l, h) < v < max(l, h):
            out.append((rva, dt, l, v, h))
    console.say(f"    a media posición quedan {len(out)}:")
    for rva, dt, l, v, h in out[:limit]:
        console.say(f"      módulo+0x{rva:X}  {dt:4}  {l:.4g} → {v:.4g} → {h:.4g}")
    return out


def watch(console: Console, mem: Memory, start_rva: int, end_rva: int, dtype: str = "f64",
          interval: float = 0.3, iterations: int | None = None) -> None:
    """Muestra en directo qué valores de una zona del módulo cambian (para localizar controles
    vecinos: crossfader, EQ, trim…). Ctrl+C para salir."""
    import time
    from .memscan import DTYPES
    dt = DTYPES[dtype]
    is_float = dt.kind == "f"
    size = end_rva - start_rva
    base = mem.module_base + start_rva
    prev = None
    console.say(f"Vigilando módulo+0x{start_rva:X}..0x{end_rva:X} ({dtype}). Mueve UN control cada vez. "
                "Ctrl+C para salir.")
    n = 0
    try:
        while iterations is None or n < iterations:
            data = mem.read(base, size)
            if data is None:
                console.say("No se puede leer esa zona.")
                return
            arr = np.frombuffer(data[: size - size % dt.itemsize], dtype=dt)
            if prev is not None:
                changed = np.nonzero((arr != prev) & (np.isfinite(arr) if is_float else True))[0]
                for i in changed[:12]:
                    a, b = (f"{float(prev[i]):.4g}", f"{float(arr[i]):.4g}") if is_float \
                        else (str(int(prev[i])), str(int(arr[i])))
                    console.say(f"  módulo+0x{start_rva + int(i) * dt.itemsize:X}: {a} → {b}")
            prev = arr.copy()
            n += 1
            time.sleep(interval)
    except KeyboardInterrupt:
        pass


def compare_decks(console: Console, out_dir: Path, version: str, field: str,
                  deck_a: int = 1, deck_b: int = 2, limit: int = 15) -> list[tuple[list[str], list[str]]]:
    """Pares de cadenas (deck A, deck B) que solo difieren en UN desplazamiento.

    Las estructuras de Rekordbox por deck suelen ser iguales salvo el índice del deck
    (así salieron BPM y ruta ANLZ en 7.2.3); esos pares son los candidatos más fiables.
    """
    cands = load_candidates(candidates_path(out_dir, version))
    a = cands.get(cand_key(field, deck_a), {}).get("chains", [])
    b = cands.get(cand_key(field, deck_b), {}).get("chains", [])
    if not a or not b:
        console.say(f"Faltan candidatas de {field} para los decks {deck_a} y {deck_b}.")
        return []
    b_by_len: dict[int, list[list[str]]] = {}
    for c in b:
        b_by_len.setdefault(len(c), []).append(c)
    pairs = []
    seen = set()
    for ca in a:
        for cb in b_by_len.get(len(ca), []):
            diff = [i for i, (x, y) in enumerate(zip(ca, cb)) if x != y]
            key = (tuple(ca), tuple(cb))
            if len(diff) == 1 and diff[0] > 0 and key not in seen:
                seen.add(key)
                pairs.append((ca, cb))
    pairs.sort(key=lambda p: (len(p[0]), sum(int(x, 16) for x in p[0][1:])))
    console.say(f"{len(pairs)} pares de {field} que solo difieren en el índice del deck:")
    for ca, cb in pairs[:limit]:
        i = next(i for i, (x, y) in enumerate(zip(ca, cb)) if x != y)
        meta = meta_of(cands[cand_key(field, deck_a)], ca)
        extra = f" {meta['extra']}" if meta.get("extra") else ""
        console.say(f"  deck {deck_a}: {ca}   deck {deck_b}: {cb}   (cambia el nivel {i}: {ca[i]} → {cb[i]})"
                    f"   tipo {meta['type']}{extra}")
    return pairs


# ---------------------------------------------------------------------------
# Firmas de código (signatures.json): sobreviven a las actualizaciones de Rekordbox
# ---------------------------------------------------------------------------
def _offsets_for(console: Console, out_dir: Path, version: str, from_file: str | None) -> dict | None:
    path = Path(from_file) if from_file else Path(out_dir) / f"{version}.json"
    if not path.is_file():
        console.say(f"No existe {path}. Hace falta un archivo de offsets que funcione (usa --from).")
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def make_signatures_file(console: Console, mem: Memory, version: str, out_dir: Path,
                    from_file: str | None = None, alternatives: int = 3) -> Path | None:
    """Genera/mezcla `<out_dir>/signatures.json` a partir del `<versión>.json` que funciona."""
    from rkbx_practice.memory.signatures import SIGNATURES_FILE, SignatureSet
    from . import sigmaker
    offsets = _offsets_for(console, out_dir, version, from_file)
    if offsets is None:
        return None
    path = Path(out_dir) / SIGNATURES_FILE
    console.say(f"Buscando las instrucciones que usan cada dirección (versión {version})…")
    acc = _Access(mem)
    data = sigmaker.make_signatures(acc, offsets, version, alternatives, say=console.say,
                                    existing=sigmaker.load_json(path))
    sigmaker.write_signatures(path, data)
    console.say(f"\n✓ Guardado {path} (versiones {data['min_version']} a "
                f"{data['max_version'] or str(data['min_version']).split('.')[0] + '.x'})")
    console.say("Comprobación con la memoria actual:")
    sigset = SignatureSet.from_dict(data)
    resolved, problems = sigset.resolve(acc, version)
    ok, lines = sigmaker.compare(offsets, resolved, problems, sigset)
    for line in lines:
        console.say(line)
    console.say("✓ Todas las firmas dan las mismas direcciones." if ok else
                "✗ Hay firmas que no coinciden: revisa los campos marcados.")
    return path


def check_signatures(console: Console, mem: Memory, version: str, out_dir: Path,
                    from_file: str | None = None) -> bool:
    """Resuelve `signatures.json` en el proceso y lo compara con `<versión>.json`. True si todo coincide."""
    from rkbx_practice.memory.signatures import load_signatures
    from . import sigmaker
    sigset = load_signatures(out_dir)
    if sigset is None:
        console.say(f"No hay {Path(out_dir) / 'signatures.json'} válido (genéralo con --make-signatures).")
        return False
    if not sigset.applies_to(version):
        console.say(f"Aviso: las firmas son para {sigset.min_version}…{sigset.max_version or 'misma versión principal'}"
                    f" y Rekordbox es {version}; se prueban igualmente.")
    offsets = _offsets_for(console, out_dir, version, from_file) or {"decks": {}, "global": {}}
    import time
    t0 = time.perf_counter()
    resolved, problems = sigset.resolve(_Access(mem), version)
    console.say(f"Firmas resueltas en {time.perf_counter() - t0:.1f} s:")
    ok, lines = sigmaker.compare(offsets, resolved, problems, sigset)
    for line in lines:
        console.say(line)
    console.say("✓ Todo coincide." if ok else "✗ Hay diferencias.")
    return ok


def configured_tracks() -> list[CalTrack]:
    """Temas de calibración guardados por la app (config.local.json); vacío si no hay."""
    try:
        from ..config import load_config
        from .tracks import from_config
        return from_config(load_config().rekordbox.calibration_tracks)
    except Exception:  # noqa: BLE001 - sin configuración se calibra con temas cualesquiera
        return []


def main(argv: list[str] | None = None) -> int:
    from rkbx_practice.memory.offsets import normalize_version
    from .memscan import WinProcessMemory

    p = argparse.ArgumentParser(description="Genera offsets para tu versión de Rekordbox (solo lectura)")
    p.add_argument("--process", default="rekordbox.exe")
    p.add_argument("--decks", type=int, nargs="+", default=[1, 2])
    p.add_argument("--fields", nargs="+", default=ALL_FIELDS,
                   choices=ALL_FIELDS + FX_FIELDS + ["eq_high", "eq_mid"] + list(FIELD_GROUPS),
                   help="Campos a buscar (por defecto los básicos). Opcionales: " + ", ".join(FX_FIELDS)
                        + ". Grupos: fx (todos los opcionales), beat_fx, sound_color_fx")
    p.add_argument("--out-dir", default=str(user_offsets_dir()))
    p.add_argument("--validate", help="Valida un archivo de offsets con la memoria actual")
    p.add_argument("--depth", type=int, default=SEARCH["max_depth"],
                   help="Niveles máximos de la cadena de punteros (por defecto 6)")
    p.add_argument("--max-offset", type=lambda x: int(x, 0), default=SEARCH["max_offset"],
                   help="Desplazamiento máximo por nivel (por defecto 0x1000)")
    p.add_argument("--anchor", nargs="+", metavar="CAMPO",
                   help="Buscar solo caminos que salgan de los objetos de campos ya estables del "
                        "archivo de offsets (p. ej. --anchor bpm). Mucho más fiable tras reiniciar.")
    p.add_argument("--watch", nargs=2, metavar=("DESDE", "HASTA"), type=lambda x: int(x, 0),
                   help="Muestra en directo los valores que cambian entre módulo+DESDE y módulo+HASTA")
    p.add_argument("--find-global", choices=["crossfader", "color_fx"],
                   help="Busca el control solo como variable global del módulo (f32/f64/u8/u16/i32)")
    p.add_argument("--vtable", type=lambda x: int(x, 0), metavar="RVA",
                   help="Busca los objetos con la vtable módulo+RVA y muestra en directo los valores "
                        "en los desplazamientos de --at (para comprobar COLOR/crossfader tras reiniciar)")
    p.add_argument("--at", nargs="+", type=lambda x: int(x, 0), default=[0xD0, 0xD4], metavar="DESPL",
                   help="Desplazamientos dentro del objeto para --vtable (por defecto 0xd0 0xd4)")
    p.add_argument("--deck-for-global", type=int, default=1, help="Deck para --find-global color_fx")
    p.add_argument("--watch-type", choices=["f64", "f32", "u8", "i32"], default="f64",
                   help="Tipo de los valores vigilados; u8/i32 para enumerados (tipo de efecto, beat…)")
    p.add_argument("--compare-decks", metavar="CAMPO",
                   help="Muestra las cadenas candidatas del deck 1 y 2 que solo difieren en el índice "
                        "del deck (no necesita Rekordbox)")
    p.add_argument("--recheck", action="store_true",
                   help="Tras reiniciar Rekordbox: filtra las cadenas candidatas y se queda con las estables")
    p.add_argument("--make-signatures", action="store_true",
                   help="Genera signatures.json (firmas de código que sobreviven a las actualizaciones) "
                        "a partir del archivo de offsets de la versión abierta (o --from)")
    p.add_argument("--from", dest="from_file", metavar="ARCHIVO",
                   help="Archivo de offsets que funciona (por defecto <out-dir>/<versión>.json)")
    p.add_argument("--alternatives", type=int, default=3,
                   help="Firmas alternativas por campo (por defecto 3)")
    p.add_argument("--test-signatures", action="store_true",
                   help="Resuelve signatures.json con Rekordbox abierto y lo compara con el archivo de offsets")
    p.add_argument("--no-fixed-tracks", action="store_true",
                   help="No usar los temas de calibración elegidos en la app (rekordbox.calibration_tracks)")
    p.add_argument("--no-nearby", action="store_true",
                   help="No probar primero las direcciones de una versión cercana de la misma serie")
    args = p.parse_args(argv)
    SEARCH["max_depth"], SEARCH["max_offset"] = args.depth, args.max_offset
    fields = expand_fields(args.fields)
    console = Console()
    if args.compare_decks:
        tables = sorted(Path(args.out_dir).glob("*.candidates.json"))
        if not tables:
            console.say("No hay archivos de candidatas.")
            return 1
        version = tables[-1].name.replace(".candidates.json", "")
        compare_decks(console, Path(args.out_dir), version, args.compare_decks)
        return 0
    try:
        mem = WinProcessMemory(args.process)
    except Exception as exc:  # noqa: BLE001
        console.say(f"No se pudo abrir {args.process}: {exc}")
        return 1
    version = normalize_version(mem.version()) or "desconocida"
    if args.anchor:
        SEARCH["anchors"] = load_anchors(console, mem, Path(args.out_dir) / f"{version}.json",
                                         args.anchor, args.decks)
        if not SEARCH["anchors"]:
            return 1
    if args.vtable is not None:
        watch_vtable(console, mem, args.vtable, args.at, args.watch_type)
        return 0
    if args.find_global:
        what, d = args.find_global, args.deck_for_global
        texts = {"crossfader": ("Lleva el crossfader del todo a la IZQUIERDA (lado A)",
                                "Lleva el crossfader del todo a la DERECHA (lado B)",
                                "Pon el crossfader en el centro"),
                 "color_fx": (f"Gira el knob COLOR del deck {d} del todo a la izquierda",
                              f"Gira el knob COLOR del deck {d} del todo a la derecha",
                              f"Pon el knob COLOR del deck {d} en el centro")}[what]
        console.say("No toques ningún otro control mientras tanto.")
        find_global(console, mem, *texts)
        return 0
    if args.watch:
        watch(console, mem, args.watch[0], args.watch[1], args.watch_type)
        return 0
    if args.validate:
        validate_file(console, mem, Path(args.validate))
        return 0
    if args.make_signatures:
        return 0 if make_signatures_file(console, mem, version, Path(args.out_dir), args.from_file,
                                    args.alternatives) else 1
    if args.test_signatures:
        return 0 if check_signatures(console, mem, version, Path(args.out_dir), args.from_file) else 1
    tracks = [] if args.no_fixed_tracks else configured_tracks()
    if args.recheck:
        only = None if args.fields == ALL_FIELDS else fields
        recheck(console, mem, version, Path(args.out_dir), only, args.decks, tracks=tracks)
        return 0
    run(mem, version, args.decks, fields, console, Path(args.out_dir), find_nearby=not args.no_nearby,
        tracks=tracks)
    return 0
