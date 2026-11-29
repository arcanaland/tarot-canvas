from tarot_canvas.models.identifiers import DECK, OTHER, PATTERN, Resolution, resolve
from tests.unit.test_library_model import catalog_entry, fake_deck

INSTALLED = "land.arcana/deck/installed"
CATALOGUED = "land.arcana/deck/catalogued"
BOTH = "land.arcana/deck/both"


def decks():
    return [
        fake_deck("Installed", identifier=INSTALLED),
        fake_deck("Both", identifier=BOTH),
    ]


def entries():
    return [catalog_entry("catalogued"), catalog_entry("both")]


def test_an_installed_deck_resolves_to_the_deck():
    library = decks()
    assert resolve(INSTALLED, library, entries()) == Resolution(DECK, deck=library[0])


def test_a_deck_only_in_the_catalog_resolves_to_its_entry():
    catalog = entries()
    assert resolve(CATALOGUED, decks(), catalog) == Resolution(DECK, entry=catalog[0])


def test_an_installed_deck_wins_over_its_catalog_entry():
    library = decks()
    assert resolve(BOTH, library, entries()) == Resolution(DECK, deck=library[1])


def test_a_deck_the_app_does_not_hold_resolves_to_nothing():
    assert resolve("land.arcana/deck/elsewhere", decks(), entries()) == Resolution(DECK)


def test_a_pattern_is_a_pattern():
    assert resolve("land.arcana/pattern/thoth", decks(), entries()).kind == PATTERN


def test_other_types_fragments_and_bare_realms_are_other():
    for identifier in (
        "land.arcana/esoterica/golden-dawn",
        "land.arcana/deck/installed#major_arcana.00",
        "land.arcana",
        "land.arcana/",
        "",
    ):
        assert resolve(identifier, decks(), entries()) == Resolution(OTHER), identifier
