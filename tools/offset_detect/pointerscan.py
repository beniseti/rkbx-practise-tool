"""Compatibilidad: el detector vive ahora en `rkbx_practice.offset_detect` (lo usa la app instalada)."""
import sys

from rkbx_practice.offset_detect import pointerscan as _mod

sys.modules[__name__] = _mod
