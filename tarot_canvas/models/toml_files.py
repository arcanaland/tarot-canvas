"""Our app's stored TOML files in ~/.local/share/tarot-canvas"""

import logging
import os
import time
import tomllib
from functools import lru_cache
from pathlib import Path

import tomli_w

from tarot_canvas.utils.files import write_atomic

log = logging.getLogger(__name__)

APP_TABLE = "land.arcana.tarotcanvas"
MAX_NUMBER = 1e9
MAX_NESTING = 32


def new_timestamped_dir(base):
    """A new folder in base named by the current time, stepping past a taken name"""
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time())
    while True:
        path = base / str(stamp)
        try:
            path.mkdir()
        except FileExistsError:
            stamp += 1
        else:
            return path


def _nesting(value):
    if isinstance(value, dict):
        children = value.values()
    elif isinstance(value, list):
        children = value
    else:
        return 0
    return 1 + max(map(_nesting, children), default=0)


def load_table(file):
    """The TOML file as a dict"""
    with open(file, "rb") as handle:
        try:
            table = tomllib.load(handle)
            too_deep = _nesting(table) > MAX_NESTING
        except RecursionError:
            too_deep = True
    if too_deep:
        raise ValueError("nested too deeply")
    return table


def _stamp(file: str | os.PathLike[str]) -> tuple[int, int, int] | None:
    try:
        status = os.stat(file)
    except OSError:
        return None
    return status.st_ino, status.st_mtime_ns, status.st_size


# keyed by the file's stat, so a write or a hand-edit is a miss; room for several files' tables
@lru_cache(maxsize=8)
def _parsed(file: str, stamp: tuple[int, int, int]) -> dict[str, object] | None:
    try:
        return load_table(file)
    except (OSError, ValueError) as error:
        log.warning("Reading nothing from unreadable %s: %s", file, error)
        return None


def load_cached(file: str | os.PathLike[str]) -> dict[str, object] | None:
    """The TOML file's table, {} when there is none, or None when it can't be read

    It is parsed once per change to the file. Callers share the table and must not mutate it.
    """
    stamp = _stamp(file)
    if stamp is None:
        return {}
    return _parsed(os.fspath(file), stamp)


def forget_cached() -> None:
    """Make the next load_cached read from disk, for a change the stat might not show"""
    _parsed.cache_clear()


def number(table, key, default=0.0):
    """table[key] as a float in range, else ValueError"""
    value = float(table.get(key, default))
    if not abs(value) <= MAX_NUMBER:  # nan compares false
        raise ValueError(f"{key} is out of range: {value}")
    return value


def write_toml(file, table):
    """Replace file with table as TOML, atomically"""
    write_atomic(file, tomli_w.dumps(table, multiline_strings=True))


# -- the app's own table: [app."land.arcana.tarotcanvas"] ---------------------------------


def app_table(table):
    """The app's own table in the TOML file"""
    apps = table.get("app")
    if apps is None:
        return {}
    if not isinstance(apps, dict):
        raise ValueError("app is not a table")
    ours = apps.get(APP_TABLE)
    if ours is None:
        return {}
    if not isinstance(ours, dict):
        raise ValueError(f"app.{APP_TABLE} is not a table")
    return ours


def version_of(ours):
    """The version in the app's own table (absent is 1), else ValueError"""
    version = ours.get("version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ValueError(f"bad version: {version!r}")
    return version


def take_app_fields(extra, keys):
    """The fields named by keys in extra's app table, taken out of it; ValueError if malformed

    What is left of the app's table stays in extra to round-trip, and an emptied table goes.
    """
    ours = app_table(extra)
    taken = {key: ours[key] for key in keys if key in ours}
    if APP_TABLE not in extra.get("app", {}):
        return taken
    rest = {key: value for key, value in ours.items() if key not in keys}
    apps = dict(extra["app"])
    if rest:
        apps[APP_TABLE] = rest
    else:
        del apps[APP_TABLE]
    if apps:
        extra["app"] = apps
    else:
        del extra["app"]
    return taken


def with_app_table(table, fields):
    """A copy of table whose app table holds fields, over what it held; other apps' tables are kept"""
    apps = dict(table.get("app", {}))
    ours = apps.get(APP_TABLE)
    apps[APP_TABLE] = {**(ours if isinstance(ours, dict) else {}), **fields}
    return {**table, "app": apps}
