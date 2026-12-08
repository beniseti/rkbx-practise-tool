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
