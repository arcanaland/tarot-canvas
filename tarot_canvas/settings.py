import json
import time

from PyQt6.QtCore import QSettings

from tarot_canvas.models.esoterica_events import esoterica_events
from tarot_canvas.models.welcome_events import welcome_events
from tarot_canvas.utils import path_helper

SETTINGS_ORGANIZATION = "ArcanaLand"
SETTINGS_APPLICATION = "TarotCanvas"

APPEARANCE_PREFIX = "appearance/"

# The kinds of canvas, each of which can have a default ground of its own
GROUND_KINDS = ("sandbox", "reading", "designer")
# A kind's background_style while it draws every canvas's
GROUND_FOLLOW = "follow"

BACKGROUND_STYLE_KEY = "appearance/background_style"
BACKGROUND_STYLE_DEFAULT = "gradient"
BACKGROUND_STYLES = ("checkerboard", "gradient", "solid", "swirl", "image")
LEGACY_BACKGROUND_STYLES = {
    "Checkerboard": "checkerboard",
    "Gradient": "gradient",
    "Solid Color": "solid",
}

# The preset Swirl and Aura share, an id in ui.canvas.ground.GROUND_HUES
GROUND_HUE_KEY = "appearance/ground_hue"
GROUND_HUE_DEFAULT = "violet"

BACKGROUND_COLOR_KEY = "appearance/background_color"
BACKGROUND_COLOR_DEFAULT = "#1e1432"

CHECKERBOARD_COLOR_KEY = "appearance/checkerboard_color"
CHECKERBOARD_COLOR_DEFAULT = "#a3a3a3"

# A file name under the backgrounds directory, or "" for none
BACKGROUND_IMAGE_KEY = "appearance/background_image"
BACKGROUND_IMAGE_DEFAULT = ""

BACKGROUND_POSITIONING_KEY = "appearance/background_positioning"
BACKGROUND_POSITIONING_DEFAULT = "crop"
BACKGROUND_POSITIONINGS = ("crop", "stretch", "fit", "center", "tile")

# What shows around an image that doesn't cover the canvas
BACKGROUND_FILL_KEY = "appearance/background_fill"
BACKGROUND_FILL_DEFAULT = "#000000"

ANIMATIONS_ENABLED_KEY = "appearance/enable_animations"
ANIMATIONS_ENABLED_DEFAULT = True

ANIMATION_INTENSITY_KEY = "appearance/animation_intensity"
ANIMATION_INTENSITY_DEFAULT = 50

MOTION_LEVEL_KEY = "appearance/motion_level"
MOTION_LEVEL_DEFAULT = "Full"
MOTION_LEVELS = ("Off", "Reactive", "Full")

CANVAS_TAB_MINIMAP_KEY = "appearance/canvas_tab_minimap"
CANVAS_TAB_MINIMAP_DEFAULT = True
CANVAS_GUIDES_KEY = "appearance/canvas_guides"
CANVAS_GUIDES_DEFAULT = False

HARDWARE_ACCELERATION_KEY = "advanced/hardware_acceleration"
HARDWARE_ACCELERATION_DEFAULT = True


def get_motion_level(settings=None):
    """How much the canvas is allowed to move"""
    settings = settings or get_settings()
    stored = settings.value(MOTION_LEVEL_KEY)
    if stored in MOTION_LEVELS:
        return stored

    level = MOTION_LEVEL_DEFAULT
    if settings.contains(ANIMATIONS_ENABLED_KEY) or settings.contains(ANIMATION_INTENSITY_KEY):
        enabled = settings.value(ANIMATIONS_ENABLED_KEY, ANIMATIONS_ENABLED_DEFAULT, type=bool)
        intensity = settings.value(ANIMATION_INTENSITY_KEY, ANIMATION_INTENSITY_DEFAULT, type=int)
        level = MOTION_LEVEL_DEFAULT if enabled and intensity > 0 else "Off"
    settings.setValue(MOTION_LEVEL_KEY, level)
    return level


def ground_kind_prefix(kind):
    """Where a kind's ground is kept: the every-canvas key names under the kind"""
    return f"{APPEARANCE_PREFIX}{kind}/"


def get_background_style(settings=None, key=BACKGROUND_STYLE_KEY):
    """How the canvas ground is drawn"""
    settings = settings or get_settings()
    stored = settings.value(key)
    if stored in BACKGROUND_STYLES:
        return stored
    if stored in LEGACY_BACKGROUND_STYLES:
        style = LEGACY_BACKGROUND_STYLES[stored]
        settings.setValue(key, style)
        return style
    return BACKGROUND_STYLE_DEFAULT


def get_background_positioning(settings=None, key=BACKGROUND_POSITIONING_KEY):
    settings = settings or get_settings()
    stored = settings.value(key)
    if stored in BACKGROUND_POSITIONINGS:
        return stored
    return BACKGROUND_POSITIONING_DEFAULT


def get_settings() -> QSettings:
    """The app's settings: the native store, but on the Mac an INI file in the build's own root"""
    if path_helper._platform() == "darwin":
        path = path_helper.get_data_directory("tarot-canvas/settings.ini")
        return QSettings(str(path), QSettings.Format.IniFormat)
    return QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)


THEME_KEY = "appearance/theme"
THEME_DEFAULT = "system"

# old store for themeing stuff
LEGACY_THEME_STORE = ("Arcana Land", "Tarot Canvas")
LEGACY_THEME_KEY = "theme"


def get_theme(settings=None):
    """The stored theme's value, moved once from the store it used to have"""
    settings = settings or get_settings()
    if not settings.contains(THEME_KEY):
        legacy = QSettings(*LEGACY_THEME_STORE)
        if legacy.contains(LEGACY_THEME_KEY):
            settings.setValue(THEME_KEY, legacy.value(LEGACY_THEME_KEY))
            legacy.remove(LEGACY_THEME_KEY)
    return settings.value(THEME_KEY, THEME_DEFAULT)


# The size of the text read in a card view, as a percentage of the system's
READING_TEXT_SCALE_KEY = "reading/text_scale"
READING_TEXT_SCALE_DEFAULT = 100
READING_TEXT_SCALE_STEPS = (80, 90, 100, 110, 125, 150, 175, 200)


# Whether a new reading deals reversed cards
READINGS_REVERSALS_KEY = "readings/reversals"
READINGS_REVERSALS_DEFAULT = True


def get_readings_reversals(settings=None):
    settings = settings or get_settings()
    return settings.value(READINGS_REVERSALS_KEY, READINGS_REVERSALS_DEFAULT, type=bool)


def set_readings_reversals(enabled, settings=None):
    settings = settings or get_settings()
    settings.setValue(READINGS_REVERSALS_KEY, bool(enabled))


# The deck a new reading starts with
READINGS_DECK_KEY = "readings/deck"


def get_readings_deck(settings=None):
    settings = settings or get_settings()
    return settings.value(READINGS_DECK_KEY, "", type=str)


def set_readings_deck(deck_path, settings=None):
    settings = settings or get_settings()
    settings.setValue(READINGS_DECK_KEY, str(deck_path or ""))


def snap_reading_text_scale(value):
    """Find step nearest to value"""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return READING_TEXT_SCALE_DEFAULT
    if value != value:  # NaN
        return READING_TEXT_SCALE_DEFAULT
    return min(READING_TEXT_SCALE_STEPS, key=lambda step: (abs(step - value), -step))


def get_reading_text_scale(settings=None):
    settings = settings or get_settings()
    return snap_reading_text_scale(
        settings.value(READING_TEXT_SCALE_KEY, READING_TEXT_SCALE_DEFAULT)
    )


LIBRARY_DENSITY_KEY = "library/density"
LIBRARY_DENSITY_DEFAULT = "large"

DECK_VIEW_DENSITY_KEY = "deck_view/density"
DECK_VIEW_DENSITY_DEFAULT = "medium"

DECK_VIEW_MODE_KEY = "deck_view/mode"
DECK_VIEW_MODE_SECTIONS = "sections"
DECK_VIEW_MODE_TABLEAU = "tableau"
DECK_VIEW_MODES = (DECK_VIEW_MODE_SECTIONS, DECK_VIEW_MODE_TABLEAU)
DECK_VIEW_MODE_DEFAULT = DECK_VIEW_MODE_SECTIONS

LIBRARY_SORT_KEY = "library/sort"
LIBRARY_SORT_DEFAULT = "name"

LIBRARY_SPREADS_SORT_KEY = "library/spreads_sort"
LIBRARY_SPREADS_SORT_DEFAULT = "newest"
LIBRARY_READINGS_SORT_KEY = "library/readings_sort"
LIBRARY_READINGS_SORT_DEFAULT = "newest"
LIBRARY_READINGS_FILTER_KEY = "library/readings_filter"
LIBRARY_READINGS_FILTER_DEFAULT = "all"

LIBRARY_RECENT_KEY = "library/recent"
LIBRARY_RECENT_LIMIT = 50

SHOW_AVAILABLE_DECKS_KEY = "library/show_available_decks"
SHOW_AVAILABLE_DECKS_DEFAULT = True

LIBRARY_DETAILS_PANE_KEY = "library/details_pane"
LIBRARY_DETAILS_PANE_DEFAULT = True

# The share of the Library's height a details pane below its list takes, as the user left it
LIBRARY_DETAILS_BELOW_SHARE_KEY = "library/details_below_share"
LIBRARY_DETAILS_BELOW_SHARE_DEFAULT = 0.6

LIBRARY_VIEW_KEY = "library/view"
LIBRARY_VIEW_DECKS = "decks"
LIBRARY_VIEW_NOTES = "notes"
LIBRARY_VIEW_READINGS = "readings"
LIBRARY_VIEW_ESOTERICA = "esoterica"
LIBRARY_VIEW_SPREADS = "spreads"
LIBRARY_VIEWS = (
    LIBRARY_VIEW_DECKS,
    LIBRARY_VIEW_READINGS,
    LIBRARY_VIEW_NOTES,
    LIBRARY_VIEW_SPREADS,
    LIBRARY_VIEW_ESOTERICA,
)
LIBRARY_VIEW_DEFAULT = LIBRARY_VIEW_DECKS

# Lists of family ids; an id this version doesn't know matches nothing and is kept
ESOTERICA_EXPANDED_KEY = "esoterica/expanded"
ESOTERICA_HIDDEN_KEY = "esoterica/hidden"

# The deck tab's details pane, and its deck makers' group inside it
DECK_PANE_OPEN_KEY = "deck_view/pane_open"
DECK_PANE_OPEN_DEFAULT = False
DECK_MAKERS_EXPANDED_KEY = "deck_view/makers_expanded"
DECK_MAKERS_EXPANDED_DEFAULT = False

EXPLORER_VISIBLE_KEY = "main_window/explorer_visible"
EXPLORER_VISIBLE_DEFAULT = True

# for the main window's size, and whether it was maximized
MAIN_WINDOW_GEOMETRY_KEY = "main_window/geometry"

# Whether the window opens on the Welcome tab, else on the Library
SHOW_WELCOME_KEY = "main_window/show_welcome"
SHOW_WELCOME_DEFAULT = True


def get_show_welcome(settings=None):
    settings = settings or get_settings()
    return settings.value(SHOW_WELCOME_KEY, SHOW_WELCOME_DEFAULT, type=bool)


def set_show_welcome(shown, settings=None):
    """Every place that shows the choice follows it"""
    settings = settings or get_settings()
    if get_show_welcome(settings) == bool(shown):
        return
    settings.setValue(SHOW_WELCOME_KEY, bool(shown))
    welcome_events().show_at_startup_changed.emit(bool(shown))


# Whether the Mac version checks for updates
UPDATES_CHECK_KEY = "updates/check_at_startup"
UPDATES_CHECK_DEFAULT = True
UPDATES_SKIPPED_KEY = "updates/skipped_version"
UPDATES_SKIPPED_DEFAULT = ""


def get_update_check(settings: QSettings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.value(UPDATES_CHECK_KEY, UPDATES_CHECK_DEFAULT, type=bool))


def set_update_check(enabled: bool, settings: QSettings | None = None) -> None:
    settings = settings or get_settings()
    settings.setValue(UPDATES_CHECK_KEY, bool(enabled))


def get_skipped_update(settings: QSettings | None = None) -> str:
    settings = settings or get_settings()
    return str(settings.value(UPDATES_SKIPPED_KEY, UPDATES_SKIPPED_DEFAULT, type=str))


def set_skipped_update(tag: str, settings: QSettings | None = None) -> None:
    settings = settings or get_settings()
    settings.setValue(UPDATES_SKIPPED_KEY, tag)


# for the Preferences window size
PREFERENCES_GEOMETRY_KEY = "preferences/geometry"

# for remembering the page that the user was last on
PREFERENCES_PAGE_KEY = "preferences/page"

# Followed by a command id; a list of keys in portable text, present only when not the defaults
SHORTCUTS_PREFIX = "shortcuts/"


def get_recent_decks():
    """Mapping of deck path -> last-opened epoch seconds."""
    raw = get_settings().value(LIBRARY_RECENT_KEY, "", type=str)
    if not raw:
        return {}
    try:
        recent = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    if not isinstance(recent, dict):
        return {}
    return {str(path): float(when) for path, when in recent.items() if _is_number(when)}


def record_deck_opened(deck_path, when=None):
    """Remember that `deck_path` was opened, for the library's recency sort."""
    if not deck_path:
        return
    recent = get_recent_decks()
    recent[str(deck_path)] = float(when if when is not None else time.time())
    if len(recent) > LIBRARY_RECENT_LIMIT:
        keep = sorted(recent.items(), key=lambda item: item[1], reverse=True)
        recent = dict(keep[:LIBRARY_RECENT_LIMIT])
    get_settings().setValue(LIBRARY_RECENT_KEY, json.dumps(recent))


def string_list(key):
    """A stored list, which QSettings may hand back as None, one bare str, or a list"""
    stored = get_settings().value(key)
    if stored is None:
        return []
    if isinstance(stored, str):
        return [stored] if stored else []
    return [str(item) for item in stored]


def get_esoterica_expanded():
    """The esoterica folds that are open, on every card"""
    return string_list(ESOTERICA_EXPANDED_KEY)


def get_esoterica_hidden():
    """The esoterica families the show menu has unchecked"""
    return string_list(ESOTERICA_HIDDEN_KEY)


def _set_esoterica_list(key, ids):
    get_settings().setValue(key, list(ids))
    esoterica_events().display_changed.emit()


def set_esoterica_expanded(ids):
    _set_esoterica_list(ESOTERICA_EXPANDED_KEY, ids)


def set_esoterica_hidden(ids):
    _set_esoterica_list(ESOTERICA_HIDDEN_KEY, ids)


def get_shortcut_keys(command_id):
    """The keys stored for a command, or None when it has its defaults"""
    key = SHORTCUTS_PREFIX + command_id
    if not get_settings().contains(key):
        return None
    return string_list(key)


def set_shortcut_keys(command_id, keys):
    """Store keys for a command, or None to return it to its defaults"""
    key = SHORTCUTS_PREFIX + command_id
    if keys is None:
        get_settings().remove(key)
    else:
        get_settings().setValue(key, list(keys))


def _is_number(value):
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True
