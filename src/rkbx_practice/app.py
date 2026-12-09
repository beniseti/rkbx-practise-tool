"""Controlador de la práctica: une biblioteca, sesión, bucle en vivo e histórico.

Lo usan la CLI y la ventana. Los eventos del bucle llegan en el hilo de
sondeo: el histórico los registra ahí mismo (tiene su propio cerrojo) y la
sesión se actualiza con :meth:`apply_events`, que la UI llama desde su hilo.
"""

from __future__ import annotations

import logging
import random
from typing import Callable

from .config import AppConfig, SessionConfig
from .events import LiveEvent, TrackLoaded
from .history import SessionRecorder
from .library.anlz import BeatGridCache
from .library.memory_library import InMemoryLibrary
from .library.models import NodeKind, Track
from .live import LivePipeline, LivePoller, SnapshotEnricher
from .live.poller import LiveListener
from .live.sources import DeckSource, MemorySource
from .session import PracticeSession, generate_session

log = logging.getLogger(__name__)


class PracticeController:
    def __init__(self, cfg: AppConfig, library: InMemoryLibrary,
                 source_factory: Callable[[], DeckSource] | None = None):
        self.cfg = cfg
        self.library = library
        self.source_factory = source_factory or (lambda: MemorySource(cfg))
        self.grids = BeatGridCache(library.share_dir)
        self.session: PracticeSession | None = None
        self.source_label: str | None = None
        self.recorder = SessionRecorder(cfg.resolve_path(cfg.history.dir), library,
                                        cfg.session, decks=cfg.rekordbox.decks)
        self.poller: LivePoller | None = None
        self.unknown_loads: list[TrackLoaded] = []
        self.audio = None     # AudioRecorder mientras se graba la sesión
        self._review = None   # servidor de la página de revisión
        # Complementos (p. ej. luces): cada uno se engancha aquí (ver addons.py)
        self.extensions: dict[str, object] = {}
        self.snapshot_hooks: list[Callable] = []     # se llaman con cada lectura en vivo
        self.live_start_hooks: list[Callable] = []   # al empezar la lectura en vivo
        from . import addons
        addons.call_all("attach", self)

    def __getattr__(self, name):
        """Atributos que aporta un complemento (p. ej. ``ctl.lights`` con el de luces)."""
        for ext in self.__dict__.get("extensions", {}).values():
            if name in getattr(ext, "provides", ()):
                return getattr(ext, name)
        raise AttributeError(name)

    def open_review(self) -> str:
        """Arranca (una vez) la página de revisión de sesiones y devuelve su URL."""
        from .review import ReviewServer
        if self._review is None:
            self._review = ReviewServer(self.cfg.resolve_path(self.cfg.history.dir),
                                        port=self.cfg.audio.review_http_port,
                                        language=self.cfg.ui.language)
            self._review.start()
        return self._review.url

    def use_demo_source(self, track_s: float = 30.0, blend_s: float = 8.0) -> None:
        """Sustituye la memoria de Rekordbox por la simulación (ver live/demo.py)."""
        from .live.demo import DemoSource

        def next_track():
            s = self.session
            if s is not None and s.suggestion is not None:
                return s.suggestion.track
            tracks = [t for t in self.library.all_tracks() if t.bpm and t.camelot]
            return tracks[0] if tracks else None

        self.source_factory = lambda: DemoSource(self.library, next_track, track_s, blend_s)

    # --- sesiones -----------------------------------------------------
    def node_label(self, node_id: str) -> str:
        parts = []
        node = self.library.node(node_id)
        while node is not None:
            parts.append(node.name)
            node = self.library.node(node.parent_id) if node.parent_id else None
        return "/".join(reversed(parts))

    def generate(self, node_id: str, settings: SessionConfig | None = None,
                 seed: int | None = None, loaded: Track | None = None,
                 loaded_deck: int | None = None) -> PracticeSession:
        """Genera la sesión. Si hay un tema `loaded` ya cargado en un deck, la sesión empieza
        desde él (se tacha si está en la lista) y la primera sugerencia es compatible con él."""
        settings = settings or self.cfg.session
        node = self.library.node(node_id)
        if node is None:
            raise KeyError(node_id)
        tracks = self.library.tracks_of(node_id)
        start = None
        if loaded is not None and loaded.bpm and loaded.camelot:
            start = next((t for t in tracks if t.id == loaded.id), None) or loaded
        gen = generate_session(tracks, settings, start=start, rng=random.Random(seed))
        self.session = PracticeSession.from_generated(self.node_label(node_id), gen, settings,
                                                      rng=random.Random(seed))
        if loaded is not None:
            self.session.track_loaded(loaded, deck=loaded_deck)
        self.source_label = self.session.source_name
        log.info("Sesión generada desde %s (%s): %d temas, %d excluidos",
                 self.source_label, "carpeta" if node.kind == NodeKind.FOLDER else "playlist",
                 len(gen.entries), len(gen.excluded))
        return self.session

    def apply_events(self, events: list[LiveEvent]) -> list[TrackLoaded]:
        """Aplica a la sesión los temas cargados. Devuelve los que no están en la biblioteca."""
        unknown = []
        for ev in events:
            if not isinstance(ev, TrackLoaded):
                continue
            track = self.library.track(ev.track_id) if ev.track_id else None
            if track is None:
                unknown.append(ev)
                continue
            if self.session is not None:
                self.session.track_loaded(track, deck=ev.deck, at=ev.at)
        self.unknown_loads += unknown
        return unknown

    # --- grabación ----------------------------------------------------
    def start_recording(self) -> None:
        settings = self.session.settings if self.session else self.cfg.session
        self.recorder.settings = settings
        extra = {"crossfader_enabled": self.cfg.mixer.crossfader_enabled}
        stem = self.recorder.start(self.source_label, extra)
        self.audio = None
        if self.cfg.audio.enabled:
            from .audio import AudioRecorder, extension
            directory = self.cfg.resolve_path(self.cfg.history.dir)
            directory.mkdir(parents=True, exist_ok=True)
            self.audio = AudioRecorder(self.cfg.audio)
            self.audio.start(directory / f"{stem}{extension(self.cfg.audio.format)}")

    def stop_recording(self):
        pending = self.poller.flush_pipeline() if self.poller else []
        audio_info, ended_at = None, None
        if self.audio is not None:
            audio_info = self.audio.stop()
            if (self.audio.auto_stopped or self.audio.limit_reached) and self.audio.ended_wall is not None:
                from datetime import datetime
                ended_at = datetime.fromtimestamp(self.audio.ended_wall)
        self.audio = None
        if self.cfg.history.require_audio and not (audio_info or {}).get("file"):
            # Pedido del usuario: sin audio no se guarda la sesión.
            self.recorder.discard()
            return None
        return self.recorder.stop(pending, audio=audio_info, ended_at=ended_at)

    @property
    def audio_auto_stopped(self) -> bool:
        """La grabación de audio se ha parado sola (silencio): hay que cerrar la sesión."""
        return self.audio is not None and self.audio.auto_stopped

    def _audio_running(self) -> bool:
        return self.audio is not None and not self.audio.error

    @property
    def recording_remaining_s(self) -> float | None:
        """Lo que queda hasta la duración máxima (3 h): del audio si se graba, si no del reloj."""
        limit = self.cfg.audio.max_duration_s
        if not self.recorder.recording or limit <= 0:
            return None
        if self._audio_running():
            return self.audio.remaining_s          # None mientras espera a que suene algo
        return max(0.0, limit - self.recorder.elapsed_s)

    @property
    def auto_stop_reason(self) -> str | None:
        """Hay que cerrar la sesión: "silence" (5 min sin sonido) o "limit" (duración máxima)."""
        if not self.recorder.recording:
            return None
        if self.audio is not None and self.audio.auto_stopped:
            return "silence"
        if self.audio is not None and self.audio.limit_reached:
            return "limit"
        if not self._audio_running() and self.cfg.audio.max_duration_s > 0 \
                and self.recorder.elapsed_s >= self.cfg.audio.max_duration_s:
            return "limit"
        return None

    # --- bucle en vivo ------------------------------------------------
    def start_live(self, listener: LiveListener) -> LivePoller:
        controller = self

        class _Tee:
            def on_status(self, s):
                listener.on_status(s)

            def on_snapshot(self, s):
                controller.recorder.sample(s)
                for hook in controller.snapshot_hooks:
                    try:
                        hook(s)
                    except Exception:  # noqa: BLE001  (un complemento nunca debe parar el bucle)
                        log.exception("Error en un complemento")
                listener.on_snapshot(s)

            def on_events(self, ev):
                controller.recorder.handle(ev)
                listener.on_events(ev)

        enricher = SnapshotEnricher(self.library, self.cfg.live.position_jump_tolerance_s,
                                    empty_without_bpm=self.cfg.live.empty_deck_without_bpm)
        pipeline = LivePipeline(self.cfg, grids=self.grids.get_nowait, prefetch=self.grids.prefetch)
        for hook in self.live_start_hooks:
            try:
                hook()
            except Exception:  # noqa: BLE001
                log.exception("Error en un complemento")
        self.poller = LivePoller(self.cfg, self.source_factory, enricher, pipeline, _Tee())
        self.poller.start()
        return self.poller

    def reconnect_live(self) -> None:
        """Vuelve a conectar con Rekordbox (recarga los offsets) sin parar el bucle en vivo."""
        if self.poller is not None:
            self.poller.reconnect()

    def stop_live(self) -> None:
        if self.poller is not None:
            self.poller.stop()
            self.poller = None
