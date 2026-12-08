# CLAUDE.md — Asistente de práctica para Rekordbox

Este archivo describe el proyecto completo, las decisiones ya tomadas y cómo trabajar en él. Léelo entero antes de escribir código.

## 1. Qué es el proyecto

Aplicación externa para **Windows**, de **uso personal**, que funciona junto a **Rekordbox 7** (DJ con controladora):

1. El usuario elige una carpeta o playlist de Rekordbox y la app genera una **sesión de práctica**: una lista ordenada de temas con BPM cercanos y, opcionalmente, tonalidades compatibles según la rueda Camelot.
2. Mientras pincha, la app detecta **en tiempo real** qué tema se carga en cada deck y lo **tacha automáticamente**, y sugiere el siguiente.
3. La app puede **grabar la sesión**: registra los temas cargados, las **transiciones** (como intervalos de tiempo), los **fader cuts** y los **bass swaps**, para revisarlos después.
4. Fase futura: **control de luces LED** con un ESP32 por UDP, a partir del análisis de Rekordbox.

Rekordbox no tiene API de plugins. La app es un programa independiente con una ventana flotante (siempre visible) encima de Rekordbox.

## 2. Decisiones cerradas

| Tema | Decisión |
|---|---|
| Sistema | Solo Windows 10/11 |
| Lenguaje | Python 3.11+ |
| Biblioteca de Rekordbox | `master.db` con `pyrekordbox`, **solo lectura** |
| Datos en tiempo real | Lectura de memoria del proceso `rekordbox.exe` con `pymem` |
| Plan B de detección | UI Automation (leer el texto de los decks en pantalla) si la memoria falla tras una actualización |
| Interfaz | PySide6 (Qt), ventana flotante siempre visible |
| Decks | Mínimo 2, máximo 4, configurable en JSON |
| Tachado | Al **cargar** el tema en un deck |
| Carga por error | El usuario puede destachar un tema desde la app; vuelve a estar disponible |
| Persistencia del tachado | No se mantiene entre sesiones; cada práctica empieza de cero |
| Histórico | Sí: se guarda cada sesión grabada |
| Inicio/fin de grabación | Botón en nuestra app (no el REC de Rekordbox) |
| Audio de la sesión | Se graba junto con la sesión (decisión del usuario): lo que suena por la controladora (loopback WASAPI), FLAC en `history/`. Revisión en el **navegador** |
| Tonalidad | La detectada por Rekordbox |
| Análisis para luces | El de Rekordbox (rejilla de beats, frases, forma de onda por bandas en ANLZ). Sin análisis espectral propio |
| Crossfader | Desactivado por defecto; activable en JSON |
| Quién manda en las luces | El deck con el fader más alto; si hay empate, el último que entró |
| Luces | UDP al ESP32 con los efectos preprogramados. Se une a la Wi-Fi de casa (predeterminada) y, si no conecta, crea su propia Wi-Fi |
| Luces | **Complemento opcional aparte** (decisión del usuario): paquete `src/rkbx_lights`, con su propio instalador; sin él la app no tiene nada de luces. Ver sección 18 |
| Nombre del producto | **MixReplay** (decisión del usuario, diciembre 2026; «Pulso» ya existía). Requisito: dominio **.com** libre — `mixreplay.com` no estaba registrado al elegirlo (consulta RDAP de Verisign; falta comprarlo y buscar marcas parecidas). En `src/rkbx_practice/branding.py` (un solo sitio); la web usa `BRAND_NAME` |
| Idiomas de la web | **Español e inglés (británico) como mínimo** (decisión del usuario): direcciones `/en/…` + selector ES/EN; se traduce todo (landing, cuenta, revisión, errores del servidor y textos legales). Ver sección 17 |
| Grabaciones (app instalada) | En `Música\<nombre>`; si no hay carpeta Música, en `Documentos\<nombre>` (decisión del usuario) |
| Tema de la ventana | **Neón** por defecto: rediseño de toda la app para que se parezca a la web (cuadrícula, tarjetas, píldoras, fuentes Unbounded / Inter / JetBrains Mono **incluidas** en `ui/fonts`, SIL OFL). El otro tema es el estilo del sistema (Windows). Temas Material y Rekordbox **eliminados** (decisión del usuario, diciembre 2026; un valor antiguo se trata como neón). Ver sección 9 |
| Cuenta | **Obligatoria para usar la app** (decisión del usuario, diciembre 2026): pantalla de inicio Entrar / Crear cuenta en la app, **correo confirmado** antes de entrar, sin internet funciona **30 días** desde la última comprobación. Sin `cloud.url` o con `RKBX_NO_LOGIN=1` no se pide. Ver sección 9 |
| Nube (de pago) | La app es gratis (con cuenta gratis obligatoria) y graba y revisa en local; se vende el **almacenamiento y la consulta** de las sesiones en la nube. Servidor propio en `cloud/` (Python FastAPI). Ver sección 17 |

Identificadores de código en inglés; textos de la interfaz en español.

## 3. Restricciones (obligatorias)

- **Nunca escribir en `master.db`** ni en ningún archivo de Rekordbox. Escribir mientras Rekordbox está abierto puede corromper la biblioteca. Solo lectura.
- **Nunca escribir en la memoria de Rekordbox.** Solo `ReadProcessMemory` (vía pymem).
- Las **direcciones de memoria** (cadenas de punteros) van en archivos de datos por versión (`data/offsets/`), **nunca** en el código.
- Al arrancar, la app lee la **versión del ejecutable** de Rekordbox. Si no hay offsets para esa versión, funciona en **modo limitado** (biblioteca y sesiones sin detección en vivo) y lo indica claramente. No leer memoria con offsets de otra versión (regla confirmada por el usuario en diciembre de 2026: no se probó la opción de «usar los de la versión anterior»). Los offsets de la versión exacta pueden venir de un archivo propio, de la descarga o de las firmas (sección 8, «Varias versiones de Rekordbox»).
- Todo lo ajustable (umbrales, decks, puertos, rutas) va en `config/config.json`.
- Cada error de lectura de memoria o de BD se gestiona sin cerrar la app; se reintenta la conexión a Rekordbox automáticamente.

## 4. Estructura

```
rkbx-practise-tool/
├─ CLAUDE.md
├─ README.md
├─ pyproject.toml
├─ config/
│  └─ config.json
├─ data/
│  ├─ demo_library.json   # biblioteca de ejemplo para probar sin Rekordbox
│  └─ offsets/            # un archivo por versión de Rekordbox (<versión>.json); _example.json = plantilla
├─ history/               # sesiones grabadas (JSON, una por archivo)
├─ src/rkbx_practice/
│  ├─ config.py           # carga de config.json (con valores por defecto)
│  ├─ state.py            # DeckState, MixerState, LiveSnapshot, ConnectionStatus
│  ├─ events.py           # TrackLoaded, TransitionEvent, CutBurst, BassSwap
│  ├─ app.py              # PracticeController: une biblioteca, sesión, bucle en vivo e histórico
│  ├─ cli.py              # línea de comandos (python -m rkbx_practice …)
│  ├─ library/            # master.db (rekordbox_db.py), ANLZ (anlz.py), Camelot, modelos, snapshot en memoria
│  ├─ session/            # compatibilidad, orden (engine.py), sesión en curso (practice.py)
│  ├─ memory/             # proceso y versión, tablas de offsets, cadenas de punteros, lectura de decks
│  ├─ live/               # fuentes (memoria, demo, guion), enriquecido, canalización, bucle de sondeo
│  ├─ detection/          # volumen efectivo, transiciones, fader cuts, bass swaps
│  ├─ history/            # grabación y guardado de sesiones
│  ├─ ui/                 # PySide6
│  ├─ cloud/              # cliente de la nube (login, subida en 3 pasos; solo biblioteca estándar)
│  ├─ addons.py           # carga de complementos opcionales (sección 18)
│  ├─ paths.py            # carpetas: proyecto (desarrollo) o %APPDATA% / Música (instalada)
│  └─ branding.py         # nombre y versión del producto (MixReplay)
├─ src/rkbx_lights/       # COMPLEMENTO de luces (ESP32), sección 11: motor, simulador, ventanas (ui/), órdenes (cli.py)
├─ tools/
│  └─ offset_detect/      # detector de offsets propio (enfoque de rb_offset_detect, rkbx_wave)
├─ cloud/                 # servidor web de pago (FastAPI): cuentas, planes, subida, revisión, enlaces (sección 17)
├─ packaging/             # instalador para Windows: PyInstaller (.spec) + Inno Setup (.iss) + build.bat
├─ esp32/
│  ├─ rkbx_lights/        # firmware PlatformIO (ESP32-WROOM-32D): main.cpp, lights_core, config.h
│  └─ test_host/          # pruebas del núcleo de efectos en el PC (g++)
├─ docs/protocolo_luces.md
└─ tests/
```

## 5. Configuración (`config/config.json`)

```json
{
  "rekordbox": {
    "process_name": "rekordbox.exe",
    "decks": 2,
    "offsets_dir": "data/offsets"
  },
  "library": {
    "master_db_path": null,
    "db_key": null,
    "copy_before_open": true
  },
  "session": {
    "bpm_tolerance_pct": 4.0,
    "allow_half_double_tempo": true,
    "camelot_enabled": true,
    "camelot_strictness": "moderate",
    "wildcard_probability": 0.15,
    "optimize_time_budget_s": 1.0,
    "variety": 0.5,
    "follow_list": true
  },
  "live": {
    "poll_interval_ms": 20,
    "reconnect_interval_s": 3,
    "position_jump_tolerance_s": 0.25,
    "max_consecutive_read_errors": 50,
    "load_debounce_ms": 300,
    "empty_deck_without_bpm": true
  },
  "mixer": {
    "crossfader_enabled": false,
    "crossfader_assign": {"1": "A", "2": "B", "3": "A", "4": "B"}
  },
  "detection": {
    "fader_zero_threshold": 0.05,
    "preview_touch_max_ms": 1500,
    "transition_stable_s": 4,
    "cut_max_beats": 1,
    "cut_group_gap_beats": 2,
    "bass_swap_window_beats": 4,
    "eq_low_threshold": 0.3,
    "on_beat_tolerance_ms": 60,
    "bass_swap_bar_tolerance_beats": 0.5,
    "default_bpm": 120.0
  },
  "history": {
    "dir": "history"
  },
  "ui": {
    "always_on_top": true,
    "start_compact": false,
    "theme": "neon"
  },
  "lights": {
    "enabled": false,
    "esp32_ip": "192.168.4.1",
    "esp32_port": 4210,
    "latency_compensation_ms": 0
  }
}
```

Claves añadidas durante la implementación:

- `library.master_db_path`: ruta a master.db (`null` = autodetección: configuración de pyrekordbox o `%APPDATA%\Pioneer\rekordbox`).
- `library.db_key`: clave de descifrado si pyrekordbox no la encuentra sola.
- `library.copy_before_open`: se abre una **copia temporal** de master.db (y `-wal`/`-shm`). Así ni un checkpoint de SQLite puede tocar el original.
- `session.optimize_time_budget_s`: tiempo máximo de optimización del orden (el recálculo en directo usa como máximo 0,25 s).
- `live.position_jump_tolerance_s`: margen para detectar saltos de posición (loops, hot cues, arrastre).
- `live.max_consecutive_read_errors`: lecturas fallidas seguidas antes de reconectar.
- `live.empty_deck_without_bpm`: un deck sin BPM se considera vacío (en 7.2.3 la ruta ANLZ conserva un valor antiguo con el deck vacío).
- `live.load_debounce_ms`: una carga de tema solo cuenta si la ruta lleva ese tiempo estable (evita cargas fantasma mientras Rekordbox carga).
- `mixer.crossfader_assign`: lado del crossfader de cada deck (`A`, `B` o `THRU`).
- `detection.on_beat_tolerance_ms`: tolerancia para considerar un fader cut "a tiempo".
- `detection.bass_swap_bar_tolerance_beats`: tolerancia (en beats) para considerar que un bass swap cae en inicio de compás/frase.
- `detection.default_bpm`: BPM supuesto si un deck no informa BPM (para convertir beats a segundos).
- `detection.loop_position_tolerance_s` (0,08), `detection.loop_max_period_s` (70), `detection.color_fx_threshold` (0,06), `detection.fx_min_duration_s` (0,25): loops y efectos (sección 10).
- `ui.always_on_top`, `ui.start_compact`, `ui.theme` (`neon` por defecto o `system`; los antiguos `material`/`rekordbox` o cualquier otro valor se tratan como `neon`), `ui.language` (`es`/`en`), `ui.module` (`all`/`practice`/`lights`), `ui.light_view` (panel lateral de luces).
- `audio.max_duration_s` (10800 = 3 h; decisión del usuario: «límite de sesión de 3 h, igual que Rekordbox»): la grabación se para sola al llegar (`limit_reached`; sin audio, por el reloj) y la ventana avisa en los últimos 5 min. 0 = sin límite.
- `cloud.url` (servidor; **`https://mixreplay.com` en config.json**: el servidor es siempre el mismo, así que la ventana «Cuenta en la nube» ya no tiene campo «Servidor» —decisión del usuario—; `null` = sin nube), `cloud.auto_upload` (subir cada sesión al parar la grabación), `cloud.credentials_file` (`config/cloud.local.json`: token de la app, identificador del PC, sesiones subidas y `last_check`, última comprobación correcta de la cuenta para el uso sin conexión; fuera de git, como todo `config/*.local.json`).
- `audio.*`: `enabled`, `device` (parte del nombre; `null` = salida predeterminada), `loopback` (salida o entrada), `sample_rate`, `channels`, `format` (`flac`/`wav`/`ogg`), `block_ms`, `peaks_per_s`, `auto_stop_silence_s` (300), `silence_threshold_db` (−50), `review_http_port` (8766).

**Ajustes propios (`config/config.local.json`, fuera de git):** lo que se cambia desde la ventana (latencia, tiras, idioma, tema, panel de luces…) se guarda ahí con `config.save_value`, y `load_config` lo mezcla encima de `config.json`. Motivo (visto en real): la app escribía en `config.json` y el `git pull` del usuario chocaba con sus cambios. `python -m rkbx_practice config from-stash` pasa a `config.local.json` lo que el usuario tenía cambiado en un `git stash` (diferencias respecto a la versión de la que partía).

Los valores de umbral son puntos de partida; se ajustarán probando con el usuario.

## 6. Biblioteca (master.db + ANLZ)

- Usar `pyrekordbox` para abrir `master.db` en solo lectura (descifrado incluido).
- Extraer por tema: ID, título, artista, ruta del archivo, BPM, tonalidad, duración, ruta de análisis (`AnalysisDataPath` o equivalente; verificar el nombre del campo en la versión instalada).
- Listar carpetas y playlists (incluido su contenido recursivo para carpetas).
- **Verificar escalas**: en master.db el BPM puede estar guardado multiplicado por 100. Comprobar y normalizar.
- La tonalidad puede venir en notación clásica (`Am`) o alfanumérica (`8A`) según la configuración de Rekordbox. Normalizar siempre a Camelot. Tener en cuenta enarmónicos (`G#m` = `Abm`, `C#` = `Db`, etc.).
- Temas sin BPM o sin tonalidad (no analizados): excluir de la sesión y avisar.

Implementación:

- La biblioteca se lee una vez y se guarda en memoria (`InMemoryLibrary`); se puede exportar/importar a JSON (`library export`, `--library-json`).
- Campos usados de `DjmdContent`: `ID`, `Title`, `ArtistName`, `FolderPath`, `BPM`, `KeyName`, `Length`, `AnalysisDataPath`. Playlists: `DjmdPlaylist.Attribute` (0 playlist, 1 carpeta, 4 inteligente), `ParentID`, `Seq`; contenido con `get_playlist_contents` (si existe) o `Songs` ordenado por `TrackNo`.
- BPM: un valor ≥ 1000 se interpreta como ×100.
- Cruce memoria ↔ master.db por ruta ANLZ: clave normalizada desde `pioneer/usbanlz/` hasta la carpeta del tema, en minúsculas y sin extensión (`.DAT`/`.EXT`/`.2EX`), así coinciden la ruta absoluta de memoria y la relativa de master.db.
- Rejilla (`PQTZ`) y frases (`PSSI`) con `pyrekordbox.anlz`; modelo `BeatGrid` con caché por ruta; se lee en segundo plano al cargar cada tema (el bucle en vivo usa `get_nowait` y nunca espera al disco).

### Tabla Camelot

| Camelot | Menor (A) | Camelot | Mayor (B) |
|---|---|---|---|
| 1A | Abm | 1B | B |
| 2A | Ebm | 2B | F# |
| 3A | Bbm | 3B | Db |
| 4A | Fm | 4B | Ab |
| 5A | Cm | 5B | Eb |
| 6A | Gm | 6B | Bb |
| 7A | Dm | 7B | F |
| 8A | Am | 8B | C |
| 9A | Em | 9B | G |
| 10A | Bm | 10B | D |
| 11A | F#m | 11B | A |
| 12A | Dbm | 12B | E |

## 7. Motor de sesiones

Entrada: carpeta o playlist. Salida: lista ordenada de temas.

- **BPM**: dos temas son compatibles si su diferencia está dentro de `bpm_tolerance_pct`. Si `allow_half_double_tempo`, comparar también con el doble y la mitad.
- **Camelot** (si `camelot_enabled`), compatibilidad de A hacia B:
  - Misma clave.
  - ±1 en el número, misma letra (12 y 1 son vecinos).
  - Mismo número, cambio de letra (relativa mayor/menor).
  - Energy boost: +2 misma letra.
  - +7 misma letra (subida de un semitono).
  - `camelot_strictness`: `strict` (solo las tres primeras), `moderate` (todas menos +7), `relaxed` (todas).
- **Orden**: una cadena en la que cada tema enlaza con el siguiente con saltos de BPM pequeños, priorizando las relaciones Camelot más suaves. Tomar ideas de `keyid` (generación de cadena) y `djkr8` (optimización y puntuación de transiciones).
- **Comodín**: con probabilidad `wildcard_probability`, la sugerencia siguiente es un tema fuera del orden previsto pero compatible en tono y BPM.
- **Recálculo**: si el usuario carga un tema distinto al sugerido, se tacha el que realmente cargó y la siguiente sugerencia se calcula a partir de él.
- Debe poder ejecutarse y probarse **sin Rekordbox abierto** (CLI o tests).

Implementación:

- Coste de A→B = diferencia de BPM / tolerancia + coste de la relación Camelot (misma 0 · vecina 0,5 · relativa 0,8 · energy boost 1,5 · +7 2,5) + 0,75 si es a mitad/doble tempo + 20 si es incompatible. Las incompatibles se penalizan pero no se prohíben: la sesión incluye todos los temas y marca los saltos incompatibles.
- Orden: cadena voraz desde varios inicios + mejora local 2-opt (coste direccional) y Or-opt, con límite de tiempo.
- Variedad (`session.variety`, por defecto 0,5; `--variety` en la CLI): el usuario pidió que cada sesión generada sea distinta. Se suma ruido aleatorio solo a las transiciones compatibles y el inicio se elige al azar entre las mejores cadenas. Con `--seed` se puede repetir una sesión; con `variety: 0` siempre sale la misma.
- **Decisión del usuario tras probar en real (sustituye al recálculo):** la lista se genera **una sola vez** y no cambia; la sugerencia es siempre el **siguiente tema de la lista** tras el último cargado que esté en ella (`session.follow_list: true`, por defecto). Si se carga un tema fuera de orden, se tacha y se sigue desde su posición; un tema que no está en la lista no mueve la posición; destachar devuelve la posición al cargado anterior. Los comodines siguen existiendo (fila naranja) y se comparan con el último tema realmente cargado.
- Al generar la sesión con un tema ya cargado (deck master; si no, el de fader más alto), la sesión empieza desde él, se tacha si está en la lista y la primera sugerencia es compatible con él.
- Un tema cargado se reconoce en la sesión por ID, o si no por ruta del archivo, o por título + artista (en real hay temas importados dos veces con IDs distintos y no se tachaban).
- Modo anterior, solo con `follow_list: false` — recálculo: el plan pasa a ser "temas cargados en orden + resto encadenado desde el último cargado". Si se carga el tema sugerido (no comodín), el plan no cambia. Un tema que no es de la sesión pero sí de la biblioteca sirve de ancla para la siguiente sugerencia (no se tacha nada).
- Destachar: vuelve a estar disponible y, si era el último cargado, el ancla pasa al anterior.
- Lo que ya está cargado en los decks al conectar no se tacha; solo las cargas posteriores.

## 8. Lectura de memoria (tiempo real)

Datos necesarios **por deck** (de 1 a `decks`):

- Tema cargado (identificador).
- BPM actual y posición de reproducción.
- Deck master.
- Posición del fader de canal.
- Posición del EQ de graves.

Datos globales:

- Posición del crossfader (solo se usa si `crossfader_enabled`).

Notas:

- Base de partida: **rkbx_wave** (`mrmilbe/rkbx_wave`, MIT). Su herramienta `rb_offset_detect` guía al usuario (cargar un tema, play/stop, mover el pitch), escanea la memoria y genera las cadenas de punteros. Detecta BPM, posición y ruta ANLZ. **Hay que ampliarla** para faders, EQ de graves, crossfader y deck master.
- **Identificación del tema cargado**: leer la ruta ANLZ del deck y cruzarla con la ruta de análisis guardada en `master.db` para obtener el ID del tema. Verificarlo; si no funciona, buscar el ID del tema directamente en memoria.
- Formato de offsets: inspirado en rkbx_link (dirección base relativa al módulo + desplazamientos). Las direcciones cambian con cada versión de Rekordbox.
- Referencia para faders: `0-ft/rbxjacker` (Rust) lee faders y crossfader.
- `grufkork/rkbx_link` es GPL-3: usarlo solo como **referencia** de enfoque; no copiar código salvo que el usuario acepte la GPL.
- Frecuencia de sondeo: `poll_interval_ms` (≈20 ms).
- Detectar saltos de posición (loops, hot cues, arrastre) para no disparar eventos dos veces o a destiempo.

Implementación:

- Formato de `data/offsets/<versión>.json`: documentado en `memory/offsets.py` y en la plantilla `data/offsets/_example.json`. Campos por deck: `track_path` (o `track_id`), `bpm`, `position`, `is_master`, `fader`, `eq_low`, y opcionales `eq_mid`, `eq_high` (para la revisión de mezclas); globales: `crossfader`, `master_deck`. Tipos `f32`, `f64`, `i32`, `u32`, `u8`, `bool`, `utf8`, `utf16`, `ptr_utf8`, `ptr_utf16`; normalización opcional `map` (→ 0..1), `invert`, `scale`.
- La versión se lee del recurso de versión del ejecutable (`7.2.20.0` → `7.2.20`) y solo se usa el archivo con esa versión exacta.
- `tools/offset_detect` es una implementación propia (no se ha copiado código de rkbx_wave ni de rkbx_link): escaneo de valores con numpy, filtrado guiado una acción cada vez, búsqueda hacia atrás de cadenas de punteros estáticas y validación (`--validate`). Guarda todas las cadenas candidatas en `data/offsets/<versión>.candidates.json`; tras reiniciar Rekordbox, `--recheck` repite unas acciones y se queda solo con las que siguen funcionando (comprobado en 7.2.3: la primera cadena del fader no sobrevivió a un reinicio y la del BPM sí; ninguna de las 135 cadenas de hasta 4 niveles del fader sobrevivió). Por eso la búsqueda llega ahora a 6 niveles y desplazamientos de 0x1000 (`--depth`, `--max-offset`), y si se repite el asistente para un campo tras reiniciar Rekordbox se guardan solo las cadenas que aparecen en ambas sesiones. Tampoco funcionó para el fader (búsquedas truncadas a 5000 cadenas, ninguna común). Siguiente enfoque: `--anchor bpm` busca solo caminos que salen de los objetos intermedios de una cadena ya comprobada como estable (la del BPM del mismo deck). Con el ancla salieron 142 cadenas, pero ninguna sobrevivió al reinicio. El usuario indica que la curva del fader es logarítmica: el filtro de "fader a la mitad" (15–85 % del rango) descartaba la ganancia real del motor; ahora basta con que quede estrictamente entre mínimo y máximo, se guardan las cadenas de hasta 10 direcciones candidatas (cada una con su `map`) y se muestra un diagnóstico de posibles vtables del objeto. Resultado: el fader del deck 1 es una variable global del módulo (f64, posición 0..1); el asistente ahora pone primero los candidatos dentro del módulo (marcados `[GLOBAL, estable]`) y omite el f32 que es la mitad alta de un f64. Cubre ruta ANLZ, BPM, posición (detecta unidades: s, ms o muestras), fader, EQ de graves, deck master (flag por deck e índice global) y crossfader.
- **Varias versiones de Rekordbox (pedido del usuario: «hay muchas versiones para mapear»; elegidas las opciones 1-4):** `memory/offset_store.py` busca la tabla de la versión EXACTA en este orden: (1) `<versión>.json` propio en `paths.user_offsets_dir()` (desarrollo: `data/offsets`; instalada: `%APPDATA%\<APP_ID>\offsets`) o en `rekordbox.offsets_dir`; (2) **descarga** de `<rekordbox.offsets_url o cloud.url/api/v1/offsets>/<versión>.json` (el servidor de `cloud/` lo sirve desde `OFFSETS_DIR`, por defecto `data/offsets`; `GET /api/v1/offsets` lista las versiones), guardada en la carpeta del usuario con `_source: download`; (3) **firmas** (`signatures.json`, local o descargado; `memory/signatures.py`): patrones de las instrucciones x64 que leen cada dato (dirección RIP-relativa) + el resto de la cadena; el resultado se guarda como `<versión>.json` con `_source: signatures`, que nunca tapa una descarga. Fallos de red/firmas se recuerdan 10 min. **Comprobaciones** (`memory/validation.py`): cada valor leído se comprueba (BPM 20-400, posición, controles dentro de su `map` ±10 %, ruta con «ANLZ», enumerados 0-255…); `None` (deck vacío) no cuenta; `rekordbox.disable_field_after` (100) lecturas imposibles seguidas desactivan el dato (`ReadResult.disabled`, se avisa en el estado); con offsets descargados o de firmas se hace además una lectura de prueba al conectar (`DeckReader.check_now`). Claves nuevas: `rekordbox.offsets_url`, `download_offsets`, `use_signatures`, `disable_field_after`. **Calibración en la app:** Opciones → «Calibrar Rekordbox…» (**solo administradores**, decisión del usuario, diciembre 2026: `cloud/account.can_calibrate`; `is_admin` de `/api/v1/me` se recuerda en `config/cloud.local.json` y vale sin conexión; para el resto el menú Opciones queda **oculto del todo**; sin `cloud.url` o con `RKBX_NO_LOGIN=1` se ve siempre; se hace administrador con `python -m rkbx_cloud set-admin CORREO`) (el asistente se movió a `rkbx_practice/offset_detect/` para que lo lleve la app instalada; `python -m tools.offset_detect` sigue funcionando): «Probar» enseña los valores en vivo. **Pedido del usuario (diciembre 2026): tabla deck × dato** (tema, BPM, posición, fader, EQ HI/MID/LOW, TRIM, COLOR por deck; crossfader y Beat/Color FX globales) que marca «✓ calibrado» o «falta», con **«Marcar lo que falta»** (al abrir se marca lo básico que falta en los decks 1-2) y **cada dato se guarda en cuanto termina** directamente en la carpeta del usuario (`_source: calibrated`; cancelar no pierde lo hecho; recalibrar un dato lo sustituye; ya no hay botón «Guardar» ni carpeta temporal); al acabar o cancelar, si se guardó algo, reconecta. `wizard.run(..., plan=[(dato, deck)], on_saved=…)`; `make_plan` mantiene el orden de la línea de órdenes; EQ HI/MID se pueden calibrar (`RANGE_SCANS`, `--fields eq`). **Deducción de los demás decks (pedido del usuario: «después de calibrar el deck 1, que intente todos los decks»):** al calibrar un dato de un deck, la ventana añade ese dato en los demás decks que falten (`plan_with_other_decks`); para cada (dato, deck) el asistente prueba primero direcciones deducidas del mismo dato ya calibrado en otro deck (`deduce_candidates`: pasos 0x8…0x100 en cada nivel de la cadena; EQ HI/MID a −0x10/−0x8 del LOW del mismo deck) y las **comprueba** con 2-3 acciones (`verify_deduced`: máximo/mínimo/mitad para controles, BPM escrito dos veces, tiempo dos veces, dos temas distintos para la ruta); si ninguna encaja, búsqueda completa. Visto en real con 7.3.0: misma organización que 7.2.3 (fader, EQ y TRIM globales f64 0..1; TRIM a −0x18 del fader) pero direcciones distintas y desplazamiento distinto para cada tabla (por eso no sirve copiar offsets de otra versión). **Visto en real: sin BPM, el deck se trata como vacío** (`live.empty_deck_without_bpm`) y no se ven tema, clave ni BPM aunque la ruta sí se lea: si pasa, el BPM calibrado no vale (en 7.3.0 quedaron 148 candidatos y se usó el primero). Firmas: se crean en el PC con `python -m tools.offset_detect --make-signatures` a partir de un `<versión>.json` que funcione y se comprueban con `--test-signatures` (`offset_detect/sigmaker.py`; instrucciones x64 RIP-relativas, también VEX; sin probar aún con un rekordbox.exe real).
- Un deck se considera parado si la posición no avanza en 0,3 s (la memoria puede no refrescarse en cada sondeo). Un deck parado cuenta como volumen 0 para las transiciones.
- Saltos: la posición cambia de forma distinta a la esperada por el tempo (`bpm actual / bpm del tema`) o retrocede → `DeckState.jumped`.

## 9. Ventana de práctica (UI)

- Selector de carpeta/playlist y botón para generar la sesión.
- Lista de la sesión: tema, BPM, Camelot; los temas cargados aparecen tachados.
- Clic sobre un tema tachado para destacharlo.
- Sugerencia siguiente destacada (marcar si es un comodín).
- Estado por deck: tema cargado, BPM, fader.
- Indicador de conexión con Rekordbox, versión detectada y modo (completo / limitado).
- Botón **Iniciar / Parar grabación** de sesión.
- Ventana siempre visible encima de Rekordbox; que se pueda redimensionar y compactar.

**Menú y módulos (pedido del usuario):** menú arriba al estilo Windows (Archivo · Práctica · Luces · Ver · Idioma · Ayuda, con atajos: Ctrl+G generar, Ctrl+R grabar, Ctrl+H histórico, Ctrl+L luces, Ctrl+E efectos, Ctrl+1/2 módulos, Ctrl+M compactar) y la ventana separada en **módulos** con pestañas: **Práctica** (probar las canciones: sesión, lista, sugerencia, decks, y la **grabación**; `PracticePage`) y **Luces** (botón grande encender/apagar, «Ahora / Último efecto / Destino», y botones grandes para Efectos por tema, Mis tiras, Simulador y Latencia; `LightsPage`). El módulo de luces **puede usarse solo** (decisión del usuario: pestañas + abrir solo): `ui.module` en config.json (`all`, `practice`, `lights`) o `python -m rkbx_practice ui --module luces`. **Multidioma (español e inglés, decisión del usuario):** `ui/i18n.py` con `tr()` (texto en español como clave, diccionario `EN`; sin traducción → español), menú Idioma guarda `ui.language` y **rehace la ventana al momento** dentro de la misma app (`MainWindow.rebuild`: la ventana nueva toma la conexión en vivo, la sesión, la grabación y las luces; antes se relanzaba el programa y fallaba con `python -m`); un test comprueba que todo texto con `tr()` tiene traducción y los mismos `{parámetros}`. **Luces en un lateral (pedido del usuario: el simulador dentro de la app, solo los efectos):** menú Luces → «Ver luces en la ventana (lateral)» (Ctrl+Shift+L) o botón «Ver luces aquí» del módulo Luces: panel acoplable (`QDockWidget`, se puede soltar como ventana aparte) con `QWebEngineView` (viene con PySide6, sin dependencia nueva) que carga el simulador interno con `?embed=1` (la página oculta cabecera, pruebas y registro: solo las tiras y el efecto actual). Activa las luces y envía también al simulador. Se recuerda en `ui.light_view`. Si falta QtWebEngine, abre el simulador en el navegador. Quedan en español los mensajes de diagnóstico del motor de luces, los resúmenes del histórico y las páginas del navegador (revisión y simulador).

**Cuenta obligatoria (decisión del usuario, diciembre 2026):** antes de la ventana principal, **pantalla de inicio** (`ui/login_window.py`, como `/entrar` de la web: tarjeta centrada, logo de barras + «MIXREPLAY», brillos difuminados, selector ES/EN) con pestañas **Entrar / Crear cuenta**. Crear cuenta: correo, contraseña (mín. 8) y casilla con el mismo texto que la web (términos + privacidad + declaración; los enlaces abren `<cloud.url>/terminos` y `/privacidad`, o `/en/terms`…); «He olvidado la contraseña» abre `/entrar` en el navegador. **Hay que confirmar el correo**: tras crearla, «Te hemos enviado un correo a X…» con **«Ya lo he confirmado»** (vuelve a pedir el token; el servidor da 403 `email_unconfirmed` mientras no esté confirmada) y **«Reenviar el correo»** (`POST /api/v1/auth/confirm/resend-login`, con correo y contraseña porque aún no hay token). Lógica sin Qt en `cloud/account.py` (`login_required`, `check_account`): con token guardado se llama a `/api/v1/me` en segundo plano (6 s de espera): responde → `last_check` en `config/cloud.local.json` y entra; **401/403** → olvida el token y pide entrar; **sin red o servidor caído** → entra con aviso discreto «⚠ Sin conexión» (chip de la cabecera) si la última comprobación tiene **< 30 días**, si no pide entrar. Sin `cloud.url` (`null`) o con la variable `RKBX_NO_LOGIN=1` no se pide cuenta (desarrollo, tests). Solo se aplica al abrir la ventana (comando `ui` y el programa instalado, que lanza `ui`): la CLI y los tests no hacen red por esto. **«Salir de la cuenta»** (Archivo o diálogo «Cuenta en la nube») cierra la ventana como siempre (guarda la grabación en curso y para la lectura en vivo) y vuelve a la pantalla de inicio; al entrar se abre una ventana nueva (`main_window.show_login` / `open_main_window`). Elegido así porque es lo más limpio: no queda ninguna ventana con datos de la cuenta anterior. El diálogo de la nube ya no tiene formulario de entrar con la cuenta obligatoria (solo plan, subida automática, «Abrir mi cuenta» y salir).

**Rediseño neón (pedido del usuario: «que la app se parezca a la web»):** `ui/theme.py` (`theme.install(app, nombre)`: fuentes, hoja de estilos y paleta) + `ui/neon.py` (fondo `NeonBackground` con la cuadrícula de 56 px y brillos de color, `LogoMark`/`brand`, `kicker` en mono, `title` en Unbounded, `glow` = brillo de los botones principales, `Segmented`). Fondo #07060B con cuadrícula (los diálogos la llevan como imagen en mosaico, `ui/assets/grid.png`), tarjetas `QFrame#card`/`#deckPanel`/`#suggestionPanel` (panel #0E0C16, borde #2A2638, 20 px), botón principal magenta con brillo, cian para la acción de entrar y la pestaña elegida, campos hundidos con borde que se ilumina en cian, BPM en JetBrains Mono cian, etiquetas en mono mayúsculas, flechas y ✓ en `ui/assets/*.png`. Ventana principal: cabecera con logo, estado de Rekordbox en píldora y chip de la cuenta; tarjetas «Sesión de práctica», sugerencia (contorno y velo del color de su estado), «Lista de la sesión» con leyenda, decks. Los colores de la lista conservan su significado (verde cargado, amarillo sugerencia, naranja comodín, rojo saltada). Histórico, nube y calibración con cabecera kicker + título. El complemento de luces hereda el tema sin cambios. Ver → Tema (Neón / Sistema (Windows)) cambia al momento y rehace la ventana (`rebuild`); `system` sigue funcionando (la pantalla de inicio tiene un estilo mínimo para él). **Temas Material y Rekordbox eliminados por decisión del usuario, diciembre 2026; los valores antiguos se tratan como neón** (`UiConfig.__post_init__` y `theme.normalize`). **Fuentes incluidas** (dependencia de archivos, no de Python): Unbounded (Medium/SemiBold/Bold), Inter (Regular/Medium/SemiBold/Bold) y JetBrains Mono (Regular/Bold), TTF estáticos de los repositorios oficiales, SIL OFL 1.1 con `ui/fonts/OFL.txt`; se cargan con `QFontDatabase.addApplicationFont` (`theme.load_fonts`); sin ellas, Segoe UI / Consolas. Van en el instalador (`packaging/rkbx_practice.spec`) y en `package-data`.

Implementación: `ui/main_window.py`. `ui/theme.py` con dos temas: `neon` (por defecto) y `system` (estilo normal de Windows; sin hoja de estilos propia, solo una paleta para lo que se pinta desde el código). `theme.apply(nombre)` actualiza los colores del módulo y devuelve la hoja de estilos; Menú Ver → Tema lo cambia al momento y lo guarda en `ui.theme`. Claves coloreadas según la rueda Camelot (`theme.camelot_color`). Colores de la lista (pedidos por el usuario, en tonos oscuros): **verde** = cargado (y tachado), **amarillo** = siguiente sugerencia (naranja si es comodín), **rojo** = sugerencia que se saltó (cargó otro en su lugar; sigue disponible y pasa a verde si luego se carga). El bucle de sondeo corre en un hilo y pasa los datos a la UI con señales Qt; la sesión solo se modifica en el hilo de la UI. Ajustes rápidos en la ventana: tolerancia de BPM, Camelot sí/no y exigencia. `--demo` simula los decks para probar la ventana sin Rekordbox. Botón **Histórico**: lista las sesiones grabadas y muestra el resumen (transiciones, cada ráfaga de cortes con ✓/✗ por corte y desfase medio, cada bass swap con compás/frase).

## 10. Histórico y detecciones

La grabación empieza y termina con el botón de la app. Cada sesión se guarda en `history/` como JSON.

### Contenido de una sesión

- Fecha y hora de inicio y fin.
- Carpeta/playlist de origen y ajustes usados (tolerancia BPM, Camelot, etc.).
- Temas en orden de carga, con hora y deck.
- Lista de transiciones, fader cuts y bass swaps (abajo).

### Audio de la sesión (pedido del usuario: «grabar en audio y consultar interactivamente para escuchar las mezclas»)

- Controladora del usuario: **DDJ-FLX4** (o DDJ-400). Captura elegida por el usuario: **lo que sale por la controladora**, sin cables (loopback WASAPI de esa salida). Si Rekordbox usa el driver ASIO, Windows no ve ese audio: `audio test` lo detecta («Silencio») y el README explica las alternativas (driver WASAPI o cable a la entrada de línea con `loopback: false`). **Sin comprobar en real.**
- Dependencias nuevas (extra `audio`, indicadas al usuario): `soundcard` (WASAPI con loopback), `soundfile` (FLAC/WAV/OGG con libsndfile) y `numpy`. Sin ellas la sesión se guarda sin audio y se indica el motivo (`audio.error` en el JSON, aviso en la ventana).
- `audio/recorder.py`: hilo propio, bloques de `block_ms` escritos directamente al archivo (una sesión larga no ocupa memoria); `started_at` = hora real del primer bloque, para alinear con los eventos; si la captura va > 0,5 s por detrás del reloj (el loopback no entrega datos en silencio) se rellena con silencio (`padded_s`); forma de onda resumida en `<sesión>.peaks` (1 byte por pico, `peaks_per_s`). COM se inicia en el hilo de captura. Nunca para la app.
- Archivos de una sesión con el mismo nombre base (`SessionRecorder.start` lo reserva): `session-AAAAMMDD-HHMMSS.json`, `.flac`, `.peaks`. En el JSON, bloque `audio` (archivo, `started_at`, duración, dispositivo, `padded_s`, `error`).
- **Revisión en el navegador** (decisión del usuario; `review/server.py` + `review.html`, solo biblioteca estándar, 127.0.0.1:`review_http_port`): lista de sesiones, forma de onda de toda la sesión + zoom (rueda / + −) con temas cargados, transiciones (bandas azules), fader cuts (✓ verde / ✗ rojo por corte), bass swaps (triángulo morado), cursor naranja; lista de eventos con clic para escuchar desde ahí (con unos segundos antes); **Mezcla ⏭/⏮** salta entre transiciones; «Sonando: …» según la última transición. El audio se sirve con peticiones por rangos (saltar a cualquier punto); solo se sirven archivos del histórico referenciados por su JSON. Se abre con `history review` o el botón **🎧 Escuchar en el navegador** del Histórico.
- **Parada automática por silencio (pedido del usuario):** si deja de sonar `audio.auto_stop_silence_s` (300 s = 5 min; 0 = desactivado) seguidos, la grabación se para sola y se **corta desde donde dejó de sonar**: tras haber sonado algo, los bloques en silencio (pico < `audio.silence_threshold_db`, −50 dBFS) se guardan aparte (int16 en memoria, ~50 MB como mucho) y solo se escriben si vuelve el sonido; al pararse sola se descartan. La sesión acaba a esa hora (`ended_at`) y se quitan los eventos posteriores. Si no ha sonado nada desde el principio no se para (seguramente el dispositivo no recibe audio). **Silencio inicial (visto en real por el usuario: grabar sin dar al play guardaba audio vacío):** no se graba nada hasta el primer bloque con sonido; `started_at` del audio es esa hora (`skipped_leading_s` en el JSON) y los eventos anteriores salen en la revisión como «antes del audio». Si nunca suena, no queda archivo de audio (`audio.error` = «no sonó nada mientras se grababa»). Parada a mano: se conserva el silencio final. La ventana avisa («N s sin sonido, se para sola en …») y al pararse muestra el motivo; `live --record` igual. En el JSON: `audio.auto_stopped`, `audio.discarded_silence_s`.
- **% de EQ en cada momento (pedido del usuario: «para saber cómo mejorar»):** se leen también `eq_mid` y `eq_high` (7.2.3: misma tabla que LOW, ya conocida). Mientras se graba, `history/mixer_log.py` guarda faders, HI/MID/LOW y si suena cada deck en `<sesión>.mix.json` (una muestra al cambiar > 0,004, como mucho cada 50 ms, y cada 2 s aunque no cambie; `mixer_file` en el JSON de la sesión). En la página de revisión: la mesa (vista Real, abajo en §17) con knobs y faders de cada deck en cada momento y aviso si suenan graves de dos decks; en cada transición, segundos de **choque de graves** (los dos decks se oyen con LOW > 35 %; aviso si ≥ 1,5 s) y EQ con que empezó el entrante.
- `list_sessions` y la página de revisión ignoran `<sesión>.mix.json` (solo nombres `session-…` sin puntos).
- **Efectos, ganancia y loops (pedido del usuario, diciembre 2026; decisiones: grabarlos y revisarlos + eventos en la lista; Beat FX y Sound Color FX; loops deducidos de la posición):**
  - **Loops** (`detection/loops.py`, sin offsets nuevos): dos saltos atrás seguidos **desde el mismo punto al mismo punto** (± `detection.loop_position_tolerance_s`, 0,08 s) = loop; un hot cue o saltar a un mismo cue desde sitios distintos no lo es. Longitud = tiempo real de una vuelta × BPM / 60, redondeada a 1/32…64 beats (±12 %); si se parte/dobla (mismo inicio) se guarda la secuencia (`lengths`). Empieza una vuelta antes del primer salto; acaba al pasar del fin del loop, si no vuelve a saltar en 1,5 vueltas, si salta a otro sitio o cambia el tema. No se ven loops de 1/16 de beat o menos (pocos sondeos por vuelta).
  - **Efectos** (`detection/effects.py`): Beat FX = intervalo ON→OFF con efecto, beats usados, canal (y su deck) y nivel máximo; Sound Color FX = por deck, intervalo con el knob COLOR a más de `detection.color_fx_threshold` (0,06) del centro, con lado (`low` = izquierda, `high` = derecha) y lo máximo girado. Más cortos que `detection.fx_min_duration_s` (0,25 s) se descartan.
  - **Offsets nuevos (opcionales, sin ellos no se graba nada de efectos):** por deck `gain` (TRIM) y `color_fx` (knob COLOR), 0..1 con 0,5 = centro; globales `color_fx_type`, `beat_fx_on`, `beat_fx_type`, `beat_fx_beat`, `beat_fx_level`, `beat_fx_channel`. Los enumerados llevan `labels` (valor → nombre; sin nombre = `#n`). Se buscan con el asistente `tools/offset_detect` en el PC con Rekordbox abierto. **Pendiente: buscarlos en 7.2.3 con la DDJ-FLX4** (pista: en la zona de los faders solo hay faders y gain).
  - Sesión: listas `loops`, `beat_fx`, `color_fx` (ver `history/recorder.py`; `history show` las resume). Registro del mezclador v2: `dN_gain`, `dN_color`, `fx_on`, `fx_level`. Revisión: eventos en la lista (clic para escuchar), bandas en la línea de tiempo (loops naranja #FF9F43, Beat FX magenta, Color FX lima #C6FF3D; el violeta ya es de los bass swaps), TRIM/COLOR/panel Beat FX en la mesa («🔁 LOOP n» en el plato); lo que no tiene datos se oculta. La demo (`--demo`) simula un loop, un Beat FX y un barrido de COLOR por tema.
- CLI: `audio devices`, `audio test [--seconds]`, `history review [sesión] [--port] [--no-browser]`.

### Volumen efectivo de cada deck

`volumen = fader_canal` (si el crossfader está activado: `fader_canal × factor_crossfader` según el lado del deck).

### Transiciones (intervalos de tiempo)

- **Inicio**: el fader del deck entrante sale de cero (supera `fader_zero_threshold`).
- **Fin**: el fader del deck saliente llega a cero. Si nunca baja del todo, la transición termina cuando el entrante supera al saliente y se mantiene así `transition_stable_s` segundos.
- **Toques de pre-escucha**: si un deck que no estaba sonando sube y vuelve a cero en menos de `preview_touch_max_ms`, se descarta.
- Los cortes secos (cambio en un compás) también son transiciones, de duración muy corta.
- Datos guardados: hora de inicio y fin, duración, deck y tema saliente y entrante, BPM, Camelot de ambos y si eran compatibles.

Implementación (`detection/transitions.py`):

- Una bajada a cero del saliente se confirma si dura más de `cut_max_beats`; si vuelve antes es un fader cut y la transición sigue.
- "Nunca baja del todo" = el entrante lleva `transition_stable_s` por encima del saliente **y** el saliente lleva `transition_stable_s` sin bajar; el fin se fecha en el cruce.
- Corte seco: el saliente se va y el entrante aparece con menos de un compás (o de `preview_touch_max_ms`) de diferencia.

### Fader cuts

- El fader de un deck que **ya estaba sonando** baja por debajo de `fader_zero_threshold` y vuelve a subir en menos de `cut_max_beats`.
- Cortes separados por menos de `cut_group_gap_beats` se agrupan en una ráfaga.
- Guardar: hora, deck, número de cortes y si cada uno cayó a tiempo según la rejilla de beats.

Implementación: "ya estaba sonando" = al menos un beat por encima del umbral. "A tiempo" se mide en el instante de la bajada, con `on_beat_tolerance_ms`; se guarda también el desfase en ms. Se usa el volumen efectivo, así también cuentan los cortes con crossfader (si está activado).

### Bass swaps

- El EQ de graves de un deck baja mientras el de otro sube, y se cruzan dentro de `bass_swap_window_beats`.
- Guardar: hora, decks implicados y si coincidió con inicio de compás o de frase (usando el análisis de frases de Rekordbox).

Implementación: "baja"/"sube" = cruza `eq_low_threshold` (con 0,02 de histéresis); ambos decks deben sonar. Compás/frase se evalúan en la posición del deck entrante cuando suben sus graves.

## 11. Luces con ESP32 (implementado; ESP32 recibiendo comandos, pendiente de probar con las tiras)

**Ahora es un complemento aparte** (sección 18): el código está en `src/rkbx_lights/` (lo que abajo se llama `lights/…` es `rkbx_lights/…`, y `ui/layout_dialog.py`, `ui/stage_dialog.py`, `ui/lights_editor.py` están en `rkbx_lights/ui/`; la pestaña y el menú Luces en `rkbx_lights/ui/page.py`).

Diseñar el resto del código para que añadir esto después sea sencillo.

- **Archivo de eventos por tema**, generado a partir del análisis de Rekordbox (rejilla, frases, forma de onda por bandas en los archivos ANLZ). Eventos en **beats**, no en segundos, para que sigan cuadrando con cambios de pitch. Editable a mano.
- **En directo**: el deck que manda es el de mayor volumen efectivo; en empate, el último que entró. Al llegar a cada evento se envía el comando, adelantado según `latency_compensation_ms`.
- **Transporte**: UDP. **Decisión del usuario:** el ESP32 se une a una Wi-Fi predeterminada (la de casa, en `include/secrets.h`, fuera de git) y, si no la hay o no conecta en 15 s, crea su propia Wi-Fi (el PC se conecta a ella). Se anuncia por mDNS como `rkbx-luces.local`; `lights.esp32_ip` admite lista de IPs/nombres (por defecto `["rkbx-luces.local", "192.168.4.1"]`), los nombres se resuelven en segundo plano cada 30 s y se envía a cada IP distinta. Los efectos están preprogramados en el ESP32.
- **Comandos** (propuesta de formato, a confirmar):
  - `{"fx": "flash", "color": "rojo", "dur_ms": 200}` — color y duración.
  - `{"fx": "strobe", "dur_ms": 1000}` — solo duración.
  - `{"fx": "rainbow", ...}` — parámetros por definir.
- Cada efecto tiene su propio conjunto de parámetros; el formato debe admitir parámetros distintos por efecto.

Implementación (`src/rkbx_practice/lights/`):

- `structure.py` (pedido por el usuario: «análisis profundo» y efectos que cuadren con lo que pasa; sin análisis espectral propio, con la forma de onda de **3 bandas** de Rekordbox): energía de graves/medios/agudos por beat (normalizada al percentil 95) y **papel** de cada sección (frase de Rekordbox, partida si hay un cambio fuerte de energía dentro): `intro`, `groove`, `peak`, `breakdown` (sin graves), `buildup` (sin graves y medios/agudos subiendo, o frase Up), `drop` (vuelven los graves tras breakdown/buildup; **regla del usuario: Up → Chorus = drop**) y `outro`. Umbrales relativos al nivel normal de graves del tema (percentil 80).
- Generación por papel (`show.generate_show`, formato de archivo v2): efecto del papel al inicio de cada sección; en un drop, `drop_hit` (golpe) en el primer beat y el efecto de `drop` en el segundo; en una subida que acaba en drop, `pre_drop` en el último compás. Valores especiales en parámetros: `until_next` (ms hasta la siguiente sección, calculado al generar) y `live` (BPM real del deck al enviar). Reglas por papel en `lights.rules` (por defecto en `show.DEFAULT_RULES`). Los archivos de la versión 1 sin eventos manuales se regeneran solos.
- **Montaje (decisión del usuario): 3 tiras con 3 secciones cada una = 9 zonas** (`lights.layout`; tira 1 → zonas 1-3, tira 2 → 4-6, tira 3 → 7-9).
- **Mantenimiento del montaje (pedido del usuario: un día 3 tiras, otro 4; un día 3 segmentos, otro 4):** ventana **Mis tiras…** (`ui/layout_dialog.py`). **Pedido del usuario: visual y nada técnico** → una tarjeta por tira con su dibujo (partes de colores con su número y los puntos de luz), botones grandes − / + para «Puntos de luz» (1-300; tooltip: en WS2811 de 12 V cada grupo de 3 LEDs = 1) y «Partes» (1-8, como mucho tantas como luces y 32 en total), ✕ para quitar, «＋ Añadir tira» (**hasta 8**), **pin elegible por tira** (pedido del usuario: «los pines se eligen una vez y luego se pueden cambiar»; desplegable «Cable de datos en el pin» con los pines seguros 4, 13, 14, 16-19, 21-23, 25-27, 32, 33, los de otras tiras en gris; FastLED necesita el pin al compilar, así que `addStrip` en main.cpp tiene un caso por pin y los controladores se crean al arrancar: cambiar pines o nº de tiras guarda en NVS y **reinicia el ESP32**, píxeles/partes se aplican al momento; probar en la ventana no reinicia, Cancelar deshace; la ventana avisa de que hay que pulsar «Guardar» para que el ESP32 use tiras o pines nuevos. **Visto en real:** una tira nueva (GPIO 14) no se encendía porque al cambiar el montaje las zonas se vacían (y el ESP32 se reinicia) y no se volvía a mandar nada hasta el siguiente cambio de sección: ahora `LightsEngine.resync()` reenvía el efecto actual al momento y, si hubo reinicio, otra vez a los 4 y 8 s), píxeles hasta 1000 y como mucho 64 zonas (máscara de 64 bits), clic en una parte = se enciende en las luces (flash de su color en esa zona), «✨ Probar en las luces» (efecto `identify`, mismos 8 colores que la ventana) y «Guardar». `lights.layout` pasa a `{"strips": [{"leds": 14, "segments": 3, "pin": 25}, …]}` (`lights/layout.py`; el formato antiguo se sigue leyendo). Zonas numeradas tira a tira; `section:N` = el segmento N de cada tira que lo tenga. Comando nuevo `layout` (el ESP32 lo aplica sin reiniciar, ajusta los controladores de FastLED con `setLeds` sobre búferes de tamaño máximo y lo guarda en NVS con `Preferences`); se envía al guardar y cada vez que se activa «Luces». El simulador lo aplica también. Firmware: `StripLayout`, `Engine::setLayout`, máscara de zonas de 32 bits; probado en `test_host`. Parámetro `zones` en cualquier comando: `all`, `odd`/`impares` (1,3,5,7,9 = tablero de ajedrez), `even`/`pares`, `strip:N`, `section:N` o lista `1,5,9`; cada zona guarda su estado. Protocolo completo para el ESP32: `docs/protocolo_luces.md`.
- **Diseñador de escenario (pedido del usuario: «ubicar las luces»; decisiones: que los efectos lo usen, vista desde arriba, mover arrastrando + girar + cambiar el sentido, sin foto de fondo):** ventana **Escenario…** (`ui/stage_dialog.py`, menú Luces y botón del módulo Luces): sala con cuadrícula de 1 m, cada tira con sus partes de colores y flecha en la entrada del cable de datos; arrastrar (Mayús = cada 10 cm), girar (±15°/±90°, rueda; Mayús = 5°), «Cambiar el sentido», largo en cm, ancho/fondo de la sala; Probar ola/persecución; cambios en vivo sin guardar (Cancelar deshace). En `lights.layout`: por tira `x`, `y` (0..1), `angle`, `reverse`, `length_cm` (por defecto píxeles × 5 cm) y `"stage": {"width_m", "depth_m"}` (4 × 3). El comando `layout` lleva `x`, `y`, `angle`, `len` (fracción del ancho), `rev` y `aspect`; el ESP32 lo guarda en NVS (`geom`) y calcula la x en la sala de cada luz (`Engine::stageX`): la ola usa esa x (antes: posición en la tira + desfase por tira) y la persecución recorre las zonas ordenadas por la x de su centro. El simulador dibuja la sala desde arriba con cada luz en su sitio. «Mis tiras» conserva la posición al cambiar píxeles/partes/pin. **Formas (pedido del usuario: arco, círculo, esquina en L y rectángulo):** `shape` por tira (`line`/`arc`/`circle`/`corner`/`rect`) con `bend` (grados del arco o del giro de la esquina; por defecto 180/90; negativo = hacia el otro lado), `split` (dónde dobla la esquina) y `ratio` (ancho/alto del marco); misma geometría en `layout.shape_local`, el simulador y el firmware (`rl::shapeLocal`, probado con los mismos puntos en C++ y Python); el ESP32 precalcula la x de cada luz (`sx_`, uint16) al cambiar el montaje. En Escenario: desplegable «Forma», curvatura, giro, dónde dobla, proporción y «⇅ Hacia el otro lado». **Placas en el escenario (pedido del usuario: «deben salir también los controladores que tiene cada tira»):** cada ESP32 es una caja de su color («ESP32» + nombre) con un cable discontinuo hasta la entrada de datos de cada tira suya y el pin; se arrastra a su sitio (`controllers[].x/y`, por defecto en fila junto a la pared de abajo; no afecta a los efectos) y el panel muestra «Conectada a Placa · pin N» (se cambia en «Mis tiras…»). **Alinear (pedido del usuario):** Ctrl+clic elige varias tiras y placas (Ctrl+A / «Elegir todo»); se arrastran juntas; botones ⤒ arriba, ⤓ abajo, ⇹ misma altura, ⇤ izquierda, ⇥ derecha, ⇳ misma columna, por la caja que ocupa cada elemento (forma incluida; `layout.align_offsets`); con una sola, contra la pared de la sala (o su centro). **Visto por el usuario: «no veo cómo añadir las formas»** (el desplegable quedaba abajo del panel con scroll) → barra de herramientas encima del plano: botones de forma (━ ◠ ◯ ┗ ▭; se aplica a todas las tiras elegidas), «＋ Cabina DJ», «＋ Altavoz», 🗑 y **zoom** (− / % / + / ⤢ ajustar; rueda = zoom alrededor del ratón, **Ctrl+rueda = girar** (antes la rueda giraba), arrastrar el fondo o botón central = desplazar la vista, Ctrl+0 / Ctrl++ / Ctrl+−). **Cabina DJ y altavoces (pedido del usuario):** solo de referencia (no afectan a los efectos), `lights.layout.objects` = `[{kind: booth|speaker, x, y, angle, width_m, depth_m}]` (por defecto 1,6 × 0,7 m y 0,4 × 0,4 m; `layout.StageObject`), se eligen, arrastran, giran, alinean y quitan (Supr) como lo demás, con su tamaño en el panel; `set_layout(objects=None)` los conserva desde otras ventanas; el simulador los dibuja (le llegan con /config, no por UDP: el ESP32 no los recibe). **Visto por el usuario: «el área sigue siendo insuficiente aunque se haga zoom hacia atrás, apenas cabe 1 controlador y 1 mesa»** (la sala de 4 × 3 m limitaba las posiciones y las placas tenían tamaño fijo en píxeles) → la **sala crece sola**: se puede arrastrar fuera y al soltar (o al girar, alinear, añadir, cambiar el largo) se agranda con 20 cm de margen y se corre si algo sale por arriba/izquierda (`layout.room_to_fit`); cambiar el tamaño a mano conserva los metros de cada cosa y no deja encoger por debajo del contenido; las placas se dibujan a tamaño real (0,30 × 0,16 m, entre 22 y 64 px); la ventana se puede maximizar y abre casi a pantalla completa.
- **Varias placas ESP32 (pedido del usuario; decisión: cada placa con sus tiras, sala y efectos comunes):** `lights.layout.controllers` = `[{"name", "address"}]` (hasta 4; la 1 usa `lights.esp32_ip` si no lleva dirección; la N, `rkbx-luces-N.local`) y `controller` por tira. Las tiras se agrupan por placa (las zonas de cada placa van seguidas; hasta 8 tiras por placa, 32 en total, 64 zonas); pines por placa. `UdpSender` con grupos (`set_groups`, `send(cmd, group=i | "extra")`): los efectos van a todas las placas; el montaje, a cada una con sus tiras + `zone0`, `segs` (partes de todas las tiras) y `cx` (‰) (`layout.board_commands`); el simulador recibe el montaje completo. El firmware interpreta `zones` con la numeración común y ordena la persecución con los centros de todas las zonas; dibuja solo las suyas (`Engine::setGlobal`, NVS `glob`). **Identificación de las placas (pedido del usuario: «un nombre fijo solo funcionaría para 1»):** todas llevan el **mismo firmware**; cada una se llama `rkbx-luces-<id>.local` (id = últimos 3 bytes de la MAC, `ESP.getEfuseMac`; se ve en el monitor serie) y responde a `{"fx":"hello"}` por difusión con `{"rkbx":"luces","id","host","ip","strips","zones","zone0","ap"}` (antes había entornos `placa2..4`/`BOARD_NUMBER`, quitados). App: `lights/discovery.py` (`discover` por broadcast a 255.255.255.255, 192.168.4.255 y el /24 de cada interfaz; `send_to`); `Controller.board_id` (`id` en config); `controller_targets` → grupos `id:<id>` (+ direcciones opcionales) y, con una sola placa sin id, `auto` (la única que responda); `UdpSender` resuelve `id:`/`auto` buscando en la red en segundo plano cada 30 s. «Mis tiras» → **🔍 Buscar placas** (`FindBoardsDialog`): lista las que responden (id, IP, tiras, Wi-Fi propia), «Usar como» Placa N / Placa nueva / No usar (`suggest_assignment`/`apply_assignment`: las ya enlazadas se quedan, las demás a las placas sin id y luego nuevas; un id solo en una placa) y **💡 Parpadear** (strobe blanco 3 s a esa IP). La ficha de placa tiene Nombre, Identificador y Dirección (opcional). **Visto en real: «no veo que la tira cambie»** (con el firmware nuevo la placa ya no se llama `rkbx-luces.local` y, si la búsqueda no obtiene respuesta, no había adónde enviar) → **difusión de reserva**: si una placa no aparece (con id/nombre sin resolver; una IP fija de reserva como 192.168.4.1 no cuenta), `UdpSender` envía los efectos también a las direcciones de difusión (`broadcast_fallback`; el montaje de una placa concreta solo si es la única); la línea de estado lo dice. Diagnóstico: `python -m rkbx_practice lights find [--blink]` (placas que responden, adónde enviaría la app, parpadeo de prueba). **Placa maestra (pedido del usuario: que todas estén en la misma red aunque no encuentren la Wi-Fi de casa):** orden al arrancar: Wi-Fi de casa (15 s) → buscar la Wi-Fi `RKBX-LUCES` de otra placa y unirse (cliente, DHCP 192.168.4.x) → si no hay, esperar 0,5-4,5 s (sale del id, distinto en cada placa) y volver a buscar → si sigue sin haber, crear `RKBX-LUCES` en 192.168.4.1 (maestra, modo AP+STA, hasta 8 conexiones). Durante su primer minuto la maestra escanea cada 15 s: si hay otra maestra con MAC menor, se reinicia y se une a ella (arranques simultáneos). Un cliente sin conexión 20 s se reinicia (la maestra se apagó: repite la secuencia). La respuesta a `hello` lleva `net` (`home`/`master`/`client`) y «Buscar placas» muestra «maestra» / «unida a la maestra». El PC se conecta a `RKBX-LUCES`. **Sin comprobar en real** (que el AP del ESP32 reenvíe los paquetes entre el PC y las placas unidas, incluida la difusión de «Buscar placas»). En «Mis tiras»: fichas de placa (nombre, dirección, quitar → sus tiras pasan a la anterior), «＋ Añadir placa» y «Va en la placa» en cada tira. Cola de comandos del ESP32: 32 (cada comando ocupa ~600 bytes). `main.cpp` comprobado con `g++ -fsyntax-only` con ArduinoJson real y sustitutos de Arduino/FastLED (no hay PlatformIO aquí).
- Efectos del catálogo: de fondo `color`, `off`, `pulse` (latido al BPM), `breathe`, `alternate` (pares/impares se turnan en cada beat), `chase` (la luz recorre las zonas); temporales `flash`, `strobe` (`hz`), `rainbow`, `build` (tensión creciente hasta el final), `prebuild` (carga progresiva de las tiras). **Nunca estático (pedido por el usuario):** todos los fondos por defecto se mueven; solo el apagón antes del drop es quieto. Efectos de movimiento añadidos: `wave` (ola que recorre las tiras al BPM) y `twinkle` (destellos aleatorios). Reglas por defecto: intro ola lenta (4 beats), groove alterna pares/impares, pico persecución, breakdown destellos en todas las zonas, subida build + strobe en el último compás, outro ola muy lenta (8 beats). Formato de archivo v4. **Subida → drop (Up → Chorus), pedido por el usuario:** apagón (`blackout`: `off`, `beats` beats antes del drop, por defecto 1) y en el drop se encienden con un efecto **en movimiento** (`drop`: persecución roja rápida, `beats: 0.5`). El golpe blanco (`drop_hit`) queda desactivado (`fx: null`); si se activa, va en el primer beat del drop y el efecto de drop en el segundo. Formato de archivo v3 (los v1/v2 sin eventos manuales se regeneran solos).
- `analysis.py`: rejilla (`PQTZ`), frases con tipo (`PSSI`: Intro/Up/Down/Chorus/Outro o Verse/Bridge según el mood) y energía de graves por beat (`PWV7` de 3 bandas en .2EX; si no, altura de `PWV5`). Cambios de energía: en inicio de compás, media de 16 beats antes/después; `drop` si sube ×1,8, `break` si baja a ×0,55; separados ≥ 32 beats.
- `show.py`: archivo `data/lights/<track_id>.json` (`lights.events_dir`), eventos en beats con `label`, `source` (`phrase`/`energy`/`manual`), `fx` (o `null`) y `params`. Se genera con `lights.rules` (etiqueta → efecto; «Verse 2» usa la regla «Verse»); si frase y cambio de energía coinciden, queda uno («Chorus + drop») con la regla del cambio.
- `engine.py`: manda el deck de más volumen efectivo (empate: el último que entró). **Un deck parado cuenta como volumen 0** (visto en real: el fader 2 arriba sin sonar se tomaba como principal); lo mismo al elegir el tema desde el que empieza la sesión. La posición se adelanta `latency_compensation_ms` × (bpm actual / bpm del tema) y se disparan los eventos cruzados desde el sondeo anterior. Nunca dispara eventos atrasados: tras un salto, cambio de deck o tema, o con el deck parado, solo resincroniza.
- **Efectos básicos (pedido por el usuario):** `lights.fallback` (por defecto ola azul/morada al BPM) mientras suena un tema **hasta que se cargan sus eventos** (preparando archivo, leyendo rejilla) o si no tiene; `lights.idle` (destellos suaves) cuando no suena nada o el deck que manda está vacío. Cada uno se envía una sola vez por situación. Al engancharse a un tema ya empezado (tema nuevo, cambio de deck, salto/hot cue) se envía el último efecto **de fondo** de la sección actual (`BACKGROUND_FX`; los temporales como flash/strobe/build no se repiten a destiempo) o, si aún no hay ninguno, el básico.
- **Latencia (pregunta del usuario):** (1) los eventos que caen entre dos sondeos se programan con `threading.Timer` para salir en su milisegundo exacto (antes podían salir hasta `poll_interval_ms` tarde); (2) los efectos rítmicos (`BEAT_FX`) llevan `phase` y cada compás se envía `sync` (BPM y fase reales) para que el ESP32 no se desfase aunque cambie el pitch; (3) botón **Latencia…**: metrónomo (flash de 80 ms en cada beat, silencia los efectos del tema) y ajuste en vivo de `latency_compensation_ms`, que se guarda en config.json (`config.save_value`).
- **Paleta por tema y drops por intensidad (pedido del usuario: mismos tonos en una canción, pero el Chorus no siempre igual):** colores `$primary`/`$secondary`/`$accent` sacados de la tonalidad Camelot (`palette.py`; sin tonalidad, hash del ID). Drops y picos tienen `intensity` (graves, agudos y contraste con la sección anterior) → `tier` suave/medio/fuerte, con reglas `drop_soft|medium|hard` y `peak_soft|medium|hard`; cada una puede ser una lista de variantes que se van alternando en los drops sucesivos del tema (`occurrence`). `drop`/`peak` sueltos en config.json valen para todas las intensidades. Formato de archivo v5.
- **Subidas encadenadas (pedido del usuario: varios `build` seguidos no lucen):** si hay varias secciones `buildup` seguidas, la primera lleva un único efecto nuevo **`prebuild`** (cada tira se va «cargando» de principio a fin, con borde brillante, `dur_ms` hasta la última subida) y no se repiten builds; la última hace el `build` final. Antes del drop: `build` → `pre_drop` (strobe, el compás anterior al apagón) → **apagón** (`lights.rules.blackout.beats`; el usuario pidió primero ≥ 4 beats y luego probar **2 o 3**: por defecto 3) → drop. `prebuild` implementado en app, simulador y firmware (`Fx::Prebuild`, probado en `test_host`). Formato de archivo v8 (apagón de 3 beats; los anteriores sin eventos a mano se regeneran solos). **Corrección del usuario: el prebuild solo con frases «Up» seguidas que acaban en un drop (Up → Up → Chorus); Up → Down → Up, o Up → Up sin drop detrás, no son cadena** (cada subida hace su build). Formato v9. **Pedido del usuario: «algún Up → Chorus tiene poca pegada; apagar las luces que lucen poco: oscuridad → luz → oscuridad»** → parámetro nuevo `floor` (0..1, brillo de la parte apagada) en `pulse`, `alternate`, `chase` y `wave` (app/simulador y firmware; sin indicar = el de siempre: 25 %, 35 %, 6 %/40 %, 25 %); los `drop_*` y `mini_drop` llevan `floor: 0` (config.json y `DEFAULT_RULES`). Formato v10.
- **Intensidad máxima (pedido del usuario: «en sitio muy oscuro mucha luz produce el efecto contrario»):** `lights.brightness` (0-100 %, por defecto 100); en el módulo Luces, deslizador «🔆 Intensidad máxima» (5-100 %) con atajos 🌙 15 % · ◐ 50 % · ☀ 100 %; se envía tras 150 ms sin mover y se guarda en `config.local.json`. Comando `{"fx":"brightness","level":N}`: el ESP32 lo aplica con `FastLED.setBrightness` usando curva cuadrática (`brightnessFromPercent`: más detalle en valores bajos; 50 % → 64/255) y lo guarda en NVS (`bright`), así lo recuerda al reiniciar; el simulador aplica la misma curva. Se reenvía al activar «Luces» (junto con el montaje).
- **Minidrops (pedido del usuario con captura de Rekordbox):** dentro de secciones con bombo (groove/pico/drop), un hueco de 1-8 beats con graves < 0,35 (relativo al nivel normal) y graves ≥ 0,6 antes y después, que vuelve en inicio de compás (±1 beat) → `mini_blackout` (`off`, como mucho `beats: 4` antes de la vuelta) y, al volver el bombo, `mini_drop` (lista de efectos en movimiento que se alternan: persecución, alternancia, ola rápida, con `$accent`). No se aplica a los drops que vienen de una subida (ya tienen su apagón). Se ven en `lights show` y como franja negra en la línea de tiempo. Formato de archivo v6.
- **Firmware ESP32** (`esp32/rkbx_lights`, PlatformIO; placa del usuario: ESP32-WROOM-32D «ESP32D»): Wi-Fi de casa (`secrets.h`, IP fija opcional) o, si no conecta, AP propia `RKBX-LUCES` en 192.168.4.1; mDNS `rkbx-luces.local`; UDP 4210 con **AsyncUDP** (por eventos) → **ArduinoJson 7** → cola FreeRTOS → `loop()` aplica y dibuja a 200 fps con **FastLED 3.7** (RMT, 3 tiras WS2811 de 12 V en GPIO 25/26/27, `config.h`). Wi-Fi sin ahorro de energía (latencia). Mismo JSON por el puerto serie (una línea por comando) para probar sin Wi-Fi. La lógica de efectos está en `lights_core.{h,cpp}` sin dependencias de Arduino y replica la del simulador (incluidos `phase` y `sync`); se compila y prueba en el PC (`esp32/test_host`, `tests/test_esp32_core.py`). PlatformIO es herramienta nueva (indicada al usuario); alternativa con Arduino IDE en `esp32/README.md`.
- `udp.py`: JSON por UDP no bloqueante a `esp32_ip:esp32_port`; los errores de red se registran y no paran nada.
- `manager.py`: caché de archivos para el bucle en vivo (nunca lee el disco en el bucle); si un tema no tiene archivo, se genera en segundo plano la primera vez que suena.
- Catálogo de efectos y parámetros por defecto en `lights.effects`; reglas en `lights.rules` (ambos en config.json).
- Ventana: casilla **Luces** (activar en directo) y botón **Efectos…** (editor por tema: compás, tiempo, sección, efecto, parámetros, Probar, Añadir/Quitar, Regenerar, Guardar). Encima de la tabla, **línea de tiempo** (pedida por el usuario): frases en bandas de colores, curva de energía de graves, drops/breaks en línea discontinua, eventos como triángulos y cursor de reproducción naranja si el tema está sonando; clic = seleccionar evento (o preparar el compás para añadir), tooltip con compás/tiempo/sección.
- CLI: `lights show <tema> [--regenerate]`, `lights send <fx> color=rojo dur_ms=200 [--simulator]`, `lights simulate`, `lights debug [--simulator]` (en vivo: imprime por qué se envía o no cada efecto). `lights regenerate [--playlist X] [--only-existing] [--force]`: rehace los archivos de efectos con el análisis y las reglas actuales (conserva los que tienen eventos a mano salvo `--force`).
- Diagnóstico: `LightsEngine.status` explica en todo momento qué pasa (luces desactivadas, faders abajo, deck sin tema o sin posición, preparando archivo, leyendo rejilla, sin eventos con efecto, parado, próximo evento y en cuántos segundos); `LightsManager.problems` guarda por qué un tema no tiene archivo (sin ruta de análisis o ANLZ ilegible). La ventana lo muestra bajo la lista y en el tooltip de «Luces».
- **Simulador en el navegador** (pedido por el usuario antes de pasar al ESP32; `lights/simulator.py` + `lights/simulator.html`, solo biblioteca estándar): hace de ESP32. Escucha UDP en `127.0.0.1:lights.simulator_port` (4211) y pasa los comandos a la página `http://127.0.0.1:lights.simulator_http_port/` (8765) por Server-Sent Events. La página dibuja la tira (en línea o en anillo, `simulator_leds` LEDs) y ejecuta `color`, `off` (color base, con fundido), `flash` (decae en `dur_ms`), `strobe` (`hz`, por defecto 12), `rainbow` (`speed`) y cualquier efecto desconocido como un pulso; colores por nombre en español/inglés o `#rrggbb`. Registro de comandos y botones de prueba (`POST /send`). Se abre con el botón **Simulador** de la ventana (arranca dentro de la app y le envía también los efectos) o con `lights simulate`; `lights.send_to_simulator: true` hace que la app envíe siempre también al simulador. El emisor UDP admite varios destinos (ESP32 + simulador). Si al pulsar **Simulador** el puerto ya está ocupado (simulador abierto aparte con `lights simulate`), la app usa ese en vez de fallar (antes no le enviaba nada); pulsar Simulador también activa «Luces». La línea de estado de luces muestra cuántos mensajes se han enviado y a qué destinos, y los errores del motor de luces (antes solo en consola). **Botones de prueba → luces de verdad (visto por el usuario: «los botones de efecto del simulador no mandan comandos a las luces»):** `LightSimulator.forward`; al abrirlo desde la app se manda cada prueba también a las placas (`LightsManager.forward_to_boards`, `UdpSender.send(group="boards")` = sin el simulador, que ya lo tiene) y el registro de la página marca «→ luces» o «(no llegó a las luces)»; `lights simulate` también lo hace (`--solo` para no enviarlo). La página indica junto a «Probar efectos» si las pruebas llegan a las luces (`/config` → `forward`); si la app encuentra el puerto ocupado por un simulador abierto aparte (quizá de una versión anterior, sin reenvío), lo avisa en la barra de estado.

## 12. Fases de desarrollo

Trabajar en este orden. Las fases 1 y 2 no necesitan Rekordbox abierto.

1. **Biblioteca**: leer master.db, listar carpetas/playlists, normalizar BPM y Camelot. *Hecho cuando*: un comando lista una playlist con BPM y Camelot correctos.
2. **Motor de sesiones**: orden, filtro Camelot, comodines, recálculo. *Hecho cuando*: hay tests y un comando genera una sesión a partir de una playlist.
3. **Memoria**: detección de versión, carga de offsets, lectura de tema cargado, BPM, posición, master, faders, EQ de graves y crossfader. Adaptar `rb_offset_detect`. *Hecho cuando*: un comando muestra en vivo el estado de cada deck.
4. **Ventana de práctica**: UI con tachado automático, destachado manual y sugerencias.
5. **Histórico y detecciones**: grabación de sesiones, transiciones, fader cuts y bass swaps.
6. **Luces** (futura).

## 13. Pendiente de confirmar

- **Versión exacta de Rekordbox** instalada: **7.2.3** (`C:\Program Files\rekordbox\rekordbox 7.2.3\rekordbox.exe`). Los offsets irán en `data/offsets/7.2.3.json`.
- Que la ruta ANLZ en memoria permite identificar el tema en master.db.
- Direcciones de faders, EQ de graves, crossfader y deck master para esa versión. Fader del deck 1 hallado como **variable global** dentro de `rekordbox.exe` (`módulo+0x5a876c8`, f64, posición lineal 0..1): no necesita cadena de punteros; **confirmado estable tras reiniciar**. Fader del deck 2 en `módulo+0x5a876d0` (+8 bytes): los faders forman una tabla de f64 contiguos (decks 3 y 4 probablemente en `+0x5a876d8` y `+0x5a876e0`, sin confirmar). Para buscar controles vecinos (crossfader, EQ) se usa `python -m tools.offset_detect --watch DESDE HASTA`. BPM del deck 1 (cadena `0x58d38c8,0x0,0x2b0,0x1a0`) también confirmado tras reiniciar. EQ: tabla global de f64 (0..1, centro 0.5), 3 por deck en orden HI/MID/LOW, 0x18 bytes por deck: deck 1 HI `+0x58b3398`, MID `+0x58b33a0`, LOW `+0x58b33a8`; deck 2 HI `+0x58b33b0`, MID `+0x58b33b8`, LOW `+0x58b33c0` (confirmado con --watch; HI y MID añadidos a `7.2.3.json` como `eq_high`/`eq_mid`; decks 3-4 previsiblemente LOW `+0x58b33d8` y `+0x58b33f0`, sin comprobar). BPM del deck 2: `0x58d38c8,0x8,0x2b0,0x1a0` (confirmado con `live`). Ruta ANLZ: deck 1 `0x59ff0a8,0x8,0x3f0`, deck 2 `0x59ff0a8,0x10,0x3f0` (lista de decks, 0x8 por deck; decks 3-4 previsiblemente 0x18 y 0x20). La del deck 1 (`0x59ff0a8,0x38,0x3f0`) apuntaba al tema ANTERIOR del deck (Rekordbox guarda ambos); se quitó y el asistente ahora pide volver a cargar el primer tema para distinguir la posición del tema actual. Posición: deck 1 `0x58d38c8,0x0,0x2b0,0x138`, deck 2 `0x58d38c8,0x8,0x2b0,0x138` (mismo objeto que el BPM; hallada con `--anchor bpm` + `--compare-decks`; f64 en segundos, confirmado con `--validate`). En la zona de los faders solo hay faders y gain. **Los faders globales son la posición del fader físico de la controladora**: si se mueven con el ratón o la controladora no está conectada, valen 0. El usuario mezcla siempre con la controladora, así que se da por bueno (no se busca la dirección del fader de pantalla); **confirmado funcionando en la ventana con la controladora**. La app usa la **posición** lineal del fader (no la ganancia logarítmica): `fader_zero_threshold` = 5 % del recorrido.
- **Deck master: descartado.** El usuario no usa SYNC, así que el master no aporta; para saber qué tema suena se usa el deck con el fader más alto. `is_master` queda como campo opcional (no se avisa si falta).
- Formato final de los comandos UDP y lista completa de efectos: implementado en la app, el simulador y el firmware (`docs/protocolo_luces.md`). **Firmware compilado, subido a la placa real (driver CP2102, COM3) y recibiendo paquetes UDP de la app.** **Hardware del usuario:** tiras **WS2811 de 12 V**, 70 cm cada una, fuente de 12 V / 150 W (sobra: 3 tiras ≈ 30 W). En WS2811 de 12 V cada chip = 1 píxel de 3 LEDs; el firmware usa `PIXELS_PER_STRIP` (por defecto 14 = 60 LEDs/m; **sin confirmar**) y reparte los píxeles entre las 3 secciones lo más igual posible (14 → 4+5+5). Pines por defecto 25/26/27 (+14 para un 4.º canal; el usuario no los tenía decididos). El nº de píxeles y segmentos se cambia en la app (Mis tiras…). ESP32 alimentado con regulador 12→5 V, masa común; datos por un conversor de nivel IIC/I2C bidireccional (LV 3,3 V / HV 5 V). Esquema en `docs/montaje_luces.png`. **`COLOR_ORDER` = BRG** (visto en real con RGB: el azul salía verde y el rojo azul). **Visto en real: con un color fijo salen puntos de otros colores y la tira no se llena entera, también sin el conversor IIC (y la orden sí llega)** → órdenes de diagnóstico en el monitor serie (`serialCommand` en main.cpp): `khz 400|800` (velocidad de la tira; NVS `khz`, reinicia; `addStrip` crea `WS2811_400` o `LED_TYPE`), `fps N`, `pixels N` (todas las tiras), `rojo/verde/azul/blanco/negro`, `wifi off|on`, `info`, `?`. **Resultado: con `wifi off` la tira queda limpia.** Probado en real y descartado: `FASTLED_RMT_BUILTIN_DRIVER=1` (tiras apagadas) y `FASTLED_RMT_MEM_BLOCKS=8` + `MAX_CHANNELS=1` (blanco fijo, sin animación de arranque); vuelta al envío normal de FastLED. Nueva orden `tx bajo|alto` (potencia del Wi-Fi) para distinguir si el Wi-Fi molesta por los picos de consumo (eléctrico: masa, condensadores, conversor 74AHCT125) o por el programa (interrupciones). Aquí no se puede compilar con PlatformIO (PyPI no accesible). **Visto en real con la placa borrada (14 píxeles, 800 kHz): con `rojo` solo cambiaban las 5-6 primeras luces** = lo que cabe en la memoria RMT de un canal (2 bloques, 128 pulsos ≈ 5 píxeles): el relleno por interrupción llegaba tarde. → **Envío propio** (`LED_OUTPUT_BITBANG 1` en config.h, por defecto): `sendWire` en IRAM genera la señal contando ciclos (`ccount`) con `portENTER_CRITICAL` mientras envía cada tira (~30 µs/píxel; el Wi-Fi va en el otro núcleo), tiempos como FastLED (0: 320 ns alto, 1: 640 ns; periodo 1280 ns; ×2 con `khz 400`), orden de cables `WIRE_ORDER` ("BRG") y brillo aplicado por software (`outBrightness`); FastLED solo para los tipos (sin `addLeds`, sin límite de potencia). **Visto en real: el envío propio no encendió las tiras en ninguna prueba, y la causa de las 5 luces era un corto en la tira (soldadura entre almohadillas; la tira quedó dañada)** → por defecto vuelve FastLED (`LED_OUTPUT_BITBANG 0`); el propio queda como entorno `propio`, experimental. **Confirmado en real tras reconectar con el conversor IIC (y quitar el corto): FastLED funciona en las tiras de los pines 25, 26 y 27.** Sin el conversor (3,3 V directos) la tira sana no respondía. **Medido en real con polímetro:** fuente 11,8 V, regulador 5,0 V, conversor HV 5 V / LV 3,3 V, ESP32 3V3 3,20 V, tiras 11,8 V. **Visto en real: «Brownout detector was triggered» al arrancar** (pico de consumo al encender el Wi-Fi → reinicios; explica fallos con Wi-Fi encendido) → recomendado condensador 470-1000 µF junto al 5V del ESP32 y cables cortos/gruesos; orden `tx bajo|medio|alto` ahora se **guarda** (NVS `txp`; 8,5 / 13 / 19,5 dBm) y se aplica tras cada `WiFi.mode` (`applyTxPower`). **Visto en real: brownout también solo con USB, y los reinicios seguidos no dejaban escribir en el monitor** → si el último reinicio fue por brownout (`esp_reset_reason`), el firmware pone la potencia baja (guardada) y espera 10 s antes de encender el Wi-Fi leyendo el monitor («wifi off» arranca sin Wi-Fi). El conversor IIC bidireccional (BSS138) no sirve para 800 kHz: si hace falta, 74AHCT125. **Placa de puntos (pedido del usuario):** `docs/placa_luces.md` + `esquema_luces.png` y `placa_luces.png` (generados con `docs/src/placa_luces.py`). Decisiones del usuario: placa de **5 × 7 cm**, **ESP32 DevKit de 38 pines**, **nada superpuesto** y sencillo, **las tiras fuera: de la placa solo salen datos**; +12 V y GND de las tiras juntos en dos empalmes (Wago/regleta) con fusible de 5 A; regulador fuera, borna de 5 V. **Visto en real con el módulo IIC (BSS138):** salidas HV a ~2,5 V en alto, tiras parpadeando; con pull-up de 1 kΩ mejora algo, con 330 Ω se queda en blanco; ni `wifi off`, ni `khz 400`, ni quitar la serie de 330 Ω lo arreglan (además hubo 9 V en las HV por un cable de tira con +12 V en una borna de datos). → **Rediseño desde cero con 74AHCT125 (DIP-14, en zócalo, muesca abajo)**, 4 cables aislados por debajo de los GPIO a las entradas, 330 Ω tumbadas, C3a+C3b 2 × 100 µF (+ C4 100 nF opcional). Tiras en **GPIO 32, 33, 27 y 14** (como en la app). Sin comprobar en real. Falta confirmar nº de píxeles y probar con las tiras. Falta comprobar en real los tipos de frase y la lectura de `PWV7`/`PWV5` con pyrekordbox.
- Probar en Windows real: lectura de master.db con la versión de pyrekordbox instalada, ventana PySide6 y `tools/offset_detect` con Rekordbox abierto (el código se ha escrito y probado en Linux con dobles de prueba).
- Plan B (UI Automation): solo está prevista la interfaz (`live/sources.py`, `DeckSource`); falta decidir la dependencia (`uiautomation` o `pywinauto`) cuando haga falta.

## 14. Repositorios de referencia

| Repositorio | Licencia | Uso |
|---|---|---|
| `dylanljones/pyrekordbox` | MIT | Lectura de master.db y ANLZ |
| `mrmilbe/rkbx_wave` | MIT | Lectura de memoria en Python y detector de offsets (base de la fase 3) |
| `grufkork/rkbx_link` | GPL-3 | Referencia de lectura de memoria, formato de offsets y salidas OSC/sACN. No copiar código |
| `0-ft/rbxjacker` | Revisar | Referencia para faders y crossfader |
| `xdave/keyid` | Revisar | Referencia de sugerencias Camelot y generación de cadena |
| `schoi80/djkr8` | Revisar | Referencia de optimización de orden, mitad/doble tempo |
| `Jessepeene/rekordbox-now-playing` | Revisar | Plan B: lectura de decks con UI Automation |

Comprobar la licencia de cada repositorio antes de reutilizar código. (Hasta ahora no se ha copiado código de ninguno.)

## 15. Cómo trabajar con el usuario

- Claude Code se ejecuta en el mismo PC con Windows donde está Rekordbox.
- Para la fase 3, el usuario tiene que tener Rekordbox abierto y hacer las acciones que se le pidan (cargar un tema, dar al play, mover un fader o un EQ). Pide cada acción de forma clara, una cada vez, y espera confirmación.
- **Pedido del usuario: cuando se le pida algo, explicar cada comando u orden** (dónde se escribe, qué hace, qué debe salir): no se acuerda de ellos. Ej.: cómo abrir el monitor serie, qué hace `info`, dónde está «Mis tiras».
- Antes de añadir una dependencia nueva, indicar cuál y por qué.
- Ante cualquier duda de diseño no resuelta aquí, preguntar antes de decidir.
- Mantener este archivo actualizado cuando se tomen decisiones nuevas.

## 16. Estado de la implementación

- Fases 1, 2, 3, 4 y 5 implementadas; fase 6 solo con puntos de enganche.
- Tests: `pytest` (funcionan sin Rekordbox, sin Qt y en cualquier sistema). Incluyen una prueba de punta a punta con la fuente `--demo` y otra del asistente de offsets contra un "Rekordbox" simulado en memoria.
- Comandos: ver `README.md` (`library`, `session`, `live`, `ui`, `history`, `offsets`, y `python -m tools.offset_detect`).
- Validado en Windows real con Rekordbox 7.2.3: biblioteca, ventana PySide6, tachado y sugerencias en vivo; offsets de BPM, posición, ruta ANLZ, fader (controladora) y EQ de graves para los decks 1 y 2.
- Audio de la sesión y página de revisión implementados (probados con dobles de prueba y en navegador sin audio real de la controladora). Falta: `audio test` con la DDJ-FLX4 en Windows.
- **Siguiente paso:** grabar una sesión real (con audio) (transición normal, corte seco, fader cuts y bass swap), comparar el resumen de `history show` con lo que hizo el usuario y ajustar umbrales de `detection`.

## 17. Nube (servidor de pago en `cloud/`)

Decisiones del usuario (diciembre 2026):

- **Modelo**: el usuario aporta su propia licencia de Rekordbox; la app sigue gratis y con todo en local. Se cobra el **almacenamiento en la nube y la consulta** de las sesiones (audio + datos).
- **Planes**: Gratis 1 sesión · Normal 10 · Pro 30 (decisión del usuario, diciembre 2026: antes 50), **pago mensual** con **Paddle** (merchant of record: IVA de la UE). Los precios **nunca pueden ser inferiores a lo que cuesta mantener el plan**: `plans.check_pricing` calcula el peor caso (todas las sesiones al máximo de tamaño × €/GB/mes + comisión de Paddle + fijos) y el servidor **no arranca** si un precio se queda corto (`python -m rkbx_cloud prices`). Precios por defecto 3,99 € (Normal) y 9,99 € (Pro; antes 7,99 €) (configurables).
- **Duración por plan (decisión del usuario, diciembre 2026):** plan gratis **1 h** por sesión (`FREE_MAX_SESSION_S`, 3600), planes de pago **3 h** (`MAX_SESSION_S`). `Plan.max_session_s`; el servidor lo comprueba al empezar la subida y con la cabecera del FLAC al completarla («Tu plan permite sesiones de hasta 1 h. Mejora el plan…»); `/api/v1/plans` y `/api/v1/me` lo devuelven por plan y la landing, «Mi cuenta» y los términos lo muestran. La app sigue grabando hasta 3 h en local (es gratis); solo la subida a la nube se limita.
- **Enlaces privados solo en los planes de pago (decisión del usuario):** `Plan.can_share` (gratis no); crear un enlace en el plan gratis da 402 («Los enlaces privados son de los planes de pago…»); si el dueño vuelve al plan gratis sus enlaces quedan **en pausa** (`share_state` → `paused`: la página da «no disponible») y vuelven a funcionar si paga de nuevo. `/api/v1/plans` (`share_links`) y `/api/v1/me` (`can_share`); la landing solo lo lista en los planes de pago, «Mi cuenta» desactiva «Compartir» y los términos lo dicen.
- **Límite de sesión 3 h** (como Rekordbox): en la app (`audio.max_duration_s`) y en el servidor (lee la cabecera STREAMINFO del FLAC, sin descargarlo; si la duración real supera 3 h + 5 s se descarta la subida).
- **Audio sin pérdida**: FLAC (un WAV se convierte a FLAC antes de subir; OGG con pérdida no se admite).
- **Almacenamiento privado** con opción de **compartir para una revisión privada** (endurecido por pedido del usuario, diciembre 2026: «restricción estricta del acceso, ToS claros, retirada rápida y neutralidad»). Cada enlace: **contraseña generada por el servidor** (`xxxx-xxxx-xxxx`, ~60 bits, solo se ve al crearlo; guardada con scrypt), **lista de invitados** (como mucho `SHARE_MAX_GUESTS` = 5 correos) que entran con la contraseña + su correo → **código de 6 cifras por correo** (`share_codes`, 10 min, 5 intentos) → cookie firmada `rkbx_guest_<id>` (24 h como mucho); **caduca en 7 días como mucho**, máximo de visitas, como mucho 5 activos por sesión, solo escucha (sin descarga para invitados; el audio por URL firmada de corta duración), `noindex` y `Referrer-Policy: no-referrer`. Al crear el enlace hay que marcar la **declaración** (derechos o licencias de las pistas, solo revisión privada). Sin SMTP no se puede compartir (503). Los enlaces anteriores (sin contraseña) quedan anulados al arrancar (`db._migrate`). Páginas: `web/share_gate.html` (puerta del invitado) y el diálogo «Compartir» de «Mi cuenta» (invitados, caducidad 1/3/7 días, declaración y contraseña + «Copiar enlace y contraseña»). Al registrarse se declara también tener los derechos y no difundir enlaces de forma pública ni masiva.
- **Retirada (notice & takedown, decisión del usuario: bloqueo inmediato + revisión):** formulario público `/retirada` (`/en/takedown`; enlazado en el pie de la landing, de «Mi cuenta», en la puerta de los enlaces y en los términos): nombre, correo, dirección (`/s/…` o `/demo/`), obra, detalles y dos declaraciones. Al enviarlo, si se identifica la sesión, se **bloquea al momento** (`sessions.blocked_at`: enlaces anulados, fuera de la demo, no se puede compartir; el dueño la sigue viendo con «⚠ en revisión»), se guarda en `takedown_requests`, se avisa a soporte y al dueño. Los administradores la resuelven en «Mi cuenta» → «Solicitudes de retirada»: **Borrar la sesión**, **Restaurar** (los enlaces siguen anulados) o **Cerrar** (avisos por correo al dueño).
- **Neutralidad:** el análisis es técnico y automático; no hay catálogo público ni selección de sesiones de usuarios (lo dicen los términos, §6). La **demo pública `/demo/` sigue abierta pero sin indexar** (decisión del usuario). Textos legales en `cloud/rkbx_cloud/web/terms.html` y `privacy.html` (el usuario pidió quitar el aviso de borrador; conviene que los revise un abogado).
- **Cuenta obligatoria en la app (decisión del usuario, diciembre 2026):** la app de escritorio pide entrar (o crear la cuenta) al abrirse, con el correo confirmado (sección 9). Registro desde la app con `POST /api/v1/auth/register`; reenvío del correo sin token con **`POST /api/v1/auth/confirm/resend-login`** (`{email, password}`; `check_login`, límites `auth` y `confirm`; `{"ok": true}` o `{"ok": true, "confirmed": true}`). Landing («Cuenta gratis (correo confirmado)», texto de planes), `/entrar` y términos §1 (ES/EN: hace falta cuenta gratuita con correo confirmado; sin conexión 30 días) actualizados.
- **Confirmación del correo (pedido del usuario: «para evitar bots»; decisión: entrar sí, pero no subir ni pagar):** al crear la cuenta se envía un enlace (`/entrar?confirm=…`, token `confirm`, caduca a los `UNCONFIRMED_DAYS` = 7 días; «Reenviar el correo» en «Mi cuenta» anula el anterior). Sin confirmar puede entrar en la web, pero conectar la app, subir, compartir y cambiar de plan dan 403 (`code: email_unconfirmed`) y «Mi cuenta» oculta «Contratar»; restablecer la contraseña también confirma. Las cuentas sin confirmar se borran a los 7 días (limpieza). Sin SMTP configurado las cuentas quedan confirmadas al crearlas. Columna `users.email_confirmed_at`, añadida a bases existentes al arrancar (`db._migrate`; las cuentas que ya existían quedan confirmadas).
- **Contacto y soporte:** `SUPPORT_EMAIL` (por defecto **soporte@mixreplay.com**, decisión del usuario): en los correos, en los errores que piden escribir al soporte, en el pie de la landing y de «Mi cuenta» y en los textos legales. **Privacidad completada** (ES/EN): encargados Hetzner (servidor UE), Cloudflare (R2 con jurisdicción UE, DNS, recepción de correo), Brevo/Sendinblue SAS (envío) y Paddle (responsable propio de los pagos); cookies solo necesarias; plazos (sin confirmar 7 días). El usuario es **persona física**: titular con nombre, NIF y domicilio (los exige la LSSI) y el correo de soporte. Términos y privacidad **no se indexan** (pedido del usuario: `noindex` en la página y cabecera `X-Robots-Tag`) y los datos del titular y el correo **no van escritos en el HTML**: `<span data-x>` con base64 al revés que monta `web/legal.js` (para editarlos, generar el valor con Python: `"x" + base64(texto)[::-1]`).
- **La cuenta se activa en 2 dispositivos como mucho**: solo cuentan los PCs con la app (el navegador no); un tercero se **rechaza** («desconecta uno en Mi cuenta»); cambiar de equipo es libre. Cada PC envía un `device_id` (en `config/cloud.local.json`, se conserva al salir) para que volver a entrar desde el mismo PC no ocupe otro hueco (`MAX_APP_DEVICES`).
- **Al bajar de plan o dejar de pagar**: lo que sobra queda en solo lectura `GRACE_DAYS` (60) y luego se borran las sesiones más antiguas (se conservan las más recientes que quepan).
- **Hosting (decisión del usuario):** VPS en la UE con **Rocky Linux 9** (Hetzner Cloud recomendado; elegido Rocky en vez de Ubuntu) + Docker Compose; audio en Cloudflare R2 al empezar (pago por uso, descargas gratis; Hetzner Object Storage a partir de ~350 GB). Preparación del servidor en `cloud/README.md` («Servidor Rocky Linux 9»: Docker oficial, usuario `deploy`, SSH solo con clave, firewalld, `dnf-automatic`, SELinux activado).
- **Correo (decisión del usuario):** envío con **Brevo** (plan gratis, SMTP `smtp-relay.brevo.com:587` con STARTTLS; Hetzner bloquea 25/465) desde `no-reply@mixreplay.com`, dominio autenticado (DKIM, SPF único combinado con Cloudflare, DMARC `p=none`); recepción con Cloudflare Email Routing (reenvío a Gmail). Cloudflare Email Sending (beta) descartado. **Funcionando en producción:** llegan los correos de recuperación de contraseña.
- Tecnología elegida por el usuario: **Python FastAPI propio**, login propio (correo + contraseña, scrypt), PostgreSQL (SQLite en pruebas), audio en almacenamiento S3 (**Cloudflare R2** recomendado), Docker Compose con Caddy. Dependencias del servidor (solo en `cloud/`): fastapi, uvicorn, sqlalchemy, boto3, psycopg. La app de escritorio **no** tiene dependencias nuevas (cliente con urllib).

Implementación:

- `cloud/rkbx_cloud/`: `settings.py` (variables de entorno, `.env.example`), `plans.py`, `db.py` (User, AuthToken web/app/reset, Subscription, WebhookEvent, CloudSession, ShareLink), `security.py`, `storage.py` (`LocalStorage` con URLs firmadas HMAC servidas por `/storage/…`; `S3Storage` con URLs prefirmadas), `flac.py`, `paddle.py` (firma `Paddle-Signature`, portal del cliente, cambio de plan), `service.py` (cuotas, subida, enlaces, webhooks con orden por `occurred_at` e idempotencia, limpieza), `app.py` (rutas), `web/` (landing, `/entrar`, «Mi cuenta», términos, privacidad).
- **Landing** (`web/landing.html`, diseño del usuario: negra, neón, espectro de onda animado). Decisiones del usuario: **solo funciones reales de la app y nada de luces**; datos sacados de la app; nombre del producto en `BRAND_NAME` («MixReplay»; se sustituye en `{{BRAND}}` de todas las páginas); botón **«Descargar para Windows»** con `DOWNLOAD_URL` (sin ella: «Próximamente»); **entrar / crear cuenta en página aparte `/entrar`**; demo de sesiones **sencilla con «Modo avanzado»** (tolerancia de BPM ±2/4/6/8 %, **mitad/doble tempo apagado por defecto** —pedido del usuario: «no puedes pasar de 64 a 124 BPM»; en la app sigue activado—, Camelot sí/no y exigencia Estricto/Moderado/Relajado). **Decisión del usuario: los saltos fuera de los ajustes no son «incompatibles» (se pueden hacer): se muestran como aviso con el motivo** («cambio de tonalidad (1B → 8B, +7)» o «cambio de BPM grande (Δ x %)»), en ámbar. Biblioteca de ejemplo con nombres vistosos (ficticios). La demo usa `web/demo_sessions.json`, generado con el motor real y `data/demo_library.json` (`python cloud/tools/make_landing_demo.py`; un test comprueba que coincide). Planes, horas por sesión y nº de equipos se leen de `/api/v1/plans`. **Versiones de Rekordbox compatibles (pedido del usuario):** apartado «// Compatibilidad» al final de «Cómo funciona», con las versiones que tienen offsets (`GET /api/v1/offsets`, ordenadas de la más nueva a la más antigua) y una nota sobre el modo limitado (**decisión del usuario: no se invita al usuario a calibrar; el dueño mantiene las versiones subiendo los offsets** a `data/offsets`, la app los descarga sola); la imagen Docker copia `data/offsets`, así que una versión nueva aparece al reconstruirla.
- **Portada con la sesión iniciada (decisión del usuario):** `/` (y `/en/`) redirige a la **revisión de sesiones** `/r/` (302, `no-store`) en vez de enseñar la landing; entrar con la cuenta también lleva a `/r/` (crear cuenta sigue llevando a «Mi cuenta», para ver los planes). La landing se puede ver conectado con `/?web=1` (enlace «Ver la web» en el pie de «Mi cuenta»).
- **Demo pública `/demo/`** (pedido del usuario: «una página con una sesión grabada a elección mía, para ver un ejemplo en directo»; él grabará una sesión con música sin copyright). Decisiones: se elige desde **«Mi cuenta»** (solo administradores: «★ Usar como demo» / «Quitar de la demo»; `python -m rkbx_cloud set-admin CORREO`), guardada en `site_settings` (`demo_session`); sin enlace secreto, sin caducidad ni límite de visitas, **sin indexar** (antes indexable); la limpieza por exceso de plan nunca la borra. La landing muestra **«▶ Ver demo en directo»** solo si hay demo (`/api/v1/demo`).
- **Vista Real en todas las revisiones** (pedido del usuario; `review.html`, también la local del PC; **la vista Lineal —carriles de fader/EQ y panel «En este punto»— se quitó por decisión del usuario, diciembre 2026: solo la mesa con knobs**): **mesa genérica de 2 canales** (diseño propio, sin imitar una controladora de marca): por deck, knobs HI/MID/LOW que giran (−135°…+135°, 50 % arriba, arco de color desde el centro), fader de canal que sube y baja, medidor (nivel de la sesión × fader si el deck suena), «● SUENA» y borde amarillo si suenan graves de dos decks a la vez; valores interpolados entre muestras (< 0,5 s) para que se muevan suaves. **Platos simulados (pedido del usuario: «cuando la canción está en play»):** un plato por deck (deck 1 a la izquierda, deck 2 a la derecha; en móvil, los dos arriba) que gira a 33⅓ rpm solo mientras ese deck está en play (`playing` del registro del mezclador); el giro sale de los segundos en play acumulados, así al saltar a cualquier punto queda en su sitio; aro neón cuando suena y debajo el tema y su BPM.
- **Disposición de la revisión (pedido del usuario, diciembre 2026: «discos un poco más grandes, EQ más pequeños y el histórico en un lado»):** platos hasta 250 px (antes 190), knobs de EQ 46 px (antes 64; Beat FX 36), canales de 120 px; en pantallas ≥ 1100 px la **lista de acciones** (eventos: Tiempo · Qué · Detalle) va en un **lateral derecho** fijo con su propio desplazamiento, que sigue la fila actual (el usuario aclaró que «el histórico» era esa lista, no la de sesiones); en el móvil, debajo como siempre. **Pedido del usuario: «que quepa en la pantalla normal, sin scroll»** → en pantallas ≥ 1100 × 560 px la página ocupa justo el alto de la ventana (sin desplazamiento de página): forma de onda, zoom, platos, knobs y faders se ajustan al alto (`vh` con `clamp`) y, en portátiles (≤ 780 px de alto), algo más compactos; si aun así no cabe, solo se desplaza por dentro el panel. Comprobado con capturas a 1920 × 960 y 1366 × 650.
- **Estilo neón en toda la web (pedido del usuario):** la página de revisión (`review.html`, también la local del PC), «Mi cuenta» y las páginas legales (`web/style.css`) usan la paleta y las fuentes de la landing (fondo #07060B con cuadrícula, cian #22E5FF, magenta #FF2BD6, violeta #9B7BFF; Unbounded / Inter / JetBrains Mono; botones en píldora con brillo). Cabeceras con el logo de barras y `{{BRAND}}`.
- Subida en 3 pasos (inicio con cuota y límites → PUT de cada archivo a su URL → `complete` que comprueba tamaños y la duración del FLAC). Subidas abandonadas se borran a las 24 h.
- La página de revisión es la misma que en el PC (`review/review.html`, ahora con **rutas relativas**): en la nube se sirve en `/r/` (dueño) y `/s/<token>/` (enlace).
- **Visto en real: «La subida de session-….flac falló (error 400)»** sin más datos → el mensaje ahora incluye el motivo del almacenamiento (JSON del servidor o `<Code>`/`<Message>` de S3/R2); `S3Storage` crea el cliente con `request_checksum_calculation="when_required"` (boto3 ≥ 1.36 puede añadir sumas CRC32 a las URLs prefirmadas que R2 rechaza). Causa aún sin confirmar.
- App: `rkbx_practice/cloud/client.py`, CLI `cloud login|logout|status|upload|open`, ventana: Archivo → «Cuenta en la nube…» (`ui/cloud_dialog.py`) y Histórico → «☁ Subir a la nube» (las subidas marcan ☁ en la lista).
- Tests: `tests/test_cloud.py` (servidor con TestClient) y `tests/test_cloud_client.py` (cliente contra uvicorn real); se saltan si falta FastAPI.
- **Sin comprobar en real**: Paddle (sandbox), Cloudflare R2, PostgreSQL y la imagen Docker (aquí no hay servicio Docker). Ventana probada en Linux sin pantalla (offscreen).

- **Web en dos idiomas (decisión del usuario: «la web tiene que estar en dos idiomas mínimo»; elegido `/en/` + selector, todo traducido):** `rkbx_cloud/i18n.py`. Español en `/`, `/entrar`, `/cuenta`, `/terminos`, `/privacidad`; inglés en `/en/`, `/en/login`, `/en/account`, `/en/terms`, `/en/privacy`, y también `/en/r/`, `/en/demo/`, `/en/s/<token>/`. `LangMiddleware` (ASGI, el más externo) quita el prefijo `/en` y fija el idioma (contextvar `i18n.current()`), así las rutas de FastAPI no cambian y las URLs relativas de la revisión funcionan. Enlaces compartidos, `/r/`, `/demo/` y la API sin prefijo: cookie `lang` del selector → cabecera `X-Lang` (la web la envía desde `common.js`) → `Accept-Language` (la app la envía según `ui.language`) → español. Primera visita a `/` con el navegador en inglés → `/en/` (302; nunca si se eligió idioma con el selector ni para buscadores); con la cookie en inglés, las páginas en español redirigen a su versión. Selector ES · EN (`{{LANGS}}` en cada cabecera; `/lang/<es|en>?next=…` guarda la cookie un año y vuelve a la misma página; solo direcciones locales). `hreflang` en las páginas públicas; `Content-Language` en todas. Las páginas se escriben en español y se traducen con **parejas** `web/i18n/<página>.en.json` (texto en español → inglés, aplicadas de la más larga a la más corta, también en su JavaScript) y los enlaces internos se pasan solos a `/en/…`; la revisión usa `src/rkbx_practice/review/review.en.json` (la misma traducción en la página local del PC, según `ui.language`). Textos legales en inglés: páginas aparte `terms.en.html` y `privacy.en.html`. Errores del servidor: `ServiceError(…, params={…})` con la plantilla en español y `i18n.EN`; nombres de planes («Gratis» → «Free») y correo de recuperación también. Tests (`tests/test_cloud_i18n.py`): cada pareja existe en su página, ningún texto en español queda tras traducir (heurística), todo mensaje del servidor tiene traducción con los mismos `{parámetros}`.

## 18. Complementos y distribución (instalador)

Decisiones del usuario (diciembre 2026): **quitar las luces de la app y convertirlas en un complemento opcional** con su propio instalador; nombre del producto: después se eligió **MixReplay**; grabaciones en **Música** (si no, Documentos); tema **Neón** en la ventana.

- **Complementos** (`rkbx_practice/addons.py`): paquetes con `ID`, `NAME`, `ICON` y, opcionales, `setup(cfg)`, `attach(controller)`, `register_cli(subparsers)`, `before_app()`, `install_ui(window)`. Se buscan en `<app>/addons/<x>/addon.json` (`{"module": "rkbx_lights"}`) y `%APPDATA%/<APP_ID>/addons/`, y si ya son importables (desarrollo). `RKBX_ADDONS=none` los desactiva. Un complemento roto no impide abrir la app.
- La app ya no sabe nada de luces: el controlador tiene `extensions`, `snapshot_hooks` y `live_start_hooks` (y `ctl.lights` lo aporta el complemento por `__getattr__`); la ventana añade la pestaña y el menú de cada complemento (`addon_uis`: `build_menu`, `refresh`, `take_over`, `close`) y «Ver → Módulo …» con Ctrl+1…; `ui --module lights` solo si está instalado. `config.json` conserva la sección `lights` (en `cfg.extra`); el complemento la convierte en `cfg.lights` (`rkbx_lights/config.py`). Sus traducciones al inglés están en `rkbx_lights/i18n_en.py`.
- **Carpetas** (`paths.py`): desde el código todo sigue en el proyecto. Instalada (PyInstaller, o `RKBX_INSTALLED=1`): `config.local.json`, token de la nube y efectos de luces en `%APPDATA%\<APP_ID>`; grabaciones en `Música\<APP_NAME>` (carpeta conocida de Windows, sigue a OneDrive) o `Documentos\<APP_NAME>`; registro en `%APPDATA%\<APP_ID>\logs\app.log`.
- **Instalador** (`packaging/`, ver su README): `build.bat` (en Windows) → PyInstaller en carpeta (LGPL de Qt) sin el complemento ni QtWebEngine → Inno Setup: `…-Setup-<versión>.exe` (app) y `…-Luces-<versión>.exe` (complemento, busca la carpeta de la app por su `MainGuid`, que no debe cambiar). Probado el .spec en Linux (arranca, carpetas de usuario, complemento desde `addons/`); **falta generarlo y probarlo en Windows** y decidir la firma de código.
- **Tema Neón** (`ui/theme.py` + `ui/neon.py`, por defecto): rediseño de toda la app como la web (sección 9). El instalador incluye `rkbx_practice/ui/fonts` (Unbounded, Inter, JetBrains Mono; SIL OFL, con `OFL.txt`) y `rkbx_practice/ui/assets` (cuadrícula, flechas, ✓). Menú Ver → Tema (Neón o Sistema; Material y Rekordbox eliminados en diciembre 2026).
- El programa instalado abre la pantalla de inicio (cuenta obligatoria) antes de la ventana; `cloud.url` de `config.json` (https://mixreplay.com) es el servidor.

