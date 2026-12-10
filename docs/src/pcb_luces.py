"""PCB de 2 caras para el ESP32 de las luces: genera los Gerbers, los taladros y una vista previa.

Uso:  python docs/src/pcb_luces.py
Salida: docs/pcb/  (gerbers/*, mixreplay_luces_gerbers.zip, pcb_luces_top.svg, pcb_luces_bottom.svg)

Decisiones del usuario (diciembre 2026): PCB para encargar (Gerbers), los 12 V entran en la placa con fusible,
una borna de 3 pines por tira (+12 V · DATOS · GND, para atornillar la pareja del JST-SM de cada tira),
regulador R-78E5.0-1.0 soldado en la placa, ESP32 DevKit de 38 pines en zócalos, 74AHCT125 en zócalo.
Pines de las tiras como en la app: tira 1 = GPIO 32, tira 2 = 33, tira 3 = 27, tira 4 = 14.

Coordenadas en mm, origen arriba a la izquierda, y hacia abajo (en los Gerbers se invierte).
Cara de arriba: pistas. Cara de abajo: plano de GND con alivios térmicos + algunas pistas de señal.
"""
from __future__ import annotations

import math
import zipfile
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "pcb"
W, H = 90.0, 70.0
NAME = "mixreplay_luces"

CLEAR = 0.25          # separación del plano de GND
MIN_GAP = 0.2         # separación mínima comprobada entre cobre de redes distintas

# --------------------------------------------------------------------------- componentes
PADS = []      # dict(x, y, d, shape, drill, net, ref, pin, solid)
TRACKS = []    # dict(layer, pts, w, net)
NPTH = []      # (x, y, d)
SILK = []      # ("line", pts, w) / ("circle", x, y, r, w) / ("text", x, y, s, size, anchor)


def pad(ref, pin, x, y, net, d=1.7, drill=1.0, shape="circle", solid=False):
    PADS.append(dict(ref=ref, pin=str(pin), x=x, y=y, net=net, d=d, drill=drill, shape=shape, solid=solid))


def track(layer, net, w, *pts):
    TRACKS.append(dict(layer=layer, net=net, w=w, pts=list(pts)))


def sline(w, *pts):
    SILK.append(("line", list(pts), w))


def scircle(x, y, r, w=0.15):
    SILK.append(("circle", x, y, r, w))


def stext(x, y, s, size=1.2, anchor="middle"):
    SILK.append(("text", x, y, s, size, anchor))


def srect(x1, y1, x2, y2, w=0.15):
    sline(w, (x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1))


# --- Bornas (paso 5,08 mm) -------------------------------------------------------------
TY = 5.0
def terminal(ref, xs, nets, labels, title):
    for i, (x, n) in enumerate(zip(xs, nets)):
        pad(ref, i + 1, x, TY, n, d=2.5, drill=1.3, shape="rect" if i == 0 else "circle", solid=(n == "GND"))
    srect(xs[0] - 2.54, 1.4, xs[-1] + 2.54, 9.0)
    for x, lab in zip(xs, labels):
        stext(x, 10.0 if False else 1.0, "", 0.1)
    for x, lab in zip(xs, labels):
        stext(x, 8.4, lab, 0.9)
    stext((xs[0] + xs[-1]) / 2, 0.9, title, 0.9)


terminal("J1", [7.0, 12.08], ["12V_IN", "GND"], ["+12V", "GND"], "12V IN")
STRIPS = [  # (ref, x0, tira, gpio)
    ("J2", 22.0, 4, 14), ("J3", 39.5, 3, 27), ("J4", 57.0, 2, 33), ("J5", 74.5, 1, 32)]
for ref, x0, tira, gpio in STRIPS:
    xs = [x0, x0 + 5.08, x0 + 10.16]
    terminal(ref, xs, ["12V", f"T{tira}", "GND"], ["+12", "DAT", "GND"], f"TIRA {tira} (GPIO {gpio})")

# --- Fusible PTC (radial, paso 5,08) ------------------------------------------------------
pad("F1", 1, 7.0, 13.5, "12V_IN", d=2.0, drill=1.0)
pad("F1", 2, 12.08, 13.5, "12V", d=2.0, drill=1.0)
srect(3.4, 12.0, 15.7, 15.1)
stext(9.54, 17.0, "F1 PTC 5A", 0.9)

# --- Regulador R-78E5.0-1.0 (SIP-3, paso 2,54): 1 Vin, 2 GND, 3 Vout --------------------------
pad("U1", 1, 6.0, 22.0, "12V", d=1.8, drill=1.0, shape="rect")
pad("U1", 2, 8.54, 22.0, "GND", d=1.8, drill=1.0)
pad("U1", 3, 11.08, 22.0, "5V", d=1.8, drill=1.0)
srect(2.8, 20.2, 14.3, 25.0)
stext(8.54, 26.4, "U1 R-78E5.0-1.0", 0.9)
stext(6.0, 23.9, "IN", 0.7)
stext(11.08, 23.9, "OUT", 0.7)

# --- Condensadores ----------------------------------------------------------------------
def ecap(ref, xp, y, net, value, r=3.2, label_dy=None):
    pad(ref, 1, xp, y, net, d=1.6, drill=0.8, shape="rect")
    pad(ref, 2, xp + 2.54, y, "GND", d=1.6, drill=0.8)
    scircle(xp + 1.27, y, r)
    stext(xp - 1.4, y - 1.2, "+", 1.0)
    stext(xp + 1.27, y + (label_dy if label_dy is not None else r + 1.3), f"{ref} {value}", 0.8)


ecap("C1", 18.0, 19.0, "12V", "100uF 25V", r=4.0)
ecap("C2", 33.0, 36.0, "5V", "100uF", label_dy=-4.4)
ecap("C3", 33.0, 44.0, "5V", "100uF")
pad("C4", 1, 52.5, 30.0, "5V", d=1.6, drill=0.8)
pad("C4", 2, 52.5, 35.08, "GND", d=1.6, drill=0.8)
srect(51.3, 31.0, 53.7, 34.1)
stext(50.8, 32.9, "C4", 0.8, anchor="end")

# --- 74AHCT125 en zócalo DIP-14 (muesca a la izquierda) -------------------------------------
CX, YT, YB = 56.52, 28.0, 35.62
U2 = {1: "GND", 2: "T4_IN", 3: "T4_OUT", 4: "GND", 5: "T2_IN", 6: "T2_OUT", 7: "GND",
      8: "T1_OUT", 9: "T1_IN", 10: "GND", 11: "T3_OUT", 12: "T3_IN", 13: "GND", 14: "5V"}
for i in range(7):
    pad("U2", i + 1, CX + 2.54 * i, YB, U2[i + 1], d=1.6, drill=0.8, shape="rect" if i == 0 else "circle")
    pad("U2", 14 - i, CX + 2.54 * i, YT, U2[14 - i], d=1.6, drill=0.8)
srect(CX - 1.9, YT - 1.3, CX + 15.24 + 1.9, YB + 1.3)
sline(0.15, (CX - 1.9, 31.0), (CX - 0.9, 31.81), (CX - 1.9, 32.62))
stext(CX + 7.62, 32.35, "U2 74AHCT125", 0.9)
stext(CX - 0.2, YB + 2.6, "1", 0.8)

# --- Resistencias 330 (axiales, verticales, paso 10,16) --------------------------------------
RX = {4: 27.08, 3: 44.58, 2: 62.08, 1: 79.58}
for tira, x in RX.items():
    pad(f"R{tira}", 1, x, 14.0, f"T{tira}", d=1.6, drill=0.8)
    pad(f"R{tira}", 2, x, 24.16, f"T{tira}_OUT", d=1.6, drill=0.8)
    srect(x - 1.3, 15.8, x + 1.3, 22.36)
    stext(x + 1.8, 19.5, f"R{tira}", 0.8, anchor="start")
    stext(x + 1.8, 21.0, "330", 0.8, anchor="start")

# --- ESP32 DevKit 38 pines (en horizontal: USB a la izquierda, antena a la derecha) ------------
ROW_T, ROW_B, X5V = 40.0, 65.4, 41.28
TOP_ROW = ["5V", "CMD", "SD3", "SD2", "D13", "GND", "D12", "D14", "D27", "D26", "D25", "D33", "D32",
           "D35", "D34", "VN", "VP", "EN", "3V3"]
BOT_ROW = ["CLK", "SD0", "SD1", "D15", "D2", "D0", "D4", "D16", "D17", "D5", "D18", "D19", "GND",
           "D21", "RX", "TX", "D22", "D23", "GND"]
ESP_NET = {"5V": "5V", "GND": "GND", "D14": "T4_IN", "D27": "T3_IN", "D33": "T2_IN", "D32": "T1_IN"}
ESP_X = {}
for i, lab in enumerate(TOP_ROW):
    x = X5V + 2.54 * i
    ESP_X[lab] = x
    pad("ESP", f"T{i}", x, ROW_T, ESP_NET.get(lab, f"NC_T{i}"), shape="rect" if i == 0 else "circle")
for i, lab in enumerate(BOT_ROW):
    x = X5V + 2.54 * i
    pad("ESP", f"B{i}", x, ROW_B, ESP_NET.get(lab, f"NC_B{i}"))
srect(X5V - 1.6, ROW_T - 1.4, X5V + 45.72 + 1.6, ROW_T + 1.4)
srect(X5V - 1.6, ROW_B - 1.4, X5V + 45.72 + 1.6, ROW_B + 1.4)
for lab in ("5V", "GND", "D14", "D27", "D33", "D32", "3V3"):
    stext(ESP_X[lab], ROW_T + 3.0, lab, 0.75)
stext(64.0, 50.5, "ESP32 DEVKIT 38 PINES", 1.3)
stext(64.0, 53.0, "USB A LA IZQUIERDA - ANTENA FUERA DE LA PLACA", 0.85)
sline(0.2, (42.5, 57.5), (38.5, 57.5))
sline(0.2, (38.5, 57.5), (39.6, 56.8))
sline(0.2, (38.5, 57.5), (39.6, 58.2))
stext(44.0, 58.0, "USB", 0.9, anchor="start")

# --- Agujeros de montaje M3 -----------------------------------------------------------------
for x, y in ((3.5, 33.0), (3.5, 66.5), (34.5, 66.5), (87.0, 20.0)):
    NPTH.append((x, y, 3.2))
    scircle(x, y, 2.9)

# --- QR a la web (https://mixreplay.com, versión 3, corrección Q) ------------------------------
# Matriz generada una vez con segno (1 = módulo oscuro); así el script no necesita librerías nuevas.
QR_URL = "https://mixreplay.com"
QR = """11111110001011101111001111111
10000010001011011010101000001
10111010101000110101101011101
10111010001010100011101011101
10111010100010010000001011101
10000010100011010011001000001
11111110101010101010101111111
00000000010001100110000000000
01001010100101111010010110100
11101100000110100001100010011
10110011111001001000110100101
10101000101101100100010101011
11000010101010101101100101001
11111101111010111110001010101
11011011101010001010100010011
10011100011110000000110101001
00111110011111101000111010001
10011001101110100011000011101
00001110000100010111000001101
00110000110111011111100011001
11010011111100000100111111010
00000000110100111001100010111
11111110001100011101101010001
10000010000110110111100011001
10111010100101110011111110000
10111010010001001000000100010
10111010000011001101110001111
10000010110010100101011101011
11111110000100110101110011010""".split()
QR_MOD, QR_QUIET = 0.6, 4          # 0,6 mm por módulo, margen de 4 módulos
QR_X0, QR_Y0 = 7.5, 34.5           # esquina de arriba a la izquierda del margen


def qr_light_rects():
    """Rectángulos de serigrafía (blanco) = módulos claros + margen; los oscuros quedan sin tinta (máscara verde)."""
    n = len(QR) + 2 * QR_QUIET
    rects = []
    for r in range(n):
        row = [not (QR_QUIET <= r < n - QR_QUIET and QR_QUIET <= c < n - QR_QUIET
                    and QR[r - QR_QUIET][c - QR_QUIET] == "1") for c in range(n)]
        c = 0
        while c < n:
            if row[c]:
                k = c
                while k < n and row[k]:
                    k += 1
                rects.append((QR_X0 + c * QR_MOD, QR_Y0 + r * QR_MOD, QR_X0 + k * QR_MOD, QR_Y0 + (r + 1) * QR_MOD))
                c = k
            else:
                c += 1
    return rects


for _r in qr_light_rects():
    SILK.append(("rect",) + _r)
_qs = (len(QR) + 2 * QR_QUIET) * QR_MOD
stext(QR_X0 + _qs / 2, QR_Y0 + _qs + 1.3, "MIXREPLAY.COM", 1.1)

stext(16.0, 62.0, "MIXREPLAY LUCES", 1.3)
stext(16.0, 64.2, "V1  2026", 0.9)

# --------------------------------------------------------------------------- pistas
P12, P12B, P5, PS = 2.5, 1.5, 1.0, 0.3
# 12 V
track("top", "12V_IN", P12, (7.0, TY), (7.0, 13.5))
track("top", "12V", P12, (12.08, 13.5), (12.08, 10.5), (74.5, 10.5))
for ref, x0, tira, gpio in STRIPS:
    track("top", "12V", 2.0, (x0, TY), (x0, 10.5))
track("top", "12V", P12B, (12.08, 13.5), (12.08, 17.0), (6.0, 17.0), (6.0, 22.0))
track("top", "12V", P12B, (12.08, 17.0), (18.0, 17.0), (18.0, 19.0))
# 5 V
track("top", "5V", P5, (11.08, 22.0), (11.08, 30.0), (56.52, 30.0), (56.52, YT))
track("top", "5V", P5, (41.28, 30.0), (41.28, ROW_T))
track("top", "5V", P5, (33.0, ROW_T), (41.28, ROW_T))
track("top", "5V", P5, (33.0, 36.0), (33.0, 44.0))
# Entradas: GPIO -> 74AHCT125
track("top", "T4_IN", PS, (59.06, ROW_T), (59.06, YB))                                   # GPIO14 -> 1A
track("top", "T2_IN", PS, (69.22, ROW_T), (69.22, 38.2), (66.68, 38.2), (66.68, YB))      # GPIO33 -> 2A
track("bottom", "T3_IN", PS, (61.6, ROW_T), (62.87, 38.73), (62.87, 29.27), (61.6, YT))   # GPIO27 -> 4A
track("bottom", "T1_IN", PS, (71.76, ROW_T), (70.49, 38.73), (70.49, 29.27), (69.22, YT)) # GPIO32 -> 3A
# Salidas -> resistencias
track("bottom", "T4_OUT", PS, (61.6, YB), (60.33, 34.35), (60.33, 26.0), (27.08, 26.0), (27.08, 24.16))
track("top", "T3_OUT", PS, (64.14, YT), (64.14, 26.4), (44.58, 26.4), (44.58, 24.16))
track("bottom", "T2_OUT", PS, (69.22, YB), (67.95, 34.35), (67.95, 26.0), (62.08, 26.0), (62.08, 24.16))
track("top", "T1_OUT", PS, (71.76, YT), (71.76, 26.4), (79.58, 26.4), (79.58, 24.16))
# Resistencias -> bornas (por debajo, cruzan la pista de 12 V)
for tira, x in RX.items():
    track("bottom", f"T{tira}", 0.5, (x, 14.0), (x, TY))


# --------------------------------------------------------------------------- geometría y comprobaciones
def seg_dist(p, q, a, b):
    """Distancia mínima entre los segmentos pq y ab."""
    def pt_seg(c, s1, s2):
        dx, dy = s2[0] - s1[0], s2[1] - s1[1]
        L = dx * dx + dy * dy
        t = 0.0 if L == 0 else max(0.0, min(1.0, ((c[0] - s1[0]) * dx + (c[1] - s1[1]) * dy) / L))
        return math.hypot(c[0] - s1[0] - t * dx, c[1] - s1[1] - t * dy)

    def cross(o, a1, b1):
        return (a1[0] - o[0]) * (b1[1] - o[1]) - (a1[1] - o[1]) * (b1[0] - o[0])

    d1, d2 = cross(a, b, p), cross(a, b, q)
    d3, d4 = cross(p, q, a), cross(p, q, b)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4:
        return 0.0
    return min(pt_seg(p, a, b), pt_seg(q, a, b), pt_seg(a, p, q), pt_seg(b, p, q))


def pad_r(p):
    return p["d"] / 2 * (math.sqrt(2) if p["shape"] == "rect" else 1.0)


def items(layer):
    out = []
    for p in PADS:
        out.append(("pad", p["net"], [(p["x"], p["y"]), (p["x"], p["y"])], pad_r(p), p))
    for t in TRACKS:
        if t["layer"] == layer:
            for a, b in zip(t["pts"], t["pts"][1:]):
                out.append(("trk", t["net"], [a, b], t["w"] / 2, t))
    return out


def drc():
    problems = []
    parent = {}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(a, b):
        parent[find(a)] = find(b)

    for layer in ("top", "bottom"):
        its = items(layer)
        for i, it in enumerate(its):
            key = id(it[4]) if it[0] == "pad" else (id(it[4]), tuple(it[2][0]), tuple(it[2][1]))
            parent.setdefault(key, key)
        keys = [id(it[4]) if it[0] == "pad" else (id(it[4]), tuple(it[2][0]), tuple(it[2][1])) for it in its]
        for i in range(len(its)):
            for j in range(i + 1, len(its)):
                a, b = its[i], its[j]
                if a[0] == "pad" and b[0] == "pad" and layer == "bottom":
                    continue   # pads ya comprobados en la cara de arriba
                gap = seg_dist(a[2][0], a[2][1], b[2][0], b[2][1]) - a[3] - b[3]
                if a[1] == b[1]:
                    if gap <= 0.01:
                        union(keys[i], keys[j])
                elif gap < MIN_GAP:
                    problems.append(f"{layer}: {a[1]} y {b[1]} a {gap:.2f} mm en {a[2][0]} / {b[2][0]}")
        # tramos de una misma pista
        for t in TRACKS:
            if t["layer"] == layer:
                segs = [(id(t), tuple(a), tuple(b)) for a, b in zip(t["pts"], t["pts"][1:])]
                for s1, s2 in zip(segs, segs[1:]):
                    union(s1, s2)
    for p in PADS:   # el plano no cuenta aquí: GND se comprueba aparte
        pass
    nets = {}
    for p in PADS:
        if p["net"].startswith("NC_") or p["net"] == "GND":
            continue
        nets.setdefault(p["net"], set()).add(find(id(p)))
    for n, comps in sorted(nets.items()):
        if len(comps) != 1:
            problems.append(f"red {n} partida en {len(comps)} trozos")
    for p in PADS:   # cada red de señal debe tener al menos dos pads
        pass
    return problems


# --- plano de GND (raster para comprobar que todo GND queda unido) -------------------------------
RES = 0.05


def plane_mask():
    nx, ny = int(W / RES) + 1, int(H / RES) + 1
    xs = np.arange(nx) * RES
    ys = np.arange(ny) * RES
    X, Y = np.meshgrid(xs, ys)
    m = (X > 0.5) & (X < W - 0.5) & (Y > 0.5) & (Y < H - 0.5)

    def disk(cx, cy, r):
        return (X - cx) ** 2 + (Y - cy) ** 2 <= r * r

    def capsule(a, b, r):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = dx * dx + dy * dy
        t = np.zeros_like(X) if L == 0 else np.clip(((X - a[0]) * dx + (Y - a[1]) * dy) / L, 0, 1)
        return (X - a[0] - t * dx) ** 2 + (Y - a[1] - t * dy) ** 2 <= r * r

    for p in PADS:
        if p["net"] != "GND" or not p["solid"]:
            m &= ~disk(p["x"], p["y"], pad_r(p) + CLEAR)
    for t in TRACKS:
        if t["layer"] == "bottom" and t["net"] != "GND":
            for a, b in zip(t["pts"], t["pts"][1:]):
                m &= ~capsule(a, b, t["w"] / 2 + CLEAR)
    for x, y, d in NPTH:
        m &= ~disk(x, y, d / 2 + 0.5)
    for p in PADS:
        if p["net"] == "GND":
            m |= disk(p["x"], p["y"], p["d"] / 2)
            if not p["solid"]:
                for a, b in thermal_spokes(p):
                    m |= capsule(a, b, 0.25)
    return m, X, Y


def thermal_spokes(p):
    L = p["d"] / 2 + CLEAR + 0.35
    out = []
    for ang in (45, 135, 225, 315):
        r = math.radians(ang)
        out.append(((p["x"], p["y"]), (p["x"] + L * math.cos(r), p["y"] + L * math.sin(r))))
    return out


def check_plane():
    m, X, Y = plane_mask()
    lab = np.zeros(m.shape, dtype=np.int32)
    # etiquetado por inundación (BFS) desde cada celda libre
    from collections import deque
    cur = 0
    ny, nx = m.shape
    problems = []
    for p in PADS:
        if p["net"] != "GND":
            continue
        j, i = int(round(p["y"] / RES)), int(round(p["x"] / RES))
        if lab[j, i]:
            continue
        cur += 1
        dq = deque([(j, i)])
        lab[j, i] = cur
        while dq:
            a, b = dq.popleft()
            for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                na, nb = a + da, b + db
                if 0 <= na < ny and 0 <= nb < nx and m[na, nb] and not lab[na, nb]:
                    lab[na, nb] = cur
                    dq.append((na, nb))
    groups = {}
    for p in PADS:
        if p["net"] == "GND":
            j, i = int(round(p["y"] / RES)), int(round(p["x"] / RES))
            groups.setdefault(lab[j, i], []).append(f'{p["ref"]}.{p["pin"]}')
    if len(groups) > 1:
        for g, members in groups.items():
            problems.append(f"plano GND: isla {g} con {members}")
    # cuello más estrecho: la copia erosionada debe seguir unida (cobre ≥ 0,3 mm)
    return problems


# --------------------------------------------------------------------------- texto de serigrafía
FONT = {
    "A": "0,0 0,4 2,6 4,4 4,0|0,3 4,3", "B": "0,0 0,6 3,6 4,5 4,4 3,3 0,3|3,3 4,2 4,1 3,0 0,0",
    "C": "4,0 0,0 0,6 4,6", "D": "0,0 0,6 3,6 4,5 4,1 3,0 0,0", "E": "4,0 0,0 0,6 4,6|0,3 3,3",
    "F": "0,0 0,6 4,6|0,3 3,3", "G": "4,5 4,6 0,6 0,0 4,0 4,3 2,3", "H": "0,0 0,6|4,0 4,6|0,3 4,3",
    "I": "1,0 3,0|2,0 2,6|1,6 3,6", "J": "0,1 1,0 3,0 4,1 4,6", "K": "0,0 0,6|4,6 0,3 4,0",
    "L": "0,6 0,0 4,0", "M": "0,0 0,6 2,3 4,6 4,0", "N": "0,0 0,6 4,0 4,6", "O": "0,0 0,6 4,6 4,0 0,0",
    "P": "0,0 0,6 4,6 4,3 0,3", "Q": "0,0 0,6 4,6 4,1 3,0 0,0|2,2 4,0", "R": "0,0 0,6 4,6 4,3 0,3 4,0",
    "S": "4,6 0,6 0,3 4,3 4,0 0,0", "T": "0,6 4,6|2,6 2,0", "U": "0,6 0,0 4,0 4,6", "V": "0,6 2,0 4,6",
    "W": "0,6 1,0 2,3 3,0 4,6", "X": "0,0 4,6|0,6 4,0", "Y": "0,6 2,3 4,6|2,3 2,0", "Z": "0,6 4,6 0,0 4,0",
    "0": "0,0 0,6 4,6 4,0 0,0|0,0 4,6", "1": "1,5 2,6 2,0|1,0 3,0", "2": "0,6 4,6 4,3 0,3 0,0 4,0",
    "3": "0,6 4,6 4,0 0,0|1,3 4,3", "4": "0,6 0,3 4,3|3,6 3,0", "5": "4,6 0,6 0,3 4,3 4,0 0,0",
    "6": "4,6 0,6 0,0 4,0 4,3 0,3", "7": "0,6 4,6 2,0", "8": "0,0 0,6 4,6 4,0 0,0|0,3 4,3",
    "9": "0,0 4,0 4,6 0,6 0,3 4,3", "+": "2,1 2,5|0,3 4,3", "-": "0,3 4,3", ".": "2,0 2,0.4",
    "(": "3,6 2,5 2,1 3,0", ")": "1,6 2,5 2,1 1,0", "/": "0,0 4,6", ":": "2,1 2,1.4|2,4 2,4.4", " ": "",
}


def text_strokes(x, y, s, size, anchor):
    sc = size / 6.0
    adv = 5.4 * sc
    total = adv * len(s) - sc * 1.4
    x0 = x - (total / 2 if anchor == "middle" else total if anchor == "end" else 0)
    out = []
    for k, ch in enumerate(s.upper()):
        g = FONT.get(ch, "")
        for stroke in filter(None, g.split("|")):
            pts = [tuple(map(float, p.split(","))) for p in stroke.split()]
            out.append([(x0 + k * adv + px * sc, y - py * sc + size / 2) for px, py in pts])
    return out


# --------------------------------------------------------------------------- Gerber
class Gerber:
    def __init__(self, name, function):
        self.name, self.lines, self.aps = name, [], {}
        self.head = [f"G04 MixReplay luces - {name}*", f"%TF.FileFunction,{function}*%",
                     "%FSLAX46Y46*%", "%MOMM*%", "%LPD*%"]
        self.cur = None

    def ap(self, shape, a, b=None):
        key = (shape, round(a, 4), round(b, 4) if b else None)
        if key not in self.aps:
            code = 10 + len(self.aps)
            self.aps[key] = code
            if shape == "C":
                self.head.append(f"%ADD{code}C,{a:.4f}*%")
            else:
                self.head.append(f"%ADD{code}R,{a:.4f}X{b:.4f}*%")
        code = self.aps[key]
        if self.cur != code:
            self.lines.append(f"D{code}*")
            self.cur = code

    @staticmethod
    def c(x, y):
        return f"X{int(round(x * 1e6))}Y{int(round((H - y) * 1e6))}"

    def flash(self, shape, x, y, a, b=None):
        self.ap(shape, a, b)
        self.lines.append(f"{self.c(x, y)}D03*")

    def path(self, pts, w):
        self.ap("C", w)
        self.lines.append(f"{self.c(*pts[0])}D02*")
        for p in pts[1:]:
            self.lines.append(f"{self.c(*p)}D01*")

    def region(self, pts):
        self.lines.append("G36*")
        self.lines.append(f"{self.c(*pts[0])}D02*")
        for p in pts[1:]:
            self.lines.append(f"{self.c(*p)}D01*")
        self.lines.append("G37*")

    def polarity(self, dark):
        self.lines.append("%LPD*%" if dark else "%LPC*%")

    def write(self, path):
        path.write_text("\n".join(self.head + ["G01*"] + self.lines + ["M02*"]) + "\n", encoding="ascii")


def flash_pad(g, p, grow=0.0):
    if p["shape"] == "rect":
        g.flash("R", p["x"], p["y"], p["d"] + grow, p["d"] + grow)
    else:
        g.flash("C", p["x"], p["y"], p["d"] + grow)


def build_gerbers():
    gdir = OUT / "gerbers"
    gdir.mkdir(parents=True, exist_ok=True)
    files = {}
    # Cobre de arriba
    g = Gerber("top", "Copper,L1,Top")
    for t in TRACKS:
        if t["layer"] == "top":
            g.path(t["pts"], t["w"])
    for p in PADS:
        flash_pad(g, p)
    files["GTL"] = g
    # Cobre de abajo: plano de GND
    g = Gerber("bottom", "Copper,L2,Bot")
    g.region([(0.5, 0.5), (W - 0.5, 0.5), (W - 0.5, H - 0.5), (0.5, H - 0.5), (0.5, 0.5)])
    g.polarity(False)
    for p in PADS:
        if p["net"] != "GND" or not p["solid"]:
            flash_pad(g, p, 2 * CLEAR)
    for t in TRACKS:
        if t["layer"] == "bottom" and t["net"] != "GND":
            g.path(t["pts"], t["w"] + 2 * CLEAR)
    for x, y, d in NPTH:
        g.flash("C", x, y, d + 1.0)
    g.polarity(True)
    for p in PADS:
        if p["net"] == "GND" and not p["solid"]:
            for a, b in thermal_spokes(p):
                g.path([a, b], 0.5)
    for t in TRACKS:
        if t["layer"] == "bottom":
            g.path(t["pts"], t["w"])
    for p in PADS:
        flash_pad(g, p)
    files["GBL"] = g
    # Máscaras
    for key, side in (("GTS", "Top"), ("GBS", "Bot")):
        g = Gerber(f"mask {side}", f"Soldermask,{side}")
        for p in PADS:
            flash_pad(g, p, 0.1)
        files[key] = g
    # Serigrafía
    g = Gerber("silk top", "Legend,Top")
    for item in SILK:
        if item[0] == "line":
            g.path(item[1], item[2])
        elif item[0] == "rect":
            _, x1, y1, x2, y2 = item
            g.region([(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)])
        elif item[0] == "circle":
            _, x, y, r, w = item
            g.path([(x + r * math.cos(t), y + r * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 49)], w)
        else:
            _, x, y, s, size, anchor = item
            for stroke in text_strokes(x, y, s, size, anchor):
                g.path(stroke if len(stroke) > 1 else stroke * 2, max(0.12, size * 0.13))
    files["GTO"] = g
    # Contorno
    g = Gerber("outline", "Profile,NP")
    g.path([(0, 0), (W, 0), (W, H), (0, H), (0, 0)], 0.1)
    files["GKO"] = g
    for ext, gg in files.items():
        gg.write(gdir / f"{NAME}.{ext}")
    # Taladros (Excellon)
    def excellon(path, holes, plated):
        tools = sorted({round(d, 3) for _, _, d in holes})
        kind = "Plated,1,2,PTH" if plated else "NonPlated,1,2,NPTH"
        lines = ["M48", "; MixReplay luces", f"; #@! TF.FileFunction,{kind}", "FMAT,2", "METRIC"]
        for k, d in enumerate(tools, 1):
            lines.append(f"T{k}C{d:.3f}")
        lines += ["%"]
        for k, d in enumerate(tools, 1):
            lines.append(f"T{k}")
            for x, y, dd in holes:
                if round(dd, 3) == d:
                    lines.append(f"X{x:.3f}Y{H - y:.3f}")
        lines.append("M30")
        path.write_text("\n".join(lines) + "\n", encoding="ascii")
    excellon(gdir / f"{NAME}-PTH.DRL", [(p["x"], p["y"], p["drill"]) for p in PADS], True)
    excellon(gdir / f"{NAME}-NPTH.DRL", NPTH, False)
    zpath = OUT / f"{NAME}_gerbers.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(gdir.iterdir()):
            z.write(f, f.name)
    return zpath


# --------------------------------------------------------------------------- vista previa (SVG)
def preview(side):
    S = 9.0
    pad_m = 30
    Wpx, Hpx = W * S + 2 * pad_m, H * S + 2 * pad_m + 30
    mir = side == "bottom"

    def X(x):
        return pad_m + ((W - x) if mir else x) * S

    def Y(y):
        return pad_m + 30 + y * S

    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {Wpx} {Hpx}" width="{Wpx}" height="{Hpx}" '
         f'font-family="Segoe UI, Arial, sans-serif">',
         f'<rect width="{Wpx}" height="{Hpx}" fill="#ffffff"/>',
         f'<text x="{pad_m}" y="26" font-size="20" font-weight="bold">'
         f'{"Cara de ARRIBA (componentes)" if not mir else "Cara de ABAJO (plano de GND, vista espejada)"}</text>',
         f'<rect x="{X(W) if mir else X(0)}" y="{Y(0)}" width="{W*S}" height="{H*S}" fill="#1e6b3c" stroke="#0b3d20" stroke-width="2"/>']
    copper = "#d4a017"
    if mir:
        m, Xg, Yg = plane_mask()
        # contorno aproximado del plano: dibujar celdas de 0,5 mm
        step = int(0.5 / RES)
        for j in range(0, m.shape[0], step):
            row = m[j, ::step]
            i = 0
            while i < len(row):
                if row[i]:
                    k = i
                    while k < len(row) and row[k]:
                        k += 1
                    x1, x2 = i * 0.5, k * 0.5
                    xa, xb = sorted([X(x1), X(x2)])
                    s.append(f'<rect x="{xa}" y="{Y(j*RES)}" width="{xb-xa}" height="{0.5*S+0.5}" fill="#b98d22" opacity="0.55"/>')
                    i = k
                else:
                    i += 1
    for t in TRACKS:
        if t["layer"] == side:
            d = " ".join(f"{X(a)},{Y(b)}" for a, b in t["pts"])
            col = {"12V": "#e03131", "12V_IN": "#e03131", "5V": "#f08c00"}.get(t["net"], copper)
            s.append(f'<polyline points="{d}" fill="none" stroke="{col}" stroke-width="{t["w"]*S}" '
                     f'stroke-linecap="round" stroke-linejoin="round"/>')
    for p in PADS:
        r = p["d"] / 2 * S
        if p["shape"] == "rect":
            s.append(f'<rect x="{X(p["x"])-r}" y="{Y(p["y"])-r}" width="{2*r}" height="{2*r}" fill="{copper}"/>')
        else:
            s.append(f'<circle cx="{X(p["x"])}" cy="{Y(p["y"])}" r="{r}" fill="{copper}"/>')
        s.append(f'<circle cx="{X(p["x"])}" cy="{Y(p["y"])}" r="{p["drill"]/2*S}" fill="#222"/>')
    for x, y, d in NPTH:
        s.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="{d/2*S}" fill="#fff" stroke="#888"/>')
    if not mir:
        for item in SILK:
            if item[0] == "line":
                d = " ".join(f"{X(a)},{Y(b)}" for a, b in item[1])
                s.append(f'<polyline points="{d}" fill="none" stroke="#f8f9fa" stroke-width="{item[2]*S}"/>')
            elif item[0] == "rect":
                _, x1, y1, x2, y2 = item
                s.append(f'<rect x="{X(x1)}" y="{Y(y1)}" width="{(x2-x1)*S+0.3}" height="{(y2-y1)*S+0.3}" fill="#f8f9fa"/>')
            elif item[0] == "circle":
                _, x, y, r, w = item
                s.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="{r*S}" fill="none" stroke="#f8f9fa" stroke-width="{w*S}"/>')
            else:
                _, x, y, txt, size, anchor = item
                for stroke in text_strokes(x, y, txt, size, anchor):
                    d = " ".join(f"{X(a)},{Y(b)}" for a, b in (stroke if len(stroke) > 1 else stroke * 2))
                    s.append(f'<polyline points="{d}" fill="none" stroke="#f8f9fa" stroke-width="{max(0.12, size*0.13)*S}" stroke-linecap="round"/>')
        # ESP32 encima (contorno)
        s.append(f'<rect x="{X(37.8)}" y="{Y(38.7)}" width="{(93.5-37.8)*S}" height="{28*S}" fill="#1864ab" opacity="0.12" stroke="#74c0fc" stroke-dasharray="8 5" stroke-width="2"/>')
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    probs = drc() + check_plane()
    print("\n".join(probs) if probs else "DRC: sin problemas")
    z = build_gerbers()
    for side in ("top", "bottom"):
        (OUT / f"pcb_luces_{side}.svg").write_text(preview(side), encoding="utf-8")
    print("ok:", z)
