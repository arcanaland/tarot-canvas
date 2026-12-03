"""A linked identifier in a deck's details goes to what the app holds for it"""

import shutil

import pytest

from tarot_canvas.models import esoterica
from tarot_canvas.models.arcana_backend import load_deck
from tarot_canvas.models.esoterica import RWS, EsotericaManager
from tarot_canvas.settings import LIBRARY_VIEW_DECKS, LIBRARY_VIEW_ESOTERICA
from tarot_canvas.ui.catalog.client import deck_catalog
from tarot_canvas.ui.library.decks.model import EntryRole
from tarot_canvas.ui.library.tab import LibraryTab
from tarot_canvas.ui.main_window import MainWindow
from tarot_canvas.ui.tabs.card_view_tab import CardViewTab
from tarot_canvas.ui.tabs.deck_view_tab import DeckViewTab
from tarot_canvas.utils.path_helper import BUNDLED_ESOTERICA_PATH
from tests.conftest import MINIMAL_DECK_PATH
from tests.unit.test_library_model import catalog_entry

SOURCE = "x.test/deck/source"
TARGET = "x.test/deck/target"
CATALOGUED = "land.arcana/deck/aquatic-tarot"
WAITE = "land.arcana/esoterica/waite-the-pictorial-key-to-the-tarot-1910"


def make_deck(root, name, identifier, related):
    shutil.copytree(MINIMAL_DECK_PATH, root)
    toml = (root / "deck.toml").read_text()
    head = f'identifier = "{identifier}"\nrelated = [{related}]\n'
    (root / "deck.toml").write_text(
        toml.replace('name = "Minimal Test Deck"', f'name = "{name}"\n{head}')
    )
    return load_deck(str(root))


@pytest.fixture
def decks(tmp_path):
    return [
        make_deck(
            tmp_path / "source",
            "Source Deck",
            SOURCE,
            f'{{ rel = "companion", target = "{TARGET}" }}, '
            f'{{ rel = "expands", target = "{CATALOGUED}" }}',
        ),
        make_deck(
            tmp_path / "target",
            "Target Deck",
            TARGET,
            f'{{ rel = "pattern", target = "{RWS}" }}',
        ),
    ]


@pytest.fixture
def window(qtbot, monkeypatch, stub_deck_library, decks):
    entries = [catalog_entry("aquatic-tarot")]
    stub_deck_library.decks = lambda: list(decks)
    monkeypatch.setattr(deck_catalog(), "entries", lambda: list(entries))
    window = MainWindow()
    qtbot.addWidget(window)
    return window


def tabs(window, kind):
    widgets = (window.tab_widget.widget(i) for i in range(window.tab_widget.count()))
    return [tab for tab in widgets if isinstance(tab, kind)]


def source_tab(window, decks):
    return window.new_deck_view_tab(deck_path=decks[0].root_path)


def test_an_installed_deck_link_opens_its_tab_and_then_raises_it(window, decks):
    source = source_tab(window, decks)
    source.header.identifier_activated.emit(TARGET)
    assert window.tab_widget.currentWidget().deck_path == decks[1].root_path

    window.tab_widget.setCurrentWidget(source)
    source.header.identifier_activated.emit(TARGET)
    assert len(tabs(window, DeckViewTab)) == 2
    assert window.tab_widget.currentWidget().deck_path == decks[1].root_path


def test_a_catalog_link_opens_the_library_on_decks_with_its_ghost_current(window, decks):
    source_tab(window, decks).header.identifier_activated.emit(CATALOGUED)
    (library,) = tabs(window, LibraryTab)
    assert window.tab_widget.currentWidget() is library
    assert library.current_view() == LIBRARY_VIEW_DECKS
    current = library.decks_page.list_view.currentIndex()
    assert current.data(EntryRole).identifier == CATALOGUED


def test_a_pattern_link_searches_the_decks_for_the_pattern(window, decks):
    target = window.new_deck_view_tab(deck_path=decks[1].root_path)
    target.header.identifier_activated.emit(RWS)
    (library,) = tabs(window, LibraryTab)
    assert library.current_view() == LIBRARY_VIEW_DECKS
    assert library.search_field.text() == "Rider-Waite-Smith"
    model = library.decks_page.list_model
    shown = [model.index(row, 0).data() for row in range(model.rowCount())]
    assert "Target Deck" in shown
    assert "Source Deck" not in shown


def test_a_reloaded_header_still_passes_links_on(window, decks):
    source = source_tab(window, decks)
    source.set_deck(decks[0])
    source.header.identifier_activated.emit(TARGET)
    assert window.tab_widget.currentWidget().deck_path == decks[1].root_path


def test_a_link_in_the_details_pane_routes_as_the_headers_do(window, decks):
    source = source_tab(window, decks)
    source.details.labels["related.0"].linkActivated.emit(TARGET)
    assert window.tab_widget.currentWidget().deck_path == decks[1].root_path


def test_a_reloaded_pane_still_passes_links_on(window, decks):
    source = source_tab(window, decks)
    source.set_deck(decks[0])
    source.details.labels["related.0"].linkActivated.emit(TARGET)
    assert window.tab_widget.currentWidget().deck_path == decks[1].root_path


# -- an esoterica source opens its row in the Library ------------------------------------------


@pytest.fixture
def bundled(monkeypatch):
    """The window's esoterica is only what ships with the app"""
    monkeypatch.setattr(esoterica, "_manager", EsotericaManager([BUNDLED_ESOTERICA_PATH]))


def test_a_source_link_opens_the_library_on_esoterica_with_its_row_selected(window, bundled):
    window.open_identifier(WAITE)

    (library,) = tabs(window, LibraryTab)
    assert window.tab_widget.currentWidget() is library
    assert library.current_view() == LIBRARY_VIEW_ESOTERICA
    page = library.esoterica_page
    assert page.list_view.selectionModel().isSelected(page.list_view.currentIndex())
    assert page.details_pane.details().identifier == WAITE
    assert library.details_pane_is_open()


def test_a_source_link_opens_the_details_pane_even_after_the_user_closed_it(window, bundled):
    library = window.new_library_tab(LIBRARY_VIEW_ESOTERICA)
    library.esoterica_page.select(WAITE)
    if library.details_pane_is_open():
        library.toggle_details_pane()
    assert not library.details_pane_is_open()

    window.open_identifier(WAITE)

    assert library.details_pane_is_open()
    assert library.esoterica_page.details_pane.details().identifier == WAITE


def test_a_source_link_reuses_the_library_and_clears_its_search(window, bundled):
    library = window.new_library_tab(LIBRARY_VIEW_DECKS)
    library.search_field.setText("no such deck")

    window.open_identifier(WAITE)

    assert tabs(window, LibraryTab) == [library]
    assert library.current_view() == LIBRARY_VIEW_ESOTERICA
    assert library.search_field.text() == ""
    assert library.esoterica_page.details_pane.details().identifier == WAITE


def test_a_deck_identifier_still_opens_its_deck(window, decks, bundled):
    window.open_identifier(TARGET)

    assert window.tab_widget.currentWidget().deck_path == decks[1].root_path
    assert tabs(window, LibraryTab) == []


def test_a_passage_byline_in_a_card_tab_routes_to_the_library(window, bundled):
    window.new_card_view_tab()
    (card_tab,) = tabs(window, CardViewTab)

    card_tab.esoterica_tab.source_activated.emit(WAITE)

    (library,) = tabs(window, LibraryTab)
    assert library.esoterica_page.details_pane.details().identifier == WAITE
