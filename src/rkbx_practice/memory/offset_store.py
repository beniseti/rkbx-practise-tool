"""De dónde salen los offsets de la versión de Rekordbox que está abierta (decisión del usuario:
firmas + comprobaciones + descarga + calibración en la app).

Orden al conectar:

1. **Archivo propio** `<versión>.json` (calibrado en la app o a mano) en la carpeta de offsets del
   usuario (`paths.user_offsets_dir()`) o en la del programa (`rekordbox.offsets_dir`).
2. **Descargado** del servidor (`rekordbox.offsets_url`; si no hay, `<cloud.url>/api/v1/offsets`):
   `<versión>.json`. Se guarda en la carpeta del usuario (`"_source": "download"`) y en cada conexión
   se vuelve a pedir, por si cambió en el servidor (que los baja de GitHub); sin red se usa la copia.
3. **Firmas** (`signatures.json`, local o descargado): se buscan en el código de `rekordbox.exe` las
   instrucciones que usan cada dato y de ahí sale su dirección en esta versión. El resultado se
   guarda como `<versión>.json` con `"_source": "signatures"`; un archivo así nunca tapa a uno
   descargado (se vuelve a intentar la descarga antes de usarlo).
4. Nada: modo limitado.

Nunca se usan los offsets de otra versión (CLAUDE.md §3). Todo lo que sale de 2 y 3 pasa además
por las comprobaciones de `validation.py` al conectar. Los fallos de red o de firmas se recuerdan
10 minutos para no repetirlos en cada reintento de conexión (cada 3 s en modo limitado).
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .offsets import OffsetsError, OffsetTable, normalize_version

log = logging.getLogger(__name__)

RETRY_AFTER_S = 600.0
_failed: dict[tuple[str, str], float] = {}


@dataclass
class FoundTable:
    table: OffsetTable
    source: str            # "local", "download" o "signatures"
    path: Path | None
    notes: list[str]

    @property
    def label(self) -> str:
        return {"local": "offsets propios", "download": "offsets descargados",
                "signatures": "offsets hallados con firmas"}.get(self.source, self.source)


def search_dirs(cfg) -> list[Path]:
    from ..paths import user_offsets_dir
    out: list[Path] = []
    for d in (user_offsets_dir(), cfg.resolve_path(cfg.rekordbox.offsets_dir)):
        d = Path(d)
        if d not in out:
            out.append(d)
    return out


def offsets_url(cfg) -> str | None:
    url = getattr(cfg.rekordbox, "offsets_url", None)
    if url:
        return url.rstrip("/")
    cloud = getattr(getattr(cfg, "cloud", None), "url", None)
    return f"{cloud.rstrip('/')}/api/v1/offsets" if cloud else None


def _recently_failed(kind: str, version: str) -> bool:
    t = _failed.get((kind, version))
    return t is not None and time.monotonic() - t < RETRY_AFTER_S


def _mark_failed(kind: str, version: str) -> None:
    _failed[(kind, version)] = time.monotonic()


def reset_failures() -> None:
    _failed.clear()


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.error("Archivo de offsets inválido %s: %s", path, exc)
        return None


def _local(cfg, version: str, want_source: str) -> tuple[OffsetTable, Path] | None:
    """`<versión>.json` local; `want_source` = "own" (no hechos con firmas) o "signatures"."""
    for d in search_dirs(cfg):
        path = d / f"{version}.json"
        if not path.is_file():
            continue
        data = _read_json(path)
        if data is None:
            continue
        is_sig = data.get("_source") == "signatures"
        if is_sig != (want_source == "signatures"):
            continue
        try:
            table = OffsetTable.from_dict(data, source=path)
        except (OffsetsError, ValueError) as exc:
            log.error("Archivo de offsets inválido %s: %s", path, exc)
            continue
        if table.version == version:
            return table, path
    return None


def _download(url: str, timeout: float = 5.0) -> dict | None:
    req = urllib.request.Request(url, headers={"User-Agent": "MixReplay", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:      # noqa: S310 (URL de config)
            return json.loads(resp.read(2_000_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            log.warning("Descarga de offsets %s: HTTP %s", url, exc.code)
    except (OSError, ValueError) as exc:
        log.warning("Descarga de offsets %s: %s", url, exc)
    return None


def _save(directory: Path, name: str, data: dict) -> Path | None:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return path
    except OSError as exc:
        log.warning("No se pudieron guardar los offsets en %s: %s", directory, exc)
        return None


def download_table(cfg, version: str, fetch=None) -> tuple[OffsetTable, Path | None] | None:
    fetch = fetch or _download
    base = offsets_url(cfg)
    if not base or not getattr(cfg.rekordbox, "download_offsets", True) or _recently_failed("download", version):
        return None
    data = fetch(f"{base}/{version}.json")
    if not data:
        _mark_failed("download", version)
        return None
    try:
        table = OffsetTable.from_dict(data)
    except (OffsetsError, ValueError) as exc:
        log.warning("Offsets descargados no válidos: %s", exc)
        _mark_failed("download", version)
        return None
    if table.version != version:
        _mark_failed("download", version)
        return None
    data = dict(data, _source="download")
    path = _save(search_dirs(cfg)[0], f"{version}.json", data)
    return OffsetTable.from_dict(data, source=path), path


def _signature_set(cfg, version: str, fetch):
    from .signatures import load_signatures
    for d in search_dirs(cfg):
        sigs = load_signatures(d)
        if sigs is not None and sigs.applies_to(version):
            return sigs
    base = offsets_url(cfg)
    if not base or not getattr(cfg.rekordbox, "download_offsets", True) or _recently_failed("sigdl", version):
        return None
    data = fetch(f"{base}/signatures.json")
    if not data:
        _mark_failed("sigdl", version)
        return None
    user_dir = search_dirs(cfg)[0]
    if _save(user_dir, "signatures.json", data) is None:
        return None
    sigs = load_signatures(user_dir)
    return sigs if sigs is not None and sigs.applies_to(version) else None


def resolve_with_signatures(cfg, version: str, mem, fetch=None) -> tuple[OffsetTable, Path | None, list[str]] | None:
    fetch = fetch or _download
    if not getattr(cfg.rekordbox, "use_signatures", True) or mem is None or _recently_failed("sig", version):
        return None
    try:
        sigs = _signature_set(cfg, version, fetch)
    except Exception:  # noqa: BLE001  (un archivo de firmas roto no puede tirar la conexión)
        log.exception("Firmas")
        sigs = None
    if sigs is None:
        _mark_failed("sig", version)
        return None
    t0 = time.monotonic()
    try:
        data, problems = sigs.resolve(mem, version)
    except Exception:  # noqa: BLE001
        log.exception("No se pudieron aplicar las firmas")
        _mark_failed("sig", version)
        return None
    log.info("Firmas resueltas en %.1f s (%d problemas)", time.monotonic() - t0, len(problems))
    try:
        table = OffsetTable.from_dict(data)
    except (OffsetsError, ValueError) as exc:
        log.warning("Las firmas no dieron una tabla válida: %s", exc)
        _mark_failed("sig", version)
        return None
    if not table.decks and not table.globals:
        _mark_failed("sig", version)
        return None
    data = dict(data, version=version, _source="signatures")
    path = _save(search_dirs(cfg)[0], f"{version}.json", data)
    return table, path, problems


def find_table(cfg, version: str | None, mem=None, fetch=None) -> FoundTable | None:
    """Tabla para la versión EXACTA abierta, en el orden del docstring del módulo."""
    v = normalize_version(version)
    if v is None:
        return None
    hit = _local(cfg, v, "own")
    if hit:
        data = _read_json(hit[1]) or {}
        if data.get("_source") == "download":
            # Copia descargada antes: se vuelve a pedir por si el servidor tiene una más nueva
            # (los offsets de GitHub sustituyen enteros a los anteriores); sin red, la de siempre.
            dl = download_table(cfg, v, fetch)
            if dl:
                return FoundTable(dl[0], "download", dl[1], [])
            return FoundTable(hit[0], "download", hit[1], [])
        return FoundTable(hit[0], "local", hit[1], [])
    dl = download_table(cfg, v, fetch)
    if dl:
        return FoundTable(dl[0], "download", dl[1], [])
    hit = _local(cfg, v, "signatures")
    if hit:
        return FoundTable(hit[0], "signatures", hit[1], [])
    res = resolve_with_signatures(cfg, v, mem, fetch)
    if res:
        return FoundTable(res[0], "signatures", res[1], res[2])
    return None
