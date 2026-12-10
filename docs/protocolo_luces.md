# Protocolo de luces (PC → ESP32)

Un datagrama **UDP** por comando, con un objeto **JSON** en UTF-8. Sin respuesta.
Por defecto al puerto 4210 de `rkbx-luces.local` (ESP32 en la Wi-Fi de casa, mDNS) y de
`192.168.4.1` (su propia Wi-Fi, si no hay Wi-Fi de casa). El simulador
(`python -m rkbx_practice lights simulate`) entiende exactamente lo mismo.

```json
{"fx": "flash", "color": "blanco", "dur_ms": 400, "zones": "odd"}
```

## Montaje y zonas

El montaje se cambia sin reprogramar (ventana **Mis tiras…** de la app, `lights.layout` en
`config/config.json`): hasta **8 tiras**, cada una con su **pin** (elegible: 4, 13, 14, 16-19,
21-23, 25-27, 32, 33), sus **píxeles** (hasta 1000) y **segmentos** (hasta 8; como mucho 64 zonas). Cada segmento es
una **zona**; se numeran tira a tira. Ejemplo con 3 tiras × 3 segmentos:

| | Segmento 1 | Segmento 2 | Segmento 3 |
|---|---|---|---|
| Tira 1 | 1 | 2 | 3 |
| Tira 2 | 4 | 5 | 6 |
| Tira 3 | 7 | 8 | 9 |

Con tiras distintas (p. ej. tira 1 con 4 segmentos y tira 2 con 2): tira 1 → 1-4, tira 2 → 5-6.
Los segmentos se reparten los píxeles de su tira a partes iguales (14 píxeles en 3 → 4 + 5 + 5).

`zones` (opcional, por defecto todas):

| Valor | Zonas |
|---|---|
| `all` / `todas` | todas |
| `odd` / `impares` | 1, 3, 5… (con 3 × 3: tablero de ajedrez) |
| `even` / `pares` | 2, 4, 6… |
| `strip:N` / `tira:N` | los segmentos de la tira N |
| `section:N` / `seccion:N` / `segmento:N` | el segmento N de cada tira que lo tenga |
| `1,5,9` o `[1,5,9]` | lista |

### Comandos de montaje

| `fx` | Parámetros | Qué hace |
|---|---|---|
| `hello` | — | «Buscar placas»: la app lo envía por difusión y cada placa responde (a quien preguntó) con `{"rkbx":"luces","id":"a1b2c3","host":"rkbx-luces-a1b2c3.local","ip":"…","strips":3,"zones":9,"zone0":0,"ap":false,"net":"home"}` (`net`: `home` = Wi-Fi de casa, `master` = ha creado la Wi-Fi `RKBX-LUCES`, `client` = unida a la de otra placa). No cambia las luces |
| (cualquiera rítmico) | `floor` (0..1) | En `pulse`, `alternate`, `chase` y `wave`: brillo de la parte «apagada». `0` = oscuridad total (los drops: oscuridad → luz → oscuridad). Sin indicar, el de siempre |
| `layout` | `strips`: `[{"leds": 14, "segments": 3, "pin": 25, "x": 0.5, "y": 0.25, "angle": 0, "len": 0.175, "rev": false}, …]`, `aspect` | Posición en la sala (diseñador de escenario, vista desde arriba): `x`, `y` = centro de la tira (0..1 del ancho/fondo), `angle` en grados, `len` = largo en fracción del ancho de la sala, `rev` = el cable de datos entra por el otro extremo; `aspect` = fondo/ancho (solo lo usa el simulador). Con ellos la ola y la persecución van de izquierda a derecha de la sala. Sin `x`, el ESP32 coloca las tiras centradas una debajo de otra. **Formas** (opcionales, por tira): `shape` = `line` (por defecto), `arc` (arco de `bend` grados; negativo = hacia el otro lado), `circle` (anillo), `corner` (dobla `bend` grados, 90 = L, en `split` del largo) o `rect` (marco de proporción `ratio` = ancho/alto). **Varias placas**: cada placa recibe solo sus tiras más `zone0` (su primera zona, desde 0), `segs` (partes de las tiras de TODAS las placas, en orden) y `cx` (x del centro de cada zona, ‰ del ancho); así `zones` (`odd`, `strip:N`, listas…) usa la numeración común y la persecución recorre todas las placas en orden. Cambia el montaje y lo guarda en la memoria del ESP32 (se recuerda al reiniciar). Píxeles y segmentos se aplican al momento; si cambian los pines o el número de tiras, el ESP32 se reinicia (≈1 s) para usarlos. La app lo envía al activar «Luces» y al guardar el montaje |
| `brightness` | `level` (0-100), `flash` (0-100, opcional) | Intensidad máxima de todas las luces (curva perceptiva: 50 % ≈ 25 % de potencia) y, con `flash`, la de los destellos (`flash` y `strobe`, también el golpe del drop), que nunca queda por debajo de `level`. Se guardan en el ESP32 |
| `flash`, `strobe` | `boost` (0-100, opcional) | Intensidad propia de ese destello (en vez de la `flash` de `brightness`); tampoco baja de `level` |
| `identify` | `dur_ms` | Cada zona parpadea con su color y su primer píxel en blanco, para ver qué número tiene cada una |

Cada zona tiene su propio estado: un comando solo cambia las zonas a las que va.

## Efectos

**De fondo** (se quedan hasta el siguiente efecto de fondo en esa zona). Regla del usuario: **las
luces nunca se quedan estáticas**; los fondos por defecto son siempre efectos en movimiento
(`wave`, `twinkle`, `alternate`, `chase`, `pulse`). `color`/`breathe` existen pero no se usan por defecto.

| fx | Parámetros | Qué hace |
|---|---|---|
| `color` | `color` | Color fijo |
| `off` | — | Apagado |
| `pulse` | `color`, `bpm` | Golpe en cada beat que decae |
| `breathe` | `color`, `period_ms` | Sube y baja suavemente |
| `alternate` | `color`, `color2`, `bpm` | Zonas pares e impares se turnan en cada beat |
| `chase` | `color`, `bpm`, `beats` | La luz recorre las zonas indicadas, un paso cada `beats` beats |
| `wave` | `color`, `color2`, `bpm`, `beats` | Ola de `color` sobre `color2` que recorre cada tira (una vuelta cada `beats` beats; cada tira algo desfasada) |
| `twinkle` | `color`, `color2`, `density`, `bpm` | Destellos aleatorios de `color` (fracción `density` de LEDs, nuevo reparto cada medio beat) sobre `color2` tenue |

**Temporales** (encima del fondo, durante `dur_ms`; luego vuelve el fondo):

| fx | Parámetros | Qué hace |
|---|---|---|
| `flash` | `color`, `dur_ms` | Destello que se apaga poco a poco |
| `strobe` | `color`, `dur_ms`, `hz` | Estroboscopio |
| `rainbow` | `dur_ms`, `speed` | Arcoíris que se mueve |
| `prebuild` | `color`, `dur_ms` | Carga: cada tira se va llenando de principio a fin durante `dur_ms` (borde brillante); para varias subidas seguidas antes del `build` final |
| `build` | `color`, `dur_ms` | Tensión: se encienden LEDs desde el centro de cada zona y el parpadeo se acelera hasta el final |

Colores: nombre en español o inglés (`rojo`, `verde`, `azul`, `blanco`, `amarillo`, `naranja`,
`morado`, `rosa`, `cian`, `magenta`, `negro`…), `#rrggbb` o `[r, g, b]`.
Un `fx` desconocido no debe romper nada (el simulador hace un pulso breve).

`bpm` llega ya resuelto con el BPM real del deck (en los archivos de efectos aparece como `"live"`).

## Sincronización con el beat (latencia)

- Los efectos que siguen el beat (`pulse`, `alternate`, `chase`, `wave`, `twinkle`) llevan `phase`
  (0..1): en qué punto del beat está la música en el momento en que el comando debe aplicarse. El
  ESP32 debe arrancar su reloj de beats en `ahora − phase × (60000 / bpm)` ms.
- Cada compás llega `{"fx": "sync", "bpm": 131.5, "phase": 0.0}` en el instante del primer beat del
  compás. No cambia el efecto ni el color: solo re-alinea el reloj de beats y el BPM (si se mueve el
  pitch, las luces no se desfasan). Conserva el n.º de beat para alternancias y persecuciones.
- La app ya adelanta todos los envíos `lights.latency_compensation_ms` (calibrable con el botón
  **Latencia…**: metrónomo con un `flash` de 80 ms en cada beat) y los programa al milisegundo,
  así que el ESP32 debe aplicar cada comando en cuanto lo recibe.

## Colores por tema

Los archivos de efectos usan la paleta del tema (`$primary`, `$secondary`, `$accent`, sacados de su
tonalidad Camelot) y llegan al ESP32 ya convertidos a `#rrggbb`.
