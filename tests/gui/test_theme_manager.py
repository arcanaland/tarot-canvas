from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPalette

from tarot_canvas.ui.style import colour_scheme, theme_manager
from tarot_canvas.ui.style.theme_manager import ThemeManager, ThemeType


class FakeStyle:
    def __init__(self, name):
        self.name = name

    def standardPalette(self):
        return "standard"


class FakeSignal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in self.slots:
            slot(*args)


class FakeHints:
    def __init__(self):
        self.calls = []
        self.scheme = Qt.ColorScheme.Light  # what the OS says
        self.colorSchemeChanged = FakeSignal()

    def setColorScheme(self, scheme):
        self.calls.append(("set", scheme))

    def unsetColorScheme(self):
        self.calls.append(("unset",))

    def colorScheme(self):
        return self.scheme


class FakeIcon:
    """Qt's icon theme is process-wide, so the tests must not touch the real one."""

    def __init__(self):
        self.theme_name = ""
        self.search_paths = [":/icons"]
        self.calls = []

    def themeSearchPaths(self):
        return list(self.search_paths)

    def setThemeSearchPaths(self, paths):
        self.calls.append("setThemeSearchPaths")
        self.search_paths = list(paths)

    def setThemeName(self, name):
        self.calls.append("setThemeName")
        self.theme_name = name


class FakeApp:
    """Records what the theme manager asks of the application."""

    def __init__(self):
        self.styles = []
        self.palette = None
        self.stylesheet = None
        self.properties = {}
        self.hints = FakeHints()
        self.body = object()  # the body font, as a token
        self.class_fonts = {}

    def setProperty(self, name, value):
        self.properties[name] = value

    def property(self, name):
        return self.properties.get(name)

    def setStyle(self, style):
        self.styles.append(style.name)

    def style(self):
        return FakeStyle(self.styles[-1])

    def setPalette(self, palette):
        self.palette = palette

    def setStyleSheet(self, stylesheet):
        self.stylesheet = stylesheet

    def styleHints(self):
        return self.hints

    def font(self):
        return self.body

    def setFont(self, font, class_name):
        self.class_fonts[class_name] = font


@pytest.fixture
def app(monkeypatch):
    fake = FakeApp()
    fake.icons = FakeIcon()
    monkeypatch.setattr(theme_manager, "QApplication", SimpleNamespace(instance=lambda: fake))
    monkeypatch.setattr(theme_manager, "QIcon", fake.icons)
    monkeypatch.setattr(theme_manager.QStyleFactory, "create", FakeStyle)
    # A QProxyStyle can't wrap a fake; tests/gui/test_fusion_style.py draws the real one
    monkeypatch.setattr(
        theme_manager.fusion_style, "breeze_fusion", lambda: FakeStyle("BreezeFusion")
    )
    # _get_system_style asks the host, and the Linux paths must not see a Mac
    monkeypatch.setattr("platform.system", lambda: "Linux")
    # The Flatpak path writes these
    monkeypatch.delenv("QT_STYLE_OVERRIDE", raising=False)
    monkeypatch.delenv("KDEGLOBALS", raising=False)
    return fake


def apply(theme, platform, flatpak=False, styles=("Windows", "Fusion")):
    manager = ThemeManager()
    manager._current_theme = theme
    manager._in_flatpak = flatpak
    manager._available_styles = list(styles)
    manager._apply_theme(platform=platform)
    return manager


def window_colour(palette):
    return palette.color(QPalette.ColorRole.Window).name()


def bundled_window_colour(name):
    return window_colour(colour_scheme.palette_from_scheme(colour_scheme.BUNDLED_SCHEME_DIR / name))


@pytest.mark.parametrize("flatpak", [False, True])
@pytest.mark.parametrize("theme", list(ThemeType))
def test_macos_draws_fusion_under_every_theme(app, theme, flatpak):
    apply(theme, "darwin", flatpak=flatpak, styles=("Breeze", "Fusion", "macOS"))

    assert app.styles == ["BreezeFusion"]
    assert app.stylesheet == ""  # any app stylesheet stops fonts reaching child labels


@pytest.mark.parametrize("theme", list(ThemeType))
def test_macos_draws_every_class_at_the_body_size(app, theme):
    apply(theme, "darwin")

    assert set(app.class_fonts) == set(theme_manager.MAC_SHRUNK_CLASSES)
    assert all(font is app.body for font in app.class_fonts.values())


@pytest.mark.parametrize(
    "theme, os_scheme, scheme",
    [
        (ThemeType.LIGHT, Qt.ColorScheme.Dark, colour_scheme.LIGHT_SCHEME),
        (ThemeType.DARK, Qt.ColorScheme.Light, colour_scheme.DARK_SCHEME),
        (ThemeType.SYSTEM, Qt.ColorScheme.Light, colour_scheme.LIGHT_SCHEME),
        (ThemeType.SYSTEM, Qt.ColorScheme.Dark, colour_scheme.DARK_SCHEME),
        (ThemeType.SYSTEM, Qt.ColorScheme.Unknown, colour_scheme.LIGHT_SCHEME),
    ],
)
def test_macos_paints_the_bundled_breeze_scheme(app, theme, os_scheme, scheme):
    app.hints.scheme = os_scheme
    apply(theme, "darwin")

    assert window_colour(app.palette) == bundled_window_colour(scheme)
    path = colour_scheme.BUNDLED_SCHEME_DIR / scheme
    assert app.property(theme_manager.SCHEME_PATH_PROPERTY) == str(path)


def test_macos_system_palette_follows_the_os_live(app):
    apply(ThemeType.SYSTEM, "darwin")

    app.hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert window_colour(app.palette) == bundled_window_colour(colour_scheme.DARK_SCHEME)
    app.hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert window_colour(app.palette) == bundled_window_colour(colour_scheme.LIGHT_SCHEME)


def test_macos_unreadable_scheme_falls_back_to_fusions_palette(app, monkeypatch, tmp_path):
    monkeypatch.setattr(colour_scheme, "BUNDLED_SCHEME_DIR", tmp_path)
    apply(ThemeType.SYSTEM, "darwin")

    app.hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)  # must not raise
    assert app.palette == QPalette()
    assert app.property(theme_manager.SCHEME_PATH_PROPERTY) is None


@pytest.mark.parametrize("name", [colour_scheme.LIGHT_SCHEME, colour_scheme.DARK_SCHEME])
def test_the_bundled_schemes_keep_breezes_licence(name):
    text = (colour_scheme.BUNDLED_SCHEME_DIR / name).read_text()

    assert "SPDX-License-Identifier: LGPL-2.0-or-later" in text


@pytest.mark.parametrize(
    "theme, calls",
    [
        (ThemeType.LIGHT, [("set", Qt.ColorScheme.Light)]),
        (ThemeType.DARK, [("set", Qt.ColorScheme.Dark)]),
        (ThemeType.SYSTEM, [("unset",)]),
    ],
)
def test_macos_themes_choose_only_the_colour_scheme(app, theme, calls):
    apply(theme, "darwin")

    assert app.hints.calls == calls


@pytest.mark.parametrize(
    "theme, os_scheme, icons",
    [
        (ThemeType.LIGHT, Qt.ColorScheme.Dark, "breeze"),
        (ThemeType.DARK, Qt.ColorScheme.Light, "breeze-dark"),
        (ThemeType.SYSTEM, Qt.ColorScheme.Light, "breeze"),
        (ThemeType.SYSTEM, Qt.ColorScheme.Dark, "breeze-dark"),
        (ThemeType.SYSTEM, Qt.ColorScheme.Unknown, "breeze"),
    ],
)
def test_macos_draws_breeze_in_the_scheme_on_screen(app, theme, os_scheme, icons):
    app.hints.scheme = os_scheme
    apply(theme, "darwin")

    assert app.icons.theme_name == icons
    assert app.icons.search_paths == [theme_manager.ICON_THEMES, ":/icons"]


def test_macos_system_icons_follow_the_os_live(app):
    apply(ThemeType.SYSTEM, "darwin")

    app.hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert app.icons.theme_name == "breeze-dark"
    app.hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert app.icons.theme_name == "breeze"


def test_macos_light_and_dark_icons_ignore_the_os(app):
    manager = apply(ThemeType.DARK, "darwin")
    app.hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert app.icons.theme_name == "breeze-dark"

    manager._current_theme = ThemeType.LIGHT
    manager._apply_theme(platform="darwin")
    app.hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert app.icons.theme_name == "breeze"


def test_macos_reapplying_registers_the_bundle_once(app):
    manager = apply(ThemeType.SYSTEM, "darwin")
    for theme in (ThemeType.DARK, ThemeType.LIGHT, ThemeType.SYSTEM):
        manager._current_theme = theme
        manager._apply_theme(platform="darwin")

    assert app.icons.search_paths == [theme_manager.ICON_THEMES, ":/icons"]
    assert len(app.hints.colorSchemeChanged.slots) == 1
