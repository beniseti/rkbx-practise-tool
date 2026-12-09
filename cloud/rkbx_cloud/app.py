"""Servidor web (FastAPI).

Rutas principales:

- Páginas: ``/`` (landing), ``/entrar`` (entrar / crear cuenta / nueva contraseña), ``/cuenta`` (plan, sesiones,
  enlaces, conexiones de la app), ``/r/`` (revisión de mis sesiones), ``/s/<token>/`` (sesión
  compartida por enlace privado), ``/terminos`` y ``/privacidad``.
- API para la app de escritorio y la web: ``/api/v1/…`` (ver README).
- Webhook de Paddle: ``/api/paddle/webhook``.
- ``/storage/<clave>``: subidas y descargas firmadas cuando el almacenamiento es local.

Autenticación: cookie ``rkbx_session`` (navegador) o ``Authorization: Bearer <token>`` (app de
escritorio). Las peticiones que cambian algo con cookie deben llevar ``X-Requested-With: rkbx``
(un formulario de otra web no puede añadir esa cabecera: protege de CSRF).
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import secrets
from html import escape
import re
import threading
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.responses import (HTMLResponse, JSONResponse, RedirectResponse, Response,
                               StreamingResponse)
from sqlalchemy import select

from . import admin, founder, i18n, mail, paddle, service
from .db import (AuthToken, DownloadClick, CloudSession, ShareCode, ShareLink, TakedownRequest, User, make_engine,
                 make_sessionmaker, utcnow, aware)
from .plans import FREE, ORDER, check_pricing, plans
from .security import (MIN_PASSWORD, RateLimiter, check_sign, hash_password, new_token, sign,
                       token_hash, verify_password)
from .i18n import t as tr
from .service import ServiceError
from .settings import Settings
from .storage import LocalStorage, Storage, make_storage, valid_key

log = logging.getLogger(__name__)

WEB = Path(__file__).with_name("web")
COOKIE = "rkbx_session"
CSRF_HEADER = "x-requested-with"
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
CHUNK = 1024 * 1024


def create_app(settings: Settings | None = None, storage: Storage | None = None,
               check_prices: bool = True) -> FastAPI:
    s = settings or Settings.from_env()
    s.ensure_secret()
    if check_prices:
        problems = check_pricing(s)
        if problems:
            raise RuntimeError("Precios no válidos:\n  " + "\n  ".join(problems))
    engine = make_engine(s.database_url)
    Session_ = make_sessionmaker(engine)
    store = storage or make_storage(s)
    limiter = RateLimiter()

    @asynccontextmanager
    async def lifespan(_app):
        # Limpieza periódica (subidas abandonadas, sesiones que sobran tras el periodo de gracia…)
        if s.cleanup_interval_h > 0:
            def _loop():
                while True:
                    time.sleep(s.cleanup_interval_h * 3600)
                    try:
                        with Session_() as db:
                            log.info("Limpieza: %s", service.cleanup(s, db, store))
                    except Exception:  # noqa: BLE001
                        log.exception("Limpieza")
            threading.Thread(target=_loop, name="cleanup", daemon=True).start()
        # Offsets de Rekordbox desde GitHub: al arrancar y luego cada N minutos
        if s.offsets_sync_minutes > 0:
            def _sync_loop():
                from . import offsets_sync
                while True:
                    try:
                        offsets_sync.sync(s)
                    except Exception:  # noqa: BLE001
                        log.exception("Offsets de GitHub")
                    time.sleep(s.offsets_sync_minutes * 60)
            threading.Thread(target=_sync_loop, name="offsets-sync", daemon=True).start()
        yield

    app = FastAPI(title="rkbx-practice cloud", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.settings, app.state.storage, app.state.sessionmaker = s, store, Session_

    # ------------------------------------------------------------ utilidades
    def client_ip(request: Request) -> str:
        if s.trust_proxy:
            fwd = request.headers.get("x-forwarded-for")
            if fwd:
                return fwd.split(",")[-1].strip()   # la última la añade nuestro proxy (Caddy); las anteriores las puede inventar el cliente
        return request.client.host if request.client else "?"

    def limit(request: Request, bucket: str, n: int, per_s: float) -> None:
        if not limiter.allow(bucket, client_ip(request), n, per_s):
            raise ServiceError(429, "Demasiados intentos. Espera un poco.")

    def err(status: int, message: str, **extra) -> JSONResponse:
        return JSONResponse({"error": tr(message), **extra}, status_code=status)

    async def body_json(request: Request) -> dict:
        try:
            data = await request.json()
        except Exception:  # noqa: BLE001
            raise ServiceError(400, "JSON no válido")
        if not isinstance(data, dict):
            raise ServiceError(400, "JSON no válido")
        return data

    def here(request: Request) -> str:
        """Dirección tal como la ve el navegador (con ``/en`` si lo llevaba)."""
        return i18n.prefix() + request.url.path

    def page(name: str, request: Request, status: int = 200, index: bool = False,
             noindex: bool = False) -> HTMLResponse:
        """Página de ``web/`` en el idioma de la petición (ver :mod:`.i18n`)."""
        src = WEB / name
        en_file = src.with_name(src.stem + ".en.html")
        if i18n.is_en() and en_file.is_file():          # textos legales: página propia en inglés
            html = i18n.translate_html(en_file.read_text(encoding="utf-8"), ())
        else:
            html = i18n.translate_html(src.read_text(encoding="utf-8"),
                                       i18n.load_pairs(WEB / "i18n" / f"{src.stem}.en.json"))
        html = html.replace("{{LANGS}}", i18n.lang_switch(here(request)))
        if index:
            es_path = i18n.es_url(here(request))
            html = html.replace("</head>", i18n.hreflang_links(s.base_url, es_path) + "</head>", 1)
        if noindex:      # textos legales con los datos del titular: fuera de los buscadores (usuario)
            html = html.replace("<head>", '<head>\n<meta name="robots" content="noindex, nofollow">', 1)
        html = html.replace("</head>", ICON_LINKS + "</head>", 1)
        resp = HTMLResponse(html.replace("{{BRAND}}", escape(s.brand_name)), status_code=status)
        resp.headers["Content-Language"] = i18n.current()
        if noindex:
            resp.headers["X-Robots-Tag"] = "noindex, nofollow"
        return resp

    def auth(request: Request, db, required: bool = True) -> User | None:
        """Usuario de la petición (Bearer de la app o cookie del navegador)."""
        tok, via_cookie = None, False
        h = request.headers.get("authorization", "")
        if h.lower().startswith("bearer "):
            tok = h[7:].strip()
        elif request.cookies.get(COOKIE):
            tok, via_cookie = request.cookies[COOKIE], True
        row = None
        if tok:
            row = db.scalar(select(AuthToken).where(AuthToken.token_hash == token_hash(tok)))
            if row is not None and (row.kind not in ("web", "app") or
                                    (row.expires_at and aware(row.expires_at) < utcnow())):
                row = None
        if row is None:
            if required:
                raise ServiceError(401, "Inicia sesión")
            return None
        if via_cookie and request.method not in ("GET", "HEAD") and \
                request.headers.get(CSRF_HEADER) != "rkbx":
            raise ServiceError(403, "Petición no permitida")
        now = utcnow()
        if row.last_used_at is None or now - aware(row.last_used_at) > timedelta(minutes=5):
            row.last_used_at = now
            db.commit()
        return row.user

    def set_login_cookie(resp: Response, db, user: User) -> None:
        tok = new_token()
        db.add(AuthToken(user_id=user.id, token_hash=token_hash(tok), kind="web",
                         expires_at=utcnow() + timedelta(days=s.web_session_days)))
        db.commit()
        resp.set_cookie(COOKIE, tok, max_age=s.web_session_days * 86400, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path="/")

    def own_session(db, user: User, cs_id: str) -> CloudSession:
        cs = db.get(CloudSession, cs_id)
        if cs is None or cs.user_id != user.id or cs.status != "ready":
            raise ServiceError(404, "No existe")
        return cs

    # ------------------------------------------------------------ middleware
    @app.middleware("http")
    async def headers_and_db(request: Request, call_next):
        head = request.method == "HEAD"          # comprobadores de enlaces y monitores: como GET sin cuerpo
        if head:
            request.scope["method"] = "GET"
        try:
            response = await call_next(request)
        except ServiceError as exc:
            response = err(exc.status, exc.localized(), **exc.extra)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")   # el token del enlace no sale
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy",
                                    "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if s.secure_cookies:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        p = request.url.path
        if p.startswith(("/api/", "/r/", "/s/", "/cuenta", "/storage/")):
            response.headers.setdefault("Cache-Control", "no-store")
        if p.startswith(("/s/", "/r/", "/cuenta", "/storage/", "/api/")):
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        if head:
            from starlette.responses import Response as _R
            return _R(status_code=response.status_code, headers=dict(response.headers))
        return response

    from starlette.exceptions import HTTPException as _StarletteHTTP

    @app.exception_handler(_StarletteHTTP)
    async def http_error(request: Request, exc: _StarletteHTTP):
        """404 de una página (no de la API): página propia en vez de JSON en crudo."""
        p = request.url.path
        if exc.status_code == 404 and request.method in ("GET", "HEAD") and "/api/" not in p \
                and not p.startswith(("/storage/", "/static/")) \
                and "text/html" in request.headers.get("accept", ""):
            return page("notfound.html", request, status=404)
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(ServiceError)
    async def service_error(_request: Request, exc: ServiceError):
        return err(exc.status, exc.localized(), **exc.extra)

    # ------------------------------------------------------------ páginas
    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, web: str | None = None):
        # Decisión del usuario: con la sesión iniciada no se enseña la landing sino la revisión de
        # sesiones (/r/). `?web=1` (enlace «Ver la web» de «Mi cuenta») la muestra igualmente.
        if web is None and request.cookies.get(COOKIE):
            with Session_() as db:
                user = auth(request, db, required=False)
                if user is not None:
                    # Decisión del usuario: un administrador va directo al panel.
                    resp = RedirectResponse(i18n.url("/admin" if user.is_admin else "/r/"), status_code=302)
                    resp.headers["Vary"] = "Accept-Language, Cookie"
                    resp.headers["Cache-Control"] = "no-store"
                    return resp
        resp = page("landing.html", request, index=True)
        resp.headers["Vary"] = "Accept-Language, Cookie"
        remember_source(request, resp)
        return resp

    # Origen de las visitas (plan de lanzamiento: medir qué foro funciona). El primer enlace con
    # `utm_source` que se abre queda en una cookie de 30 días; se apunta en la cuenta al crearla y
    # en cada clic de «Descargar». Sin datos personales ni analítica de terceros.
    SRC_COOKIE = "rkbx_src"
    SRC_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,39}$")

    def utm_source(request: Request) -> str | None:
        v = (request.query_params.get("utm_source") or "").strip().lower()
        return v if SRC_RE.match(v) else None

    def remember_source(request: Request, resp) -> None:
        src = utm_source(request)
        if src and not request.cookies.get(SRC_COOKIE):
            resp.set_cookie(SRC_COOKIE, src, max_age=30 * 86400, httponly=True, samesite="lax",
                            secure=request.url.scheme == "https")

    def known_source(request: Request) -> str | None:
        v = (request.cookies.get(SRC_COOKIE) or "").strip().lower()
        return v if SRC_RE.match(v) else utm_source(request)

    DL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(exe|zip|txt)$")

    @app.get("/descargas/{name}")
    def download_file(name: str):
        """Instaladores de la carpeta `DOWNLOADS_DIR` (volumen `cloud/downloads` en Docker)."""
        from fastapi.responses import FileResponse
        base = Path(s.downloads_dir).resolve()
        f = (base / name).resolve()
        if not DL_NAME.match(name) or f.parent != base or not f.is_file():
            return Response(status_code=404)
        return FileResponse(f, filename=name, media_type="application/octet-stream")

    @app.get("/descargar")
    def download(request: Request):
        """Lleva al instalador (`DOWNLOAD_URL`) y cuenta el clic con su origen."""
        if not s.download_url:
            return RedirectResponse(i18n.url("/"), status_code=302)
        with Session_() as db:
            db.add(DownloadClick(source=known_source(request)))
            db.commit()
        resp = RedirectResponse(s.download_url, status_code=302)
        resp.headers["Cache-Control"] = "no-store"
        remember_source(request, resp)
        return resp

    @app.get("/entrar", response_class=HTMLResponse)
    def enter(request: Request):
        return page("entrar.html", request, index=True)

    @app.get("/cuenta", response_class=HTMLResponse)
    def account_page(request: Request):
        with Session_() as db:
            if auth(request, db, required=False) is None:
                return RedirectResponse(i18n.url("/entrar"), status_code=303)
        return page("account.html", request)

    @app.get("/admin", response_class=HTMLResponse)
    def admin_page(request: Request):
        """Panel de administración (métricas, usuarios, offsets enviados, retiradas)."""
        with Session_() as db:
            user = auth(request, db, required=False)
            if user is None:
                return RedirectResponse(i18n.url("/entrar"), status_code=303)
            if not user.is_admin:
                return RedirectResponse(i18n.url("/cuenta"), status_code=303)
        return page("admin.html", request, noindex=True)

    @app.get("/api/v1/admin/metrics")
    def admin_metrics(request: Request):
        with Session_() as db:
            require_admin(request, db)
            return admin.metrics(s, db)

    @app.get("/api/v1/admin/users")
    def admin_users(request: Request, q: str = "", role: str = "", page: int = 0):
        with Session_() as db:
            require_admin(request, db)
            return admin.list_users(s, db, q, role, page)

    @app.post("/api/v1/admin/users/{user_id}")
    async def admin_user_update(request: Request, user_id: str):
        data = await body_json(request)
        with Session_() as db:
            me = require_admin(request, db)
            return admin.update_user(s, db, me, user_id, data)

    @app.get("/api/v1/admin/offsets")
    def admin_offsets(request: Request):
        with Session_() as db:
            require_admin(request, db)
        return {"submissions": admin.list_submissions(s)}

    @app.get("/api/v1/admin/offsets/compare/{version}")
    def admin_offsets_compare(request: Request, version: str):
        with Session_() as db:
            require_admin(request, db)
        return admin.compare_submissions(s, version)

    @app.get("/api/v1/admin/offsets/{version}/{sub_id}")
    def admin_offset_file(request: Request, version: str, sub_id: str):
        with Session_() as db:
            require_admin(request, db)
        data = admin.submission_file(s, version, sub_id)
        return Response(json.dumps(data["offsets"], ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{version}.json"'})

    @app.post("/api/v1/admin/offsets/{version}/{sub_id}")
    async def admin_offset_review(request: Request, version: str, sub_id: str):
        data = await body_json(request)
        with Session_() as db:
            require_admin(request, db)
        res = admin.review_submission(s, version, sub_id, str(data.get("action") or ""))
        if res["submitted_by"]:
            ok = data.get("action") == "approve"
            reward = None
            if ok:
                with Session_() as db:
                    reward = founder.calibration_reward(s, db, version, res["submitted_by"])
                res["reward_code"] = reward
            thanks = tr("¡Gracias por calibrar Rekordbox {version}! Ya está publicada: todos los usuarios con esa "
                        "versión la reciben solos.", version=version)
            if reward:
                thanks += "\n\n" + tr("Tu recompensa Fundador: {months} meses del plan {plan} gratis. Canjea este "
                                       "código en «Mi cuenta»: {code}", months=s.founder_calibration_months,
                                       plan=tr(s.founder_calibration_plan.capitalize()), code=reward)
            mail.send(s, res["submitted_by"],
                      tr("Tu calibración de Rekordbox {version}", version=version),
                      thanks if ok else
                      tr("Gracias por calibrar Rekordbox {version}. Esta vez no hemos podido usarla; escríbenos a "
                         "{support} si quieres repetirla con nuestra ayuda.", version=version, support=s.support_email))
        for email in res.get("superseded", []):
            mail.send(s, email, tr("Tu calibración de Rekordbox {version}", version=version),
                      tr("Gracias por calibrar Rekordbox {version}. Otra calibración de esa versión ya se ha validado "
                         "antes, así que la tuya no se usará. Si tienes otra versión sin calibrar, nos ayudas mucho "
                         "con ella.", version=version))
        return res

    @app.post("/api/v1/me/profile")
    async def me_profile(request: Request):
        data = await body_json(request)
        with Session_() as db:
            user = auth(request, db)
            return {"profile": service.set_profile(db, user, data)}

    # ------------------------------------------------------------ códigos «Fundador»
    @app.get("/api/v1/founder")
    def founder_status(request: Request):
        with Session_() as db:
            return founder.promo_status(s, db)

    @app.post("/api/v1/founder/redeem")
    async def founder_redeem(request: Request):
        limit(request, "founder", 10, 600)
        data = await body_json(request)
        with Session_() as db:
            user = auth(request, db)
            require_confirmed(user)
            return founder.redeem(s, db, user, str(data.get("code") or ""))

    @app.get("/api/v1/admin/founder")
    def admin_founder(request: Request):
        with Session_() as db:
            require_admin(request, db)
            return {"promo": founder.promo_status(s, db), "codes": founder.list_codes(db)}

    @app.post("/api/v1/admin/founder")
    async def admin_founder_create(request: Request):
        data = await body_json(request)
        with Session_() as db:
            require_admin(request, db)
            try:
                months, uses = int(data.get("months") or 0), int(data.get("max_uses") or 1)
            except (TypeError, ValueError):
                raise ServiceError(400, "Meses (1-24) o usos (1-1000) no válidos")
            code = founder.create_code(s, db, str(data.get("plan") or ""), months, uses,
                                       str(data.get("reason") or "feedback"), str(data.get("note") or ""))
            return founder.code_public(code)

    @app.post("/api/v1/admin/founder/{code_id}/revoke")
    def admin_founder_revoke(request: Request, code_id: str):
        with Session_() as db:
            require_admin(request, db)
            founder.revoke(db, code_id)
            return {"ok": True}

    @app.get("/terminos", response_class=HTMLResponse)
    def terms(request: Request):
        return page("terms.html", request, noindex=True)

    @app.get("/privacidad", response_class=HTMLResponse)
    def privacy(request: Request):
        return page("privacy.html", request, noindex=True)

    @app.get("/retirada", response_class=HTMLResponse)
    def takedown_page(request: Request):
        return page("takedown.html", request, index=True)

    @app.post("/api/v1/takedown")
    async def takedown(request: Request):
        """Solicitud de retirada de un titular de derechos: se bloquea al momento la sesión denunciada
        (enlaces anulados, fuera de la demo) y queda pendiente de revisión (decisión del usuario)."""
        limit(request, "takedown", 5, 3600)
        data = await body_json(request)
        f = {k: str(data.get(k) or "").strip() for k in ("name", "email", "url", "work", "details")}
        if not f["name"] or not f["work"] or not f["url"]:
            raise ServiceError(400, "Rellena tu nombre, la dirección y la obra afectada")
        if not EMAIL_RE.match(f["email"].lower()):
            raise ServiceError(400, "Correo no válido")
        if data.get("good_faith") is not True or data.get("accurate") is not True:
            raise ServiceError(400, "Hay que marcar las dos declaraciones")
        with Session_() as db:
            cs = service.find_reported_session(s, db, f["url"])
            req = TakedownRequest(session_id=cs.id if cs else None, url=f["url"][:600], name=f["name"][:200],
                                  email=f["email"].lower()[:320], work=f["work"][:4000],
                                  details=f["details"][:8000] or None)
            db.add(req)
            if cs is not None:
                service.block_session(db, cs)
            db.commit()
            ref = req.id[:8].upper()
            mail.send(s, s.support_email, f"[{s.brand_name}] Solicitud de retirada {ref}",
                      f"Referencia: {ref}\nNombre: {req.name}\nCorreo: {req.email}\nDirección: {req.url}\n"
                      f"Sesión: {cs.id + ' (bloqueada)' if cs else 'no encontrada'}\n\nObra:\n{req.work}\n\n"
                      f"Detalles:\n{req.details or '—'}\n\nRevísala en {s.base_url}/cuenta")
            if cs is not None:
                owner = cs.user
                mail.send(s, owner.email, tr("Solicitud de retirada sobre una de tus sesiones"),
                          tr("Hemos recibido una solicitud de retirada (referencia {ref}) sobre tu sesión del {date}. "
                             "Mientras la revisamos, sus enlaces compartidos quedan anulados; tú sigues viéndola en "
                             "tu cuenta.\n\nSi crees que es un error, responde a {support} con la referencia.",
                             ref=ref, date=(cs.started_at or "")[:10], support=s.support_email))
            return {"ok": True, "ref": ref, "blocked": cs is not None}

    def require_admin(request: Request, db) -> User:
        user = auth(request, db)
        if not user.is_admin:
            raise ServiceError(403, "Solo un administrador puede hacer esto")
        return user

    @app.get("/api/v1/admin/takedowns")
    def admin_takedowns(request: Request):
        with Session_() as db:
            require_admin(request, db)
            rows = db.scalars(select(TakedownRequest).order_by(TakedownRequest.created_at.desc())).all()
            out = []
            for r in rows[:200]:
                cs = db.get(CloudSession, r.session_id) if r.session_id else None
                out.append({"id": r.id, "ref": r.id[:8].upper(), "created_at": aware(r.created_at).isoformat(),
                            "status": r.status, "name": r.name, "email": r.email, "url": r.url, "work": r.work,
                            "details": r.details, "session": None if cs is None else {
                                "id": cs.id, "owner": cs.user.email, "started_at": cs.started_at,
                                "blocked": cs.blocked_at is not None}})
            return {"requests": out}

    @app.post("/api/v1/admin/takedowns/{req_id}")
    async def admin_takedown_action(request: Request, req_id: str):
        """remove = borrar la sesión · restore = desbloquearla (los enlaces siguen anulados) · close = cerrar."""
        data = await body_json(request)
        action = data.get("action")
        if action not in ("remove", "restore", "close"):
            raise ServiceError(400, "Acción no válida")
        with Session_() as db:
            require_admin(request, db)
            r = db.get(TakedownRequest, req_id)
            if r is None:
                raise ServiceError(404, "No existe")
            cs = db.get(CloudSession, r.session_id) if r.session_id else None
            if cs is not None and action == "remove":
                owner = cs.user
                service.delete_session(s, db, store, owner, cs)
                mail.send(s, owner.email, tr("Hemos retirado una de tus sesiones"),
                          tr("Tras revisar la solicitud de retirada {ref}, hemos borrado tu sesión del {date}.\n\n"
                             "Dudas: {support}", ref=r.id[:8].upper(), date=(cs.started_at or "")[:10],
                             support=s.support_email))
            elif cs is not None and action == "restore":
                cs.blocked_at = None
                mail.send(s, cs.user.email, tr("Tu sesión vuelve a estar disponible"),
                          tr("Hemos revisado la solicitud de retirada {ref}: tu sesión del {date} vuelve a estar "
                             "disponible. Los enlaces que tenía siguen anulados; crea otros si los necesitas.",
                             ref=r.id[:8].upper(), date=(cs.started_at or "")[:10]))
            r.status = {"remove": "removed", "restore": "restored", "close": "dismissed"}[action]
            r.resolved_at = utcnow()
            db.commit()
            return {"ok": True}

    @app.get("/lang/{code}")
    def choose_lang(code: str, next: str = "/"):
        """Selector ES · EN: guarda la elección (cookie) y vuelve a la misma página en ese idioma."""
        if code not in i18n.LANGS:
            raise ServiceError(404, "No existe")
        resp = RedirectResponse(i18n.safe_next(next), status_code=303)
        resp.set_cookie(i18n.COOKIE, code, max_age=365 * 86400, secure=s.secure_cookies,
                        samesite="lax", path="/")
        return resp

    # Icono de la web (el mismo que la app; generado con packaging/make_icon.py)
    ICON_LINKS = ('<link rel="icon" href="/favicon.ico" sizes="any">'
                  '<link rel="icon" type="image/png" href="/static/icon.png">'
                  '<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">\n')

    @app.get("/favicon.ico")
    def favicon():
        return Response((WEB / "favicon.ico").read_bytes(), media_type="image/x-icon",
                        headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/static/{name}")
    def static(name: str):
        types = {"style.css": "text/css; charset=utf-8", "common.js": "text/javascript; charset=utf-8",
                 "legal.js": "text/javascript; charset=utf-8",
                 "icon.png": "image/png", "apple-touch-icon.png": "image/png",
                 "demo_sessions.json": "application/json"}
        if name not in types:
            raise ServiceError(404, "No existe")
        return Response((WEB / name).read_bytes(), media_type=types[name],
                        headers={"Cache-Control": "public, max-age=3600"})

    # ------------------------------------------------------------ offsets de Rekordbox (públicos)
    from .offsets_sync import OFFSET_NAME

    @app.get("/api/v1/offsets")
    def offsets_index():
        """Versiones de Rekordbox con offsets y si hay firmas (la app descarga lo que le falte)."""
        d = Path(s.offsets_dir)
        names = sorted(p.name for p in d.glob("*.json") if OFFSET_NAME.match(p.name)) if d.is_dir() else []
        versions = [n[:-5] for n in names if n != "signatures.json"]
        return {"versions": versions, "signatures": "signatures.json" in names,
                "components": {v: offsets_components(d / f"{v}.json") for v in versions}}

    def offsets_components(path: Path) -> dict:
        """Qué datos lee cada versión (para la web): por dato, los decks que lo tienen; y los globales.
        Solo nombres de datos, nunca direcciones."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"decks": [], "deck": {}, "global": []}
        decks = data.get("decks") if isinstance(data.get("decks"), dict) else {}
        per_field: dict[str, list[str]] = {}
        for deck in sorted(decks, key=lambda k: (len(str(k)), str(k))):
            fields = decks[deck] if isinstance(decks[deck], dict) else {}
            for name in fields:
                if not str(name).startswith("_"):
                    per_field.setdefault(str(name), []).append(str(deck))
        glob = data.get("global") if isinstance(data.get("global"), dict) else {}
        return {"decks": [str(k) for k in sorted(decks, key=lambda k: (len(str(k)), str(k)))],
                "deck": per_field, "global": sorted(str(k) for k in glob if not str(k).startswith("_"))}

    @app.get("/api/v1/offsets/{name}")
    def offsets_file(name: str):
        path = Path(s.offsets_dir) / name
        if not OFFSET_NAME.match(name) or not path.is_file():
            raise ServiceError(404, "No existe")
        return Response(path.read_bytes(), media_type="application/json",
                        headers={"Cache-Control": "public, max-age=3600"})

    @app.post("/api/v1/offsets/submit")
    async def offsets_submit(request: Request):
        """Un calibrador (o administrador) envía la tabla de offsets que ha calibrado en su PC. Se guarda
        aparte para revisarla; nunca se publica sola en `offsets_dir`."""
        limit(request, "offsets_submit", 20, 3600)
        data = await body_json(request)
        with Session_() as db:
            user = auth(request, db)
            require_confirmed(user)
            if not (user.is_admin or user.is_calibrator):
                raise ServiceError(403, "Tu cuenta no tiene permiso para enviar offsets de Rekordbox")
            table = data.get("offsets")
            version = str((table or {}).get("version") or "") if isinstance(table, dict) else ""
            if not OFFSET_NAME.match(version + ".json") or version == "signatures" \
                    or not isinstance(table.get("decks"), dict):
                raise ServiceError(400, "La tabla de offsets no es válida")
            if (Path(s.offsets_dir) / f"{version}.json").is_file():
                # Ya calibrada y validada: no se vuelve a calibrar (ni a dar otra recompensa) por ella.
                raise ServiceError(409, "Rekordbox {version} ya está calibrada y validada; no hace falta enviarla "
                                        "otra vez.", params={"version": version}, code="already_published")
            raw = json.dumps(table, ensure_ascii=False, indent=2)
            if len(raw) > 512 * 1024:
                raise ServiceError(413, "La tabla de offsets es demasiado grande")
            fields = sorted({f"{k}:{d}" for d, flds in table["decks"].items() if isinstance(flds, dict)
                             for k in flds} | {f"{k}" for k in (table.get("global") or {})})
            now = utcnow()
            folder = Path(s.offset_submissions_dir) / version
            folder.mkdir(parents=True, exist_ok=True)
            name = f"{now.strftime('%Y%m%d-%H%M%S')}-{user.id[:8]}.json"
            note = str(data.get("note") or "")[:2000]
            (folder / name).write_text(json.dumps({
                "submitted_by": user.email, "user_id": user.id, "submitted_at": now.isoformat(),
                "app_version": str(data.get("app_version") or "")[:32], "note": note,
                "fields": fields, "offsets": table}, ensure_ascii=False, indent=2), encoding="utf-8")
            mail.send(s, s.support_email, f"Offsets de Rekordbox {version} enviados por {user.email}",
                      f"{user.email} ha enviado offsets para Rekordbox {version}.\n\nDatos: {', '.join(fields)}"
                      f"\nNota: {note or '-'}\n\nArchivo en el servidor: {folder / name}\n"
                      "Revísalo y, si vale, súbelo a data/offsets en GitHub.")
            return {"ok": True, "version": version, "id": name[:-5]}

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/robots.txt")
    def robots():
        return Response("User-agent: *\nDisallow: /s/\nDisallow: /r/\nDisallow: /cuenta\nDisallow: /admin\nDisallow: /lang/\n"
                        "Disallow: /en/s/\nDisallow: /en/r/\nDisallow: /en/account\nDisallow: /en/admin\n",
                        media_type="text/plain")

    def review_page(request: Request, banner: str, index: bool = False) -> HTMLResponse:
        """Página de revisión (la misma que en el PC) en el idioma de la petición, con su cabecera."""
        src = Path(s.review_html)
        html = i18n.translate_html(src.read_text(encoding="utf-8"),
                                   i18n.load_pairs(src.with_name(src.stem + ".en.json")))
        if not index:
            html = html.replace("<head>", '<head>\n<meta name="robots" content="noindex, nofollow">', 1)
        else:
            html = html.replace("</head>", i18n.hreflang_links(s.base_url, i18n.es_url(here(request)))
                                + "</head>", 1)
        banner = ('<div style="padding:8px 16px;background:#0E0C16;border-bottom:1px solid #2A2638;display:flex;'
                  'flex-wrap:wrap;gap:8px 16px;align-items:center;justify-content:space-between">'
                  f'{banner}{i18n.lang_switch(here(request))}</div>')
        html = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + banner, html, count=1)
        html = html.replace("</head>", ICON_LINKS + "</head>", 1)
        resp = HTMLResponse(html)
        resp.headers["Content-Language"] = i18n.current()
        return resp

    # ------------------------------------------------------------ API: cuenta
    @app.get("/api/v1/plans")
    def api_plans():
        return {"plans": service.plans_public(s), "max_session_s": s.max_session_s,
                "grace_days": s.grace_days, "max_app_devices": s.max_app_devices,
                "download_url": s.download_url, "brand": s.brand_name, "support_email": s.support_email}

    @app.post("/api/v1/auth/register")
    async def register(request: Request):
        limit(request, "auth", 20, 600)
        data = await body_json(request)
        email = str(data.get("email") or "").strip().lower()
        password = str(data.get("password") or "")
        if not EMAIL_RE.match(email):
            raise ServiceError(400, "Correo no válido")
        if len(password) < MIN_PASSWORD:
            raise ServiceError(400, "La contraseña debe tener al menos {n} caracteres", params={"n": MIN_PASSWORD})
        if data.get("accept_terms") is not True:
            raise ServiceError(400, "Hay que aceptar los términos de uso y la política de privacidad")
        with Session_() as db:
            if db.scalar(select(User).where(User.email == email)) is not None:
                raise ServiceError(409, "Ya existe una cuenta con ese correo")
            user = User(email=email, password_hash=hash_password(password), terms_accepted_at=utcnow(),
                        signup_source=known_source(request))
            if not mail.enabled(s):          # sin correo no se puede confirmar: queda confirmada
                user.email_confirmed_at = utcnow()
            db.add(user)
            db.commit()
            if user.email_confirmed_at is None:
                send_confirmation(db, user)
            resp = JSONResponse({"ok": True, "confirm_email": user.email_confirmed_at is None}, status_code=201)
            set_login_cookie(resp, db, user)
            return resp

    def send_confirmation(db, user: User) -> bool:
        """Correo con el enlace para confirmar la cuenta (anula los enlaces anteriores)."""
        for t in [x for x in user.tokens if x.kind == "confirm"]:
            db.delete(t)
        tok = new_token()
        db.add(AuthToken(user_id=user.id, token_hash=token_hash(tok), kind="confirm",
                         expires_at=utcnow() + timedelta(days=s.unconfirmed_days)))
        db.commit()
        return mail.send(s, user.email, tr("Confirma tu cuenta de {brand}", brand=s.brand_name),
                         tr("Hola:\n\nPara activar tu cuenta de {brand} abre este enlace (caduca en {days} días):\n\n"
                            "{link}\n\nHasta entonces puedes entrar en la web, pero no conectar la app, subir sesiones "
                            "ni contratar un plan. Si no has creado tú la cuenta, ignora este correo: se borrará "
                            "sola.\n\nDudas: {support}",
                            brand=s.brand_name, days=s.unconfirmed_days, support=s.support_email,
                            link=f"{s.base_url}{i18n.url('/entrar')}?confirm={tok}"))

    def require_confirmed(user: User) -> None:
        if user.email_confirmed_at is None:
            raise ServiceError(403, "Confirma tu correo antes de seguir: abre el enlace que te hemos enviado "
                                    "(puedes pedir otro en «Mi cuenta»).", code="email_unconfirmed")

    @app.post("/api/v1/auth/confirm")
    async def confirm_email(request: Request):
        limit(request, "auth", 20, 600)
        data = await body_json(request)
        with Session_() as db:
            row = db.scalar(select(AuthToken).where(
                AuthToken.token_hash == token_hash(str(data.get("token") or "")), AuthToken.kind == "confirm"))
            if row is None or aware(row.expires_at) < utcnow():
                raise ServiceError(400, "El enlace ha caducado")
            user = row.user
            if user.email_confirmed_at is None:
                user.email_confirmed_at = utcnow()
            db.delete(row)
            db.commit()
            return {"ok": True}

    @app.post("/api/v1/auth/confirm/resend")
    def resend_confirmation(request: Request):
        limit(request, "confirm", 3, 600)
        with Session_() as db:
            user = auth(request, db)
            if user.email_confirmed_at is not None:
                return {"ok": True, "confirmed": True}
            if not send_confirmation(db, user):
                raise ServiceError(503, "No se pudo enviar el correo. Inténtalo más tarde o escribe a {email}.",
                                   params={"email": s.support_email})
            return {"ok": True}

    @app.post("/api/v1/auth/confirm/resend-login")
    async def resend_confirmation_login(request: Request):
        """Reenvío desde la app de escritorio (aún sin token: el token exige el correo confirmado)."""
        limit(request, "auth", 20, 600)
        limit(request, "confirm", 3, 600)
        data = await body_json(request)
        with Session_() as db:
            user = check_login(db, data)
            if user.email_confirmed_at is not None:
                return {"ok": True, "confirmed": True}
            if not send_confirmation(db, user):
                raise ServiceError(503, "No se pudo enviar el correo. Inténtalo más tarde o escribe a {email}.",
                                   params={"email": s.support_email})
            return {"ok": True}

    def check_login(db, data: dict) -> User:
        email = str(data.get("email") or "").strip().lower()
        user = db.scalar(select(User).where(User.email == email))
        if user is None or not verify_password(str(data.get("password") or ""), user.password_hash):
            raise ServiceError(401, "Correo o contraseña incorrectos")
        return user

    @app.post("/api/v1/auth/login")
    async def login(request: Request):
        limit(request, "auth", 20, 600)
        data = await body_json(request)
        with Session_() as db:
            user = check_login(db, data)
            resp = JSONResponse({"ok": True})
            set_login_cookie(resp, db, user)
            return resp

    @app.post("/api/v1/auth/token")
    async def app_token(request: Request):
        """Conexión de la app de escritorio: devuelve un token (se puede revocar desde la web)."""
        limit(request, "auth", 20, 600)
        data = await body_json(request)
        device = str(data.get("device_id") or "")[:64] or None
        with Session_() as db:
            user = check_login(db, data)
            require_confirmed(user)
            apps = [t for t in user.tokens if t.kind == "app"]
            name = str(data.get("name") or "")[:120] or None
            # Mismo PC: mismo identificador o, si no coincide (app instalada y desde el código, reinstalación,
            # versiones anteriores con identificador aleatorio), mismo nombre de equipo que envía la app.
            same = [t for t in apps if (device and t.device_id == device) or (name and t.name == name)]
            for t in same:                       # el mismo PC vuelve a entrar: no ocupa otro hueco
                db.delete(t)
            if len(apps) - len(same) >= s.max_app_devices:
                raise ServiceError(409, "Ya tienes {n} equipos conectados a esta cuenta. Desconecta uno en «Mi cuenta» "
                                        "(en la web) y vuelve a intentarlo.", params={"n": s.max_app_devices},
                                   max_devices=s.max_app_devices)
            tok = new_token()
            db.add(AuthToken(user_id=user.id, token_hash=token_hash(tok), kind="app", device_id=device,
                             name=name or tr("App de escritorio")))
            db.commit()
            return {"token": tok, "account": service.account_info(s, db, user)}

    @app.post("/api/v1/auth/logout")
    def logout(request: Request):
        with Session_() as db:
            h = request.headers.get("authorization", "")
            tok = h[7:].strip() if h.lower().startswith("bearer ") else request.cookies.get(COOKIE)
            if tok:
                row = db.scalar(select(AuthToken).where(AuthToken.token_hash == token_hash(tok)))
                if row is not None:
                    db.delete(row)
                    db.commit()
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE, path="/")
        return resp

    @app.post("/api/v1/auth/password")
    async def change_password(request: Request):
        data = await body_json(request)
        with Session_() as db:
            user = auth(request, db)
            if not verify_password(str(data.get("old") or ""), user.password_hash):
                raise ServiceError(401, "La contraseña actual no es correcta")
            new = str(data.get("new") or "")
            if len(new) < MIN_PASSWORD:
                raise ServiceError(400, "La contraseña debe tener al menos {n} caracteres", params={"n": MIN_PASSWORD})
            user.password_hash = hash_password(new)
            db.commit()
            return {"ok": True}

    @app.post("/api/v1/auth/forgot")
    async def forgot(request: Request):
        limit(request, "auth", 10, 600)
        data = await body_json(request)
        if not mail.enabled(s):
            raise ServiceError(503, "La recuperación por correo no está disponible: escribe a {email} para "
                                    "restablecer la contraseña", params={"email": s.support_email})
        email = str(data.get("email") or "").strip().lower()
        with Session_() as db:
            user = db.scalar(select(User).where(User.email == email))
            if user is not None:
                tok = new_token()
                db.add(AuthToken(user_id=user.id, token_hash=token_hash(tok), kind="reset",
                                 expires_at=utcnow() + timedelta(hours=1)))
                db.commit()
                mail.send(s, email, tr("Restablecer la contraseña"),
                          tr("Para elegir una contraseña nueva abre este enlace (caduca en 1 hora):\n\n{link}\n\n"
                            "Si no lo has pedido tú, ignora este correo.\n\nDudas: {support}",
                            support=s.support_email, link=f"{s.base_url}{i18n.url('/entrar')}?reset={tok}"))
        return {"ok": True}     # misma respuesta exista o no la cuenta

    @app.post("/api/v1/auth/reset")
    async def reset(request: Request):
        limit(request, "auth", 20, 600)
        data = await body_json(request)
        new = str(data.get("password") or "")
        if len(new) < MIN_PASSWORD:
            raise ServiceError(400, "La contraseña debe tener al menos {n} caracteres", params={"n": MIN_PASSWORD})
        with Session_() as db:
            row = db.scalar(select(AuthToken).where(
                AuthToken.token_hash == token_hash(str(data.get("token") or "")), AuthToken.kind == "reset"))
            if row is None or aware(row.expires_at) < utcnow():
                raise ServiceError(400, "El enlace ha caducado")
            user = row.user
            user.password_hash = hash_password(new)
            if user.email_confirmed_at is None:      # el enlace llegó a su correo: queda confirmado
                user.email_confirmed_at = utcnow()
            for t in list(user.tokens):          # cierra todas las sesiones abiertas
                db.delete(t)
            db.commit()
            return {"ok": True}

    @app.get("/api/v1/session")
    def session_state(request: Request):
        """¿Hay sesión iniciada? Siempre 200 (la web lo usa sin ensuciar la consola con 401)."""
        with Session_() as db:
            user = auth(request, db, required=False)
            return {"logged_in": user is not None,
                    "email_confirmed": bool(user and user.email_confirmed_at is not None)}

    @app.get("/api/v1/me")
    def me(request: Request):
        with Session_() as db:
            user = auth(request, db)
            return service.account_info(s, db, user)

    @app.get("/api/v1/tokens")
    def tokens(request: Request):
        with Session_() as db:
            user = auth(request, db)
            return {"max_devices": s.max_app_devices, "tokens": [{"id": t.id, "name": t.name, "created_at": aware(t.created_at).isoformat(),
                                "last_used_at": aware(t.last_used_at).isoformat() if t.last_used_at else None}
                               for t in user.tokens if t.kind == "app"]}

    @app.delete("/api/v1/tokens/{tok_id}")
    def revoke_token(request: Request, tok_id: str):
        with Session_() as db:
            user = auth(request, db)
            row = db.get(AuthToken, tok_id)
            if row is None or row.user_id != user.id or row.kind != "app":
                raise ServiceError(404, "No existe")
            db.delete(row)
            db.commit()
            return {"ok": True}

    @app.get("/api/v1/account/export")
    def export(request: Request):
        """Copia de los datos de la cuenta (RGPD). El audio se descarga sesión a sesión."""
        with Session_() as db:
            user = auth(request, db)
            out = {"account": service.account_info(s, db, user),
                   "created_at": aware(user.created_at).isoformat(),
                   "sessions": [json.loads(cs.data or "{}") | {"cloud_id": cs.id}
                                for cs in user.sessions if cs.status == "ready"]}
            return JSONResponse(out, headers={"Content-Disposition": 'attachment; filename="mi-cuenta.json"'})

    @app.post("/api/v1/account/delete")
    async def delete_account(request: Request):
        data = await body_json(request)
        with Session_() as db:
            user = auth(request, db)
            if not verify_password(str(data.get("password") or ""), user.password_hash):
                raise ServiceError(401, "La contraseña no es correcta")
            active = [x for x in user.subscriptions
                      if x.status in paddle.ACTIVE_STATUSES and x.scheduled_change != "cancel"]
            if active:
                raise ServiceError(409, "Cancela antes la suscripción (Gestionar suscripción) y vuelve a intentarlo")
            store.delete_prefix(f"u/{user.id}/")
            db.delete(user)
            db.commit()
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE, path="/")
        return resp

    # ------------------------------------------------------------ API: sesiones
    @app.get("/api/v1/sessions")
    def sessions(request: Request):
        with Session_() as db:
            user = auth(request, db)
            return {"sessions": service.list_sessions(db, user)}

    @app.post("/api/v1/sessions")
    async def begin_upload(request: Request):
        data = await body_json(request)
        with Session_() as db:
            user = auth(request, db)
            require_confirmed(user)
            return service.begin_upload(s, db, store, user, data)

    @app.post("/api/v1/sessions/{cs_id}/complete")
    def complete_upload(request: Request, cs_id: str):
        with Session_() as db:
            user = auth(request, db)
            out = service.complete_upload(s, db, store, user, cs_id)
            out["review_url"] = f"{s.base_url}/r/?s={cs_id}"
            return out

    @app.delete("/api/v1/sessions/{cs_id}")
    def delete_session(request: Request, cs_id: str):
        with Session_() as db:
            user = auth(request, db)
            cs = db.get(CloudSession, cs_id)
            if cs is None or cs.user_id != user.id:
                raise ServiceError(404, "No existe")
            service.delete_session(s, db, store, user, cs)
            return {"ok": True}

    @app.get("/api/v1/sessions/{cs_id}/download/{kind}")
    def download(request: Request, cs_id: str, kind: str):
        """Descarga de los archivos propios (solo el dueño de la sesión)."""
        with Session_() as db:
            user = auth(request, db)
            cs = own_session(db, user, cs_id)
            if kind == "session":
                data = json.loads(cs.data or "{}")
                return JSONResponse(data, headers={
                    "Content-Disposition": f'attachment; filename="{cs.stem}.json"'})
            f = (cs.files or {}).get(kind)
            if f is None:
                raise ServiceError(404, "No existe")
            ext = f["key"].rsplit(".", 1)[-1]
            return RedirectResponse(store.download_url(f["key"], 600, f["content_type"],
                                                       f"{cs.stem}.{ext}"), status_code=302)

    # ------------------------------------------------------------ API: enlaces
    @app.get("/api/v1/sessions/{cs_id}/shares")
    def shares(request: Request, cs_id: str):
        with Session_() as db:
            user = auth(request, db)
            cs = own_session(db, user, cs_id)
            return {"shares": [service.share_public(s, x) for x in cs.shares],
                    "limits": {"max_days": s.share_max_days, "default_days": s.share_default_days,
                               "max_guests": s.share_max_guests,
                               "default_views": s.share_default_views, "max_views": s.share_max_views,
                               "max_links": s.share_max_links_per_session}}

    @app.post("/api/v1/sessions/{cs_id}/shares")
    async def create_share(request: Request, cs_id: str):
        data = await body_json(request)
        with Session_() as db:
            user = auth(request, db)
            cs = own_session(db, user, cs_id)
            require_confirmed(user)
            link, password = service.create_share(s, db, cs, data.get("days"), data.get("guests"),
                                                  data.get("note"), data.get("max_views"),
                                                  declaration=data.get("declaration") is True,
                                                  mail_ok=mail.enabled(s))
            return JSONResponse(dict(service.share_public(s, link), password=password), status_code=201)

    @app.delete("/api/v1/shares/{share_id}")
    def revoke_share(request: Request, share_id: str):
        with Session_() as db:
            user = auth(request, db)
            link = db.get(ShareLink, share_id)
            if link is None or link.session.user_id != user.id:
                raise ServiceError(404, "No existe")
            link.revoked_at = utcnow()
            db.commit()
            return {"ok": True}

    # ------------------------------------------------------------ API: pagos
    @app.get("/api/v1/billing/config")
    def billing_config(request: Request):
        """Pagos activos: en producción, para todos; en sandbox, solo para administradores (pruebas)."""
        p = plans(s)
        configured = bool(s.paddle_client_token and (s.paddle_price_normal or s.paddle_price_pro))
        live = s.paddle_env == "production"
        admin = False
        if configured and not live:
            with Session_() as db:
                user = auth(request, db, required=False)
                admin = bool(user and user.is_admin)
        return {"enabled": configured and (live or admin), "test": configured and not live and admin,
                "env": s.paddle_env, "client_token": s.paddle_client_token,
                "prices": {k: p[k].paddle_price_id for k in ORDER if k != FREE}}

    def active_sub(user: User):
        return next((x for x in user.subscriptions if x.status in paddle.ACTIVE_STATUSES), None)

    @app.post("/api/v1/billing/portal")
    def billing_portal(request: Request):
        with Session_() as db:
            user = auth(request, db)
            if not (s.paddle_api_key and user.paddle_customer_id):
                raise ServiceError(404, "No hay ninguna suscripción que gestionar")
            subs = [x.id for x in user.subscriptions if x.status in paddle.ACTIVE_STATUSES]
            try:
                url = paddle.portal_url(s.paddle_env, s.paddle_api_key, user.paddle_customer_id, subs)
            except Exception:  # noqa: BLE001
                log.exception("Portal de Paddle")
                raise ServiceError(502, "No se pudo abrir el portal de pagos. Inténtalo más tarde.")
            if not url:
                raise ServiceError(502, "No se pudo abrir el portal de pagos")
            return {"url": url}

    @app.post("/api/v1/billing/change")
    async def billing_change(request: Request):
        """Cambiar entre Normal y Pro con la suscripción ya activa (prorrateado por Paddle)."""
        data = await body_json(request)
        target = data.get("plan")
        with Session_() as db:
            user = auth(request, db)
            require_confirmed(user)
            sub = active_sub(user)
            price = plans(s).get(target).paddle_price_id if target in (p for p in ORDER if p != FREE) else None
            if sub is None or not price or not s.paddle_api_key:
                raise ServiceError(400, "No se puede cambiar de plan así")
            if target == sub.plan and not sub.scheduled_change and service.effective_plan(s, user) == target:
                return {"ok": True}
            new_limit = plans(s)[target].max_sessions
            if service.session_count(db, user) > new_limit:
                raise ServiceError(409, "Tienes más de {n} sesiones: borra algunas antes de bajar de plan",
                                   params={"n": new_limit})
            try:
                res = paddle.change_plan(s.paddle_env, s.paddle_api_key, sub.id, price)
            except paddle.PaddleError as e:
                if getattr(e, "status", None) == 404 or "not found" in str(e).lower():
                    # suscripción de otro entorno (sandbox ↔ producción) o borrada: se olvida
                    log.warning("Suscripción %s no existe en Paddle (%s): se marca como inexistente",
                                sub.id, s.paddle_env)
                    sub.status = "missing"
                    db.commit()
                    raise ServiceError(409, "Tu suscripción anterior ya no existe en Paddle. Recarga la página y pulsa «Contratar».") from e
                if "declined" in str(e).lower() or "declined" in (e.code or ""):
                    log.warning("Cambio de plan: pago rechazado (%s)", sub.id)
                    raise ServiceError(402, "Tu banco ha rechazado el cobro de la diferencia. Revisa el método de pago en «Gestionar suscripción» y vuelve a intentarlo.") from e
                log.exception("Cambio de plan en Paddle")
                raise ServiceError(502, "No se pudo cambiar el plan. Inténtalo más tarde.") from e
            except Exception as e:  # noqa: BLE001
                log.exception("Cambio de plan en Paddle")
                raise ServiceError(502, "No se pudo cambiar el plan. Inténtalo más tarde.") from e
            data = res.get("data") if isinstance(res, dict) else None
            if data and data.get("id"):
                # se aplica ya con la respuesta de Paddle, sin esperar al aviso (webhook)
                service._apply_subscription(s, db, data, utcnow())
                db.commit()
            return {"ok": True, "plan": service.effective_plan(s, user)}

    @app.post("/api/paddle/webhook")
    async def paddle_webhook(request: Request):
        raw = await request.body()
        if not paddle.verify_signature(s.paddle_webhook_secret or "", request.headers.get("paddle-signature"), raw):
            return err(401, "firma no válida")
        try:
            event = json.loads(raw.decode())
        except ValueError:
            return err(400, "JSON no válido")
        with Session_() as db:
            result = service.handle_paddle_event(s, db, event)
        log.info("Paddle %s: %s", event.get("event_type"), result)
        return {"ok": True}

    # ------------------------------------------------------------ revisión (dueño)
    def serve_asset(cs: CloudSession, kind: str):
        f = (cs.files or {}).get(kind)
        if f is None:
            raise ServiceError(404, "No existe")
        if kind == "audio":
            return RedirectResponse(store.download_url(f["key"], s.audio_url_ttl_s, f["content_type"]),
                                    status_code=302)
        return Response(store.read(f["key"]), media_type=f["content_type"])

    @app.get("/r")
    def review_redirect():
        return RedirectResponse(i18n.prefix() + "/r/", status_code=301)

    @app.get("/r/", response_class=HTMLResponse)
    def review_mine(request: Request):
        with Session_() as db:
            if auth(request, db, required=False) is None:
                return RedirectResponse(i18n.url("/entrar"), status_code=303)
        return review_page(request, f'<a href="{i18n.url("/cuenta")}" style="color:#22E5FF">{tr("← Mi cuenta")}</a>')

    @app.get("/r/api/sessions")
    def review_list(request: Request):
        with Session_() as db:
            user = auth(request, db)
            rows = db.scalars(select(CloudSession).where(CloudSession.user_id == user.id,
                                                         CloudSession.status == "ready")
                              .order_by(CloudSession.started_at.desc(), CloudSession.created_at.desc())).all()
            return JSONResponse([service.review_list_item(cs) for cs in rows])

    @app.get("/r/api/session/{cs_id}")
    def review_session(request: Request, cs_id: str):
        with Session_() as db:
            return JSONResponse(service.session_json_for_review(own_session(db, auth(request, db), cs_id)))

    @app.get("/r/{kind}/{cs_id}")
    def review_asset(request: Request, kind: str, cs_id: str):
        if kind not in ("audio", "peaks", "mixer"):
            raise ServiceError(404, "No existe")
        with Session_() as db:
            return serve_asset(own_session(db, auth(request, db), cs_id), kind)

    # ------------------------------------------------------------ demo pública (/demo)
    @app.get("/api/v1/demo")
    def demo_info():
        with Session_() as db:
            cs = service.demo_session(db)
            return {"available": cs is not None, "url": i18n.url("/demo/") if cs is not None else None}

    @app.post("/api/v1/sessions/{cs_id}/demo")
    def set_demo(request: Request, cs_id: str):
        """Un administrador elige una de sus sesiones como demo pública."""
        with Session_() as db:
            user = auth(request, db)
            if not user.is_admin:
                raise ServiceError(403, "Solo un administrador puede elegir la demo pública")
            cs = own_session(db, user, cs_id)
            if cs.blocked_at is not None:
                raise ServiceError(409, "Esta sesión está en revisión por una solicitud de retirada: no se puede compartir")
            service.set_demo_session(db, cs.id)
            return {"ok": True, "url": f"{s.base_url}{i18n.prefix()}/demo/"}

    @app.delete("/api/v1/demo")
    def unset_demo(request: Request):
        with Session_() as db:
            user = auth(request, db)
            if not user.is_admin:
                raise ServiceError(403, "Solo un administrador puede quitar la demo pública")
            service.set_demo_session(db, None)
            return {"ok": True}

    def the_demo(request: Request, db) -> CloudSession:
        limit(request, "demo", 300, 60)
        cs = service.demo_session(db)
        if cs is None:
            raise ServiceError(404, "Todavía no hay sesión de demostración")
        return cs

    @app.get("/demo")
    def demo_redirect():
        return RedirectResponse(i18n.prefix() + "/demo/", status_code=301)

    @app.get("/demo/", response_class=HTMLResponse)
    def demo_page(request: Request):
        with Session_() as db:
            if service.demo_session(db) is None:
                return RedirectResponse(i18n.url("/"), status_code=303)
        brand = escape(s.brand_name)
        return review_page(
            request,
            f'<a href="{i18n.url("/")}" style="color:#22E5FF;font-weight:600">← {brand}</a>'
            '<span style="color:#A9A6BD">' + tr('Sesión de ejemplo grabada con la app, con música sin copyright. '
                                                'Pulsa ▶ Play y mira cómo se mueven los knobs y faders.')
            + f'</span><a href="{i18n.url("/entrar?registro=1")}" style="color:#22E5FF">{tr("Crear cuenta gratis")}</a>')
            # sin indexar (decisión del usuario: nada abierto en los buscadores)

    @app.get("/demo/api/sessions")
    def demo_list(request: Request):
        with Session_() as db:
            return JSONResponse([service.review_list_item(the_demo(request, db))])

    @app.get("/demo/api/session/{cs_id}")
    def demo_session_json(request: Request, cs_id: str):
        with Session_() as db:
            cs = the_demo(request, db)
            if cs_id != cs.id:
                raise ServiceError(404, "No existe")
            return JSONResponse(service.session_json_for_review(cs))

    @app.get("/demo/{kind}/{cs_id}")
    def demo_asset(request: Request, kind: str, cs_id: str):
        if kind not in ("audio", "peaks", "mixer"):
            raise ServiceError(404, "No existe")
        with Session_() as db:
            cs = the_demo(request, db)
            if cs_id != cs.id:
                raise ServiceError(404, "No existe")
            return serve_asset(cs, kind)

    # ------------------------------------------------------------ enlaces compartidos
    def view_cookie(link: ShareLink) -> str:
        return f"rkbx_view_{link.id}"

    def guest_cookie(link: ShareLink) -> str:
        return f"rkbx_guest_{link.id}"

    def guest_email(request: Request, link: ShareLink) -> str | None:
        """Correo del invitado que ya verificó su código en este enlace (cookie firmada)."""
        v = request.cookies.get(guest_cookie(link), "")
        parts = v.split(".")
        if len(parts) != 3 or not parts[1].isdigit() or int(parts[1]) < time.time():
            return None
        try:
            email = base64.urlsafe_b64decode(parts[0] + "==").decode()
        except (ValueError, UnicodeDecodeError):
            return None
        if not check_sign(s.secret_key, parts[2], "guest", link.id, email, parts[1]):
            return None
        return email if email in (link.guests or []) else None

    def shared(request: Request, db, token: str, need_view: bool, guest: bool = True) -> ShareLink:
        limit(request, "share", 240, 60)
        link = db.scalar(select(ShareLink).where(ShareLink.token == token))
        if link is None or link.session.status != "ready":
            raise ServiceError(404, "Este enlace no existe")
        if guest and guest_email(request, link) is None:
            raise ServiceError(403, "Entra con la contraseña y el código que te llega al correo")
        state = service.share_state(link, s=s)
        if need_view:
            # Audio, forma de onda y mezclador: solo con la visita contada (cookie firmada)
            v = request.cookies.get(view_cookie(link), "")
            exp, _, sig = v.partition(".")
            ok = state in ("ok", "used_up") and exp.isdigit() and int(exp) > time.time() and \
                check_sign(s.secret_key, sig, "view", link.id, exp)
            if not ok:
                raise ServiceError(410, "Este enlace ya no está disponible")
        elif state != "ok":
            raise ServiceError(410, "Este enlace ya no está disponible")
        return link

    @app.get("/s/{token}")
    def share_redirect(token: str):
        return RedirectResponse(f"{i18n.prefix()}/s/{token}/", status_code=301)

    @app.get("/s/{token}/", response_class=HTMLResponse)
    def share_page(request: Request, token: str):
        with Session_() as db:
            try:
                link = shared(request, db, token, need_view=False, guest=False)
            except ServiceError as exc:
                if exc.status in (404, 410):
                    return page("gone.html", request, status=exc.status)
                raise
            if guest_email(request, link) is None:     # contraseña + código del correo
                return page("share_gate.html", request)
        return review_page(request, '<span style="color:#A9A6BD">' + tr(
            "Sesión compartida contigo de forma privada · solo para escuchar · no reenvíes este enlace") + "</span>")

    @app.post("/s/{token}/api/code")
    async def share_code(request: Request, token: str):
        """Paso 1 del invitado: contraseña del enlace + su correo → le llega un código."""
        limit(request, "sharecode", 10, 600)
        data = await body_json(request)
        with Session_() as db:
            link = shared(request, db, token, need_view=False, guest=False)
            if not limiter.allow("sharepw", link.id, 30, 3600):
                raise ServiceError(429, "Demasiados intentos. Espera un poco.")
            if not verify_password(str(data.get("password") or "").strip().lower(), link.password_hash or ""):
                raise ServiceError(401, "La contraseña del enlace no es correcta")
            email = str(data.get("email") or "").strip().lower()
            if email not in (link.guests or []):
                raise ServiceError(403, "Ese correo no está invitado a este enlace. Pide a quien lo compartió que te añada.")
            for c in [x for x in link.codes if x.email == email]:
                db.delete(c)
            code = f"{secrets.randbelow(10 ** 6):06d}"
            db.add(ShareCode(link_id=link.id, email=email, code_hash=token_hash(link.id + code),
                             expires_at=utcnow() + timedelta(minutes=s.share_code_minutes)))
            db.commit()
            if not mail.send(s, email, tr("Tu código para escuchar una sesión de {brand}", brand=s.brand_name),
                             tr("Tu código es: {code}\n\nCaduca en {m} minutos. Si no lo has pedido tú, ignora "
                                "este correo.\n\nDudas: {support}", code=code, m=s.share_code_minutes,
                                support=s.support_email)):
                raise ServiceError(503, "No se pudo enviar el correo. Inténtalo más tarde o escribe a {email}.",
                                   params={"email": s.support_email})
            return {"ok": True}

    @app.post("/s/{token}/api/verify")
    async def share_verify(request: Request, token: str):
        """Paso 2: el código del correo → cookie de invitado para este enlace."""
        limit(request, "sharecode", 20, 600)
        data = await body_json(request)
        with Session_() as db:
            link = shared(request, db, token, need_view=False, guest=False)
            email = str(data.get("email") or "").strip().lower()
            row = next((x for x in link.codes if x.email == email), None)
            if row is None or aware(row.expires_at) < utcnow():
                raise ServiceError(400, "El código ha caducado. Pide otro.")
            row.attempts += 1
            if row.attempts > 5:
                db.delete(row)
                db.commit()
                raise ServiceError(400, "Demasiados intentos. Pide otro código.")
            got = token_hash(link.id + str(data.get("code") or "").strip())
            if not hmac.compare_digest(got, row.code_hash):
                db.commit()
                raise ServiceError(400, "El código no es correcto")
            db.delete(row)
            db.commit()
            exp = int(min(aware(link.expires_at).timestamp(), time.time() + s.share_access_hours * 3600))
            e64 = base64.urlsafe_b64encode(email.encode()).decode().rstrip("=")
            resp = JSONResponse({"ok": True})
            resp.set_cookie(guest_cookie(link), f"{e64}.{exp}.{sign(s.secret_key, 'guest', link.id, email, str(exp))}",
                            max_age=max(60, exp - int(time.time())), httponly=True, secure=s.secure_cookies,
                            samesite="lax", path="/")
            return resp

    @app.get("/s/{token}/api/sessions")
    def share_list(request: Request, token: str):
        with Session_() as db:
            link = shared(request, db, token, need_view=False)
            return JSONResponse([service.review_list_item(link.session)])

    @app.get("/s/{token}/api/session/{cs_id}")
    def share_session(request: Request, token: str, cs_id: str):
        with Session_() as db:
            link = shared(request, db, token, need_view=False)
            if cs_id != link.session_id:
                raise ServiceError(404, "No existe")
            link.views += 1                  # una visita = cargar la sesión
            db.commit()
            resp = JSONResponse(service.session_json_for_review(link.session))
            exp = str(int(time.time()) + s.audio_url_ttl_s)
            resp.set_cookie(view_cookie(link), f"{exp}.{sign(s.secret_key, 'view', link.id, exp)}",
                            max_age=s.audio_url_ttl_s, httponly=True, secure=s.secure_cookies,
                            samesite="lax", path=f"{i18n.prefix()}/s/{token}/")
            return resp

    @app.get("/s/{token}/{kind}/{cs_id}")
    def share_asset(request: Request, token: str, kind: str, cs_id: str):
        if kind not in ("audio", "peaks", "mixer"):
            raise ServiceError(404, "No existe")
        with Session_() as db:
            link = shared(request, db, token, need_view=True)
            if cs_id != link.session_id:
                raise ServiceError(404, "No existe")
            return serve_asset(link.session, kind)

    # ------------------------------------------------------------ almacenamiento local
    if isinstance(store, LocalStorage):
        @app.put("/storage/{key:path}")
        async def storage_put(request: Request, key: str):
            key = unquote(key)
            q = request.query_params
            if not valid_key(key) or not store.check("PUT", key, q.get("exp", ""), q.get("x", ""), q.get("sig", "")):
                return err(403, "URL no válida o caducada")
            size_s, _, ctype = q.get("x", "").partition(":")
            if request.headers.get("content-type", "").split(";")[0] != ctype:
                return err(400, "Content-Type distinto del firmado")
            expected = int(size_s)
            path = store.path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".part")
            got = 0
            with tmp.open("wb") as f:
                async for chunk in request.stream():
                    got += len(chunk)
                    if got > expected:
                        break
                    f.write(chunk)
            if got != expected:
                tmp.unlink(missing_ok=True)
                return err(400, tr("Tamaño distinto del declarado ({got} ≠ {expected})", got=got, expected=expected))
            tmp.replace(path)
            return Response(status_code=200)

        @app.get("/storage/{key:path}")
        def storage_get(request: Request, key: str):
            key = unquote(key)
            q = request.query_params
            if not valid_key(key) or not store.check("GET", key, q.get("exp", ""), q.get("x", ""), q.get("sig", "")):
                return err(403, "URL no válida o caducada")
            ctype, _, filename = q.get("x", "").partition(":")
            path = store.path(key)
            if not path.is_file():
                return err(404, "No existe")
            return ranged_file(request, path, ctype or "application/octet-stream", filename or None)

    app.add_middleware(i18n.LangMiddleware)     # el más externo: fija el idioma de toda la petición
    return app


def ranged_file(request: Request, path: Path, ctype: str, filename: str | None) -> Response:
    """Archivo con peticiones por rangos (el reproductor salta a cualquier punto)."""
    size = path.stat().st_size
    start, end, status = 0, size - 1, 200
    rng = request.headers.get("range")
    if rng:
        m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
        if not m or (not m.group(1) and not m.group(2)):
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        if m.group(1):
            start = int(m.group(1))
            end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
        else:
            start = max(0, size - int(m.group(2)))
        if start > end:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        status = 206
    length = end - start + 1
    headers = {"Accept-Ranges": "bytes", "Content-Length": str(length)}
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    if filename:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'

    def gen():
        with path.open("rb") as f:
            f.seek(start)
            left = length
            while left > 0:
                chunk = f.read(min(CHUNK, left))
                if not chunk:
                    break
                left -= len(chunk)
                yield chunk
    return StreamingResponse(gen(), status_code=status, media_type=ctype, headers=headers)
