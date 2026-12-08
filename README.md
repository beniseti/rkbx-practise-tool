# Asistente de práctica para Rekordbox

Aplicación personal para Windows que funciona junto a Rekordbox 7: genera
sesiones de práctica (BPM cercanos y tonalidades compatibles Camelot), tacha
en vivo los temas que cargas en cada deck, sugiere el siguiente y graba la
sesión (temas, transiciones, fader cuts y bass swaps).

Diseño y decisiones: ver [CLAUDE.md](CLAUDE.md).

## Instalación (Windows 10/11, Python 3.11+)

```powershell
cd rkbx-practise-tool
python -m venv .venv
.venv\Scripts\activate
pip install -e .[tools,dev,audio]
```

Dependencias: `pyrekordbox` (master.db y ANLZ), `pymem` (lectura de memoria,
solo Windows), `PySide6` (ventana). `numpy` solo para la herramienta de
offsets (ya lo instala pyrekordbox). `pytest` para los tests. Extra `audio`:
`soundcard` (captura del sonido de Windows, WASAPI) y `soundfile` (guarda FLAC) para
grabar el audio de las sesiones; sin ellas las sesiones se guardan sin audio.

## Uso diario (Rekordbox 7.2.3 con controladora)

```powershell
cd C:\Users\Casa\Desktop\rkbx-practise-tool
.venv\Scripts\activate
git pull
python -m rkbx_practice ui
```

1. Abre Rekordbox y conecta la controladora (los faders se leen de la controladora).
2. En la ventana elige la playlist y pulsa **Generar sesión**. Si ya hay un tema
   sonando, la sesión empieza desde él.
3. Carga los temas en los decks: se ponen en **verde** (tachados), la siguiente
   sugerencia en **amarillo** (naranja si es comodín) y las sugerencias que te
   saltas en **rojo**. Clic en un tema verde para destacharlo.
4. **● Iniciar grabación** / **■ Parar grabación** para guardar la sesión **y su audio**,
   y **Histórico** para revisarla (transiciones, fader cuts a tiempo, bass swaps).
   **🎧 Escuchar en el navegador** abre la página de revisión.

## Ajustes propios

Lo que cambias desde la ventana (latencia, tiras, idioma, tema…) se guarda en
`config/config.local.json`, que no se sube a git: `git pull` nunca choca con tus ajustes. Para
cambiar algo a mano, ponlo también ahí (solo las claves que quieras cambiar).

## Comandos

```powershell
# Biblioteca (master.db en solo lectura; se abre una copia temporal)
python -m rkbx_practice library list
python -m rkbx_practice library show "Techno/Warmup"
python -m rkbx_practice library export biblioteca.json

# Sesión de práctica
python -m rkbx_practice session "Techno/Warmup"
python -m rkbx_practice session "Techno" --tolerance 6 --strictness relaxed --seed 1

# Estado en vivo de los decks (requiere offsets para tu versión)
python -m rkbx_practice offsets
python -m rkbx_practice live --session "Techno/Warmup" --record

# Ventana (módulos Práctica y Luces; menú arriba; idioma en el menú Idioma)
python -m rkbx_practice ui
python -m rkbx_practice ui --module luces     # solo el módulo de luces

# Histórico
python -m rkbx_practice history list
python -m rkbx_practice history show session-20261125-220000.json
python -m rkbx_practice history review            # escuchar en el navegador

# Audio de la sesión
python -m rkbx_practice audio devices             # salidas y entradas de audio
python -m rkbx_practice audio test                # graba 5 s y dice si llega sonido

# Nube (cuenta en el servidor de cloud/)
python -m rkbx_practice cloud login --url https://…   # guarda un token, no la contraseña
python -m rkbx_practice cloud status                  # plan, uso y sesiones subidas
python -m rkbx_practice cloud upload                  # la última sesión (o nombres, o --all)
python -m rkbx_practice cloud open                    # «Mi cuenta» en el navegador
python -m rkbx_practice cloud logout
```

Sin Rekordbox:

```powershell
python -m rkbx_practice --library-json data/demo_library.json session Techno
python -m rkbx_practice --library-json data/demo_library.json --demo ui
python -m rkbx_practice --library-json data/demo_library.json --demo live --session Favoritos
```

`--demo` simula dos decks que pinchan las sugerencias (cargas, transiciones de
8 s con bass swap) para ver la ventana y las detecciones funcionando.

## Audio de las sesiones

Al grabar una sesión, la app graba también **lo que suena por la controladora** (loopback
WASAPI: lo que Windows envía a esa salida) en `history/<sesión>.flac`, con la hora de inicio para
alinearlo con las transiciones, fader cuts y bass swaps. Configuración en `audio` de
`config/config.json`:

- `device`: parte del nombre del dispositivo (p. ej. `"DDJ-FLX4"`); `null` = salida
  predeterminada de Windows. Lista con `audio devices`.
- `loopback`: `true` graba una salida (lo que suena); `false` graba una entrada (línea/micro).
- `format`: `flac` (por defecto, ~300 MB por hora), `wav` u `ogg` (mucho más pequeño, con pérdida).
- `enabled: false` desactiva la grabación de audio.
- El audio empieza cuando suena algo: el silencio antes de dar al play no se graba.
- `max_duration_s` (10800 = 3 h, como Rekordbox; también es el límite de la nube): al llegar, la
  grabación se para sola y se guarda (la ventana avisa en los últimos 5 min). 0 = sin límite.
- `auto_stop_silence_s` (300 = 5 min): si deja de sonar ese tiempo seguido, la grabación se para
  sola y se corta donde dejó de sonar (0 = nunca). `silence_threshold_db`: nivel por debajo del
  cual se considera silencio (−50 dBFS).

**Comprueba antes de la primera sesión** con `audio test` mientras suena algo. Si sale
«Silencio», Rekordbox está usando el driver **ASIO** de la controladora, que Windows no ve.
Opciones: en Rekordbox → Preferencias → Audio, elegir el driver WASAPI/Windows de la
controladora si lo ofrece; o un cable de la salida de la controladora a la entrada de línea del
PC (`loopback: false`, `device: "Línea"`).

**Revisión** (`history review` o **Histórico → 🎧 Escuchar en el navegador**,
`http://127.0.0.1:8766/`): forma de onda de toda la sesión y un zoom con las marcas (temas
cargados, transiciones en azul, fader cuts ✓/✗, bass swaps); clic en cualquier punto o en la lista
para escuchar desde ahí; **Mezcla ⏭ / ⏮** salta a la siguiente/anterior transición (empieza 6 s
antes). Teclas: espacio, ← →, N / P, + / − (zoom; también con la rueda).

Bajo el zoom, los **faders y EQ (HI/MID/LOW) de cada deck** en el tiempo, y un panel con el % de
cada uno en el punto que suena (0 % = cortado, 50 % = centro, 100 % = máximo). Cada transición
indica si hubo **choque de graves** (los graves de los dos decks sonando a la vez) y con qué EQ
entró el tema nuevo.

## Cuenta y nube

**Para usar la app hace falta una cuenta** (gratis) en el servidor de `cloud.url`, con el correo
confirmado. Al abrir la ventana aparece la pantalla de inicio (**Entrar / Crear cuenta**); tras
crear la cuenta hay que abrir el enlace del correo y pulsar «Ya lo he confirmado». Sin internet, la
app entra igual si la cuenta se comprobó hace menos de 30 días. Sin `cloud.url` (`null`) o con la
variable de entorno `RKBX_NO_LOGIN=1` no se pide cuenta (desarrollo). La línea de comandos no pide
cuenta.

Las sesiones grabadas se pueden subir a la cuenta para revisarlas desde cualquier navegador y
compartirlas de forma privada por enlace (más sesiones con los planes de pago).

- Ventana: **Archivo → Cuenta en la nube…** (plan, «Salir de la cuenta»; casilla «Subir cada
  sesión al parar la grabación» = `cloud.auto_upload`) y, en el **Histórico, ☁ Subir a la nube**.
- `cloud.url` en `config/config.json`: dirección del servidor. El token y las sesiones ya subidas
  se guardan en `config/cloud.local.json` (fuera de git).
- Planes: Gratis 1 sesión, Normal 10 (3,99 €), Pro 30 (9,99 €) (pago mensual). Cada sesión, como mucho 1 h en el plan gratis y 3 h en los de pago. Compartir por enlace, solo en los de pago.
- Una cuenta se puede conectar en **2 PCs** a la vez (el navegador no cuenta); para usar otro PC,
  desconecta uno en «Mi cuenta». Volver a entrar desde el mismo PC no ocupa otro hueco.
- El audio se sube sin pérdida (FLAC; un WAV se convierte a FLAC al subir; OGG no se admite).

El servidor está en `cloud/` (ver `cloud/README.md`).

## Luces (complemento opcional)

Las luces son un **complemento aparte** (`src/rkbx_lights`). Desde el código se cargan solas;
en la app instalada, con su propio instalador (ver `packaging/README.md`). Sin el complemento la
app no tiene menú ni pestaña de luces.


**Mis tiras…** (en la ventana): cuántas tiras (hasta 8), cuántos píxeles y cuántos segmentos (zonas)
tiene cada una y en qué pin va cada una. Se guarda en `config/config.local.json` y se envía al ESP32, que lo recuerda; no hace
falta reprogramarlo. **Probar en las luces** enciende cada zona de un color para ver su número.

**Escenario…** (menú Luces o botón del módulo Luces): la sala vista desde arriba con una cuadrícula
de 1 m. Arrastra cada tira a su sitio (Mayús = encajar cada 10 cm), gírala (botones o rueda del
ratón) y cambia el sentido (la flecha marca por dónde entra el cable de datos). Ancho y fondo de la
sala y largo de cada tira en cm. La ola y la persecución van de izquierda a derecha de la sala, en
el simulador y en el ESP32 (hay que volver a subir el firmware). **Forma** de cada tira: recta, arco
(curvatura), círculo, esquina en L (dónde dobla y cuánto) o rectángulo (proporción); «⇅ Hacia el otro
lado» dobla la curva o la esquina al revés. La forma se elige en la barra de encima del plano, que
también tiene **＋ Cabina DJ**, **＋ Altavoz** (solo de referencia) y el **zoom** (rueda del ratón;
Ctrl+rueda gira; arrastrar el fondo mueve la vista; ⤢ = ver la sala entera). La sala crece sola si
arrastras algo fuera de ella.

**Varias placas ESP32**: en **Mis tiras…**, «＋ Añadir placa» (hasta 4) y en cada tira «Va en la
placa». Todas las placas llevan el mismo programa (`pio run -t upload --upload-port COMx`); cada una
se presenta con el identificador de su chip y **🔍 Buscar placas** las encuentra y las enlaza (con
«💡 Parpadear» para saber cuál es cuál). Si no encuentran la Wi-Fi de casa, la primera placa crea la
Wi-Fi `RKBX-LUCES` (clave `rekordbox`) y las demás se unen a ella: conecta el PC a esa Wi-Fi. Si las luces no reaccionan: `python -m rkbx_practice lights find --blink` muestra qué placas
responden y adónde envía la app. Las zonas se
numeran placa a placa y los efectos se ven como un único montaje. Con varias placas, todas tienen que
estar en la Wi-Fi de casa.

- **Efectos…** en la ventana: análisis de cada tema (frases y cambios de energía) en una línea de
  tiempo y asignación de efectos; se guardan en `data/lights/<id>.json`.
- **Luces**: activa el envío en directo al ESP32 (`lights.esp32_ip:esp32_port`).
- **Simulador**: abre en el navegador una tira de LEDs que hace de ESP32.

```powershell
python -m rkbx_practice lights show "Welcome to Hell"
python -m rkbx_practice lights simulate
python -m rkbx_practice lights send flash color=rojo dur_ms=200 --simulator
```

## Offsets (lectura en vivo)

Las direcciones de memoria cambian con cada versión de Rekordbox y van en
`data/offsets/<versión>.json` (nunca en el código). Sin archivo para tu versión
(ni descarga ni firmas), la app **prueba los de la versión más cercana de la misma
serie** (para 7.3.12, los de 7.3.2; la ventana dice «offsets de 7.3.2, de prueba»):
cada dato se comprueba al leerlo y el que da valores imposibles se desactiva. Se
puede quitar con `"rekordbox": {"use_nearby_versions": false}`. Si tampoco hay de
la misma serie, funciona en **modo limitado** (biblioteca y sesiones, sin detección
en vivo).

Al calibrar una versión nueva, cada dato prueba primero la dirección de esa versión
cercana con unas pocas acciones (BPM y posición, además, con otro tema y el otro deck);
si no vale, se hace la búsqueda completa (`--no-nearby` para saltárselo).

**Temas de calibración:** en la ventana de calibración puedes elegir 2 o 3 temas de tu
biblioteca (analizados, con BPM fijo y distintos). Con ellos el asistente te dice qué tema cargar
en cada paso y no hay que escribir el BPM; la línea de órdenes también los usa
(`--no-fixed-tracks` para no usarlos). Cada paso se muestra además con un dibujo del control en la
posición en que debe quedar.

Para generarlos, con Rekordbox abierto:

```powershell
python -m tools.offset_detect                    # guía paso a paso (una acción cada vez)
python -m tools.offset_detect --fields fader eq_low --decks 1 2
python -m tools.offset_detect --recheck      # tras reiniciar Rekordbox: deja solo cadenas estables
python -m tools.offset_detect --validate data/offsets/7.2.20.json
python -m tools.offset_detect --fields fx --decks 1 2           # TRIM, COLOR y Beat FX (opcionales)
python -m tools.offset_detect --watch 0x58b3300 0x58b3500 --watch-type u8   # ver qué cambia en una zona
```

Campos opcionales de la controladora (DDJ-FLX4), solo con `--fields` (la ejecución por defecto
no cambia): por deck `gain` (TRIM) y `color_fx` (knob COLOR) —mínimo / máximo / centro, como el
EQ—; globales `color_fx_type` (pulsas 3 botones de SOUND COLOR FX distintos y escribes su nombre),
`beat_fx_on` (ON / OFF varias veces), `beat_fx_type` (eliges Delay, Echo, Reverb), `beat_fx_beat`
(1/2, 1, 2), `beat_fx_channel` (1, 2, MASTER) y `beat_fx_level` (LEVEL/DEPTH). Grupos: `fx` (todos),
`beat_fx` (los `beat_fx_*`) y `sound_color_fx` (`color_fx` + `color_fx_type`). En los de opciones
el asistente guarda `labels` (valor → nombre de lo que elegiste) y al final pregunta si quieres
nombrar más («Elige otro efecto en Rekordbox y escribe su nombre»; Enter para terminar). No toques
otros controles mientras busca uno. `--recheck` también comprueba estos campos tras reiniciar
Rekordbox. `--watch-type` admite `f64`, `f32`, `u8` e `i32` (los enumerados suelen ser enteros).

### Firmas de código (para sobrevivir a las actualizaciones)

Las direcciones globales (primer elemento de cada cadena) se mueven en cada versión, pero el código
que las usa cambia mucho menos. Con un `<versión>.json` que funciona y Rekordbox abierto se pueden
generar **firmas** (patrones de bytes con comodines alrededor de las instrucciones x64 que leen
cada global; el resto de la cadena se conserva) en `signatures.json`, en la misma carpeta:

```powershell
python -m tools.offset_detect --make-signatures                 # desde <out-dir>/<versión>.json
python -m tools.offset_detect --make-signatures --from data/offsets/7.2.3.json --alternatives 3
python -m tools.offset_detect --test-signatures                 # resuelve las firmas y compara (código ≠ 0 si algo difiere)
```

`--make-signatures` mezcla con el `signatures.json` que haya (conserva los campos que no pueda
firmar), vale para las versiones 7.x (`min_version` 7.0.0, `max_version` null) y al terminar
comprueba que las firmas dan las mismas direcciones. Tras una actualización de Rekordbox,
`--test-signatures --from <offsets de la versión anterior>` muestra qué ha cambiado. Formato:
`src/rkbx_practice/memory/signatures.py`.

La herramienta solo lee memoria. Ver `data/offsets/README.md`.

## Tests

```powershell
pytest
```

Todos los tests funcionan sin Rekordbox, sin Qt y en cualquier sistema.

## Garantías de seguridad

- Nunca se escribe en `master.db` ni en ningún archivo de Rekordbox: se lee una
  copia temporal y nunca se hace commit.
- Nunca se escribe en la memoria de Rekordbox: la capa de memoria solo tiene
  métodos de lectura.
- No se usan offsets de otra versión.

## Instalador para Windows

`packaging\build.bat` genera el instalador de la app y el del complemento de luces (necesita
Python e Inno Setup). Detalles, carpetas de la app instalada y firma: `packaging/README.md`.
