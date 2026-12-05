"""Which decks in the primary decks root were installed from the catalog (installs.toml)"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from tarot_canvas.models.deck_install import install_dir_name
from tarot_canvas.models.deck_types import Deck
from tarot_canvas.models.toml_files import load_cached, write_toml
from tarot_canvas.utils.path_helper import get_data_directory, get_decks_directory

if TYPE_CHECKING:
    from tarot_canvas.models.catalog import CatalogEntry

log = logging.getLogger(__name__)

INSTALLS_SUBPATH = "tarot-canvas/installs.toml"
DECKS = "decks"

# the [decks] table: a deck folder's name to its record, as stored
type Decks = dict[str, object]


@dataclass(frozen=True)
class InstallRecord:
    """A record for an installed deck"""

    identifier: str
    version: str
    sha256: str | None = None


def installs_file() -> Path:
    return get_data_directory(INSTALLS_SUBPATH)


def _root() -> Path:
    """The root dir the catalog writes to"""
    return get_decks_directory()[0]


def _load() -> dict[str, object] | None:
    """Load the table from installs.toml"""
    return load_cached(installs_file())


def _decks(table: dict[str, object]) -> Decks:
    section = table.get(DECKS)
    return section if isinstance(section, dict) else {}


def _record(raw: object) -> InstallRecord | None:
    match raw:
        case {"identifier": str(identifier), "version": str(version), "sha256": str(sha256)}:
            return InstallRecord(identifier, version, sha256)
        case {"identifier": str(identifier), "version": str(version)} if "sha256" not in raw:
            return InstallRecord(identifier, version)
        case _:
            return None


def _change(change: Callable[[Decks], bool]) -> bool:
    """Apply change(decks) to the stored [decks] table and write it"""
    table = _load()
    if table is None:
        log.warning("Not writing installs over unreadable %s", installs_file())
        return False
    decks = dict(_decks(table))
    if not change(decks):
        return False
    table = {**table, DECKS: decks}
    if not decks:
        del table[DECKS]
    try:
        write_toml(installs_file(), table)
    except OSError as error:
        log.warning("Could not write %s: %s", installs_file(), error)
        return False
    return True


def _as_table(identifier: str, version: str, sha256: str | None) -> dict[str, str]:
    entry = {"identifier": identifier, "version": version}
    if sha256 is not None:
        entry["sha256"] = sha256
    return entry


def record(dir_name: str, identifier: str, version: str, sha256: str | None = None) -> bool:
    """Remember that the folder dir_name in the primary root came from the catalog"""

    def change(decks: Decks) -> bool:
        decks[dir_name] = _as_table(identifier, version, sha256)
        return True

    return _change(change)


def forget(path: str | os.PathLike[str]) -> bool:
    """Drop the record of the deck folder at path, if it has one"""
    name = Path(path).name

    def change(decks: Decks) -> bool:
        return decks.pop(name, None) is not None

    return _change(change)


def _dir_name(deck: Deck) -> str | None:
    """The deck's folder name"""
    if not deck.root_path:
        return None
    path = Path(os.path.realpath(deck.root_path))
    if path.parent != Path(os.path.realpath(_root())):
        return None
    return path.name


def _believed(raw: object, deck: Deck) -> InstallRecord | None:
    found = _record(raw)
    if found is None or found.identifier != deck.metadata.identifier:
        return None
    return found


def installed(deck: Deck) -> InstallRecord | None:
    """The deck's believed record, or None"""
    name = _dir_name(deck)
    if name is None:
        return None
    table = _load() or {}
    return _believed(_decks(table).get(name), deck)


def adopt(entries: Iterable[CatalogEntry], decks: Iterable[Deck]) -> bool:
    """Go through our decks and adopt the ones that were installed from the catalog"""
    # catalog imports this module for is_installed
    from tarot_canvas.models.catalog import parse_version

    table = _load()
    if table is None:
        return False

    stored = _decks(table)

    by_dir: dict[str, CatalogEntry] = {}
    for entry in entries:
        try:
            by_dir.setdefault(install_dir_name(entry.identifier, entry.slug), entry)
        except ValueError:
            continue

    adopted: dict[str, dict[str, str]] = {}
    for deck in decks:
        name = _dir_name(deck)
        if name is None:
            continue

        entry = by_dir.get(name)
        if entry is None or _believed(stored.get(name), deck) is not None:
            continue

        # found a deck for the same dir

        identifier, version = deck.metadata.identifier, deck.metadata.version
        if identifier != entry.identifier or version is None:
            continue

        # candidate deck has the correct identifier now

        # check if they have a newer deck
        mine, theirs = parse_version(version), parse_version(entry.version)
        if mine is None or theirs is None or mine > theirs:
            continue

        adopted[name] = _as_table(entry.identifier, version, None)

    if not adopted:
        return False

    def change(decks: Decks) -> bool:
        decks.update(adopted)
        return True

    return _change(change)
