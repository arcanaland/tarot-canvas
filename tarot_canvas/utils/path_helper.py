"""Where each build keeps its data, cache and settings, and the shared roots it reads.

On the Mac the Flatpak's layout is copied under ~/Library, with the bundle identifier
playing the Flatpak app ID; everywhere else the XDG directories are used as-is.
"""

import os
import sys
from importlib.resources import files
from pathlib import Path

from xdg_base_dirs import xdg_cache_home, xdg_data_home

EXTERNAL_DECKS_PATH = Path(os.path.expanduser("~/.local/share/tarot/decks"))
EXTERNAL_ESOTERICA_PATH = Path(os.path.expanduser("~/.local/share/tarot/esoterica"))
BUNDLED_ESOTERICA_PATH = Path(str(files("tarot_canvas.resources").joinpath("esoterica")))
BUNDLED_SPREADS_PATH = Path(str(files("tarot_canvas.resources").joinpath("spreads")))

DEVEL_APP_ID = "land.arcana.TarotCanvas.Devel"


def _platform() -> str:
    return sys.platform


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_id() -> str:
    """The Mac build's identifier: a frozen bundle's own, or the Devel one.

    Outside a frozen app the main bundle is Python's (org.python.python under a
    framework build), so its identifier is not ours.
    """
    if not _is_frozen():
        return DEVEL_APP_ID

    from tarot_canvas.utils.bundle_name import bundle_identifier

    return bundle_identifier() or DEVEL_APP_ID


def _mac_library() -> Path:
    return Path.home() / "Library"


def _under(base_path: Path, app_specific_path: str | None) -> Path:
    if app_specific_path:
        return base_path / app_specific_path
    return base_path


def get_data_directory(app_specific_path: str | None = None) -> Path:
    if _platform() == "darwin":
        return _under(_mac_library() / "Application Support" / app_id(), app_specific_path)
    return _under(xdg_data_home(), app_specific_path)


def get_cache_directory(app_specific_path: str | None = None) -> Path:
    if _platform() == "darwin":
        return _under(_mac_library() / "Caches" / app_id(), app_specific_path)
    return _under(xdg_cache_home(), app_specific_path)


def _is_partitioned() -> bool:
    """Whether this build's root is its own, so the shared one must be added to read"""
    return os.path.exists("/.flatpak-info") or _platform() == "darwin"


def _external_decks_path() -> Path:
    if _platform() == "darwin":
        return _mac_library() / "Application Support" / "tarot" / "decks"
    return EXTERNAL_DECKS_PATH


def _external_esoterica_path() -> Path:
    if _platform() == "darwin":
        return _mac_library() / "Application Support" / "tarot" / "esoterica"
    return EXTERNAL_ESOTERICA_PATH


def get_decks_directory() -> list[Path]:
    """
    Returns all valid locations for tarot decks.

    The primary location is per-build (see get_data_directory). Under Flatpak and on
    the Mac the shared external library is appended as a secondary, read-only location.
    """
    paths = [get_data_directory("tarot/decks")]

    if _is_partitioned():
        paths.append(_external_decks_path())

    return paths


def get_staging_directory():
    """Where deck containers are unpacked"""
    return get_data_directory("tarot/.staging")


def get_esoterica_directories() -> list[Path]:
    """
    Returns all valid locations for esoterica sources, most specific first.

    The first is per-build and the only one ever written. Under Flatpak and on the Mac
    the shared external library follows it. The last ships with the app and is read-only.
    """
    paths = [get_data_directory("tarot/esoterica")]

    if _is_partitioned():
        paths.append(_external_esoterica_path())

    paths.append(BUNDLED_ESOTERICA_PATH)

    return paths
