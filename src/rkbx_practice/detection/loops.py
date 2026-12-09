"""Loops deducidos de la posición (decisión del usuario: sin buscar offsets nuevos).

Un loop es la posición volviendo atrás una y otra vez **desde el mismo punto (fin del loop) al
mismo punto (inicio)**. Un salto suelto (hot cue, arrastre) no es un loop; tampoco varios saltos
a un mismo hot cue desde sitios distintos (cue juggling): para contar como loop, dos saltos
seguidos tienen que salir del mismo sitio y llegar al mismo sitio (± `loop_position_tolerance_s`).

- Longitud en beats = tiempo real de una vuelta × BPM actual / 60, redondeada a 1/32…64 beats
  si está cerca (±12 %). Si se parte o se dobla el loop (mismo inicio, otra longitud), se
  guarda la secuencia de longitudes.
- Empieza una vuelta antes del primer salto (cuando la posición pasó por el inicio del loop).
- Acaba cuando la posición pasa del fin del loop (salir del loop), cuando no vuelve a saltar en
  1,5 vueltas, cuando salta a otro sitio, se carga otro tema o el deck se vacía.

Límite conocido: loops de menos de ~3 sondeos (1/16 de beat o menos) no se ven; los de menos de
`loop_min_beats` (1/8) se descartan (visto en real: «loops» de 0,08 beats al tocar un cue).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..config import DetectionConfig
from ..events import LoopEvent
from ..state import LiveSnapshot

NICE_BEATS = tuple(2.0 ** k for k in range(-5, 7))      # 1/32 … 64
MIN_BACK_JUMP_S = 0.03


def nice_beats(beats: float) -> float:
    """Redondea a 1/32…64 beats si está cerca (±12 %); si no, a 2 decimales."""
    if beats <= 0:
        return round(beats, 2)
    best = min(NICE_BEATS, key=lambda b: abs(math.log(beats / b)))
    return best if abs(beats / best - 1) <= 0.12 else round(beats, 2)


@dataclass
class _Jump:
    t: float
    wall: datetime
    to: float          # posición a la que salta (inicio del loop)
    frm: float         # posición desde la que salta (≈ fin del loop)


@dataclass
class _Active:
    track_id: str | None
    start_pos: float
    end_pos: float
    t_start: float
    wall_start: datetime
    t_last_jump: float
    period: float
    lengths: list[float] = field(default_factory=list)
    repeats: int = 3          # vueltas (saltos + 1)


@dataclass
class _DeckState:
    track: str | None = None
    last_pos: float | None = None
    pending: _Jump | None = None
    active: _Active | None = None


class LoopDetector:
    def __init__(self, cfg: DetectionConfig):
        self.cfg = cfg
        self._decks: dict[int, _DeckState] = {}

    def _beats(self, period_s: float, bpm: float | None) -> float:
        bpm = bpm if bpm and bpm > 0 else self.cfg.default_bpm
        return nice_beats(period_s * bpm / 60.0)

    def _close(self, deck: int, st: _DeckState, t_end: float, wall_ref: tuple[float, datetime],
               out: list) -> None:
        a = st.active
        st.active = None
        if a is None:
            return
        if max(a.lengths) < getattr(self.cfg, "loop_min_beats", 0.125):
            return      # vueltas de 1/12 de beat al cargar o tocar un cue: temblor, no un loop
        t_end = max(t_end, a.t_last_jump)
        wall_end = wall_ref[1] - timedelta(seconds=wall_ref[0] - t_end)
        out.append(LoopEvent(deck=deck, track_id=a.track_id, start=a.wall_start, end=wall_end,
                             t_start=a.t_start, t_end=t_end, lengths=tuple(a.lengths),
                             repeats=a.repeats))

    def update(self, snap: LiveSnapshot) -> list[LoopEvent]:
        out: list[LoopEvent] = []
        tol = self.cfg.loop_position_tolerance_s
        ref = (snap.t, snap.wall)
        for d in snap.decks:
            st = self._decks.setdefault(d.deck, _DeckState())
            track = d.track_path or d.track_id    # la ruta llega antes que el ID resuelto
            pos = d.position_s
            if track != st.track or pos is None:
                self._close(d.deck, st, snap.t, ref, out)
                st.track, st.last_pos, st.pending = track, pos, None
                continue
            a = st.active
            last = st.last_pos
            st.last_pos = pos
            if last is None or d.playing is False:
                continue                               # parado: el loop sigue (pausa)
            back = last - pos
            if back > MIN_BACK_JUMP_S:
                jump = _Jump(snap.t, snap.wall, pos, last)
                if a is not None and abs(pos - a.start_pos) <= tol:
                    # Otra vuelta del loop activo (quizá con otra longitud: ½X / 2X)
                    period = snap.t - a.t_last_jump
                    a.t_last_jump, a.period = snap.t, period
                    a.end_pos = last
                    a.repeats += 1
                    beats = self._beats(period, d.bpm)
                    if beats != a.lengths[-1]:
                        a.lengths.append(beats)
                    continue
                if a is not None:                      # salta a otro sitio: se acabó el loop
                    self._close(d.deck, st, snap.t, ref, out)
                p = st.pending
                if (p is not None and abs(pos - p.to) <= tol and abs(last - p.frm) <= tol * 2
                        and 0 < snap.t - p.t <= self.cfg.loop_max_period_s):
                    period = snap.t - p.t
                    t_start = p.t - period
                    st.active = _Active(
                        track_id=d.track_id, start_pos=pos, end_pos=last, t_start=t_start,
                        wall_start=p.wall - timedelta(seconds=period), t_last_jump=snap.t,
                        period=period, lengths=[self._beats(period, d.bpm)], repeats=3)
                    st.pending = None
                else:
                    st.pending = jump
                continue
            if a is not None:
                if pos > a.end_pos + tol + 0.1:
                    # Salió del loop: la posición pasa del fin sin volver (salió al pasar por el fin)
                    self._close(d.deck, st, snap.t - (pos - a.end_pos), ref, out)
                elif snap.t - a.t_last_jump > a.period * 1.5 + 0.3:
                    self._close(d.deck, st, a.t_last_jump + a.period, ref, out)
            elif st.pending is not None and snap.t - st.pending.t > self.cfg.loop_max_period_s:
                st.pending = None
        return out

    def flush(self, snap: LiveSnapshot | None = None) -> list[LoopEvent]:
        out: list[LoopEvent] = []
        for n, st in self._decks.items():
            if st.active is not None:
                ref = (snap.t, snap.wall) if snap is not None else (
                    st.active.t_last_jump, st.active.wall_start
                    + timedelta(seconds=st.active.t_last_jump - st.active.t_start))
                self._close(n, st, ref[0], ref, out)
        return out
