"""Códigos «Fundador» (decisión del usuario, diciembre 2026): meses gratis de un plan de pago para los primeros
usuarios que dan su opinión y para quien calibra una versión de Rekordbox. La promoción dura solo los primeros
6 meses (``founder_promo_months``): pasado ese plazo no se crean ni se canjean códigos (lo ya canjeado dura
lo que dijera el código)."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import service
from .db import FounderCode, FounderRedemption, SiteSetting, User, aware, utcnow
from .plans import ORDER
from .service import ServiceError
from .settings import Settings

START_KEY = "founder_promo_start"
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # sin 0/O ni 1/I
PAID = ("normal", "pro")
REASONS = ("feedback", "calibration", "other")


def add_months(d: datetime, months: int) -> datetime:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    days = [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31,
            30, 31][month - 1]
    return d.replace(year=year, month=month, day=min(d.day, days))


def promo_window(s: Settings, db: Session) -> tuple[datetime | None, datetime | None]:
    """(inicio, fin) de la promoción; sin inicio todavía (no se ha creado ningún código): (None, None)."""
    start = None
    if s.founder_promo_start:
        start = datetime.fromisoformat(s.founder_promo_start)
    else:
        row = db.get(SiteSetting, START_KEY)
        if row is not None and row.value:
            start = datetime.fromisoformat(row.value)
    if start is None:
        return None, None
    start = start if start.tzinfo else start.replace(tzinfo=timezone.utc)
    return start, add_months(start, s.founder_promo_months)


def promo_status(s: Settings, db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    start, end = promo_window(s, db)
    active = end is None or start <= now < end            # aún sin empezar: se puede empezar
    return {"started": start is not None, "start": start.isoformat() if start else None,
            "end": end.isoformat() if end else None, "active": active, "months": s.founder_promo_months}


def _require_active(s: Settings, db: Session, now: datetime) -> None:
    if not promo_status(s, db, now)["active"]:
        raise ServiceError(410, "La promoción Fundador ha terminado")


def new_code() -> str:
    pick = lambda n: "".join(secrets.choice(ALPHABET) for _ in range(n))  # noqa: E731
    return f"FUND-{pick(4)}-{pick(4)}"


def create_code(s: Settings, db: Session, plan: str, months: int, max_uses: int = 1, reason: str = "feedback",
                note: str = "", now: datetime | None = None) -> FounderCode:
    now = now or utcnow()
    _require_active(s, db, now)
    if plan not in PAID:
        raise ServiceError(400, "Plan no válido")
    if not 1 <= int(months) <= 24 or not 1 <= int(max_uses) <= 1000:
        raise ServiceError(400, "Meses (1-24) o usos (1-1000) no válidos")
    if not s.founder_promo_start and db.get(SiteSetting, START_KEY) is None:
        db.add(SiteSetting(key=START_KEY, value=now.isoformat()))       # empieza con el primer código
    code = FounderCode(code=new_code(), plan=plan, months=int(months), max_uses=int(max_uses),
                       reason=reason if reason in REASONS else "other", note=(note or "")[:200])
    db.add(code)
    db.commit()
    return code


def code_public(c: FounderCode) -> dict:
    return {"id": c.id, "code": c.code, "plan": c.plan, "months": c.months, "max_uses": c.max_uses,
            "uses": c.uses, "reason": c.reason, "note": c.note or "",
            "created_at": aware(c.created_at).isoformat(), "revoked": c.revoked_at is not None}


def list_codes(db: Session) -> list[dict]:
    return [code_public(c) for c in db.scalars(select(FounderCode).order_by(FounderCode.created_at.desc())).all()]


def revoke(db: Session, code_id: str) -> None:
    c = db.get(FounderCode, code_id)
    if c is None:
        raise ServiceError(404, "No existe")
    c.revoked_at = c.revoked_at or utcnow()
    db.commit()


def redeem(s: Settings, db: Session, user: User, raw: str, now: datetime | None = None) -> dict:
    """Canjea un código: el plan regalado dura `months` desde hoy (o desde el final de otro regalo que siga
    activo). Un mismo usuario no puede canjear dos veces el mismo código."""
    now = now or utcnow()
    _require_active(s, db, now)
    code = db.scalar(select(FounderCode).where(FounderCode.code == (raw or "").strip().upper()))
    if code is None or code.revoked_at is not None:
        raise ServiceError(404, "Ese código no existe o ya no vale")
    if code.uses >= code.max_uses:
        raise ServiceError(409, "Ese código ya se ha usado")
    if db.scalar(select(FounderRedemption).where(FounderRedemption.code_id == code.id,
                                                 FounderRedemption.user_id == user.id)) is not None:
        raise ServiceError(409, "Ya has canjeado este código")
    base = now
    if user.promo_until is not None and aware(user.promo_until) > now:
        base = aware(user.promo_until)
    plan = code.plan
    if user.promo_plan in PAID and user.promo_until is not None and aware(user.promo_until) > now \
            and ORDER.index(user.promo_plan) > ORDER.index(plan):
        plan = user.promo_plan                                          # se queda el mejor
    user.promo_plan, user.promo_until = plan, add_months(base, code.months)
    code.uses += 1
    db.add(FounderRedemption(code_id=code.id, user_id=user.id))
    db.flush()
    service.refresh_limit_state(s, db, user)
    db.commit()
    return {"ok": True, "plan": plan, "until": aware(user.promo_until).isoformat()}


def calibration_reward(s: Settings, db: Session, version: str, email: str) -> str | None:
    """Código de un solo uso para quien calibró una versión (None si la promoción terminó)."""
    try:
        return create_code(s, db, s.founder_calibration_plan, s.founder_calibration_months, 1, "calibration",
                           f"Calibración de Rekordbox {version} · {email}").code
    except ServiceError:
        return None
