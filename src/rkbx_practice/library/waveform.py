"""Forma de onda de 3 bandas de un tema, sacada del análisis de Rekordbox (para la revisión).

Pedido del usuario: «ver el espectro de cada plato». La grabación solo tiene el audio mezclado,
así que la onda de cada deck sale del ANLZ del tema: `PWV7` (.2EX, 3 bandas: medios, agudos,
graves por columna, 150 columnas/s); si no hay, `PWV5` (.EXT, altura total) en las tres bandas.
Se reduce a `per_s` columnas por segundo (máximo de cada grupo) y se guarda en base64.
"""

from __future__ import annotations

import base64
import logging
from pathlib import Path

from .anlz import _sibling

log = logging.getLogger(__name__)

SOURCE_PER_S = 150


def _raw_entries(tag) -> bytes:
    content = getattr(tag, "content", None)
    for attr in ("entries", "data"):
        v = getattr(content, attr, None)
        if isinstance(v, (bytes, bytearray)):
            return bytes(v)
        if isinstance(v, list) and v and isinstance(v[0], int):
            return bytes(v)
    return b""


def bands_from_pwv7(raw: bytes) -> dict[str, bytes]:
    n = len(raw) // 3
    return {"mid": bytes(raw[3 * i] for i in range(n)), "high": bytes(raw[3 * i + 1] for i in range(n)),
            "low": bytes(raw[3 * i + 2] for i in range(n))}


def heights_from_pwv5(raw: bytes) -> bytes:
    return bytes(min(255, ((((raw[i] << 8) | raw[i + 1]) >> 2) & 0x1F) * 255 // 31)
                 for i in range(0, len(raw) - 1, 2))


def downsample(col: bytes, factor: int) -> bytes:
    if factor <= 1:
        return col
    return bytes(max(col[i:i + factor]) for i in range(0, len(col), factor))


def encode(bands: dict[str, bytes], per_s: int, source: str) -> dict:
    factor = max(1, round(SOURCE_PER_S / per_s))
    out = {"per_s": SOURCE_PER_S / factor, "source": source}
    for k in ("low", "mid", "high"):
        out[k] = base64.b64encode(downsample(bands[k], factor)).decode("ascii")
    return out


def read_waveform(anlz_path: str | Path, per_s: int = 50) -> dict | None:
    """Onda de 3 bandas del tema (dict listo para JSON) o None si no se puede leer."""
    try:
        from pyrekordbox.anlz import AnlzFile
    except ImportError:  # pragma: no cover
        return None
    path = Path(anlz_path)
    ex2 = _sibling(path, ".2EX")
    if ex2 is not None:
        try:
            raw = _raw_entries(AnlzFile.parse_file(ex2).get_tag("PWV7"))
            if raw:
                return encode(bands_from_pwv7(raw), per_s, "PWV7")
        except Exception as exc:  # noqa: BLE001
            log.debug("Sin PWV7 en %s: %s", ex2, exc)
    ext = _sibling(path, ".EXT")
    if ext is not None:
        try:
            raw = _raw_entries(AnlzFile.parse_file(ext).get_tag("PWV5"))
            if raw:
                h = heights_from_pwv5(raw)
                return encode({"low": h, "mid": h, "high": h}, per_s, "PWV5")
        except Exception as exc:  # noqa: BLE001
            log.debug("Sin PWV5 en %s: %s", ext, exc)
    return None
