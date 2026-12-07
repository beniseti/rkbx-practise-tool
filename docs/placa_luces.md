# Placa de puntos para el ESP32 de las luces (5 × 7 cm, ESP32 de 38 pines, conversor IIC)

Placa sencilla de **5 × 7 cm** con el **ESP32 DevKit de 38 pines** y el **conversor de nivel IIC** (BSS138,
4 canales) que ya funciona. Las tiras van fuera: **de esta placa solo salen los datos**. Nada queda debajo
de otra pieza y no hay cables por arriba.

- Esquema eléctrico: [`esquema_luces.png`](esquema_luces.png) (y `.svg`)
- Placa vista por arriba y por debajo: [`placa_luces.png`](placa_luces.png) (y `.svg`)
- Las imágenes se generan con `python docs/src/placa_luces.py`.

![Esquema eléctrico](esquema_luces.png)

![Placa de puntos](placa_luces.png)

## 1. Idea del montaje

```
Fuente +12 V ── F1 (5 A) ── empalme +12 V ─┬─ +12 V de las tiras 1, 2, 3, 4
                                           └─ IN+ del regulador
Fuente GND ──────────────── empalme GND ───┬─ GND de las tiras 1, 2, 3, 4
                                           └─ IN− del regulador
Regulador OUT+ (5 V) ── J1 +5V          Regulador OUT− ── J1 GND

Placa: J2a T1 → DIN tira 1 · J2a T2 → DIN tira 2 · J2b T3 → DIN tira 3 · J2b T4 → DIN tira 4
```

- Los **+12 V y GND de las tiras** se juntan en **dos empalmes** (Wago o regleta) **fuera de la placa**.
- El **regulador** va también fuera; por **J1** entran a la placa solo los **5 V**.
- Por **J2a y J2b** salen los **datos** de las 4 tiras. Por la placa no pasan 12 V.

### Tiras en otros pines: cámbialo en la app

Para que el módulo IIC quede en línea con los pines del ESP32 sin cruces, las tiras van en:

| Tira | GPIO | Borna |
|---|---|---|
| 1 | **32** | J2a T1 |
| 2 | **33** | J2a T2 |
| 3 | 27 | J2b T3 |
| 4 | 14 | J2b T4 |

En la app: **Luces → Mis tiras…**, elige el pin de cada tira (tira 1 = 32, tira 2 = 33, tira 3 = 27,
tira 4 = 14) y pulsa **Guardar** (el ESP32 se reinicia). No hay que tocar el firmware.

## 2. Lista de material

| Ref. | Pieza | Cant. | Notas |
|---|---|---|---|
| — | Placa de puntos **5 × 7 cm** (18 × 24 agujeros) **de pads individuales** | 1 | |
| — | Tira de pines hembra 1×19 (o 1×20 cortada) | 2 | Zócalos del ESP32 |
| — | Módulo conversor de nivel **IIC / I2C de 4 canales** (el que ya tienes) | 1 | Con sus pines macho soldados |
| R1–R4 | Resistencia **330 Ω** ¼ W (naranja-naranja-marrón) | 4 | De pie |
| C3a, C3b | Electrolítico **100 µF, 10 V o más** | 2 | |
| C4 | Cerámico **100 nF** | 1 | Opcional: sin él funciona; si lo consigues, ponlo |
| J1 | Borna de tornillo 2 pines, paso 5,08 mm | 1 | Entrada de 5 V |
| J2a, J2b | Borna de tornillo 2 pines, **paso 2,54 mm** | 2 | Datos. Si no tienes: pines macho + conector dupont |
| F1 | Portafusibles aéreo + fusible **5 A lento** | 1 | Fuera de la placa |
| — | 2 empalmes (Wago 221 o regleta) | 2 | Fuera de la placa |
| — | Regulador DC-DC 12 → 5 V, ≥ 1 A (el que tienes) | 1 | Fuera de la placa |
| — | Hilo fino rígido o patas cortadas de resistencias | — | Pistas por debajo |

## 3. Antes de soldar: comprueba dos cosas

1. **El ESP32.** El dibujo es para el DevKit de 38 pines con esta serigrafía (USB hacia abajo):
   izquierda `3V3 EN VP VN D34 D35 D32 D33 D25 D26 D27 D14 D12 GND D13 SD2 SD3 CMD 5V`, derecha
   `GND D23 D22 TX RX D21 GND D19 D18 D5 D17 D16 D4 D0 D2 D15 SD1 SD0 CLK`. Las dos filas de pines
   tienen que caer en las **columnas 8 y 18** (10 agujeros, 25,4 mm): pincha los zócalos en el ESP32 y
   ponlo sobre la placa para verlo.
2. **El módulo IIC.** Tiene que tener los pines en dos filas de 6, en este orden:
   `HV1 HV2 HV GND HV3 HV4` y, enfrente, `LV1 LV2 LV GND LV3 LV4`, con **3 agujeros libres entre las dos
   filas** (10,16 mm). Ponlo sobre la placa: la fila LV en la columna 6 y la HV en la columna 2.

**Ojo (visto en real):** hay módulos con el orden al revés (`HV4 HV3 GND HV HV2 HV1`). Montado así, los
canales funcionan igual (cada fila entra y sale por la misma), pero **GND queda en la fila I y HV/LV en la J**:
hay que cambiar la alimentación del módulo: 5 V a **J2** (puente J1–J2), GND a **I2** (I2–I3–J3), 3,3 V a **J6**
(I5–J5–J6), y sin puentes I1–I2, J2–J3 ni I5–I6.

Si algo no coincide, no sueldes y dime qué ves.

## 4. Dónde va cada pieza

Agujero = **fila (A–X, de arriba abajo) + columna (1–18)**, mirando la placa **por arriba** con el USB del
ESP32 hacia abajo. Por debajo se ve espejada (el dibujo de la derecha ya lo está).

| Pieza | Agujeros |
|---|---|
| Zócalo izquierdo del ESP32 | columna **8**, filas A–S (3V3 en A8 … 5V en S8) |
| Zócalo derecho del ESP32 | columna **18**, filas A–S |
| Módulo IIC, fila **LV** | columna **6**: LV1 G6, LV2 H6, LV I6, GND J6, LV3 K6, LV4 L6 |
| Módulo IIC, fila **HV** | columna **2**: HV1 G2, HV2 H2, HV I2, GND J2, HV3 K2, HV4 L2 |
| R1 (de pie) | C2 – E2 |
| R2 (de pie) | C3 – E3 |
| R4 (de pie) | O2 – Q2 |
| R3 (de pie) | O3 – Q3 |
| J2a (datos tiras 1 y 2) | T1 en **A2**, T2 en **A3** (entrada de cables hacia el borde de arriba) |
| J2b (datos tiras 3 y 4) | T4 en **V2**, T3 en **V3** (entrada hacia el borde de abajo) |
| J1 (5 V) | GND en **W5**, +5V en **W7** (entrada hacia el borde de abajo) |
| C4 100 nF (opcional) | O5 – O7 (si no lo pones, deja los agujeros vacíos) |
| C3b 100 µF | **− en Q5**, + en Q7 |
| C3a 100 µF | **− en T5**, + en T7 |

Las resistencias de pie: el cuerpo encima de un agujero y la otra pata doblada hacia abajo al otro.
R1 y R2 (y R3 y R4) con los cuerpos en agujeros distintos (C2 y E3; O2 y Q3) para que no se toquen.

## 5. Pistas por debajo

Con hilo fino o patas cortadas, de agujero en agujero:

| Qué | Pistas |
|---|---|
| GPIO → LV | G6–G8 (GPIO 32), H6–H8 (GPIO 33), K6–K8 (GPIO 27), L6–L8 (GPIO 14). **I7 y J7 quedan vacíos** |
| 3,3 V → LV | I6–I5, columna 5 de I5 a A5, A5–A8 (3V3 del ESP32) |
| Tira 1 | G2–E2 (R1) · C2–A2 (J2a T1) |
| Tira 2 | H2–H3, H3–E3 (R2) · C3–A3 (J2a T2) |
| Tira 3 | K2–K3, K3–O3 (R3) · Q3–V3 (J2b T3) |
| Tira 4 | L2–O2 (R4) · Q2–V2 (J2b T4) |
| GND | J2–J4, J4–N4, N4–N8 (GND del ESP32) · N5–W5 (J1 GND) |
| +5 V | I2–I1, columna 1 de I1 a X1, fila X de X1 a X7, columna 7 de X7 a O7 · S7–S8 (5V del ESP32) |

## 6. Orden de soldadura

1. Zócalos hembra del ESP32 (con el ESP32 pinchado; suelda primero un pin de cada extremo).
2. Módulo IIC (fila LV en la columna 6, HV en la columna 2).
3. Resistencias, C4, C3a y C3b (**polaridad**: la pata corta y la franja son el −, en la columna 5).
4. J1, J2a y J2b.
5. Las pistas de la tabla anterior.

Repasa con luz los huecos entre pads. Ojo sobre todo a: **I7 y J7** (entre el módulo y el ESP32 deben
quedar sin estaño), la columna 1 (+5 V) junto a la columna 2 (datos y pines HV), y la columna 5 (3,3 V
arriba, GND abajo) junto a los pines LV.

## 7. Comprobaciones con el polímetro (sin el ESP32 puesto)

**Sin nada enchufado** (continuidad):

1. **J1 +5V ↔ GND**: no debe pitar.
2. **GND**: pita entre J1 GND (W5), N8 y J2 (GND del módulo).
3. **+5 V**: pita entre J1 +5V (W7), S8 e I2 (HV del módulo).
4. **3,3 V**: pita entre A8 e I6 (LV del módulo). No debe pitar con +5 V ni con GND.
5. **GPIO**: pita G8↔G6, H8↔H6, K8↔K6, L8↔L6.
6. **Datos**: entre HV1 (G2) y J2a T1 hay **≈ 330 Ω** (igual H2↔T2, K2↔T3, L2↔T4).

**Regulador, antes de conectarlo a J1:** con la fuente enchufada, mide su salida y ajústala a
**5,0–5,1 V**.

**Con el regulador en J1** (sin el ESP32): **5,0–5,1 V** en S8 e I2; 0 V en N8.

**Primer arranque:** desenchufa, pon el ESP32 (USB abajo, 3V3 en A8) y enchufa. Entre A8 (3V3) y N8 (GND),
**3,25–3,35 V**. En el monitor serie no debe salir «Brownout». Cambia los pines en la app (apartado 1),
conecta las tiras y prueba con `rojo`, `verde` y `azul` desde el monitor serie.

Para medir sin chispas: en las bornas o en agujeros libres, nunca entre dos pines vecinos del ESP32.

## 8. Notas

- **USB y 5 V a la vez:** en la mayoría de los DevKit el USB entra por un diodo y no pasa nada. Si el tuyo
  no lo tiene, desconecta J1 para programarlo.
- El GND del lado LV del módulo (J6) no hace falta conectarlo: dentro del módulo está unido al GND del lado
  HV (J2).
- Condensador opcional en cada tira: 100 µF de **16 V o más** entre su +12 V y GND, en la entrada.
- Consumo: 4 tiras de 70 cm ≈ 3,5 A como mucho, siempre de los empalmes a las tiras; por la placa pasa
  menos de 0,5 A.
