"""Which decks in the primary decks root were installed from the catalog (stored in installs.toml)

A record proves only that the folder came from the catalog, and it is believed only while the
deck in that folder still declares the record's identifier.
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from tarot_canvas.models.deck_install import install_dir_name
from tarot_canvas.models.toml_files import load_table, write_toml
from tarot_canvas.utils.path_helper import get_data_directory, get_decks_directory

log = logging.getLogger(__name__)

INSTALLS_SUBPATH = "tarot-canvas/installs.toml"
DECKS = "decks"

# (the file and its stat when read, its table); a write or a hand-edit changes the stat
_cache = None


@dataclass(frozen=True)
class Record:
    identifier: str
    version: str
    sha256: str | None = None


def installs_file():
    return get_data_directory(INSTALLS_SUBPATH)


def _root():
    """The only root the catalog writes to"""
    return get_decks_directory()[0]


def _stamp(file):
    try:
        status = os.stat(file)
    except OSError:
        return None
    return status.st_ino, status.st_mtime_ns, status.st_size


def _load():
    """The file's table, {} when there is none, or None when it can't be read

    The catalog asks once per entry and deck, so a table is parsed once per change to the file.
    """
    global _cache
    file = installs_file()
    stamp = _stamp(file)
    if stamp is None:
        _cache = None
        return {}
    if _cache is not None and _cache[0] == (file, stamp):
        return _cache[1]
    try:
        table = load_table(file)
    except (OSError, ValueError) as error:
        log.warning("Reading no installs from unreadable %s: %s", file, error)
        table = None
    _cache = ((file, stamp), table)
    return table


def _decks(table):
    section = table.get(DECKS)
    return section if isinstance(section, dict) else {}


def _record(raw):
    if not isinstance(raw, dict):
        return None
    identifier, version, sha256 = raw.get("identifier"), raw.get("version"), raw.get("sha256")
    if not isinstance(identifier, str) or not isinstance(version, str):
        return None
    if sha256 is not None and not isinstance(sha256, str):
        return None
    return Record(identifier, version, sha256)


def _change(change):
    """Apply change(decks) to the stored [decks] table and write it if change says so

    An unreadable file is never overwritten, so a typo never loses the other records.
    """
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


def _as_table(identifier, version, sha256):
    entry = {"identifier": identifier, "version": version}
    if sha256 is not None:
        entry["sha256"] = sha256
    return entry


def record(dir_name, identifier, version, sha256=None):
    """Remember that the folder dir_name in the primary root came from the catalog"""

    def change(decks):
        decks[dir_name] = _as_table(identifier, version, sha256)
        return True

    return _change(change)


def forget(path):
    """Drop the record of the deck folder at path, if it has one"""
    name = Path(path).name

    def change(decks):
        return decks.pop(name, None) is not None

    return _change(change)


def _dir_name(deck):
    """The deck's folder name, or None if it isn't directly under the primary root"""
    if not deck.root_path:
        return None
    path = Path(os.path.realpath(deck.root_path))
    if path.parent != Path(os.path.realpath(_root())):
        return None
    return path.name


def _believed(raw, deck):
    found = _record(raw)
    if found is None or found.identifier != deck.metadata.identifier:
        return None
    return found


def installed(deck):
    """The deck's believed record, or None"""
    name = _dir_name(deck)
    if name is None:
        return None
    table = _load() or {}
    return _believed(_decks(table).get(name), deck)


def adopt(entries, decks):
    """Record each unrecorded deck an index entry vouches for; writes once at most

    A deck is adopted when it sits in the primary root under the entry's directory name, declares
    the entry's identifier, and its version is no newer than the entry's. It is recorded with its
    own version and no sha256, since its package was never seen.
    """
    # catalog imports this module for is_installed
    from tarot_canvas.models.catalog import parse_version

    table = _load()
    if table is None:
        return False
    stored = _decks(table)

    by_dir = {}
    for entry in entries:
        try:
            by_dir.setdefault(install_dir_name(entry.identifier, entry.slug), entry)
        except ValueError:
            continue

    adopted = {}
    for deck in decks:
        name = _dir_name(deck)
        entry = by_dir.get(name)
        if entry is None or _believed(stored.get(name), deck) is not None:
            continue
        identifier, version = deck.metadata.identifier, deck.metadata.version
        if identifier != entry.identifier:
            continue
        mine, theirs = parse_version(version), parse_version(entry.version)
        if mine is None or theirs is None or mine > theirs:
            continue
        adopted[name] = _as_table(identifier, version, None)

    if not adopted:
        return False

    def change(decks):
        decks.update(adopted)
        return True

    return _change(change)
