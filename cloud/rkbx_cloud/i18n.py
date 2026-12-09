"""Web en dos idiomas (español e inglés). Decisión del usuario: «la web tiene que estar en dos
idiomas mínimo», con direcciones ``/en/…`` y selector ES/EN.

- Español en ``/``, ``/entrar``, ``/cuenta``, ``/terminos``, ``/privacidad``; inglés en ``/en/``,
  ``/en/login``, ``/en/account``, ``/en/terms``, ``/en/privacy``. ``/en/r/``, ``/en/demo/``,
  ``/en/s/<token>/`` también existen. :class:`LangMiddleware` quita el prefijo ``/en`` (las rutas
  de FastAPI no cambian) y deja el idioma en :func:`current`.
- Los enlaces compartidos ``/s/<token>/``, ``/r/``, ``/demo/`` y la API no llevan idioma: se usa la
  cookie ``lang`` (el selector), si no ``X-Lang`` (la web) o ``Accept-Language`` (la app).
- La primera visita a ``/`` con el navegador en otro idioma que no sea español va a ``/en/``; quien
  eligió idioma con el selector (cookie) no se redirige nunca, y los buscadores tampoco.
- Las páginas están escritas en español; :func:`translate_html` aplica las parejas
  ``web/i18n/<página>.en.json`` (texto en español → inglés, también las de su JavaScript) y pasa
  los enlaces internos a su versión en inglés. Los textos legales en inglés son páginas aparte
  (``terms.en.html``, ``privacy.en.html``).
- Los mensajes del servidor (errores de la API) se escriben en español y se traducen con :func:`t`.
"""

from __future__ import annotations

import json
import re
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

LANGS = ("es", "en")
DEFAULT = "es"
COOKIE = "lang"
_lang: ContextVar[str] = ContextVar("lang", default=DEFAULT)
_prefixed: ContextVar[bool] = ContextVar("lang_prefixed", default=False)

# Páginas con dirección propia en cada idioma (español → inglés)
SLUGS = {"entrar": "login", "cuenta": "account", "terminos": "terms", "privacidad": "privacy",
         "retirada": "takedown", "admin": "admin"}
SLUGS_EN = {v: k for k, v in SLUGS.items()}
ES_PAGES = {"/", *("/" + k for k in SLUGS)}


def current() -> str:
    return _lang.get()


def is_en() -> bool:
    return _lang.get() == "en"


def prefix() -> str:
    """``/en`` si la petición llegó por ``/en/…`` (para cookies con ruta y redirecciones)."""
    return "/en" if _prefixed.get() else ""


def url(path: str, lang: str | None = None) -> str:
    """Dirección de una página en un idioma: ``url("/entrar", "en")`` → ``/en/login``."""
    lang = lang or current()
    if lang != "en":
        return path
    base, sep, rest = path.partition("?")
    head, slash, tail = base.lstrip("/").partition("/")
    return "/en/" + SLUGS.get(head, head) + slash + tail + sep + rest


def es_url(path_en: str) -> str:
    """Dirección en español de una dirección ``/en/…`` (para el selector)."""
    rest = path_en[3:] if path_en.startswith("/en") else path_en
    if not rest or rest == "/":
        return "/"
    head, sep, tail = rest.lstrip("/").partition("/")
    return "/" + SLUGS_EN.get(head, head) + (sep + tail if sep else "")


# ------------------------------------------------------------ detección
def from_accept_language(value: str | None) -> str | None:
    """Primer idioma admitido de ``Accept-Language`` (por orden de preferencia)."""
    best: list[tuple[float, int, str]] = []
    for i, part in enumerate((value or "").split(",")):
        code, _, params = part.strip().partition(";")
        q = 1.0
        m = re.search(r"q=([0-9.]+)", params)
        if m:
            try:
                q = float(m.group(1))
            except ValueError:
                q = 0.0
        lang = code.strip().lower()[:2]
        if lang and q > 0:
            best.append((-q, i, lang))
    for _, _, lang in sorted(best):
        if lang in LANGS:
            return lang
    return None


def _cookie(headers: dict[str, str], name: str) -> str | None:
    for part in headers.get("cookie", "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return v
    return None


def detect(headers: dict[str, str]) -> str:
    """Idioma de una petición sin prefijo: cookie del selector → X-Lang → Accept-Language."""
    for v in (_cookie(headers, COOKIE), headers.get("x-lang")):
        if v in LANGS:
            return v
    return from_accept_language(headers.get("accept-language")) or DEFAULT


def _is_bot(headers: dict[str, str]) -> bool:
    ua = headers.get("user-agent", "").lower()
    return any(w in ua for w in ("bot", "crawl", "spider", "slurp", "preview"))


class LangMiddleware:
    """Middleware ASGI: ``/en/…`` → idioma inglés y ruta sin prefijo; detección en el resto."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        prefixed = False
        if path == "/en":
            return await _redirect(send, "/en/")
        if path.startswith("/en/"):
            lang, prefixed = "en", True
            rest = path[3:]
            head, sep, tail = rest.lstrip("/").partition("/")
            if head in SLUGS:                       # /en/entrar → /en/login (una sola dirección)
                return await _redirect(send, url("/" + head + sep + tail, "en") + _qs(scope))
            path = "/" + SLUGS_EN.get(head, head) + (sep + tail if sep else "")
            scope = dict(scope, path=path, raw_path=path.encode())
        elif path in ES_PAGES:
            # Páginas en español: quien eligió inglés en el selector va a la suya; la primera visita
            # a la portada sigue el idioma del navegador.
            chosen = _cookie(headers, COOKIE)
            want = chosen if chosen in LANGS else None
            if want is None and path == "/" and not _is_bot(headers):
                want = from_accept_language(headers.get("accept-language"))
            if want == "en" and scope.get("method") in ("GET", "HEAD"):
                return await _redirect(send, url(path, "en") + _qs(scope))
            lang = "es"
        else:
            lang = detect(headers)
        t1, t2 = _lang.set(lang), _prefixed.set(prefixed)
        try:
            await self.app(scope, receive, send)
        finally:
            _lang.reset(t1)
            _prefixed.reset(t2)


def _qs(scope) -> str:
    q = scope.get("query_string", b"").decode("latin-1")
    return "?" + q if q else ""


async def _redirect(send, location: str) -> None:
    await send({"type": "http.response.start", "status": 302,
                "headers": [(b"location", location.encode("latin-1")), (b"vary", b"Accept-Language, Cookie"),
                            (b"content-length", b"0")]})
    await send({"type": "http.response.body", "body": b""})


def safe_next(path: str | None) -> str:
    """Solo direcciones de esta web (evita redirecciones abiertas)."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return "/"
    return path


# ------------------------------------------------------------ páginas
@lru_cache(maxsize=64)
def _pairs(path: str, mtime: float) -> tuple[tuple[str, str], ...]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    pairs = [(k, v) for k, v in data.items() if not k.startswith("//")]
    return tuple(sorted(pairs, key=lambda kv: -len(kv[0])))   # las más largas primero


def load_pairs(path: Path) -> tuple[tuple[str, str], ...]:
    if not path.is_file():
        return ()
    return _pairs(str(path), path.stat().st_mtime)


# Enlaces internos entre comillas: "/entrar", '/cuenta', `/r/?id=…`, "/" …
_LINK = re.compile(r'''(?P<q>["'`])(?P<p>/(?:entrar|cuenta|terminos|privacidad|r/|demo/)?)(?=["'`?#])''')


def translate_html(html: str, pairs, lang: str | None = None) -> str:
    """Página en español → idioma pedido (parejas de texto + enlaces + ``lang`` del documento)."""
    lang = lang or current()
    if lang == "es":
        return html
    for es, en in pairs:
        html = html.replace(es, en)
    html = html.replace('<html lang="es">', f'<html lang="{lang}">', 1)
    return _LINK.sub(lambda m: m.group("q") + url(m.group("p"), lang), html)


def lang_switch(current_path: str) -> str:
    """Selector ES · EN (enlaces a la misma página en el otro idioma; guardan la elección)."""
    here = current()
    es_path = es_url(current_path) if current_path.startswith("/en") else current_path
    en_path = current_path if current_path.startswith("/en") else url(current_path, "en")
    items = []
    for code, target in (("es", es_path), ("en", en_path)):
        on = code == here
        style = ("padding:3px 9px;border-radius:999px;font:600 12px/1.4 'JetBrains Mono',ui-monospace,monospace;"
                 "letter-spacing:.06em;text-decoration:none;"
                 + ("background:#22E5FF;color:#07060B" if on else "color:#A9A6BD"))
        current_attr = ' aria-current="true"' if on else ""
        items.append(f'<a href="/lang/{code}?next={quote(target, safe="/?=&")}" hreflang="{code}" lang="{code}"'
                     f'{current_attr} style="{style}">{code.upper()}</a>')
    return ('<nav class="langs" aria-label="Idioma / Language" style="display:inline-flex;gap:2px;padding:2px;'
            'border:1px solid #2A2638;border-radius:999px;vertical-align:middle">' + "".join(items) + "</nav>")


def hreflang_links(base_url: str, es_path: str) -> str:
    """``<link rel="alternate" hreflang>`` para que los buscadores indexen los dos idiomas."""
    base = base_url.rstrip("/")
    en_path = url(es_path, "en")
    return (f'<link rel="alternate" hreflang="es" href="{base}{es_path}">\n'
            f'<link rel="alternate" hreflang="en" href="{base}{en_path}">\n'
            f'<link rel="alternate" hreflang="x-default" href="{base}{es_path}">\n')


# ------------------------------------------------------------ mensajes del servidor
# Clave = texto en español tal cual se escribe en el código (con {parámetros}).
EN: dict[str, str] = {
    "Demasiados intentos. Espera un poco.": "Too many attempts. Please wait a moment.",
    "JSON no válido": "Invalid JSON",
    "Inicia sesión": "Please sign in",
    "Petición no permitida": "Request not allowed",
    "No existe": "Not found",
    "Correo no válido": "Invalid email address",
    "La contraseña debe tener al menos {n} caracteres": "The password must be at least {n} characters long",
    "Hay que aceptar los términos de uso y la política de privacidad":
        "You must accept the terms of use and the privacy policy",
    "Ya existe una cuenta con ese correo": "An account with that email already exists",
    "Correo o contraseña incorrectos": "Wrong email or password",
    "Ya tienes {n} equipos conectados a esta cuenta. Desconecta uno en «Mi cuenta» (en la web) y vuelve a intentarlo.":
        "You already have {n} computers connected to this account. Disconnect one in “My account” "
        "(on the website) and try again.",
    "App de escritorio": "Desktop app",
    "La contraseña actual no es correcta": "The current password is not correct",
    "La recuperación por correo no está disponible: escribe a {email} para restablecer la contraseña":
        "Password recovery by email is not available: write to {email} to reset your password",
    "El enlace ha caducado": "The link has expired",
    "La contraseña no es correcta": "The password is not correct",
    "Cancela antes la suscripción (Gestionar suscripción) y vuelve a intentarlo":
        "Cancel your subscription first (Manage subscription) and try again",
    "No hay ninguna suscripción que gestionar": "There is no subscription to manage",
    "No se pudo abrir el portal de pagos. Inténtalo más tarde.":
        "The payment portal could not be opened. Please try again later.",
    "No se pudo abrir el portal de pagos": "The payment portal could not be opened",
    "No se puede cambiar de plan así": "The plan cannot be changed this way",
    "Tienes más de {n} sesiones: borra algunas antes de bajar de plan":
        "You have more than {n} sessions: delete some before downgrading",
    "No se pudo cambiar el plan. Inténtalo más tarde.": "The plan could not be changed. Please try again later.",
    "Tu banco ha rechazado el cobro de la diferencia. Revisa el método de pago en «Gestionar suscripción» y vuelve a intentarlo.": "Your bank declined the charge for the difference. Check your payment method under “Manage subscription” and try again.",
    "Tu suscripción anterior ya no existe en Paddle. Recarga la página y pulsa «Contratar».": "Your previous subscription no longer exists in Paddle. Reload the page and click “Subscribe”.",
    "firma no válida": "invalid signature",
    "Solo un administrador puede elegir la demo pública": "Only an administrator can choose the public demo",
    "Solo un administrador puede quitar la demo pública": "Only an administrator can remove the public demo",
    "Todavía no hay sesión de demostración": "There is no demo session yet",
    "Este enlace no existe": "This link does not exist",
    "Este enlace ya no está disponible": "This link is no longer available",
    "URL no válida o caducada": "Invalid or expired URL",
    "Content-Type distinto del firmado": "Content-Type differs from the signed one",
    "Tamaño distinto del declarado ({got} ≠ {expected})": "Size differs from the declared one ({got} ≠ {expected})",
    # service.py
    "Faltan los datos de la sesión": "The session data is missing",
    "Los datos de la sesión son demasiado grandes": "The session data is too large",
    "Tipo de archivo no admitido": "File type not supported",
    "El audio debe subirse en FLAC (sin pérdida)": "Audio must be uploaded as FLAC (lossless)",
    "La sesión dura más de {h} h": "The session is longer than {h} h",
    "Tu plan permite sesiones de hasta {h} h. Mejora el plan para subir sesiones de hasta {max} h.":
        "Your plan allows sessions of up to {h} h. Upgrade your plan to upload sessions of up to {max} h.",
    "Tamaño no admitido para {kind}": "Size not allowed for {kind}",
    "Esta sesión ya está en la nube": "This session is already in the cloud",
    "Has llegado al límite de tu plan ({n} sesiones). Borra alguna o mejora el plan.":
        "You have reached your plan's limit ({n} sessions). Delete one or upgrade your plan.",
    "Has llegado al límite de tu plan ({n} sesiones)": "You have reached your plan's limit ({n} sessions)",
    "Falta por subir {kind} (o llegó incompleto)": "{kind} has not been uploaded (or arrived incomplete)",
    "El audio no es válido: {error}": "The audio is not valid: {error}",
    "Como mucho {n} enlaces activos por sesión": "At most {n} active links per session",
    "Los enlaces privados son de los planes de pago. Mejora el plan para compartir tus sesiones.":
        "Private links are part of the paid plans. Upgrade your plan to share your sessions.",
    # nombres de los planes
    "Gratis": "Free",
    # páginas generadas en el servidor
    "← Mi cuenta": "← My account",
    "Sesión de ejemplo grabada con la app, con música sin copyright. Pulsa ▶ Play y mira cómo se mueven los knobs y faders.":
        "Example session recorded with the app, with copyright-free music. Press ▶ Play and watch the knobs and faders move.",
    "Crear cuenta gratis": "Create a free account",
    "Sesión compartida contigo de forma privada · solo para escuchar · no reenvíes este enlace":
        "Session shared with you privately · listen only · please do not forward this link",
    # correo
    "Restablecer la contraseña": "Reset your password",
    "Para elegir una contraseña nueva abre este enlace (caduca en 1 hora):\n\n{link}\n\nSi no lo has pedido tú, ignora este correo.\n\nDudas: {support}":
        "To choose a new password, open this link (it expires in 1 hour):\n\n{link}\n\n"
        "If you did not request it, ignore this email.\n\nQuestions: {support}",
    "Confirma tu cuenta de {brand}": "Confirm your {brand} account",
    "Hola:\n\nPara activar tu cuenta de {brand} abre este enlace (caduca en {days} días):\n\n{link}\n\n"
    "Hasta entonces puedes entrar en la web, pero no conectar la app, subir sesiones ni contratar un plan. "
    "Si no has creado tú la cuenta, ignora este correo: se borrará sola.\n\nDudas: {support}":
        "Hello,\n\nTo activate your {brand} account, open this link (it expires in {days} days):\n\n{link}\n\n"
        "Until then you can sign in to the website, but you cannot connect the app, upload sessions or buy a plan. "
        "If you did not create this account, ignore this email: it will be deleted automatically.\n\nQuestions: {support}",
    "Confirma tu correo antes de seguir: abre el enlace que te hemos enviado (puedes pedir otro en «Mi cuenta»).":
        "Please confirm your email first: open the link we sent you (you can ask for another one in \u201cMy account\u201d).",
    "No se pudo enviar el correo. Inténtalo más tarde o escribe a {email}.":
        "The email could not be sent. Try again later or write to {email}.",
    "Correo de invitado no válido: {email}": "Invalid guest email: {email}",
    "Escribe el correo de al menos un invitado": "Enter the email of at least one guest",
    "Como mucho {n} invitados por enlace": "Up to {n} guests per link",
    "Esta sesión está en revisión por una solicitud de retirada: no se puede compartir":
        "This session is under review following a removal request: it cannot be shared",
    "Marca la declaración: tienes los derechos de las pistas y solo compartes para una revisión privada":
        "Tick the declaration: you hold the rights to the tracks and are only sharing for private review",
    "Compartir no está disponible: el servidor no tiene correo para enviar los códigos a los invitados":
        "Sharing is not available: the server has no email set up to send codes to guests",
    "Entra con la contraseña y el código que te llega al correo":
        "Enter with the password and the code sent to your email",
    "La contraseña del enlace no es correcta": "The link password is not correct",
    "Ese correo no está invitado a este enlace. Pide a quien lo compartió que te añada.":
        "That email is not invited to this link. Ask the person who shared it to add you.",
    "Tu código para escuchar una sesión de {brand}": "Your code to listen to a {brand} session",
    "Tu código es: {code}\n\nCaduca en {m} minutos. Si no lo has pedido tú, ignora este correo.\n\nDudas: {support}":
        "Your code is: {code}\n\nIt expires in {m} minutes. If you did not request it, ignore this email.\n\n"
        "Questions: {support}",
    "El código ha caducado. Pide otro.": "The code has expired. Ask for another one.",
    "Demasiados intentos. Pide otro código.": "Too many attempts. Ask for another code.",
    "El código no es correcto": "The code is not correct",
    "Rellena tu nombre, la dirección y la obra afectada": "Fill in your name, the address and the affected work",
    "Hay que marcar las dos declaraciones": "You must tick both declarations",
    "Solicitud de retirada sobre una de tus sesiones": "Removal request about one of your sessions",
    "Hemos recibido una solicitud de retirada (referencia {ref}) sobre tu sesión del {date}. Mientras la revisamos, "
    "sus enlaces compartidos quedan anulados; tú sigues viéndola en tu cuenta.\n\nSi crees que es un error, responde "
    "a {support} con la referencia.":
        "We have received a removal request (reference {ref}) about your session from {date}. While we review it, "
        "its shared links are revoked; you can still see it in your account.\n\nIf you think this is a mistake, "
        "write to {support} quoting the reference.",
    "Solo un administrador puede hacer esto": "Only an administrator can do this",
    "Tu cuenta no tiene permiso para enviar offsets de Rekordbox":
        "Your account isn't allowed to submit Rekordbox offsets",
    "La tabla de offsets no es válida": "The offsets table isn't valid",
    "La tabla de offsets es demasiado grande": "The offsets table is too large",
    "Acción no válida": "Invalid action",
    "Plan no válido": "Invalid plan",
    "Rekordbox {version} ya está calibrada y validada; no hace falta enviarla otra vez.":
        "Rekordbox {version} is already calibrated and validated; there's no need to submit it again.",
    "Tu calibración de Rekordbox {version}": "Your Rekordbox {version} calibration",
    "¡Gracias por calibrar Rekordbox {version}! Ya está publicada: todos los usuarios con esa versión la reciben "
    "solos.": "Thank you for calibrating Rekordbox {version}! It's now published: everyone on that version gets "
              "it automatically.",
    "Tu recompensa Fundador: {months} meses del plan {plan} gratis. Canjea este código en «Mi cuenta»: {code}":
        "Your Founder reward: {months} months of the {plan} plan for free. Redeem this code in “My account”: {code}",
    "La promoción Fundador ha terminado": "The Founder promotion has ended",
    "Perfil no válido": "Invalid profile",
    "Meses (1-24) o usos (1-1000) no válidos": "Invalid months (1-24) or uses (1-1000)",
    "Ese código no existe o ya no vale": "That code doesn't exist or is no longer valid",
    "Ese código ya se ha usado": "That code has already been used",
    "Ya has canjeado este código": "You've already redeemed this code",
    "Gracias por calibrar Rekordbox {version}. Otra calibración de esa versión ya se ha validado antes, así que la "
    "tuya no se usará. Si tienes otra versión sin calibrar, nos ayudas mucho con ella.":
        "Thank you for calibrating Rekordbox {version}. Another calibration of that version was validated first, so "
        "yours won't be used. If you have another version that isn't calibrated yet, it would help us a lot.",
    "¡Gracias por calibrar Rekordbox {version}! Ya está publicada: todos los usuarios con esa versión la reciben "
    "solos. Te escribiremos con tu recompensa.":
        "Thank you for calibrating Rekordbox {version}! It's now published: everyone on that version gets it "
        "automatically. We'll be in touch about your reward.",
    "Gracias por calibrar Rekordbox {version}. Esta vez no hemos podido usarla; escríbenos a {support} si quieres "
    "repetirla con nuestra ayuda.":
        "Thank you for calibrating Rekordbox {version}. We couldn't use it this time; write to {support} if you'd "
        "like to try again with our help.",
    "No puedes quitarte a ti mismo el permiso de administrador": "You can't remove your own administrator access",
    "Hemos retirado una de tus sesiones": "We have removed one of your sessions",
    "Tras revisar la solicitud de retirada {ref}, hemos borrado tu sesión del {date}.\n\nDudas: {support}":
        "After reviewing removal request {ref}, we have deleted your session from {date}.\n\nQuestions: {support}",
    "Tu sesión vuelve a estar disponible": "Your session is available again",
    "Hemos revisado la solicitud de retirada {ref}: tu sesión del {date} vuelve a estar disponible. Los enlaces que "
    "tenía siguen anulados; crea otros si los necesitas.":
        "We have reviewed removal request {ref}: your session from {date} is available again. Its previous links "
        "remain revoked; create new ones if you need them.",
}


def t(message: str, lang: str | None = None, **params) -> str:
    """Mensaje del servidor en el idioma de la petición (sin traducción → español)."""
    lang = lang or current()
    text = EN.get(message, message) if lang == "en" else message
    if params:
        try:
            text = text.format(**params)
        except (KeyError, IndexError, ValueError):
            text = message.format(**params)
    return text
