"""Genera `rkbx_cloud/web/demo_sessions.json` para la demo de la landing con el motor real de
sesiones de la app y su biblioteca de ejemplo (`data/demo_library.json`).

    python cloud/tools/make_landing_demo.py      (desde la raíz del repositorio)
"""

from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from rkbx_practice.config import SessionConfig  # noqa: E402
from rkbx_practice.library.camelot import ALLOWED_RELATIONS  # noqa: E402
from rkbx_practice.library.memory_library import InMemoryLibrary  # noqa: E402
from rkbx_practice.session import generate_session  # noqa: E402

PLAYLISTS = ("Warmup", "Peak")
TOLERANCES = (2, 4, 6, 8)
STRICTNESS = ("strict", "moderate", "relaxed")
SHOW = 8          # temas que enseña la demo


def run(tracks, tol, camelot, strictness, half_double=False):
    """Sesión con el motor real. Los saltos que el motor marca como incompatibles se enseñan como
    avisos (decisión del usuario: se pueden hacer, pero hay que avisar del cambio de tonalidad o
    de un cambio de BPM grande)."""
    s = copy.deepcopy(SessionConfig())
    s.bpm_tolerance_pct, s.camelot_enabled, s.camelot_strictness = float(tol), camelot, strictness
    s.allow_half_double_tempo = half_double
    s.variety, s.wildcard_probability = 0.0, 0.0
    gen = generate_session(tracks, s, rng=random.Random(1))
    out, warnings = [], 0
    prev = None
    for e in gen.entries[:SHOW]:
        t, tr = e.track, e.from_previous
        item = {"title": t.title, "artist": t.artist, "bpm": round(t.bpm, 1),
                "key": str(t.camelot) if t.camelot else None}
        if tr is not None:
            key_ok = not camelot or (tr.key is not None and tr.key in ALLOWED_RELATIONS[strictness])
            item.update({
                "rel": tr.key.label_es if tr.key else None,
                "from_key": str(prev.camelot) if prev and prev.camelot else None,
                "diff": round(tr.bpm.diff_pct, 1), "mult": tr.bpm.multiplier,
                "bpm_warn": not tr.bpm.compatible, "key_warn": not key_ok,
            })
        out.append(item)
        prev = t
    for e in gen.entries[1:]:
        if not e.from_previous.compatible:
            warnings += 1
    return {"tracks": out, "total": len(gen.entries), "warnings": warnings, "excluded": len(gen.excluded)}


def main() -> None:
    lib = InMemoryLibrary.load_json(ROOT / "data" / "demo_library.json")
    data = {"default": {"tolerance": 4, "camelot": True, "strictness": "moderate", "half_double": False},
            "playlists": {}}
    for name in PLAYLISTS:
        node = next(n for n in lib._nodes.values() if n.name == name)
        tracks = lib.tracks_of(node.id)
        res = {}
        for hd in (0, 1):
            for tol in TOLERANCES:
                for st in STRICTNESS:
                    res[f"{tol}|{st}|{hd}"] = run(tracks, tol, True, st, bool(hd))
                res[f"{tol}|off|{hd}"] = run(tracks, tol, False, "moderate", bool(hd))
        data["playlists"][name] = res
    out = ROOT / "cloud" / "rkbx_cloud" / "web" / "demo_sessions.json"
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
