"""El servidor baja solo los offsets de GitHub (sin red: GitHub simulado)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from rkbx_cloud import offsets_sync  # noqa: E402

RAW = "https://raw.githubusercontent.com/o/r/main/data/offsets/"


def table(version, chain="0x100"):
    return {"version": version, "decks": {"1": {"fader": {"chain": [chain], "type": "f64"}}}}


class FakeGitHub:
    def __init__(self):
        self.files: dict[str, tuple[str, bytes]] = {}     # nombre → (sha, contenido)
        self.calls: list[str] = []

    def put(self, name, data, sha):
        self.files[name] = (sha, json.dumps(data).encode() if not isinstance(data, bytes) else data)

    def __call__(self, url):
        self.calls.append(url)
        if url.startswith(offsets_sync.API):
            assert "/repos/o/r/contents/data/offsets?ref=main" in url
            return json.dumps([{"type": "file", "name": n, "sha": sha, "download_url": RAW + n}
                               for n, (sha, _) in self.files.items()]).encode()
        return self.files[url[len(RAW):]][1]


def settings(tmp_path):
    return SimpleNamespace(offsets_dir=str(tmp_path / "off"), offsets_github_repo="o/r",
                           offsets_github_ref="main", offsets_github_path="data/offsets")


def test_downloads_new_and_changed_replaces_whole(tmp_path):
    gh, s = FakeGitHub(), settings(tmp_path)
    gh.put("7.3.0.json", table("7.3.0"), "a1")
    gh.put("7.3.0.candidates.json", {"huge": True}, "c1")       # nunca se baja
    gh.put("README.md", b"hola", "r1")
    gh.put("_example.json", table("x"), "e1")
    res = offsets_sync.sync(s, fetch=gh)
    off = Path(s.offsets_dir)
    assert res["updated"] == ["7.3.0.json"] and not res["errors"]
    assert sorted(p.name for p in off.iterdir() if not p.name.startswith(".")) == ["7.3.0.json"]
    # Sin cambios: solo la lista
    gh.calls.clear()
    assert offsets_sync.sync(s, fetch=gh)["updated"] == [] and len(gh.calls) == 1
    # Cambia en GitHub: sustituye entero
    gh.put("7.3.0.json", {"version": "7.3.0", "decks": {"2": {}}}, "a2")
    assert offsets_sync.sync(s, fetch=gh)["updated"] == ["7.3.0.json"]
    assert json.loads((off / "7.3.0.json").read_text()) == {"version": "7.3.0", "decks": {"2": {}}}


def test_invalid_files_skipped_and_removed_only_if_synced(tmp_path):
    gh, s = FakeGitHub(), settings(tmp_path)
    off = Path(s.offsets_dir)
    off.mkdir()
    (off / "7.2.3.json").write_text(json.dumps(table("7.2.3")))  # vino en la imagen
    gh.put("7.3.0.json", table("7.3.1"), "a1")                     # versión que no cuadra
    gh.put("7.4.0.json", b"{roto", "b1")
    gh.put("7.5.0.json", table("7.5.0"), "c1")
    res = offsets_sync.sync(s, fetch=gh)
    assert res["updated"] == ["7.5.0.json"] and len(res["errors"]) == 2
    assert not (off / "7.3.0.json").exists() and not (off / "7.4.0.json").exists()
    # Se quita de GitHub: se borra lo que trajo la sincronización, no lo de la imagen
    gh.files.clear()
    res = offsets_sync.sync(s, fetch=gh)
    assert res["removed"] == ["7.5.0.json"] and (off / "7.2.3.json").exists()


def test_network_error_keeps_files(tmp_path):
    s = settings(tmp_path)
    off = Path(s.offsets_dir)
    off.mkdir()
    (off / "7.2.3.json").write_text("{}")

    def boom(url):
        raise OSError("sin red")
    res = offsets_sync.sync(s, fetch=boom)
    assert res["errors"] and (off / "7.2.3.json").exists()
