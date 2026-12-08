"""De dónde salen los offsets (propios, descargados, firmas) y comprobaciones de los valores leídos."""

from __future__ import annotations

import json
import struct

import pytest

from rkbx_practice import paths
from rkbx_practice.config import AppConfig
from rkbx_practice.memory import DeckReader, FakeMemory, OffsetTable
from rkbx_practice.memory import offset_store
from rkbx_practice.memory.validation import FieldGuard, plausible

BASE = 0x140000000


def table_dict(version="7.9.1", fader_rva="0x100", bpm_rva="0x110"):
    return {"version": version, "decks": {"1": {
        "fader": {"chain": [fader_rva], "type": "f64", "map": [0, 1]},
        "bpm": {"chain": [bpm_rva], "type": "f32"},
        "position": {"chain": ["0x118"], "type": "f64"},
    }}}


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    user = tmp_path / "user"
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    monkeypatch.setattr(paths, "user_offsets_dir", lambda: user)
    offset_store.reset_failures()
    c = AppConfig()
    c.rekordbox.offsets_dir = str(bundled)
    c.rekordbox.offsets_url = "https://example.invalid/api/v1/offsets"
    yield c
    offset_store.reset_failures()


def memory(fader=0.5, bpm=128.0, pos=12.0):
    mem = FakeMemory(module_base=BASE)
    mem.map(BASE, 0x1000)
    mem.write_f64(BASE + 0x100, fader)
    mem.write_f32(BASE + 0x110, bpm)
    mem.write_f64(BASE + 0x118, pos)
    return mem


def test_local_file_wins(cfg, tmp_path):
    (tmp_path / "bundled" / "7.9.1.json").write_text(json.dumps(table_dict()))
    calls = []
    found = offset_store.find_table(cfg, "7.9.1.0", fetch=lambda url: calls.append(url))
    assert found.source == "local" and found.table.version == "7.9.1" and calls == []


def test_download_is_saved_in_user_dir(cfg, tmp_path):
    calls = []

    def fetch(url):
        calls.append(url)
        return table_dict() if url.endswith("/7.9.1.json") else None

    found = offset_store.find_table(cfg, "7.9.1", fetch=fetch)
    assert found.source == "download" and calls == ["https://example.invalid/api/v1/offsets/7.9.1.json"]
    saved = json.loads((tmp_path / "user" / "7.9.1.json").read_text())
    assert saved["_source"] == "download"
    # La siguiente vez se vuelve a pedir (puede haber cambiado en el servidor) y sustituye a la copia
    newer = table_dict()
    newer["decks"]["1"]["fader"]["chain"] = ["0x108"]
    again = offset_store.find_table(cfg, "7.9.1", fetch=lambda url: newer if url.endswith("/7.9.1.json") else None)
    assert again.source == "download"
    assert json.loads((tmp_path / "user" / "7.9.1.json").read_text())["decks"]["1"]["fader"]["chain"] == ["0x108"]
    # Sin red: la copia guardada
    offset_store.reset_failures()
    offline = offset_store.find_table(cfg, "7.9.1", fetch=lambda url: None)
    assert offline.source == "download" and offline.table.version == "7.9.1"


def test_wrong_version_download_rejected_and_failure_remembered(cfg):
    calls = []

    def fetch(url):
        calls.append(url)
        return table_dict(version="7.9.0") if url.endswith(".json") and "signatures" not in url else None

    assert offset_store.find_table(cfg, "7.9.1", fetch=fetch) is None
    n = len(calls)
    assert offset_store.find_table(cfg, "7.9.1", fetch=fetch) is None
    assert len(calls) == n                       # no se repite en cada reintento de conexión


def test_signatures_used_when_nothing_else(cfg, tmp_path, monkeypatch):
    class FakeSigs:
        def resolve(self, mem, version):
            return table_dict(version=version), ["bpm deck 2: no encontrada"]

    monkeypatch.setattr(offset_store, "_signature_set", lambda c, v, f: FakeSigs())
    found = offset_store.find_table(cfg, "7.9.1", mem=memory(), fetch=lambda url: None)
    assert found.source == "signatures" and found.notes == ["bpm deck 2: no encontrada"]
    saved = json.loads((tmp_path / "user" / "7.9.1.json").read_text())
    assert saved["_source"] == "signatures"
    # Un archivo de firmas no tapa a uno descargado: se vuelve a intentar la descarga
    offset_store.reset_failures()
    again = offset_store.find_table(cfg, "7.9.1", fetch=lambda url: table_dict() if "7.9.1" in url else None)
    assert again.source == "download"


def test_no_version_no_table(cfg):
    assert offset_store.find_table(cfg, None) is None


def test_offsets_url_falls_back_to_cloud(cfg):
    cfg.rekordbox.offsets_url = None
    cfg.cloud.url = "https://mixreplay.example/"
    assert offset_store.offsets_url(cfg) == "https://mixreplay.example/api/v1/offsets"
    cfg.cloud.url = None
    assert offset_store.offsets_url(cfg) is None


# ------------------------------------------------------------ comprobaciones
def test_plausible_values():
    t = OffsetTable.from_dict(table_dict())
    f = t.deck_fields(1)
    assert plausible("bpm", f["bpm"], 128.0) and not plausible("bpm", f["bpm"], 1.2e30)
    assert plausible("fader", f["fader"], 0.7) and not plausible("fader", f["fader"], 250.0)
    assert plausible("position", f["position"], None)          # deck vacío no es un error
    assert not plausible("position", f["position"], float("nan"))
    assert plausible("track_path", f["bpm"], "C:/x/PIONEER/USBANLZ/1/ANLZ0000.DAT")
    assert not plausible("track_path", f["bpm"], "\x01\x02garbage")


def test_reader_disables_impossible_field():
    mem = memory(bpm=1e30)
    reader = DeckReader(mem, OffsetTable.from_dict(table_dict()), decks=1, disable_after=3)
    for _ in range(2):
        res = reader.read()
        assert res.decks[0].bpm is None and res.decks[0].fader == pytest.approx(0.5)
        assert res.disabled == ()
    res = reader.read()
    assert res.disabled == ("deck1.bpm",)
    mem.write_f32(BASE + 0x110, 128.0)        # vuelve a tener sentido: se recupera tras varias lecturas
    for _ in range(reader.guard.recover_after - 1):
        assert reader.read().decks[0].bpm is None
    res = reader.read()
    assert res.decks[0].bpm == pytest.approx(128.0) and res.disabled == ()


def test_empty_decks_at_connect_are_not_impossible():
    """Visto en real (7.3.0): app abierta con los decks vacíos → BPM 0 y sin ruta no desactivan nada."""
    t = OffsetTable.from_dict(table_dict())
    f = t.deck_fields(1)
    assert plausible("bpm", f["bpm"], 0.0) and plausible("track_path", f["bpm"], "")
    mem = memory(bpm=0.0, pos=0.0)
    reader = DeckReader(mem, t, decks=1, disable_after=3)
    assert reader.check_now() == {}
    for _ in range(5):
        assert reader.read().disabled == ()
    mem.write_f32(BASE + 0x110, 124.0)        # se carga un tema
    assert reader.read().decks[0].bpm == pytest.approx(124.0)


def test_disabled_field_does_not_recover_with_empty_values():
    g = FieldGuard(disable_after=1, recover_after=3)
    spec = OffsetTable.from_dict(table_dict()).deck_fields(1)["bpm"]
    g.check("deck1.bpm", "bpm", spec, 1e30)
    for raw in (0.0, 0.0, 0.0, 0.0):          # deck vacío: no prueba que el dato funcione
        g.check("deck1.bpm", "bpm", spec, raw)
    assert "deck1.bpm" in g.disabled
    for raw in (128.0, 128.0, 128.0):
        g.check("deck1.bpm", "bpm", spec, raw)
    assert g.disabled == {}


def test_good_values_reset_counter():
    g = FieldGuard(disable_after=3)
    spec = OffsetTable.from_dict(table_dict()).deck_fields(1)["bpm"]
    for raw in (1e30, 1e30, 128.0, 1e30, 1e30):
        g.check("deck1.bpm", "bpm", spec, raw)
    assert g.disabled == {}


def test_check_now_disables_at_connect():
    reader = DeckReader(memory(fader=999.0), OffsetTable.from_dict(table_dict()), decks=1)
    bad = reader.check_now()
    assert list(bad) == ["deck1.fader"]
    assert reader.read().decks[0].fader is None


def test_memory_source_uses_store_and_validates(cfg, monkeypatch):
    from rkbx_practice.live.sources import MemorySource
    from rkbx_practice.state import ConnectionMode

    class Proc:
        version = "7.9.1.0"
        access = memory(fader=999.0)
        access.pointer_size = 8

        def is_alive(self):
            return True

        def close(self):
            pass

    monkeypatch.setattr(offset_store, "_download",
                        lambda url, timeout=5.0: table_dict() if url.endswith("7.9.1.json") else None)
    src = MemorySource(cfg, attach=lambda name: Proc())
    status = src.connect()
    assert status.mode == ConnectionMode.FULL
    assert "offsets descargados" in status.message and "deck1.fader" in status.message
    res = src.read()
    assert res.decks[0].bpm == pytest.approx(128.0) and res.decks[0].fader is None


def test_cloud_serves_offsets(tmp_path):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from rkbx_cloud.app import create_app
    from rkbx_cloud.settings import Settings
    d = tmp_path / "offsets"
    d.mkdir()
    (d / "7.2.3.json").write_text(json.dumps(table_dict("7.2.3")))
    (d / "7.2.3.candidates.json").write_text("{}")
    (d / "signatures.json").write_text("{}")
    s = Settings(base_url="http://testserver", secret_key="k" * 32,
                 database_url=f"sqlite:///{tmp_path / 'db.sqlite'}", local_storage_dir=str(tmp_path / "f"),
                 cleanup_interval_h=0, offsets_dir=str(d))
    c = TestClient(create_app(s))
    idx = c.get("/api/v1/offsets").json()
    assert idx["versions"] == ["7.2.3"] and idx["signatures"] is True
    comp = idx["components"]["7.2.3"]
    assert comp["decks"] and "bpm" in comp["deck"] and "chain" not in json.dumps(idx)
    assert c.get("/api/v1/offsets/7.2.3.json").json()["version"] == "7.2.3"
    assert c.get("/api/v1/offsets/7.2.3.candidates.json").status_code == 404
    assert c.get("/api/v1/offsets/..%2Fsecret.json").status_code == 404


# ------------------------------------------------------------ versión cercana de la misma serie
def test_nearby_version_of_same_series_is_tried(cfg, tmp_path):
    """Decisión del usuario: sin offsets para 7.9.12 se prueban los de la 7.9.x más cercana (no de
    otra serie), sin guardarlos como de 7.9.12."""
    for v in ("7.9.1", "7.9.10", "7.8.12", "7.10.12"):
        (tmp_path / "bundled" / f"{v}.json").write_text(json.dumps(table_dict(version=v)))
    found = offset_store.find_table(cfg, "7.9.12", fetch=lambda url: None)
    assert found.source == "nearby" and found.from_version == "7.9.10"
    assert found.table.version == "7.9.10" and "7.9.10, de prueba" in found.label
    assert not (tmp_path / "user" / "7.9.12.json").exists()
    # La versión exacta, si aparece, manda
    (tmp_path / "bundled" / "7.9.12.json").write_text(json.dumps(table_dict(version="7.9.12")))
    assert offset_store.find_table(cfg, "7.9.12", fetch=lambda url: None).source == "local"


def test_nearby_choice_order():
    assert offset_store.same_series("7.3.2", "7.3.12") and not offset_store.same_series("7.2.3", "7.3.0")
    assert not offset_store.same_series("7.3.2", "7.3.2")
    # 7.3.12: 7.3.10 y 7.3.14 están igual de cerca → la anterior primero; luego 7.3.2
    assert offset_store.nearby_choices({"7.3.2": None, "7.3.14": None}, ["7.3.10"], "7.3.12") == \
        ["7.3.10", "7.3.14", "7.3.2"]


def test_nearby_version_downloaded_from_server(cfg, tmp_path):
    calls = []

    def fetch(url):
        calls.append(url)
        if url.endswith("/offsets"):
            return {"versions": ["7.9.3", "7.8.12", "7.9.1"], "signatures": False}
        if url.endswith("/7.9.3.json"):
            return table_dict(version="7.9.3")
        return None

    found = offset_store.find_table(cfg, "7.9.5", fetch=fetch)
    assert found.source == "nearby" and found.from_version == "7.9.3"
    assert "https://example.invalid/api/v1/offsets/7.8.12.json" not in calls
    saved = json.loads((tmp_path / "user" / "7.9.3.json").read_text())
    assert saved["_source"] == "download" and saved["version"] == "7.9.3"     # archivo bueno de 7.9.3


def test_no_nearby_failure_remembered_and_can_be_disabled(cfg, tmp_path):
    calls = []
    fetch = lambda url: calls.append(url) or ({"versions": ["7.8.1"]} if url.endswith("/offsets") else None)  # noqa: E731
    assert offset_store.find_table(cfg, "7.9.5", fetch=fetch) is None
    n = len(calls)
    assert offset_store.find_table(cfg, "7.9.5", fetch=fetch) is None
    assert len(calls) == n                       # no se pregunta al servidor en cada reintento
    (tmp_path / "bundled" / "7.9.1.json").write_text(json.dumps(table_dict(version="7.9.1")))
    cfg.rekordbox.use_nearby_versions = False
    assert offset_store.find_table(cfg, "7.9.5", fetch=fetch) is None


def test_memory_source_with_nearby_offsets(cfg, tmp_path):
    from rkbx_practice.live.sources import MemorySource
    from rkbx_practice.state import ConnectionMode

    (tmp_path / "bundled" / "7.9.1.json").write_text(json.dumps(table_dict(version="7.9.1")))
    for kind in ("download", "sig", "nearby"):          # sin red en el test
        offset_store._mark_failed(kind, "7.9.4")

    class Proc:
        version = "7.9.4.0"
        access = memory(fader=999.0)      # el fader de la 7.9.1 lee basura en esta versión
        access.pointer_size = 8

        def is_alive(self):
            return True

        def close(self):
            pass

    status = MemorySource(cfg, attach=lambda name: Proc()).connect()
    assert status.mode == ConnectionMode.FULL and status.offsets_from == "7.9.1"
    assert "de prueba" in status.message and "deck1.fader" in status.message


def test_installed_bundled_table_prefers_server(cfg, tmp_path, monkeypatch):
    """Programa instalado: la tabla que viene dentro se usa solo si el servidor no responde."""
    monkeypatch.setenv("RKBX_INSTALLED", "1")
    (tmp_path / "bundled" / "7.9.1.json").write_text(json.dumps(table_dict()))
    newer = table_dict(fader_rva="0x108")
    found = offset_store.find_table(cfg, "7.9.1", fetch=lambda url: newer if url.endswith("/7.9.1.json") else None)
    assert found.source == "download" and found.table.decks[1]["fader"].chain[0] == 0x108
    (tmp_path / "user" / "7.9.1.json").unlink()
    offset_store.reset_failures()
    offline = offset_store.find_table(cfg, "7.9.1", fetch=lambda url: None)
    assert offline.path.parent == tmp_path / "bundled"
