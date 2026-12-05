from pathlib import Path

from PyQt6.QtCore import QSettings

from tarot_canvas import settings
from tarot_canvas.utils import path_helper


def test_off_the_mac_settings_are_the_native_store(monkeypatch):
    monkeypatch.setattr(path_helper, "_platform", lambda: "linux")
    store = settings.get_settings()

    assert store.format() == QSettings.Format.NativeFormat
    assert store.organizationName() == settings.SETTINGS_ORGANIZATION
    assert store.applicationName() == settings.SETTINGS_APPLICATION


def test_on_the_mac_settings_are_an_ini_in_the_builds_root(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(path_helper, "_platform", lambda: "darwin")
    monkeypatch.setattr(path_helper, "app_id", lambda: "land.arcana.TarotCanvas")
    root = path_helper.get_data_directory()
    store = settings.get_settings()

    assert root == tmp_path / "Library" / "Application Support" / "land.arcana.TarotCanvas"
    assert store.format() == QSettings.Format.IniFormat
    assert Path(store.fileName()) == root / "tarot-canvas" / "settings.ini"


def test_a_mac_setting_lands_in_its_file_and_not_the_native_store(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(path_helper, "_platform", lambda: "darwin")
    monkeypatch.setattr(path_helper, "app_id", lambda: "land.arcana.TarotCanvas")
    store = settings.get_settings()
    store.setValue("test/where", "mac")
    store.sync()

    assert "where=mac" in Path(store.fileName()).read_text()

    monkeypatch.setattr(path_helper, "_platform", lambda: "linux")
    assert not settings.get_settings().contains("test/where")
