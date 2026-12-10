"""Gestor de luces: caché de archivos de eventos, generación automática y motor en directo.

El bucle en vivo solo consulta la caché (nunca el disco). Si un tema no tiene archivo de eventos,
se genera en segundo plano a partir del análisis de Rekordbox y las reglas de `lights.rules`.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from rkbx_practice.config import AppConfig
from rkbx_practice.library.anlz import BeatGridCache
from rkbx_practice.library.memory_library import InMemoryLibrary
from rkbx_practice.library.models import Track
from .analysis import TrackAnalysis, read_track_analysis
from .engine import LightsEngine
from .show import LightShow, ShowStore, generate_show
from .udp import UdpSender

log = logging.getLogger(__name__)


class LightsManager:
    def __init__(self, cfg: AppConfig, library: InMemoryLibrary, grids: BeatGridCache,
                 sender=None, analyzer=read_track_analysis):
        self.cfg = cfg
        self.library = library
        self.grids = grids
        self.store = ShowStore(cfg.resolve_path(cfg.lights.events_dir))
        self.analyzer = analyzer
        self._shows: dict[str, LightShow | None] = {}
        self._pending: set[str] = set()
        self.problems: dict[str, str] = {}   # track_id -> por qué no hay archivo de luces
        self._lock = threading.Lock()
        if sender is None:
            from .layout import controllers_from
            from .layout import controller_targets
            sender = UdpSender(cfg.lights.esp32_ip, cfg.lights.esp32_port,
                               groups=controller_targets(controllers_from(cfg.lights.layout,
                                                                          cfg.lights.esp32_ip)))
        self.sender = sender
        if cfg.lights.send_to_simulator and hasattr(self.sender, "add_target"):
            self.sender.add_target("127.0.0.1", cfg.lights.simulator_port)
        self.simulator = None
        self.external_simulator = False
        from .palette import palette_for

        def track_palette(tid):
            t = library.track(tid) if tid else None
            return palette_for(t.camelot_str if t and t.camelot else None, tid) if tid else None

        def schedule(delay_s: float, fn) -> None:
            timer = threading.Timer(delay_s, fn)   # envío en el milisegundo exacto del evento
            timer.daemon = True
            timer.start()

        self.engine = LightsEngine(
            cfg.lights, cfg.mixer, cfg.detection, shows=self.cached_show,
            grids=grids.get_nowait, send=self.sender.send,
            track_bpm=lambda tid: (library.track(tid).bpm if tid and library.track(tid) else None),
            track_palette=track_palette, schedule=schedule,
            poll_s=cfg.live.poll_interval_ms / 1000.0)

    # --- análisis y archivos ----------------------------------------
    def anlz_path(self, track: Track) -> str | None:
        if not track.analysis_path:
            return None
        share = self.library.share_dir
        return str(share / track.analysis_path.lstrip("/\\")) if share else track.analysis_path

    def analyze(self, track: Track) -> TrackAnalysis | None:
        path = self.anlz_path(track)
        analysis = self.analyzer(path) if path else None
        if analysis is not None and self.cfg.lights.hit_detection:
            from .structure import detect_hits
            analysis.hits = detect_hits(analysis, self.cfg.lights.hit_detection)
        return analysis

    def generate(self, track: Track, analysis: TrackAnalysis | None = None) -> LightShow | None:
        analysis = analysis or self.analyze(track)
        if analysis is None:
            return None
        from .palette import palette_for
        return generate_show(track.id, track.display, analysis, self.cfg.lights.rules,
                             palette_for(track.camelot_str if track.camelot else None, track.id))

    def regenerate(self, track: Track, analysis: TrackAnalysis | None = None,
                   old: LightShow | None = None) -> LightShow | None:
        """Vuelve a generar desde el análisis conservando los eventos hechos a mano (de `old` o,
        si no se da, del archivo guardado). No guarda."""
        if old is None:
            old = self.store.load(track.id)
        show = self.generate(track, analysis)
        return show.keep_manual_from(old) if show is not None else None

    def load_or_generate(self, track: Track, save: bool = True) -> LightShow | None:
        show = self.store.load(track.id)
        old = None
        if show is not None and show.outdated:
            log.info("Luces: regenerando %s (archivo de una versión anterior; se conservan los eventos "
                     "a mano)", track.display)
            old, show = show, None
            self.store.backup(old)                  # por si había eventos generados cambiados a mano
        if show is None:
            show = self.regenerate(track, old=old) if old is not None else self.generate(track)
            if show is not None and save:
                self.store.save(show)
            if show is None:
                path = self.anlz_path(track)
                self.problems[track.id] = (
                    "el tema no tiene ruta de análisis en master.db" if not path else
                    f"no se pudo leer el análisis de Rekordbox ({path})")
                log.warning("Luces: %s: %s", track.display, self.problems[track.id])
        with self._lock:
            self._shows[track.id] = show
        return show

    def save(self, show: LightShow) -> Path:
        path = self.store.save(show)
        with self._lock:
            self._shows[show.track_id] = show
        return path

    # --- montaje (tiras, píxeles, segmentos) ---------------------------
    @property
    def layout(self):
        from .layout import normalize_layout
        return normalize_layout(self.cfg.lights.layout)

    @property
    def stage(self) -> tuple[float, float]:
        from .layout import stage_size
        return stage_size(self.cfg.lights.layout)

    @property
    def objects(self):
        """Cabina del DJ y altavoces del escenario (solo para ver; no cambian los efectos)."""
        from .layout import stage_objects
        return stage_objects(self.cfg.lights.layout)

    @property
    def controllers(self):
        """Placas ESP32 (al menos una: la de `lights.esp32_ip`)."""
        from .layout import controllers_from
        return controllers_from(self.cfg.lights.layout, self.cfg.lights.esp32_ip)

    def send_layout(self) -> bool:
        """Envía el montaje a cada placa (sus tiras y la numeración común de zonas) y el montaje
        completo al simulador. Cada placa lo guarda y lo aplica sin reiniciar."""
        from .layout import board_commands, layout_command
        try:
            strips, stage, boards = self.layout, self.stage, len(self.controllers)
            if boards <= 1 or not hasattr(self.sender, "groups"):
                return bool(self.sender.send(layout_command(strips, stage)))
            ok = False
            for board, cmd in board_commands(strips, stage, boards):
                ok = bool(self.sender.send(cmd, group=board)) or ok
            self.sender.send(layout_command(strips, stage), group="extra")   # simulador: todo
            return ok
        except Exception:  # noqa: BLE001
            log.exception("No se pudo enviar el montaje")
            return False

    def send_brightness(self) -> bool:
        """Envía la intensidad máxima (%) y la de los destellos al ESP32 y al simulador."""
        from .commands import LightCommand
        level = max(0, min(100, int(self.cfg.lights.brightness)))
        flash = max(0, min(100, int(self.cfg.lights.flash_brightness)))
        try:
            return bool(self.sender.send(LightCommand("brightness", {"level": level, "flash": flash})))
        except Exception:  # noqa: BLE001
            log.exception("No se pudo enviar la intensidad")
            return False

    def set_brightness(self, level: int, save: bool = True) -> bool:
        """Cambia la intensidad máxima (0-100 %): la envía y, si `save`, la guarda (config.local.json)."""
        from rkbx_practice.config import save_value
        self.cfg.lights.brightness = max(0, min(100, int(level)))
        if save and self.cfg.source_path is not None:
            save_value(self.cfg.source_path, ["lights", "brightness"], self.cfg.lights.brightness)
        return self.send_brightness()

    def set_flash_brightness(self, level: int, save: bool = True) -> bool:
        """Cambia la intensidad de los destellos (flash, strobe, golpe del drop), 0-100 %."""
        from rkbx_practice.config import save_value
        self.cfg.lights.flash_brightness = max(0, min(100, int(level)))
        if save and self.cfg.source_path is not None:
            save_value(self.cfg.source_path, ["lights", "flash_brightness"], self.cfg.lights.flash_brightness)
        return self.send_brightness()

    def set_layout(self, strips, save: bool = True, stage: tuple[float, float] | None = None,
                   controllers=None, objects=None) -> bool:
        """Cambia el montaje (y, si se dan, el tamaño de la sala y las placas): config (si `save`),
        simulador y placas ESP32."""
        from rkbx_practice.config import save_value
        from .layout import layout_to_config, needs_restart, normalize_layout
        controllers = list(controllers) if controllers is not None else self.controllers
        strips = normalize_layout(layout_to_config(strips, controllers=controllers))
        restart = needs_restart(self.layout, strips)
        objects = list(objects) if objects is not None else self.objects
        self.cfg.lights.layout = layout_to_config(strips, stage or self.stage, controllers, objects)
        if hasattr(self.sender, "set_groups"):
            from .layout import controller_targets
            self.sender.set_groups(controller_targets(controllers))
        if save and self.cfg.source_path is not None:
            save_value(self.cfg.source_path, ["lights", "layout"], self.cfg.lights.layout)
        if self.simulator is not None:
            self.simulator.layout = self.cfg.lights.layout
        ok = self.send_layout()
        # Al cambiar el montaje, el ESP32 (y el simulador) vacían las zonas y, si cambian pines o
        # el nº de tiras, el ESP32 se reinicia: hay que volver a mandar el efecto que toca ahora
        # (visto en real: una tira nueva no se encendía hasta el siguiente cambio de sección).
        self.engine.resync()
        if restart and self.engine.schedule is not None:
            for delay in (4.0, 8.0):             # cuando el ESP32 ya ha vuelto a la Wi-Fi
                self.engine.schedule(delay, self.engine.resync)
        return ok

    # --- simulador en el navegador -----------------------------------
    def start_simulator(self) -> str:
        """Arranca el simulador dentro de la app y envía también a él. Devuelve la URL."""
        from .simulator import LightSimulator
        lc = self.cfg.lights
        if self.simulator is None:
            sim = LightSimulator(udp_port=lc.simulator_port, http_port=lc.simulator_http_port,
                                 leds=lc.simulator_leds, effects=lc.effects, layout=lc.layout)
            try:
                sim.start()
            except OSError:
                # Puerto ocupado: ya hay un simulador abierto (p. ej. `lights simulate`). Antes esto
                # daba error y no se le enviaba nada; ahora se usa ese simulador.
                sim.stop()
                log.info("Simulador ya en marcha en el puerto %s: se usa ese", lc.simulator_port)
                if hasattr(self.sender, "add_target"):
                    self.sender.add_target("127.0.0.1", lc.simulator_port)
                self.external_simulator = True
                return f"http://127.0.0.1:{lc.simulator_http_port}/"
            self.simulator = sim
            sim.forward = self.forward_to_boards           # botones de prueba → también a las luces
            if hasattr(self.sender, "add_target"):
                self.sender.add_target("127.0.0.1", sim.udp_addr[1])
        return self.simulator.url

    def forward_to_boards(self, cmd: dict) -> bool:
        """Envía un comando (dict con «fx») solo a las placas, no al simulador (ya lo tiene)."""
        from .commands import LightCommand
        params = dict(cmd)
        fx = str(params.pop("fx", ""))
        if not fx:
            return False
        try:
            if hasattr(self.sender, "groups"):
                return bool(self.sender.send(LightCommand(fx, params), group="boards"))
            return bool(self.sender.send(LightCommand(fx, params)))
        except Exception:  # noqa: BLE001
            log.exception("No se pudo enviar a las luces")
            return False

    def stop_simulator(self) -> None:
        if self.simulator is not None:
            if hasattr(self.sender, "remove_target"):
                self.sender.remove_target("127.0.0.1", self.simulator.udp_addr[1])
            self.simulator.stop()
            self.simulator = None

    # --- para el bucle en vivo (sin bloquear) -------------------------
    def cached_show(self, track_id: str | None) -> LightShow | None:
        if not track_id:
            return None
        with self._lock:
            if track_id in self._shows:
                return self._shows[track_id]
            if track_id in self._pending:
                return None
            self._pending.add(track_id)
        track = self.library.track(track_id)

        def work() -> None:
            try:
                if track is not None:
                    self.load_or_generate(track)
            except Exception:  # noqa: BLE001
                log.exception("No se pudo preparar el archivo de luces de %s", track_id)
                with self._lock:
                    self._shows[track_id] = None
            finally:
                with self._lock:
                    self._pending.discard(track_id)

        threading.Thread(target=work, name="lights-show", daemon=True).start()
        return None
