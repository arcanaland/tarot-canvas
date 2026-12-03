"""
This module is expected to become a thin call into arcana-tarot once that is done
"""

import logging
import os
import tomllib
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from tarot_canvas.models.card_ids import CANONICAL_CARD_IDS, COURTS, PIPS
from tarot_canvas.models.coverage import CellState
from tarot_canvas.models.esoterica_events import esoterica_events
from tarot_canvas.models.esoterica_registry import (
    CORRESPONDENCES,
    FAMILIES,
    GROUPS,
    PASSAGES,
    SYMBOLS,
    Role,
    is_malformed_reversed,
    role_of,
    sort_key,
)
from tarot_canvas.models.library_curation import esoterica_disabled, esoterica_pins
from tarot_canvas.utils.path_helper import BUNDLED_ESOTERICA_PATH, get_esoterica_directories

log = logging.getLogger(__name__)

SUPPORTED_SCHEMA_MAJORS = {"1"}

RWS = "land.arcana/pattern/rider-waite-smith"
TDM = "land.arcana/pattern/tarot-de-marseille"

# Where a card a source wrote for one pattern sits in a deck of the other: for a pair of
# patterns, canonical ID -> the ID the source wrote that card at
RESEATS = {
    frozenset({RWS, TDM}): {
        "major_arcana.08": "major_arcana.11",
        "major_arcana.11": "major_arcana.08",
    },
}


class NotReadReason(Enum):
    """Why a file that is a source was skipped"""

    NO_IDENTIFIER = "no_identifier"
    OLDER_FORMAT = "older_format"
    UNSUPPORTED_SCHEMA = "unsupported_schema"
    # A second file in one root declaring an identifier an earlier one there declared
    DUPLICATE_IN_ROOT = "duplicate_in_root"


@dataclass(frozen=True)
class NotRead:
    """A source the manager skipped. A file that doesn't parse is not a source, and isn't one."""

    path: Path
    root: Path
    reason: NotReadReason


class _Skipped(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Entry:
    """One passage, correspondence or symbol (exactly from TOML)."""

    slot: str
    key: str  # the full dotted entry key; a symbol's bare name
    role: Role | None  # None for a key the registry doesn't know
    value: str | int | float | bool | tuple
    label: str | None = None  # a symbol's printed heading, if the source gives one


@dataclass(frozen=True)
class GroupReading:
    """What a single source says about a group the card belongs to.."""

    group: str
    family: str
    entries: tuple[Entry, ...]


@dataclass(frozen=True)
class SourceReading:
    """Everything one source says about one card."""

    name: str
    author: str | None
    entries: tuple[Entry, ...]
    groups: tuple[GroupReading, ...]
    # The source is about the deck being read for
    about_deck: bool = False
    # The user pinned the source in the Library
    pinned: bool = False
    # The canonical ID the entries were read from, when it isn't the card's
    written_at: str | None = None
    # The source and the deck are of patterns with no known seating between them
    divergent: bool = False
    # The pattern the source declares, when it was read for a deck
    pattern: str | None = None
    # The source's [meta].identifier
    identifier: str | None = None


def _is_passage_text(value):
    return isinstance(value, str) and bool(value.strip())


def _is_passage_value(value):
    if isinstance(value, list):
        return bool(value) and all(_is_passage_text(item) for item in value)
    return _is_passage_text(value)


def _is_correspondence_scalar(value):
    if isinstance(value, str):
        return bool(value.strip())
    return isinstance(value, bool | int | float)


def _is_correspondence_value(value):
    if isinstance(value, list):
        return bool(value) and all(_is_correspondence_scalar(item) for item in value)
    return _is_correspondence_scalar(value)


_VALIDATORS = {
    PASSAGES: _is_passage_value,
    CORRESPONDENCES: _is_correspondence_value,
    SYMBOLS: _is_passage_text,
}


def _walk(table, prefix=""):
    """Yield (dotted key, value) for every leaf, in file order.."""
    for key, value in table.items():
        if isinstance(value, dict):
            yield from _walk(value, f"{prefix}{key}.")
        else:
            yield f"{prefix}{key}", value


def _is_legacy_symbols(key, value):
    """passages.symbols.<name>, the draft spelling of the symbols slot, which is no longer read"""
    return key == SYMBOLS and isinstance(value, dict)


def _has_legacy_symbols(target):
    passages = target.get(PASSAGES)
    if not isinstance(passages, dict):
        return False
    return any(_is_legacy_symbols(key, value) and value for key, value in passages.items())


def _has_malformed_reversed(target):
    passages = target.get(PASSAGES)
    if not isinstance(passages, dict):
        return False
    return any(is_malformed_reversed(key) for key, _ in _walk(passages))


def _items(slot, table):
    """(key, value, label) for every entry in a slot, in file order. Only a symbol has a label."""
    if slot != SYMBOLS:
        if slot == PASSAGES:
            table = {k: v for k, v in table.items() if not _is_legacy_symbols(k, v)}
        for key, value in _walk(table):
            yield key, value, None
        return
    # Each direct child is one symbol: a table with text, and its printed heading if it has one
    for name, symbol in table.items():
        if not isinstance(symbol, dict):
            symbol = {}
        label = symbol.get("label")
        yield name, symbol.get("text"), label if _is_passage_text(label) else None


def _flatten(target):
    """One target's passages, correspondences and symbols in registry order."""
    found = []
    file_index = 0
    for slot in (PASSAGES, CORRESPONDENCES, SYMBOLS):
        table = target.get(slot)
        if not isinstance(table, dict):
            continue
        for key, value, label in _items(slot, table):
            file_index += 1
            if not _VALIDATORS[slot](value):
                continue
            if isinstance(value, list):
                value = tuple(value)
            entry = Entry(slot, key, role_of(slot, key), value, label)
            found.append((sort_key(slot, key, file_index), entry))
    found.sort(key=lambda pair: pair[0])
    return tuple(entry for _, entry in found)


def _is_renderable(entries):
    return any(entry.role is not None for entry in entries)


def groups_for(card_id):
    """
    The builtin groups a canonical card ID belongs to, narrowest first.
    """
    parts = str(card_id).split(".")
    if parts[0] == "major_arcana":
        return ("arcana.major", "all")
    if parts[0] != "minor_arcana" or len(parts) != 3:
        return ("all",)

    _, suit, rank = parts
    groups = [f"suits.{suit}", f"ranks.{rank}"]

    # A custom rank is in neither class
    if rank in PIPS:
        groups.append("classes.pip")
    elif rank in COURTS:
        groups.append("classes.court")
    groups += ["arcana.minor", "all"]
    return tuple(groups)


def _custom_groups_for(groups, canonical):
    """A source's own groups that list the card, in file order."""
    custom = groups.get("custom")
    if not isinstance(custom, dict):
        return ()
    found = []
    for name, target in custom.items():
        if not isinstance(target, dict):
            continue
        cards = target.get("cards")
        if isinstance(cards, list) and canonical in cards:
            found.append(f"custom.{name}")
    return tuple(found)


def _group_target(groups, group):
    """The table for a group key such as suits.cups or all, or None."""
    node = groups
    for part in group.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node if isinstance(node, dict) else None


def _read_groups(groups, canonical):
    readings = []
    for group in _custom_groups_for(groups, canonical) + groups_for(canonical):
        target = _group_target(groups, group)
        if target is None:
            continue
        entries = _flatten(target)
        if _is_renderable(entries):
            readings.append(GroupReading(group, group.split(".", 1)[0], entries))
    return tuple(readings)


def _group_targets(groups):
    """Every group table in a source, whether or not any card is in it"""
    for family, node in groups.items():
        if not isinstance(node, dict):
            continue
        if family == "all":
            yield node
            continue
        yield from (target for target in node.values() if isinstance(target, dict))


def group_keys(source):
    """The keys of the groups a source writes something under, such as suits.cups or all, in
    file order"""
    for family, node in source["groups"].items():
        if not isinstance(node, dict):
            continue
        if family == "all":
            if node:
                yield family
            continue
        for name, target in node.items():
            if isinstance(target, dict) and target:
                yield f"{family}.{name}"


def _families_in(source):
    """The families a source has on some card or group"""
    found = set()
    targets = [target for target in source["cards"].values() if isinstance(target, dict)]
    for target in targets:
        found.update(FAMILIES.get(entry.role) for entry in _flatten(target))
    for target in _group_targets(source["groups"]):
        entries = _flatten(target)
        if _is_renderable(entries):
            found.add(GROUPS)
            found.update(FAMILIES.get(entry.role) for entry in entries)
    found.discard(None)
    return found


def _read_related(path, meta):
    """[meta].related as (the pattern or None, the frozenset of `about` targets)."""
    related = meta.get("related")
    # An overlay takes its relations from the source it translates
    if related is None or "translates" in meta:
        return None, frozenset()
    if not isinstance(related, list):
        log.warning("%s: [meta].related is not an array, so it is not read", path)
        return None, frozenset()

    patterns = []
    about = set()
    for entry in related:
        target = entry.get("target") if isinstance(entry, dict) else None
        if not isinstance(target, str) or not target.strip():
            log.warning("%s: an entry in [meta].related has no target; skipping it", path)
            continue
        if entry.get("rel") == "pattern":
            patterns.append(target.strip())
        elif entry.get("rel") == "about":
            about.add(target.strip())

    if len(patterns) > 1:
        log.warning(
            "%s: [meta].related names more than one pattern, so it is read as having none", path
        )
        patterns = []
    return (patterns[0] if patterns else None), frozenset(about)


def _is_deck_identifier(target):
    """<ns>/deck/<name>, as opposed to a pattern's <ns>/pattern/<name>"""
    parts = target.split("/")
    return len(parts) == 3 and parts[1] == "deck"


def _decks_about(source):
    return {target for target in source["about"] if _is_deck_identifier(target)}


def _is_shown_on(source, identifier):
    """A source about some decks is read only on one of them"""
    decks = _decks_about(source)
    return not decks or identifier in decks


def _seat(canonical, deck_pattern, source_pattern):
    """(the ID the source wrote this card at, whether the patterns have no known seating)"""
    if deck_pattern is None or source_pattern is None or deck_pattern == source_pattern:
        return canonical, False
    swaps = RESEATS.get(frozenset({deck_pattern, source_pattern}))
    if swaps is None:
        return canonical, True
    return swaps.get(canonical, canonical), False


def _read_source(path):
    """Parse one file, or return None if it isn't a source. Raises _Skipped for a source that
    is not read."""
    try:
        with open(path, "rb") as f:
            content = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        log.debug("Not readable as an esoterica source: %s (%s)", path, e)
        return None

    meta = content.get("meta")
    if not isinstance(meta, dict):
        meta = {}

    cards = content.get("card")

    if not isinstance(cards, dict):
        if "passages" in content or "id" in meta:
            log.warning(
                "%s: this is the older esoterica format, which is no longer read. "
                'Passages now live under [card."<canonical id>".passages].',
                path,
            )
            raise _Skipped(NotReadReason.OLDER_FORMAT)
        return None

    schema_version = meta.get("schema_version")
    if isinstance(schema_version, str):
        major = schema_version.split(".")[0]
        if major not in SUPPORTED_SCHEMA_MAJORS:
            log.warning("%s: schema_version %r is not supported; skipping", path, schema_version)
            raise _Skipped(NotReadReason.UNSUPPORTED_SCHEMA)

    groups = content.get("group")
    if not isinstance(groups, dict):
        groups = {}

    targets = [*cards.values(), *_group_targets(groups)]
    if any(_has_legacy_symbols(target) for target in targets if isinstance(target, dict)):
        log.warning(
            "%s: symbols under passages are a draft spelling, which is no longer read. "
            'Symbols now live under [card."<canonical id>".symbols.<name>], with text = "…".',
            path,
        )
    if any(_has_malformed_reversed(target) for target in targets if isinstance(target, dict)):
        log.warning(
            "%s: a passage named reversed, or reversed twice, names nothing, so it is not read. "
            'A reversed meaning is [card."<canonical id>".passages.reversed] with the upright '
            'key inside, such as advice.fortune_telling = "…".',
            path,
        )

    pattern, about = _read_related(path, meta)

    return {
        "path": path,
        "meta": meta,
        "pattern": pattern,
        "about": about,
        "cards": cards,
        "groups": groups,
        "name": meta.get("name") or path.stem,
        "author": meta.get("author") or None,
    }


def coverage(source):
    """One cell per canonical card"""
    states = []
    for card_id in CANONICAL_CARD_IDS:
        target = source["cards"].get(card_id)
        if not isinstance(target, dict) or not target:
            states.append(CellState.EMPTY)
        elif _is_renderable(_flatten(target)):
            states.append(CellState.FILLED)
        else:
            states.append(CellState.FAINT)
    return states


def _identifier(meta):
    identifier = meta.get("identifier")
    if isinstance(identifier, str) and identifier.strip():
        return identifier.strip()
    return None


def _is_bundled(root):
    """Whether a root is the esoterica that ships with the app"""
    try:
        return Path(root).resolve().is_relative_to(BUNDLED_ESOTERICA_PATH.resolve())
    except OSError:
        return False


class EsotericaManager:
    def __init__(self, roots=None):
        # None means the path helper's roots, looked up again at each load
        self._roots = roots
        # Keyed by [meta].identifier
        self.sources = {}
        # Sources skipped for a reason worth showing, in root order, then by path
        self.not_read = []
        # Identifier -> the paths of copies in later roots that its source shadows
        self.shadowed = {}
        self.load_sources(roots)

    def load_sources(self, roots=None):
        self.sources = {}
        self.not_read = []
        self.shadowed = {}

        if roots is None:
            roots = get_esoterica_directories()

        for index, root in enumerate(roots):
            root = Path(root)
            if index == 0:
                # Give the user somewhere to put files.
                os.makedirs(root, exist_ok=True)
            if not root.is_dir():
                continue

            included = _is_bundled(root)
            # Identifier -> the path that claimed it in this root
            claimed = {}
            for path in sorted(root.glob("**/*.toml")):
                try:
                    source = _read_source(path)
                except _Skipped as skipped:
                    self.not_read.append(NotRead(path, root, skipped.reason))
                    continue
                if source is None:
                    continue
                identifier = _identifier(source["meta"])
                if identifier is None:
                    log.warning("%s: [meta].identifier is missing, so it is not read", path)
                    self.not_read.append(NotRead(path, root, NotReadReason.NO_IDENTIFIER))
                    continue
                if identifier in claimed:
                    log.warning(
                        "%s and %s have the same identifier %r; only %s is read",
                        path,
                        claimed[identifier],
                        identifier,
                        claimed[identifier],
                    )
                    self.not_read.append(NotRead(path, root, NotReadReason.DUPLICATE_IN_ROOT))
                    continue
                if identifier in self.sources:
                    # An earlier root wins, and that is not a skip: the source is read
                    log.debug("%s: %r is shadowed by an earlier root", path, identifier)
                    self.shadowed.setdefault(identifier, []).append(path)
                    continue
                claimed[identifier] = path
                source["root"] = root
                # Shipped with the app, rather than put there by the user
                source["included"] = included
                source["families"] = frozenset(_families_in(source))
                source["coverage"] = coverage(source)
                self.sources[identifier] = source

        log.info("Loaded %s esoterica sources", len(self.sources))

    def reload(self):
        """Read every root again, for files added, removed or changed since the last load"""
        self.load_sources(self._roots)
        esoterica_events().sources_changed.emit()

    def in_order(self):
        """[(identifier, source), ...] for every source read"""
        pins = [key for key in esoterica_pins() if key in self.sources]
        pinned = set(pins)
        rest = sorted(
            (key for key in self.sources if key not in pinned),
            key=lambda key: (self.sources[key]["name"].casefold(), key),
        )
        return [(key, self.sources[key]) for key in (*pins, *rest)]

    def _enabled(self):
        """[(identifier, source), ...] in in_order()'s order, without the disabled"""
        disabled = set(esoterica_disabled())
        return [(key, source) for key, source in self.in_order() if key not in disabled]

    def has_sources(self):
        """Whether any source could be read, enabled or not. A file with no identifier, or in
        the older format, doesn't count."""
        return bool(self.sources)

    def has_enabled_sources(self):
        """Whether any source that could be read is turned on"""
        return bool(self._enabled())

    def families_present(self):
        """The family ids (and `groups`) some enabled source has on some card or group"""
        return frozenset().union(*(source["families"] for _, source in self._enabled()))

    def read_card(self, card_id, deck=None):
        """What every enabled source says about a card"""
        canonical = str(card_id).split(":", 1)[0]

        pins = set(esoterica_pins())
        sources = self._enabled()
        if deck is not None:
            identifier = deck.metadata.identifier
            sources = [
                (key, source)
                for key, source in sources
                if key in pins or _is_shown_on(source, identifier)
            ]

            def tier(item):
                key, source = item
                if key in pins:
                    return 0
                return 1 if identifier in _decks_about(source) else 2

            sources.sort(key=tier)

        readings = []
        for key, source in sources:
            about_deck = False
            written_at, divergent = canonical, False
            if deck is not None:
                about_deck = identifier in _decks_about(source)
                written_at, divergent = _seat(canonical, deck.metadata.pattern, source["pattern"])
            target = source["cards"].get(written_at)
            entries = _flatten(target) if isinstance(target, dict) else ()
            groups = _read_groups(source["groups"], canonical)
            if not _is_renderable(entries) and not groups:
                continue
            readings.append(
                SourceReading(
                    source["name"],
                    source["author"],
                    entries,
                    groups,
                    about_deck=about_deck,
                    pinned=key in pins,
                    written_at=written_at if written_at != canonical else None,
                    divergent=divergent,
                    pattern=source["pattern"] if deck is not None else None,
                    identifier=key,
                )
            )

        return readings


_manager = None


def get_esoterica_manager():
    global _manager
    if _manager is None:
        _manager = EsotericaManager()
    return _manager
