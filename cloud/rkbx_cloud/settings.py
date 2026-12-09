"""Configuración del servidor (variables de entorno; ver `.env.example`).

Todo lo ajustable (precios, límites, almacenamiento, Paddle) se lee de aquí; nada va fijo en el
código.
"""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def _float(name: str, default: float) -> float:
    return float(_env(name, str(default)))


def _int(name: str, default: int) -> int:
    return int(float(_env(name, str(default))))


def _bool(name: str, default: bool) -> bool:
    v = _env(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "si", "sí", "on")


@dataclass
class Settings:
    base_url: str = "http://127.0.0.1:8000"
    brand_name: str = "MixReplay"               # nombre en la web (decisión del usuario)
    downloads_dir: str = "/srv/downloads"       # instaladores servidos en /descargas/<archivo>
    download_url: str | None = None             # instalador de la app para Windows (sin él: «Próximamente»)
    secret_key: str = ""
    database_url: str = "sqlite:///./data/cloud.db"

    # Almacenamiento: "local" (carpeta; desarrollo y pruebas) o "s3" (Cloudflare R2, B2, MinIO…)
    storage: str = "local"
    local_storage_dir: str = "./data/storage"
    s3_endpoint: str | None = None
    s3_bucket: str | None = None
    s3_region: str = "auto"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None

    # Planes (pago mensual). Precios en euros (los que se cobran en Paddle; IVA incluido).
    free_sessions: int = 1
    normal_sessions: int = 10
    pro_sessions: int = 30
    price_normal_eur: float = 3.99
    price_pro_eur: float = 9.99

    # Costes para comprobar que ningún plan de pago cuesta menos de lo que cuesta mantenerlo.
    storage_cost_eur_gb_month: float = 0.015
    payment_fee_pct: float = 5.0
    payment_fee_fixed_eur: float = 0.50
    vat_max_pct: float = 27.0                   # IVA más alto de la UE (Hungría): los precios lo incluyen
    fixed_cost_per_paid_user_eur: float = 0.0   # parte del servidor/BD por usuario de pago

    # Límites de cada sesión
    max_session_s: int = 3 * 3600               # 3 h, como Rekordbox (planes de pago)
    free_max_session_s: int = 3600              # plan gratis: 1 h por sesión (decisión del usuario)
    max_audio_bytes: int = 2_200_000_000        # 3 h de FLAC 16 bits / 48 kHz caben con margen
    max_mixer_bytes: int = 60_000_000
    max_peaks_bytes: int = 2_000_000
    max_session_json_bytes: int = 4_000_000

    # Al bajar de plan (o dejar de pagar): días en solo lectura antes de borrar lo que sobra
    grace_days: int = 60

    # Enlaces privados para compartir (decisión del usuario: contraseña generada, invitados por correo
    # verificados con un código, caducidad corta)
    share_max_days: int = 7
    share_default_days: int = 7
    share_max_guests: int = 5
    share_code_minutes: int = 10          # validez del código que recibe el invitado
    share_access_hours: int = 24          # tras verificar, el invitado entra sin código durante N h
    share_default_views: int = 50
    share_max_views: int = 200
    share_max_links_per_session: int = 5

    # Equipos con la app conectados a la vez por cuenta (decisión del usuario: 2; el navegador no cuenta)
    max_app_devices: int = 2

    audio_url_ttl_s: int = 4 * 3600             # validez de la URL firmada del audio
    upload_url_ttl_s: int = 6 * 3600
    stale_upload_hours: int = 24
    web_session_days: int = 30
    cleanup_interval_h: float = 6.0             # 0 = no limpiar desde el servidor (usar cron)
    trust_proxy: bool = False                   # usar X-Forwarded-For (detrás de un proxy)

    # Paddle (pagos; hace de vendedor y gestiona el IVA)
    paddle_env: str = "sandbox"                 # "sandbox" o "production"
    paddle_client_token: str | None = None
    paddle_api_key: str | None = None
    paddle_webhook_secret: str | None = None
    paddle_price_normal: str | None = None
    paddle_price_pro: str | None = None

    # Correo (opcional): confirmar la cuenta y recuperar la contraseña. Sin SMTP las cuentas
    # nuevas quedan confirmadas al crearlas.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    support_email: str = "soporte@mixreplay.com"   # contacto que se enseña en la web y en los correos
    unconfirmed_days: int = 7                     # cuentas sin confirmar el correo se borran a los N días

    review_html: str = str(REPO_ROOT / "src" / "rkbx_practice" / "review" / "review.html")
    # Offsets de Rekordbox que descarga la app (`<versión>.json` y `signatures.json`)
    offsets_dir: str = str(REPO_ROOT / "data" / "offsets")
    # Offsets enviados por calibradores, para revisarlos antes de publicarlos en data/offsets
    offset_submissions_dir: str = str(REPO_ROOT / "cloud" / "data" / "offset_submissions")
    # Promoción «Fundador»: códigos con meses gratis, solo los primeros `founder_promo_months` meses desde
    # `founder_promo_start` (AAAA-MM-DD; sin indicar, el día en que se crea el primer código).
    founder_promo_start: str | None = None
    founder_promo_months: int = 6
    # Recompensa automática al aprobar la calibración de una versión
    founder_calibration_plan: str = "normal"
    founder_calibration_months: int = 6
    # Se bajan solos de GitHub (repositorio público) cada N minutos; 0 = no (pruebas). En producción
    # `from_env` pone 15 si no se indica OFFSETS_SYNC_MINUTES.
    offsets_github_repo: str = "beniseti/rkbx-practise-tool"
    offsets_github_ref: str = "main"
    offsets_github_path: str = "data/offsets"
    offsets_sync_minutes: float = 0
    extra: dict = field(default_factory=dict)

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")

    @classmethod
    def from_env(cls) -> "Settings":
        d = cls()
        s = cls(
            base_url=(_env("BASE_URL", d.base_url) or "").rstrip("/"),
            secret_key=_env("SECRET_KEY", "") or "",
            brand_name=_env("BRAND_NAME", d.brand_name),
            download_url=_env("DOWNLOAD_URL"),
            downloads_dir=_env("DOWNLOADS_DIR") or "/srv/downloads",
            database_url=_env("DATABASE_URL", d.database_url),
            storage=_env("STORAGE", d.storage),
            local_storage_dir=_env("LOCAL_STORAGE_DIR", d.local_storage_dir),
            s3_endpoint=_env("S3_ENDPOINT"),
            s3_bucket=_env("S3_BUCKET"),
            s3_region=_env("S3_REGION", d.s3_region),
            s3_access_key=_env("S3_ACCESS_KEY"),
            s3_secret_key=_env("S3_SECRET_KEY"),
            free_sessions=_int("FREE_SESSIONS", d.free_sessions),
            normal_sessions=_int("NORMAL_SESSIONS", d.normal_sessions),
            pro_sessions=_int("PRO_SESSIONS", d.pro_sessions),
            price_normal_eur=_float("PRICE_NORMAL_EUR", d.price_normal_eur),
            price_pro_eur=_float("PRICE_PRO_EUR", d.price_pro_eur),
            storage_cost_eur_gb_month=_float("STORAGE_COST_EUR_GB_MONTH", d.storage_cost_eur_gb_month),
            payment_fee_pct=_float("PAYMENT_FEE_PCT", d.payment_fee_pct),
            payment_fee_fixed_eur=_float("PAYMENT_FEE_FIXED_EUR", d.payment_fee_fixed_eur),
            vat_max_pct=_float("VAT_MAX_PCT", d.vat_max_pct),
            fixed_cost_per_paid_user_eur=_float("FIXED_COST_PER_PAID_USER_EUR",
                                                d.fixed_cost_per_paid_user_eur),
            max_session_s=_int("MAX_SESSION_S", d.max_session_s),
            free_max_session_s=_int("FREE_MAX_SESSION_S", d.free_max_session_s),
            max_audio_bytes=_int("MAX_AUDIO_BYTES", d.max_audio_bytes),
            grace_days=_int("GRACE_DAYS", d.grace_days),
            share_max_days=_int("SHARE_MAX_DAYS", d.share_max_days),
            share_default_days=_int("SHARE_DEFAULT_DAYS", d.share_default_days),
            share_default_views=_int("SHARE_DEFAULT_VIEWS", d.share_default_views),
            share_max_views=_int("SHARE_MAX_VIEWS", d.share_max_views),
            share_max_guests=_int("SHARE_MAX_GUESTS", d.share_max_guests),
            share_code_minutes=_int("SHARE_CODE_MINUTES", d.share_code_minutes),
            share_access_hours=_int("SHARE_ACCESS_HOURS", d.share_access_hours),
            share_max_links_per_session=_int("SHARE_MAX_LINKS_PER_SESSION", d.share_max_links_per_session),
            audio_url_ttl_s=_int("AUDIO_URL_TTL_S", d.audio_url_ttl_s),
            max_app_devices=_int("MAX_APP_DEVICES", d.max_app_devices),
            cleanup_interval_h=_float("CLEANUP_INTERVAL_H", d.cleanup_interval_h),
            trust_proxy=_bool("TRUST_PROXY", d.trust_proxy),
            paddle_env=_env("PADDLE_ENV", d.paddle_env),
            paddle_client_token=_env("PADDLE_CLIENT_TOKEN"),
            paddle_api_key=_env("PADDLE_API_KEY"),
            paddle_webhook_secret=_env("PADDLE_WEBHOOK_SECRET"),
            paddle_price_normal=_env("PADDLE_PRICE_NORMAL"),
            paddle_price_pro=_env("PADDLE_PRICE_PRO"),
            smtp_host=_env("SMTP_HOST"),
            smtp_port=_int("SMTP_PORT", d.smtp_port),
            smtp_user=_env("SMTP_USER"),
            smtp_password=_env("SMTP_PASSWORD"),
            smtp_from=_env("SMTP_FROM"),
            support_email=_env("SUPPORT_EMAIL", d.support_email),
            unconfirmed_days=_int("UNCONFIRMED_DAYS", d.unconfirmed_days),
            review_html=_env("REVIEW_HTML", d.review_html),
            offsets_dir=_env("OFFSETS_DIR", d.offsets_dir),
            offset_submissions_dir=_env("OFFSET_SUBMISSIONS_DIR", d.offset_submissions_dir),
            founder_promo_start=_env("FOUNDER_PROMO_START", d.founder_promo_start) or None,
            founder_promo_months=int(_env("FOUNDER_PROMO_MONTHS", str(d.founder_promo_months))),
            founder_calibration_plan=_env("FOUNDER_CALIBRATION_PLAN", d.founder_calibration_plan),
            founder_calibration_months=int(_env("FOUNDER_CALIBRATION_MONTHS", str(d.founder_calibration_months))),
            offsets_github_repo=_env("OFFSETS_GITHUB_REPO", d.offsets_github_repo),
            offsets_github_ref=_env("OFFSETS_GITHUB_REF", d.offsets_github_ref),
            offsets_github_path=_env("OFFSETS_GITHUB_PATH", d.offsets_github_path),
            offsets_sync_minutes=float(_env("OFFSETS_SYNC_MINUTES", "15")),
        )
        return s

    def ensure_secret(self) -> None:
        if not self.secret_key:
            if self.base_url.startswith("https://"):
                raise RuntimeError("Falta SECRET_KEY (obligatoria en producción)")
            self.secret_key = secrets.token_urlsafe(32)
            log.warning("SECRET_KEY no configurada: se usa una temporal (solo para desarrollo)")
