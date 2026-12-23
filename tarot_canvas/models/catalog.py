import enum
import json
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from tarot_canvas.models import deck_installs
from tarot_canvas.models.deck_install import install_dir_name
from tarot_canvas.models.deck_types import Deck

INDEX_URL = "https://raw.githubusercontent.com/arcanaland/reference-decks/main/index.json"
INDEX_FORMAT = 1
SUPPORTED_SCHEMA_MAJORS = frozenset({1, 2})
INDEX_TTL = timedelta(hours=24)
# Decks published with the app, which update without asking
OWN_DECKS = "land.arcana/"

log = logging.getLogger(__name__)

_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)*")
_REQUIRED_TEXT = (
    "slug",
    "identifier",
    "name",
    "artist",
    "version",
    "schema_version",
    "license",
    "description",
)


@dataclass(frozen=True)
class CatalogEntry:
    slug: str
    identifier: str
    name: str
    artist: str
    version: str
    schema_version: str
    license: str
    attribution: str | None
    description: str
    card_count: int
    cover: str | None
    package_url: str
    package_size: int
    package_sha256: str


class _Rejected(ValueError):
    pass


class _Unsupported(_Rejected):
    """A well-formed entry this app can't load."""


def parse_index(data):
    """The entries of an index document."""
    return read_index(data) or []


def read_index(data):
    """Like parse_index but None when the document itself is unreadable."""
    try:
        doc = json.loads(data)
    except (ValueError, RecursionError):
        log.warning("index is not JSON; offering no decks")
        return None
    if not isinstance(doc, dict):
        log.warning("index is not a JSON object; offering no decks")
        return None
    fmt = doc.get("format")
    # bool is an int, and True == 1
    if type(fmt) is not int or fmt != INDEX_FORMAT:
        log.warning("index format %r is not %d; offering no decks", fmt, INDEX_FORMAT)
        return None
    decks = doc.get("decks")
    if not isinstance(decks, list):
        log.warning("index has no list of decks; offering no decks")
        return None

    entries = []
    for raw in decks:
        try:
            entries.append(_entry(raw))
        except _Unsupported as e:
            log.info("index entry %s hidden: %s", _label(raw), e)
        except _Rejected as e:
            log.warning("index entry %s dropped: %s", _label(raw), e)
    return entries


def _entry(raw):
    if not isinstance(raw, dict):
        raise _Rejected("not an object")
    for key in _REQUIRED_TEXT:
        _require(raw, key, str)
    attribution = _optional(raw, "attribution", str)
    cover = _optional(raw, "cover", str)
    card_count = _require(raw, "card_count", int)
    package = _require(raw, "package", dict)
    url = _require(package, "url", str)
    size = _require(package, "size", int)
    sha256 = _require(package, "sha256", str)

    try:
        install_dir_name(None, raw["slug"])
    except ValueError as e:
        raise _Rejected(f"slug: {e}") from e
    if not _is_https(url):
        raise _Rejected(f"package url is not https: {url!r}")
    if cover is not None and not _is_https(cover):
        raise _Rejected(f"cover is not https: {cover!r}")
    if not _SHA256.fullmatch(sha256):
        raise _Rejected(f"sha256 is not 64 hex characters: {sha256!r}")
    if size <= 0:
        raise _Rejected(f"package size is {size}")

    schema_version = raw["schema_version"]
    try:
        major = int(schema_version.split(".")[0])
    except ValueError as e:
        raise _Rejected(f"schema_version {schema_version!r}") from e
    if major not in SUPPORTED_SCHEMA_MAJORS:
        raise _Unsupported(f"schema_version {schema_version}")

    return CatalogEntry(
        slug=raw["slug"],
        identifier=raw["identifier"],
        name=raw["name"],
        artist=raw["artist"],
        version=raw["version"],
        schema_version=schema_version,
        license=raw["license"],
        attribution=attribution,
        description=raw["description"],
        card_count=card_count,
        cover=cover,
        package_url=url,
        package_size=size,
        package_sha256=sha256.lower(),
    )


def _require(obj, key, kind):
    if key not in obj:
        raise _Rejected(f"missing {key!r}")
    value = obj[key]
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise _Rejected(f"{key!r} is not {kind.__name__}")
    return value


def _optional(obj, key, kind):
    if obj.get(key) is None:
        return None
    return _require(obj, key, kind)


def _is_https(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and bool(parts.netloc)


def _label(raw):
    return repr(raw.get("slug")) if isinstance(raw, dict) else repr(raw)[:40]


def parse_version(text: object) -> tuple[int, ...] | None:
    """A deck version as a tuple to compare, or None; "0.10" comes after "0.4"."""
    if not isinstance(text, str) or not _VERSION.fullmatch(text):
        return None
    return tuple(int(part) for part in text.split("."))


def is_installed(entry: CatalogEntry, deck: Deck) -> bool:
    recorded = deck_installs.installed(deck)
    if recorded is not None:
        return recorded.identifier == entry.identifier

    # A guess, for display only: an updater trusts the record alone
    identifier = deck.metadata.identifier
    if identifier:
        return identifier == entry.identifier

    return Path(deck.root_path).name == entry.slug


def updates_itself(deck: Deck) -> bool:
    """Whether the deck is one the app keeps up to date"""
    return (deck.metadata.identifier or "").startswith(OWN_DECKS)


def is_newer(theirs: str, mine: str) -> bool:
    """Whether version theirs comes after mine; False if either is unparseable"""
    new, old = parse_version(theirs), parse_version(mine)
    return new is not None and old is not None and new > old


def update_for(deck: Deck, entries: Iterable[CatalogEntry]) -> CatalogEntry | None:
    """The entry that should replace an installed deck, or None"""
    if not updates_itself(deck):
        return None
    record = deck_installs.installed(deck)
    if record is None:
        return None
    return next(
        (
            entry
            for entry in entries
            if entry.identifier == record.identifier and is_newer(entry.version, record.version)
        ),
        None,
    )


def available_entries(entries, decks):
    decks = list(decks)
    return [entry for entry in entries if not any(is_installed(entry, d) for d in decks)]


@dataclass(frozen=True)
class IndexMeta:
    url: str
    etag: str | None
    checked_at: datetime
    app_version: str

    def to_dict(self):
        return {
            "url": self.url,
            "etag": self.etag,
            "checked_at": self.checked_at.astimezone(UTC).isoformat(),
            "app_version": self.app_version,
        }

    @classmethod
    def from_dict(cls, data):
        """The meta, or None if `data` isn't one."""
        if not isinstance(data, dict):
            return None
        url, etag, checked_at, app_version = (
            data.get(key) for key in ("url", "etag", "checked_at", "app_version")
        )
        if not all(isinstance(value, str) for value in (url, checked_at, app_version)):
            return None
        if etag is not None and not isinstance(etag, str):
            return None
        try:
            when = datetime.fromisoformat(checked_at)
        except ValueError:
            return None
        if when.tzinfo is None:
            return None
        return cls(url, etag, when.astimezone(UTC), app_version)


class IndexAction(enum.Enum):
    FETCH = "fetch"
    REVALIDATE = "revalidate"
    USE_CACHE = "use cache"


def index_action(meta, now, app_version, attempted_this_session, ttl=INDEX_TTL):
    """What to do about the cached index."""
    if attempted_this_session:
        return IndexAction.USE_CACHE  # one try per session, success or not
    if meta is None:
        return IndexAction.FETCH  # cold: nothing to show yet
    if meta.app_version != app_version:
        return IndexAction.REVALIDATE  # a new app may accept what the old one hid
    if now - meta.checked_at >= ttl:
        return IndexAction.REVALIDATE
    return IndexAction.USE_CACHE
