"""Montaje de las luces: canales (tiras), píxeles y segmentos de cada una.

Pedido del usuario: un mantenimiento para cambiar el montaje sin reprogramar (un día 3 tiras,
otro 4; un día 3 segmentos por tira, otro 4). Se guarda en `lights.layout` de config.json y se
envía al ESP32 con el comando `layout`, que lo guarda en su memoria.

Formato en config.json:

```json
"layout": {"strips": [{"leds": 14, "segments": 3, "pin": 25}, {"leds": 14, "segments": 3, "pin": 26}]}
```

- `leds`: píxeles direccionables de la tira (en WS2811 de 12 V, 1 píxel = grupo de 3 LEDs).
- `segments`: zonas en que se divide la tira (a partes iguales).
- Las zonas se numeran tira a tira: tira 1 → 1..s1, tira 2 → s1+1.., etc.
- `pin`: GPIO del ESP32 donde va el cable de datos (se elige una vez; de `SAFE_PINS`). Cambiar
  píxeles o partes se aplica al momento; cambiar pines o el número de tiras reinicia el ESP32.

Escenario (diseñador de escenario, vista desde arriba): cada tira puede llevar `x`, `y` (centro,
0..1 del ancho/fondo de la sala), `angle` (grados, 0 = horizontal), `reverse` (el cable de datos entra
por el otro extremo) y `length_cm` (largo real); la sala va en `"stage": {"width_m", "depth_m"}`.
Los efectos que recorren el espacio (ola, persecución) van de izquierda a derecha de la sala.

También se acepta el formato antiguo `{"strips": 3, "sections_per_strip": 3, "leds_per_section": 20}`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

MAX_STRIPS = 8           # mismos límites que el firmware (lights_core.h)
MAX_SEGMENTS = 8
MAX_LEDS = 1000
MAX_ZONES = 64
CHANNEL_PINS = (25, 26, 27, 14, 32, 33, 13, 4)          # pin de fábrica de cada tira
# Pines que se pueden elegir (seguros como salida en un ESP32-WROOM-32D; igual que main.cpp).
SAFE_PINS = (4, 13, 14, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33)


CM_PER_LED = 5.0          # largo por defecto: 60 LEDs/m en WS2811 de 12 V = 20 píxeles/m
DEFAULT_STAGE = (4.0, 3.0)  # ancho y fondo de la sala en metros


@dataclass(frozen=True)
class StripLayout:
    leds: int
    segments: int
    pin: int | None = None      # None = el de fábrica de su posición
    # Escenario (vista desde arriba). None = colocación automática (centradas, una debajo de otra).
    x: float | None = None
    y: float | None = None
    angle: float = 0.0
    reverse: bool = False
    length_cm: float | None = None


def stage_size(raw) -> tuple[float, float]:
    """(ancho, fondo) de la sala en metros desde `lights.layout`."""
    st = raw.get("stage") if isinstance(raw, dict) else None
    if isinstance(st, dict):
        try:
            return (max(0.5, float(st.get("width_m", DEFAULT_STAGE[0]))),
                    max(0.5, float(st.get("depth_m", DEFAULT_STAGE[1]))))
        except (TypeError, ValueError):
            pass
    return DEFAULT_STAGE


def normalize_layout(raw) -> list[StripLayout]:
    """Lista de tiras válida (con los límites del firmware) a partir de config.json."""
    strips: list[StripLayout] = []
    if isinstance(raw, dict) and isinstance(raw.get("strips"), list):
        for s in raw["strips"]:
            if isinstance(s, dict):
                pin = s.get("pin")

                def num(key, default=None):
                    try:
                        return float(s[key]) if s.get(key) is not None else default
                    except (TypeError, ValueError):
                        return default
                strips.append(StripLayout(int(s.get("leds", s.get("pixels", 14)) or 1),
                                          int(s.get("segments", 3) or 1),
                                          int(pin) if pin is not None else None,
                                          num("x"), num("y"), num("angle", 0.0) or 0.0,
                                          bool(s.get("reverse", False)), num("length_cm")))
    elif isinstance(raw, dict):            # formato antiguo
        n = int(raw.get("strips", 3) or 3)
        seg = int(raw.get("sections_per_strip", 3) or 3)
        leds = int(raw.get("leds_per_section", 5) or 5) * seg
        strips = [StripLayout(leds, seg) for _ in range(n)]
    if not strips:
        strips = [StripLayout(14, 3) for _ in range(3)]
    out, zones = [], 0
    for s in strips[:MAX_STRIPS]:
        leds = max(1, min(MAX_LEDS, s.leds))
        seg = max(1, min(MAX_SEGMENTS, s.segments, leds, MAX_ZONES - zones))
        if zones >= MAX_ZONES:
            break
        out.append(StripLayout(leds, seg, s.pin, s.x, s.y, s.angle, s.reverse, s.length_cm))
        zones += seg
    return _fill_geometry(_fix_pins(out))


def _fill_geometry(strips: list[StripLayout]) -> list[StripLayout]:
    """Colocación por defecto de las tiras sin posición: centradas, una debajo de otra."""
    n = len(strips)
    out = []
    for i, s in enumerate(strips):
        x = 0.5 if s.x is None else min(1.0, max(0.0, s.x))
        y = (i + 1) / (n + 1) if s.y is None else min(1.0, max(0.0, s.y))
        length = s.length_cm if s.length_cm and s.length_cm > 0 else s.leds * CM_PER_LED
        out.append(replace(s, x=round(x, 4), y=round(y, 4), angle=round(float(s.angle) % 360, 1),
                           length_cm=round(float(length), 1)))
    return out


def _fix_pins(strips: list[StripLayout]) -> list[StripLayout]:
    """Pines válidos y sin repetir (igual que fixPins en el firmware)."""
    order = list(CHANNEL_PINS) + [p for p in SAFE_PINS if p not in CHANNEL_PINS]
    out, used = [], set()
    for i, s in enumerate(strips):
        pin = s.pin if s.pin in SAFE_PINS and s.pin not in used else CHANNEL_PINS[i]
        if pin in used:
            pin = next(p for p in order if p not in used)
        used.add(pin)
        out.append(replace(s, pin=pin))
    return out


def free_pins(strips: list[StripLayout], index: int) -> list[int]:
    """Pines que puede usar la tira `index` (los suyos y los que no usan las demás)."""
    taken = {s.pin for i, s in enumerate(strips) if i != index}
    return [p for p in SAFE_PINS if p not in taken]


def needs_restart(old: list[StripLayout], new: list[StripLayout]) -> bool:
    """Cambiar pines o el número de tiras obliga al ESP32 a reiniciarse (un segundo)."""
    return [s.pin for s in old] != [s.pin for s in new]


def layout_to_config(strips: list[StripLayout], stage: tuple[float, float] | None = None) -> dict:
    out: dict = {"strips": [{"leds": s.leds, "segments": s.segments, "pin": s.pin, "x": s.x, "y": s.y,
                             "angle": s.angle, "reverse": s.reverse, "length_cm": s.length_cm}
                            for s in strips]}
    if stage is not None:
        out["stage"] = {"width_m": round(stage[0], 2), "depth_m": round(stage[1], 2)}
    return out


def stage_points(strip: StripLayout, stage: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float]]:
    """Extremos de la tira en metros (entrada de datos, final), vista desde arriba."""
    import math
    w, d = stage
    cx, cy = strip.x * w, strip.y * d
    half = (strip.length_cm or strip.leds * CM_PER_LED) / 200.0
    dx, dy = math.cos(math.radians(strip.angle)) * half, math.sin(math.radians(strip.angle)) * half
    a, b = (cx - dx, cy - dy), (cx + dx, cy + dy)
    return (b, a) if strip.reverse else (a, b)


def total_zones(strips: list[StripLayout]) -> int:
    return sum(s.segments for s in strips)


def zone_table(strips: list[StripLayout]) -> list[tuple[int, int, int, int]]:
    """(zona, tira, segmento, nº de píxeles) de cada zona, con el mismo reparto que el firmware."""
    rows, z = [], 1
    for si, s in enumerate(strips, start=1):
        for c in range(s.segments):
            a, b = c * s.leds // s.segments, (c + 1) * s.leds // s.segments
            rows.append((z, si, c + 1, b - a))
            z += 1
    return rows


def describe(strips: list[StripLayout]) -> str:
    parts = [f"T{i}: {s.leds} píx · {s.segments} seg · pin {s.pin}" for i, s in enumerate(strips, start=1)]
    return f"{len(strips)} tiras · {total_zones(strips)} zonas ({'; '.join(parts)})"


def layout_command(strips: list[StripLayout], stage: tuple[float, float] = DEFAULT_STAGE):
    """Comando para el ESP32 (y el simulador): montaje + posición en la sala. `len` es el largo
    en fracción del ancho de la sala (así el ESP32 calcula la x de cada luz)."""
    from .commands import LightCommand
    w, d = stage
    return LightCommand("layout", {
        "strips": [{"leds": s.leds, "segments": s.segments, "pin": s.pin,
                    "x": round(s.x, 4), "y": round(s.y, 4), "angle": round(s.angle, 1),
                    "len": round((s.length_cm or s.leds * CM_PER_LED) / 100.0 / w, 4),
                    "rev": bool(s.reverse)} for s in strips],
        "aspect": round(d / w, 4)})
