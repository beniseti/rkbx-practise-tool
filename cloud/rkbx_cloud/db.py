"""Base de datos (SQLAlchemy): SQLite en desarrollo, PostgreSQL en producción."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String,
                        Text, UniqueConstraint, create_engine, event)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite devuelve fechas sin zona: se tratan como UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Correo confirmado (abrió el enlace del correo de bienvenida). Sin confirmar: puede entrar,
    # pero no conectar la app, subir, pagar ni compartir; se borra a los `unconfirmed_days`.
    email_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # Puede calibrar Rekordbox en la app y enviar los offsets para revisión (sin ser administrador)
    is_calibrator: Mapped[bool] = mapped_column(Boolean, default=False)
    # Plan regalado con un código «Fundador» (normal | pro) y hasta cuándo
    # Perfil que se pregunta la primera vez que entra desde la app: {decks, controller, level, at}
    profile: Mapped[dict | None] = mapped_column(JSON)
    # De dónde vino (utm_source del primer enlace con UTM que abrió, guardado en una cookie)
    signup_source: Mapped[str | None] = mapped_column(String(40))
    promo_plan: Mapped[str | None] = mapped_column(String(16))
    promo_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plan_override: Mapped[str | None] = mapped_column(String(16))   # puesto a mano (admin)
    paddle_customer_id: Mapped[str | None] = mapped_column(String(64), index=True)
    # Tiene más sesiones de las que permite su plan desde esta fecha (solo lectura; tras el
    # periodo de gracia se borran las más antiguas).
    over_limit_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    sessions: Mapped[list["CloudSession"]] = relationship(back_populates="user",
                                                          cascade="all, delete-orphan")
    tokens: Mapped[list["AuthToken"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    subscriptions: Mapped[list["Subscription"]] = relationship(back_populates="user",
                                                               cascade="all, delete-orphan")


class AuthToken(Base):
    """Sesión del navegador (`web`, en cookie) o conexión de la app de escritorio (`app`)."""
    __tablename__ = "auth_tokens"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(8))      # web | app | reset | confirm
    name: Mapped[str | None] = mapped_column(String(120))
    device_id: Mapped[str | None] = mapped_column(String(64))   # identificador del PC (app)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user: Mapped[User] = relationship(back_populates="tokens")


class Subscription(Base):
    """Suscripción de Paddle (se actualiza con los webhooks)."""
    __tablename__ = "subscriptions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)     # id de Paddle (sub_…)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(24))
    plan: Mapped[str | None] = mapped_column(String(16))
    price_ids: Mapped[list] = mapped_column(JSON, default=list)
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_change: Mapped[str | None] = mapped_column(String(24))
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped[User] = relationship(back_populates="subscriptions")


class WebhookEvent(Base):
    """Eventos de Paddle ya procesados (Paddle puede repetir el envío)."""
    __tablename__ = "webhook_events"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DownloadClick(Base):
    """Clic en «Descargar para Windows» (``/descargar``), con el origen UTM si lo hay."""
    __tablename__ = "download_clicks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    source: Mapped[str | None] = mapped_column(String(40))


class SiteSetting(Base):
    """Ajustes del sitio que se cambian desde la web (p. ej. la sesión de la demo pública)."""
    __tablename__ = "site_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)


class CloudSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (UniqueConstraint("user_id", "stem"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    stem: Mapped[str] = mapped_column(String(120))          # session-AAAAMMDD-HHMMSS
    status: Mapped[str] = mapped_column(String(12), default="uploading")   # uploading | ready
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[str | None] = mapped_column(String(40))
    ended_at: Mapped[str | None] = mapped_column(String(40))
    source: Mapped[str | None] = mapped_column(String(300))
    duration_s: Mapped[float | None] = mapped_column(Float)
    tracks: Mapped[int] = mapped_column(Integer, default=0)
    transitions: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[str] = mapped_column(Text)                 # JSON de la sesión (con rutas de la nube)
    files: Mapped[dict] = mapped_column(JSON, default=dict)  # kind → {key, size, content_type}
    total_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    # Bloqueada por una solicitud de retirada (takedown): solo la ve su dueño y no se puede compartir
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user: Mapped[User] = relationship(back_populates="sessions")
    shares: Mapped[list["ShareLink"]] = relationship(back_populates="session",
                                                     cascade="all, delete-orphan")


class ShareLink(Base):
    """Enlace privado: secreto, con contraseña (generada por el servidor), lista de invitados que
    entran verificando su correo con un código, revocable, con caducidad corta y máximo de visitas."""
    __tablename__ = "share_links"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    max_views: Mapped[int] = mapped_column(Integer)
    views: Mapped[int] = mapped_column(Integer, default=0)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    guests: Mapped[list] = mapped_column(JSON, default=list)        # correos invitados (minúsculas)
    session: Mapped[CloudSession] = relationship(back_populates="shares")
    codes: Mapped[list["ShareCode"]] = relationship(back_populates="link", cascade="all, delete-orphan")


class ShareCode(Base):
    """Código de 6 cifras enviado al correo de un invitado para entrar en un enlace."""
    __tablename__ = "share_codes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    link_id: Mapped[str] = mapped_column(ForeignKey("share_links.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    link: Mapped[ShareLink] = relationship(back_populates="codes")


class FounderCode(Base):
    """Código «Fundador»: meses gratis de un plan de pago. Solo se crean y canjean durante la promoción
    (los 6 primeros meses; decisión del usuario, diciembre 2026)."""
    __tablename__ = "founder_codes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    plan: Mapped[str] = mapped_column(String(16))
    months: Mapped[int] = mapped_column(Integer)
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    reason: Mapped[str] = mapped_column(String(16), default="feedback")   # feedback | calibration | other
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FounderRedemption(Base):
    __tablename__ = "founder_redemptions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    code_id: Mapped[str] = mapped_column(ForeignKey("founder_codes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TakedownRequest(Base):
    """Solicitud de retirada de un titular de derechos (formulario público /retirada)."""
    __tablename__ = "takedown_requests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    session_id: Mapped[str | None] = mapped_column(String(32), index=True)   # sin FK: la sesión puede borrarse
    url: Mapped[str] = mapped_column(String(600))
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    work: Mapped[str] = mapped_column(Text)
    details: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="open")   # open | removed | restored | dismissed
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def make_engine(url: str):
    kw = {}
    if url.startswith("sqlite"):
        kw["connect_args"] = {"check_same_thread": False}
        if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
            from pathlib import Path
            Path(url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
    if url == "sqlite://" or url.startswith("sqlite:///:memory:"):
        from sqlalchemy.pool import StaticPool
        kw["poolclass"] = StaticPool
    engine = create_engine(url, **kw)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk(dbapi_conn, _rec):   # borrado en cascada en SQLite
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return engine


def _migrate(engine) -> None:
    """Columnas añadidas después de crear la base (create_all no altera tablas existentes)."""
    from sqlalchemy import inspect, text
    ts = "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "TIMESTAMP"
    insp = inspect(engine)

    def cols(table):
        return {c["name"] for c in insp.get_columns(table)}

    with engine.begin() as conn:
        if "email_confirmed_at" not in cols("users"):
            conn.execute(text(f"ALTER TABLE users ADD COLUMN email_confirmed_at {ts}"))
            # las cuentas que ya existían se dan por confirmadas
            conn.execute(text("UPDATE users SET email_confirmed_at = created_at"))
        if "profile" not in cols("users"):
            conn.execute(text("ALTER TABLE users ADD COLUMN profile " +
                              ("JSON" if engine.dialect.name == "postgresql" else "TEXT")))
        if "promo_plan" not in cols("users"):
            conn.execute(text("ALTER TABLE users ADD COLUMN promo_plan VARCHAR(16)"))
            conn.execute(text(f"ALTER TABLE users ADD COLUMN promo_until {ts}"))
        if "signup_source" not in cols("users"):
            conn.execute(text("ALTER TABLE users ADD COLUMN signup_source VARCHAR(40)"))
        if "is_calibrator" not in cols("users"):
            conn.execute(text("ALTER TABLE users ADD COLUMN is_calibrator BOOLEAN DEFAULT FALSE"))
        if "blocked_at" not in cols("sessions"):
            conn.execute(text(f"ALTER TABLE sessions ADD COLUMN blocked_at {ts}"))
        have = cols("share_links")
        if "password_hash" not in have:
            conn.execute(text("ALTER TABLE share_links ADD COLUMN password_hash VARCHAR(255)"))
        if "guests" not in have:
            conn.execute(text("ALTER TABLE share_links ADD COLUMN guests " +
                              ("JSON" if engine.dialect.name == "postgresql" else "TEXT")))
        # Enlaces de antes (sin contraseña ni invitados): quedan anulados
        conn.execute(text("UPDATE share_links SET revoked_at = CURRENT_TIMESTAMP "
                          "WHERE password_hash IS NULL AND revoked_at IS NULL"))


def make_sessionmaker(engine):
    Base.metadata.create_all(engine)
    _migrate(engine)
    return sessionmaker(engine, expire_on_commit=False)
