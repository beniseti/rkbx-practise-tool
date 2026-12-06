"""Idiomas de la ventana (pedido del usuario: multidioma; español e inglés).

Los textos se escriben en español en el código y se pasan por `tr()`; aquí está su traducción.
Si falta una traducción se muestra el texto en español. Con parámetros:
`tr("Deck {deck}: tachado «{title}»", deck=1, title="…")`.

El idioma se elige en el menú Idioma (`ui.language` en config.json) y se aplica al reiniciar la
ventana. Los mensajes de diagnóstico que vienen del motor (p. ej. por qué no salen luces) siguen
en español.
"""

from __future__ import annotations

LANGUAGES = {"es": "Español", "en": "English"}

_lang = "es"

EN: dict[str, str] = {
    # --- ventana principal y menús ---
    "Práctica Rekordbox": "Rekordbox Practice",
    "&Archivo": "&File",
    "&Salir": "E&xit",
    "&Práctica": "&Practice",
    "&Generar sesión": "&Generate session",
    "Iniciar / parar &grabación": "Start / stop &recording",
    "&Histórico…": "&History…",
    "&Escuchar grabaciones (navegador)": "&Listen to recordings (browser)",
    "&Luces": "&Lights",
    "&Activar luces": "&Enable lights",
    "&Efectos por tema…": "Per-track &effects…",
    "&Mis tiras…": "&My strips…",
    "&Simulador (navegador)": "&Simulator (browser)",
    "&Latencia…": "&Latency…",
    "&Ver": "&View",
    "Módulo &Práctica": "&Practice module",
    "Módulo &Luces": "&Lights module",
    "&Compactar": "&Compact",
    "Siempre &visible": "Always on &top",
    "&Idioma": "&Language",
    "&Tema": "&Theme",
    "Material Design": "Material Design",
    "Rekordbox": "Rekordbox",
    "Sistema (Windows)": "System (Windows)",
    "Ay&uda": "&Help",
    "&Acerca de…": "&About…",
    "Práctica": "Practice",
    "Luces": "Lights",
    "Listo": "Ready",
    "Idioma": "Language",
    "Acerca de": "About",
    "Asistente de práctica para Rekordbox: sesiones, grabación de mezclas y luces.":
        "Practice assistant for Rekordbox: sessions, mix recording and lights.",
    "● Buscando Rekordbox…": "● Looking for Rekordbox…",
    "Rekordbox{version} — {mode}": "Rekordbox{version} — {mode}",
    "desconectado": "disconnected",
    "modo limitado": "limited mode",
    "modo completo": "full mode",
    # --- módulo práctica ---
    "Generar sesión": "Generate session",
    " % BPM": " % BPM",
    "Estricto": "Strict",
    "Moderado": "Moderate",
    "Relajado": "Relaxed",
    "Genera una sesión para empezar": "Generate a session to start",
    "¡Sesión completada!": "Session completed!",
    "🃏 COMODÍN (fuera de orden, compatible)": "🃏 WILDCARD (out of order, compatible)",
    "Siguiente": "Next",
    "Tema": "Track",
    "BPM": "BPM",
    "Clave": "Key",
    "Camelot": "Camelot",
    "Verde: cargado (clic para destachar) · Amarillo: siguiente · Naranja: comodín · Rojo: te lo saltaste":
        "Green: loaded (click to un-strike) · Yellow: next · Orange: wildcard · Red: you skipped it",
    "Fader de canal": "Channel fader",
    "Nueva sesión": "New session",
    "Se perderá el tachado de la sesión actual. ¿Continuar?":
        "The struck tracks of the current session will be lost. Continue?",
    "{n} tema(s) sin analizar (sin BPM o tonalidad) excluidos: {names}":
        "{n} unanalysed track(s) (no BPM or key) excluded: {names}",
    "Destachado: {title}": "Un-struck: {title}",
    "Deck {deck}: tachado «{title}»": "Deck {deck}: struck «{title}»",
    "Deck {deck}: «{title}» no está en la sesión (no se tacha)":
        "Deck {deck}: «{title}» is not in the session (not struck)",
    "Deck {deck}: tema no encontrado en master.db ({path})": "Deck {deck}: track not found in master.db ({path})",
    "Transición {a}→{b} ({s:.1f} s)": "Transition {a}→{b} ({s:.1f} s)",
    "Fader cuts en deck {deck}: {n}": "Fader cuts on deck {deck}: {n}",
    "Bass swap {a}→{b}": "Bass swap {a}→{b}",
    "(no está en la biblioteca)": "(not in the library)",
    "● Iniciar grabación": "● Start recording",
    "■ Parar grabación {t}": "■ Stop recording {t}",
    "■ Parar grabación {t} (sin audio)": "■ Stop recording {t} (no audio)",
    "Grabando sesión…": "Recording session…",
    "Grabando sesión y audio ({device})…": "Recording session and audio ({device})…",
    "Grabando sesión SIN AUDIO: {error}": "Recording session WITHOUT AUDIO: {error}",
    "Sesión guardada en {path}": "Session saved to {path}",
    "Grabación parada sola: {mins:g} min sin sonido (cortada donde dejó de sonar)":
        "Recording stopped by itself: {mins:g} min without sound (cut where the sound stopped)",
    "audio desactivado (audio.enabled)": "audio disabled (audio.enabled)",
    "SIN AUDIO: {error}": "NO AUDIO: {error}",
    "audio: esperando a que suene algo (aún no se graba)": "audio: waiting for sound (not recording yet)",
    "audio: {s:.0f} s sin sonido (se para sola en {left:.0f} s)":
        "audio: {s:.0f} s without sound (stops by itself in {left:.0f} s)",
    "audio {db:.0f} dB": "audio {db:.0f} dB",
    " (silencio)": " (silence)",
    "Temas {tracks} · transiciones {tr} · cuts {cuts} · bass swaps {swaps} · {audio}":
        "Tracks {tracks} · transitions {tr} · cuts {cuts} · bass swaps {swaps} · {audio}",
    "Compactar": "Compact",
    "Ampliar": "Expand",
    # --- histórico ---
    "Histórico de sesiones": "Session history",
    "🎧 Escuchar en el navegador": "🎧 Listen in the browser",
    "Abre la página de revisión: forma de onda de la sesión con transiciones, fader cuts y bass swaps; clic para escuchar desde ese punto":
        "Opens the review page: session waveform with transitions, fader cuts and bass swaps; click to listen from that point",
    "{path} (ilegible)": "{path} (unreadable)",
    "Todavía no hay sesiones grabadas.\n\nPulsa «Iniciar grabación» para grabar una.":
        "No recorded sessions yet.\n\nPress «Start recording» to record one.",
    "Revisión": "Review",
    "No se pudo abrir la página de revisión: {error}": "Could not open the review page: {error}",
    "No se pudo leer la sesión: {error}": "Could not read the session: {error}",
    # --- módulo luces ---
    "Luces apagadas": "Lights off",
    "Luces encendidas": "Lights on",
    "Encender luces": "Turn lights on",
    "Apagar luces": "Turn lights off",
    "Las luces siguen la música que suena en Rekordbox.": "The lights follow the music playing in Rekordbox.",
    "Ahora": "Now",
    "Último efecto": "Last effect",
    "Destino": "Destination",
    "Efectos por tema": "Per-track effects",
    "Mira y cambia qué efecto sale en cada parte de una canción.":
        "See and change which effect plays in each part of a song.",
    "Mis tiras": "My strips",
    "Cuántas tiras tienes, sus luces y en cuántas partes se dividen.":
        "How many strips you have, their lights and how many parts they are split into.",
    "Simulador": "Simulator",
    "Ver las luces en el navegador, sin el ESP32.": "See the lights in the browser, without the ESP32.",
    "Latencia": "Latency",
    "Ajustar el retraso para que las luces vayan con el bombo.":
        "Adjust the delay so the lights hit with the kick.",
    "Deck {deck}": "Deck {deck}",
    "Ver luces aquí": "Show lights here",
    "Intensidad máxima": "Maximum brightness",
    "Baja la intensidad en sitios oscuros: mucha luz deslumbra y apaga el ambiente.":
        "Lower the brightness in dark places: too much light dazzles and kills the vibe.",
    "Poner al {pct} %": "Set to {pct} %",
    "Las luces en un lateral de esta ventana, sin abrir el navegador.":
        "The lights in a side panel of this window, without opening the browser.",
    "&Ver luces en la ventana (lateral)": "&Show lights in the window (side panel)",
    "Luces en directo": "Live lights",
    "Esta instalación de PySide6 no incluye el navegador integrado (QtWebEngine). Se abre el simulador en el navegador.":
        "This PySide6 installation does not include the built-in browser (QtWebEngine). The simulator opens in the browser.",
    "Simulador en {url}{extra} · luces activadas": "Simulator at {url}{extra} · lights enabled",
    " (ya estaba abierto aparte: se usa ese; si sus botones no llegan a las luces, ciérralo y vuelve a pulsar «Simulador»)":
        " (already open separately: using it; if its buttons don't reach the lights, close it and press "
        "“Simulator” again)",
    "No se pudo abrir el simulador: {error}": "Could not open the simulator: {error}",
    "Luces: {label} → {fx}": "Lights: {label} → {fx}",
    "Carga un tema en un deck o genera una sesión primero.": "Load a track on a deck or generate a session first.",
    "enviados {n} a {dest}": "{n} sent to {dest}",
    "{n} errores de envío": "{n} send errors",
    "Deck {deck}: sin luces: {why}": "Deck {deck}: no lights: {why}",
    # --- editor de efectos ---
    "(ninguno)": "(none)",
    "Sin análisis": "No analysis",
    "Compás": "Bar",
    "Tiempo": "Time",
    "Sección": "Section",
    "Efecto": "Effect",
    "Parámetros": "Parameters",
    "Efectos de luces": "Light effects",
    "Tema:": "Track:",
    "compás ": "bar ",
    "Añadir": "Add",
    "Quitar": "Remove",
    "Regenerar desde el análisis": "Regenerate from analysis",
    "Guardar": "Save",
    "Probar": "Test",
    "Sin análisis de Rekordbox para este tema (¿está analizado?).":
        "No Rekordbox analysis for this track (is it analysed?).",
    "Ese compás no existe en el tema.": "That bar does not exist in the track.",
    "Se perderán los cambios hechos a mano en este tema. ¿Regenerar desde el análisis?":
        "Manual changes to this track will be lost. Regenerate from the analysis?",
    "Enviado: ": "Sent: ",
    "NO enviado (¿conectado a la Wi-Fi del ESP32?): ": "NOT sent (connected to the ESP32 Wi-Fi?): ",
    "Guardado en {path}": "Saved to {path}",
    "archivo: {path}": "file: {path}",
    "Calibrar latencia de las luces": "Calibrate light latency",
    "1. Pon un tema con bombo claro a sonar (fader arriba) y marca «Metrónomo».\n"
    "2. Las luces darán un destello en cada beat. Mira las luces reales (ESP32) mientras escuchas.\n"
    "3. Si el destello llega DESPUÉS del bombo, sube la latencia; si llega ANTES, bájala.\n"
    "4. Guarda cuando coincidan.":
        "1. Play a track with a clear kick (fader up) and tick «Metronome».\n"
        "2. The lights will flash on every beat. Watch the real lights (ESP32) while you listen.\n"
        "3. If the flash comes AFTER the kick, raise the latency; if it comes BEFORE, lower it.\n"
        "4. Save when they match.",
    "Metrónomo (destello en cada beat; silencia los efectos del tema)":
        "Metronome (flash on every beat; mutes the track effects)",
    "Adelanto:": "Advance:",
    "Guardar en config.json": "Save to config.json",
    "Cerrar": "Close",
    "Guardado: {ms} ms en {path}": "Saved: {ms} ms to {path}",
    # --- mis tiras ---
    "Mis luces": "My lights",
    "Tus tiras de luz": "Your light strips",
    "Añade tus tiras (hasta 8) y dile cuántas luces tiene cada una y en cuántas partes la quieres dividir. Cada parte de color puede tener su propio efecto. Toca una parte para verla encenderse.":
        "Add your strips (up to 8) and set how many lights each one has and how many parts you want to split it into. Each coloured part can have its own effect. Tap a part to see it light up.",
    "Puntos de luz": "Light points",
    "Partes": "Parts",
    "Cuántas luces se pueden encender por separado.\nEn tiras de 12 V (WS2811), cuenta cada grupo de 3 LEDs como 1.":
        "How many lights can be switched separately.\nOn 12 V strips (WS2811), count each group of 3 LEDs as 1.",
    "En cuántos trozos iguales se divide la tira.\nCada trozo puede tener su propio efecto.":
        "How many equal pieces the strip is split into.\nEach piece can have its own effect.",
    "Quitar esta tira": "Remove this strip",
    "Cable de datos en el pin": "Data wire on pin",
    "Pin del ESP32 al que va el cable de datos de esta tira.\nSe elige una vez al montarla; si lo cambias, las luces se reinician un momento.":
        "ESP32 pin where this strip's data wire goes.\nChosen once when you install it; if you change it, the lights restart for a moment.",
    "  (otra tira)": "  (another strip)",
    "Clic en una parte para encenderla en las luces": "Click a part to light it up",
    "＋  Añadir tira": "＋  Add strip",
    "Máximo {n} tiras": "Maximum {n} strips",
    "Tira {n}": "Strip {n}",
    "{n} tira · {parts} partes con efecto propio": "{n} strip · {parts} parts with their own effect",
    "{n} tiras · {parts} partes con efecto propio": "{n} strips · {parts} parts with their own effect",
    "✨  Probar en las luces": "✨  Test on the lights",
    "Cada parte se enciende de su color en las luces de verdad (y en el simulador)":
        "Each part lights up in its colour on the real lights (and in the simulator)",
    "Cancelar": "Cancel",
    "Pulsa «Guardar» para que las luces usen las tiras o pines nuevos (se reinician un momento). Hasta entonces, probar no las enciende.":
        "Press «Save» so the lights use the new strips or pins (they restart for a moment). Until then, testing does not light them.",
    "Guardado. Las luces no han respondido (¿están encendidas y en la misma Wi-Fi?); se les enviará al activar «Luces».":
        "Saved. The lights did not respond (are they on and on the same Wi-Fi?); it will be sent when «Lights» is enabled.",
    "Guardado. Como has cambiado pines o el número de tiras, las luces se reinician un momento para usarlos.":
        "Saved. Since you changed pins or the number of strips, the lights restart for a moment to use them.",
    # Diseñador de escenario
    "Es&cenario…": "S&tage…",
    "Escenario": "Stage",
    "Dónde está cada tira en la sala, vista desde arriba.": "Where each strip is in the room, seen from above.",
    "{w} m de ancho · izquierda → derecha = sentido de la ola": "{w} m wide · left → right = wave direction",
    "Dónde está cada tira": "Where each strip is",
    "Tu sala vista desde arriba. Arrastra cada tira a su sitio, gírala y dile por qué extremo entra el cable (la flecha). Así la ola y la persecución cruzan la sala de izquierda a derecha.":
        "Your room seen from above. Drag each strip into place, rotate it and tell it which end the data "
        "cable goes in (the arrow). That way the wave and the chase cross the room from left to right.",
    "⇄  Cambiar el sentido": "⇄  Reverse direction",
    "El cable de datos entra por el otro extremo (la flecha cambia de lado)":
        "The data cable goes in at the other end (the arrow switches sides)",
    "Mayús al arrastrar = encajar cada 10 cm.": "Shift while dragging = snap every 10 cm.",
    "🌊  Probar la ola": "🌊  Test the wave",
    "Una ola recorre la sala de izquierda a derecha en las luces (y en el simulador)":
        "A wave crosses the room from left to right on the lights (and in the simulator)",
    "➜  Probar la persecución": "➜  Test the chase",
    "Girada {deg}°": "Rotated {deg}°",
    "Largo de la tira": "Strip length",
    "Tamaño de la sala": "Room size",
    "Ancho (izquierda → derecha)": "Width (left → right)",
    "Fondo": "Depth",
    "Girar a la izquierda": "Rotate left",
    "Girar a la derecha": "Rotate right",
    "También con la rueda del ratón (Mayús = de 5 en 5)": "Also with the mouse wheel (Shift = 5° steps)",
    # Formas y varias placas
    "Placa {n}": "Board {n}",
     "Nombre": "Name",
    "Dónde está en la red": "Where it is on the network",
     "Va en la placa": "On board",
    "A qué placa ESP32 va conectado el cable de datos de esta tira":
        "Which ESP32 board this strip's data cable is connected to",
    "Añade tus tiras (hasta 8 por placa) y dile cuántas luces tiene cada una y en cuántas partes la quieres dividir. Cada parte de color puede tener su propio efecto. Toca una parte para verla encenderse.":
        "Add your strips (up to 8 per board) and tell it how many lights each one has and how many "
        "parts to split it into. Each coloured part can have its own effect. Tap a part to see it light up.",
    "Placas:": "Boards:",
    "＋ Añadir placa": "＋ Add board",
    "Otra placa ESP32 con sus propias tiras (hasta {n})": "Another ESP32 board with its own strips (up to {n})",
    "Quitar placa": "Remove board",
    "{name}: {address}. Clic para cambiar el nombre o la dirección.":
        "{name}: {address}. Click to change the name or the address.",
    "Máximo {n} tiras por placa": "Maximum {n} strips per board",
    "{n} placas": "{n} boards",
    "Forma": "Shape",
    "Recta": "Straight",
    "Arco": "Arc",
    "Círculo": "Circle",
    "Esquina en L": "L corner",
    "Rectángulo": "Rectangle",
    "Curvatura": "Curvature",
    "Cuánto se curva: 90° = un cuarto de círculo, 180° = medio círculo":
        "How much it bends: 90° = a quarter circle, 180° = half a circle",
    "Giro de la esquina": "Corner angle",
    "90° = esquina en L": "90° = L corner",
    "Dónde dobla": "Where it bends",
    "En qué punto del largo de la tira está la esquina (desde la entrada del cable)":
        "Where along the strip the corner is (from the cable input)",
    "Proporción (ancho ÷ alto)": "Proportion (width ÷ height)",
    "⇅  Hacia el otro lado": "⇅  Other way",
    "La curva o la esquina se dobla hacia el lado contrario": "The curve or corner bends the other way",
    "pin {pin}": "pin {pin}",
    "Se cambia en «Mis tiras…»": "Change it in “My strips…”",
    "Conectada a {board} · pin {pin}": "Connected to {board} · pin {pin}",
    "Alinear": "Align",
    "Alinear arriba": "Align top",
    "Alinear abajo": "Align bottom",
    "Alinear a la izquierda": "Align left",
    "Alinear a la derecha": "Align right",
    "Centrar en horizontal (misma altura)": "Centre horizontally (same height)",
    "Centrar en vertical (misma columna)": "Centre vertically (same column)",
    "Con varias elegidas (Ctrl+clic), entre ellas; con una sola, contra la pared.":
        "With several selected (Ctrl+click), to each other; with only one, to the wall.",
    "Elegir todo": "Select all",
    "Mayús al arrastrar = encajar cada 10 cm. Ctrl+clic = elegir varias (tiras y placas) para moverlas o alinearlas juntas.":
        "Shift while dragging = snap every 10 cm. Ctrl+click = select several (strips and boards) "
        "to move or align them together.",
    "Acercar (rueda del ratón)": "Zoom in (mouse wheel)",
    "Alejar (rueda del ratón)": "Zoom out (mouse wheel)",
    "Ver la sala entera (Ctrl+0)": "Show the whole room (Ctrl+0)",
    "Altavoz": "Speaker",
    "Cabina DJ": "DJ booth",
    "Añadir la cabina del DJ (solo de referencia)": "Add the DJ booth (for reference only)",
    "Añadir un altavoz (solo de referencia)": "Add a speaker (for reference only)",
    "Cambiar la forma de la tira elegida": "Change the shape of the selected strip",
    "Forma de la tira:": "Strip shape:",
    "Quitar la cabina o los altavoces elegidos (Supr)": "Remove the selected booth or speakers (Del)",
    "Rueda = zoom · arrastrar el fondo = mover la vista · Ctrl+rueda = girar · Mayús al arrastrar = encajar cada 10 cm · Ctrl+clic = elegir varias.":
        "Wheel = zoom · drag the background = move the view · Ctrl+wheel = rotate · Shift while dragging = "
        "snap every 10 cm · Ctrl+click = select several.",
    "Tamaño (ancho × fondo)": "Size (width × depth)",
    "También con Ctrl + rueda del ratón (Mayús = de 5 en 5)": "Also with Ctrl + mouse wheel (Shift = 5° steps)",
    "🗑  Quitar": "🗑  Remove",
    "(sin enlazar: usa «Buscar placas»)": "(not linked: use “Find boards”)",
    "Buscar placas": "Find boards",
    "Dirección (opcional)": "Address (optional)",
    "Encuentra las placas encendidas en la red y las enlaza con las de la app":
        "Finds the boards that are switched on in the network and links them to the app's boards",
    "Esta placa destella en blanco unos segundos": "This board flashes white for a few seconds",
    "Identificador": "ID",
    "Identificador del chip de la placa (sale en el monitor serie al arrancar y en «Buscar placas»). Con él se encuentra en la red aunque cambie de IP.":
        "Chip ID of the board (shown in the serial monitor at start-up and in “Find boards”). With it the "
        "board is found in the network even if its IP changes.",
    "No ha respondido ninguna placa. ¿Están encendidas y en la misma Wi-Fi que el PC? Las placas con un programa anterior no responden: vuelve a subirlo.":
        "No board answered. Are they switched on and on the same Wi-Fi as the PC? Boards with an older "
        "program don't answer: upload it again.",
    "No usar": "Don't use",
    "Opcional: nombre en la red o IP, por si no responde a la búsqueda. Varias, separadas por comas.":
        "Optional: network name or IP, in case it doesn't answer the search. Several, separated by commas.",
    "Placa nueva": "New board",
    "Placas de luces encendidas en tu red. Elige a qué placa de la app va cada una; «💡 Parpadear» la hace destellar para saber cuál es.":
        "Light boards switched on in your network. Choose which app board each one is; “💡 Blink” makes it "
        "flash so you know which one it is.",
    "Todas las placas llevan el mismo programa: cada una se presenta con el identificador de su chip y la app la encuentra sola. Con varias placas, todas tienen que estar en la Wi-Fi de casa.":
        "All boards run the same program: each one introduces itself with its chip ID and the app finds it "
        "by itself. With several boards, all of them must be on the home Wi-Fi.",
    "maestra (crea la Wi-Fi)": "master (creates the Wi-Fi)",
    "unida a la maestra": "joined to the master",
    "sin enlazar": "not linked",
    "{n} tiras": "{n} strips",
    "💡 Parpadear": "💡 Blink",
    "🔍 Buscar otra vez": "🔍 Search again",
    "🔍 Buscar placas": "🔍 Find boards",
    "Nombre": "Name",
    "Va en la placa": "On board",
    # --- duración máxima y nube ---
    "Grabación parada sola: duración máxima de {h:g} h": "Recording stopped automatically: maximum length of {h:g} h",
    " · se para en {m} min": " · stops in {m} min",

    "Cuenta en la &nube…": "&Cloud account…",
    "☁ Subir a la nube": "☁ Upload to the cloud",
    "Sube la sesión elegida (audio sin pérdida y marcas) a tu cuenta para revisarla en cualquier navegador o compartirla de forma privada":
        "Uploads the selected session (lossless audio and markers) to your account to review it in any browser or share it privately",
    "Preparando…": "Preparing…",
    "Ya estaba en la nube.": "It was already in the cloud.",
    "Subida.": "Uploaded.",
    "Revisar en la web": "Review on the web",
    "No se pudo subir: {error}": "Could not upload: {error}",
    "No se subió a la nube: no has iniciado sesión (Archivo → Cuenta en la nube…)":
        "Not uploaded to the cloud: you are not signed in (File → Cloud account…)",
    "Nube: {text}": "Cloud: {text}",
    "Sesión subida a la nube: {url}": "Session uploaded to the cloud: {url}",
    "No se pudo subir a la nube: {error}": "Could not upload to the cloud: {error}",
    "Ya se está subiendo otra sesión; sube esta desde el Histórico.":
        "Another session is already uploading; upload this one from the History.",
    "Cuenta en la nube": "Cloud account",
    "Sube tus sesiones grabadas para revisarlas desde cualquier navegador y compartirlas de forma privada. La app sigue funcionando igual sin cuenta.":
        "Upload your recorded sessions to review them from any browser and share them privately. The app works the same without an account.",
    "Servidor": "Server",
    "Correo": "Email",
    "Contraseña": "Password",
    "Subir cada sesión al parar la grabación": "Upload each session when recording stops",
    "Entrar": "Sign in",
    "Salir de la cuenta": "Sign out",
    "🌐 Abrir mi cuenta": "🌐 Open my account",
    "Plan, sesiones en la nube, enlaces para compartir y pagos": "Plan, cloud sessions, share links and payments",
    "Entrar con otra cuenta": "Sign in with another account",
    "Conectado como {email} · plan {plan} · {used} de {max} sesiones · hasta {h:g} h cada una":
        "Signed in as {email} · {plan} plan · {used} of {max} sessions · up to {h:g} h each",
    "Tienes más sesiones de las que permite tu plan: no puedes subir más.":
        "You have more sessions than your plan allows: you cannot upload more.",
    "Comprobando la cuenta…": "Checking the account…",
    "No se pudo comprobar la cuenta: {error}": "Could not check the account: {error}",
    "Escribe el servidor, el correo y la contraseña.": "Enter the server, email and password.",
    "Entrando…": "Signing in…",
    "No se pudo entrar: {error}": "Could not sign in: {error}",
    "Sesión cerrada en este PC.": "Signed out on this PC.",
}


def set_language(lang: str | None) -> None:
    global _lang
    _lang = lang if lang in LANGUAGES else "es"


def language() -> str:
    return _lang


def tr(text: str, **kwargs) -> str:
    out = EN.get(text, text) if _lang == "en" else text
    return out.format(**kwargs) if kwargs else out
