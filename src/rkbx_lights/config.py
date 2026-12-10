"""Configuración del complemento de luces (sección «lights» de config.json).

La app de práctica guarda la sección tal cual (``cfg.extra["lights"]``); al cargar el complemento
se convierte en :class:`LightsConfig` y queda en ``cfg.lights``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rkbx_practice.config import AppConfig, build_section


@dataclass
class LightsConfig:
    enabled: bool = False
    # Direcciones/nombres del ESP32: Wi-Fi de casa (mDNS) y, si no, su Wi-Fi propia.
    esp32_ip: str | list = field(default_factory=lambda: ["rkbx-luces.local", "192.168.4.1"])
    esp32_port: int = 4210
    latency_compensation_ms: int = 0
    # Intensidad máxima de las luces (0-100 %; pedido del usuario: en sitios muy oscuros mucha luz
    # molesta). El ESP32 la aplica con curva perceptiva y la guarda; se cambia en el módulo Luces.
    brightness: int = 100
    # Intensidad de los destellos (flash, strobe y golpe del drop), 0-100 %; pedido del usuario:
    # que puedan lucir más que la intensidad máxima general (nunca quedan por debajo de ella).
    # Un evento o regla puede llevar su propia intensidad con el parámetro «boost» (%).
    flash_brightness: int = 100
    # Umbrales de la detección de golpes sueltos (vacío = los de structure.HIT_DEFAULTS). Los
    # guarda `lights hits <tema> --learn` a partir de los golpes marcados a mano.
    hit_detection: dict = field(default_factory=dict)
    events_dir: str = "data/lights"
    simulator_port: int = 4211        # UDP del simulador (127.0.0.1)
    simulator_http_port: int = 8765   # página http://127.0.0.1:8765/
    simulator_leds: int = 60          # (obsoleto: se usa layout)
    # Montaje: 3 tiras con 3 secciones cada una = 9 zonas (tira 1 → zonas 1-3, tira 2 → 4-6…).
    # Montaje (ventana «Mis tiras…»): por tira, sus píxeles, partes (segmentos) y pin del ESP32.
    layout: dict = field(default_factory=lambda: {"strips": [{"leds": 14, "segments": 3, "pin": p}
                                                             for p in (25, 26, 27)]})
    send_to_simulator: bool = False   # además del ESP32, enviar al simulador local
    # Catálogo de efectos del ESP32 con sus parámetros por defecto (cada uno los suyos).
    # "live" = BPM real del deck al enviar; "until_next" = hasta la siguiente sección.
    effects: dict[str, dict] = field(default_factory=lambda: {
        "color": {"color": "azul"},
        "pulse": {"color": "morado", "bpm": "live"},
        "breathe": {"color": "azul", "period_ms": 4000},
        "build": {"color": "blanco", "dur_ms": 8000},
        "prebuild": {"color": "azul", "dur_ms": 16000},
        "flash": {"color": "blanco", "dur_ms": 200},
        "strobe": {"dur_ms": 1000, "hz": 12},
        "rainbow": {"dur_ms": 4000},
        "alternate": {"color": "morado", "color2": "azul", "bpm": "live"},
        "wave": {"color": "azul", "color2": "morado", "bpm": "live", "beats": 4},
        "twinkle": {"color": "azul", "color2": "morado", "density": 0.15, "bpm": "live"},
        "chase": {"color": "naranja", "bpm": "live", "beats": 1},
        "off": {},
    })
    # Efecto por papel musical (intro, groove, peak, breakdown, buildup, drop, outro) y momentos
    # especiales (drop_hit, pre_drop). Lo que no se ponga aquí usa los valores por defecto de
    # lights/show.py (DEFAULT_RULES).
    rules: dict[str, dict] = field(default_factory=dict)
    # Efecto básico mientras suena un tema sin eventos cargados (hasta que se cargan, o si no tiene).
    fallback: dict = field(default_factory=lambda: {
        "fx": "wave", "params": {"color": "azul", "color2": "morado", "bpm": "live", "beats": 4}})
    # Reposo: ningún deck suena (faders abajo) o el deck que manda está vacío.
    idle: dict = field(default_factory=lambda: {
        "fx": "twinkle", "params": {"color": "blanco", "color2": "azul", "density": 0.06}})


def ensure_config(cfg: AppConfig) -> "LightsConfig":
    """Crea ``cfg.lights`` a partir de la sección «lights» (una sola vez)."""
    lc = getattr(cfg, "lights", None)
    if not isinstance(lc, LightsConfig):
        lc = build_section(LightsConfig, cfg.extra.get("lights") or {}, "lights")
        cfg.lights = lc
    return lc
