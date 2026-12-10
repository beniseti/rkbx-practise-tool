# PCB de las luces (para encargar)

La misma electrónica que la placa de puntos que ya funciona ([placa_luces.md](placa_luces.md)), pero en una PCB de verdad
de **90 × 70 mm**, 2 caras, para encargarla a JLCPCB, PCBWay o similar. Solo hay que soldar los componentes en su sitio.

- **Archivo para el fabricante:** [`pcb/mixreplay_luces_gerbers.zip`](pcb/mixreplay_luces_gerbers.zip)
- Vista de la cara de arriba: [`pcb/pcb_luces_top.png`](pcb/pcb_luces_top.png) · cara de abajo: [`pcb/pcb_luces_bottom.png`](pcb/pcb_luces_bottom.png)
- Se genera con `python docs/src/pcb_luces.py` (comprueba separaciones y que todo el GND quede unido antes de escribir los archivos).

![Cara de arriba](pcb/pcb_luces_top.png)

## Qué cambia respecto a la placa de puntos

| | Placa de puntos | PCB |
|---|---|---|
| 12 V | Fuera (empalmes Wago y fusible aparte) | **Entran en la placa** por la borna «12V IN», pasan por un fusible rearmable y se reparten a las 4 tiras |
| Tiras | Solo salía el cable de datos | **Una borna de 3 tornillos por tira: +12 · DAT · GND**. Ahí se atornilla la pareja del JST-SM de cada tira (cable rojo +12, verde/blanco datos, blanco/negro GND: compruébalo en tu tira) |
| 5 V | Regulador fuera, borna de 5 V | Regulador **R-78E5.0-1.0 soldado en la placa** (sale de los mismos 12 V) |
| GND | Cables | Toda la cara de abajo es GND (plano de masa) |

Pines de las tiras **igual que en la app** (Luces → Mis tiras): tira 1 = GPIO 32, tira 2 = 33, tira 3 = 27, tira 4 = 14.
En la placa las bornas van, de izquierda a derecha: 12V IN · TIRA 4 · TIRA 3 · TIRA 2 · TIRA 1 (así ninguna pista se cruza).

En la serigrafía hay un **código QR a https://mixreplay.com** (abajo a la izquierda, 22 × 22 mm con su margen blanco). Se ha
comprobado que se lee desde el propio archivo de serigrafía. Se ve mejor con máscara verde, negra, azul o roja (la tinta es blanca):
con máscara blanca no se vería.

## Fuente de alimentación de 12 V

Consumo (tiras WS2811 de 12 V, 60 LED/m, unos 14,4 W/m en blanco a tope):

| | Corriente a 12 V |
|---|---|
| 1 tira de 70 cm en blanco a tope | ≈ 0,85 A |
| 4 tiras en blanco a tope | ≈ 3,4 A |
| ESP32 + regulador | ≈ 0,1-0,2 A |
| **Total, peor caso** | **≈ 3,6 A (≈ 43 W)** |

Con los efectos normales (colores, apagones, intensidad máxima por debajo del 100 %) se gasta bastante menos.

- **La que ya tienes (12 V / 150 W, 12,5 A) vale** y sobra. El fusible PTC de 5 A de la placa protege las pistas aunque la
  fuente pueda dar mucho más.
- Si compras una: **12 V, 5 A (60 W)** como mínimo, de marca conocida (Mean Well u otra con CE y protección contra cortos).
  - **Lo más cómodo y seguro: un alimentador de sobremesa cerrado** (como el de un portátil), p. ej. **Mean Well GST60A12**
    (12 V, 5 A) o similar. No hay que tocar los 230 V: se enchufa a la pared y su cable de 12 V se atornilla en la borna
    «12V IN» (corta el conector redondo, o usa un adaptador de jack hembra con bornas). Comprueba con el polímetro qué cable es + .
  - Si prefieres una de caja metálica (como la tuya): **Mean Well LRS-75-12** (6 A) o **LRS-100-12** (8,5 A). Estas llevan los
    230 V en bornas a la vista: tienen que ir cerradas en una caja y con toma de tierra.
- Si un día pones más tiras o más largas: calcula **1,2 A por metro de tira** y deja un 20-30 % de margen. Por encima de 5 A
  hay que cambiar el fusible F1 (y la placa está pensada para unos 5 A como mucho).

## Lista de componentes

| Ref. | Componente | Cantidad | Notas |
|---|---|---|---|
| U2 | **74AHCT125** DIP-14 | 1 | El mismo que ya tienes (con «T») |
| — | Zócalo DIP-14 | 1 | Muesca a la **izquierda**, como el dibujo |
| U1 | **R-78E5.0-1.0** (RECOM) o **K7805-1000R3** (Mornsun) | 1 | Regulador conmutado 12 → 5 V, 1 A, mismas patas. Pata 1 (IN) en el cuadrado |
| F1 | Fusible rearmable (PTC) **5 A, ≥ 16 V**, radial, paso 5,08 mm | 1 | P. ej. Littelfuse RUEF500 / RXEF500 (30 V). Si tus tiras gastan poco, 3 A también vale |
| C1 | Condensador electrolítico **100 µF, ≥ 25 V** | 1 | En los 12 V: **tiene que ser de 25 V o más** |
| C2, C3 | Condensador electrolítico 100 µF (≥ 10 V) | 2 | En los 5 V, junto al ESP32 (los que ya tienes) |
| C4 | Condensador cerámico 100 nF | 1 | Opcional pero recomendado, junto al chip |
| R1-R4 | Resistencia 330 Ω, ¼ W | 4 | Las mismas de la placa de puntos |
| J1 | Borna de tornillo 2 pines, paso **5,08 mm** | 1 | Entrada de 12 V |
| J2-J5 | Borna de tornillo 3 pines, paso **5,08 mm** | 4 | Una por tira (o bornas de 2 + 3 encajables si solo encuentras de 2) |
| — | Tira de pines hembra 1 × 19, paso 2,54 mm | 2 | Para enchufar el ESP32 (no se suelda el ESP32) |
| — | Tornillos M3 + separadores | 4 | Opcional (agujeros de 3,2 mm en las esquinas) |

**Antes de encargar, comprueba tu ESP32:** las dos filas de pines tienen que estar a **25,4 mm** (10 agujeros de la placa de puntos,
como en tu montaje actual). Si tu placa es de las estrechas (22,9 mm), dímelo y cambio la separación.

## Cómo encargarla (JLCPCB; PCBWay es igual)

1. Entra en la web del fabricante y pulsa **«Order now» / «Quote now»** → **«Add gerber file»** y sube el archivo
   `docs/pcb/mixreplay_luces_gerbers.zip` **tal cual** (no lo descomprimas). En unos segundos debe salir la placa dibujada
   y el tamaño **90 × 70 mm** y **2 layers**.
2. Deja todo lo demás por defecto: espesor 1,6 mm, cobre 1 oz, «HASL» (con plomo o sin plomo, da igual), cualquier color.
   Cantidad mínima (5 placas).
3. **No** marques «PCB Assembly» (montaje): los componentes los sueldas tú.
4. Paga y espera (unos días de fabricación + envío).

Qué hay dentro del zip (por si el fabricante lo pregunta): `.GTL` cobre de arriba, `.GBL` cobre de abajo (plano de GND),
`.GTS`/`.GBS` máscaras, `.GTO` serigrafía (textos blancos), `.GKO` contorno, `-PTH.DRL` taladros metalizados y `-NPTH.DRL`
los 4 agujeros de tornillo.

## Orden de montaje (de lo más bajo a lo más alto)

1. Resistencias R1-R4 (da igual el sentido).
2. C4 (cerámico, da igual el sentido).
3. Zócalo DIP-14 con la **muesca a la izquierda** (sin el chip todavía).
4. Tiras de pines hembra del ESP32 (ponlas con el ESP32 enchufado para que queden rectas, y quítalo después de soldar).
5. Fusible F1 (da igual el sentido).
6. Regulador U1: el lado con el texto mirando hacia ti (abajo en el dibujo), la **pata 1 (IN) en el agujero cuadrado**.
7. Condensadores C1, C2, C3: **pata larga (+) en el agujero cuadrado**, marcado con «+». La franja del condensador
   (el −) hacia el otro agujero.
8. Bornas J1-J5, con la abertura de los cables **hacia fuera de la placa** (arriba).

El ESP32 se enchufa con el **USB a la izquierda** (lo dice la serigrafía): la antena sobresale un poco por la derecha, así va bien
(la antena no debe quedar encima de cobre).

## Comprobaciones antes de conectar nada (polímetro)

Sin el ESP32, sin el chip y sin alimentar:

| Medir | Modo | Debe dar |
|---|---|---|
| J1 «+12V» ↔ J1 «GND» | Continuidad | **No pita** (si pita hay un corto: no alimentes) |
| Pata IN de U1 ↔ cualquier «+12» de las bornas | Continuidad | Pita |
| Pata OUT de U1 ↔ pin «5V» del zócalo del ESP32 | Continuidad | Pita |
| Pata OUT de U1 ↔ GND | Continuidad | No pita |
| «GND» de cada borna ↔ pin «GND» del ESP32 | Continuidad | Pita |
| Pin GPIO 32 del zócalo del ESP32 ↔ pata 9 del zócalo DIP | Continuidad | Pita (igual 33 ↔ 5, 27 ↔ 12, 14 ↔ 2) |
| Pata 8 del DIP ↔ «DAT» de TIRA 1 | Resistencia | **≈ 330 Ω** (igual 6 → TIRA 2, 11 → TIRA 3, 3 → TIRA 4) |

Luego, con **12 V en J1** y aún sin ESP32 ni chip:

| Medir (negra en GND) | Debe dar |
|---|---|
| Cualquier «+12» de las bornas | ~12 V |
| Pin «5V» del zócalo del ESP32 | **5,0 V** |
| Pata 14 del zócalo DIP | **5,0 V** |

Si todo cuadra: desconecta los 12 V, pon el 74AHCT125 (muesca a la izquierda) y el ESP32 (USB a la izquierda), conecta las tiras
y vuelve a dar los 12 V. Para probar, en el monitor serie (VS Code → PlatformIO → icono del enchufe, o
`pio device monitor -b 115200` en una terminal dentro de `esp32/rkbx_lights`) escribe `rojo`, `verde`, `azul` y `negro`:
todas las tiras deben cambiar de color limpias. `info` enseña cuántas tiras y en qué pines las tiene configuradas.

**Ojo con el USB:** si el ESP32 está enchufado al PC por USB **y** la placa tiene 12 V, los dos alimentan el pin 5V a la vez.
Es lo mismo que en la placa de puntos (funciona con las DevKit normales, que llevan un diodo en el USB), pero si quieres ir
sobre seguro, para programarlo con la placa alimentada desconecta antes los 12 V, o al revés.

## Notas de diseño

- Pistas de 12 V de 2,5 mm (aguantan de sobra lo que gastan 4 tiras de 70 cm, unos 2 A en blanco a tope); fusible a la entrada.
- Masa común para todo: plano de GND en la cara de abajo, unido a los GND de las bornas sin alivio térmico (más corriente) y al resto
  con alivios (más fácil de soldar).
- Datos: GPIO → 74AHCT125 (a 5 V, entradas compatibles con 3,3 V) → 330 Ω → borna. Pistas de datos de 0,3 mm.
- Separación mínima entre pistas de 0,2 mm y anillos de 0,35 mm como poco: dentro de lo que fabrica cualquier servicio barato.
- Sin comprobar todavía con una placa fabricada.
