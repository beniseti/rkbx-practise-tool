"""Offsets de Rekordbox bajados de GitHub (decisión del usuario: el servidor los coge solo del
repositorio público, sin reconstruir la imagen).

Cada `OFFSETS_SYNC_MINUTES` se lista `OFFSETS_GITHUB_PATH` de `OFFSETS_GITHUB_REPO` en la rama
`OFFSETS_GITHUB_REF` (API pública de GitHub, sin token) y se bajan los `<versión>.json` y
`signatures.json` que hayan cambiado (por su `sha`). Un archivo nuevo **sustituye entero** al
anterior (decisión del usuario). Los que se quitan de GitHub se borran solo si los trajo esta
sincronización (`.github-sync.json` guarda nombre → sha); los que venían en la imagen se quedan.
Nunca se bajan los `*.candidates.json` (pueden pesar decenas de MB) ni nada que no sea JSON válido.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

OFFSET_NAME = re.compile(r"^(\d+(?:\.\d+){1,3}|signatures)\.json$")
MANIFEST = ".github-sync.json"
MAX_BYTES = 2_000_000
API = "https://api.github.com"

Fetch = Callable[[str], bytes]


def _fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "MixReplay-server",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as resp:              # noqa: S310 (URL fija)
        data = resp.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("archivo demasiado grande")
    return data


def listing_url(repo: str, path: str, ref: str) -> str:
    return (f"{API}/repos/{repo}/contents/{urllib.parse.quote(path.strip('/'))}"
            f"?ref={urllib.parse.quote(ref)}")


def _valid(name: str, data) -> bool:
    if not isinstance(data, dict):
        return False
    if name == "signatures.json":
        return True
    return str(data.get("version")) == name[:-5] and isinstance(data.get("decks"), dict)


def _write(path: Path, raw: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(raw)
    tmp.replace(path)


def sync(settings, fetch: Fetch | None = None) -> dict:
    """Una pasada. Devuelve {"updated": [...], "removed": [...], "errors": [...]}."""
    fetch = fetch or _fetch
    out: dict = {"updated": [], "removed": [], "errors": []}
    repo = (settings.offsets_github_repo or "").strip()
    if not repo:
        return out
    d = Path(settings.offsets_dir)
    try:
        d.mkdir(parents=True, exist_ok=True)
        manifest = json.loads((d / MANIFEST).read_text(encoding="utf-8")) if (d / MANIFEST).is_file() else {}
        if not isinstance(manifest, dict):
            manifest = {}
        items = json.loads(fetch(listing_url(repo, settings.offsets_github_path, settings.offsets_github_ref)))
    except (OSError, ValueError, urllib.error.URLError) as exc:
        out["errors"].append(f"lista: {exc}")
        return out
    if not isinstance(items, list):
        out["errors"].append("lista: respuesta inesperada")
        return out

    remote: dict[str, dict] = {}
    for it in items:
        if isinstance(it, dict) and it.get("type") == "file" and OFFSET_NAME.match(str(it.get("name", ""))):
            remote[it["name"]] = it
    for name, it in sorted(remote.items()):
        if manifest.get(name) == it.get("sha") and (d / name).is_file():
            continue
        url = it.get("download_url") or ""
        if not url.startswith("https://raw.githubusercontent.com/"):
            out["errors"].append(f"{name}: dirección de descarga inesperada")
            continue
        try:
            raw = fetch(url)
            if not _valid(name, json.loads(raw.decode("utf-8"))):
                raise ValueError("no es una tabla de offsets de esa versión")
            _write(d / name, raw)
        except (OSError, ValueError, urllib.error.URLError) as exc:
            out["errors"].append(f"{name}: {exc}")
            continue
        manifest[name] = it.get("sha")
        out["updated"].append(name)
    for name in [n for n in manifest if n not in remote]:
        try:
            (d / name).unlink(missing_ok=True)
        except OSError as exc:
            out["errors"].append(f"{name}: {exc}")
            continue
        manifest.pop(name, None)
        out["removed"].append(name)
    try:
        _write(d / MANIFEST, json.dumps(manifest, indent=1).encode("utf-8"))
    except OSError as exc:
        out["errors"].append(f"manifiesto: {exc}")
    if out["updated"] or out["removed"] or out["errors"]:
        log.info("Offsets de GitHub: %s", out)
    return out
