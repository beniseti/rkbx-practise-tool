"""Detector de offsets para Rekordbox. El código está en `rkbx_practice.offset_detect` (lo usa también la
app instalada: Opciones → Calibrar Rekordbox…); esta carpeta se mantiene para `python -m tools.offset_detect`."""
import sys
from pathlib import Path

try:
    import rkbx_practice  # noqa: F401
except ImportError:          # sin `pip install -e .`: se usa src/ del proyecto
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
