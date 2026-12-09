"""Lógica del servicio: planes de cada usuario, cuotas, subidas, enlaces y limpieza."""

from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import paddle
from .db import (AuthToken, CloudSession, ShareCode, ShareLink, SiteSetting, Subscription, User, WebhookEvent, aware,
                 utcnow)
from .flac import HEADER_BYTES, parse_header
from .plans import FREE, ORDER, plan_for_price, plans
from .security import hash_password, new_token
from .i18n import t
from .settings import Settings
from .storage import Storage

log = logging.getLogger(__name__)

AUDIO_MARGIN_S = 5            # el audio puede pasarse unos segundos del límite (bloques, relleno)
SPAN_MARGIN_S = 120           # sin audio: margen sobre la duración de la sesión
FILE_KINDS = {
    "audio": "audio/flac",
    "peaks": "application/octet-stream",
    "mixer": "application/json",
}


class ServiceError(Exception):
    """Error para el usuario. ``message`` en español con ``{parámetros}`` (en ``params``): se
    traduce al idioma de la petición al responder (:mod:`.i18n`)."""

    def __init__(self, status: int, message: str, *, params: dict | None = None, **extra):
        self.template, self.params = message, dict(params or {})
        text = message.format(**self.params) if self.params else message
        super().__init__(text)
        self.status, self.message, self.extra = status, text, extra

    def localized(self) -> str:
        from .i18n import t
        return t(self.template, **self.params)


# ---------------------------------------------------------------- planes
def effective_plan(s: Settings, user: User) -> str:
    if user.plan_override in ORDER:
        return user.plan_override
    best = FREE
    if user.promo_plan in ORDER and user.promo_until is not None and \
            aware(user.promo_until) > datetime.now(timezone.utc):
        best = user.promo_plan                     # código «Fundador»
    for sub in user.subscriptions:
        if sub.status in paddle.ACTIVE_STATUSES and sub.plan in ORDER:
            if ORDER.index(sub.plan) > ORDER.index(best):
                best = sub.plan
    return best


def session_count(db: Session, user: User, now: datetime | None = None,
                  include_uploading: bool = True) -> int:
    q = select(func.count()).select_from(CloudSession).where(CloudSession.user_id == user.id)
    if not include_uploading:
        q = q.where(CloudSession.status == "ready")
    return int(db.scalar(q) or 0)


def refresh_limit_state(s: Settings, db: Session, user: User, now: datetime | None = None) -> None:
    """Marca desde cuándo el usuario tiene más sesiones de las que permite su plan."""
    now = now or utcnow()
    limit = plans(s)[effective_plan(s, user)].max_sessions
    over = session_count(db, user, include_uploading=False) > limit
    if over and user.over_limit_since is None:
        user.over_limit_since = now
    elif not over:
        user.over_limit_since = None


def account_info(s: Settings, db: Session, user: User) -> dict:
    plan_key = effective_plan(s, user)
    plan = plans(s)[plan_key]
    used = session_count(db, user)
    since = aware(user.over_limit_since)
    sub = next((x for x in user.subscriptions if x.status in paddle.ACTIVE_STATUSES), None)
    return {
        "user_id": user.id,
        "email": user.email,
        "plan": plan_key,
        "plan_label": t(plan.label),
        "max_sessions": plan.max_sessions,
        "used_sessions": used,
        "max_session_s": plan.max_session_s,
        "can_share": plan.can_share,
        "can_upload": used < plan.max_sessions,
        "over_limit": since is not None,
        "delete_after": (since + timedelta(days=s.grace_days)).isoformat() if since else None,
        "subscription": None if sub is None else {
            "status": sub.status, "plan": sub.plan,
            "current_period_end": aware(sub.current_period_end).isoformat() if sub.current_period_end else None,
            "scheduled_change": sub.scheduled_change},
        "is_admin": user.is_admin,
        "is_calibrator": bool(user.is_calibrator),
        "profile": user.profile,
        "promo": None if user.promo_until is None or aware(user.promo_until) <= utcnow() else {
            "plan": user.promo_plan, "until": aware(user.promo_until).isoformat()},
        "can_calibrate": bool(user.is_admin or user.is_calibrator),
        "email_confirmed": user.email_confirmed_at is not None,
        "support_email": s.support_email,
    }


LEVELS = ("beginner", "amateur", "pro")


def set_profile(db: Session, user: User, data: dict) -> dict:
    """Perfil del DJ (decks que usa, controladora y nivel), para conocer a los usuarios."""
    try:
        decks = int(data.get("decks"))
    except (TypeError, ValueError):
        decks = 0
    level = str(data.get("level") or "")
    if decks not in (2, 3, 4) or level not in LEVELS:
        raise ServiceError(400, "Perfil no válido")
    user.profile = {"decks": decks, "controller": str(data.get("controller") or "")[:80].strip(),
                    "detected": str(data.get("detected") or "")[:120].strip(), "level": level,
                    "at": utcnow().isoformat()}
    db.commit()
    return user.profile


def plans_public(s: Settings) -> list[dict]:
    return [{"key": p.key, "label": t(p.label), "max_sessions": p.max_sessions,
             "max_session_s": p.max_session_s, "share_links": p.can_share, "price_eur": p.price_eur, "available": p.key == FREE or bool(p.paddle_price_id and s.paddle_env == "production")}
            for p in plans(s).values()]


# ---------------------------------------------------------------- sesiones

def _hours(seconds: int) -> str:
    h = seconds / 3600
    return f"{h:g}" if h >= 1 else f"{h:.2f}".rstrip("0").rstrip(".")


def _too_long(s: Settings, plan) -> ServiceError:
    """Sesión más larga de lo que admite el plan (gratis 1 h; de pago 3 h)."""
    if plan.max_session_s < s.max_session_s:
        return ServiceError(422, "Tu plan permite sesiones de hasta {h} h. Mejora el plan para subir "
                                 "sesiones de hasta {max} h.",
                            params={"h": _hours(plan.max_session_s), "max": _hours(s.max_session_s)},
                            limit_s=plan.max_session_s, plan=plan.key)
    return ServiceError(422, "La sesión dura más de {h} h", params={"h": _hours(plan.max_session_s)},
                        limit_s=plan.max_session_s, plan=plan.key)

# ---------------------------------------------------------------- demo pública
DEMO_KEY = "demo_session"


def demo_session(db: Session) -> CloudSession | None:
    """Sesión que se enseña en /demo (la elige un administrador en «Mi cuenta»)."""
    row = db.get(SiteSetting, DEMO_KEY)
    cs = db.get(CloudSession, row.value) if row is not None and row.value else None
    return cs if cs is not None and cs.status == "ready" and cs.blocked_at is None else None


def set_demo_session(db: Session, cs_id: str | None) -> None:
    row = db.get(SiteSetting, DEMO_KEY)
    if row is None:
        row = SiteSetting(key=DEMO_KEY)
        db.add(row)
    row.value = cs_id
    db.commit()


def _demo_id(db: Session) -> str | None:
    row = db.get(SiteSetting, DEMO_KEY)
    return row.value if row is not None else None


def _session_summary(cs: CloudSession) -> dict:
    return {"id": cs.id, "stem": cs.stem, "status": cs.status, "started_at": cs.started_at,
            "ended_at": cs.ended_at, "source": cs.source, "duration_s": cs.duration_s,
            "tracks": cs.tracks, "transitions": cs.transitions,
            "has_audio": "audio" in (cs.files or {}), "total_bytes": cs.total_bytes,
            "created_at": aware(cs.created_at).isoformat(), "blocked": cs.blocked_at is not None}


def list_sessions(db: Session, user: User) -> list[dict]:
    rows = db.scalars(select(CloudSession).where(CloudSession.user_id == user.id,
                                                 CloudSession.status == "ready")
                      .order_by(CloudSession.started_at.desc(), CloudSession.created_at.desc())).all()
    demo = _demo_id(db)
    return [_session_summary(r) | {"is_demo": r.id == demo} for r in rows]


def _span_s(data: dict) -> float | None:
    try:
        a = datetime.fromisoformat(data["started_at"])
        b = datetime.fromisoformat(data["ended_at"])
        return (b - a).total_seconds()
    except (KeyError, TypeError, ValueError):
        return None


def _key(user: User, cs_id: str, kind: str) -> str:
    ext = {"audio": "flac", "peaks": "peaks", "mixer": "json"}[kind]
    return f"u/{user.id}/{cs_id}/{kind}.{ext}"


def begin_upload(s: Settings, db: Session, storage: Storage, user: User, payload: dict) -> dict:
    """Paso 1: comprueba cuota y límites y devuelve adónde subir cada archivo."""
    stem = str(payload.get("stem") or "")[:120]
    data = payload.get("session")
    files = payload.get("files") or {}
    if not stem or not isinstance(data, dict):
        raise ServiceError(400, "Faltan los datos de la sesión")
    if len(json.dumps(data)) > s.max_session_json_bytes:
        raise ServiceError(413, "Los datos de la sesión son demasiado grandes")
    if not isinstance(files, dict) or set(files) - set(FILE_KINDS):
        raise ServiceError(400, "Tipo de archivo no admitido")

    # Límite de duración del plan (gratis 1 h, de pago 3 h)
    plan = plans(s)[effective_plan(s, user)]
    audio = data.get("audio") or {}
    if "audio" in files:
        if (files["audio"].get("format") or "flac").lower() != "flac":
            raise ServiceError(415, "El audio debe subirse en FLAC (sin pérdida)")
        dur = float(audio.get("duration_s") or 0)
        if dur > plan.max_session_s + AUDIO_MARGIN_S:
            raise _too_long(s, plan)
    else:
        span = _span_s(data)
        if span is not None and span > plan.max_session_s + SPAN_MARGIN_S:
            raise _too_long(s, plan)
    limits = {"audio": s.max_audio_bytes, "peaks": s.max_peaks_bytes, "mixer": s.max_mixer_bytes}
    for kind, f in files.items():
        size = int(f.get("size") or 0)
        if size <= 0 or size > limits[kind]:
            raise ServiceError(413, "Tamaño no admitido para {kind}", params={"kind": kind})

    existing = db.scalar(select(CloudSession).where(CloudSession.user_id == user.id,
                                                    CloudSession.stem == stem))
    if existing is not None and existing.status == "ready":
        raise ServiceError(409, "Esta sesión ya está en la nube", session_id=existing.id)
    if existing is not None:              # subida a medias: se empieza de nuevo
        try:
            storage.delete_prefix(f"u/{user.id}/{existing.id}/")
        except Exception:  # noqa: BLE001  (limpieza: si el almacenamiento falla, no impide reintentar)
            log.exception("No se pudieron borrar los archivos de la subida a medias %s", existing.id)
        db.delete(existing)
        db.flush()

    plan = plans(s)[effective_plan(s, user)]
    if session_count(db, user) >= plan.max_sessions:
        raise ServiceError(402, "Has llegado al límite de tu plan ({n} sesiones). Borra alguna o mejora el plan.",
                           params={"n": plan.max_sessions}, plan=plan.key)

    cs = CloudSession(user_id=user.id, stem=stem, status="uploading", data="{}", files={})
    db.add(cs)
    db.flush()
    targets, declared = {}, {}
    for kind, f in files.items():
        key = _key(user, cs.id, kind)
        ctype = FILE_KINDS[kind]
        declared[kind] = {"key": key, "size": int(f["size"]), "content_type": ctype}
        targets[kind] = storage.upload_target(key, ctype, int(f["size"]), s.upload_url_ttl_s)
    cs.files = declared
    cs.data = json.dumps(data, ensure_ascii=False)
    cs.started_at = data.get("started_at")
    cs.ended_at = data.get("ended_at")
    cs.source = (data.get("source") or None) and str(data.get("source"))[:300]
    cs.tracks = len(data.get("tracks") or [])
    cs.transitions = len(data.get("transitions") or [])
    cs.duration_s = float(audio.get("duration_s") or 0) or _span_s(data)
    db.commit()
    return {"id": cs.id, "uploads": targets}


def complete_upload(s: Settings, db: Session, storage: Storage, user: User, cs_id: str) -> dict:
    """Paso 3: comprueba que todo se subió (y la duración real del FLAC) y la deja lista."""
    cs = db.get(CloudSession, cs_id)
    if cs is None or cs.user_id != user.id:
        raise ServiceError(404, "No existe")
    if cs.status == "ready":
        return _session_summary(cs)
    total = 0
    for kind, f in (cs.files or {}).items():
        size = storage.size(f["key"])
        if size != f["size"]:
            raise ServiceError(409, "Falta por subir {kind} (o llegó incompleto)", params={"kind": kind}, kind=kind)
        total += size
    if "audio" in (cs.files or {}):
        try:
            info = parse_header(storage.read(cs.files["audio"]["key"], 0, HEADER_BYTES - 1))
        except ValueError as exc:
            _discard(db, storage, cs)
            raise ServiceError(415, "El audio no es válido: {error}", params={"error": str(exc)}) from exc
        dur = info.duration_s
        plan_now = plans(s)[effective_plan(s, user)]
        if dur is None or dur > plan_now.max_session_s + AUDIO_MARGIN_S:
            _discard(db, storage, cs)
            raise _too_long(s, plan_now)
        cs.duration_s = round(dur, 3)
    plan = plans(s)[effective_plan(s, user)]
    ready = session_count(db, user, include_uploading=False)
    if ready >= plan.max_sessions:
        _discard(db, storage, cs)
        raise ServiceError(402, "Has llegado al límite de tu plan ({n} sesiones)", params={"n": plan.max_sessions},
                           plan=plan.key)
    cs.total_bytes = total + len(cs.data.encode())
    cs.status = "ready"
    db.commit()
    return _session_summary(cs)


def _discard(db: Session, storage: Storage, cs: CloudSession) -> None:
    storage.delete_prefix(f"u/{cs.user_id}/{cs.id}/")
    db.delete(cs)
    db.commit()


def delete_session(s: Settings, db: Session, storage: Storage, user: User, cs: CloudSession) -> None:
    storage.delete_prefix(f"u/{user.id}/{cs.id}/")
    db.delete(cs)
    db.flush()
    refresh_limit_state(s, db, user)
    db.commit()


def session_json_for_review(cs: CloudSession) -> dict:
    """JSON de la sesión tal como lo espera la página de revisión (nombres de archivo genéricos)."""
    data = json.loads(cs.data or "{}")
    files = cs.files or {}
    audio = dict(data.get("audio") or {})
    audio["file"] = "audio" if "audio" in files else None
    audio["peaks_file"] = "peaks" if "peaks" in files else None
    if "audio" in files and cs.duration_s:
        audio["duration_s"] = cs.duration_s
    data["audio"] = audio
    data["mixer_file"] = "mixer" if "mixer" in files else None
    for k in ("tracks", "transitions", "fader_cuts", "bass_swaps"):
        data.setdefault(k, [])
    return data


def review_list_item(cs: CloudSession) -> dict:
    d = _session_summary(cs)
    return {k: d[k] for k in ("id", "started_at", "ended_at", "source", "tracks", "transitions",
                              "has_audio", "duration_s")}


# ---------------------------------------------------------------- enlaces
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
_PW_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"     # sin 0/o, 1/l/i: se dicta y se copia sin errores


def new_share_password() -> str:
    """Contraseña del enlace (la genera el servidor; ~60 bits): «k7mq-p2xa-9fdz»."""
    return "-".join("".join(secrets.choice(_PW_ALPHABET) for _ in range(4)) for _ in range(3))


def parse_guests(s: Settings, raw) -> list[str]:
    if isinstance(raw, str):
        raw = re.split(r"[\s,;]+", raw)
    out: list[str] = []
    for e in raw or []:
        e = str(e).strip().lower()
        if not e:
            continue
        if not EMAIL_RE.match(e):
            raise ServiceError(400, "Correo de invitado no válido: {email}", params={"email": e[:80]})
        if e not in out:
            out.append(e)
    if not out:
        raise ServiceError(400, "Escribe el correo de al menos un invitado")
    if len(out) > s.share_max_guests:
        raise ServiceError(400, "Como mucho {n} invitados por enlace", params={"n": s.share_max_guests})
    return out


def create_share(s: Settings, db: Session, cs: CloudSession, days: int | None, guests,
                 note: str | None = None, max_views: int | None = None, *, declaration: bool = False,
                 mail_ok: bool = True) -> tuple[ShareLink, str]:
    """Crea un enlace. Devuelve el enlace y su contraseña (solo se ve aquí: se guarda cifrada)."""
    if not plans(s)[effective_plan(s, cs.user)].can_share:
        raise ServiceError(402, "Los enlaces privados son de los planes de pago. Mejora el plan para compartir "
                                "tus sesiones.", plan=effective_plan(s, cs.user))
    if cs.blocked_at is not None:
        raise ServiceError(409, "Esta sesión está en revisión por una solicitud de retirada: no se puede compartir")
    if not mail_ok:
        raise ServiceError(503, "Compartir no está disponible: el servidor no tiene correo para enviar "
                                "los códigos a los invitados")
    if not declaration:
        raise ServiceError(400, "Marca la declaración: tienes los derechos de las pistas y solo compartes "
                                "para una revisión privada")
    guests = parse_guests(s, guests)
    now = utcnow()
    active = [x for x in cs.shares if share_state(x, now) == "ok"]
    if len(active) >= s.share_max_links_per_session:
        raise ServiceError(409, "Como mucho {n} enlaces activos por sesión", params={"n": s.share_max_links_per_session})
    days = max(1, min(int(days or s.share_default_days), s.share_max_days))
    views = max(1, min(int(max_views or s.share_default_views), s.share_max_views))
    password = new_share_password()
    link = ShareLink(token=new_token(), session_id=cs.id, expires_at=now + timedelta(days=days),
                     max_views=views, note=(note or None) and note[:120],
                     password_hash=hash_password(password), guests=guests)
    db.add(link)
    db.commit()
    return link, password


def share_state(link: ShareLink, now: datetime | None = None, s: Settings | None = None) -> str:
    now = now or utcnow()
    if link.revoked_at is not None or not link.password_hash:
        return "revoked"
    if link.session.blocked_at is not None:
        return "blocked"          # solicitud de retirada en revisión
    if s is not None and not plans(s)[effective_plan(s, link.session.user)].can_share:
        return "paused"           # el dueño pasó al plan gratis: el enlace deja de funcionar
    if aware(link.expires_at) <= now:
        return "expired"
    if link.views >= link.max_views:
        return "used_up"
    return "ok"


def share_public(s: Settings, link: ShareLink) -> dict:
    return {"id": link.id, "url": f"{s.base_url}/s/{link.token}/", "created_at": aware(link.created_at).isoformat(),
            "expires_at": aware(link.expires_at).isoformat(), "max_views": link.max_views,
            "views": link.views, "state": share_state(link, s=s), "note": link.note,
            "guests": list(link.guests or [])}


# ---------------------------------------------------------------- retirada (takedown)
def block_session(db: Session, cs: CloudSession) -> None:
    """Solicitud de retirada: la sesión queda solo para su dueño, sin enlaces ni demo."""
    now = utcnow()
    if cs.blocked_at is None:
        cs.blocked_at = now
    for link in cs.shares:
        if link.revoked_at is None:
            link.revoked_at = now
    if _demo_id(db) == cs.id:
        row = db.get(SiteSetting, DEMO_KEY)
        if row is not None:
            db.delete(row)


def find_reported_session(s: Settings, db: Session, url: str) -> CloudSession | None:
    """Sesión a la que apunta la dirección denunciada: enlace /s/<token>/ o la demo pública."""
    m = re.search(r"/s/([A-Za-z0-9_-]{16,})", url or "")
    if m:
        link = db.scalar(select(ShareLink).where(ShareLink.token == m.group(1)))
        return link.session if link is not None else None
    if re.search(r"/demo(/|$|\?)", url or ""):
        demo = _demo_id(db)
        return db.get(CloudSession, demo) if demo else None
    return None


# ---------------------------------------------------------------- Paddle
def handle_paddle_event(s: Settings, db: Session, event: dict) -> str:
    """Procesa un webhook ya verificado. Devuelve qué se hizo (para el registro)."""
    event_id = event.get("event_id") or event.get("notification_id")
    etype = event.get("event_type") or ""
    if event_id and db.get(WebhookEvent, event_id) is not None:
        return "repetido"
    data = event.get("data") or {}
    result = "ignorado"
    if etype.startswith("subscription."):
        result = _apply_subscription(s, db, data, paddle.parse_time(event.get("occurred_at")))
    if event_id:
        db.add(WebhookEvent(id=event_id, event_type=etype))
    db.commit()
    return result


def _apply_subscription(s: Settings, db: Session, data: dict, occurred: datetime | None) -> str:
    sub_id = data.get("id")
    if not sub_id:
        return "sin id"
    sub = db.get(Subscription, sub_id)
    user_id = (data.get("custom_data") or {}).get("user_id")
    user = db.get(User, user_id) if user_id else None
    if user is None and sub is not None:
        user = db.get(User, sub.user_id)
    if user is None and data.get("customer_id"):
        user = db.scalar(select(User).where(User.paddle_customer_id == data["customer_id"]))
    if user is None:
        log.warning("Suscripción %s sin usuario conocido", sub_id)
        return "sin usuario"
    if sub is not None and sub.occurred_at and occurred and aware(sub.occurred_at) > occurred:
        return "antiguo"          # llegó después un evento más nuevo
    if sub is None:
        sub = Subscription(id=sub_id, user_id=user.id, status="")
        db.add(sub)
    prices = [it.get("price") or {} for it in data.get("items") or []]
    price_ids = [p["id"] for p in prices if p.get("id")]
    sub.status = data.get("status") or sub.status
    sub.price_ids = price_ids
    sub.plan = plan_for_price(s, price_ids, prices)
    if sub.plan is None and price_ids:
        log.warning("Suscripción %s con precios que no son de ningún plan (%s): revisa PADDLE_PRICE_* en .env",
                    sub_id, ", ".join(price_ids))
    period = data.get("current_billing_period") or {}
    sub.current_period_end = paddle.parse_time(period.get("ends_at"))
    sub.scheduled_change = (data.get("scheduled_change") or {}).get("action")
    sub.occurred_at = occurred
    sub.updated_at = utcnow()
    if data.get("customer_id"):
        user.paddle_customer_id = data["customer_id"]
    db.flush()
    db.refresh(user)
    refresh_limit_state(s, db, user)
    return f"{user.email}: {sub.status} → plan {effective_plan(s, user)}"


# ---------------------------------------------------------------- limpieza
def cleanup(s: Settings, db: Session, storage: Storage, now: datetime | None = None) -> dict:
    """Subidas abandonadas, sesiones que sobran tras el periodo de gracia, enlaces y sesiones caducadas."""
    now = now or utcnow()
    out = {"stale_uploads": 0, "deleted_over_limit": 0, "expired_tokens": 0, "old_links": 0}
    stale = db.scalars(select(CloudSession).where(CloudSession.status == "uploading")).all()
    for cs in stale:
        if aware(cs.created_at) < now - timedelta(hours=s.stale_upload_hours):
            storage.delete_prefix(f"u/{cs.user_id}/{cs.id}/")
            db.delete(cs)
            out["stale_uploads"] += 1
    db.flush()
    out["unconfirmed_users"] = 0
    for user in db.scalars(select(User).where(User.email_confirmed_at.is_(None))).all():
        if aware(user.created_at) < now - timedelta(days=s.unconfirmed_days):
            for cs in list(user.sessions):
                storage.delete_prefix(f"u/{user.id}/{cs.id}/")
            db.delete(user)
            out["unconfirmed_users"] += 1
    db.flush()
    for user in db.scalars(select(User)).all():
        refresh_limit_state(s, db, user, now)
        since = aware(user.over_limit_since)
        if since is None or since + timedelta(days=s.grace_days) > now:
            continue
        limit = plans(s)[effective_plan(s, user)].max_sessions
        ready = db.scalars(select(CloudSession).where(CloudSession.user_id == user.id,
                                                      CloudSession.status == "ready")
                           .order_by(CloudSession.started_at.desc(), CloudSession.created_at.desc())).all()
        demo = _demo_id(db)
        for cs in [x for x in ready if x.id != demo][limit:]:   # se conservan las más recientes
            storage.delete_prefix(f"u/{user.id}/{cs.id}/")
            db.delete(cs)
            out["deleted_over_limit"] += 1
        user.over_limit_since = None
    for tok in db.scalars(select(AuthToken).where(AuthToken.expires_at.is_not(None))).all():
        if aware(tok.expires_at) < now:
            db.delete(tok)
            out["expired_tokens"] += 1
    for code in db.scalars(select(ShareCode)).all():
        if aware(code.expires_at) < now:
            db.delete(code)
    for link in db.scalars(select(ShareLink)).all():
        if share_state(link, now) != "ok" and aware(link.expires_at) < now - timedelta(days=90):
            db.delete(link)
            out["old_links"] += 1
    db.commit()
    return out
