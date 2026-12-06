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
    "Módulo {name}": "{name} module",
    "Asistente de práctica para Rekordbox: sesiones y grabación de mezclas.":
        "Practice assistant for Rekordbox: sessions and mix recording.",
    "Neón": "Neon",
}


def set_language(lang: str | None) -> None:
    global _lang
    _lang = lang if lang in LANGUAGES else "es"


def language() -> str:
    return _lang


def tr(text: str, **kwargs) -> str:
    out = EN.get(text, text) if _lang == "en" else text
    return out.format(**kwargs) if kwargs else out
