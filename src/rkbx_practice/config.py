"""Carga de `config/config.json`.

Todo lo ajustable vive en el JSON. Aquí solo hay valores por defecto (los
mismos que el JSON de ejemplo) para que un archivo incompleto siga funcionando.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

from . import paths

PROJECT_ROOT = paths.resource_dir()      # raíz del proyecto, o los recursos del programa instalado
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "config.json"

STRICTNESS_LEVELS = ("strict", "moderate", "relaxed")


@dataclass
class RekordboxConfig:
    process_name: str = "rekordbox.exe"
    decks: int = 2
    offsets_dir: str = "data/offsets"
    # Versiones sin archivo propio (memory/offset_store.py): descarga y firmas
    offsets_url: str | None = None        # null = <cloud.url>/api/v1/offsets (si hay nube)
    download_offsets: bool = True
    use_signatures: bool = True
    use_nearby_versions: bool = True      # sin offsets de la versión: probar los de la 7.x.y más cercana
    disable_field_after: int = 100        # lecturas imposibles seguidas antes de desactivar un dato
    # Set fijo de temas para calibrar (lo elige la ventana de calibración; offset_detect/tracks.py)
    calibration_tracks: list = field(default_factory=list)


@dataclass
class LibraryConfig:
    master_db_path: str | None = None  # None = autodetección de pyrekordbox
    db_key: str | None = None
    copy_before_open: bool = True  # abrir una copia temporal: nunca tocar el original


@dataclass
class SessionConfig:
    bpm_tolerance_pct: float = 4.0
    allow_half_double_tempo: bool = True
    camelot_enabled: bool = True
    camelot_strictness: str = "moderate"
    wildcard_probability: float = 0.15
    optimize_time_budget_s: float = 1.0
    follow_list: bool = True  # la sugerencia sigue el orden de la lista generada (sin recálculo)
    variety: float = 0.5   # 0 = siempre la misma sesión; más alto = sesiones más distintas


@dataclass
class LiveConfig:
    poll_interval_ms: int = 20
    reconnect_interval_s: float = 3.0
    position_jump_tolerance_s: float = 0.25
    max_consecutive_read_errors: int = 50
    load_debounce_ms: int = 300
    empty_deck_without_bpm: bool = True


@dataclass
class MixerConfig:
    crossfader_enabled: bool = False
    crossfader_assign: dict[str, str] = field(
        default_factory=lambda: {"1": "A", "2": "B", "3": "A", "4": "B"}
    )


@dataclass
class DetectionConfig:
    fader_zero_threshold: float = 0.05
    preview_touch_max_ms: int = 1500
    transition_stable_s: float = 4.0
    cut_max_beats: float = 1.0
    cut_group_gap_beats: float = 2.0
    bass_swap_window_beats: float = 12.0   # visto en real: los graves se cruzan 7-9 beats aparte
    eq_low_threshold: float = 0.3
    on_beat_tolerance_ms: float = 60.0
    bass_swap_bar_tolerance_beats: float = 0.5
    default_bpm: float = 120.0
    # Loops (deducidos de la posición) y efectos de la controladora
    loop_position_tolerance_s: float = 0.08   # mismo punto de inicio/fin del loop en cada vuelta
    loop_max_period_s: float = 70.0           # una vuelta más larga no se toma como loop
    loop_min_beats: float = 0.125             # más corto = temblor de la posición, no un loop (visto en real)
    color_fx_threshold: float = 0.06          # knob COLOR a más de esto del centro = efecto puesto
    fx_min_duration_s: float = 0.25           # efectos más cortos no se guardan (toques)


@dataclass
class HistoryConfig:
    dir: str = "history"
    # Pedido del usuario: una sesión sin audio no se guarda (no queda nada en el histórico).
    require_audio: bool = True


@dataclass
class AudioConfig:
    """Grabación del audio de la sesión (pedido del usuario) junto al histórico."""
    enabled: bool = True
    # Parte del nombre del dispositivo (p. ej. "DDJ-FLX4"); null = salida predeterminada de Windows.
    device: str | None = None
    loopback: bool = True        # True: lo que suena por una SALIDA; False: una ENTRADA (línea/micro)
    sample_rate: int = 44100
    channels: int = 2
    format: str = "flac"         # flac (sin pérdida, ~1/2 de wav), wav u ogg
    block_ms: int = 100
    peaks_per_s: int = 20        # resolución de la forma de onda que se guarda para revisar
    # Parada automática (pedido del usuario): tras este tiempo seguido sin sonido se para la
    # grabación y se corta desde donde dejó de sonar. 0 = desactivado.
    auto_stop_silence_s: float = 300.0
    silence_threshold_db: float = -50.0   # por debajo de este pico se considera silencio
    # Duración máxima de una grabación (decisión del usuario: 3 h, como Rekordbox; también es el
    # límite de la nube). Al llegar se para sola y se guarda. 0 = sin límite.
    max_duration_s: float = 3 * 3600
    review_http_port: int = 8766  # página de revisión http://127.0.0.1:8766/


@dataclass
class CloudConfig:
    """Cuenta en la nube (servidor de `cloud/`): subir sesiones y revisarlas o compartirlas en la web."""
    url: str | None = None        # p. ej. "https://practica.example.com"; null = sin nube
    auto_upload: bool = False     # subir cada sesión al pararse la grabación (si hay sesión iniciada)
    # Credenciales (token de la app) y sesiones ya subidas; fuera de git.
    credentials_file: str = "config/cloud.local.json"


@dataclass
class UiConfig:
    always_on_top: bool = True
    start_compact: bool = False
    theme: str = "neon"        # "neon" (colores de la web) o "system" (estilo de Windows)
    language: str = "es"       # "es" o "en" (menú Idioma)
    module: str = "all"        # módulo al abrir: "all" (pestañas), "practice" o "lights" (solo luces)
    light_view: bool = False   # panel lateral con las luces (simulador dentro de la ventana)
    splash: bool = True        # animación de arranque (también RKBX_NO_SPLASH=1 para quitarla)

    def __post_init__(self) -> None:
        # Los temas «material» y «rekordbox» se quitaron (diciembre 2026): un valor antiguo
        # guardado en config.json / config.local.json (o desconocido) pasa a neón.
        if self.theme not in UI_THEMES:
            self.theme = "neon"


UI_THEMES = ("neon", "system")


@dataclass
class AppConfig:
    rekordbox: RekordboxConfig = field(default_factory=RekordboxConfig)
    library: LibraryConfig = field(default_factory=LibraryConfig)
    session: SessionConfig = field(default_factory=SessionConfig)
    live: LiveConfig = field(default_factory=LiveConfig)
    mixer: MixerConfig = field(default_factory=MixerConfig)
    detection: DetectionConfig = field(default_factory=DetectionConfig)
    history: HistoryConfig = field(default_factory=HistoryConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    cloud: CloudConfig = field(default_factory=CloudConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    base_dir: Path = PROJECT_ROOT
    source_path: Path | None = None   # config.json del que se cargó (para guardar ajustes)
    # Secciones de los complementos (p. ej. «lights»): se guardan tal cual y cada complemento
    # instalado las convierte en su propia configuración (ver addons.py).
    extra: dict[str, Any] = field(default_factory=dict)

    def resolve_path(self, value: str | Path) -> Path:
        """Rutas relativas del JSON se resuelven contra la raíz del proyecto."""
        p = Path(value)
        return p if p.is_absolute() else (self.base_dir / p)

    def validate(self) -> None:
        if not 2 <= self.rekordbox.decks <= 4:
            raise ValueError("rekordbox.decks debe estar entre 2 y 4")
        if self.session.camelot_strictness not in STRICTNESS_LEVELS:
            raise ValueError(
                f"session.camelot_strictness debe ser uno de {STRICTNESS_LEVELS}"
            )
        if not 0.0 <= self.session.wildcard_probability <= 1.0:
            raise ValueError("session.wildcard_probability debe estar entre 0 y 1")
        if self.session.variety < 0:
            raise ValueError("session.variety no puede ser negativo")
        if self.session.bpm_tolerance_pct < 0:
            raise ValueError("session.bpm_tolerance_pct no puede ser negativo")


def build_section(cls: type, data: dict[str, Any], section: str) -> Any:
    known = {f.name: f for f in fields(cls)}
    kwargs: dict[str, Any] = {}
    for key, value in data.items():
        if key not in known:
            log.warning("Clave de configuración desconocida ignorada: %s.%s", section, key)
            continue
        f = known[key]
        default = getattr(cls(), key)
        if is_dataclass(default) and isinstance(value, dict):
            kwargs[key] = build_section(type(default), value, f"{section}.{key}")
        elif isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool):
            kwargs[key] = float(value)
        else:
            kwargs[key] = value
    return cls(**kwargs)


def config_from_dict(data: dict[str, Any], base_dir: Path = PROJECT_ROOT) -> AppConfig:
    cfg = AppConfig()
    for f in fields(AppConfig):
        if f.name in ("base_dir", "source_path", "extra"):
            continue
        section = data.get(f.name)
        if section is None:
            continue
        if not isinstance(section, dict):
            raise ValueError(f"La sección '{f.name}' debe ser un objeto JSON")
        setattr(cfg, f.name, build_section(type(getattr(cfg, f.name)), section, f.name))
    for key in data:
        if key not in {f.name for f in fields(AppConfig)}:
            if isinstance(data[key], dict):
                cfg.extra[key] = data[key]      # sección de un complemento (p. ej. «lights»)
            else:
                log.warning("Sección de configuración desconocida ignorada: %s", key)
    cfg.base_dir = base_dir
    cfg.validate()
    return cfg


def local_path(path: str | Path) -> Path:
    """Ajustes propios del usuario: `config.local.json` junto a `config.json` (fuera de git).

    La app guarda ahí lo que se cambia desde la ventana (latencia, tiras, idioma, tema…), así
    `config.json` no cambia en el PC del usuario y `git pull` nunca choca con sus ajustes.
    """
    path = Path(path)
    if paths.installed_mode():
        # Instalada en Archivos de programa no se puede escribir junto a config.json.
        return paths.user_data_dir() / (path.stem + ".local" + path.suffix)
    return path.with_name(path.stem + ".local" + path.suffix)


def deep_merge(base: dict, over: dict) -> dict:
    """`over` encima de `base` (los diccionarios se mezclan; el resto se sustituye)."""
    out = dict(base)
    for k, v in over.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(path: str | Path | None = None) -> AppConfig:
    path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not path.exists():
        log.warning("No existe %s; se usan valores por defecto", path)
        return AppConfig()
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    local = local_path(path)
    if local.exists():
        try:
            data = deep_merge(data, json.loads(local.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            log.warning("No se pudo leer %s (%s); se ignora", local, exc)
    # La raíz del proyecto es la carpeta que contiene `config/`.
    base_dir = path.resolve().parent.parent if path.parent.name == "config" else path.resolve().parent
    cfg = config_from_dict(data, base_dir=base_dir)
    cfg.source_path = path
    if paths.installed_mode():
        use_installed_paths(cfg)
    return cfg


def use_installed_paths(cfg: AppConfig) -> None:
    """App instalada: grabaciones en Música (o Documentos) y datos propios en %APPDATA%.

    Solo cambia las rutas relativas (las que vienen por defecto); una ruta absoluta puesta a mano
    en config.local.json se respeta."""
    if not Path(cfg.history.dir).is_absolute():
        cfg.history.dir = str(paths.recordings_dir())
    if not Path(cfg.cloud.credentials_file).is_absolute():
        cfg.cloud.credentials_file = str(paths.user_data_dir() / Path(cfg.cloud.credentials_file).name)


def save_value(path: str | Path, keys: list[str], value) -> None:
    """Guarda un ajuste cambiado desde la ventana (p. ej. la latencia calibrada) en
    `config.local.json`, junto a `path`, sin tocar `config.json`."""
    from collections import OrderedDict
    path = local_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=OrderedDict) if path.exists() else {}
    node = data
    for k in keys[:-1]:
        node = node.setdefault(k, OrderedDict())
    node[keys[-1]] = value
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def json_diff(base, mine):
    """Lo que `mine` cambia respecto a `base` (para pasar ajustes propios a config.local.json)."""
    if isinstance(base, dict) and isinstance(mine, dict):
        out = {}
        for k, v in mine.items():
            if k not in base:
                out[k] = v
            else:
                d = json_diff(base[k], v)
                if d is not None:
                    out[k] = d
        return out or None
    return None if base == mine else mine
