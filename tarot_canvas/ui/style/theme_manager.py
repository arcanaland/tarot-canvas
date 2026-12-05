import configparser
import logging
import sys
from enum import Enum
from importlib.resources import files

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPalette
from PyQt6.QtWidgets import QApplication, QStyleFactory

from tarot_canvas.settings import THEME_KEY, get_settings, get_theme
from tarot_canvas.ui.style import colour_scheme, fusion_style

log = logging.getLogger(__name__)

SCHEME_PATH_PROPERTY = "KDE_COLOR_SCHEME_PATH"

ICON_THEMES = str(files("tarot_canvas.resources").joinpath("icons"))

# Classes macOS gives a font smaller than the body's (tool buttons 10 pt, list views 12 pt
# against 13). Breeze draws them all at the body's size.
MAC_SHRUNK_CLASSES = (
    "QToolButton",
    "QListView",
    "QComboLineEdit",
    "QHeaderView",
    "QTipLabel",
    "QDockWidgetTitle",
)


class ThemeType(Enum):
    SYSTEM = "system"  # Use the system's default style
    LIGHT = "light"  # Use a light style
    DARK = "dark"  # Use a dark style


class ThemeManager(QObject):
    """Manages application theming using Qt's built-in styles"""

    # Signal emitted when theme changes
    theme_changed = pyqtSignal(str)

    _instance = None

    @classmethod
    def get_instance(cls):
        """Get the singleton instance"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__()
        self.settings = get_settings()
        try:
            self._current_theme = ThemeType(get_theme(self.settings))
        except ValueError:
            self._current_theme = ThemeType.SYSTEM
        self._following_colour_scheme = False

        # The style the app started with, which System puts back; set by apply_at_startup
        self._startup_style = None

        log.info("Available Qt styles: %s", ", ".join(QStyleFactory.keys()))
        log.info("Theme manager initialized with theme: %s", self._current_theme.value)

    def apply_at_startup(self):
        """Note the startup style, then apply the stored theme; once, before any window exists"""
        app = QApplication.instance()
        self._startup_style = app.style().name()
        self._apply_theme()

    def get_current_theme(self):
        """Get the current theme"""
        return self._current_theme

    def set_theme(self, theme_type):
        """
        Set the application theme

        Args:
            theme_type (ThemeType): The theme to set
        """
        if not isinstance(theme_type, ThemeType):
            try:
                theme_type = ThemeType(theme_type)
            except ValueError:
                log.error("Invalid theme type: %s", theme_type)
                return

        if theme_type == self._current_theme:
            return

        self._current_theme = theme_type
        self.settings.setValue(THEME_KEY, theme_type.value)

        # Apply the current theme
        self._apply_theme()

        # Emit signal for theme change
        self.theme_changed.emit(theme_type.value)
        log.info("Theme changed to: %s", theme_type.value)

    def _apply_theme(self, platform=sys.platform):
        """Apply the current theme to the application"""
        app = QApplication.instance()
        if not app:
            log.error("Cannot apply theme: No QApplication instance")
            return

        theme = self._current_theme

        if platform == "darwin":
            self._apply_theme_macos(app, theme)
            return

        if theme == ThemeType.SYSTEM:
            self._apply_system_theme(app)
            return

        name = colour_scheme.LIGHT_SCHEME if theme == ThemeType.LIGHT else colour_scheme.DARK_SCHEME
        path = colour_scheme.SCHEME_DIR / name
        try:
            palette = colour_scheme.palette_from_scheme(path)
        except (OSError, KeyError, ValueError, configparser.Error) as e:
            log.warning("Cannot read colour scheme %s (%s); following the system", path, e)
            self._apply_system_theme(app)
            return
        log.info("Applying %s theme from %s", theme.value, path)
        app.setProperty(SCHEME_PATH_PROPERTY, str(path))
        app.setPalette(palette)
        self._renew_style(app)

    def _apply_theme_macos(self, app, theme):
        """Fusion in Breeze's colours; macOS still draws the window chrome"""
        app.setStyle(fusion_style.breeze_fusion())
        app.setStyleSheet("")

        hints = app.styleHints()
        if theme == ThemeType.LIGHT:
            hints.setColorScheme(Qt.ColorScheme.Light)
        elif theme == ThemeType.DARK:
            hints.setColorScheme(Qt.ColorScheme.Dark)
        else:  # SYSTEM
            hints.unsetColorScheme()
        log.info("Applying %s theme with the Fusion style", theme.value)

        _body_font_everywhere(app)
        self._use_bundled_icons(hints)

    def _use_bundled_icons(self, hints):
        """Draw icons and colours from bundled Breeze, following the OS scheme under System"""
        paths = QIcon.themeSearchPaths()
        if ICON_THEMES not in paths:
            QIcon.setThemeSearchPaths([ICON_THEMES, *paths])
        if not self._following_colour_scheme:
            hints.colorSchemeChanged.connect(self._follow_colour_scheme)
            self._following_colour_scheme = True
        self._follow_colour_scheme(hints.colorScheme())

    def _follow_colour_scheme(self, scheme):
        if self._current_theme == ThemeType.LIGHT:
            scheme = Qt.ColorScheme.Light
        elif self._current_theme == ThemeType.DARK:
            scheme = Qt.ColorScheme.Dark
        icon_theme = "breeze-dark" if scheme == Qt.ColorScheme.Dark else "breeze"
        QIcon.setThemeName(icon_theme)
        self._apply_bundled_palette(icon_theme)

    def _apply_bundled_palette(self, icon_theme):
        """Breeze's scheme as the palette, so Fusion paints in Breeze's colours"""
        app = QApplication.instance()
        dark = icon_theme == "breeze-dark"
        name = colour_scheme.DARK_SCHEME if dark else colour_scheme.LIGHT_SCHEME
        path = colour_scheme.BUNDLED_SCHEME_DIR / name
        try:
            palette = colour_scheme.palette_from_scheme(path)
        except (OSError, KeyError, ValueError, configparser.Error) as e:
            # A colorSchemeChanged slot must not raise, so draw Fusion's own palette instead
            log.warning("Cannot read colour scheme %s (%s); drawing Fusion's palette", path, e)
            app.setProperty(SCHEME_PATH_PROPERTY, None)
            app.setPalette(QPalette())
            return
        app.setProperty(SCHEME_PATH_PROPERTY, str(path))
        app.setPalette(palette)

    def _apply_system_theme(self, app):
        """The style and palette the app started with"""
        app.setProperty(SCHEME_PATH_PROPERTY, None)
        app.setPalette(QPalette())
        app.styleHints().unsetColorScheme()
        self._renew_style(app)
        log.info("Applying system theme")

    def _renew_style(self, app):
        app.setStyle(self._startup_style or app.style().name())


def _body_font_everywhere(app: QApplication) -> None:
    """Draw the classes macOS shrinks at the body's size, as Breeze does"""
    body = app.font()
    for class_name in MAC_SHRUNK_CLASSES:
        app.setFont(body, class_name)
