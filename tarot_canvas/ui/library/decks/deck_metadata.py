"""A deck's [deck] fields as the groups, rows and links its details pane shows"""

from collections.abc import Sequence
from typing import NamedTuple

from tarot_canvas.models.deck_types import Deck, DeckMetadata
from tarot_canvas.models.esoterica import TDM
from tarot_canvas.models.identifiers import resolve
from tarot_canvas.ui.dates import format_date
from tarot_canvas.ui.strings import DECK_VIEW, label_for, license_as_written, license_name
from tarot_canvas.ui.widgets.pane_text import display_address, is_link

LINK_PREFIX = "links."
RELATED_PREFIX = "related."


def _fields(*keys):
    return tuple((key, DECK_VIEW[f"field.{key}"]) for key in keys)


ABOUT_FIELDS = _fields(
    "description",
    "creator",
    "publisher",
    "published_date",
    "pattern",
    "card_size_mm",
    "product_ids",
    "tags",
    "website",
    "links.homepage",
    "links.artist",
    "links.buy",
    "links.source",
)

RIGHTS_FIELDS = _fields(
    "license", "rights_status", "redistribution", "derivation", "copyright", "attribution"
)

MAKERS_FIELDS = _fields(
    "identifier",
    "version",
    "schema_version",
    "packager",
    "pips",
    "artwork_language",
    "origin",
    "default_language",
    "metadata_language",
    "license_files",
    "created_date",
    "updated_date",
    "rights_status",
)

REGISTERED_RELS = ("companion", "surrogate_for", "expands")
RELATED_LABELS = tuple((rel, DECK_VIEW[f"rel.{rel}"]) for rel in REGISTERED_RELS)

ABOUT = "about"
RIGHTS = "rights"
RELATED = "related"
MAKERS = "makers"

# key, heading (None for none), fields; the related group's rows come from [deck].related
GROUPS = (
    (ABOUT, None, ABOUT_FIELDS),
    (RIGHTS, DECK_VIEW["section.rights"], RIGHTS_FIELDS),
    (RELATED, DECK_VIEW["section.related"], ()),
    (MAKERS, DECK_VIEW["section.makers"], MAKERS_FIELDS),
)

ALL_FIELDS = tuple(dict.fromkeys(f for _, _, fields in GROUPS for f in fields)) + RELATED_LABELS

DATE_KEYS = ("created_date", "updated_date", "published_date")
SHARING_KEYS = ("redistribution", "derivation")
# Derivation's own wording for the terms whose redistribution wording would misread
DERIVATION_TERMS = ("full", "surrogate")
LINE_LISTS = {
    "origin": lambda item: f"{item.system}: {item.term}",
    "product_ids": lambda item: f"{item.scheme}: {item.value}",
}


class Row(NamedTuple):
    label: str
    text: str
    key: str
    # Where in deck.toml the value was read: table keys, then a link's `rel` or a related
    # entry's index in [deck].related
    path: tuple


class Section(NamedTuple):
    key: str
    label: str | None
    rows: list  # of Row


def format_value(value):
    if value is None or isinstance(value, bool):
        return None if value is None else (DECK_VIEW["yes"] if value else DECK_VIEW["no"])

    if isinstance(value, list | tuple):
        parts = [format_value(item) for item in value]
        parts = [part for part in parts if part]
        return ", ".join(parts) if parts else None

    # skip sub-tables
    if isinstance(value, dict):
        return None

    text = str(value).strip()
    return text or None


def field_value(metadata, key):
    return None if key.startswith(LINK_PREFIX) else getattr(metadata, key)


def pattern_label(identifier):
    return label_for(f"pattern.{identifier}") if identifier else ""


def sharing_key(field, term):
    """The strings key for `term` as the `redistribution` or `derivation` row says it"""
    if field == "derivation" and term in DERIVATION_TERMS:
        return f"adapting.{term}"
    return f"sharing.{term}"


def is_web_address(value):
    return bool(value) and is_link(value)


def _number(value):
    return f"{value:g}"


def field_text(metadata, key):
    """What the row `key` shows, or None for no row."""
    if key in SHARING_KEYS:
        return DECK_VIEW[sharing_key(key, getattr(metadata, key))]
    if key == "pips":
        return None if metadata.pips == "unstated" else DECK_VIEW[f"pips.{metadata.pips}"]
    if key == "pattern":
        return pattern_label(metadata.pattern) or metadata.pattern
    if key == "card_size_mm":
        size = metadata.card_size_mm
        if size is None:
            return None
        return DECK_VIEW["card_size"].format(width=_number(size.width), height=_number(size.height))
    if key in LINE_LISTS:
        return "\n".join(map(LINE_LISTS[key], getattr(metadata, key))) or None

    addresses = [display_address(url) for url in links_for(key, metadata)]
    text = "\n".join(filter(None, [format_value(field_value(metadata, key)), *addresses]))
    if not text:
        return None
    if key in DATE_KEYS:
        return format_date(text)
    if key == "license":
        return license_name(text)
    return text


EXTRAS = "extras"


def _related_rows(
    metadata: DeckMetadata, decks: Sequence[Deck], entries: Sequence[object], extras: Sequence[Deck]
) -> list[Row]:
    rows = []
    for number, relation in enumerate(metadata.related):
        if relation.rel == "pattern":
            continue
        label = DECK_VIEW.get(f"rel.{relation.rel}", relation.rel)
        text = relation.title or _resolved_name(relation.target, decks, entries) or relation.target
        rows.append(Row(label, text, f"{RELATED_PREFIX}{number}", ("deck", "related", number)))
    if extras:
        # Not read from this deck's file: the surrogate decks that name it
        names = ", ".join(extra.metadata.name for extra in extras)
        rows.append(Row(DECK_VIEW["extras"], names, EXTRAS, ()))
    return rows


def _resolved_name(identifier, decks, entries):
    found = resolve(identifier, decks, entries)
    if found.deck is not None:
        return found.deck.metadata.name
    if found.entry is not None:
        return found.entry.name
    return None


def key_path(metadata, key):
    """The deck.toml path the row `key` reads"""
    if key.startswith(LINK_PREFIX):
        return ("deck", "links", key.removeprefix(LINK_PREFIX))
    if key.startswith(RELATED_PREFIX):
        return ("deck", "related", int(key.removeprefix(RELATED_PREFIX)))
    if key == "pattern":
        rels = [relation.rel for relation in metadata.related]
        return ("deck", "related", rels.index("pattern"))
    return ("deck", key)


def _belongs(metadata, group, key):
    """Whether `key` is drawn in `group`: some keys move with their value"""
    if key == "rights_status":
        # A web address is the licence row's link, or its own row there without one
        address = is_web_address(metadata.rights_status)
        if group == RIGHTS:
            return address and not metadata.license
        return not address
    return True


def detail_sections(
    metadata: DeckMetadata,
    decks: Sequence[Deck] = (),
    entries: Sequence[object] = (),
    extras: Sequence[Deck] = (),
) -> list[Section]:
    """The groups that have a row, in order; `decks` and `entries` name related decks, and
    `extras` are the surrogate decks hidden behind this one."""
    sections = []
    for group, label, fields in GROUPS:
        if group == RELATED:
            rows = _related_rows(metadata, decks, entries, extras)
        else:
            rows = [
                Row(field_label, text, field_key, key_path(metadata, field_key))
                for field_key, field_label in fields
                if _belongs(metadata, group, field_key)
                and (text := field_text(metadata, field_key))
            ]
        if rows:
            sections.append(Section(group, label, rows))
    return sections


def licence_link(metadata):
    """Where the licence row links: the rights status, when that is a web address"""
    return metadata.rights_status if is_web_address(metadata.rights_status) else None


def licence_tooltip(metadata: DeckMetadata) -> str:
    """The licence item's tooltip: the licence as written, what is passed on, and the credit"""
    tip = DECK_VIEW["licence_tooltip"].format(
        redistribution=DECK_VIEW[sharing_key("redistribution", metadata.redistribution)],
        derivation=DECK_VIEW[sharing_key("derivation", metadata.derivation)],
    )
    return "\n".join(
        filter(None, (license_as_written(metadata.license), tip, metadata.attribution))
    )


def row_identifier(metadata, key):
    """The deck or pattern identifier the row `key` names, if it names one."""
    if key == "pattern":
        return metadata.pattern
    if key.startswith(RELATED_PREFIX):
        return metadata.related[int(key.removeprefix(RELATED_PREFIX))].target
    return None


def reseat_note(metadata):
    """The note under a Marseille deck's pattern; other decks have none.

    Only Marseille's: a Rider-Waite-Smith reader is the one surprised by its VIII and XI.
    """
    return DECK_VIEW["reseat_note"] if metadata.pattern == TDM else None


def links_for(key, metadata):
    """URLs the detail row `key` presents."""
    if key.startswith(LINK_PREFIX):
        rel = key.removeprefix(LINK_PREFIX)
    elif key == "publisher":
        rel = "publisher"
    else:
        return []
    return [link.url for link in metadata.links if link.rel == rel]


def buy_link(metadata):
    """The first `buy` link as (url, title), or None."""
    for link in metadata.links:
        if link.rel == "buy":
            return link.url, link.title
    return None
