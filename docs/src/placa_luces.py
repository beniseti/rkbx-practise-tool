"""Genera docs/esquema_luces.svg y docs/placa_luces.svg (placa de puntos de 5 x 7 cm para el ESP32 de luces).

Uso:  python docs/src/placa_luces.py
(Los PNG se sacan de los SVG con el Chromium/Playwright del entorno.)

Diseño (decisiones del usuario): ESP32 DevKit de 38 pines, placa de 5 x 7 cm como máximo y los +12 V y
GND de las tiras juntos al máximo. Por eso los 12 V NO pasan por la placa: las tiras se alimentan desde
dos conectores de empalme (Wago o regleta), +12 V y GND, junto al regulador. La placa solo lleva 5 V.

Rejilla: 18 columnas x 24 filas (paso 2,54 mm). Coordenadas (x, y): x = columna 0..17 (rótulo 1..18),
y = fila 0..23 (rótulo A..X). Vista por arriba, con el USB del ESP32 hacia abajo.
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parents[1]

COLS, ROWS = 18, 24
P = 30
FONT = 'font-family="Segoe UI, Arial, sans-serif"'

C12 = "#d62828"
C5 = "#f08c00"
CG = "#222222"
CA = "#1c7ed6"
CB = "#2b8a3e"

# ESP32 DevKit de 38 pines (USB abajo, vista por arriba)
ESP_XL, ESP_XR, ESP_Y0 = 3, 13, 0
ESP_L = ["3V3", "EN", "VP", "VN", "D34", "D35", "D32", "D33", "D25", "D26", "D27", "D14", "D12",
         "GND", "D13", "SD2", "SD3", "CMD", "5V"]
ESP_R = ["GND", "D23", "D22", "TX", "RX", "D21", "GND", "D19", "D18", "D5", "D17", "D16", "D4",
         "D0", "D2", "D15", "SD1", "SD0", "CLK"]

# 74HCT245, muesca arriba: izquierda x=4 (pines 1..10), derecha x=7 (pines 20..11), filas 7..16
U2_X1, U2_X2, U2_Y0 = 4, 7, 7
U2_L = ["1 DIR", "2 A1", "3 A2", "4 A3", "5 A4", "6 A5", "7 A6", "8 A7", "9 A8", "10 GND"]
U2_R = ["20 VCC", "19 OE", "18 B1", "17 B2", "16 B3", "15 B4", "14 B5", "13 B6", "12 B7", "11 B8"]

# Tiras: (nombre, GPIO, fila de B, columna de la resistencia, fila de giro, columna del pin de J2)
CHANNELS = [("Tira 1", 25, 9, 12, 19, 17), ("Tira 2", 26, 10, 11, 20, 16),
            ("Tira 3", 27, 11, 10, 21, 15), ("Tira 4", 14, 12, 9, 22, 14)]
R_TOP, R_BOT = 13, 17
J1_PINS = {"+5V": (3, 22), "GND": (1, 22)}
J2_Y = 22

TRACES = []


def tr(color, pts, w=4.0):
    TRACES.append((color, w, pts))


# GND
tr(CG, [(4, 12), (4, 16)], 4)                 # A5..A8 y GND (10) del 74HCT245
tr(CG, [(0, 13), (4, 13)], 5)                 # GND del ESP32 (fila N) <-> chip
tr(CG, [(0, 13), (0, 22), (1, 22)], 6)         # a J1 GND
tr(CG, [(7, 8), (8, 8), (8, 6), (13, 6)], 3)  # OE (19) al GND derecho del ESP32
# +5 V
tr(C5, [(3, 18), (3, 22)], 6)                 # 5V del ESP32 <-> J1 +5V
tr(C5, [(3, 18), (5, 18), (5, 7)], 4)         # bajo el chip hasta la fila H
tr(C5, [(4, 7), (7, 7)], 3)                   # DIR (1) y VCC (20)
tr(C5, [(1, 14), (1, 19)], 4)                 # condensadores
tr(C5, [(1, 18), (3, 18)], 4)
# GPIO -> A
for y in (8, 9, 10, 11):
    tr(CA, [(3, y), (4, y)], 3)
# B -> resistencia -> J2
for name, gpio, by, rx, ty, jx in CHANNELS:
    tr(CB, [(7, by), (rx, by), (rx, R_TOP)], 3)
    tr(CB, [(rx, R_BOT), (rx, ty), (jx, ty), (jx, J2_Y)], 3)

USED = set()
for _, _, pts in TRACES:
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if x1 == x2:
            for yy in range(min(y1, y2), max(y1, y2) + 1):
                USED.add((x1, yy))
        else:
            for xx in range(min(x1, x2), max(x1, x2) + 1):
                USED.add((xx, y1))
# patas de componentes (sin pista)
for cy in (14, 17, 19):
    USED.add((0, cy)); USED.add((1, cy))


def text(x, y, t, size=11, anchor="middle", color="#000", bold=False):
    b = ' font-weight="bold"' if bold else ""
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" fill="{color}"{b}>{t}</text>'


def esp_label_color(lab):
    if lab in ("D25", "D26", "D27", "D14"):
        return CA
    if lab == "GND":
        return CG
    if lab == "5V":
        return C5
    if lab in ("SD2", "SD3", "CMD", "SD1", "SD0", "CLK"):
        return "#c92a2a"
    return None


def board_view(ox, oy, mirror):
    def X(x):
        return ox + ((COLS - 1 - x) if mirror else x) * P

    def Y(y):
        return oy + y * P

    s = []
    lx, rx = sorted([X(0), X(COLS - 1)])
    s.append(f'<rect x="{lx - P*0.6}" y="{Y(0) - P*0.6}" width="{rx - lx + P*1.2}" height="{(ROWS-1)*P + P*1.2}" '
             f'rx="8" fill="{"#efe3c8" if not mirror else "#e9d8b4"}" stroke="#8d7a55" stroke-width="2"/>')
    for x in range(COLS):
        s.append(text(X(x), Y(ROWS - 1) + P*1.15, str(x + 1), 10, color="#7a6a48"))
    for y in range(ROWS):
        s.append(text(lx - P*0.95, Y(y) + 4, chr(65 + y), 10, color="#7a6a48"))
        s.append(text(rx + P*0.95, Y(y) + 4, chr(65 + y), 10, color="#7a6a48"))
    op = 0.3 if not mirror else 1.0
    for color, w, pts in TRACES:
        d = " ".join(f"{X(a)},{Y(b)}" for a, b in pts)
        s.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{w}" '
                 f'stroke-linecap="round" stroke-linejoin="round" opacity="{op}"/>')
    for x in range(COLS):
        for y in range(ROWS):
            if mirror:
                used = (x, y) in USED
                s.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="6" fill="{"#b8b8b8" if used else "#c9a24a"}"/>')
            s.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="2.3" fill="#5c4a2a"/>')
    s.append(components_top(X, Y) if not mirror else components_ghost(X, Y))
    # números de columna arriba (encima de todo)
    for x in range(COLS):
        s.append(text(X(x), Y(0) - P*0.8 if mirror else Y(-3.4), str(x + 1), 10, color="#7a6a48"))
    return "\n".join(s)


def components_top(X, Y):
    s = []
    # ESP32 (contorno, por encima)
    s.append(f'<rect x="{X(2.45)}" y="{Y(-3.0)}" width="{P*11.1}" height="{P*22.3}" rx="6" fill="#1864ab" '
             f'opacity="0.10" stroke="#1864ab" stroke-dasharray="7 4" stroke-width="2"/>')
    s.append(f'<rect x="{X(4.5)}" y="{Y(-2.85)}" width="{P*7}" height="{P*2.1}" fill="none" stroke="#1864ab" stroke-dasharray="3 3"/>')
    s.append(text(X(8), Y(-1.6), "antena (fuera de la placa)", 10, color="#1864ab", bold=True))
    s.append(f'<rect x="{X(6.4)}" y="{Y(18.6)}" width="{P*3.2}" height="{P*1.3}" rx="3" fill="#adb5bd" stroke="#495057"/>')
    s.append(text(X(8), Y(19.5), "USB", 10, bold=True))
    for xh in (ESP_XL, ESP_XR):
        s.append(f'<rect x="{X(xh) - 7}" y="{Y(ESP_Y0) - 8}" width="14" height="{P*18 + 16}" rx="2" fill="#212529"/>')
        for i in range(19):
            s.append(f'<circle cx="{X(xh)}" cy="{Y(ESP_Y0 + i)}" r="3.2" fill="#f1f3f5"/>')
    for i, lab in enumerate(ESP_R):
        col = esp_label_color(lab)
        s.append(text(X(ESP_XR) + 11, Y(ESP_Y0 + i) + 4, lab, 9, anchor="start",
                      color=col or "#495057", bold=col is not None))
    for i, lab in enumerate(ESP_L):
        col = esp_label_color(lab)
        if col in (CA, CG, C5) or lab == "3V3":
            s.append(text(X(ESP_XL) - 11, Y(ESP_Y0 + i) + 4, lab, 9, anchor="end", color=col or "#495057", bold=True))
    s.append(text(X(10.3), Y(2.3), "ESP32 DevKit", 13, bold=True, color="#1864ab"))
    s.append(text(X(10.3), Y(3.1), "38 pines, POR ENCIMA", 10, color="#1864ab"))
    s.append(text(X(10.3), Y(3.75), "(zócalos hembra 1×19)", 10, color="#1864ab"))
    # 74HCT245 (debajo del ESP32)
    s.append(f'<rect x="{X(U2_X1) - P*0.55}" y="{Y(U2_Y0) - P*0.6}" width="{P*4.1}" height="{P*10.2}" rx="3" fill="#343a40" opacity="0.9"/>')
    s.append(f'<path d="M{X(5.5) - 8},{Y(U2_Y0) - P*0.6} a8,8 0 0 0 16,0" fill="#efe3c8"/>')
    s.append(f'<circle cx="{X(U2_X1)}" cy="{Y(U2_Y0)}" r="6.5" fill="none" stroke="#ffd43b" stroke-width="2"/>')
    for i in range(10):
        s.append(f'<rect x="{X(U2_X1) - 4}" y="{Y(U2_Y0 + i) - 4}" width="8" height="8" fill="#adb5bd"/>')
        s.append(f'<rect x="{X(U2_X2) - 4}" y="{Y(U2_Y0 + i) - 4}" width="8" height="8" fill="#adb5bd"/>')
    s.append(text(X(5.5), Y(10.2), "U2", 13, color="#fff", bold=True))
    s.append(text(X(5.5), Y(11), "74HCT", 9, color="#fff"))
    s.append(text(X(5.5), Y(11.6), "245", 9, color="#fff"))
    s.append(text(X(5.5), Y(13.5), "muesca", 9, color="#ffd43b"))
    s.append(text(X(5.5), Y(14.1), "arriba", 9, color="#ffd43b"))
    s.append(text(X(5.9), Y(6.0), "pin 1 = H5", 9, color="#e67700", bold=True))
    # Resistencias (tumbadas, en vertical)
    for k, (name, gpio, by, rx, ty, jx) in enumerate(CHANNELS):
        s.append(f'<line x1="{X(rx)}" y1="{Y(R_TOP)}" x2="{X(rx)}" y2="{Y(R_BOT)}" stroke="#868e96" stroke-width="2"/>')
        s.append(f'<rect x="{X(rx) - 7}" y="{Y(R_TOP + 0.75)}" width="14" height="{P*2.5}" rx="6" fill="#e9c46a" stroke="#8d6e1f"/>')
        for j, c in enumerate(["#ff8c00", "#ff8c00", "#8b4513"]):
            s.append(f'<rect x="{X(rx) - 7}" y="{Y(R_TOP + 1.0) + j*8}" width="14" height="4" fill="{c}"/>')
        s.append(text(X(rx), Y(R_BOT) - 8, f"R{k+1}", 8.5, bold=True))
    s.append(text(X(10.5), Y(12.6), "R1–R4 330 Ω", 9, bold=True))
    # Condensadores
    for cy, lab, big in ((14, "C3a", True), (17, "C3b", True), (19, "C4", False)):
        if big:
            s.append(f'<circle cx="{X(0.5)}" cy="{Y(cy)}" r="{P*1.2}" fill="#4c6ef5" opacity="0.4" stroke="#364fc7" stroke-width="2"/>')
            s.append(text(X(1.2), Y(cy) - 10, "+", 12, bold=True, color="#c92a2a"))
            s.append(text(X(0.5), Y(cy) + 4, lab, 9.5, bold=True))
        else:
            s.append(f'<rect x="{X(0) - 5}" y="{Y(cy) - 7}" width="{P + 10}" height="14" rx="6" fill="#fab005" stroke="#a36200"/>')
            s.append(text(X(0.5), Y(cy) + 4, lab, 9, bold=True))
    s.append(text(X(-0.4), Y(11.9), "C3a, C3b:", 9, anchor="start", bold=True))
    s.append(text(X(-0.4), Y(12.4), "100µF ≥10V", 9, anchor="start"))
    # J1 (5 V) y J2 (datos)
    s.append(f'<rect x="{X(0) - P*0.55}" y="{Y(20.6)}" width="{P*4.1}" height="{P*2.9}" rx="3" fill="#1971c2" opacity="0.88" stroke="#0b3d91"/>')
    for lab, (px, py) in J1_PINS.items():
        s.append(f'<circle cx="{X(px)}" cy="{Y(py)}" r="5.5" fill="#ced4da" stroke="#333"/>')
        s.append(text(X(px), Y(21.15) + 4, lab, 9, color="#fff", bold=True))
    s.append(text(X(1.5), Y(24.6) + 4, "J1: 5 V del regulador", 10, bold=True, color="#0b3d91"))
    s.append(f'<rect x="{X(13.5)}" y="{Y(20.9)}" width="{P*4.1}" height="{P*2.4}" rx="3" fill="#2f9e44" opacity="0.88" stroke="#1b5e20"/>')
    for name, gpio, by, rx, ty, jx in CHANNELS:
        s.append(f'<circle cx="{X(jx)}" cy="{Y(J2_Y)}" r="5" fill="#ced4da" stroke="#333"/>')
        s.append(text(X(jx), Y(21.45) + 4, "T" + name[-1], 9, color="#fff", bold=True))
    s.append(text(X(15.5), Y(24.6) + 4, "J2: datos de las tiras", 10, bold=True, color="#1b5e20"))
    return "\n".join(s)


def components_ghost(X, Y):
    s = []
    g = 'fill="none" stroke="#868e96" stroke-dasharray="4 3" stroke-width="1.5"'
    a, b = sorted([X(2.45), X(13.55)])
    s.append(f'<rect x="{a}" y="{Y(-0.5)}" width="{b - a}" height="{P*19.3}" {g}/>')
    for xh, labels in ((ESP_XL, ESP_L), (ESP_XR, ESP_R)):
        for i, lab in enumerate(labels):
            col = esp_label_color(lab) or "#495057"
            out_dx = 11 if xh == ESP_XL else -11      # espejado: hacia fuera del ESP32
            anchor = "start" if xh == ESP_XL else "end"
            s.append(text(X(xh) + out_dx, Y(ESP_Y0 + i) + 4, lab, 8.5, anchor=anchor, color=col,
                          bold=col != "#495057"))
    a, b = sorted([X(U2_X1), X(U2_X2)])
    s.append(f'<rect x="{a - P*0.55}" y="{Y(U2_Y0) - P*0.6}" width="{b - a + P*1.1}" height="{P*10.2}" {g}/>')
    for i in range(10):
        s.append(text(X(U2_X1) - 9, Y(U2_Y0 + i) + 3.5, U2_L[i], 8, anchor="end", color="#343a40"))
        s.append(text(X(U2_X2) + 9, Y(U2_Y0 + i) + 3.5, U2_R[i], 8, anchor="start", color="#343a40"))
    for k, (name, gpio, by, rx, ty, jx) in enumerate(CHANNELS):
        s.append(f'<line x1="{X(rx)}" y1="{Y(R_TOP)}" x2="{X(rx)}" y2="{Y(R_BOT)}" stroke="#868e96" stroke-dasharray="3 3"/>')
        s.append(text(X(rx), Y(15) + 4, f"R{k+1}", 8.5, color="#495057", bold=True))
        s.append(text(X(jx), Y(J2_Y) + 19, f"T{name[-1]}", 9, color=CB, bold=True))
    for lab, (px, py) in J1_PINS.items():
        s.append(text(X(px), Y(py) + 19, lab, 9, color=C5 if lab == "+5V" else CG, bold=True))
    s.append(text(X(1.5), Y(23) + 34, "J1", 10, bold=True, color="#0b3d91"))
    s.append(text(X(15.5), Y(23) + 34, "J2", 10, bold=True, color="#1b5e20"))
    for cy, lab in ((14, "C3a"), (17, "C3b"), (19, "C4")):
        s.append(text(X(0.5), Y(cy) - 9, lab, 8.5, color="#495057", bold=True))
    return "\n".join(s)


def legend(x, y):
    items = [(C5, 6, "+5 V (del regulador, por J1)"),
             (CG, 6, "GND"),
             (CA, 3, "GPIO del ESP32 → entrada A del 74HCT245 (puente de estaño)"),
             (CB, 3, "salida B → 330 Ω → J2 (datos de cada tira)")]
    s = []
    for i, (c, w, t) in enumerate(items):
        yy = y + i * 21
        s.append(f'<line x1="{x}" y1="{yy}" x2="{x+40}" y2="{yy}" stroke="{c}" stroke-width="{w}" stroke-linecap="round"/>')
        s.append(text(x + 50, yy + 4, t, 12.5, anchor="start"))
    return "\n".join(s)


def board_svg():
    W, H = 1380, 1200
    oy = 215
    left, right = 95, 95 + COLS * P + 150
    notes = [
        "El ESP32 va ENCIMA, en zócalos hembra: U2 y R1–R4 quedan debajo de él.",
        "Comprueba que el ESP32 no toque U2 (si toca: U2 sin zócalo o zócalos hembra más altos).",
        "Por esta placa NO pasan 12 V: las tiras se alimentan desde los empalmes +12 V y GND.",
        "Cuidado con el estaño junto a SD2, SD3 y CMD (en rojo): si tocan algo, el ESP32 no arranca.",
        "Agujeros grises (vista por debajo) = con estaño/pista. Dorados = libres.",
    ]
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" {FONT} font-size="12">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
         text(20, 32, "Placa de puntos de 5 × 7 cm (18 × 24 agujeros) · ESP32 de 38 pines", 21, anchor="start", bold=True),
         text(20, 55, "Agujero = fila (A–X) + columna (1–18), p. ej. «I4». J1, J2 y el USB del ESP32, hacia abajo.", 13, anchor="start", color="#495057"),
         text(left + (COLS - 1) * P / 2, 92, "VISTA POR ARRIBA (lado de componentes)", 15, bold=True),
         text(right + (COLS - 1) * P / 2, 92, "VISTA POR DEBAJO (lado de soldadura, ESPEJADA)", 15, bold=True, color="#c92a2a"),
         board_view(left, oy, False),
         board_view(right, oy, True),
         legend(40, oy + ROWS * P + 85)]
    for i, n in enumerate(notes):
        s.append(text(560, oy + ROWS * P + 89 + i * 21, n, 12.5, anchor="start",
                      color="#c92a2a" if i in (2, 3) else "#343a40", bold=i in (2, 3)))
    s.append("</svg>")
    return "\n".join(s)


# --------------------------------------------------------------------------- esquema eléctrico
def schematic_svg():
    W, H = 1500, 1000
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" {FONT} font-size="13">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
         text(20, 32, "Esquema: +12 V y GND de las tiras juntos en dos empalmes; la placa solo lleva 5 V y datos", 21, anchor="start", bold=True),
         text(20, 54, "Masa común: todo lo negro acaba en el empalme GND. Por la placa de puntos no pasan 12 V.", 13, anchor="start", color="#495057")]

    def box(x, y, w, h, fill, title, sub=(), stroke="#495057"):
        out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="2"/>',
               text(x + w / 2, y + 22, title, 15, bold=True)]
        for i, line in enumerate(sub):
            out.append(text(x + w / 2, y + 42 + 16 * i, line, 11.5, color="#495057"))
        return "\n".join(out)

    def wire(pts, color, w=3.5, dash=None):
        d = " ".join(f"{a},{b}" for a, b in pts)
        da = f' stroke-dasharray="{dash}"' if dash else ""
        return f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linejoin="round"{da}/>'

    def dot(x, y, c):
        return f'<circle cx="{x}" cy="{y}" r="5" fill="{c}"/>'

    # Fuente, fusible, empalmes
    s.append(box(30, 90, 150, 95, "#fff3bf", "Fuente", ["12 V · 150 W"]))
    Y12, YG = 120, 165
    s.append(wire([(180, Y12), (215, Y12)], C12, 5))
    s.append(f'<rect x="215" y="{Y12-12}" width="62" height="24" rx="12" fill="#fff" stroke="{C12}" stroke-width="3"/>')
    s.append(text(246, Y12 + 5, "F1 5 A", 11, bold=True))
    s.append(wire([(277, Y12), (330, Y12)], C12, 5))
    s.append(wire([(180, YG), (330, YG)], CG, 5))
    s.append(f'<rect x="330" y="{Y12-20}" width="150" height="38" rx="6" fill="#ffe3e3" stroke="{C12}" stroke-width="2.5"/>')
    s.append(text(405, Y12 + 5, "Empalme +12 V", 13, bold=True, color=C12))
    s.append(f'<rect x="330" y="{YG-12}" width="150" height="38" rx="6" fill="#e9ecef" stroke="{CG}" stroke-width="2.5"/>')
    s.append(text(405, YG + 12, "Empalme GND", 13, bold=True))
    s.append(text(405, 222, "Wago 221 o regleta: todos los +12 V", 10.5, color="#495057"))
    s.append(text(405, 237, "en uno, todos los GND en otro", 10.5, color="#495057"))
    # Regulador (fuera de la placa)
    s.append(wire([(480, Y12), (560, Y12), (560, 300)], C12, 3.5))
    s.append(wire([(480, YG + 6), (520, YG + 6), (520, 300)], CG, 3.5))
    s.append(box(470, 300, 200, 100, "#e7f5ff", "U1 regulador", ["DC-DC 12 V → 5 V, ≥ 1 A", "fuera de la placa", "ajústalo a 5,0–5,1 V"]))
    s.append(text(566, 292, "IN+", 10, anchor="start", color=C12, bold=True))
    s.append(text(514, 292, "IN−", 10, anchor="end", color=CG, bold=True))
    s.append(wire([(670, 330), (760, 330)], C5, 4))
    s.append(text(676, 322, "OUT+", 10, anchor="start", color=C5, bold=True))
    s.append(wire([(670, 375), (720, 375), (720, 470), (760, 470)], CG, 4))
    s.append(text(676, 390, "OUT−", 10, anchor="start", color=CG, bold=True))
    s.append(f'<rect x="760" y="310" width="40" height="180" rx="4" fill="#d0ebff" stroke="#1971c2" stroke-width="2"/>')
    s.append(text(780, 510, "J1", 12, bold=True))
    s.append(wire([(800, 330), (860, 330), (860, 420)], C5, 4))
    s.append(wire([(800, 470), (845, 470), (845, 800)], CG, 4))
    s.append(text(870, 322, "+5 V", 13, anchor="start", bold=True, color=C5))
    s.append(f'<rect x="740" y="270" width="745" height="580" rx="12" fill="none" stroke="#868e96" stroke-dasharray="8 5" stroke-width="2"/>')
    s.append(text(1475, 292, "PLACA DE PUNTOS 5 × 7 cm", 13, anchor="end", bold=True, color="#495057"))
    # Condensadores
    s.append(dot(860, 420, C5))
    s.append(wire([(860, 420), (1030, 420)], C5, 3))
    for x, (lab, sub) in zip((885, 960, 1030), (("C3a", "100 µF ≥10 V"), ("C3b", "100 µF ≥10 V"), ("C4", "100 nF"))):
        s.append(wire([(x, 420), (x, 450)], C5, 3))
        s.append(f'<line x1="{x-16}" y1="450" x2="{x+16}" y2="450" stroke="#000" stroke-width="3"/>')
        if lab == "C4":
            s.append(f'<line x1="{x-16}" y1="460" x2="{x+16}" y2="460" stroke="#000" stroke-width="3"/>')
        else:
            s.append(f'<path d="M{x-16},{463} Q{x},{454} {x+16},{463}" fill="none" stroke="#000" stroke-width="3"/>')
            s.append(text(x - 20, 448, "+", 13, anchor="end", bold=True, color="#c92a2a"))
        s.append(text(x, 490, lab, 12, bold=True))
        s.append(text(x, 505, sub, 10, color="#495057"))
        s.append(wire([(x, 462), (x, 475)], CG, 3))
        s.append(wire([(x, 512), (x, 800)], CG, 3))
    # ESP32
    EX, EY = 1090, 330
    s.append(wire([(1030, 420), (1065, 420), (1065, 360), (EX, 360)], C5, 4))
    s.append(box(EX, EY, 150, 300, "#e7f5ff", "ESP32", ["DevKit 38 pines"], stroke="#1864ab"))
    s.append(text(EX + 8, 364, "5V", 12, anchor="start", color=C5, bold=True))
    s.append(wire([(EX + 75, EY + 300), (EX + 75, 800)], CG, 4))
    s.append(text(EX + 82, EY + 292, "GND", 12, anchor="start", color=CG, bold=True))
    GP = [("GPIO 25", 420), ("GPIO 26", 455), ("GPIO 27", 490), ("GPIO 14", 525)]
    for g, yy in GP:
        s.append(text(EX + 144, yy + 4, g, 12, anchor="end", color=CA, bold=True))
    # 74HCT245
    UX, UY = 1290, 390
    s.append(f'<rect x="{UX}" y="{UY}" width="120" height="280" rx="6" fill="#f1f3f5" stroke="#343a40" stroke-width="2"/>')
    s.append(text(UX + 60, UY - 8, "U2 74HCT245", 12.5, bold=True))
    for (g, yy), (a, b) in zip(GP, (("2 A1", "18 B1"), ("3 A2", "17 B2"), ("4 A3", "16 B3"), ("5 A4", "15 B4"))):
        s.append(wire([(EX + 150, yy), (UX, yy)], CA, 3))
        s.append(text(UX + 5, yy + 4, a, 10.5, anchor="start"))
        s.append(text(UX + 115, yy + 4, b, 10.5, anchor="end"))
    s.append(text(UX + 5, 572, "6–9 A5…A8", 10, anchor="start"))
    s.append(text(UX + 5, 586, "10 GND", 10, anchor="start"))
    s.append(wire([(UX, 578), (UX - 22, 578), (UX - 22, 800)], CG, 3))
    s.append(text(UX + 5, 615, "1 DIR, 20 VCC", 10, anchor="start", color=C5, bold=True))
    s.append(wire([(UX, 611), (UX - 10, 611), (UX - 10, 700), (1065, 700), (1065, 420)], C5, 3))
    s.append(text(UX + 5, 650, "19 OE", 10, anchor="start"))
    s.append(f'<line x1="{UX+18}" y1="639" x2="{UX+35}" y2="639" stroke="#000" stroke-width="1.2"/>')
    s.append(wire([(UX, 646), (UX - 22, 646)], CG, 3))
    # Resistencias -> J2
    for k, (g, yy) in enumerate(GP):
        s.append(wire([(UX + 120, yy), (UX + 132, yy)], CB, 3))
        s.append(f'<rect x="{UX+132}" y="{yy-8}" width="16" height="16" fill="#e9c46a" stroke="#8d6e1f"/>')
        s.append(wire([(UX + 148, yy), (1470 - k * 10, yy), (1470 - k * 10, 755)], CB, 3))
    s.append(text(UX + 140, 405, "330 Ω", 10, bold=True))
    s.append(f'<rect x="1370" y="755" width="110" height="38" rx="4" fill="#2f9e44" stroke="#1b5e20"/>')
    s.append(text(1425, 779, "J2 datos", 13, bold=True, color="#fff"))
    # GND de la placa
    GY = 800
    s.append(wire([(845, GY), (UX - 22, GY)], CG, 5))
    s.append(text(1050, GY + 22, "GND de la placa (vuelve al empalme GND por J1 y el regulador). C3a, C3b y C4: junto al pin 5V del ESP32.", 11, color="#495057"))
    # Tiras
    SY = 895
    s.append(text(30, SY - 15, "Cada tira: +12 V → empalme +12 V · GND → empalme GND · DIN (extremo de la flecha) → su borna de J2", 13, anchor="start", bold=True))
    for k in range(4):
        x0 = 30 + k * 365
        s.append(f'<rect x="{x0}" y="{SY}" width="330" height="22" rx="3" fill="#212529"/>')
        for p in range(14):
            s.append(f'<circle cx="{x0 + 14 + p * 22.5}" cy="{SY + 11}" r="5" fill="#ffd43b"/>')
        s.append(text(x0 + 4, SY + 42, f"Tira {k+1} (GPIO {[25, 26, 27, 14][k]}) → borna T{k+1} de J2", 11.5, anchor="start", bold=True))
        s.append(text(x0 + 4, SY + 58, "100 µF ≥16 V entre su +12 y GND (opcional)", 10.5, anchor="start", color="#495057"))
    s.append(wire([(480, Y12 - 10), (500, Y12 - 10), (500, 72), (1490, 72)], C12, 3, "6 4"))
    s.append(text(1000, 66, "+12 V de las 4 tiras (desde el empalme +12 V)", 11.5, color=C12, bold=True))
    s.append(wire([(480, YG + 18), (455, YG + 18), (455, 860), (725, 860)], CG, 3, "6 4"))
    s.append(text(510, 852, "GND de las 4 tiras (al empalme GND)", 11.5, anchor="start", color=CG, bold=True))
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    (OUT / "placa_luces.svg").write_text(board_svg(), encoding="utf-8")
    (OUT / "esquema_luces.svg").write_text(schematic_svg(), encoding="utf-8")
    print("ok")
