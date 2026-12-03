# Placa de puntos para el ESP32 de las luces

Montaje completo en una placa de puntos (perfboard) con lo que hemos visto hasta ahora: fuente de
12 V, regulador de 12 a 5 V, ESP32 DevKit en zócalo, conversor de nivel, hasta 4 tiras WS2811 de 12 V,
condensadores, resistencias y fusible.

- Esquema eléctrico: [`esquema_luces.png`](esquema_luces.png) (y `.svg`)
- Disposición en la placa, vista por arriba y por debajo: [`placa_luces.png`](placa_luces.png) (y `.svg`)
- Las imágenes se generan con `python docs/src/placa_luces.py` (el PNG se obtiene del SVG en el navegador).

![Esquema eléctrico](esquema_luces.png)

![Placa de puntos](placa_luces.png)

## 1. Qué cambia respecto al montaje actual

| Antes | Ahora | Por qué |
|---|---|---|
| Módulo IIC/I2C bidireccional (BSS138) | **74HCT245** en zócalo DIP-20 | El BSS138 es lento para los 800 kHz de la WS2811. El 74HCT245 tiene las 8 entradas en un lado y las 8 salidas en el otro, así que en una placa de puntos casi no hacen falta cruces (el 74AHCT125 que te recomendé antes también vale, pero alterna entradas, salidas y OE en cada lado y necesita muchos más puentes) |
| Datos directos a la tira | **330 Ω** en serie en cada línea, junto al chip | Amortiguan los rebotes del cable y protegen la entrada de la tira |
| Cables sueltos | **Bornas de tornillo**: una de 2 pines para los 12 V y una de 3 pines por tira | Se puede desmontar una tira sin soldar |
| ESP32 soldado o en protoboard | **Zócalos hembra** | El ESP32 se cambia sin soldador (vas a cambiar el actual) |
| Sin protección | **Fusible de 5 A** en el cable de 12 V | Una fuente de 150 W da más de 12 A en un cortocircuito (como el que estropeó una tira) |
| Condensador del ESP32 «si acaso» | **C3a + C3b (2 × 100 µF) + C4 de 100 nF** pegados al pin VIN | Contra el «Brownout detector was triggered» |

> ⚠️ El chip tiene que ser **74HCT245** o **74AHCT245**, con la **T**. Un **74HC245** sin T,
> alimentado a 5 V, no reconoce los 3,3 V del ESP32 como un «1» fiable.

El firmware no cambia: las tiras siguen en los GPIO 25, 26, 27 y 14 (4.ª tira opcional), con FastLED.

## 2. Lista de material

| Ref. | Pieza | Cantidad | Notas |
|---|---|---|---|
| — | Placa de puntos de 7 × 9 cm (30 × 24 agujeros, paso 2,54 mm), **de pads individuales** | 1 | Si es de tiras (stripboard) el dibujo no vale tal cual |
| F1 | Portafusibles aéreo + fusible **5 A lento** (5×20 o de cuchilla) | 1 | En el cable de +12 V, entre la fuente y J1 |
| J1 | Borna de tornillo de 2 pines, paso 5,08 mm | 1 | Entrada de 12 V |
| J2–J5 | Borna de tornillo de 3 pines, paso 5,08 mm | 3 (o 4) | Una por tira: +12 V · DATA · GND |
| U1 | Regulador DC-DC (buck) de 12 a 5 V, **≥ 1 A** (mejor 2–3 A) | 1 | El que ya tienes, si da 5,0 V y aguanta 1 A. Si es grande (tipo LM2596), móntalo fuera de la placa con 4 cables cortos |
| U2 | **74HCT245** (o 74AHCT245), DIP-20 | 1 | |
| — | Zócalo DIP-20 | 1 | Para no soldar el chip |
| — | Tira de pines hembra 1×15 (o 1×40 cortada) | 2 | Zócalo del ESP32 |
| C1a, C1b | Electrolítico **100 µF, 16 V o más** (mejor 25 V) | 2 | Entrada de 12 V de las tiras, en paralelo. **Uno de 10 V aquí no vale** |
| C3a, C3b | Electrolítico **100 µF, 10 V o más** | 2 | Junto al VIN del ESP32, en paralelo |
| C4 | Cerámico **100 nF** | 1 | Junto al VIN del ESP32 |
| R1–R4 | Resistencia **330 Ω** de ¼ W (naranja-naranja-marrón) | 3 (o 4) | |
| — | Cable rígido desnudo de 0,8–1 mm, o hilo de 0,75 mm² pelado | ~50 cm | Pistas de +12 V y GND por debajo |
| W1–W4 | Cable fino aislado (tipo wrapping o de red) | ~40 cm | Datos y puentes por arriba |
| — | Cable de 1–1,5 mm² (rojo/negro) | — | Fuente → fusible → J1 |
| — | Cable de 3 hilos de 0,5–0,75 mm² | — | Bornas → tiras (lo más corto posible) |
| ESP32 | ESP32-WROOM-32D **DevKit V1 de 30 pines** | 1 | El dibujo está hecho para la de 30 pines (ver el apartado 3) |

## 3. Antes de empezar: comprueba tu ESP32

La disposición está hecha para el **ESP32 DevKit V1 de 30 pines** (el más común con la WROOM-32D),
con el USB hacia abajo:

```
          (antena)
   EN  ●           ● D23
   VP  ●           ● D22
   VN  ●           ● TX0
  D34  ●           ● RX0
  D35  ●           ● D21
  D32  ●           ● D19
  D33  ●           ● D18
  D25  ●  ← tira 1 ● D5
  D26  ●  ← tira 2 ● TX2
  D27  ●  ← tira 3 ● RX2
  D14  ●  ← tira 4 ● D4
  D12  ●           ● D2
  D13  ●           ● D15
  GND  ●           ● GND
  VIN  ●           ● 3V3
           [USB]
```

- Si la serigrafía de tu placa **no coincide** (p. ej. es de 38 pines), no sueldes nada: dime cuál
  tienes y adapto el dibujo.
- La separación entre las dos filas de pines suele ser de **10 agujeros (25,4 mm)**, pero mídela.
  Truco: pincha los dos zócalos hembra en el ESP32, coloca el conjunto en la placa y suelda primero
  un pin de cada extremo. Así quedan a la distancia justa.

## 4. Disposición en la placa

Los agujeros se nombran por **fila (A–X, de arriba abajo) y columna (1–30)**, mirando la placa
**por arriba** con las bornas de las tiras en el borde superior. Por debajo la placa se ve
**espejada**: la columna 1 queda a la derecha (en el dibujo de la derecha ya está así).

Reglas de la placa:

- **Zona de 12 V** (fondo rojizo): filas A–E y la esquina superior izquierda (J1, C1, entrada del
  regulador). Por debajo de la fila H **no hay 12 V**. La pista de GND de la fila H hace de
  barrera entre los 12 V y la parte lógica.
- **Por debajo** (lado de soldadura): las pistas de +12 V, GND y +5 V, con **cable desnudo** de
  0,8–1 mm soldado a lo largo de los pads (un cordón de estaño no aguanta los 3–4 A de las tiras).
- **Por arriba** (lado de componentes): los 4 cables de datos W1–W4, **aislados**, que pasan por
  encima de la pista de 12 V.
- Bajo el zócalo de U2 pasan dos pistas finas (se sueldan antes de poner el zócalo).

### Componentes

| Pieza | Agujeros |
|---|---|
| J1 (12 V IN), entrada hacia el borde izquierdo | +12 V en **G3**, GND en **I3** |
| J2 tira 1 | +12 **B6**, DATA **B8**, GND **B10** |
| J3 tira 2 | +12 **B12**, DATA **B14**, GND **B16** |
| J4 tira 3 | +12 **B18**, DATA **B20**, GND **B22** |
| J5 tira 4 (opcional) | +12 **B24**, DATA **B26**, GND **B28** |
| C1a 100 µF | **+ en F14**, − en H14 |
| C1b 100 µF | **+ en F11**, − en H11 |
| U1 regulador (4 cables cortos o pines) | IN+ **G7**, IN− **I5**, OUT+ **L5**, OUT− **N4** |
| Zócalo DIP-20 de U2, **muesca hacia abajo** (fila T) | columna izquierda **13** (K–T), columna derecha **16** (K–T); **pin 1 = T16** |
| R1–R4 330 Ω (tumbadas) | R1 O8–O12 · R2 P8–P12 · R3 Q8–Q12 · R4 R8–R12 |
| C3a 100 µF | **+ en U11**, − en W11 |
| C3b 100 µF | **+ en U8**, − en W8 |
| C4 100 nF | U16 – W16 |
| Zócalo izquierdo del ESP32 | columna **18**, filas **I–W** (EN en I18 … VIN en W18) |
| Zócalo derecho del ESP32 | columna **28**, filas **I–W** (D23 en I28 … 3V3 en W28) |

Pines del 74HCT245 en la placa (girado 180°, muesca abajo):

| Columna 13 (izquierda) | | Columna 16 (derecha) | |
|---|---|---|---|
| K13 | 11 B8 (libre) | K16 | 10 GND |
| L13 | 12 B7 (libre) | L16 | 9 A8 → GND |
| M13 | 13 B6 (libre) | M16 | 8 A7 → GND |
| N13 | 14 B5 (libre) | N16 | 7 A6 → GND |
| O13 | 15 B4 → R1 → tira 1 | O16 | 6 A5 → GND |
| P13 | 16 B3 → R2 → tira 2 | P16 | 5 A4 ← GPIO 25 |
| Q13 | 17 B2 → R3 → tira 3 | Q16 | 4 A3 ← GPIO 26 |
| R13 | 18 B1 → R4 → tira 4 | R16 | 3 A2 ← GPIO 27 |
| S13 | 19 OE → GND | S16 | 2 A1 ← GPIO 14 |
| T13 | 20 VCC → 5 V | T16 | 1 DIR → 5 V |

Las entradas que no se usan (A5–A8) van a GND: una entrada CMOS al aire puede oscilar y calentar el chip.
Si solo montas 3 tiras, A1 queda conectada al GPIO 14 igualmente (no molesta).

### Pistas por debajo (lado de soldadura)

**+12 V** (cable desnudo grueso):

- Fila **E**, de la columna 3 a la 24.
- Bajadas desde las bornas: B6–E6, B12–E12, B18–E18, B24–E24.
- J1: E3–G3 · regulador: E7–G7 · C1a: E14–F14 · C1b: E11–F11.

**GND** (cable desnudo grueso):

- Fila **A**, de la columna 10 a la 30 (subidas B10–A10, B16–A16, B22–A22, B28–A28).
- Columna **30** entera (A30–X30), fila **X** de la columna 3 a la 30, columna **3** de I3 a X3.
- I3–I5 (regulador IN−), N3–N4 (regulador OUT−).
- Fila **H** de la columna 11 a la 30 (C1a−, C1b− y barrera), y columna 16 de H16 a O16 (GND y A8–A5 del chip).
- Bajo el zócalo: S13–S14, S14–K14, K14–K16 (OE a GND).
- Fila **V** de la columna 18 a la 30 (los dos GND del ESP32; pasa por debajo del ESP32).
- C3a y C3b: W8–W11 y W11–X11 · C4: W16–X16.

**+5 V**:

- L5–U5 (columna 5), fila **U** de la columna 5 a la 17, U17–W17, W17–W18 (VIN del ESP32).
- T13–U13 (VCC) y, bajo el zócalo, T13–T16 (DIR).

**Señales**:

- GPIO → entradas: P16–P18 (GPIO 25), Q16–Q18 (26), R16–R18 (27), S16–S18 (14).
- Salidas → resistencias: O12–O13, P12–P13, Q12–Q13, R12–R13.
- Resistencias → puentes: O7–O8, P7–P8, Q7–Q8, R7–R8.
- DATA de las bornas → agujero del puente: B8–D8, B14–D14, B20–D20, B26–D26.

### Puentes por arriba (cable aislado)

| Puente | Desde | Hasta | Lleva |
|---|---|---|---|
| W1 | O7 | D8 | Datos tira 1 (GPIO 25) |
| W2 | P7 | D14 | Datos tira 2 (GPIO 26) |
| W3 | Q7 | D20 | Datos tira 3 (GPIO 27) |
| W4 | R7 | D26 | Datos tira 4 (GPIO 14) |

### Fuera de la placa

```
Fuente +12 V ── F1 (5 A) ── J1 +12          Fuente GND ── J1 GND
Borna Jn: +12 → +12 V de la tira · DATA → DIN de la tira (extremo de la flecha) · GND → GND de la tira
```

- Cable de la fuente a J1: 1–1,5 mm². Cables a las tiras: 0,5–0,75 mm², lo más cortos posible
  (los datos, a ser posible por debajo de 1–2 m).
- Si alguna tira es larga (más de 1 m), añade también 12 V y GND por su otro extremo, directamente desde la fuente.

## 5. Orden de soldadura

1. Pistas que quedan **bajo el zócalo de U2** (S13–S14–K14–K16 y T13–T16).
2. Zócalo DIP-20 (muesca hacia la fila T) y zócalos hembra del ESP32 (con el truco del apartado 3).
3. Bornas J1–J5.
4. Pistas gruesas de GND y +12 V con cable desnudo.
5. Pistas de +5 V y de señal.
6. Resistencias, C4, C1a/C1b y C3a/C3b (**fíjate en la polaridad**: la pata corta y la franja son el −).
7. Puentes W1–W4.
8. Regulador U1, **ajustado antes** (apartado 6, paso 3).

Después de soldar, repasa los huecos entre pads con la punta de un cúter o con un cepillo y alcohol
isopropílico: los cortocircuitos entre pads vecinos son el fallo típico. Ojo con estos sitios, donde
hay redes distintas en agujeros contiguos: **B12/A12, B18/A18 y B24/A24 (+12 V junto a la pista de GND de la fila A)**,
D8/E8 (datos junto a los 12 V), V18/U17–W17 (GND junto a 5 V) y N4/N5 (GND junto a 5 V).

## 6. Comprobaciones con el polímetro (sin ESP32 ni 74HCT245 puestos)

**Sin la fuente enchufada** (polímetro en continuidad / Ω):

1. **+12 V ↔ GND** (J1): no debe pitar. Con los condensadores la lectura sube poco a poco: es normal.
2. **+5 V ↔ GND** (W18 ↔ V18) y **+12 V ↔ +5 V**: no deben pitar.
3. **DATA de cada borna ↔ +12 V y ↔ GND**: no deben pitar.
4. **GND**: pita entre J1 GND, los GND de las 4 bornas, V18, V28, K16 y S13.
5. **+5 V**: pita entre W18 (VIN), T13 (VCC) y T16 (DIR).
6. **Entradas**: pita P18↔P16, Q18↔Q16, R18↔R16, S18↔S16 (y no entre ellas).
7. **Salidas**: entre O13 y la DATA de J2 debe marcar **≈ 330 Ω** (igual P13↔J3, Q13↔J4, R13↔J5).
8. Entre agujeros vecinos de redes distintas (lista del apartado 5): no debe pitar.

**Con la fuente enchufada** (polímetro en V continua, punta negra siempre en un GND de borna):

1. Fuente sola: **≈ 12 V** en J1 y en el +12 de cada borna.
2. **Ajusta el regulador antes de conectarlo a la placa** (si es ajustable): con su salida al aire, gira
   el potenciómetro hasta **5,0–5,1 V**. Un LM2596 nuevo puede salir de fábrica a 12 V o más y
   quemaría el ESP32 y el chip.
3. Regulador conectado: **5,0–5,1 V** en W18 (VIN), T13 (VCC) y T16 (DIR); **0 V** en S13 (OE) y K16 (GND).
4. **0 V** en los agujeros del zócalo del ESP32 que no son VIN (no debe llegar nada de 12 V ni de 5 V a los GPIO).

**Primer arranque:**

1. Desenchufa, pon el **74HCT245** (muesca hacia la fila T) y vuelve a medir 5 V en T13.
2. Desenchufa, pon el **ESP32** (USB hacia abajo, EN en I18) y enchufa: entre **3V3 (W28) y GND** debe
   haber **3,25–3,35 V**. Si marca menos de 3,2 V, el regulador de ese ESP32 está mal (como el actual).
3. Abre el monitor serie: no debe salir «Brownout detector was triggered».
4. Desenchufa, conecta las tiras a las bornas y prueba con las órdenes del monitor serie `rojo`,
   `verde`, `azul` e `info`.

**Para medir sin provocar chispas:** mide siempre en las bornas o en los agujeros libres de la placa,
nunca entre dos pines vecinos del ESP32; si puedes, sujeta la punta negra con una pinza de cocodrilo a
un GND y usa solo la roja. Así una punta que resbala no cortocircuita nada (probablemente es lo que dañó
el regulador del ESP32 actual).

## 7. Notas

- **Condensadores de 100 µF en lugar de 1000 µF:** con tiras cortas (70 cm, ~14 píxeles cada una)
  2 × 100 µF en los 12 V es suficiente; lo importante es que estén cerca de las bornas. En el VIN del
  ESP32, 2 × 100 µF + 100 nF también vale: el «brownout» venía sobre todo del regulador dañado del
  ESP32 actual. Mira la tensión impresa en cada condensador: en los 12 V tiene que poner **16 V o más**
  (si solo tienes de 10 V, úsalos todos en el lado de 5 V y deja los 12 V sin condensador hasta tener
  uno adecuado). Si más adelante consigues uno de 1000 µF, ponlo en C1a y quita C1b.

- **USB y 5 V a la vez:** en la mayoría de los DevKit el USB entra por un diodo, así que puedes programar
  con la placa alimentada. Si tu placa no tiene ese diodo junto al USB, desenchufa la fuente (o quita el
  ESP32) para programarlo.
- **Mientras no tengas el 74HCT245** puedes seguir con el módulo IIC sin cambiar la placa, conectándolo
  con cables dupont al zócalo vacío: LV → 3V3 (W28), HV → T13 (5 V), GND → K16, LV1–LV4 ← P16, Q16, R16, S16
  (entradas), HV1–HV4 → O13, P13, Q13, R13 (salidas; la correspondencia es: LV en P16 ↔ HV en O13, Q16 ↔ P13,
  R16 ↔ Q13, S16 ↔ R13).
- Al arrancar, el GPIO 14 del ESP32 puede dar unos pulsos: la tira 4 puede parpadear un instante al encender.
  No pasa nada.
- La antena del ESP32 queda cerca de las bornas; para mejor Wi-Fi deja sin estaño ni cobre los
  agujeros que hay justo debajo (filas F–G, columnas 20–25: ya están libres).
- Consumo: cada tira de 70 cm gasta como mucho ≈ 0,9 A a 12 V en blanco al 100 % (4 tiras ≈ 3,5 A),
  por eso el fusible es de 5 A y las pistas de 12 V y GND son de cable grueso.
