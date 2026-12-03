# Placa de puntos para el ESP32 de las luces (5 × 7 cm, ESP32 de 38 pines)

Montaje en una placa de puntos (perfboard) de **5 × 7 cm** con lo que hemos visto hasta ahora: fuente de
12 V, regulador de 12 a 5 V, **ESP32 DevKit de 38 pines** en zócalo, conversor de nivel 74HCT245, hasta
4 tiras WS2811 de 12 V, condensadores, resistencias y fusible.

- Esquema eléctrico: [`esquema_luces.png`](esquema_luces.png) (y `.svg`)
- Placa vista por arriba y por debajo: [`placa_luces.png`](placa_luces.png) (y `.svg`)
- Las imágenes se generan con `python docs/src/placa_luces.py`.

![Esquema eléctrico](esquema_luces.png)

![Placa de puntos](placa_luces.png)

## 1. Idea del montaje

- **Los +12 V y los GND de las tiras van juntos en dos empalmes** (dos Wago o una regleta): en uno, todos
  los +12 V (fuente tras el fusible, las 4 tiras y la entrada del regulador); en el otro, todos los GND
  (fuente, las 4 tiras y el GND del regulador). Es la forma de juntarlos al máximo y, además, así **por
  la placa de puntos no pasan 12 V**: lleva solo 5 V y datos. Ya no hay riesgo de que los 12 V lleguen
  al ESP32 por un cortocircuito en la placa.
- **El regulador va fuera de la placa** (no cabe en 5 × 7 cm junto al ESP32), entre los empalmes y la
  borna J1.
- **El ESP32 va encima, en zócalos hembra**, y el 74HCT245 y las 4 resistencias quedan **debajo de él**.
  La antena del ESP32 sobresale por el borde de arriba de la placa (mejor para el Wi-Fi).
- Cada tira tiene 3 cables: **+12 V → empalme +12 V**, **GND → empalme GND** y **DIN → su borna de J2**.

```
Fuente +12 V ── F1 (5 A) ──┬─ empalme +12 V ─┬─ +12 V tira 1, 2, 3, 4
                           │                 └─ IN+ del regulador
Fuente GND ────────────────┴─ empalme GND ───┬─ GND tira 1, 2, 3, 4
                                             └─ IN− del regulador
Regulador OUT+ (5 V) ── J1 +5V      Regulador OUT− ── J1 GND
J2: T1 → DIN tira 1 · T2 → DIN tira 2 · T3 → DIN tira 3 · T4 → DIN tira 4
```

El firmware no cambia: tira 1 = GPIO 25, tira 2 = GPIO 26, tira 3 = GPIO 27, tira 4 = GPIO 14.

> ⚠️ El chip tiene que ser **74HCT245** o **74AHCT245**, con la **T**. Un **74HC245** sin T, alimentado
> a 5 V, no reconoce los 3,3 V del ESP32 como un «1» fiable.

## 2. Lista de material

| Ref. | Pieza | Cant. | Notas |
|---|---|---|---|
| — | Placa de puntos **5 × 7 cm** (18 × 24 agujeros, paso 2,54 mm) **de pads individuales** | 1 | Si es de tiras (stripboard) el dibujo no vale tal cual |
| F1 | Portafusibles aéreo + fusible **5 A lento** | 1 | En el cable de +12 V, entre la fuente y el empalme |
| — | 2 empalmes: **Wago 221-415** (5 entradas) o una regleta | 2 | Con 4 tiras hay 6 cables por empalme: dos Wago de 5 unidas por un trozo de cable, o una Wago de 3 más una de 5 |
| U1 | Regulador DC-DC (buck) 12 → 5 V, **≥ 1 A** | 1 | El que tienes, fuera de la placa |
| J1 | Borna de tornillo de 2 pines, paso 5,08 mm | 1 | Entrada de 5 V |
| J2 | Borna de tornillo de 4 pines, **paso 2,54 mm** (tipo KF128 / DG308-2.54) | 1 | Datos de las tiras. Si no la encuentras: tira de pines macho de 4 + conector dupont |
| U2 | **74HCT245** (o 74AHCT245), DIP-20 | 1 | |
| — | Zócalo DIP-20 **de perfil bajo** (o sin zócalo) | 1 | Ver el apartado 3 |
| — | Tira de pines hembra 1×19 (o 1×20 cortada) | 2 | Zócalos del ESP32 |
| C3a, C3b | Electrolítico **100 µF, 10 V o más** | 2 | Junto al pin 5V del ESP32 |
| C4 | Cerámico **100 nF** | 1 | Junto al pin 5V del ESP32 |
| R1–R4 | Resistencia **330 Ω** ¼ W (naranja-naranja-marrón) | 4 | |
| — | Hilo fino rígido (o patas cortadas de resistencias) | — | Pistas por debajo |
| — | Cable 1–1,5 mm² | — | Fuente → fusible → empalmes |
| — | Cable 0,5–0,75 mm² | — | Empalmes → tiras y regulador; regulador → J1 |
| — | Cable fino (0,25–0,5 mm²) | — | J2 → DIN de cada tira |
| — | Opcional: electrolítico **100 µF, 16 V o más**, uno por tira | 4 | Soldado entre +12 V y GND en la entrada de cada tira |

## 3. Antes de soldar: comprueba tu ESP32

El dibujo está hecho para el **ESP32 DevKit de 38 pines** (tipo DevKitC), con el USB hacia abajo:

```
          (antena)
   3V3 ●             ● GND
    EN ●             ● D23
    VP ●             ● D22
    VN ●             ● TX
   D34 ●             ● RX
   D35 ●             ● D21
   D32 ●             ● GND
   D33 ●             ● D19
   D25 ● ← tira 1    ● D18
   D26 ● ← tira 2    ● D5
   D27 ● ← tira 3    ● D17
   D14 ● ← tira 4    ● D16
   D12 ●             ● D4
   GND ●             ● D0
   D13 ●             ● D2
   SD2 ●             ● D15
   SD3 ●             ● SD1
   CMD ●             ● SD0
    5V ●             ● CLK
           [USB]
```

1. **Que la serigrafía coincida.** Si no, no sueldes nada y dime qué pone tu placa.
2. **La separación entre las dos filas de pines.** El dibujo supone **10 agujeros (25,4 mm)**: los
   zócalos van en las columnas 4 y 14. Algunas placas de 38 pines son más estrechas (9 agujeros,
   22,86 mm). Pincha los dos zócalos hembra en el ESP32, ponlo sobre la placa y mira si caen en las
   columnas 4 y 14. Si caen en la 4 y la 13, avísame: hay que mover las resistencias.
3. **Que el ESP32 no toque el chip.** El 74HCT245 queda debajo del ESP32. Un zócalo hembra normal mide
   8,5 mm; un 74HCT245 en zócalo de perfil bajo, unos 7–8 mm. Antes de soldar nada, pincha el chip en su
   zócalo, el ESP32 en los suyos y mira si queda hueco. Si toca: suelda el chip sin zócalo (≈ 4,5 mm) o usa
   zócalos hembra más altos para el ESP32.

## 4. Disposición en la placa

Los agujeros se nombran por **fila (A–X, de arriba abajo) y columna (1–18)**, mirando la placa **por
arriba** con J1, J2 y el USB del ESP32 **hacia abajo**. Por debajo la placa se ve **espejada** (en el
dibujo de la derecha ya está así).

### Componentes

| Pieza | Agujeros |
|---|---|
| Zócalo izquierdo del ESP32 | columna **4**, filas **A–S** (3V3 en A4 … 5V en S4) |
| Zócalo derecho del ESP32 | columna **14**, filas **A–S** (GND en A14 … CLK en S14) |
| U2 74HCT245, **muesca hacia arriba** | columna izquierda **5** (H–Q) y derecha **8** (H–Q); **pin 1 = H5** |
| R1 (tira 1) | N13 – R13 (tumbada, a lo largo de la columna) |
| R2 (tira 2) | N12 – R12 |
| R3 (tira 3) | N11 – R11 |
| R4 (tira 4) | N10 – R10 |
| C3a 100 µF | **− en O1**, + en O2 |
| C3b 100 µF | **− en R1**, + en R2 |
| C4 100 nF | T1 – T2 |
| J1 (5 V), entrada hacia el borde de abajo | **GND en W2**, **+5V en W4** |
| J2 (datos), entrada hacia el borde de abajo | **T4 en W15**, **T3 en W16**, **T2 en W17**, **T1 en W18** |

Pines del 74HCT245 (muesca arriba):

| Columna 5 | | Columna 8 | |
|---|---|---|---|
| H5 | 1 DIR → 5 V | H8 | 20 VCC → 5 V |
| I5 | 2 A1 ← GPIO 25 (I4) | I8 | 19 OE → GND |
| J5 | 3 A2 ← GPIO 26 (J4) | J8 | 18 B1 → R1 → tira 1 |
| K5 | 4 A3 ← GPIO 27 (K4) | K8 | 17 B2 → R2 → tira 2 |
| L5 | 5 A4 ← GPIO 14 (L4) | L8 | 16 B3 → R3 → tira 3 |
| M5 | 6 A5 → GND | M8 | 15 B4 → R4 → tira 4 |
| N5 | 7 A6 → GND (y GND del ESP32, N4) | N8 | 14 B5 (libre) |
| O5 | 8 A7 → GND | O8 | 13 B6 (libre) |
| P5 | 9 A8 → GND | P8 | 12 B7 (libre) |
| Q5 | 10 GND | Q8 | 11 B8 (libre) |

Las entradas que no se usan (A5–A8) van a GND: una entrada CMOS al aire puede oscilar y calentar el chip.

### Pistas por debajo (lado de soldadura)

Con hilo fino o patas cortadas de resistencias, de agujero en agujero. Por la placa pasa poca corriente
(< 0,5 A), así que no hace falta cable grueso.

**GND:**

- Columna 5, de M5 a Q5 (A5–A8 y GND del chip).
- Fila N, de N1 a N5 (pasa por el GND del ESP32, N4).
- Columna 1, de N1 a W1, y W1–W2 (J1 GND).
- OE: I8–I9, columna 9 de I9 a G9, y fila G de G9 a G14 (GND derecho del ESP32).

**+5 V:**

- Columna 4, de S4 (pin 5V del ESP32) a W4 (J1 +5V).
- Fila S, de S2 a S6, y columna 6 de S6 a H6 (pasa bajo el chip).
- Fila H, de H5 a H8 (DIR y VCC; bajo el chip).
- Columna 2, de O2 a T2 (condensadores).

**GPIO → 74HCT245** (puentes de estaño entre agujeros vecinos): I4–I5, J4–J5, K4–K5, L4–L5.

**74HCT245 → resistencias → J2:**

| Tira | Hasta la resistencia | Desde la resistencia hasta J2 |
|---|---|---|
| 1 | J8–J13, J13–N13 | R13–T13, T13–T18, T18–W18 |
| 2 | K8–K12, K12–N12 | R12–U12, U12–U17, U17–W17 |
| 3 | L8–L11, L11–N11 | R11–V11, V11–V16, V16–W16 |
| 4 | M8–M10, M10–N10 | R10–W10, W10–W15 |

No hace falta ningún puente de cable por arriba.

### Agujeros vecinos con cuidado

Después de soldar, repasa los huecos entre pads con la punta de un cúter y mira con luz. Sobre todo aquí:

- **P4 (SD2) y Q4 (SD3)** están al lado de P5 y Q5 (GND), y **R4 (CMD)** al lado de S4 (5 V): son pines de
  la memoria del ESP32; si se tocan con algo, **no arranca**.
- M4 (GPIO 12) junto a M5 (GND).
- Las pistas de datos junto a los pines de la derecha del ESP32 (columna 13, filas J–N).

## 5. Orden de soldadura

1. Pistas que quedan **bajo el chip** (columna 6 de H6 a S6, fila H de H5 a H8, columna 9/fila G del OE).
2. Zócalo (o chip) U2 con la muesca hacia arriba, y los dos zócalos hembra del ESP32 (con el ESP32
   pinchado para que queden a la distancia justa: suelda primero un pin de cada extremo).
3. Resistencias tumbadas (R1–R4) y sus pistas hasta J2.
4. Puentes GPIO → chip (I4–I5 … L4–L5) y las pistas de GND y 5 V.
5. C4, C3a y C3b (**polaridad**: la pata corta y la franja son el −, en la columna 1).
6. J1 y J2.
7. Fuera de la placa: fusible, empalmes, regulador (**ajustado antes**, apartado 6) y tiras.

## 6. Comprobaciones con el polímetro (sin ESP32 ni 74HCT245 puestos)

**Sin nada enchufado** (polímetro en continuidad):

1. **J1: +5V ↔ GND** no debe pitar.
2. **GND**: pita entre J1 GND (W2), N4, A14, G14, Q5 (zócalo del chip) e I8 (OE).
3. **+5 V**: pita entre J1 +5V (W4), S4, H5 (DIR) y H8 (VCC).
4. **Entradas**: pita I4↔I5, J4↔J5, K4↔K5, L4↔L5, y **no** entre ellas ni con GND o 5 V.
5. **Salidas**: entre J8 y el borne T1 de J2 debe marcar **≈ 330 Ω** (igual K8↔T2, L8↔T3, M8↔T4).
6. **P4, Q4, R4** (SD2, SD3, CMD) no deben pitar con nada.

**Regulador, antes de conectarlo a J1:** enchufa la fuente con el regulador conectado solo a los empalmes y
mide su salida. Si es ajustable, gira el potenciómetro hasta **5,0–5,1 V** (alguno sale de fábrica a 12 V
o más y quemaría el ESP32 y el chip).

**Con el regulador conectado a J1** (punta negra en J1 GND):

1. **5,0–5,1 V** en S4, H5 y H8; **0 V** en I8 (OE) y Q5.
2. En los empalmes: **≈ 12 V** entre +12 V y GND.

**Primer arranque:**

1. Desenchufa, pon el **74HCT245** (muesca arriba) y vuelve a medir 5 V en H8.
2. Desenchufa, pon el **ESP32** (USB abajo, 3V3 en A4) y enchufa: entre **3V3 (A4) y GND** debe haber
   **3,25–3,35 V**. Si marca menos de 3,2 V, el regulador de ese ESP32 está mal.
3. En el monitor serie no debe salir «Brownout detector was triggered».
4. Desenchufa, conecta las tiras (+12 V y GND a los empalmes, DIN a J2) y prueba con `rojo`, `verde`,
   `azul` e `info` en el monitor serie.

**Para medir sin provocar chispas:** mide en las bornas o en agujeros libres de la placa, nunca entre dos
pines vecinos del ESP32; si puedes, sujeta la punta negra con una pinza de cocodrilo a un GND y mueve solo
la roja.

## 7. Notas

- **USB y 5 V a la vez:** en la mayoría de los DevKit el USB entra por un diodo, así que puedes programar
  con la placa alimentada. Si el tuyo no lo tiene, desconecta J1 (o la fuente) para programarlo.
- **Condensadores:** en el lado de 5 V basta con 10 V o más. Los de las tiras (opcionales, en la entrada
  de cada tira) tienen que ser de **16 V o más**: uno de 10 V en 12 V puede reventar.
- **Mientras no tengas el 74HCT245** puedes probar con el módulo IIC sin cambiar la placa, con cables
  dupont al zócalo vacío: LV → 3V3 (un cable soldado por debajo en A4, porque ese agujero lo ocupa el zócalo del ESP32), HV → H8 (5 V), GND → Q5, LV1–LV4 ← I5, J5, K5, L5 y HV1–HV4 →
  J8, K8, L8, M8 (LV1↔HV1 = tira 1, etc.).
- Al arrancar, el GPIO 14 puede dar unos pulsos: la tira 4 puede parpadear un instante. No pasa nada.
- Consumo: cada tira de 70 cm gasta como mucho ≈ 0,9 A a 12 V en blanco al 100 % (4 tiras ≈ 3,5 A); esa
  corriente va de los empalmes a las tiras, nunca por la placa.
