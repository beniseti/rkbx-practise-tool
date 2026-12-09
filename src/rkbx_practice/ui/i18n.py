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
    "Antes de empezar": "Before you start",
    "Rekordbox {version} está abierto.": "Rekordbox {version} is open.",
    "Rekordbox está cerrado. Ábrelo y espera a que cargue; esto se actualiza solo.": "Rekordbox is closed. Open it and wait for it to load; this updates by itself.",
    "Buscando la controladora en los dispositivos del PC…": "Looking for your controller in the PC's devices…",
    "No se puede comprobar la controladora en este PC: asegúrate de que está conectada por USB y encendida.": "The controller can't be checked on this PC: make sure it's connected by USB and switched on.",
    "Controladora conectada: {name}.": "Controller connected: {name}.",
    "No encuentro ninguna controladora. Conéctala por USB (y enciéndela, si tiene interruptor); esto se actualiza solo.": "I can't find a controller. Connect it by USB (and switch it on, if it has a switch); this updates by itself.",
    "Se calibrarán {n} decks, los que tienes configurados en la app (Ver → Decks).": "{n} decks will be calibrated, the ones set up in the app (View → Decks).",
    "Cuéntanos un poco de ti": "Tell us a bit about yourself",
    "Bienvenida": "Welcome",
    "Tres preguntas rápidas para preparar la app (y conocerte un poco). Puedes cambiar los decks cuando quieras en Ver → Decks.": "Three quick questions to set up the app (and get to know you a little). You can change the decks any time in View → Decks.",
    "¿Cuántos decks usas?": "How many decks do you use?",
    "Lo habitual (DDJ-FLX4, DDJ-400…)": "The usual (DDJ-FLX4, DDJ-400…)",
    "Dos decks y uno de apoyo": "Two decks plus a spare",
    "Mesas de 4 canales": "4-channel mixers",
    "¿Qué controladora usas casi siempre?": "Which controller do you use most?",
    "Otra": "Other",
    "Elige o escribe el modelo": "Choose or type the model",
    "Buscando controladoras conectadas al PC…": "Looking for controllers connected to the PC…",
    "¿Qué nivel de DJ tienes?": "What's your DJ level?",
    "Principiante": "Beginner",
    "Profesional": "Professional",
    "Estoy empezando": "I'm starting out",
    "Pincho por afición": "I DJ for fun",
    "Pincho en clubes o eventos": "I play clubs or events",
    "Ahora no": "Not now",
    "Guardar y empezar": "Save and start",
    "Detectada en tu PC: {name}": "Detected on your PC: {name}",
    "No se pudo buscar en los dispositivos del PC: elígela de la lista.": "Couldn't search the PC's devices: choose it from the list.",
    "No hay ninguna controladora conectada ahora: elígela de la lista.": "No controller is connected right now: choose it from the list.",
    "<b>Ayúdanos a que la app funcione con tu versión de Rekordbox.</b> Tardarás unos 20 minutos y no se cambia nada de Rekordbox ni de tu biblioteca.<br><br><b>1.</b> Abre Rekordbox y conecta la controladora.<br><b>2.</b> Pulsa <b>«Empezar»</b> y haz lo que te enseña el dibujo: cargar un tema, mover un fader, girar un knob… Cuando lo hayas hecho, pulsa <b>«Hecho»</b>.<br><b>3.</b> Al terminar, pulsa <b>«Probar»</b>, mueve la controladora y mira que los valores se mueven. Al cerrar la ventana podrás enviárnoslo.":
        "<b>Help us make the app work with your Rekordbox version.</b> It takes about 20 minutes and nothing in Rekordbox or your library is changed.<br><br><b>1.</b> Open Rekordbox and connect your controller.<br><b>2.</b> Press <b>“Start”</b> and do what the picture shows: load a track, move a fader, turn a knob… Once done, press <b>“Done”</b>.<br><b>3.</b> When it finishes, press <b>“Test”</b>, move the controller and check the values move. When you close the window you can send it to us.",
    "Modo avanzado (elegir qué calibrar y ver los detalles técnicos)": "Advanced mode (choose what to calibrate and see technical details)",
    "Ver detalles técnicos": "Show technical details",
    "Ocultar detalles técnicos": "Hide technical details",
    "Empezar": "Start",
    "Calibrador": "Calibrator",
    "Pulsa «Empezar». Ten Rekordbox abierto y la controladora conectada.": "Press “Start”. Keep Rekordbox open and your controller connected.",
    "Ayudar a calibrar Rekordbox": "Help calibrate Rekordbox",
    "No encuentro Rekordbox. Ábrelo (y espera a que cargue) y vuelve a abrir esta ventana.": "I can't find Rekordbox. Open it (and wait for it to load), then reopen this window.",
    "✓ Tu versión, Rekordbox {version}, ya funciona con la app: no hace falta calibrarla. ¡Gracias!": "✓ Your version, Rekordbox {version}, already works with the app: no need to calibrate it. Thank you!",
    "Rekordbox {version} detectado. Esta versión todavía no está soportada: con tu ayuda lo estará para todos.": "Rekordbox {version} detected. This version isn't supported yet: with your help it will be, for everyone.",
    "%v de %m datos": "%v of %m items",
    "Enviar la calibración": "Submit calibration",
    "¿Enviar los offsets de Rekordbox {version} para revisarlos? Si están bien, se publicarán para todos los "
    "usuarios.\n\nNota opcional (controladora, qué datos has calibrado, dudas…):":
        "Submit the Rekordbox {version} offsets for review? If they're good, they'll be published for "
        "everyone.\n\nOptional note (controller, which data you calibrated, questions…):",
    "No se pudo enviar: {error}. El archivo sigue guardado en {path}.":
        "Couldn't submit: {error}. The file is still saved at {path}.",
    "¡Gracias! Hemos recibido la calibración de Rekordbox {version}. Te avisaremos cuando esté revisada.":
        "Thank you! We've received the Rekordbox {version} calibration. We'll let you know once it's reviewed.",
    "Plan lleno": "Plan full",
    "Sesión guardada en el PC. Tu plan de la nube está lleno ({used} de {max} sesiones): mejora el plan para guardar más sesiones en la nube.":
        "Session saved on this PC. Your cloud plan is full ({used} of {max} sessions): upgrade your plan to keep more sessions in the cloud.",
    "Mejorar el plan": "Upgrade plan",
    "Subir a la nube": "Upload to the cloud",
    "¿Subir esta sesión a la nube? Usas {used} de {max} sesiones de tu plan.":
        "Upload this session to the cloud? You are using {used} of {max} sessions on your plan.",
    "Cargando la biblioteca de Rekordbox…": "Loading the Rekordbox library…",
    "&Decks": "&Decks",
    "Decks": "Decks",
    "{n} decks": "{n} decks",
    "Guardado: {n} decks. Cierra y vuelve a abrir la app para usarlos.":
        "Saved: {n} decks. Close and reopen the app to use them.",
    "Aquí se dibuja cada paso al calibrar": "Each step is drawn here while calibrating",
    # --- ventana principal y menús ---
    "Práctica Rekordbox": "Rekordbox Practice",
    "&Archivo": "&File",
    "&Salir": "E&xit",
    "&Práctica": "&Practice",
    "&Generar sesión": "&Generate session",
    "Iniciar / parar &grabación": "Start / stop &recording",
    "&Histórico…": "&History…",
    "&Escuchar grabaciones (navegador)": "&Listen to recordings (browser)",
    "&Ver": "&View",
    "Módulo &Práctica": "&Practice module",
    "Módulo &Luces": "&Lights module",
    "&Compactar": "&Compact",
    "Siempre &visible": "Always on &top",
    "&Idioma": "&Language",
    "&Tema": "&Theme",
    "Sistema (Windows)": "System (Windows)",
    "Ay&uda": "&Help",
    "&Acerca de…": "&About…",
    "Práctica": "Practice",
    "Listo": "Ready",
    "Idioma": "Language",
    "Acerca de": "About",
    "Asistente de práctica para Rekordbox: sesiones, grabación de mezclas y luces.":
        "Practice assistant for Rekordbox: sessions, mix recording and lights.",
    "● Buscando Rekordbox…": "● Looking for Rekordbox…",
    "Rekordbox{version} — {mode}": "Rekordbox{version} — {mode}",
    " · offsets de {other}, de prueba": " · trial offsets from {other}",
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
    "⚙ Cambiar sesión": "⚙ Change session",
    "No se ha guardado la sesión: no se grabó audio": "The session was not saved: no audio was recorded",
    "🗑 Borrar": "🗑 Delete",
    "📋 Copiar tracklist": "📋 Copy tracklist",
    "Copia la lista de temas con sus tiempos, lista para pegar en Mixcloud o SoundCloud junto con el archivo de audio": "Copies the track list with timestamps, ready to paste into Mixcloud or SoundCloud along with the audio file",
    "Borra de este PC las sesiones elegidas (datos y audio). Ctrl o Mayús + clic para elegir varias": "Deletes the selected sessions from this PC (data and audio). Ctrl or Shift + click to select several",
    "Esta sesión no tiene temas identificados.": "This session has no identified tracks.",
    "Tracklist copiada. El audio está en {path}": "Tracklist copied. The audio is in {path}",
    "¿Borrar {n} sesiones y su audio de este PC? No se puede deshacer.": "Delete {n} sessions and their audio from this PC? This cannot be undone.",
    "Borrar sesión": "Delete session",
    "¿Borrar esta sesión y su audio de este PC? No se puede deshacer.\n\n{name}": "Delete this session and its audio from this PC? This cannot be undone.\n\n{name}",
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
    # --- editor de efectos ---
    "Cerrar": "Close",
    # --- mis tiras ---
    "Añade tus tiras (hasta 8) y dile cuántas luces tiene cada una y en cuántas partes la quieres dividir. Cada parte de color puede tener su propio efecto. Toca una parte para verla encenderse.":
        "Add your strips (up to 8) and set how many lights each one has and how many parts you want to split it into. Each coloured part can have its own effect. Tap a part to see it light up.",
    "Máximo {n} tiras": "Maximum {n} strips",
    # Diseñador de escenario
    "Mayús al arrastrar = encajar cada 10 cm.": "Shift while dragging = snap every 10 cm.",
    "También con la rueda del ratón (Mayús = de 5 en 5)": "Also with the mouse wheel (Shift = 5° steps)",
    # Formas y varias placas
    "Dónde está en la red": "Where it is on the network",
    "Forma": "Shape",
    "Recta": "Straight",
    "Arco": "Arc",
    "Círculo": "Circle",
    "Esquina en L": "L corner",
    "Rectángulo": "Rectangle",
    "Mayús al arrastrar = encajar cada 10 cm. Ctrl+clic = elegir varias (tiras y placas) para moverlas o alinearlas juntas.":
        "Shift while dragging = snap every 10 cm. Ctrl+click = select several (strips and boards) "
        "to move or align them together.",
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
    "Escribe el correo y la contraseña.": "Enter your email and password.",
    "La nube no está configurada en esta copia de la app (cloud.url).": "The cloud is not set up in this copy of the app (cloud.url).",
    "Entrando…": "Signing in…",
    "No se pudo entrar: {error}": "Could not sign in: {error}",
    "Sesión cerrada en este PC.": "Signed out on this PC.",
    "Módulo {name}": "{name} module",
    "Asistente de práctica para Rekordbox: sesiones y grabación de mezclas.":
        "Practice assistant for Rekordbox: sessions and mix recording.",
    "Neón": "Neon",
    # --- menú Opciones: calibrar Rekordbox (los mensajes del asistente siguen en español) ---
    "&Opciones": "&Options",
    "&Calibrar Rekordbox…": "&Calibrate Rekordbox…",
    "Busca los offsets de tu versión de Rekordbox, pruébalos y guárdalos":
        "Find the offsets for your Rekordbox version, test them and save them",
    "Calibrar Rekordbox": "Calibrate Rekordbox",
    "La calibración solo funciona en Windows, con Rekordbox abierto.":
        "Calibration only works on Windows, with Rekordbox open.",
    "sí": "yes",
    "no": "no",
    "Si tu versión de Rekordbox no tiene offsets, la app no puede ver qué pasa en los decks. Este "
    "asistente los busca: te pedirá acciones (cargar un tema, mover un fader…) y leerá la memoria de "
    "Rekordbox para encontrarlos. Solo lee: nunca cambia nada de Rekordbox.":
        "If your Rekordbox version has no offsets, the app cannot see what is happening on the decks. "
        "This wizard finds them: it will ask you to do things (load a track, move a fader…) and read "
        "Rekordbox's memory to locate them. It only reads: it never changes anything in Rekordbox.",
    "Buscar de nuevo": "Search again",
    "Qué calibrar": "What to calibrate",
    "Lo básico (tema cargado, BPM, posición, faders, EQ)":
        "The basics (loaded track, BPM, position, faders, EQ)",
    "TRIM y efectos (Beat FX, Color FX)": "TRIM and effects (Beat FX, Colour FX)",
    "Crossfader": "Crossfader",
    "Decks:": "Decks:",
    "Deck {n}": "Deck {n}",
    "Pulsa «Empezar calibración». Ten Rekordbox abierto y la controladora conectada.":
        "Press “Start calibration”. Keep Rekordbox open and the controller connected.",
    "Escribe aquí (p. ej. 128.00 o 1:05.3)": "Type here (e.g. 128.00 or 1:05.3)",
    "Aceptar": "OK",
    "Hecho": "Done",
    "Empezar calibración": "Start calibration",
    "Comprobar tras reiniciar Rekordbox": "Check after restarting Rekordbox",
    "Una dirección encontrada puede dejar de valer cuando Rekordbox se cierra y se vuelve a abrir. "
    "Tras guardar, cierra y abre Rekordbox y pulsa aquí: repetirás unas pocas acciones y solo se "
    "conservarán las direcciones que siguen funcionando. Repítelo tras otro reinicio para más seguridad.":
        "An address that was found may stop working once Rekordbox is closed and opened again. After "
        "saving, close and reopen Rekordbox and press here: you will repeat a few actions and only the "
        "addresses that still work will be kept. Repeat it after another restart to be safer.",
    "Probar": "Test",
    "Mesa": "Mixer",
    "Tabla": "Table",
    "(vacío)": "(empty)",
    "Lee los decks unos segundos con lo calibrado: mueve faders y knobs de la controladora y comprueba "
    "que los valores cambian.":
        "Reads the decks for a few seconds with the calibration: move the controller's faders and "
        "knobs and check that the values change.",
    "Guardar": "Save",
    "Cancelar": "Cancel",
    "Parar": "Stop",
    "Trabajando…": "Working…",
    "Calibración": "Calibration",
    "Comprobación tras reiniciar": "Check after restart",
    "Cancelando…": "Cancelling…",
    "Probando: mueve los faders y los knobs de la controladora y mira si los valores cambian "
    "(✗ = no se puede leer). Quedan {s} s.":
        "Testing: move the controller's faders and knobs and watch whether the values change "
        "(✗ = cannot be read). {s} s left.",
    "Prueba terminada.": "Test finished.",
    "Guardado en {path}. La detección en vivo se reconecta para usarlo.":
        "Saved to {path}. Live detection reconnects to use it.",
    "Guardado. Para más seguridad: cierra y abre Rekordbox y pulsa «Comprobar tras reiniciar Rekordbox».":
        "Saved. To be safer: close and reopen Rekordbox and press “Check after restarting Rekordbox”.",
    "Falta una dependencia para calibrar ({name}). Instálala con: pip install numpy pymem":
        "A dependency needed for calibration is missing ({name}). Install it with: pip install numpy pymem",
    "Rekordbox no está abierto (o no se puede leer su memoria). Ábrelo y pulsa «Buscar de nuevo».":
        "Rekordbox is not open (or its memory cannot be read). Open it and press “Search again”.",
    "No se pudo leer la versión de Rekordbox.": "Could not read the Rekordbox version.",
    "No se pudo abrir Rekordbox: {error}": "Could not open Rekordbox: {error}",
    "Elige qué calibrar y al menos un deck.": "Choose what to calibrate and at least one deck.",
    "La calibración está en curso. ¿Cancelarla y cerrar?": "Calibration is in progress. Cancel it and close?",
    "Hay una calibración sin guardar. ¿Cerrar y descartarla?":
        "There is an unsaved calibration. Close and discard it?",
    "Terminado. Pulsa «Probar» para ver si los valores se mueven y «Guardar» para usarlo.":
        "Finished. Press “Test” to see whether the values move and “Save” to use it.",
    "Terminado, pero no hay nada que guardar.": "Finished, but there is nothing to save.",
    "Cancelado. No se ha guardado nada.": "Cancelled. Nothing has been saved.",
    "Error en la calibración: {error}": "Calibration error: {error}",
    "Archivo de offsets no válido: {error}": "Invalid offsets file: {error}",
    "Error leyendo: {error}": "Read error: {error}",
    "No se pudo guardar: {error}": "Could not save: {error}",
    "Rekordbox {version} detectado.": "Rekordbox {version} detected.",
    "Ya hay offsets para esta versión: lo que calibres se añadirá o sustituirá.":
        "There are already offsets for this version: whatever you calibrate will be added or replaced.",
    "Aún no hay offsets para esta versión.": "There are no offsets for this version yet.",
    "Tema cargado": "Loaded track",
    "Posición": "Position",
    "Fader": "Fader",
    "EQ agudos": "EQ high",
    "EQ medios": "EQ mid",
    "EQ graves": "EQ low",
    "TRIM": "TRIM",
    "COLOR": "COLOUR",
    "Master": "Master",
    "Tipo de Color FX": "Colour FX type",
    "Beat FX encendido": "Beat FX on",
    "Beat FX (efecto)": "Beat FX (effect)",
    "Beat FX (beat)": "Beat FX (beat)",
    "Beat FX (nivel)": "Beat FX (level)",
    "Beat FX (canal)": "Beat FX (channel)",
    # --- pantalla de inicio (cuenta obligatoria) y rediseño neón ---
    "Sube tus sesiones grabadas para revisarlas desde cualquier navegador y compartirlas de forma privada.":
        "Upload your recorded sessions to review them from any browser and share them privately.",
    "Tu cuenta": "Your account",
    "Conectado como {email}.": "Signed in as {email}.",
    "Entra en tu cuenta": "Sign in to your account",
    "Necesitas una cuenta gratis para usar {app}. Tus sesiones se graban y se revisan en tu PC; la nube es opcional.":
        "You need a free account to use {app}. Your sessions are recorded and reviewed on your PC; the cloud is optional.",
    "Comprobando tu cuenta…": "Checking your account…",
    "He olvidado la contraseña": "I forgot my password",
    ('Acepto los <a href="{terms}">términos de uso</a> y la <a href="{privacy}">política de privacidad</a>. '
     'Declaro bajo mi responsabilidad que solo subiré grabaciones de mis propias prácticas, que tengo los derechos '
     'o licencias de las pistas y que no difundiré enlaces de forma pública ni masiva.'):
        ('I accept the <a href="{terms}">terms of use</a> and the <a href="{privacy}">privacy policy</a>. '
         'I declare under my own responsibility that I will only upload recordings of my own practice, that I hold '
         'the rights or licences for the tracks and that I will not spread links publicly or massively.'),
    "Crear cuenta gratis": "Create free account",
    "El plan gratis incluye 1 sesión en la nube. Te enviaremos un correo para confirmar la cuenta.":
        "The free plan includes 1 session in the cloud. We will send you an email to confirm your account.",
    "Ya lo he confirmado": "I have confirmed it",
    "Reenviar el correo": "Resend the email",
    "Usar otra cuenta": "Use another account",
    "Creando la cuenta…": "Creating the account…",
    "Comprobando…": "Checking…",
    "Crear cuenta": "Create account",
    "Contraseña (mínimo 8 caracteres)": "Password (at least 8 characters)",
    "Último paso": "Last step",
    ("Te hemos enviado un correo a <b>{email}</b>. Abre el enlace que contiene para activar la cuenta (mira también "
     "en «Spam») y después pulsa «Ya lo he confirmado»."):
        ("We have sent an email to <b>{email}</b>. Open the link in it to activate your account (check your spam "
         "folder too) and then press “I have confirmed it”."),
    "Escribe un correo válido.": "Enter a valid email address.",
    "La contraseña debe tener al menos {n} caracteres.": "The password must be at least {n} characters long.",
    "Hay que aceptar los términos de uso y la política de privacidad.":
        "You must accept the terms of use and the privacy policy.",
    "No se pudo crear la cuenta: {error}": "Could not create the account: {error}",
    "No se pudo reenviar: {error}": "Could not resend: {error}",
    "Hola de nuevo": "Welcome back",
    "Crea tu cuenta": "Create your account",
    "Confirma tu correo": "Confirm your email",
    "Te hemos enviado otro correo a {email}.": "We have sent another email to {email}.",
    "Todavía no está confirmada. Abre el enlace del correo (mira también en «Spam») o pide otro.":
        "It is not confirmed yet. Open the link in the email (check your spam folder too) or ask for another one.",
    "Saldrás de la cuenta en este PC y volverás a la pantalla de inicio.":
        "You will sign out on this PC and go back to the sign-in screen.",
    "La grabación en curso se parará y se guardará.": "The current recording will be stopped and saved.",
    "Salir de la &cuenta…": "Sign &out…",
    "DECK {n}": "DECK {n}",
    "⚠ Sin conexión": "⚠ Offline",
    "No se pudo comprobar la cuenta ({error}). Puedes seguir usando la app sin conexión {days} días más.":
        "The account could not be checked ({error}). You can keep using the app offline for {days} more days.",
    "Sin conexión: la cuenta no se pudo comprobar; la app funciona igual.":
        "Offline: the account could not be checked; the app works anyway.",
    "Cuenta en la nube: plan, subida automática y salir de la cuenta":
        "Cloud account: plan, automatic upload and sign out",
    "Tus grabaciones": "Your recordings",
    "Sesión de práctica": "Practice session",
    "Lista de la sesión": "Session list",
    "Cuenta": "Account",
    "Opciones": "Options",
    "cargado": "loaded",
    "siguiente": "next",
    "comodín": "wildcard",
    "saltado": "skipped",
    # mensajes de cloud/account.py (se traducen en la pantalla de inicio)
    "Entra con tu cuenta para seguir.": "Sign in with your account to continue.",
    "Tu sesión ha caducado o se cerró desde la web. Vuelve a entrar.":
        "Your session has expired or was closed from the website. Please sign in again.",
    ("Hace más de 30 días que no se comprueba tu cuenta. Conéctate a internet y entra para seguir."):
        "Your account has not been checked for more than 30 days. Connect to the internet and sign in to continue.",
    "Marca la casilla de lo que quieras calibrar. «✓ calibrado» = ya está (si lo marcas, se sustituye); «falta» = todavía no. Cada dato se guarda en cuanto termina. Lo que calibres en un deck se intenta también en los demás decks que falten (con unas pocas acciones).":
        "Tick the box of what you want to calibrate. \u201c✓ calibrated\u201d = already done (ticking it replaces it); "
        "\u201cmissing\u201d = not yet. Each item is saved as soon as it is finished. Whatever you calibrate on one deck "
        "is also tried on the other decks that are missing (with just a few actions).",
    "✓ calibrado": "✓ calibrated",
    "Marcar lo que falta": "Tick what is missing",
    "Marca todo lo que aún no está calibrado (en todos los decks)": "Ticks everything not yet calibrated (on all decks)",
    "Desmarcar todo": "Untick all",
    "Guardado: {what}.": "Saved: {what}.",
    "Marca en la tabla al menos un dato que calibrar.": "Tick at least one item to calibrate in the table.",
    "falta": "missing",
    "Terminado y guardado. Pulsa «Probar» para ver si los valores se mueven.":
        "Finished and saved. Press \u201cTest\u201d to see whether the values move.",
    "Terminado, pero no se encontró nada que guardar.": "Finished, but nothing was found to save.",
    "Cancelado. Lo que ya habías terminado está guardado.": "Cancelled. What you had already finished is saved.",
    "Cancelado. No se había terminado ningún dato.": "Cancelled. No item had been finished yet.",
    "global": "global",
    "Lo terminado antes está guardado.": "What was finished before is saved.",
    "EQ agudos (HI)": "EQ high (HI)",
    "EQ medios (MID)": "EQ mid (MID)",
    "EQ graves (LOW)": "EQ low (LOW)",
    # Calibración: temas fijos y dibujo de cada paso
    "Los temas deben tener BPM distintos (al menos 1 BPM de diferencia).":
        "The tracks must have different BPMs (at least 1 BPM apart).",
    "Elige entre 2 y 3 temas.": "Choose 2 or 3 tracks.",
    "{name} no tiene BPM (analízalo en Rekordbox).": "{name} has no BPM (analyse it in Rekordbox).",
    "Temas de calibración": "Calibration tracks",
    "Elige 2 o 3 temas ya analizados, con BPM fijo y distintos entre sí (al menos 1 BPM de diferencia). "
    "Tenlos a mano, por ejemplo en una playlist: el asistente te dirá cuál cargar en cada paso y no "
    "tendrás que escribir el BPM.":
        "Choose 2 or 3 analysed tracks with a fixed BPM, each with a different BPM (at least 1 BPM apart). "
        "Keep them handy, for example in a playlist: the assistant will tell you which one to load at each "
        "step and you won't need to type the BPM.",
    "Buscar por título o artista…": "Search by title or artist…",
    "Algún tema no tiene ruta de análisis: la ruta del tema se calibrará como siempre.":
        "A track has no analysis path: the track path will be calibrated the usual way.",
    "Título": "Title",
    "Artista": "Artist",
    "Elegidos: {list}": "Chosen: {list}",
    "Aún no has elegido ningún tema.": "You haven't chosen any tracks yet.",
    "Como mucho {n} temas: quita uno antes.": "{n} tracks at most: remove one first.",
    "Elegir temas…": "Choose tracks…",
    "Se usan {list}. El asistente te dirá cuál cargar en cada paso y no tendrás que escribir el BPM.":
        "Using {list}. The assistant will tell you which one to load at each step and you won't need to "
        "type the BPM.",
    "Sin temas fijos: el asistente te pedirá cargar temas cualesquiera y escribir su BPM. Elige 2 o 3 "
    "temas con BPM distintos para no tener que escribirlo.":
        "No fixed tracks: the assistant will ask you to load any tracks and type their BPM. Choose 2 or 3 "
        "tracks with different BPMs so you don't have to type it.",
    "Abre la calibración desde la ventana principal, con la biblioteca cargada, para elegir los temas.":
        "Open calibration from the main window, with the library loaded, to choose the tracks.",
    "{knob} del deck {n}: {pos}": "{knob} deck {n}: {pos}",
    "Tempo del deck {n}: 0 %": "Deck {n} tempo: 0 %",
    "Deck {n} ← {what}": "Deck {n} ← {what}",
    "Deck {n}: ▶ unos segundos y luego ⏸": "Deck {n}: ▶ for a few seconds, then ⏸",
    "Deck {n}: MASTER": "Deck {n}: MASTER",
    "tempo a 0 %": "tempo at 0 %",
    "mueve el tempo": "move the tempo",
    "no toques el tempo": "don't touch the tempo",
    "▶ play y ⏸": "▶ play and ⏸",
    "escribe el BPM": "type the BPM",
    "escribe el tiempo": "type the time",
    "no toques el otro deck": "don't touch the other deck",
    "Fader del deck {n}: {pos}": "Deck {n} fader: {pos}",
    "Crossfader: {pos}": "Crossfader: {pos}",
    "Beat FX LEVEL/DEPTH: {pos}": "Beat FX LEVEL/DEPTH: {pos}",
    "Tempo del deck {n}: muévelo un poco (p. ej. +3 %)": "Deck {n} tempo: move it a little (e.g. +3 %)",
    "Beat FX: encendido": "Beat FX: on",
    "Beat FX: apagado": "Beat FX: off",
    "Pulsa uno y escribe su nombre": "Press one and type its name",
    "Elige «{name}»": "Choose \u201c{name}\u201d",
    "Escribe el BPM que muestra el deck {n}": "Type the BPM shown on deck {n}",
    "Escribe el tiempo que muestra el deck {n}": "Type the time shown on deck {n}",
    "un tema": "a track",
    "OTRO tema": "ANOTHER track",
    "el PRIMER tema": "the FIRST track",
    "TIEMPO": "TIME",
    "arriba del todo": "all the way up",
    "abajo del todo": "all the way down",
    "a la mitad": "halfway",
    "al máximo": "to maximum",
    "al mínimo": "to minimum",
    "en el centro": "in the centre",
    "a la derecha (B)": "to the right (B)",
    "a la izquierda (A)": "to the left (A)",
}


def set_language(lang: str | None) -> None:
    global _lang
    _lang = lang if lang in LANGUAGES else "es"


def language() -> str:
    return _lang


def tr(text: str, **kwargs) -> str:
    out = EN.get(text, text) if _lang == "en" else text
    return out.format(**kwargs) if kwargs else out
