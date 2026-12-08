from rkbx_practice.config import SessionConfig
from rkbx_practice.history.recorder import SessionRecorder, delete_session, list_sessions


def test_delete_session_removes_all_files(tmp_path):
    for name in ("session-20261208-100000.json", "session-20261208-100000.flac",
                 "session-20261208-100000.peaks", "session-20261208-100000.mix.json",
                 "session-20261208-100000-2.json"):
        (tmp_path / name).write_text("{}")
    delete_session(tmp_path / "session-20261208-100000.json")
    assert [p.name for p in tmp_path.iterdir()] == ["session-20261208-100000-2.json"]
    assert len(list_sessions(tmp_path)) == 1


def test_discard_saves_nothing(tmp_path):
    rec = SessionRecorder(tmp_path, None, SessionConfig())
    rec.start("demo")
    (tmp_path / f"{rec.stem}.flac").write_text("x")     # audio a medias
    rec.discard()
    assert not rec.recording
    assert list(tmp_path.iterdir()) == []


def test_tracklist_relative_to_audio():
    from rkbx_practice.history.recorder import build_tracklist, tracklist_text
    a = {"title": "Uno", "artist": "A"}
    b = {"title": "Dos", "artist": "B"}
    c = {"title": "Tres", "artist": None}
    data = {"started_at": "2026-12-08T20:00:00",
            "audio": {"file": "x.flac", "started_at": "2026-12-08T20:00:10"},
            "transitions": [{"start": "2026-12-08T20:05:10", "out": a, "in": b},
                            {"start": "2026-12-08T21:10:15", "out": b, "in": c}]}
    assert tracklist_text(build_tracklist(data)) == "00:00 A - Uno\n05:00 B - Dos\n1:10:05 Tres\n"
