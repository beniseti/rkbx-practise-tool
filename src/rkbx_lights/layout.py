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
Formas (`shape`): `line` (recta), `arc` (arco de `bend` grados), `circle` (anillo), `corner`
(esquina: dobla `bend` grados en `split` del largo) y `rect` (marco de proporción `ratio` = ancho/alto).

Varias placas ESP32 (pedido del usuario): `"controllers": [{"name": "Placa 1", "address": [...]}, …]`
y cada tira lleva `controller` (índice). Las zonas se numeran placa a placa (primero todas las de la
placa 1…) y cada placa recibe solo sus tiras, con la numeración común (`zone0`, `segs`, `cx`).

También se acepta el formato antiguo `{"strips": 3, "sections_per_strip": 3, "leds_per_section": 20}`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

MAX_STRIPS = 8           # tiras por placa (mismos límites que el firmware, lights_core.h)
MAX_SEGMENTS = 8
MAX_LEDS = 1000
MAX_ZONES = 64           # zonas de todas las placas juntas
MAX_BOARDS = 4
MAX_TOTAL_STRIPS = 32    # tiras de todas las placas (MAX_GLOBAL_STRIPS del firmware)
CHANNEL_PINS = (25, 26, 27, 14, 32, 33, 13, 4)          # pin de fábrica de cada tira
# Pines que se pueden elegir (seguros como salida en un ESP32-WROOM-32D; igual que main.cpp).
SAFE_PINS = (4, 13, 14, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33)
SHAPES = ("line", "arc", "circle", "corner", "rect")
DEFAULT_BEND = {"arc": 180.0, "corner": 90.0}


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
    shape: str = "line"
    bend: float | None = None   # arco: grados de curva · esquina: grados del giro (None = por defecto)
    split: float = 0.5          # esquina: dónde dobla (0..1 del largo)
    ratio: float = 2.0          # rectángulo: ancho / alto
    controller: int = 0         # placa ESP32 a la que va (índice en `controllers`)

    @property
    def bend_deg(self) -> float:
        return float(self.bend) if self.bend is not None else DEFAULT_BEND.get(self.shape, 0.0)


@dataclass(frozen=True)
class Controller:
    """Una placa ESP32: nombre para la ventana y direcciones (IP o nombre .local)."""
    name: str
    address: list = field(default_factory=list)
    # Dónde está la placa en el escenario (0..1 del ancho/fondo; None = en fila junto a la pared de abajo)
    x: float | None = None
    y: float | None = None
    board_id: str | None = None   # identificador del chip («a1b2c3»): se busca en la red sola

    def position(self, index: int, count: int) -> tuple[float, float]:
        if self.x is not None and self.y is not None:
            return self.x, self.y
        return (index + 1) / (count + 1), 0.92


def default_address(index: int, esp32_ip=None) -> list[str]:
    if index == 0:
        ips = esp32_ip if esp32_ip else ["rkbx-luces.local", "192.168.4.1"]
        return [ips] if isinstance(ips, str) else [str(h) for h in ips]
    return []                       # las demás: por su identificador («Buscar placas»)


def controllers_from(raw, esp32_ip=None) -> list[Controller]:
    """Placas de `lights.layout.controllers` (por defecto, una con `lights.esp32_ip`)."""
    out: list[Controller] = []
    items = raw.get("controllers") if isinstance(raw, dict) else None
    for i, c in enumerate(items if isinstance(items, list) else []):
        if not isinstance(c, dict) or len(out) >= MAX_BOARDS:
            continue
        addr = c.get("address")
        addr = [addr] if isinstance(addr, str) else [str(a) for a in (addr or []) if a]
        try:
            x = min(1.0, max(0.0, float(c["x"]))) if c.get("x") is not None else None
            y = min(1.0, max(0.0, float(c["y"]))) if c.get("y") is not None else None
        except (TypeError, ValueError):
            x = y = None
        bid = str(c.get("id") or "").strip().lower() or None
        out.append(Controller(str(c.get("name") or f"Placa {i + 1}"), addr or default_address(i, esp32_ip),
                              x, y, bid))
    return out or [Controller("Placa 1", default_address(0, esp32_ip))]


OBJECT_KINDS = ("booth", "speaker")
OBJECT_SIZE = {"booth": (1.6, 0.7), "speaker": (0.4, 0.4)}      # ancho × fondo en metros


@dataclass(frozen=True)
class StageObject:
    """Elemento de referencia del escenario (solo se dibuja; no afecta a los efectos):
    cabina del DJ («booth») o altavoz («speaker»). x, y = centro (0..1 de la sala)."""
    kind: str
    x: float = 0.5
    y: float = 0.5
    angle: float = 0.0
    width_m: float | None = None
    depth_m: float | None = None

    @property
    def size(self) -> tuple[float, float]:
        dw, dd = OBJECT_SIZE.get(self.kind, (0.5, 0.5))
        return (self.width_m or dw, self.depth_m or dd)

    def corners(self, stage: tuple[float, float]) -> list[tuple[float, float]]:
        """Esquinas en metros (girado)."""
        w, d = self.size
        a = math.radians(self.angle)
        ca, sa = math.cos(a), math.sin(a)
        cx, cy = self.x * stage[0], self.y * stage[1]
        return [(cx + ca * u - sa * v, cy + sa * u + ca * v)
                for u, v in ((-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2))]


def stage_objects(raw) -> list[StageObject]:
    """Cabina y altavoces de `lights.layout.objects`."""
    out = []
    items = raw.get("objects") if isinstance(raw, dict) else None
    for o in items if isinstance(items, list) else []:
        if not isinstance(o, dict) or o.get("kind") not in OBJECT_KINDS:
            continue
        try:
            out.append(StageObject(o["kind"], min(1.0, max(0.0, float(o.get("x", 0.5)))),
                                   min(1.0, max(0.0, float(o.get("y", 0.5)))), float(o.get("angle", 0)) % 360,
                                   float(o["width_m"]) if o.get("width_m") else None,
                                   float(o["depth_m"]) if o.get("depth_m") else None))
        except (TypeError, ValueError):
            continue
    return out[:64]


def objects_to_config(objects: list[StageObject]) -> list[dict]:
    out = []
    for o in objects:
        d = {"kind": o.kind, "x": round(o.x, 4), "y": round(o.y, 4), "angle": round(o.angle, 1)}
        if o.width_m:
            d["width_m"] = round(o.width_m, 2)
        if o.depth_m:
            d["depth_m"] = round(o.depth_m, 2)
        out.append(d)
    return out


def controller_targets(controllers: list[Controller]) -> list[list[str]]:
    """Direcciones de cada placa para el envío: primero su identificador (la encuentra en la red
    aunque cambie de IP); con una sola placa sin identificador, «la que responda» (`auto`)."""
    out = []
    for c in controllers:
        first = [f"id:{c.board_id}"] if c.board_id else (["auto"] if len(controllers) == 1 else [])
        out.append(first + [a for a in c.address if a not in first])
    return out


NEW_BOARD = -1


def suggest_assignment(controllers: list[Controller], ids: list[str]) -> list[int | None]:
    """Para cada placa encontrada: a qué placa de la app va (índice), NEW_BOARD (nueva) o None.
    Las ya enlazadas por identificador se quedan donde están; las demás van a las placas de la app
    que aún no tienen identificador, en orden, y luego a placas nuevas (hasta MAX_BOARDS)."""
    out: list[int | None] = []
    free = [i for i, c in enumerate(controllers) if not c.board_id]   # sin enlazar todavía
    room = MAX_BOARDS - len(controllers)
    for bid in ids:
        known = next((i for i, c in enumerate(controllers) if c.board_id == bid), None)
        if known is not None:
            out.append(known)
        elif free:
            out.append(free.pop(0))
        elif room > 0:
            room -= 1
            out.append(NEW_BOARD)
        else:
            out.append(None)
    return out


def apply_assignment(controllers: list[Controller], pairs: list[tuple[str, int | None]],
                     new_name=lambda n: f"Placa {n}") -> list[Controller]:
    """Enlaza cada identificador con su placa (y crea las nuevas). Un identificador solo puede
    estar en una placa: se quita de las demás."""
    out = list(controllers)
    for bid, target in pairs:
        if target is None:
            continue
        out = [replace(c, board_id=None) if c.board_id == bid else c for c in out]
        if target == NEW_BOARD:
            if len(out) >= MAX_BOARDS:
                continue
            out.append(Controller(new_name(len(out) + 1), [], board_id=bid))
        elif 0 <= target < len(out):
            out[target] = replace(out[target], board_id=bid)
    return out


def controllers_to_config(controllers: list[Controller]) -> list[dict]:
    """Sin la dirección si es la de fábrica (así la placa 1 sigue usando `lights.esp32_ip`)."""
    out = []
    for i, c in enumerate(controllers):
        d = {"name": c.name}
        if c.board_id:
            d["id"] = c.board_id
        if list(c.address) != default_address(i):
            d["address"] = list(c.address)
        if c.x is not None and c.y is not None:
            d["x"], d["y"] = round(c.x, 4), round(c.y, 4)
        out.append(d)
    return out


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
    """Lista de tiras válida (con los límites del firmware) a partir de config.json. Las tiras
    quedan agrupadas por placa (así las zonas de cada placa van seguidas)."""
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
                shape = str(s.get("shape") or "line")
                strips.append(StripLayout(
                    int(s.get("leds", s.get("pixels", 14)) or 1), int(s.get("segments", 3) or 1),
                    int(pin) if pin is not None else None,
                    num("x"), num("y"), num("angle", 0.0) or 0.0, bool(s.get("reverse", False)),
                    num("length_cm"), shape if shape in SHAPES else "line", num("bend"),
                    num("split", 0.5), num("ratio", 2.0), int(num("controller", 0) or 0)))
    elif isinstance(raw, dict):            # formato antiguo
        n = int(raw.get("strips", 3) or 3)
        seg = int(raw.get("sections_per_strip", 3) or 3)
        leds = int(raw.get("leds_per_section", 5) or 5) * seg
        strips = [StripLayout(leds, seg) for _ in range(n)]
    if not strips:
        strips = [StripLayout(14, 3) for _ in range(3)]
    boards = MAX_BOARDS
    if isinstance(raw, dict) and isinstance(raw.get("controllers"), list) and raw["controllers"]:
        boards = min(MAX_BOARDS, len(raw["controllers"]))
    strips = [replace(s, controller=s.controller if 0 <= s.controller < boards else 0) for s in strips]
    strips.sort(key=lambda s: s.controller)          # estable: conserva el orden dentro de cada placa
    out, zones, per_board = [], 0, {}
    for s in strips:
        if len(out) >= MAX_TOTAL_STRIPS or zones >= MAX_ZONES:
            break
        if per_board.get(s.controller, 0) >= MAX_STRIPS:
            continue
        leds = max(1, min(MAX_LEDS, s.leds))
        seg = max(1, min(MAX_SEGMENTS, s.segments, leds, MAX_ZONES - zones))
        out.append(replace(s, leds=leds, segments=seg,
                           split=min(0.95, max(0.05, float(s.split))),
                           ratio=min(10.0, max(0.1, float(s.ratio)))))
        per_board[s.controller] = per_board.get(s.controller, 0) + 1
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
    """Pines válidos y sin repetir dentro de cada placa (igual que fixPins en el firmware)."""
    order = list(CHANNEL_PINS) + [p for p in SAFE_PINS if p not in CHANNEL_PINS]
    out, used, idx = [], {}, {}
    for s in strips:
        u = used.setdefault(s.controller, set())
        i = idx.get(s.controller, 0)
        idx[s.controller] = i + 1
        pin = s.pin if s.pin in SAFE_PINS and s.pin not in u else CHANNEL_PINS[i]
        if pin in u:
            pin = next(p for p in order if p not in u)
        u.add(pin)
        out.append(replace(s, pin=pin))
    return out


def free_pins(strips: list[StripLayout], index: int) -> list[int]:
    """Pines que puede usar la tira `index` (los suyos y los que no usan las demás de su placa)."""
    board = strips[index].controller
    taken = {s.pin for i, s in enumerate(strips) if i != index and s.controller == board}
    return [p for p in SAFE_PINS if p not in taken]


def needs_restart(old: list[StripLayout], new: list[StripLayout]) -> bool:
    """Cambiar pines o el número de tiras de una placa obliga a reiniciarla (un segundo)."""
    return [(s.controller, s.pin) for s in old] != [(s.controller, s.pin) for s in new]


def layout_to_config(strips: list[StripLayout], stage: tuple[float, float] | None = None,
                     controllers: list[Controller] | None = None,
                     objects: list[StageObject] | None = None) -> dict:
    out: dict = {"strips": []}
    for s in strips:
        d = {"leds": s.leds, "segments": s.segments, "pin": s.pin, "x": s.x, "y": s.y,
             "angle": s.angle, "reverse": s.reverse, "length_cm": s.length_cm}
        if s.shape != "line":
            d.update(shape=s.shape, bend=s.bend, split=s.split, ratio=s.ratio)
        if s.controller:
            d["controller"] = s.controller
        out["strips"].append(d)
    if stage is not None:
        out["stage"] = {"width_m": round(stage[0], 2), "depth_m": round(stage[1], 2)}
    if controllers is not None:
        out["controllers"] = controllers_to_config(controllers)
    if objects:
        out["objects"] = objects_to_config(objects)
    return out


def length_m(strip: StripLayout) -> float:
    return (strip.length_cm or strip.leds * CM_PER_LED) / 100.0


def shape_local(strip: StripLayout, t: float, length: float) -> tuple[float, float]:
    """Punto `t` (0..1 desde la entrada de datos) relativo al centro de la tira, sin girar, en las
    unidades de `length`. Misma geometría que el firmware (shapeLocal) y el simulador."""
    if strip.reverse:
        t = 1 - t
    t = min(1.0, max(0.0, t))
    L = length
    if strip.shape in ("arc", "circle"):
        deg = 360.0 if strip.shape == "circle" else min(360.0, abs(strip.bend_deg))
        if deg < 1:
            return (t - 0.5) * L, 0.0
        th = math.radians(deg)
        r, ph = L / th, (t - 0.5) * th
        sg = -1.0 if strip.shape == "arc" and strip.bend_deg < 0 else 1.0
        return r * math.sin(ph), sg * (r * (1 + math.cos(th / 2)) / 2 - r * math.cos(ph))
    if strip.shape == "corner":
        sp = min(0.95, max(0.05, strip.split))
        be = math.radians(strip.bend_deg)
        cb, sb = math.cos(be), math.sin(be)
        cu, cv = sp * L + (1 - sp) * L * cb, (1 - sp) * L * sb
        mid_u = (min(0.0, cu) + max(sp * L, cu)) / 2
        mid_v = (min(0.0, cv) + max(0.0, cv)) / 2
        if t <= sp:
            u, v = t * L, 0.0
        else:
            u, v = sp * L + (t - sp) * L * cb, (t - sp) * L * sb
        return u - mid_u, v - mid_v
    if strip.shape == "rect":
        k = min(10.0, max(0.1, strip.ratio))
        w, h, d = L * k / (2 * (k + 1)), L / (2 * (k + 1)), t * L
        if d <= w:
            return -w / 2 + d, -h / 2
        if d <= w + h:
            return w / 2, -h / 2 + (d - w)
        if d <= 2 * w + h:
            return w / 2 - (d - w - h), h / 2
        return -w / 2, h / 2 - (d - 2 * w - h)
    return (t - 0.5) * L, 0.0


def strip_point(strip: StripLayout, t: float, stage: tuple[float, float]) -> tuple[float, float]:
    """Punto `t` (0..1 desde la entrada de datos) de la tira en la sala, en metros."""
    w, d = stage
    u, v = shape_local(strip, t, length_m(strip))
    a = math.radians(strip.angle)
    return (strip.x * w + math.cos(a) * u - math.sin(a) * v,
            strip.y * d + math.sin(a) * u + math.cos(a) * v)


def strip_path(strip: StripLayout, stage: tuple[float, float], n: int | None = None) -> list[tuple[float, float]]:
    """Puntos para dibujar la tira (desde la entrada de datos)."""
    n = n or (2 if strip.shape == "line" else 3 if strip.shape == "corner" else 64)
    if strip.shape == "corner":
        sp = min(0.95, max(0.05, strip.split))
        ts = [0.0, 1 - sp, 1.0] if strip.reverse else [0.0, sp, 1.0]
    elif strip.shape == "rect":
        k = min(10.0, max(0.1, strip.ratio))
        w, h = k / (2 * (k + 1)), 1 / (2 * (k + 1))
        ts = [0.0, w, w + h, 2 * w + h, 1.0]
        ts = [1 - x for x in reversed(ts)] if strip.reverse else ts
    else:
        ts = [i / (n - 1) for i in range(n)]
    return [strip_point(strip, t, stage) for t in ts]


def stage_points(strip: StripLayout, stage: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float]]:
    """Extremos de la tira en metros (entrada de datos, final), vista desde arriba."""
    return strip_point(strip, 0.0, stage), strip_point(strip, 1.0, stage)


def align_offsets(boxes: list[tuple[float, float, float, float]], mode: str,
                  stage: tuple[float, float]) -> list[tuple[float, float]]:
    """Desplazamiento (dx, dy) de cada caja (izq., arriba, der., abajo) para alinearlas:
    «top», «bottom», «left», «right», «hcenter» (misma columna) o «vcenter» (misma altura).
    Con una sola caja, contra la pared de la sala (o su centro)."""
    if not boxes:
        return []
    w, d = stage
    if len(boxes) == 1:
        l, t, r, b = 0.0, 0.0, w, d
    else:
        l, t = min(x[0] for x in boxes), min(x[1] for x in boxes)
        r, b = max(x[2] for x in boxes), max(x[3] for x in boxes)
    out = []
    for bl, bt, br, bb in boxes:
        dx = dy = 0.0
        if mode == "left":
            dx = l - bl
        elif mode == "right":
            dx = r - br
        elif mode == "hcenter":
            dx = (l + r) / 2 - (bl + br) / 2
        elif mode == "top":
            dy = t - bt
        elif mode == "bottom":
            dy = b - bb
        elif mode == "vcenter":
            dy = (t + b) / 2 - (bt + bb) / 2
        out.append((dx, dy))
    return out


def room_to_fit(boxes: list[tuple[float, float, float, float]], stage: tuple[float, float],
                margin: float = 0.2) -> tuple[float, float, float, float] | None:
    """Si alguna caja (izq., arriba, der., abajo; metros) se sale de la sala, devuelve
    (dx, dy, ancho, fondo): cuánto correr todo y el tamaño nuevo de la sala (redondeado a 10 cm).
    None si todo cabe. La sala solo crece."""
    if not boxes:
        return None
    w, d = stage
    l, t = min(b[0] for b in boxes), min(b[1] for b in boxes)
    r, btm = max(b[2] for b in boxes), max(b[3] for b in boxes)
    dx = margin - l if l < 0 else 0.0
    dy = margin - t if t < 0 else 0.0
    nw = max(w + dx, r + dx + margin if r > w else 0.0)
    nd = max(d + dy, btm + dy + margin if btm > d else 0.0)
    if dx == 0 and dy == 0 and nw <= w + 1e-6 and nd <= d + 1e-6:
        return None
    return dx, dy, math.ceil(nw * 10 - 1e-6) / 10, math.ceil(nd * 10 - 1e-6) / 10


def zone_centers(strips: list[StripLayout], stage: tuple[float, float]) -> list[int]:
    """x del centro de cada zona en la sala, en ‰ del ancho (para ordenar la persecución)."""
    out = []
    for s in strips:
        for c in range(s.segments):
            a, b = c * s.leds // s.segments, (c + 1) * s.leds // s.segments
            x, _ = strip_point(s, (a + b) / 2 / s.leds, stage)
            out.append(int(min(1.0, max(0.0, x / stage[0])) * 1000 + 0.5))
    return out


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


def _strip_params(s: StripLayout, w: float) -> dict:
    d = {"leds": s.leds, "segments": s.segments, "pin": s.pin,
         "x": round(s.x, 4), "y": round(s.y, 4), "angle": round(s.angle, 1),
         "len": round(length_m(s) / w, 4), "rev": bool(s.reverse)}
    if s.shape != "line":
        d.update(shape=s.shape, bend=round(s.bend_deg, 1), split=round(s.split, 3), ratio=round(s.ratio, 3))
    return d


def layout_command(strips: list[StripLayout], stage: tuple[float, float] = DEFAULT_STAGE):
    """Comando con TODO el montaje (para el simulador o una sola placa): tiras + posición en la sala.
    `len` es el largo en fracción del ancho de la sala (así el ESP32 calcula la x de cada luz)."""
    from .commands import LightCommand
    w, d = stage
    return LightCommand("layout", {"strips": [_strip_params(s, w) for s in strips],
                                   "aspect": round(d / w, 4)})


def board_commands(strips: list[StripLayout], stage: tuple[float, float],
                   boards: int) -> list[tuple[int, object]]:
    """(placa, comando) para cada placa con tiras. Con una sola placa, el montaje completo; con
    varias, cada una recibe sus tiras y la numeración común: `zone0` (su primera zona, desde 0),
    `segs` (partes de todas las tiras) y `cx` (x de cada zona, ‰) para que la persecución recorra
    todas las placas en orden."""
    from .commands import LightCommand
    if boards <= 1:
        return [(0, layout_command(strips, stage))]
    w, d = stage
    segs = [s.segments for s in strips]
    cx = zone_centers(strips, stage)
    out = []
    for b in range(boards):
        own = [s for s in strips if s.controller == b]
        first = sum(s.segments for s in strips if s.controller < b)   # tiras agrupadas por placa
        if own:
            out.append((b, LightCommand("layout", {
                "strips": [_strip_params(s, w) for s in own], "aspect": round(d / w, 4),
                "zone0": first, "segs": segs, "cx": cx})))
    return out
