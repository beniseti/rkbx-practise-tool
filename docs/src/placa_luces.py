"""Genera docs/esquema_luces.svg y docs/placa_luces.svg (placa de puntos para el ESP32 de luces).

Uso:  python docs/src/placa_luces.py
(Los PNG se sacan de los SVG con el Chromium/Playwright del entorno; ver docs/placa_luces.md.)

Rejilla de la placa: 30 columnas x 24 filas (placa de 7 x 9 cm, paso 2,54 mm).
Coordenadas (x, y): x = columna 0..29 (se rotula 1..30), y = fila 0..23 (se rotula A..X).
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parents[1]

COLS, ROWS = 30, 24
P = 24          # píxeles por agujero
FONT = 'font-family="Segoe UI, Arial, sans-serif"'

C12 = "#d62828"   # +12 V
C5 = "#f08c00"    # +5 V
CG = "#222222"    # GND
CA = "#1c7ed6"    # GPIO -> entrada del 74HCT245
CB = "#2b8a3e"    # salida -> resistencia -> tira
CJ = "#7048e8"    # puentes de cable (lado de componentes)


def hole(x: int, y: int) -> str:
    return f"{chr(65 + y)}{x + 1}"


# --------------------------------------------------------------------------- red de la placa
# Pistas por debajo (lado de soldadura): (color, grosor, [(x, y), ...])
TRACES: list[tuple[str, float, list[tuple[float, float]]]] = []


def tr(color, pts, w=4.0):
    TRACES.append((color, w, pts))


BORNAS = [(5, "TIRA 1", "GPIO 25"), (11, "TIRA 2", "GPIO 26"), (17, "TIRA 3", "GPIO 27"),
          (23, "TIRA 4", "GPIO 14")]

# +12 V
tr(C12, [(2, 4), (23, 4)], 7)
for x0, *_ in BORNAS:
    tr(C12, [(x0, 1), (x0, 4)], 7)
tr(C12, [(2, 4), (2, 6)], 7)          # J1 +
tr(C12, [(6, 4), (6, 6)], 5)          # U1 IN+
tr(C12, [(13, 4), (13, 5)], 5)        # C1a +
tr(C12, [(10, 4), (10, 5)], 5)        # C1b +
# GND
tr(CG, [(9, 0), (29, 0)], 7)
for x0, *_ in BORNAS:
    tr(CG, [(x0 + 4, 0), (x0 + 4, 1)], 7)
tr(CG, [(29, 0), (29, 23)], 7)
tr(CG, [(2, 23), (29, 23)], 7)
tr(CG, [(2, 8), (2, 23)], 7)
tr(CG, [(2, 8), (4, 8)], 5)           # U1 IN-
tr(CG, [(2, 13), (3, 13)], 5)         # U1 OUT-
tr(CG, [(13, 7), (29, 7)], 5)         # barrera de masa + C1-
tr(CG, [(15, 7), (15, 14)], 4)        # GND (10) y A8..A5 (9..6) del 74HCT245
tr(CG, [(12, 18), (13, 18), (13, 10), (14, 10), (15, 10)], 3)   # OE (19) a GND, bajo el zócalo
tr(CG, [(17, 21), (29, 21)], 4)       # GND del ESP32 (los dos pines GND)
tr(CG, [(10, 22), (10, 23)], 4)       # C3a-
tr(CG, [(7, 22), (10, 22)], 4)        # C3b-
tr(CG, [(10, 7), (13, 7)], 4)         # C1b-
tr(CG, [(15, 22), (15, 23)], 4)       # C4-
# +5 V
tr(C5, [(4, 11), (4, 20), (16, 20)], 5)
tr(C5, [(16, 20), (16, 22), (17, 22)], 5)   # VIN del ESP32
tr(C5, [(12, 19), (12, 20)], 4)             # VCC (20)
tr(C5, [(12, 19), (15, 19)], 3)             # DIR (1) a 5 V, bajo el zócalo
# Señales
for y in (15, 16, 17, 18):
    tr(CA, [(15, y), (17, y)], 3)           # GPIO -> A
for y in (14, 15, 16, 17):
    tr(CB, [(11, y), (12, y)], 3)           # B -> R
    tr(CB, [(6, y), (7, y)], 3)             # R -> puente
for x0, *_ in BORNAS:
    tr(CB, [(x0 + 2, 1), (x0 + 2, 3)], 3)   # DATA de la borna -> agujero del puente

# Puentes de cable aislado por arriba: (nombre, desde, hasta)
JUMPERS = [("W1", (6, 14), (7, 3)), ("W2", (6, 15), (13, 3)), ("W3", (6, 16), (19, 3)),
           ("W4", (6, 17), (25, 3))]

ESP_L = ["EN", "VP", "VN", "D34", "D35", "D32", "D33", "D25", "D26", "D27", "D14", "D12", "D13",
         "GND", "VIN"]
ESP_R = ["D23", "D22", "TX0", "RX0", "D21", "D19", "D18", "D5", "TX2", "RX2", "D4", "D2", "D15",
         "GND", "3V3"]
ESP_XL, ESP_XR, ESP_Y0 = 17, 27, 8

# 74HCT245 girado 180° (muesca abajo): columna izquierda x=12, derecha x=15, filas 10..19
U2_L = ["11 B8", "12 B7", "13 B6", "14 B5", "15 B4", "16 B3", "17 B2", "18 B1", "19 OE", "20 VCC"]
U2_R = ["10 GND", "9 A8", "8 A7", "7 A6", "6 A5", "5 A4", "4 A3", "3 A2", "2 A1", "1 DIR"]

USED = set()
for _, _, pts in TRACES:
    for a, b in zip(pts, pts[1:]):
        (x1, y1), (x2, y2) = a, b
        if x1 == x2:
            for yy in range(min(y1, y2), max(y1, y2) + 1):
                USED.add((x1, yy))
        else:
            for xx in range(min(x1, x2), max(x1, x2) + 1):
                USED.add((xx, y1))


# --------------------------------------------------------------------------- dibujo de la placa
def board_view(ox: float, oy: float, mirror: bool) -> str:
    """Vista de la placa con origen (ox, oy). mirror=True: vista por debajo (espejada)."""

    def X(x):
        return ox + ((COLS - 1 - x) if mirror else x) * P

    def Y(y):
        return oy + y * P

    s = []
    w, h = (COLS - 1) * P, (ROWS - 1) * P
    s.append(f'<rect x="{X(0 if not mirror else COLS-1) - P*0.7}" y="{Y(0) - P*0.7}" width="{w + P*1.4}" '
             f'height="{h + P*1.4}" rx="8" fill="{"#efe3c8" if not mirror else "#e9d8b4"}" stroke="#8d7a55" stroke-width="2"/>')
    # rótulos de filas y columnas
    for x in range(COLS):
        if x % 1 == 0:
            s.append(f'<text x="{X(x)}" y="{Y(0) - P*0.95}" text-anchor="middle" font-size="9" fill="#7a6a48">{x+1}</text>')
            s.append(f'<text x="{X(x)}" y="{Y(ROWS-1) + P*1.3}" text-anchor="middle" font-size="9" fill="#7a6a48">{x+1}</text>')
    for y in range(ROWS):
        s.append(f'<text x="{min(X(0), X(COLS-1)) - P*1.05}" y="{Y(y) + 3}" text-anchor="middle" font-size="9" fill="#7a6a48">{chr(65+y)}</text>')
        s.append(f'<text x="{max(X(0), X(COLS-1)) + P*1.05}" y="{Y(y) + 3}" text-anchor="middle" font-size="9" fill="#7a6a48">{chr(65+y)}</text>')
    # zona de 12 V (fondo)
    zx1, zx2 = sorted([X(0) - P*0.55, X(24) + P*0.5])
    s.append(f'<rect x="{zx1}" y="{Y(0) - P*0.55}" width="{zx2 - zx1}" height="{P*5.0}" fill="{C12}" opacity="0.07"/>')
    zx1, zx2 = sorted([X(0) - P*0.55, X(7) + P*0.5])
    s.append(f'<rect x="{zx1}" y="{Y(4.45)}" width="{zx2 - zx1}" height="{P*2.1}" fill="{C12}" opacity="0.07"/>')
    lx = X(25.2) if not mirror else X(25.2)
    s.append(f'<text x="{X(24) + (-P*0.4 if mirror else P*0.4)}" y="{Y(4) + 4}" text-anchor="{"end" if mirror else "start"}" font-size="10" fill="{C12}" font-weight="bold">zona 12 V</text>')

    # pistas
    op = 0.28 if not mirror else 1.0
    for color, wdt, pts in TRACES:
        d = " ".join(f"{X(a)},{Y(b)}" for a, b in pts)
        s.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{wdt}" '
                 f'stroke-linecap="round" stroke-linejoin="round" opacity="{op}"/>')
    # agujeros
    for x in range(COLS):
        for y in range(ROWS):
            used = (x, y) in USED
            if mirror:
                s.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="5.2" fill="{"#c9a24a" if not used else "#b8b8b8"}" opacity="{0.9 if not used else 1}"/>')
            s.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="2.1" fill="#5c4a2a"/>')

    if not mirror:
        s.append(components_top(X, Y))
    else:
        s.append(components_ghost(X, Y))
    return "\n".join(s)


def text(x, y, t, size=11, anchor="middle", color="#000", bold=False, extra=""):
    b = ' font-weight="bold"' if bold else ""
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" fill="{color}"{b} {extra}>{t}</text>'


def components_top(X, Y) -> str:
    s = []
    # Bornas de las tiras
    for x0, name, gpio in BORNAS:
        s.append(f'<rect x="{X(x0) - P*0.85}" y="{Y(0) - P*1.15}" width="{P*5.7}" height="{P*2.45}" rx="3" fill="#2f9e44" opacity="0.85" stroke="#1b5e20"/>')
        for i, lab in enumerate(["+12", "DAT", "GND"]):
            s.append(f'<circle cx="{X(x0 + 2*i)}" cy="{Y(1)}" r="5" fill="#ced4da" stroke="#333"/>')
            s.append(text(X(x0 + 2*i), Y(0) - P*0.25, lab, 9, color="#fff", bold=True))
        s.append(text(X(x0 + 2), Y(0) - P*1.45, f"{name} ({gpio})", 11, bold=True))
    # J1
    s.append(f'<rect x="{X(0) - P*0.9}" y="{Y(5) - P*0.4}" width="{P*3.2}" height="{P*3.8}" rx="3" fill="#1971c2" opacity="0.85" stroke="#0b3d91"/>')
    s.append(f'<circle cx="{X(2)}" cy="{Y(6)}" r="5" fill="#ced4da" stroke="#333"/>')
    s.append(f'<circle cx="{X(2)}" cy="{Y(8)}" r="5" fill="#ced4da" stroke="#333"/>')
    s.append(text(X(0.4), Y(6) + 4, "+12", 9, color="#fff", bold=True))
    s.append(text(X(0.4), Y(8) + 4, "GND", 9, color="#fff", bold=True))
    s.append(text(X(-0.9), Y(7) + 4, "J1", 12, anchor="end", bold=True))
    s.append(text(X(-0.9), Y(7) + 18, "12 V IN", 9, anchor="end"))
    # C1
    for cx, lab in ((13, "C1a"), (10, "C1b")):
        s.append(f'<circle cx="{X(cx)}" cy="{Y(6)}" r="{P*1.3}" fill="#4c6ef5" opacity="0.35" stroke="#364fc7" stroke-width="2"/>')
        s.append(text(X(cx) + P*0.55, Y(5) + 4, "+", 12, bold=True, color="#c92a2a"))
        s.append(text(X(cx), Y(6) + 4, lab, 10, bold=True))
    s.append(text(X(11.5), Y(7.9), "C1a+C1b: 100µF ≥16V", 9, bold=True))
    # U1 regulador (módulo)
    s.append(f'<rect x="{X(7.4)}" y="{Y(8.4)}" width="{P*3.8}" height="{P*4.2}" rx="4" fill="#fff" opacity="0.8" stroke="#495057" stroke-dasharray="5 3" stroke-width="2"/>')
    s.append(text(X(9.3), Y(9.8), "U1", 12, bold=True))
    s.append(text(X(9.3), Y(10.6), "regulador", 9))
    s.append(text(X(9.3), Y(11.3), "12→5 V ≥1 A", 9))
    pads = [((6, 6), "IN+", C12), ((4, 8), "IN−", CG), ((4, 11), "OUT+", C5), ((3, 13), "OUT−", CG)]
    module_pts = [(7.4, 9.0), (7.4, 9.6), (7.4, 11.2), (7.4, 12.0)]
    for ((px, py), lab, col), (mx, my) in zip(pads, module_pts):
        s.append(f'<path d="M{X(px)},{Y(py)} C{X(px)+P},{Y(py)} {X(mx)-P},{Y(my)} {X(mx)},{Y(my)}" fill="none" stroke="{col}" stroke-width="3"/>')
        s.append(f'<rect x="{X(px)-6}" y="{Y(py)-6}" width="12" height="12" fill="none" stroke="{col}" stroke-width="2"/>')
        s.append(text(X(px) - 9, Y(py) - 7, lab, 8, anchor="end", color=col, bold=True))
    # Zócalo DIP-20 del 74HCT245
    s.append(f'<rect x="{X(12) - P*0.55}" y="{Y(10) - P*0.6}" width="{P*4.1}" height="{P*10.2}" rx="3" fill="#343a40" opacity="0.88"/>')
    s.append(f'<path d="M{X(13.5) - 7},{Y(19) + P*0.6} a7,7 0 0 1 14,0" fill="#efe3c8"/>')
    s.append(f'<circle cx="{X(15) - 0}" cy="{Y(19)}" r="6" fill="none" stroke="#ffd43b" stroke-width="2"/>')
    for i, lab in enumerate(U2_L):
        s.append(f'<rect x="{X(12) - 4}" y="{Y(10+i) - 4}" width="8" height="8" fill="#adb5bd"/>')
    for i, lab in enumerate(U2_R):
        s.append(f'<rect x="{X(15) - 4}" y="{Y(10+i) - 4}" width="8" height="8" fill="#adb5bd"/>')
    s.append(text(X(13.5), Y(12.6), "U2", 12, color="#fff", bold=True))
    s.append(text(X(13.5), Y(13.4), "74HCT", 8, color="#fff"))
    s.append(text(X(13.5), Y(14.1), "245", 8, color="#fff"))
    s.append(text(X(13.5), Y(17.9), "muesca", 8, color="#ffd43b"))
    s.append(text(X(13.5), Y(18.5), "abajo", 8, color="#ffd43b"))
    s.append(text(X(15.45), Y(19) + 16, "pin 1", 8, color="#e67700", bold=True))
    # Resistencias
    for i, y in enumerate((14, 15, 16, 17)):
        s.append(f'<line x1="{X(7)}" y1="{Y(y)}" x2="{X(11)}" y2="{Y(y)}" stroke="#868e96" stroke-width="2"/>')
        s.append(f'<rect x="{X(7.8)}" y="{Y(y) - 7}" width="{P*2.4}" height="14" rx="6" fill="#e9c46a" stroke="#8d6e1f"/>')
        for k, c in enumerate(["#ff8c00", "#ff8c00", "#8b4513"]):   # 330 = naranja naranja marrón
            s.append(f'<rect x="{X(8.2) + k*8}" y="{Y(y) - 7}" width="4" height="14" fill="{c}"/>')
        s.append(text(X(9.9), Y(y) + 4, f"R{i+1}", 9, bold=True))
    s.append(text(X(9), Y(13.35), "R1–R4: 330 Ω", 9, bold=True))
    # C3, C4
    for cx, lab in ((10, "C3a"), (7, "C3b")):
        s.append(f'<circle cx="{X(cx)}" cy="{Y(21)}" r="{P*1.3}" fill="#4c6ef5" opacity="0.35" stroke="#364fc7" stroke-width="2"/>')
        s.append(text(X(cx) + P*0.55, Y(20) + 4, "+", 12, bold=True, color="#c92a2a"))
        s.append(text(X(cx), Y(21) + 4, lab, 10, bold=True))
    s.append(text(X(8.5), Y(23) + 2, "C3a+C3b: 100µF ≥10V", 9, bold=True))
    s.append(f'<rect x="{X(15) - 6}" y="{Y(20) + 4}" width="12" height="{P*2 - 8}" rx="5" fill="#fab005" stroke="#a36200"/>')
    s.append(text(X(14.6), Y(21) + 3, "C4", 9, anchor="end", bold=True))
    s.append(text(X(14.6), Y(21) + 13, "100nF", 8, anchor="end"))
    # ESP32
    s.append(f'<rect x="{X(16.3)}" y="{Y(4.6)}" width="{P*11.4}" height="{P*20.2}" rx="6" fill="#1864ab" opacity="0.10" stroke="#1864ab" stroke-dasharray="7 4" stroke-width="2"/>')
    s.append(f'<rect x="{X(19)}" y="{Y(4.8)}" width="{P*6}" height="{P*2.2}" fill="none" stroke="#1864ab" stroke-dasharray="3 3"/>')
    s.append(text(X(22), Y(6.2), "antena", 9, color="#1864ab"))
    s.append(f'<rect x="{X(20.5)}" y="{Y(23.3)}" width="{P*3}" height="{P*1.5}" rx="3" fill="#adb5bd" stroke="#495057"/>')
    s.append(text(X(22), Y(24.35), "USB", 9, bold=True))
    for xh, labels, anchor, dx in ((ESP_XL, ESP_L, "start", 9), (ESP_XR, ESP_R, "end", -9)):
        s.append(f'<rect x="{X(xh) - 6}" y="{Y(ESP_Y0) - 7}" width="12" height="{P*14 + 14}" rx="2" fill="#212529"/>')
        for i, lab in enumerate(labels):
            col = "#000"
            if lab in ("D25", "D26", "D27", "D14"):
                col = CA
            elif lab == "GND":
                col = CG
            elif lab == "VIN":
                col = C5
            s.append(f'<circle cx="{X(xh)}" cy="{Y(ESP_Y0 + i)}" r="3" fill="#f1f3f5"/>')
            s.append(text(X(xh) + dx, Y(ESP_Y0 + i) + 3.5, lab, 8.5, anchor=anchor, color=col,
                          bold=col != "#000"))
    s.append(text(X(22), Y(12.5), "ESP32 DevKit", 13, bold=True, color="#1864ab"))
    s.append(text(X(22), Y(13.3), "30 pines", 10, color="#1864ab"))
    s.append(text(X(22), Y(14.1), "(en zócalos hembra", 9, color="#1864ab"))
    s.append(text(X(22), Y(14.7), "2 × 1×15)", 9, color="#1864ab"))
    # Puentes de cable
    for name, (x1, y1), (x2, y2) in JUMPERS:
        k = int(name[1])
        mid_x = 5.5 + 0.0 * k
        pts = [(x1, y1), (x1 - 0.6 - 0.25*k, y1 - 0.4), (x1 - 0.6 - 0.25*k, 9.2 - 0.0),
               (x2 - 0.5, 3.6), (x2, y2)]
        d = f"M{X(pts[0][0])},{Y(pts[0][1])} " + " ".join(f"L{X(a)},{Y(b)}" for a, b in pts[1:])
        s.append(f'<path d="{d}" fill="none" stroke="{CJ}" stroke-width="3.2" stroke-linejoin="round" opacity="0.9"/>')
        s.append(f'<circle cx="{X(x1)}" cy="{Y(y1)}" r="4" fill="{CJ}"/>')
        s.append(f'<circle cx="{X(x2)}" cy="{Y(y2)}" r="4" fill="{CJ}"/>')
        s.append(text(X(x2) + 9, Y(y2) + 4, name, 9, anchor="start", color=CJ, bold=True))
    return "\n".join(s)


def components_ghost(X, Y) -> str:
    """En la vista por debajo: contornos de referencia y rótulos de los pines."""
    s = []
    g = 'fill="none" stroke="#868e96" stroke-dasharray="4 3" stroke-width="1.5"'
    for x0, name, gpio in BORNAS:
        a, b = sorted([X(x0) , X(x0 + 4)])
        s.append(f'<rect x="{a - P*0.85}" y="{Y(0) - P*0.6}" width="{b - a + P*1.7}" height="{P*2.1}" {g}/>')
        s.append(text((a + b) / 2, Y(0) - P*0.95, name, 9, color="#495057", bold=True))
        for i, lab in enumerate(["+12", "DAT", "GND"]):
            col = [C12, CB, CG][i]
            s.append(text(X(x0 + 2*i), Y(2) + 9, lab, 7.5, color=col, bold=True))
    s.append(text(X(2) - 14, Y(6) + 4, "J1+", 8, anchor="start", color=C12, bold=True))
    s.append(text(X(2) - 14, Y(8) + 13, "J1−", 8, anchor="start", color=CG, bold=True))
    for (px, py), lab, col in [((6, 6), "U1 IN+", C12), ((4, 8), "U1 IN−", CG),
                               ((4, 11), "U1 OUT+", C5), ((3, 13), "U1 OUT−", CG)]:
        s.append(f'<rect x="{X(px)-7}" y="{Y(py)-7}" width="14" height="14" fill="none" stroke="{col}" stroke-width="2"/>')
        s.append(text(X(px) - 10, Y(py) + 4, lab, 8, anchor="start", color=col, bold=True))
    for cx, lab in ((13, "C1a"), (10, "C1b")):
        s.append(text(X(cx), Y(5) + 15, lab + "+", 7.5, color=C12, bold=True))
        s.append(text(X(cx), Y(7) + 13, lab + "−", 7.5, color=CG, bold=True))
    for cx, lab in ((10, "C3a"), (7, "C3b")):
        s.append(text(X(cx), Y(20) - 6, lab + "+", 7.5, color=C5, bold=True))
    s.append(text(X(15) + 6, Y(22) + 13, "C4", 8, anchor="middle", color="#495057", bold=True))
    a, b = sorted([X(12), X(15)])
    s.append(f'<rect x="{a - P*0.55}" y="{Y(10) - P*0.6}" width="{b - a + P*1.1}" height="{P*10.2}" {g}/>')
    for i, lab in enumerate(U2_L):
        s.append(text(X(12) - 8, Y(10 + i) + 3, lab, 7.5, anchor="start", color="#343a40"))
    for i, lab in enumerate(U2_R):
        s.append(text(X(15) + 8, Y(10 + i) + 3, lab, 7.5, anchor="end", color="#343a40"))
    s.append(text((a + b) / 2, Y(9) - 2, "U2 (por debajo)", 8, color="#495057", bold=True))
    for y, k in zip((14, 15, 16, 17), range(1, 5)):
        a, b = sorted([X(7), X(11)])
        s.append(f'<line x1="{a}" y1="{Y(y)}" x2="{b}" y2="{Y(y)}" stroke="#868e96" stroke-dasharray="3 3"/>')
        s.append(text(X(9), Y(y) - 3, f"R{k}", 7.5, color="#495057"))
        s.append(text(X(6) + 8, Y(y) + 3, f"W{k}", 7.5, anchor="end", color=CJ, bold=True))
    for name, (x1, y1), (x2, y2) in JUMPERS:
        s.append(text(X(x2) - 7, Y(y2) + 4, name, 7.5, anchor="end", color=CJ, bold=True))
    for xh, labels, anchor, dx in ((ESP_XL, ESP_L, "end", -8), (ESP_XR, ESP_R, "start", 8)):
        for i, lab in enumerate(labels):
            col = "#495057"
            if lab in ("D25", "D26", "D27", "D14"):
                col = CA
            elif lab in ("GND", "VIN"):
                col = CG if lab == "GND" else C5
            s.append(text(X(xh) + dx, Y(ESP_Y0 + i) + 3, lab, 7.5, anchor=anchor, color=col,
                          bold=col != "#495057"))
    a, b = sorted([X(16.3), X(27.7)])
    s.append(f'<rect x="{a}" y="{Y(4.6)}" width="{b - a}" height="{P*20.2}" {g}/>')
    s.append(text((a + b) / 2, Y(5.6), "ESP32 (por arriba)", 9, color="#495057", bold=True))
    return "\n".join(s)


def legend(x, y) -> str:
    items = [(C12, 7, "+12 V (cable desnudo 0,8–1 mm o hilo de 0,75 mm² por debajo)"),
             (CG, 7, "GND / masa común (igual de gruesa)"),
             (C5, 5, "+5 V del regulador"),
             (CA, 3, "GPIO del ESP32 → entrada A del 74HCT245"),
             (CB, 3, "salida B → 330 Ω → DATA de la tira"),
             (CJ, 3.2, "W1–W4: puentes de cable AISLADO por arriba (pasan por encima de la pista de 12 V)")]
    s = []
    for i, (c, w, t) in enumerate(items):
        yy = y + i * 20
        s.append(f'<line x1="{x}" y1="{yy}" x2="{x+40}" y2="{yy}" stroke="{c}" stroke-width="{w}" stroke-linecap="round"/>')
        s.append(text(x + 50, yy + 4, t, 12, anchor="start"))
    return "\n".join(s)


def board_svg() -> str:
    W, H = 1640, 930
    oyb = 150
    left = 70
    right = left + COLS * P + 110
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" {FONT} font-size="12">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
         text(20, 32, "Placa de puntos (7 × 9 cm, 30 × 24 agujeros) para el ESP32 de las luces", 21, anchor="start", bold=True),
         text(20, 54, "Agujero = fila (A–X) + columna (1–30), p. ej. «P18». Pon la placa con las bornas de las tiras arriba.", 13, anchor="start", color="#495057"),
         text(left + (COLS - 1) * P / 2, oyb - 72, "VISTA POR ARRIBA (lado de componentes)", 15, bold=True),
         text(right + (COLS - 1) * P / 2, oyb - 72, "VISTA POR DEBAJO (lado de soldadura, ESPEJADA)", 15, bold=True, color="#c92a2a"),
         board_view(left, oyb, False),
         board_view(right, oyb, True),
         legend(40, oyb + ROWS * P + 70),
         text(840, oyb + ROWS * P + 74, "En la vista por arriba las pistas se ven en transparencia (están por debajo).", 12, anchor="start", color="#495057"),
         text(840, oyb + ROWS * P + 94, "Bajo el zócalo de U2 pasan dos pistas finas (OE→GND en la col. 14 y DIR→5 V en la fila T).", 12, anchor="start", color="#495057"),
         text(840, oyb + ROWS * P + 114, "Agujeros grises (vista por debajo) = con soldadura/pista. Dorados = libres.", 12, anchor="start", color="#495057"),
         text(840, oyb + ROWS * P + 134, "Fusible F1 de 5 A: en el cable de 12 V, ANTES de J1 (portafusibles aéreo).", 12, anchor="start", color="#c92a2a", extra='font-weight="bold"'),
         text(840, oyb + ROWS * P + 154, "No pongas el ESP32 ni U2 hasta hacer las medidas de docs/placa_luces.md.", 12, anchor="start", color="#c92a2a", extra='font-weight="bold"'),
         '</svg>']
    return "\n".join(s)


# --------------------------------------------------------------------------- esquema eléctrico
def schematic_svg() -> str:
    W, H = 1500, 1130
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" {FONT} font-size="13">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
         text(20, 32, "Esquema eléctrico: luces con ESP32 + 74HCT245 + tiras WS2811 de 12 V", 21, anchor="start", bold=True),
         text(20, 54, "Masa común: todo lo negro va unido. Los 12 V solo tocan: fusible, J1, C1, entrada del regulador y el +12 V de las tiras.", 13, anchor="start", color="#495057")]

    def box(x, y, w, h, fill, title, sub=None, stroke="#495057"):
        out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="2"/>',
               text(x + w / 2, y + 22, title, 15, bold=True)]
        if sub:
            for i, line in enumerate(sub):
                out.append(text(x + w / 2, y + 42 + 16 * i, line, 11.5, color="#495057"))
        return "\n".join(out)

    def wire(pts, color, w=3.5, dash=None):
        d = " ".join(f"{a},{b}" for a, b in pts)
        da = f' stroke-dasharray="{dash}"' if dash else ""
        return f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linejoin="round"{da}/>'

    def dot(x, y, c="#000"):
        return f'<circle cx="{x}" cy="{y}" r="4.5" fill="{c}"/>'

    GY = 880   # línea de masa
    R12 = 110  # línea de 12 V
    # Fuente
    s.append(box(30, 90, 150, 100, "#fff3bf", "Fuente", ["12 V · 150 W", "(medida 11,8 V)"]))
    s.append(wire([(180, R12), (215, R12)], C12, 5))
    # Fusible
    s.append(f'<rect x="215" y="{R12-12}" width="60" height="24" rx="12" fill="#fff" stroke="{C12}" stroke-width="3"/>')
    s.append(text(245, R12 + 5, "F1 5 A", 11, bold=True))
    s.append(text(245, R12 - 20, "fusible lento, en el cable", 10, color="#495057"))
    s.append(wire([(275, R12), (330, R12)], C12, 5))
    # J1
    s.append(f'<rect x="330" y="{R12-18}" width="40" height="90" rx="4" fill="#d0ebff" stroke="#1971c2" stroke-width="2"/>')
    s.append(text(350, R12 + 86, "J1", 12, bold=True))
    s.append(text(350, R12 + 100, "borna 2 p.", 10, color="#495057"))
    # GND de la fuente a J1
    s.append(wire([(60, 190), (60, GY)], CG, 5))
    s.append(wire([(330, R12 + 50), (310, R12 + 50), (310, GY)], CG, 5))
    # Bus 12 V
    s.append(wire([(370, R12), (1470, R12)], C12, 6))
    s.append(text(700, R12 - 10, "+12 V", 14, bold=True, color=C12))
    # C1
    s.append(dot(450, R12, C12))
    s.append(wire([(450, R12), (450, 160)], C12, 3))
    s.append(f'<line x1="430" y1="160" x2="470" y2="160" stroke="#000" stroke-width="3"/>')
    s.append(f'<path d="M430,174 Q450,164 470,174" fill="none" stroke="#000" stroke-width="3"/>')
    s.append(text(476, 158, "+", 13, anchor="start", bold=True, color=C12))
    s.append(text(482, 172, "C1a + C1b: 2 × 100 µF / ≥16 V", 12, anchor="start", bold=True))
    s.append(text(482, 188, "en paralelo, junto a las bornas de las tiras", 10.5, anchor="start", color="#495057"))
    s.append(wire([(450, 170), (450, GY)], CG, 3))
    # Regulador
    s.append(dot(560, R12, C12))
    s.append(wire([(560, R12), (560, 250)], C12, 3.5))
    s.append(box(500, 250, 170, 110, "#e7f5ff", "U1 regulador", ["DC-DC 12 V → 5 V", "≥ 1 A (mejor 2–3 A)", "ajústalo a 5,0–5,1 V"]))
    s.append(text(548, 245, "IN+", 10, anchor="end", color=C12, bold=True))
    s.append(wire([(530, 360), (530, GY)], CG, 3.5))
    s.append(text(524, 376, "IN− / OUT−", 10, anchor="end", color=CG, bold=True))
    s.append(wire([(670, 305), (760, 305)], C5, 4))
    s.append(text(676, 298, "OUT+ 5 V", 10, anchor="start", color=C5, bold=True))
    # Bus 5 V
    s.append(wire([(760, 305), (760, 600)], C5, 4))
    s.append(dot(760, 420, C5))
    # C3, C4
    for cx, lab, sub, pol in ((640, "C3 470–1000 µF / ≥10 V", "pegado a VIN del ESP32", True), (700, "C4 100 nF", "", False)):
        pass
    s.append(wire([(760, 420), (620, 420), (620, 455)], C5, 3))
    s.append(f'<line x1="600" y1="455" x2="640" y2="455" stroke="#000" stroke-width="3"/>')
    s.append(f'<path d="M600,469 Q620,459 640,469" fill="none" stroke="#000" stroke-width="3"/>')
    s.append(text(596, 452, "+", 13, anchor="end", bold=True, color=C12))
    s.append(wire([(620, 466), (620, GY)], CG, 3))
    s.append(text(612, 495, "C3a + C3b", 12, anchor="end", bold=True))
    s.append(text(612, 510, "2 × 100 µF", 10.5, anchor="end"))
    s.append(text(612, 524, "≥10 V", 10.5, anchor="end"))
    s.append(wire([(690, 420), (690, 455)], C5, 3))
    s.append(f'<line x1="672" y1="455" x2="708" y2="455" stroke="#000" stroke-width="3"/>')
    s.append(f'<line x1="672" y1="465" x2="708" y2="465" stroke="#000" stroke-width="3"/>')
    s.append(wire([(690, 465), (690, GY)], CG, 3))
    s.append(text(714, 495, "C4 100 nF", 11, anchor="start", bold=True))
    # ESP32
    EX, EY = 820, 250
    s.append(box(EX, EY, 210, 330, "#e7f5ff", "ESP32 DevKit", ["(30 pines, en zócalo)"], stroke="#1864ab"))
    s.append(wire([(760, 540), (EX, 540)], C5, 4))
    s.append(text(EX + 8, 544, "VIN (5V)", 12, anchor="start", color=C5, bold=True))
    s.append(wire([(EX + 105, EY + 330), (EX + 105, GY)], CG, 4))
    s.append(text(EX + 112, EY + 320, "GND", 12, anchor="start", color=CG, bold=True))
    s.append(text(EX + 105, EY + 240, "3V3: no se usa (solo para medir)", 10, color="#495057"))
    gp = [("GPIO 25", 310), ("GPIO 26", 345), ("GPIO 27", 380), ("GPIO 14", 415)]
    for g, yy in gp:
        s.append(text(EX + 202, yy + 4, g, 12, anchor="end", color=CA, bold=True))
    # 74HCT245
    UX, UY = 1110, 270
    s.append(f'<rect x="{UX}" y="{UY}" width="150" height="330" rx="6" fill="#f1f3f5" stroke="#343a40" stroke-width="2"/>')
    s.append(text(UX + 75, UY + 24, "U2 74HCT245", 14, bold=True))
    s.append(text(UX + 75, UY - 8, "(zócalo DIP-20, VCC 5 V)", 10, color="#495057"))
    ains = [("2 A1", "18 B1"), ("3 A2", "17 B2"), ("4 A3", "16 B3"), ("5 A4", "15 B4")]
    order = [("5 A4", "15 B4"), ("4 A3", "16 B3"), ("3 A2", "17 B2"), ("2 A1", "18 B1")]
    TY = [310, 345, 380, 415]
    for (g, yy), (a, b), k in zip(gp, order, range(4)):
        s.append(wire([(EX + 210, yy), (UX, yy)], CA, 3))
        s.append(text(UX + 6, yy + 4, a, 11, anchor="start"))
        s.append(text(UX + 144, yy + 4, b, 11, anchor="end"))
    s.append(text(UX + 6, 456, "6–9 A5…A8", 11, anchor="start"))
    s.append(wire([(UX, 452), (UX - 30, 452), (UX - 30, GY)], CG, 3))
    s.append(text(UX - 34, 470, "a GND", 10, anchor="end", color=CG))
    s.append(text(UX + 6, 500, "10 GND", 11, anchor="start"))
    s.append(wire([(UX, 496), (UX - 30, 496)], CG, 3))
    s.append(text(UX + 144, 456, "1 DIR", 11, anchor="end"))
    s.append(text(UX + 144, 500, "20 VCC", 11, anchor="end"))
    s.append(text(UX + 144, 544, "19 OE", 11, anchor="end"))
    s.append(f'<line x1="{UX + 116}" y1="532" x2="{UX + 144}" y2="532" stroke="#000" stroke-width="1.2"/>')
    s.append(wire([(UX + 150, 452), (UX + 175, 452), (UX + 175, 640), (760, 640), (760, 600)], C5, 3))
    s.append(wire([(UX + 150, 496), (UX + 175, 496)], C5, 3))
    s.append(dot(UX + 175, 496, C5))
    s.append(text(UX + 182, 470, "DIR y VCC a 5 V", 10, anchor="start", color=C5))
    s.append(wire([(UX + 150, 540), (UX + 165, 540), (UX + 165, 600), (UX + 75, 600), (UX + 75, GY)], CG, 3))
    s.append(text(UX + 170, 586, "OE a GND", 10, anchor="start", color=CG))
    s.append(f'<path d="M{UX+130},{UY+330} a10,10 0 0 1 20,0" fill="#fff" stroke="#343a40"/>')
    # Tiras
    for k, yy in enumerate(TY):
        s.append(wire([(UX + 150, yy), (1310, yy)], CB, 3))
        s.append(f'<rect x="1310" y="{yy-8}" width="44" height="16" fill="#e9c46a" stroke="#8d6e1f"/>')
        s.append(text(1332, yy + 4, f"R{k+1}", 10, bold=True))
        s.append(wire([(1354, yy), (1372, yy)], CB, 3))
    s.append(text(1332, 290, "330 Ω", 11, bold=True))
    # bornas y tiras (columna derecha)
    TX = 1372
    for k, yy in enumerate(TY):
        pass
    # Dibujo de las tiras: abajo a la derecha
    SX, SY = 1000, 935
    s.append(text(SX, SY - 18, "Bornas J2–J5 (+12 V · DATA · GND) → tiras (entrada DIN)", 12, anchor="start", bold=True))
    for k in range(4):
        y0 = SY + k * 42
        s.append(f'<rect x="{SX}" y="{y0}" width="64" height="30" rx="3" fill="#2f9e44" stroke="#1b5e20"/>')
        s.append(text(SX + 32, y0 + 19, f"J{k+2}", 12, color="#fff", bold=True))
        s.append(text(SX + 72, y0 + 12, "+12", 9, anchor="start", color=C12, bold=True))
        s.append(text(SX + 72, y0 + 22, "DAT", 9, anchor="start", color=CB, bold=True))
        s.append(text(SX + 72, y0 + 32, "GND", 9, anchor="start", color=CG, bold=True))
        s.append(f'<rect x="{SX + 110}" y="{y0 + 4}" width="300" height="22" rx="3" fill="#212529"/>')
        for p in range(14):
            s.append(f'<circle cx="{SX + 122 + p * 20.5}" cy="{y0 + 15}" r="5" fill="#ffd43b"/>')
        s.append(text(SX + 260, y0 + 40, f"Tira {k+1} (GPIO {[25, 26, 27, 14][k]}) · 70 cm · ~14 píxeles · BRG", 9.5, color="#495057"))
    # conexiones conceptuales
    for yy in TY:
        s.append(wire([(1372, yy), (1440, yy)], CB, 3, "6 4"))
    s.append(wire([(1440, 310), (1440, 905)], CB, 3, "6 4"))
    s.append(text(1446, 480, "DATA → J2…J5", 11, anchor="start", color=CB, extra='transform="rotate(90 1446 480)"'))
    s.append(wire([(1470, R12), (1470, 905)], C12, 4, "6 4"))
    s.append(text(1464, 200, "+12 V → J2…J5", 11, anchor="end", color=C12))
    # Línea de GND
    s.append(wire([(40, GY), (1400, GY)], CG, 6))
    s.append(wire([(1400, GY), (1400, 905)], CG, 4, "6 4"))
    s.append(text(1394, 900, "GND → J2…J5", 11, anchor="end", color=CG))
    s.append(text(240, GY + 26, "GND común (fuente, J1, C1, regulador, C3, C4, ESP32, U2 y las 4 tiras)", 14, anchor="start", bold=True))
    # Notas
    notes = ["• 74HCT245 (o 74AHCT245): con «T» acepta los 3,3 V del ESP32 como «1». Un 74HC245 SIN «T» no sirve.",
             "• R1–R4 (330 Ω) lo más cerca posible de U2. Cables de datos cortos (≤ 1–2 m) hasta la tira.",
             "• Nunca 12 V en el ESP32, en U2 ni en las líneas de datos. Nada de 12 V cerca de los pines del ESP32.",
             "• Regulador ajustable: pon 5,0–5,1 V ANTES de conectar su salida a la placa."]
    for i, n in enumerate(notes):
        s.append(text(30, 950 + i * 24, n, 12.5, anchor="start"))
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    (OUT / "placa_luces.svg").write_text(board_svg(), encoding="utf-8")
    (OUT / "esquema_luces.svg").write_text(schematic_svg(), encoding="utf-8")
    print("ok:", OUT / "placa_luces.svg", OUT / "esquema_luces.svg")
