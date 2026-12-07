"""Complementos opcionales (las luces van aparte) y carpetas de la app instalada."""

from __future__ import annotations

import json
import sys

import pytest

from rkbx_practice import addons, paths
from rkbx_practice.app import PracticeController
from rkbx_practice.config import load_config
from rkbx_practice.library.memory_library import InMemoryLibrary


@pytest.fixture
def no_addons(monkeypatch):
    monkeypatch.setenv("RKBX_ADDONS", "none")
    addons.reset_for_tests()
    yield
    addons.reset_for_tests()


def test_app_works_without_lights(no_addons, tmp_path):
    from rkbx_practice.cli import build_parser
    cfg = load_config()
    assert "lights" in cfg.extra and not hasattr(cfg, "lights")      # la sección se guarda tal cual
    ctl = PracticeController(cfg, InMemoryLibrary([], [], {}))
    assert ctl.extensions == {} and ctl.snapshot_hooks == []
    with pytest.raises(AttributeError):
        ctl.lights
    sub = next(a for a in build_parser()._actions if a.dest == "cmd")
    assert "lights" not in sub.choices and "session" in sub.choices


def test_lights_addon_attaches(tmp_path):
    addons.reset_for_tests()
    try:
        assert addons.get("lights") is not None
        cfg = load_config()
        ctl = PracticeController(cfg, InMemoryLibrary([], [], {}))
        assert "lights" in ctl.extensions and cfg.lights.esp32_port == 4210
        assert ctl._lights is None                       # el gestor (socket UDP) se crea al usarlo
        from rkbx_practice.cli import build_parser
        sub = next(a for a in build_parser()._actions if a.dest == "cmd")
        assert "lights" in sub.choices
    finally:
        addons.reset_for_tests()


def test_addon_found_in_addons_folder(tmp_path, monkeypatch):
    """Así lo instala su instalador: <app>/addons/<x>/addon.json + el paquete."""
    pkg = tmp_path / "addons" / "demo" / "rkbx_demo_addon"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('ID = "demo"\nNAME = "Demo"\nseen = []\ndef setup(cfg):\n    seen.append(cfg)\n')
    (tmp_path / "addons" / "demo" / "addon.json").write_text(json.dumps({"module": "rkbx_demo_addon"}))
    monkeypatch.setattr(paths, "addon_dirs", lambda: [tmp_path / "addons"])
    monkeypatch.delenv("RKBX_ADDONS", raising=False)
    addons.reset_for_tests()
    try:
        mod = addons.get("demo")
        assert mod is not None
        addons.call_all("setup", "cfg")
        assert mod.seen == ["cfg"]
    finally:
        addons.reset_for_tests()
        sys.modules.pop("rkbx_demo_addon", None)


def test_broken_addon_does_not_break_app(tmp_path, monkeypatch):
    d = tmp_path / "addons" / "roto"
    (d / "rkbx_broken_addon").mkdir(parents=True)
    (d / "rkbx_broken_addon" / "__init__.py").write_text("raise RuntimeError('roto')\n")
    (d / "addon.json").write_text(json.dumps({"module": "rkbx_broken_addon"}))
    monkeypatch.setattr(paths, "addon_dirs", lambda: [tmp_path / "addons"])
    addons.reset_for_tests()
    try:
        assert addons.get("roto") is None and addons.get("lights") is not None
    finally:
        addons.reset_for_tests()


def test_installed_paths(tmp_path, monkeypatch):
    """Instalada: ajustes en %APPDATA%, grabaciones en Música (o Documentos si no hay Música)."""
    home = tmp_path / "home"
    (home / "Music").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "data"))
    monkeypatch.setenv("RKBX_INSTALLED", "1")
    assert paths.installed_mode()
    assert paths.recordings_dir() == home / "Music" / paths.APP_NAME
    cfg = load_config()
    assert cfg.history.dir == str(home / "Music" / paths.APP_NAME)
    assert cfg.cloud.credentials_file == str(paths.user_data_dir() / "cloud.local.json")
    from rkbx_practice.config import local_path, save_value
    assert local_path(cfg.source_path) == paths.user_data_dir() / "config.local.json"
    save_value(cfg.source_path, ["ui", "theme"], "system")      # escribe en %APPDATA%, no junto al programa
    assert (paths.user_data_dir() / "config.local.json").is_file()
    assert load_config().ui.theme == "system"
    (home / "Music").rmdir()
    assert paths.recordings_dir() == home / "Documents" / paths.APP_NAME


def test_developer_paths_unchanged(monkeypatch):
    monkeypatch.delenv("RKBX_INSTALLED", raising=False)
    cfg = load_config()
    assert cfg.history.dir == "history"
    assert cfg.resolve_path(cfg.history.dir) == paths.PROJECT_ROOT / "history"


@pytest.mark.parametrize("old", ["material", "rekordbox", "inventado", None])
def test_removed_themes_become_neon(old):
    """Los temas Material y Rekordbox se quitaron: un valor guardado antiguo se trata como neón."""
    from rkbx_practice.config import config_from_dict
    from rkbx_practice.ui import theme
    cfg = config_from_dict({"ui": {"theme": old}})
    assert cfg.ui.theme == "neon"
    assert config_from_dict({"ui": {"theme": "system"}}).ui.theme == "system"
    assert theme.THEMES == ("neon", "system")
    try:
        assert theme.apply(old)              # hoja de estilos neón (no vacía)
        assert theme.current == "neon" and theme.is_neon()
        assert set(theme.ROW_STYLES) == {"loaded", "next", "wildcard", "skipped"}
        assert theme.apply("system") == "" and theme.current == "system"
        assert set(theme.ROW_STYLES) == {"loaded", "next", "wildcard", "skipped"}
    finally:
        theme.apply(theme.DEFAULT_THEME)
