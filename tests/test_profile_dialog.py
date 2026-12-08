import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    pytest.skip("PySide6 no disponible", allow_module_level=True)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_profile_dialog(app):
    import time
    from rkbx_practice.ui.profile_dialog import ProfileDialog, needs_profile
    assert needs_profile({"email": "a"}) and not needs_profile({"profile": {"decks": 2}}) and not needs_profile(None)
    dlg = ProfileDialog(decks=4, detector=lambda: ["DDJ-FLX4"])
    end = time.monotonic() + 3
    while not dlg.detected and time.monotonic() < end:
        app.processEvents()
    assert dlg.controller.currentText() == "DDJ-FLX4" and dlg.decks_group.checkedId() == 4
    assert not dlg.ok_btn.isEnabled()                                  # falta el nivel
    dlg.level_group.button(1).setChecked(True)
    assert dlg.ok_btn.isEnabled()
    assert dlg.result_profile() == {"decks": 4, "controller": "DDJ-FLX4", "detected": "DDJ-FLX4", "level": "amateur"}
