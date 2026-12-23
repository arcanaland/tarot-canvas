"""Deck updates downloaded in one session and swapped in when the app next starts"""

from __future__ import annotations

import logging
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from tarot_canvas.models import deck_installs, staged_delete
from tarot_canvas.models.arcana_backend import load_deck
from tarot_canvas.models.catalog import CatalogEntry, is_newer
from tarot_canvas.models.deck_install import PARTIAL_SUFFIX, PREVIOUS_SUFFIX, replace_deck
from tarot_canvas.models.toml_files import load_table, write_toml
from tarot_canvas.utils.path_helper import get_decks_directory, get_staging_directory

log = logging.getLogger(__name__)

UPDATES = "updates"
MARKER_SUFFIX = ".toml"
# Another running copy of the app may still be using anything younger
LEFTOVER_AGE = 24 * 60 * 60


@dataclass(frozen=True)
class PendingUpdate:
    """What a waiting update's marker says"""

    identifier: str
    version: str
    sha256: str


def _updates_root() -> Path:
    return get_staging_directory() / UPDATES


def _marker(dir_name: str) -> Path:
    return _updates_root() / f"{dir_name}{MARKER_SUFFIX}"


def pending(dir_name: str) -> PendingUpdate | None:
    """The complete update waiting for the deck folder dir_name, or None"""
    if not (_updates_root() / dir_name).is_dir():
        return None
    try:
        table: object = load_table(_marker(dir_name))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log.warning("Ignoring the update for %s: %s", dir_name, e)
        return None
    match table:
        case {"identifier": str(identifier), "version": str(version), "sha256": str(sha256)}:
            return PendingUpdate(identifier, version, sha256)
        case _:
            log.warning("Ignoring the update for %s: malformed marker", dir_name)
            return None


def stage(unpacked: Path, dir_name: str, entry: CatalogEntry) -> None:
    """Keep the unpacked deck as dir_name's update; raises, and deletes it, if it isn't entry's"""
    try:
        identifier = load_deck(str(unpacked)).metadata.identifier
        if identifier != entry.identifier:
            raise ValueError(f"the package holds {identifier!r}, not {entry.identifier!r}")
        discard(dir_name)
        waiting = _updates_root() / dir_name
        waiting.parent.mkdir(parents=True, exist_ok=True)
        os.rename(unpacked, waiting)
    except BaseException:
        shutil.rmtree(unpacked, ignore_errors=True)
        raise
    # Last: a folder with no marker is incomplete
    write_toml(
        _marker(dir_name),
        {
            "identifier": entry.identifier,
            "version": entry.version,
            "sha256": entry.package_sha256,
        },
    )


def discard(dir_name: str) -> None:
    """Delete the update waiting for dir_name, if any"""
    _delete(_marker(dir_name))
    _delete(_updates_root() / dir_name)


def apply_pending() -> bool:
    """Swap in every waiting update, and say whether any deck changed"""
    names = [
        path.name.removesuffix(MARKER_SUFFIX)
        for path in _children(_updates_root())
        if path.name.endswith(MARKER_SUFFIX)
    ]
    # A list, so one deck's failure or success doesn't stop the rest
    return any([_apply(name) for name in names])


def _apply(dir_name: str) -> bool:
    update = pending(dir_name)
    if update is None:
        return False
    dest = get_decks_directory()[0] / dir_name
    if not _is_outdated(dest, update):
        log.info("Discarding the update for %s: nothing there to update", dir_name)
        discard(dir_name)
        return False
    try:
        replace_deck(_updates_root() / dir_name, dest)
    except Exception as e:
        log.exception("Could not update %s to %s: %s", dest, update.version, e)
        return False
    deck_installs.record(dir_name, update.identifier, update.version, update.sha256)
    discard(dir_name)
    log.info("Updated %s to %s", dest, update.version)
    return True


def _is_outdated(dest: Path, update: PendingUpdate) -> bool:
    """Whether dest is still the catalog's deck, at a version older than update"""
    try:
        record = deck_installs.installed(load_deck(str(dest)))
    except Exception as e:
        log.info("No deck to update at %s: %s", dest, e)
        return False
    return (
        record is not None
        and record.identifier == update.identifier
        and is_newer(update.version, record.version)
    )


def purge_leftovers(now: float | None = None) -> bool:
    """Clean up after a crash, and say whether a deck was put back"""
    now = time.time() if now is None else now
    restored = False
    for path in _children(get_decks_directory()[0]):
        hidden = path.name.startswith(".")
        if hidden and path.name.endswith(PREVIOUS_SUFFIX):
            restored |= _settle_previous(path)
        elif staged_delete.is_staged(path) or (hidden and path.name.endswith(PARTIAL_SUFFIX)):
            _delete_if_old(path, now)
    for path in _children(get_staging_directory()):
        if path.name != UPDATES:
            _delete_if_old(path, now)
    return restored


def _settle_previous(previous: Path) -> bool:
    """Put back the deck an interrupted swap set aside, or delete it if the swap finished"""
    name = previous.name.removeprefix(".").removesuffix(PREVIOUS_SUFFIX)
    dest = previous.with_name(name)
    if not name or os.path.lexists(dest):
        _delete(previous)
        return False
    try:
        os.rename(previous, dest)
    except OSError as e:
        log.warning("Could not restore %s: %s", dest, e)
        return False
    log.warning("Restored %s from an interrupted update", dest)
    return True


def _delete_if_old(path: Path, now: float) -> None:
    try:
        age = now - path.lstat().st_ctime
    except OSError:
        return
    if age > LEFTOVER_AGE:
        log.info("Deleting leftover %s", path)
        _delete(path)


def _delete(path: Path) -> None:
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    except OSError as e:
        log.warning("Could not delete %s: %s", path, e)


def _children(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except FileNotFoundError:
        return []
    except OSError as e:
        log.warning("Could not list %s: %s", folder, e)
        return []
