# Placa de puntos para el ESP32 de las luces (5 × 7 cm, ESP32 de 38 pines, 74AHCT125)

> ¿Prefieres una PCB fabricada en vez de placa de puntos? Ver [pcb_luces.md](pcb_luces.md).

Placa sencilla de **5 × 7 cm** con el **ESP32 DevKit de 38 pines** y el chip **74AHCT125** como conversor
de nivel (3,3 V → 5 V). Las tiras van fuera: **de esta placa solo salen los datos**. Nada va debajo del
ESP32.

- Esquema eléctrico: [`esquema_luces.png`](esquema_luces.png) (y `.svg`)
- Placa vista por arriba y por debajo: [`placa_luces.png`](placa_luces.png) (y `.svg`)
- Las imágenes se generan con `python docs/src/placa_luces.py`.

![Esquema eléctrico](esquema_luces.png)

![Placa de puntos](placa_luces.png)

**Para probar primero con una sola tira** (la 2, pin 33): [`placa_luces_t2.png`](placa_luces_t2.png) (se genera con `PLACA_SOLO=T2 python docs/src/placa_luces.py`).

**Por qué el 74AHCT125 y no el módulo IIC (visto en real):** el módulo IIC (BSS138) está pensado para
buses lentos. A los 800 kHz de las tiras su salida no llegaba a subir a 5 V (se medían ~2,5 V) y las tiras
parpadeaban o se quedaban en blanco. El 74AHCT125 sube y baja la señal con fuerza y es el que se usa
para tiras LED.

## 1. Idea del montaje

```
Fuente +12 V ── F1 (5 A) ── empalme +12 V ─┬─ +12 V de las tiras 1, 2, 3, 4
                                           └─ IN+ del regulador
Fuente GND ──────────────── empalme GND ───┬─ GND de las tiras 1, 2, 3, 4
                                           └─ IN− del regulador
Regulador OUT+ (5 V) ── borna de 5 V «+5V»     Regulador OUT− ── borna de 5 V «GND»

Placa: borna de datos T1 → DIN tira 1 · T2 → DIN tira 2 · T3 → DIN tira 3 · T4 → DIN tira 4
```

Pines de las tiras **como ya los tienes en la app** (Luces → Mis tiras): tira 1 = **32**, tira 2 = **33**,
tira 3 = **27**, tira 4 = **14**. No hay que cambiar nada en la app.

## 2. Lista de material

| Pieza | Cant. | Notas |
|---|---|---|
| Placa de puntos **5 × 7 cm** (18 × 24 agujeros), de pads individuales | 1 | |
| Tira de pines hembra 1×19 | 2 | Zócalos del ESP32 |
| **74AHCT125** en DIP-14 (o 74HCT125; **con la T**) | 1 | |
| Zócalo DIP-14 | 1 | |
| Resistencia **330 Ω** (naranja-naranja-marrón) | 4 | Tumbadas |
| Condensador electrolítico **100 µF, 10 V o más** | 2 | C3a y C3b |
| Condensador cerámico 100 nF («104») | 1 | C4, **opcional** |
| Borna de tornillo 2 pines, paso 5,08 mm | 1 | Borna de 5 V |
| Borna de tornillo 4 pines, **paso 2,54 mm** | 1 | Borna de datos. Si no tienes: pines macho + dupont |
| Cable fino **aislado** (de wrapping o de red) | ~30 cm | Los 4 cables de los pines al chip |
| Hilo rígido o patas cortadas de resistencias | — | Pistas por debajo |
| Fuera de la placa: fusible 5 A lento, 2 empalmes (Wago o regleta), regulador 12 → 5 V | | Como hasta ahora |

## 3. Cómo leer los agujeros

Agujero = **fila (A–X, de arriba abajo) + columna (1–18)**, mirando la placa **por arriba** con el USB del
ESP32 **hacia abajo** y el ESP32 a la derecha. Por debajo se ve espejada (el dibujo de la derecha ya lo
está). Las bornas se llaman «borna de 5 V» y «borna de datos» (no confundir con los agujeros).

Referencia fácil: la columna **8** es la fila de pines del ESP32 que pone `3V3 EN VP VN 34 35 32 33 25 26
27 14 12 GND 13 SD2 SD3 CMD 5V`; la fila **G** es la del pin **32**.

## 4. Dónde va cada pieza

| Pieza | Agujeros |
|---|---|
| Zócalo izquierdo del ESP32 | columna **8**, filas A–S (3V3 en A8 … 5V en S8) |
| Zócalo derecho del ESP32 | columna **18**, filas A–S |
| Zócalo del 74AHCT125, **muesca hacia ABAJO** | columnas **2** y **5**, filas **H–N**; **pata 1 en N5** |
| R1 (tira 1), tumbada | C1 – G1 |
| R2 (tira 2), tumbada | C2 – G2 |
| R3 (tira 3), tumbada | C6 – G6 |
| R4 (tira 4), tumbada | C7 – G7 |
| Borna de datos (4 pines, 2,54 mm), entrada hacia el borde de arriba | T1 **A1**, T2 **A2**, T3 **A3**, T4 **A4** |
| Borna de 5 V (2 pines, 5,08 mm), entrada hacia el borde de abajo | GND **W5**, +5V **W7** |
| C4 100 nF (opcional) | O5 – O7 |
| C3b 100 µF | **− en Q5**, + en Q7 |
| C3a 100 µF | **− en T5**, + en T7 |

Patas del 74AHCT125 en la placa (con la muesca hacia abajo, la pata 1 queda abajo a la derecha):

| Columna 2 | | Columna 5 | |
|---|---|---|---|
| H2 | 8 · 3Y (salida tira 2) | H5 | 7 · GND |
| I2 | 9 · 3A (entrada tira 2) | I5 | 6 · 2Y (salida tira 3) |
| J2 | 10 · 3OE → GND | J5 | 5 · 2A (entrada tira 3) |
| K2 | 11 · 4Y (salida tira 1) | K5 | 4 · 2OE → GND |
| L2 | 12 · 4A (entrada tira 1) | L5 | 3 · 1Y (salida tira 4) |
| M2 | 13 · 4OE → GND | M5 | 2 · 1A (entrada tira 4) |
| N2 | 14 · VCC → 5 V | N5 | 1 · 1OE → GND |

## 5. Cables y pistas por debajo

**Los 4 cables aislados** (por debajo, de la soldadura de un pin a la soldadura del otro):

| Cable | Desde (pin del ESP32) | Hasta (pata del chip) |
|---|---|---|
| Tira 1 | **G8** (pin 32) | **L2** (pata 12, 4A) |
| Tira 2 | **H8** (pin 33) | **I2** (pata 9, 3A) |
| Tira 3 | **K8** (pin 27) | **J5** (pata 5, 2A) |
| Tira 4 | **L8** (pin 14) | **M5** (pata 2, 1A) |

**Pistas** (con hilo o patas cortadas, de agujero en agujero):

| Qué | Pistas |
|---|---|
| Tira 1 | K2–K1 y columna 1 de K1 a G1 (R1) · C1–A1 (borna T1) |
| Tira 2 | H2–G2 (R2) · C2–A2 (borna T2) |
| Tira 3 | I5–I6 y columna 6 de I6 a G6 (R3) · C6–B6, fila B de B6 a B3, B3–A3 (borna T3) |
| Tira 4 | L5–L7 y columna 7 de L7 a G7 (R4) · C7–A7, fila A de A7 a A4 (borna T4) |
| GND bajo el chip | columna 4 de H4 a N4 · H5–H4 · K5–K4 · N5–N4 · J2–J3–J4 · M2–M3–M4 |
| GND al ESP32 y a la borna | fila N de N5 a N8 (GND del ESP32) · columna 5 de N5 a W5 (borna de 5 V, GND) |
| +5 V | columna 2 de N2 a X2 · fila X de X2 a X7 · columna 7 de X7 a O7 · S7–S8 (pin 5V del ESP32) |

Las pistas de la zona del chip (columna 4, J3 y M3) van por debajo, así que se pueden hacer antes o después del zócalo. Solo si pasas un hilo por esos agujeros desde arriba, hazlo antes: con el zócalo puesto quedan tapados por arriba.

**Ojo con el estaño en estos agujeros vecinos:**
- **A7 y B7** (pista de la tira 4) están al lado de **A8 (3V3)** y **B8 (EN)** del ESP32.
- **K7 y L7** (pista de la tira 4) están al lado de **K8 (27)** y **L8 (14)**.
- **N7** (GND) está al lado de **O7** (+5 V).

## 6. Orden de soldadura

1. Pistas de la zona del chip (columna 4 de H a N, J3, M3), si las haces con hilo pasado desde arriba.
2. Zócalo del chip (**muesca hacia abajo**) y zócalos hembra del ESP32 (con el ESP32 pinchado).
3. Resistencias tumbadas y sus pistas hasta la borna de datos.
4. Pistas de GND y +5 V.
5. C3a, C3b (**pata corta / franja = −, en la columna 5**) y C4 si lo tienes.
6. Bornas.
7. Los 4 cables aislados.

## 7. Comprobaciones con el polímetro (sin el chip ni el ESP32 puestos)

**Sin nada enchufado** (continuidad, el modo que pita):

1. **W7 ↔ W5** (+5 V con GND): no debe pitar (un pitido cortito por los condensadores es normal).
2. **GND**: pitan W5, N8, H5, N5, J2, M2 y K5.
3. **+5 V**: pitan W7, S8 y N2.
4. **Cables**: G8↔L2, H8↔I2, K8↔J5, L8↔M5 pitan, y no pitan entre sí.
5. **Resistencias** (en Ω): K2↔borna T1, H2↔T2, I5↔T3 y L5↔T4 marcan ≈ 330.
6. **A8 (3V3) y B8 (EN)** no pitan con nada de la placa.

**Con la fuente enchufada** (V⎓, punta negra en W5), sin el chip ni el ESP32: **5,0–5,1 V** en W7, S8 y N2.

**Primer arranque:**
1. Desenchufa, pon el **74AHCT125** (muesca hacia abajo, pata 1 en N5) y el **ESP32** (USB abajo).
2. Enchufa: **A8 (3V3)** ≈ 3,3 V y **N2** ≈ 5 V.
3. Antes de conectar cada tira, comprueba su cable de datos: pita con **DIN** y **no** con **+12V**.
4. Conecta una tira, escribe `rojo` en el monitor serie y debería ponerse roja entera.

## 8. Notas

- El chip funciona a **5 V** (pata 14), no a 3,3 V: así sus salidas dan 5 V a las tiras y sus entradas
  entienden los 3,3 V del ESP32.
- Las 4 patas OE (1, 4, 10 y 13) van a GND: así las 4 salidas están siempre activas.
- Si se usan menos de 4 tiras, el resto de canales puede quedar sin tira; no pasa nada.
- USB y 5 V a la vez: en la mayoría de los DevKit no pasa nada; si el tuyo no tiene diodo en el USB,
  desconecta la borna de 5 V para programarlo.
- Consumo: las tiras se alimentan desde los empalmes; por la placa pasa menos de 0,5 A.
