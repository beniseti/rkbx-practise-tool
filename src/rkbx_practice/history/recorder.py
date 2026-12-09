"""Grabación de sesiones y guardado en `history/` (un JSON por sesión).

La grabación empieza y termina con el botón de la app (no el REC de Rekordbox).
"""

from __future__ import annotations

import dataclasses
import json
import logging
import threading
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from ..config import SessionConfig
from ..events import (BassSwap, BeatFxEvent, ColorFxEvent, CutBurst, LiveEvent, LoopEvent,
                      TrackLoaded, TransitionEvent)
from ..library.memory_library import InMemoryLibrary
from ..session.compatibility import transition
from .mixer_log import MixerLog

log = logging.getLogger(__name__)

FORMAT_VERSION = 1


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="milliseconds") if dt else None


class SessionRecorder:
    def __init__(self, history_dir: str | Path, library: InMemoryLibrary | None,
                 settings: SessionConfig, decks: int = 2):
        self.dir = Path(history_dir)
        self.library = library
        self.settings = settings
        self.decks = decks
        self._lock = threading.Lock()
        self._data: dict | None = None
        self.stem: str | None = None    # nombre base de los archivos de la sesión en curso
        self.mixer: MixerLog | None = None  # faders y EQ en el tiempo (revisión de mezclas)

    def _reserve_stem(self, started: datetime) -> str:
        """`session-AAAAMMDD-HHMMSS[-n]` libre (para el .json, el audio y la forma de onda)."""
        base = f"session-{started.strftime('%Y%m%d-%H%M%S')}"
        stem, n = base, 1
        while self.dir.exists() and any(self.dir.glob(f"{stem}.*")):
            n += 1
            stem = f"{base}-{n}"
        return stem

    @property
    def recording(self) -> bool:
        return self._data is not None

    @property
    def elapsed_s(self) -> float:
        """Segundos desde que empezó la grabación en curso (0 si no se graba)."""
        with self._lock:
            if self._data is None:
                return 0.0
            started = datetime.fromisoformat(self._data["started_at"])
        return (datetime.now() - started).total_seconds()

    def start(self, source_name: str | None, extra_settings: dict | None = None) -> str:
        """Empieza a grabar. Devuelve el nombre base de los archivos de la sesión."""
        now = datetime.now()
        with self._lock:
            self.stem = self._reserve_stem(now)
            self.mixer = MixerLog(self.decks, now)
            self._data = {
                "format_version": FORMAT_VERSION,
                "started_at": _iso(now),
                "ended_at": None,
                "source": source_name,
                "settings": {**asdict(self.settings), "decks": self.decks, **(extra_settings or {})},
                "tracks": [],
                "transitions": [],
                "fader_cuts": [],
                "bass_swaps": [],
                "loops": [],
                "beat_fx": [],
                "color_fx": [],
                "audio": None,
            }
        return self.stem

    def stop(self, pending_events: list[LiveEvent] | None = None, audio: dict | None = None,
             ended_at: datetime | None = None) -> Path | None:
        """Guarda la sesión. Con `ended_at` (parada automática por silencio) la sesión acaba ahí y
        se quitan los eventos posteriores, que ya no tienen audio."""
        if pending_events:
            self.handle(pending_events)
        with self._lock:
            if self._data is None:
                return None
            data, self._data = self._data, None
            stem, self.stem = self.stem, None
            mixer, self.mixer = self.mixer, None
        data["ended_at"] = _iso(ended_at or datetime.now())
        if ended_at is not None:
            _cut_after(data, _iso(ended_at))
            if mixer is not None:
                mixer.cut_after((ended_at - mixer.started).total_seconds())
        if audio is not None:
            data["audio"] = audio
        if stem is None:
            stem = self._reserve_stem(datetime.fromisoformat(data["started_at"]))
        if mixer is not None:
            mixer.waves = _track_waves(data.get("tracks") or [])
        data["mixer_file"] = self._save_mixer(mixer, stem)
        data["tracklist"] = build_tracklist(data)
        data["tracklist_file"] = self._save_tracklist(data["tracklist"], stem)
        return self._save(data, stem)

    def _save_tracklist(self, tracklist: list[dict], stem: str) -> str | None:
        if not tracklist:
            return None
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{stem}.tracklist.txt"
        try:
            path.write_text(tracklist_text(tracklist), encoding="utf-8")
        except OSError:
            log.exception("No se pudo guardar la tracklist")
            return None
        return path.name

    def sample(self, snapshot) -> None:
        """Guarda faders y EQ del momento (se llama con cada lectura en vivo)."""
        with self._lock:
            if self.mixer is not None:
                try:
                    self.mixer.add(snapshot)
                except Exception:  # noqa: BLE001
                    log.exception("No se pudo registrar el mezclador")

    def _save_mixer(self, mixer: MixerLog | None, stem: str) -> str | None:
        if mixer is None or not mixer.samples:
            return None
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{stem}.mix.json"
        try:
            path.write_text(json.dumps(mixer.to_dict(), separators=(",", ":")), encoding="utf-8")
        except OSError as exc:
            log.warning("No se pudo guardar el registro del mezclador: %s", exc)
            return None
        return path.name

    def counts(self) -> dict[str, int]:
        with self._lock:
            if self._data is None:
                return {}
            return {k: len(self._data[k]) for k in ("tracks", "transitions", "fader_cuts", "bass_swaps",
                                                    "loops", "beat_fx", "color_fx")}

    # ------------------------------------------------------------------
    def _track_info(self, track_id: str | None) -> dict:
        t = self.library.track(track_id) if (self.library and track_id) else None
        if t is None:
            return {"id": track_id, "title": None, "artist": None, "bpm": None, "camelot": None}
        return {"id": t.id, "title": t.title, "artist": t.artist, "bpm": t.bpm,
                "camelot": str(t.camelot) if t.camelot else None}

    def handle(self, events: list[LiveEvent]) -> None:
        with self._lock:
            if self._data is None:
                return
            for ev in events:
                try:
                    self._handle_one(ev)
                except Exception:  # noqa: BLE001
                    log.exception("No se pudo registrar el evento %r", ev)

    def _started_dt(self) -> datetime:
        return datetime.fromisoformat(self._data["started_at"])

    def _handle_one(self, ev: LiveEvent) -> None:
        d = self._data
        assert d is not None
        if isinstance(ev, TrackLoaded):
            info = self._track_info(ev.track_id)
            d["tracks"].append({"at": _iso(ev.at), "deck": ev.deck, **info,
                                "anlz_path": ev.track_path})
        elif isinstance(ev, TransitionEvent):
            out_t = self.library.track(ev.out_track_id) if (self.library and ev.out_track_id) else None
            in_t = self.library.track(ev.in_track_id) if (self.library and ev.in_track_id) else None
            compat = None
            if out_t is not None and in_t is not None:
                tr_info = transition(out_t, in_t, self.settings)
                compat = {
                    "compatible": tr_info.compatible,
                    "bpm_compatible": tr_info.bpm.compatible,
                    "bpm_diff_pct": round(tr_info.bpm.diff_pct, 2),
                    "tempo_multiplier": tr_info.bpm.multiplier,
                    "key_relation": tr_info.key.value if tr_info.key else None,
                }
            d["transitions"].append({
                "start": _iso(ev.start), "end": _iso(ev.end),
                "duration_s": round(ev.duration_s, 3),
                "out": {"deck": ev.out_deck, **self._track_info(ev.out_track_id),
                        "bpm_live": ev.out_bpm},
                "in": {"deck": ev.in_deck, **self._track_info(ev.in_track_id),
                       "bpm_live": ev.in_bpm},
                "compatibility": compat,
            })
        elif isinstance(ev, CutBurst):
            d["fader_cuts"].append({
                "at": _iso(ev.start), "deck": ev.deck, "track_id": ev.track_id, "count": ev.count,
                "cuts": [{"at": _iso(c.at), "duration_ms": round(c.duration_s * 1000, 1),
                          "on_beat": c.on_beat,
                          "beat_offset_ms": None if c.beat_offset_ms is None else round(c.beat_offset_ms, 1)}
                         for c in ev.cuts],
            })
        elif isinstance(ev, BassSwap):
            d["bass_swaps"].append({
                "at": _iso(ev.at), "from_deck": ev.from_deck, "to_deck": ev.to_deck,
                "from_track_id": ev.from_track_id, "to_track_id": ev.to_track_id,
                "gap_beats": round(ev.gap_beats, 2), "on_bar": ev.on_bar, "on_phrase": ev.on_phrase,
            })
        if (isinstance(ev, (LoopEvent, BeatFxEvent, ColorFxEvent))
                and ev.start < self._started_dt() < ev.end):
            # ya estaba puesto al empezar a grabar (visto en real: Beat FX 15 s antes del inicio)
            cut = (self._started_dt() - ev.start).total_seconds()
            ev = dataclasses.replace(ev, start=self._started_dt(), t_start=ev.t_start + cut)
        if isinstance(ev, LoopEvent):
            d["loops"].append({
                "start": _iso(ev.start), "end": _iso(ev.end), "duration_s": round(ev.duration_s, 3),
                "deck": ev.deck, "track_id": ev.track_id, "beats": ev.beats,
                "lengths": list(ev.lengths), "repeats": ev.repeats,
            })
        elif isinstance(ev, BeatFxEvent):
            d["beat_fx"].append({
                "start": _iso(ev.start), "end": _iso(ev.end), "duration_s": round(ev.duration_s, 3),
                "fx": ev.fx, "beats": list(ev.beats), "channel": ev.channel, "deck": ev.deck,
                "deck_guessed": ev.deck_guessed, "track_id": ev.track_id,
                "level_max": None if ev.level_max is None else round(ev.level_max, 3),
            })
        elif isinstance(ev, ColorFxEvent):
            d["color_fx"].append({
                "start": _iso(ev.start), "end": _iso(ev.end), "duration_s": round(ev.duration_s, 3),
                "deck": ev.deck, "track_id": ev.track_id, "fx": ev.fx, "side": ev.side,
                "depth_max": ev.depth_max,
            })

    def discard(self) -> None:
        """Abandona la grabación en curso sin guardar nada y borra lo que ya hubiera escrito."""
        with self._lock:
            stem, self.stem = self.stem, None
            self._data, self.mixer = None, None
        if stem is not None:
            _delete_stem(self.dir, stem)

    def _save(self, data: dict, stem: str | None = None) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        stem = stem or self._reserve_stem(datetime.fromisoformat(data["started_at"]))
        path = self.dir / f"{stem}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        log.info("Sesión guardada en %s", path)
        return path


def _cut_after(data: dict, end_iso: str) -> None:
    """Quita los eventos que empiezan después de `end_iso` (las horas ISO se comparan como texto)."""
    data["tracks"] = [t for t in data["tracks"] if t["at"] <= end_iso]
    data["transitions"] = [t for t in data["transitions"] if t["start"] <= end_iso]
    data["fader_cuts"] = [c for c in data["fader_cuts"] if c["at"] <= end_iso]
    data["bass_swaps"] = [b for b in data["bass_swaps"] if b["at"] <= end_iso]
    for key in ("loops", "beat_fx", "color_fx"):
        data[key] = [x for x in data.get(key, []) if x["start"] <= end_iso]


def _track_waves(tracks: list[dict]) -> dict[str, dict]:
    """Onda de 3 bandas de cada tema cargado (para verla bajo su plato en la revisión)."""
    from ..library.waveform import read_waveform
    out: dict[str, dict] = {}
    for t in tracks:
        p = t.get("anlz_path")
        if not p or p in out:
            continue
        try:
            w = read_waveform(p)
        except Exception:  # noqa: BLE001
            log.exception("No se pudo leer la onda de %s", p)
            w = None
        if w is not None:
            out[p] = w
    return out


def list_sessions(history_dir: str | Path) -> list[Path]:
    # Solo los JSON de sesión (no `<sesión>.mix.json` del registro del mezclador).
    return sorted((p for p in Path(history_dir).glob("session-*.json") if "." not in p.stem), reverse=True)


def _fmt_ts(s: float) -> str:
    s = int(max(0, s))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def _name(info: dict) -> str | None:
    title = info.get("title")
    if not title:
        return None
    return f"{info['artist']} - {title}" if info.get("artist") else title


def build_tracklist(data: dict) -> list[dict]:
    """Tracklist con la hora de cada tema respecto al principio del audio (pedido del usuario:
    para publicar la mezcla en Mixcloud/SoundCloud). El primer tema empieza en 0:00 y cada
    transición marca la entrada del siguiente (al empezar la transición)."""
    audio = data.get("audio") or {}
    origin = audio.get("started_at") if audio.get("file") else None
    origin = datetime.fromisoformat(origin or data["started_at"])
    marks: list[tuple[float, dict]] = []
    trs = data.get("transitions") or []
    if trs:
        marks.append((0.0, trs[0]["out"]))
        for t in trs:
            marks.append(((datetime.fromisoformat(t["start"]) - origin).total_seconds(), t["in"]))
    elif data.get("tracks"):
        marks.append((0.0, data["tracks"][0]))
    out: list[dict] = []
    for sec, info in marks:
        name = _name(info)
        if name is None or (out and out[-1]["name"] == name):
            continue
        sec = max(0.0, sec)
        out.append({"t": round(sec, 1), "time": _fmt_ts(sec), "name": name})
    if out:
        out[0]["t"], out[0]["time"] = 0.0, _fmt_ts(0)
    return out


def tracklist_text(tracklist: list[dict]) -> str:
    return "".join(f"{e['time']} {e['name']}\n" for e in tracklist)


def _delete_stem(directory: Path, stem: str) -> list[Path]:
    removed = []
    if not directory.exists():
        return removed
    for p in directory.glob(f"{stem}.*"):
        try:
            p.unlink()
            removed.append(p)
        except OSError:
            log.exception("No se pudo borrar %s", p)
    return removed


def delete_session(path: str | Path) -> list[Path]:
    """Borra una sesión del histórico: su JSON, el audio, la forma de onda y el registro del mezclador."""
    path = Path(path)
    return _delete_stem(path.parent, path.stem)


def load_session(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def summarize(data: dict) -> str:
    """Resumen legible (en español) de una sesión grabada."""
    lines = [
        f"Sesión: {data.get('started_at')} → {data.get('ended_at')}",
        f"Origen: {data.get('source') or '—'}",
        f"Temas cargados: {len(data.get('tracks', []))}",
    ]
    audio = data.get("audio")
    if audio:
        if audio.get("file"):
            m, sec = divmod(int(audio.get("duration_s") or 0), 60)
            lines.insert(2, f"Audio: {audio['file']} ({m}:{sec:02d}, {audio.get('device') or '?'})"
                         + (" · parada automática por silencio" if audio.get("auto_stopped") else "")
                         + (f" · aviso: {audio['error']}" if audio.get("error") else ""))
        else:
            lines.insert(2, f"Audio: no se grabó ({audio.get('error') or 'sin datos'})")
    tl = data.get("tracklist")
    if tl:
        lines.append("Tracklist (para Mixcloud/SoundCloud):")
        lines.extend("  " + line for line in tracklist_text(tl).splitlines())
    for t in data.get("tracks", []):
        name = f"{t.get('artist') or ''} - {t.get('title') or t.get('id') or t.get('anlz_path')}"
        lines.append(f"  {t['at'][11:19]}  deck {t['deck']}  {name}  "
                     f"({t.get('bpm') or '?'} BPM, {t.get('camelot') or '?'})")
    trs = data.get("transitions", [])
    lines.append(f"Transiciones: {len(trs)}")
    for tr in trs:
        c = tr.get("compatibility") or {}
        ok = {True: "compatible", False: "NO compatible", None: "?"}[c.get("compatible")]
        lines.append(f"  {tr['start'][11:19]}  {tr['out']['deck']}→{tr['in']['deck']}  "
                     f"{tr['duration_s']:.1f} s  {tr['out'].get('camelot') or '?'}→"
                     f"{tr['in'].get('camelot') or '?'}  {ok}")
    cuts = data.get("fader_cuts", [])
    total = sum(c["count"] for c in cuts)
    on_beat = sum(1 for b in cuts for c in b["cuts"] if c.get("on_beat"))
    rated = sum(1 for b in cuts for c in b["cuts"] if c.get("on_beat") is not None)
    lines.append(f"Fader cuts: {len(cuts)} ráfagas, {total} cortes"
                 + (f", {on_beat}/{rated} a tiempo" if rated else ""))
    for b in cuts:
        marks = "".join({True: "✓", False: "✗", None: "·"}[c.get("on_beat")] for c in b["cuts"])
        offs = [c["beat_offset_ms"] for c in b["cuts"] if c.get("beat_offset_ms") is not None]
        avg = f"  desfase medio {sum(abs(o) for o in offs) / len(offs):.0f} ms" if offs else ""
        lines.append(f"  {b['at'][11:19]}  deck {b['deck']}  {b['count']} cortes  {marks}{avg}")
    swaps = data.get("bass_swaps", [])
    on_bar = sum(1 for s in swaps if s.get("on_bar"))
    on_phrase = sum(1 for s in swaps if s.get("on_phrase"))
    lines.append(f"Bass swaps: {len(swaps)} ({on_bar} en compás, {on_phrase} en frase)")
    yn = {True: "sí", False: "no", None: "?"}
    for sw in swaps:
        lines.append(f"  {sw['at'][11:19]}  {sw['from_deck']}→{sw['to_deck']}  "
                     f"separación {sw['gap_beats']:.1f} beats  compás: {yn[sw.get('on_bar')]}  "
                     f"frase: {yn[sw.get('on_phrase')]}")
    loops = data.get("loops", [])
    if loops:
        lines.append(f"Loops: {len(loops)}")
        for lp in loops:
            lens = " → ".join(_fmt_beats(b) for b in lp.get("lengths") or [lp.get("beats")])
            lines.append(f"  {lp['start'][11:19]}  deck {lp['deck']}  {lens} beats  "
                         f"{lp.get('repeats', '?')} vueltas  {lp['duration_s']:.1f} s")
    bfx = data.get("beat_fx", [])
    if bfx:
        lines.append(f"Beat FX: {len(bfx)}")
        for fx in bfx:
            beats = ", ".join(fx.get("beats") or []) or "?"
            lvl = f"  nivel máx. {round(fx['level_max'] * 100)} %" if fx.get("level_max") is not None else ""
            lines.append(f"  {fx['start'][11:19]}  {fx.get('fx') or '?'}  beat {beats}  "
                         f"canal {fx.get('channel') or '?'}  {fx['duration_s']:.1f} s{lvl}")
    cfx = data.get("color_fx", [])
    if cfx:
        lines.append(f"Color FX: {len(cfx)}")
        side = {"low": "izquierda", "high": "derecha"}
        for fx in cfx:
            lines.append(f"  {fx['start'][11:19]}  deck {fx['deck']}  {fx.get('fx') or '?'}  "
                         f"{side.get(fx.get('side'), '?')} {round(fx.get('depth_max', 0) * 100)} %  "
                         f"{fx['duration_s']:.1f} s")
    return "\n".join(lines)


def _fmt_beats(b) -> str:
    """0.5 → 1/2, 0.25 → 1/4, 4.0 → 4."""
    try:
        b = float(b)
    except (TypeError, ValueError):
        return "?"
    if 0 < b < 1:
        inv = 1 / b
        if abs(inv - round(inv)) < 1e-6:
            return f"1/{int(round(inv))}"
    return f"{b:g}"
