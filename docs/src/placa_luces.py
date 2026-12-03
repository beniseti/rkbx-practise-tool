"""Genera docs/esquema_luces.svg y docs/placa_luces.svg (placa de puntos de 5 x 7 cm para el ESP32 de luces).

Uso:  python docs/src/placa_luces.py
(Los PNG se sacan de los SVG con el Chromium/Playwright del entorno.)

Decisiones del usuario: placa de 5 x 7 cm, ESP32 DevKit de 38 pines, conversor de nivel IIC (BSS138, el
que ya tiene y funciona), nada superpuesto (nada debajo del ESP32), sencillo, y las tiras fuera: de la placa
solo salen los datos. Los +12 V y GND de las tiras se juntan en dos empalmes fuera de la placa.

Rejilla: 18 columnas x 24 filas (paso 2,54 mm). (x, y): x = columna 0..17 (rótulo 1..18), y = fila 0..23
(rótulo A..X). Vista por arriba, con el USB del ESP32 hacia abajo.
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parents[1]

COLS, ROWS = 18, 24
P = 30
FONT = 'font-family="Segoe UI, Arial, sans-serif"'

C12 = "#d62828"
C5 = "#f08c00"
C3 = "#e8590c"
CG = "#222222"
CA = "#1c7ed6"
CB = "#2b8a3e"
C33 = "#ae3ec9"

# ESP32 DevKit de 38 pines (USB abajo, vista por arriba)
ESP_XL, ESP_XR, ESP_Y0 = 7, 17, 0
ESP_L = ["3V3", "EN", "VP", "VN", "D34", "D35", "D32", "D33", "D25", "D26", "D27", "D14", "D12",
         "GND", "D13", "SD2", "SD3", "CMD", "5V"]
ESP_R = ["GND", "D23", "D22", "TX", "RX", "D21", "GND", "D19", "D18", "D5", "D17", "D16", "D4",
         "D0", "D2", "D15", "SD1", "SD0", "CLK"]

# Módulo IIC (BSS138, 4 canales): fila LV en la columna x=5, fila HV en x=1, filas 6..11
IIC_LV_X, IIC_HV_X, IIC_Y0 = 5, 1, 6
IIC_LV = ["LV1", "LV2", "LV", "GND", "LV3", "LV4"]
IIC_HV = ["HV1", "HV2", "HV", "GND", "HV3", "HV4"]

# Resistencias de pie: (nombre, pata de arriba, pata de abajo, fila del cuerpo)
RES = [("R1", (1, 2), (1, 4), 2), ("R2", (2, 2), (2, 4), 4),
       ("R4", (1, 14), (1, 16), 14), ("R3", (2, 14), (2, 16), 16)]
J2A = {"T1": (1, 0), "T2": (2, 0)}
J2B = {"T4": (1, 21), "T3": (2, 21)}
J1 = {"GND": (4, 22), "+5V": (6, 22)}
CAPS = [("C4", 14, False), ("C3b", 16, True), ("C3a", 19, True)]   # − en (4, fila), + en (6, fila)

TRACES = []


def tr(color, pts, w=4.0):
    TRACES.append((color, w, pts))


# GPIO -> LV (puentes de estaño en la misma fila)
for y in (6, 7, 10, 11):
    tr(CA, [(5, y), (7, y)], 3)
# 3V3 del ESP32 -> LV del módulo
tr(C33, [(5, 8), (4, 8), (4, 0), (7, 0)], 3)
# HV -> resistencias -> J2
tr(CB, [(1, 6), (1, 4)], 3)
tr(CB, [(1, 2), (1, 0)], 3)
tr(CB, [(1, 7), (2, 7), (2, 4)], 3)
tr(CB, [(2, 2), (2, 0)], 3)
tr(CB, [(1, 11), (1, 14)], 3)
tr(CB, [(1, 16), (1, 21)], 3)
tr(CB, [(1, 10), (2, 10), (2, 14)], 3)
tr(CB, [(2, 16), (2, 21)], 3)
# GND
tr(CG, [(1, 9), (3, 9), (3, 13), (7, 13)], 5)
tr(CG, [(4, 13), (4, 22)], 5)
# +5 V
tr(C5, [(1, 8), (0, 8), (0, 23), (6, 23), (6, 14)], 5)
tr(C5, [(6, 18), (7, 18)], 5)

USED = set()
for _, _, pts in TRACES:
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if x1 == x2:
            for yy in range(min(y1, y2), max(y1, y2) + 1):
                USED.add((x1, yy))
        else:
            for xx in range(min(x1, x2), max(x1, x2) + 1):
                USED.add((xx, y1))
USED.update({(IIC_LV_X, IIC_Y0 + i) for i in range(6)} | {(IIC_HV_X, IIC_Y0 + i) for i in range(6)})


def text(x, y, t, size=11, anchor="middle", color="#000", bold=False):
    b = ' font-weight="bold"' if bold else ""
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" fill="{color}"{b}>{t}</text>'


def esp_color(lab):
    return {"D32": CA, "D33": CA, "D27": CA, "D14": CA, "GND": CG, "5V": C5, "3V3": C33}.get(lab)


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
        s.append(text(X(x), Y(0) - P*(0.85 if mirror else 3.6), str(x + 1), 10, color="#7a6a48"))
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
                s.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="6" fill="{"#b8b8b8" if (x, y) in USED else "#c9a24a"}"/>')
            s.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="2.3" fill="#5c4a2a"/>')
    s.append(components_top(X, Y) if not mirror else components_bottom(X, Y))
    return "\n".join(s)


def components_top(X, Y):
    s = []
    # ESP32 (encima, en zócalos hembra; debajo no hay nada)
    s.append(f'<rect x="{X(6.45)}" y="{Y(-3.0)}" width="{P*11.1}" height="{P*22.3}" rx="6" fill="#1864ab" '
             f'opacity="0.10" stroke="#1864ab" stroke-dasharray="7 4" stroke-width="2"/>')
    s.append(f'<rect x="{X(8.5)}" y="{Y(-2.85)}" width="{P*7}" height="{P*2.1}" fill="none" stroke="#1864ab" stroke-dasharray="3 3"/>')
    s.append(text(X(12), Y(-1.6), "antena (fuera de la placa)", 10, color="#1864ab", bold=True))
    s.append(f'<rect x="{X(10.4)}" y="{Y(18.6)}" width="{P*3.2}" height="{P*1.3}" rx="3" fill="#adb5bd" stroke="#495057"/>')
    s.append(text(X(12), Y(19.5), "USB", 10, bold=True))
    for xh, labels, anchor, dx in ((ESP_XL, ESP_L, "start", 11), (ESP_XR, ESP_R, "end", -11)):
        s.append(f'<rect x="{X(xh) - 7}" y="{Y(ESP_Y0) - 8}" width="14" height="{P*18 + 16}" rx="2" fill="#212529"/>')
        for i, lab in enumerate(labels):
            s.append(f'<circle cx="{X(xh)}" cy="{Y(ESP_Y0 + i)}" r="3.2" fill="#f1f3f5"/>')
            col = esp_color(lab)
            s.append(text(X(xh) + dx, Y(ESP_Y0 + i) + 4, lab, 9, anchor=anchor, color=col or "#495057", bold=col is not None))
    s.append(text(X(12), Y(7.5), "ESP32 DevKit", 14, bold=True, color="#1864ab"))
    s.append(text(X(12), Y(8.3), "38 pines", 11, color="#1864ab"))
    s.append(text(X(12), Y(9.0), "en zócalos hembra 1×19", 10, color="#1864ab"))
    s.append(text(X(12), Y(9.6), "(debajo no va nada)", 10, color="#1864ab"))
    # Módulo IIC
    s.append(f'<rect x="{X(0.45)}" y="{Y(5.4)}" width="{P*5.1}" height="{P*6.2}" rx="4" fill="#1971c2" opacity="0.85" stroke="#0b3d91" stroke-width="2"/>')
    for i in range(6):
        for xx in (IIC_LV_X, IIC_HV_X):
            s.append(f'<circle cx="{X(xx)}" cy="{Y(IIC_Y0 + i)}" r="5" fill="#ffd43b" stroke="#7a5a00"/>')
        s.append(text(X(IIC_LV_X) - 9, Y(IIC_Y0 + i) + 4, IIC_LV[i], 8.5, anchor="end", color="#fff", bold=True))
        s.append(text(X(IIC_HV_X) + 9, Y(IIC_Y0 + i) + 4, IIC_HV[i], 8.5, anchor="start", color="#fff", bold=True))
    s.append(text(X(3), Y(11.95), "módulo IIC", 10, bold=True, color="#0b3d91"))
    # Resistencias de pie
    for name, (x1, y1), (x2, y2), body in RES:
        s.append(f'<line x1="{X(x1)}" y1="{Y(y1)}" x2="{X(x2)}" y2="{Y(y2)}" stroke="#868e96" stroke-width="2"/>')
        s.append(f'<circle cx="{X(x1)}" cy="{Y(body)}" r="9" fill="#e9c46a" stroke="#8d6e1f" stroke-width="1.5"/>')
        s.append(f'<circle cx="{X(x1)}" cy="{Y(body)}" r="4" fill="none" stroke="#ff8c00" stroke-width="2"/>')
        s.append(text(X(x1) + (-13 if x1 == 1 else 13), Y(body) + 4, name, 9, anchor="end" if x1 == 1 else "start", bold=True))
    s.append(text(X(3.0), Y(3.15), "330 Ω", 9, anchor="start", bold=True))
    s.append(text(X(3.0), Y(15.15), "330 Ω", 9, anchor="start", bold=True))
    # Condensadores (− en col. 5, + en col. 7)
    for lab, cy, big in CAPS:
        if big:
            s.append(f'<circle cx="{X(5)}" cy="{Y(cy)}" r="{P*1.2}" fill="#4c6ef5" opacity="0.45" stroke="#364fc7" stroke-width="2"/>')
            s.append(text(X(6.0), Y(cy) - 12, "+", 12, bold=True, color="#c92a2a"))
            s.append(text(X(5), Y(cy) + 4, lab, 9.5, bold=True))
        else:
            s.append(f'<rect x="{X(4) - 5}" y="{Y(cy) - 7}" width="{2*P + 10}" height="14" rx="6" fill="#fab005" stroke="#a36200"/>')
            s.append(text(X(5), Y(cy) + 4, lab, 9, bold=True))
    # Bornas
    def borna(pins, x0, x1, y0, y1, color, stroke, labels_y):
        out = [f'<rect x="{X(x0)}" y="{Y(y0)}" width="{(x1-x0)*P}" height="{(y1-y0)*P}" rx="3" fill="{color}" opacity="0.88" stroke="{stroke}"/>']
        for lab, (px, py) in pins.items():
            out.append(f'<circle cx="{X(px)}" cy="{Y(py)}" r="5.5" fill="#ced4da" stroke="#333"/>')
            out.append(text(X(px), Y(labels_y) + 4, lab, 9, color="#fff", bold=True))
        return "\n".join(out)
    s.append(borna(J2A, 0.45, 2.55, -1.25, 1.25, "#2f9e44", "#1b5e20", -0.75))
    s.append(text(X(0.4), Y(-1.6), "J2a datos", 10, anchor="start", bold=True, color="#1b5e20"))
    s.append(borna(J2B, 0.45, 2.55, 19.75, 22.25, "#2f9e44", "#1b5e20", 20.35))
    s.append(text(X(1.5), Y(24.6) + 4, "J2b datos", 10, bold=True, color="#1b5e20"))
    s.append(borna(J1, 3.0, 7.0, 20.75, 23.3, "#1971c2", "#0b3d91", 21.35))
    s.append(text(X(5), Y(24.6) + 4, "J1: 5 V del regulador", 10, bold=True, color="#0b3d91"))
    return "\n".join(s)


def components_bottom(X, Y):
    s = []
    g = 'fill="none" stroke="#868e96" stroke-dasharray="4 3" stroke-width="1.5"'
    a, b = sorted([X(6.45), X(17.55)])
    s.append(f'<rect x="{a}" y="{Y(-0.5)}" width="{b - a}" height="{P*19.3}" {g}/>')
    for xh, labels in ((ESP_XL, ESP_L), (ESP_XR, ESP_R)):
        for i, lab in enumerate(labels):
            col = esp_color(lab) or "#495057"
            dx, anchor = (-11, "end") if xh == ESP_XL else (11, "start")   # espejado: hacia dentro
            s.append(text(X(xh) + dx, Y(ESP_Y0 + i) + 4, lab, 8.5, anchor=anchor, color=col, bold=col != "#495057"))
    a, b = sorted([X(0.45), X(5.55)])
    s.append(f'<rect x="{a}" y="{Y(5.4)}" width="{b - a}" height="{P*6.2}" {g}/>')
    for i in range(6):
        s.append(text(X(IIC_LV_X) + 10, Y(IIC_Y0 + i) - 6, IIC_LV[i], 7.5, anchor="end", color="#0b3d91", bold=True))
        s.append(text(X(IIC_HV_X) - 10, Y(IIC_Y0 + i) - 6, IIC_HV[i], 7.5, anchor="start", color="#0b3d91", bold=True))
    for name, (x1, y1), (x2, y2), body in RES:
        s.append(f'<line x1="{X(x1)}" y1="{Y(y1)}" x2="{X(x2)}" y2="{Y(y2)}" stroke="#868e96" stroke-dasharray="3 3"/>')
        s.append(text(X(x1) + 12, Y((y1 + y2) / 2) + 4, name, 8.5, anchor="end", color="#495057", bold=True))
    for lab, cy, big in CAPS:
        s.append(text(X(5), Y(cy) - 7, lab, 8.5, color="#495057", bold=True))
    for pins in (J2A, J2B):
        for lab, (px, py) in pins.items():
            s.append(text(X(px), Y(py) + (19 if py > 10 else -10), lab, 9, color=CB, bold=True))
    for lab, (px, py) in J1.items():
        s.append(text(X(px), Y(py) - 9, lab, 9, color=C5 if lab == "+5V" else CG, bold=True))
    return "\n".join(s)


def legend(x, y):
    items = [(C5, 5, "+5 V (del regulador, por J1)"), (CG, 5, "GND"), (C33, 3, "3,3 V del ESP32 → LV del módulo IIC"),
             (CA, 3, "GPIO → LV1–LV4 (puente de estaño en la misma fila)"),
             (CB, 3, "HV1–HV4 → 330 Ω → J2a / J2b (datos de las tiras)")]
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
        ("Nada va debajo del ESP32 ni de otra pieza. No hay cables por arriba.", False),
        ("Por esta placa no pasan 12 V: solo 5 V (J1) y salen los datos (J2a, J2b).", True),
        ("Tiras en GPIO 32, 33, 27 y 14: cámbialo en la app (Luces → Mis tiras).", True),
        ("Comprueba que entre las filas de pines del módulo IIC hay 3 agujeros (10,16 mm).", False),
        ("Agujeros grises (vista por debajo) = con estaño. Dorados = libres.", False),
    ]
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" {FONT} font-size="12">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
         text(20, 32, "Placa de puntos de 5 × 7 cm · ESP32 de 38 pines · conversor IIC", 21, anchor="start", bold=True),
         text(20, 55, "Agujero = fila (A–X) + columna (1–18), p. ej. «G6». El USB del ESP32 hacia abajo.", 13, anchor="start", color="#495057"),
         text(left + (COLS - 1) * P / 2, 92, "VISTA POR ARRIBA (lado de componentes)", 15, bold=True),
         text(right + (COLS - 1) * P / 2, 92, "VISTA POR DEBAJO (lado de soldadura, ESPEJADA)", 15, bold=True, color="#c92a2a"),
         board_view(left, oy, False),
         board_view(right, oy, True),
         legend(40, oy + ROWS * P + 85)]
    for i, (n, red) in enumerate(notes):
        s.append(text(600, oy + ROWS * P + 89 + i * 21, n, 12.5, anchor="start",
                      color="#c92a2a" if red else "#343a40", bold=red))
    s.append("</svg>")
    return "\n".join(s)


# --------------------------------------------------------------------------- esquema eléctrico
def schematic_svg():
    W, H = 1500, 960
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" {FONT} font-size="13">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
         text(20, 32, "Esquema: +12 V y GND de las tiras en dos empalmes; de la placa solo salen los datos", 21, anchor="start", bold=True),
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

    # Fuente, fusible, empalmes, regulador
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
    s.append(text(405, 222, "Wago 221 o regleta", 10.5, color="#495057"))
    s.append(wire([(480, Y12), (560, Y12), (560, 300)], C12, 3.5))
    s.append(wire([(480, YG + 6), (520, YG + 6), (520, 300)], CG, 3.5))
    s.append(box(470, 300, 200, 100, "#e7f5ff", "Regulador", ["DC-DC 12 V → 5 V, ≥ 1 A", "fuera de la placa", "ajústalo a 5,0–5,1 V"]))
    s.append(wire([(670, 330), (760, 330)], C5, 4))
    s.append(text(676, 322, "OUT+", 10, anchor="start", color=C5, bold=True))
    s.append(wire([(670, 375), (720, 375), (720, 470), (760, 470)], CG, 4))
    s.append(text(676, 390, "OUT−", 10, anchor="start", color=CG, bold=True))
    # Placa
    s.append(f'<rect x="740" y="270" width="745" height="520" rx="12" fill="none" stroke="#868e96" stroke-dasharray="8 5" stroke-width="2"/>')
    s.append(text(1475, 782, "PLACA DE PUNTOS 5 × 7 cm", 13, anchor="end", bold=True, color="#495057"))
    s.append(f'<rect x="760" y="310" width="40" height="180" rx="4" fill="#d0ebff" stroke="#1971c2" stroke-width="2"/>')
    s.append(text(780, 510, "J1", 12, bold=True))
    s.append(wire([(800, 330), (1000, 330)], C5, 4))
    s.append(text(820, 322, "+5 V", 13, anchor="start", bold=True, color=C5))
    s.append(wire([(800, 470), (830, 470), (830, 740), (1360, 740)], CG, 4))
    # condensadores
    for x, lab, sub, pol in ((855, "C3a", "100 µF", True), (920, "C3b", "100 µF", True), (980, "C4", "100 nF", False)):
        s.append(wire([(x, 330), (x, 560)], C5, 3))
        s.append(f'<line x1="{x-15}" y1="560" x2="{x+15}" y2="560" stroke="#000" stroke-width="3"/>')
        if pol:
            s.append(f'<path d="M{x-15},573 Q{x},564 {x+15},573" fill="none" stroke="#000" stroke-width="3"/>')
            s.append(text(x - 18, 556, "+", 12, anchor="end", bold=True, color="#c92a2a"))
        else:
            s.append(f'<line x1="{x-15}" y1="570" x2="{x+15}" y2="570" stroke="#000" stroke-width="3"/>')
        s.append(wire([(x, 572), (x, 740)], CG, 3))
        s.append(text(x + 6, 600, lab, 11.5, anchor="start", bold=True))
        s.append(text(x + 6, 614, sub, 10, anchor="start", color="#495057"))
    # ESP32
    EX, EY = 1020, 310
    s.append(box(EX, EY, 150, 330, "#e7f5ff", "ESP32", ["DevKit 38 pines"], stroke="#1864ab"))
    s.append(wire([(1000, 330), (1000, 360), (EX, 360)], C5, 4))
    s.append(text(EX + 8, 364, "5V", 12, anchor="start", color=C5, bold=True))
    s.append(text(EX + 144, 400, "3V3", 12, anchor="end", color=C33, bold=True))
    s.append(wire([(EX + 75, EY + 330), (EX + 75, 740)], CG, 4))
    s.append(text(EX + 82, EY + 322, "GND", 12, anchor="start", color=CG, bold=True))
    GP = [("GPIO 32", 450, "LV1", "HV1"), ("GPIO 33", 490, "LV2", "HV2"), ("GPIO 27", 530, "LV3", "HV3"), ("GPIO 14", 570, "LV4", "HV4")]
    for g, yy, *_ in GP:
        s.append(text(EX + 144, yy + 4, g, 12, anchor="end", color=CA, bold=True))
    # Módulo IIC
    MX, MY = 1220, 370
    s.append(f'<rect x="{MX}" y="{MY}" width="120" height="290" rx="6" fill="#d0ebff" stroke="#1971c2" stroke-width="2"/>')
    s.append(text(MX + 60, MY - 8, "módulo IIC (BSS138)", 12.5, bold=True))
    s.append(wire([(EX + 150, 396), (MX, 396)], C33, 3))
    s.append(text(MX + 5, 400, "LV", 10.5, anchor="start", color=C33, bold=True))
    s.append(text(MX + 115, 400, "HV", 10.5, anchor="end", color=C5, bold=True))
    s.append(wire([(MX + 120, 396), (MX + 138, 396), (MX + 138, 290), (1000, 290), (1000, 330)], C5, 3))
    for g, yy, lv, hv in GP:
        s.append(wire([(EX + 150, yy), (MX, yy)], CA, 3))
        s.append(text(MX + 5, yy + 4, lv, 10.5, anchor="start"))
        s.append(text(MX + 115, yy + 4, hv, 10.5, anchor="end"))
    s.append(text(MX + 60, 630, "GND (LV y HV)", 10.5))
    s.append(wire([(MX + 60, MY + 290), (MX + 60, 740)], CG, 3))
    # Resistencias -> J2
    for k, (g, yy, lv, hv) in enumerate(GP):
        s.append(wire([(MX + 120, yy), (MX + 150, yy)], CB, 3))
        s.append(f'<rect x="{MX+150}" y="{yy-8}" width="18" height="16" fill="#e9c46a" stroke="#8d6e1f"/>')
        s.append(text(MX + 159, yy - 12, f"R{k+1}", 9.5, bold=True))
        s.append(wire([(MX + 168, yy), (1470 - k * 10, yy), (1470 - k * 10, 700)], CB, 3))
    s.append(text(MX + 159, 600, "330 Ω", 10.5, bold=True))
    s.append(f'<rect x="1380" y="700" width="100" height="36" rx="4" fill="#2f9e44" stroke="#1b5e20"/>')
    s.append(text(1430, 723, "J2 datos", 12.5, bold=True, color="#fff"))
    s.append(text(1060, 762, "GND de la placa (vuelve al empalme GND por J1 y el regulador). C3a, C3b y C4: junto al pin 5V del ESP32.", 11, color="#495057"))
    # Tiras
    SY = 835
    s.append(text(30, SY - 15, "Cada tira: +12 V → empalme +12 V · GND → empalme GND · DIN (extremo de la flecha) → su borna de J2", 13, anchor="start", bold=True))
    for k in range(4):
        x0 = 30 + k * 365
        s.append(f'<rect x="{x0}" y="{SY}" width="330" height="22" rx="3" fill="#212529"/>')
        for p in range(14):
            s.append(f'<circle cx="{x0 + 14 + p * 22.5}" cy="{SY + 11}" r="5" fill="#ffd43b"/>')
        s.append(text(x0 + 4, SY + 42, f"Tira {k+1} (GPIO {[32, 33, 27, 14][k]}) → borna T{k+1}", 11.5, anchor="start", bold=True))
        s.append(text(x0 + 4, SY + 58, "opcional: 100 µF ≥16 V entre su +12 y GND", 10.5, anchor="start", color="#495057"))
    s.append(wire([(480, Y12 - 10), (500, Y12 - 10), (500, 72), (1490, 72)], C12, 3, "6 4"))
    s.append(text(1000, 66, "+12 V de las 4 tiras (desde el empalme +12 V)", 11.5, color=C12, bold=True))
    s.append(wire([(480, YG + 18), (455, YG + 18), (455, 805), (725, 805)], CG, 3, "6 4"))
    s.append(text(470, 798, "GND de las 4 tiras (al empalme GND)", 11.5, anchor="start", color=CG, bold=True))
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    (OUT / "placa_luces.svg").write_text(board_svg(), encoding="utf-8")
    (OUT / "esquema_luces.svg").write_text(schematic_svg(), encoding="utf-8")
    print("ok")
