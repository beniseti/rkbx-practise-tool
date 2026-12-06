"""Canalización en vivo: de una instantánea a eventos (carga de temas y detecciones)."""

from __future__ import annotations

from typing import Callable

from ..config import AppConfig
from ..detection import (BassSwapDetector, EffectsDetector, FaderCutDetector, LoopDetector,
                         TransitionDetector, build_frame)
from ..detection.frame import Frame
from ..events import LiveEvent, TrackLoaded
from ..library.anlz import BeatGrid
from ..state import LiveSnapshot

GridLookup = Callable[[str | None], BeatGrid | None]


class LivePipeline:
    def __init__(self, cfg: AppConfig, grids: GridLookup | None = None,
                 prefetch: Callable[[str | None], None] | None = None):
        self.cfg = cfg
        self.grids = grids
        self.prefetch = prefetch
        self.reset()

    def reset(self) -> None:
        """Al (re)conectar: el estado inicial de los decks no genera eventos de carga."""
        self._loaded: dict[int, str | None] | None = None
        self._pending: dict[int, tuple] = {}
        self.transitions = TransitionDetector(self.cfg.detection)
        self.cuts = FaderCutDetector(self.cfg.detection, self.grids)
        self.swaps = BassSwapDetector(self.cfg.detection, self.grids,
                                      self.cfg.detection.bass_swap_bar_tolerance_beats)
        self.loops = LoopDetector(self.cfg.detection)
        self.effects = EffectsDetector(self.cfg.detection)
        self.last_frame: Frame | None = None
        self.last_snapshot: LiveSnapshot | None = None

    def process(self, snap: LiveSnapshot) -> list[LiveEvent]:
        events: list[LiveEvent] = []
        current = {d.deck: (d.track_id or d.track_path) for d in snap.decks}
        debounce = self.cfg.live.load_debounce_ms / 1000.0
        if self._loaded is None:
            self._loaded = current
        else:
            # Una carga solo cuenta si la ruta lleva `load_debounce_ms` estable: mientras
            # Rekordbox carga un tema la memoria puede pasar por estados intermedios.
            for d in snap.decks:
                key = current[d.deck]
                if not key or key == self._loaded.get(d.deck):
                    self._pending.pop(d.deck, None)
                    continue
                pend = self._pending.get(d.deck)
                if pend is None or pend[0] != key:
                    self._pending[d.deck] = (key, snap.t, snap.wall)
                    pend = self._pending[d.deck]
                if snap.t - pend[1] >= debounce:
                    events.append(TrackLoaded(deck=d.deck, track_id=d.track_id,
                                              track_path=d.track_path, at=pend[2], t=pend[1]))
                    if self.prefetch is not None:
                        self.prefetch(d.track_path)
                    self._loaded[d.deck] = key
                    del self._pending[d.deck]
        frame = build_frame(snap, self.cfg.mixer)
        events += self.transitions.update(frame)
        events += self.cuts.update(frame)
        events += self.swaps.update(frame)
        events += self.loops.update(snap)
        events += self.effects.update(snap)
        self.last_frame = frame
        self.last_snapshot = snap
        return events

    def flush(self) -> list[LiveEvent]:
        """Cierra lo pendiente (al parar la grabación)."""
        events: list[LiveEvent] = []
        events += self.transitions.flush(self.last_frame)
        events += self.cuts.flush()
        events += self.loops.flush(self.last_snapshot)
        events += self.effects.flush()
        return events
