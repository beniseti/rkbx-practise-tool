"""Duración de un FLAC leyendo solo su cabecera (STREAMINFO, primeros 42 bytes).

Así el servidor comprueba el límite de 3 h sin descargar ni descodificar el audio.
"""

from __future__ import annotations

from dataclasses import dataclass

HEADER_BYTES = 42


@dataclass
class FlacInfo:
    sample_rate: int
    channels: int
    bits_per_sample: int
    total_samples: int

    @property
    def duration_s(self) -> float | None:
        if not self.sample_rate or not self.total_samples:
            return None
        return self.total_samples / self.sample_rate


def parse_header(head: bytes) -> FlacInfo:
    if len(head) < HEADER_BYTES or head[:4] != b"fLaC":
        raise ValueError("no es un archivo FLAC")
    block_type = head[4] & 0x7F
    if block_type != 0:
        raise ValueError("FLAC sin STREAMINFO al principio")
    si = head[8:8 + 34]
    # bytes 10..17 de STREAMINFO: 20 bits frecuencia, 3 canales-1, 5 bits-1, 36 muestras totales
    x = int.from_bytes(si[10:18], "big")
    sample_rate = x >> 44
    channels = ((x >> 41) & 0x7) + 1
    bits = ((x >> 36) & 0x1F) + 1
    total = x & ((1 << 36) - 1)
    return FlacInfo(sample_rate, channels, bits, total)


def make_header(sample_rate: int, channels: int, bits: int, total_samples: int) -> bytes:
    """Cabecera mínima válida (para pruebas)."""
    si = bytearray(34)
    si[0:2] = (4096).to_bytes(2, "big")
    si[2:4] = (4096).to_bytes(2, "big")
    x = (sample_rate << 44) | ((channels - 1) << 41) | ((bits - 1) << 36) | total_samples
    si[10:18] = x.to_bytes(8, "big")
    return b"fLaC" + bytes([0x80, 0, 0, 34]) + bytes(si)
