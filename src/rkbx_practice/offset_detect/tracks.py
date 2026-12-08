"""Set fijo de temas para calibrar (pedido del usuario, diciembre 2026).

El usuario elige una vez 2 o 3 temas de su biblioteca (BPM fijo y distintos entre sí) y el
asistente los nombra en cada paso («Carga «Tema» en el deck 1»). Como se sabe su BPM (de
master.db) y su ruta de análisis, el asistente:

- busca el BPM con el valor exacto de cada tema a pitch 0 % (no hay que escribirlo) y comprueba
  que la dirección sigue al pitch moviéndolo (sin escribir el valor nuevo);
- reconoce la ruta del tema por su ruta ANLZ exacta, así la del tema anterior se descarta sola.

La posición se sigue escribiendo (no depende del tema). Se guarda en
``rekordbox.calibration_tracks`` de ``config.local.json`` (título, artista, BPM, clave ANLZ e ID),
así también lo usa la línea de órdenes sin abrir master.db.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from ..library.anlz_path import normalize_anlz_key

MIN_TRACKS = 2
MAX_TRACKS = 3
MIN_BPM_GAP = 1.0          # BPM: con menos diferencia, un tema y otro no se distinguen bien


@dataclass(frozen=True)
class CalTrack:
    title: str
    artist: str = ""
    bpm: float = 0.0
    anlz: str = ""             # clave normalizada de la ruta ANLZ ("" = desconocida)
    id: str = ""

    @property
    def name(self) -> str:
        return f"«{self.title} — {self.artist}»" if self.artist else f"«{self.title}»"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data) -> "CalTrack | None":
        if not isinstance(data, dict) or not data.get("title"):
            return None
        try:
            bpm = float(data.get("bpm") or 0.0)
        except (TypeError, ValueError):
            return None
        return cls(title=str(data["title"]), artist=str(data.get("artist") or ""), bpm=bpm,
                   anlz=str(data.get("anlz") or ""), id=str(data.get("id") or ""))

    @classmethod
    def from_track(cls, track) -> "CalTrack":
        return cls(title=track.title, artist=track.artist or "", bpm=float(track.bpm or 0.0),
                   anlz=normalize_anlz_key(track.analysis_path) or "", id=str(track.id))

    def path_matches(self, text) -> bool:
        return bool(self.anlz) and isinstance(text, str) and normalize_anlz_key(text) == self.anlz


def problem(tracks: list[CalTrack]) -> str | None:
    """Por qué el set no sirve (None = sirve)."""
    if not MIN_TRACKS <= len(tracks) <= MAX_TRACKS:
        return f"Elige entre {MIN_TRACKS} y {MAX_TRACKS} temas."
    for t in tracks:
        if not 20.0 <= t.bpm <= 400.0:
            return f"{t.name} no tiene BPM (analízalo en Rekordbox)."
    bpms = sorted(t.bpm for t in tracks)
    if any(b - a < MIN_BPM_GAP for a, b in zip(bpms, bpms[1:])):
        return f"Los temas deben tener BPM distintos (al menos {MIN_BPM_GAP:g} BPM de diferencia)."
    return None


def from_config(items) -> list[CalTrack]:
    """Set guardado en la configuración; vacío si no hay o no sirve."""
    tracks = [t for t in (CalTrack.from_dict(x) for x in (items or [])) if t is not None]
    return tracks if tracks and problem(tracks) is None else []


class TrackSet:
    """Qué tema del set hay en cada deck, para nombrar el siguiente que hay que cargar."""

    def __init__(self, tracks: list[CalTrack]):
        self.tracks = list(tracks)
        self.loaded: dict[int, CalTrack | None] = {}

    @property
    def has_paths(self) -> bool:
        return all(t.anlz for t in self.tracks)

    def current(self, deck: int) -> CalTrack | None:
        return self.loaded.get(deck)

    def forget(self, *decks: int) -> None:
        """Se cargó en el deck un tema cualquiera (paso sin set)."""
        for d in decks:
            self.loaded[d] = None

    def next(self, deck: int) -> CalTrack:
        """Un tema distinto del que hay en el deck y, si se puede, de los de los otros decks."""
        here = self.loaded.get(deck)
        others = {t for d, t in self.loaded.items() if d != deck and t is not None}
        for t in self.tracks:
            if t != here and t not in others:
                return t
        return next(t for t in self.tracks if t != here)

    def load(self, deck: int, track: CalTrack, extra: str = "") -> str:
        """Lo apunta como cargado y devuelve la instrucción."""
        self.loaded[deck] = track
        return f"Carga {track.name} en el deck {deck}{extra}"

    def describe(self) -> str:
        return ", ".join(f"{t.name} ({t.bpm:.2f} BPM)" for t in self.tracks)
