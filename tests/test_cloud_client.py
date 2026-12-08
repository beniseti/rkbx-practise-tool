"""App de escritorio → nube de punta a punta: servidor real (uvicorn) y cliente con urllib."""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
uvicorn = pytest.importorskip("uvicorn")

from rkbx_cloud.app import create_app  # noqa: E402
from rkbx_cloud.flac import make_header  # noqa: E402
from rkbx_cloud.settings import Settings  # noqa: E402

from rkbx_practice.cloud import CloudClient, CloudError, Credentials  # noqa: E402
from rkbx_practice.cloud.client import local_files  # noqa: E402
from rkbx_practice.config import AppConfig  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(tmp_path):
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    s = Settings(base_url=base, secret_key="k" * 32, database_url=f"sqlite:///{tmp_path}/db.sqlite",
                 local_storage_dir=str(tmp_path / "st"), cleanup_interval_h=0)
    srv = uvicorn.Server(uvicorn.Config(create_app(s), host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    body = json.dumps({"email": "dj@example.com", "password": "secreto123", "accept_terms": True}).encode()
    urllib.request.urlopen(urllib.request.Request(f"{base}/api/v1/auth/register", data=body,
                                                  headers={"Content-Type": "application/json"}))
    yield base
    srv.should_exit = True
    th.join(5)


def write_session(hist: Path, stem: str, audio_name: str | None, seconds=60) -> Path:
    hist.mkdir(parents=True, exist_ok=True)
    data = {"format_version": 1, "started_at": "2026-12-06T21:00:00.000", "ended_at": "2026-12-06T21:01:00.000",
            "source": "Techno", "tracks": [], "transitions": [], "fader_cuts": [], "bass_swaps": [],
            "audio": None, "mixer_file": f"{stem}.mix.json"}
    if audio_name:
        data["audio"] = {"file": audio_name, "started_at": "2026-12-06T21:00:00.000", "duration_s": seconds,
                         "peaks_file": f"{stem}.peaks", "peaks_per_s": 20}
        (hist / f"{stem}.peaks").write_bytes(bytes(100))
    (hist / f"{stem}.mix.json").write_text(json.dumps({"decks": 2, "columns": ["t"], "samples": [[0]]}))
    p = hist / f"{stem}.json"
    p.write_text(json.dumps(data))
    return p


def test_login_and_upload_flac(server, tmp_path):
    c = CloudClient(server)
    with pytest.raises(CloudError) as e:
        c.login("dj@example.com", "mala-clave")
    assert e.value.status == 401
    res = c.login("dj@example.com", "secreto123")
    assert res["account"]["plan"] == "free"
    hist = tmp_path / "history"
    stem = "session-20261206-210000"
    (hist).mkdir()
    (hist / f"{stem}.flac").write_bytes(make_header(44100, 2, 16, 44100 * 60) + b"\0" * 5000)
    path = write_session(hist, stem, f"{stem}.flac")
    steps = []
    out = c.upload(path, lambda text, frac: steps.append(frac))
    assert out["status"] == "ready" and out["duration_s"] == 60 and out["review_url"].endswith(out["id"])
    assert steps[0] == 0.0 and steps[-1] == 1.0 and steps == sorted(steps)
    # volver a subir la misma: ya estaba
    again = c.upload(path)
    assert again["already"] and again["id"] == out["id"]
    assert [s["stem"] for s in c.sessions()] == [stem]
    # plan gratis: la segunda sesión no cabe
    other = write_session(hist, "session-20261207-210000", None)
    with pytest.raises(CloudError) as e:
        c.upload(other)
    assert e.value.status == 402 and "límite" in str(e.value)
    c.logout()
    with pytest.raises(CloudError) as e:
        CloudClient(server, res["token"]).me()
    assert e.value.status == 401
    # como mucho 2 PCs
    CloudClient(server).login("dj@example.com", "secreto123", "PC a", device_id="a")
    CloudClient(server).login("dj@example.com", "secreto123", "PC b", device_id="b")
    with pytest.raises(CloudError, match="2 equipos") as e:
        CloudClient(server).login("dj@example.com", "secreto123", "PC c", device_id="c")
    assert e.value.status == 409


def test_wav_is_converted_to_flac(server, tmp_path):
    sf = pytest.importorskip("soundfile")
    np = pytest.importorskip("numpy")
    c = CloudClient(server)
    c.login("dj@example.com", "secreto123")
    hist = tmp_path / "history"
    hist.mkdir()
    stem = "session-20261206-220000"
    sf.write(str(hist / f"{stem}.wav"), (np.random.rand(44100 * 2, 2) - 0.5).astype("float32") * 0.2,
             44100, subtype="PCM_16")
    out = c.upload(write_session(hist, stem, f"{stem}.wav", seconds=2))
    assert out["status"] == "ready" and out["duration_s"] == 2


def test_lossy_audio_is_refused(tmp_path):
    hist = tmp_path
    (hist / "s.ogg").write_bytes(b"OggS")
    with pytest.raises(CloudError, match="FLAC"):
        local_files(hist / "s.json", {"audio": {"file": "s.ogg"}})
    # nombres raros (fuera de la carpeta) se ignoran
    files, _ = local_files(hist / "s.json", {"audio": {"file": "../x.flac", "peaks_file": "/etc/passwd"}})
    assert files == {}


def test_credentials_roundtrip(tmp_path):
    cfg = AppConfig(base_dir=tmp_path)
    p = cfg.resolve_path(cfg.cloud.credentials_file)
    c = Credentials.load(p)
    assert not c.logged_in
    c.url, c.token, c.uploaded = "https://x", "tok", {"session-1": "abc"}
    c.save()
    c2 = Credentials.load(p)
    assert c2.logged_in and c2.uploaded == {"session-1": "abc"}
    assert c2.device_id and c2.device_id == c.device_id          # el PC conserva su identificador


def test_register_and_resend_from_the_app(server):
    c = CloudClient(server)
    res = c.register("nuevo@example.com", "secreto123")
    assert res["ok"] is True and res["confirm_email"] is False      # sin SMTP queda confirmada
    with pytest.raises(CloudError) as e:
        c.register("nuevo@example.com", "secreto123")
    assert e.value.status == 409
    assert c.resend_confirmation("nuevo@example.com", "secreto123") == {"ok": True, "confirmed": True}
    with pytest.raises(CloudError) as e:
        c.resend_confirmation("nuevo@example.com", "mala-clave")
    assert e.value.status == 401
    assert c.login("nuevo@example.com", "secreto123")["token"]
