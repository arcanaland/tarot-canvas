"""What the app holds for a qualified identifier"""

from dataclasses import dataclass

DECK = "deck"
PATTERN = "pattern"
OTHER = "other"


@dataclass(frozen=True, slots=True)
class Resolution:
    kind: str  # DECK, PATTERN or OTHER
    deck: object = None  # an installed deck
    entry: object = None  # a CatalogEntry, when no installed deck has the identifier


def type_segment(identifier):
    """The path segment after the realm; None for a fragment or a bare realm."""
    if not identifier or "#" in identifier:
        return None
    _realm, _, path = identifier.partition("/")
    segment = path.split("/", 1)[0]
    return segment or None


def resolve(identifier, decks, entries):
    kind = type_segment(identifier)
    if kind == PATTERN:
        return Resolution(PATTERN)
    if kind != DECK:
        return Resolution(OTHER)
    for deck in decks:
        if deck.metadata.identifier == identifier:
            return Resolution(DECK, deck=deck)
    for entry in entries:
        if entry.identifier == identifier:
            return Resolution(DECK, entry=entry)
    return Resolution(DECK)
