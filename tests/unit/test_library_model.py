from dataclasses import replace
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QLocale, Qt

from tarot_canvas.models.catalog import parse_index
from tarot_canvas.models.deck_types import Card, CardImage, CardKind, DeckMetadata
from tarot_canvas.ui.catalog.downloads import DeckState, deck_downloads
from tarot_canvas.ui.library.decks.model import (
    SORT_AUTHOR,
    SORT_RECENT,
    AuthorRole,
    CardCountRole,
    DeckFilterProxyModel,
    DeckListModel,
    DeckPathRole,
    DeckRole,
    EntryRole,
    HandmadeRole,
    MajorsOnlyRole,
    StateRole,
    is_majors_only,
)
from tarot_canvas.ui.library.roles import (
    SORT_COUNT,
    SORT_NAME,
    BadgeRole,
    CoverPathRole,
    SectionRole,
    SubtitleRole,
)
from tarot_canvas.ui.strings import DECK_VIEW, LIBRARY, failure_text
from tarot_canvas.utils.package_download import DownloadFailure, FailureKind
from tests.unit.test_catalog import index, raw_entry


def fake_deck(
    name,
    author="Unknown",
    majors=3,
    minors=0,
    images=True,
    path=None,
    identifier=None,
    **deck_fields,
):
    """`deck_fields` are more DeckMetadata fields: version, license, attribution, description"""

    def card(index, kind):
        path = f"/decks/{name}/{kind.value}/{index}.png"
        return Card(
            canonical_id=f"{kind.value}.{index}",
            kind=kind,
            display_name=str(index),
            position=index,
            images=(CardImage(path, "raster"),) if images else (),
        )

    cards = [card(i, CardKind.MAJOR) for i in range(majors)]
    cards += [card(i, CardKind.MINOR) for i in range(minors)]
    return SimpleNamespace(
        root_path=path or f"/decks/{name}",
        is_surrogate_deck=False,
        metadata=DeckMetadata(name=name, artist=author, identifier=identifier, **deck_fields),
        cards=tuple(cards),
        cards_of_kind=lambda kind: [c for c in cards if c.kind is kind],
    )


def catalog_entry(slug, **overrides):
    (entry,) = parse_index(index(raw_entry(slug, **overrides)))
    return entry


def test_majors_only_deck_is_marked_apart_from_its_author(qapp):
    deck = fake_deck("Share The Magic", author="Lila Hunnisett", majors=22, minors=0)
    model = DeckListModel([deck])
    row = model.index(0, 0)

    assert is_majors_only(deck)
    assert row.data(SubtitleRole) == "Lila Hunnisett"
    assert row.data(MajorsOnlyRole) is True
    assert row.data(Qt.ItemDataRole.ToolTipRole).splitlines() == [
        "Share The Magic",
        "Lila Hunnisett",
        LIBRARY["majors_only"],
    ]


def test_partial_deck_gets_no_label_rather_than_a_wrong_one(qapp):
    """Majors plus one suit is not 'majors only'; a wrong label is worse than none."""
    deck = fake_deck("Partial", majors=22, minors=14)
    model = DeckListModel([deck])
    row = model.index(0, 0)

    assert not is_majors_only(deck)
    assert row.data(SubtitleRole) == "Unknown"
    assert row.data(MajorsOnlyRole) is False


def test_full_deck_is_not_labelled_majors_only():
    assert not is_majors_only(fake_deck("Full", majors=22, minors=56))


def test_cover_prefers_the_fool_then_falls_back(qapp):
    model = DeckListModel([fake_deck("Deck", majors=3)])
    assert model.data(model.index(0, 0), CoverPathRole).endswith("major_arcana/0.png")


def test_cover_falls_back_to_any_card_with_art(qapp):
    deck = fake_deck("Deck", majors=0)
    deck.cards_of_kind = lambda kind: (
        [
            Card(
                canonical_id="major_arcana.05",
                kind=CardKind.MAJOR,
                display_name="5",
                position=5,
                images=(CardImage("/art/five.png", "raster"),),
            )
        ]
        if kind is CardKind.MAJOR
        else []
    )
    model = DeckListModel([deck])
    assert model.data(model.index(0, 0), CoverPathRole) == "/art/five.png"


def test_cover_is_none_when_no_card_has_art(qapp):
    model = DeckListModel([fake_deck("Artless", images=False)])
    assert model.data(model.index(0, 0), CoverPathRole) is None


def test_model_exposes_roles_the_delegate_paints(qapp):
    model = DeckListModel(
        [fake_deck("Rider-Waite-Smith", author="P. C. Smith", majors=22, minors=56)]
    )
    index = model.index(0, 0)
    assert model.data(index) == "Rider-Waite-Smith"
    assert model.data(index, SubtitleRole) == "P. C. Smith"
    assert model.data(index, AuthorRole) == "P. C. Smith"
    assert model.data(index, DeckRole).metadata.name == "Rider-Waite-Smith"


def test_model_row_count_is_flat(qapp):
    model = DeckListModel([fake_deck("A"), fake_deck("B")])
    assert model.rowCount() == 2
    assert model.rowCount(model.index(0, 0)) == 0


@pytest.fixture
def proxy(qapp):
    decks = [
        fake_deck("Zodiac", author="Alice", majors=22, minors=56),
        fake_deck("Aurora", author="Zeno", majors=22, minors=0),
        fake_deck("Marigold", author="Alice", majors=22, minors=14),
    ]
    model = DeckListModel(decks)
    proxy = DeckFilterProxyModel()
    proxy.setSourceModel(model)
    return proxy


def names(model):
    """The covers', not the headings'"""
    indexes = (model.index(row, 0) for row in range(model.rowCount()))
    return [index.data() for index in indexes if not index.data(SectionRole)]


def test_sort_by_name(proxy):
    proxy.set_sort_key(SORT_NAME)
    assert names(proxy) == ["Aurora", "Marigold", "Zodiac"]


def test_sort_by_author_breaks_ties_by_name(proxy):
    proxy.set_sort_key(SORT_AUTHOR)
    assert names(proxy) == ["Marigold", "Zodiac", "Aurora"]


def test_sort_by_card_count(proxy):
    proxy.set_sort_key(SORT_COUNT)
    assert names(proxy) == ["Aurora", "Marigold", "Zodiac"]


def test_sort_by_recent_puts_newest_first(proxy):
    from tarot_canvas.settings import LIBRARY_RECENT_KEY, get_settings, record_deck_opened

    # One QSettings store per process: a library test's real open would be newer than these
    get_settings().remove(LIBRARY_RECENT_KEY)
    record_deck_opened("/decks/Marigold", when=100)
    record_deck_opened("/decks/Zodiac", when=200)
    proxy.set_sort_key(SORT_RECENT)
    # Never-opened decks sort last, tied at 0 and ordered A-Z among themselves.
    assert names(proxy) == ["Zodiac", "Marigold", "Aurora"]


def test_search_matches_name_and_author_case_insensitively(proxy):
    proxy.set_sort_key(SORT_NAME)
    proxy.setFilterFixedString("aur")
    assert names(proxy) == ["Aurora"]

    proxy.setFilterFixedString("alice")
    assert names(proxy) == ["Marigold", "Zodiac"]

    proxy.setFilterFixedString("")
    assert len(names(proxy)) == 3


# -- ghosts: catalog decks not installed yet ------------------------------

AQUATIC = catalog_entry("aquatic-tarot")
ASCII = catalog_entry("ascii-tarot")


@pytest.fixture
def ghost_proxy(qapp):
    decks = [
        fake_deck("Zodiac", author="Alice", majors=22, minors=56),
        fake_deck("Aurora", author="Zeno", majors=22, minors=0),
        fake_deck("Marigold", author="Alice", majors=22, minors=14),
    ]
    model = DeckListModel(decks, entries=[ASCII, AQUATIC])
    proxy = DeckFilterProxyModel()
    proxy.setSourceModel(model)
    return proxy


@pytest.mark.parametrize("key", [SORT_NAME, SORT_AUTHOR, SORT_COUNT, SORT_RECENT])
def test_ghosts_trail_installed_decks_under_every_sort(ghost_proxy, key):
    """Recently opened sorts descending, which would put ghosts first."""
    ghost_proxy.set_sort_key(key)
    order = names(ghost_proxy)
    assert sorted(order[:3]) == ["Aurora", "Marigold", "Zodiac"]
    assert order[3:] == ["Aquatic Tarot", "Ascii Tarot"]


def test_a_ghost_has_no_deck_and_no_path(qapp):
    model = DeckListModel([], entries=[AQUATIC])
    ghost = model.index(0, 0)
    assert model.data(ghost) == "Aquatic Tarot"
    assert model.data(ghost, DeckRole) is None
    assert model.data(ghost, DeckPathRole) is None
    assert model.data(ghost, EntryRole) is AQUATIC
    assert model.data(ghost, StateRole) is DeckState.AVAILABLE
    assert model.data(ghost, SubtitleRole) == QLocale().formattedDataSize(AQUATIC.package_size)
    assert model.data(ghost, AuthorRole) == "Test Artist"
    assert model.data(ghost, CardCountRole) == 78
    assert model.data(ghost, CoverPathRole) is None  # not fetched yet


def test_an_installed_deck_is_installed_and_has_no_entry(qapp):
    model = DeckListModel([fake_deck("Zodiac")], entries=[AQUATIC])
    deck = model.index(0, 0)
    assert model.data(deck, StateRole) is DeckState.INSTALLED
    assert model.data(deck, EntryRole) is None


def test_search_finds_a_ghost_by_its_artist(ghost_proxy):
    ghost_proxy.set_sort_key(SORT_NAME)
    ghost_proxy.setFilterFixedString("test artist")
    assert names(ghost_proxy) == ["Aquatic Tarot", "Ascii Tarot"]


def test_an_entry_an_installed_deck_matches_has_no_row(qapp):
    installed = fake_deck("Aquatic", identifier=AQUATIC.identifier)
    model = DeckListModel([installed], entries=[AQUATIC, ASCII])
    assert names(model) == ["Aquatic", "Ascii Tarot"]


def test_installing_the_matching_deck_replaces_the_ghost(qapp):
    model = DeckListModel([], entries=[AQUATIC])
    assert model.data(model.index(0, 0), DeckRole) is None

    model.set_decks([fake_deck("Aquatic", identifier=AQUATIC.identifier)])
    assert names(model) == ["Aquatic"]
    assert model.data(model.index(0, 0), DeckRole) is not None


def test_set_entries_replaces_the_ghosts(qapp):
    model = DeckListModel([fake_deck("Zodiac")], entries=[AQUATIC])
    model.set_entries([AQUATIC, ASCII])
    assert names(model) == ["Zodiac", "Aquatic Tarot", "Ascii Tarot"]
    model.set_entries([])
    assert names(model) == ["Zodiac"]


def test_a_download_or_cover_change_repaints_only_its_row(qapp):
    model = DeckListModel([fake_deck("Zodiac")], entries=[AQUATIC, ASCII])
    changed = []
    model.dataChanged.connect(lambda top, bottom, *_: changed.append((top.row(), bottom.row())))

    model.download_changed(ASCII.slug)
    assert changed == [(2, 2)]

    changed.clear()
    model.cover_ready(AQUATIC.cover)
    assert changed == [(1, 1)]

    changed.clear()
    model.download_changed("not-in-the-catalog")
    assert changed == []


def test_a_failed_ghost_says_why_in_its_tooltip(qapp, fake_downloads):
    model = DeckListModel([], entries=[AQUATIC])
    deck_downloads().start(AQUATIC)
    failure = DownloadFailure(FailureKind.NETWORK, "offline")
    fake_downloads[0].failed.emit(failure)

    ghost = model.index(0, 0)
    assert model.data(ghost, StateRole) is DeckState.FAILED
    assert model.data(ghost, Qt.ItemDataRole.ToolTipRole) == failure_text(failure)


# -- handmade decks -------------------------------------------------------------------


@pytest.fixture
def handmade_paths(monkeypatch):
    """Paths is_handmade answers yes for"""
    from tarot_canvas.models import library_curation

    paths = set()
    monkeypatch.setattr(library_curation, "is_handmade", lambda path: path in paths)
    return paths


def handmade_and_installed(handmade_paths):
    made = fake_deck("Made", author="Me", majors=22, images=False, path="/decks/made")
    made.cards = (
        replace(made.cards[0], images=(CardImage("/decks/made/h70/0.png", "raster"),)),
        *made.cards[1:],
    )
    handmade_paths.add("/decks/made")
    return DeckListModel([made, fake_deck("Bought", author="Them", majors=22)])


def test_a_handmade_decks_row_counts_its_progress(handmade_paths):
    model = handmade_and_installed(handmade_paths)
    made = model.index(0, 0)
    count = DECK_VIEW["fill_count"].format(placed=1, expected=22)

    assert made.data(SubtitleRole) == "Me"
    assert made.data(BadgeRole) is None
    assert made.data(CardCountRole) == 1
    assert made.data(Qt.ItemDataRole.ToolTipRole).splitlines() == [
        "Made",
        "Me",
        LIBRARY["majors_only"],
        count,
        LIBRARY["handmade_tooltip"],
    ]
    assert made.data(HandmadeRole) is True


def test_an_installed_decks_row_is_unchanged(handmade_paths):
    model = handmade_and_installed(handmade_paths)
    bought = model.index(1, 0)

    assert bought.data(SubtitleRole) == "Them"
    assert bought.data(BadgeRole) is None
    assert bought.data(CardCountRole) == 22
    assert bought.data(Qt.ItemDataRole.ToolTipRole).splitlines() == [
        "Bought",
        "Them",
        LIBRARY["majors_only"],
    ]
    assert bought.data(HandmadeRole) is False
