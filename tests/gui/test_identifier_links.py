"""A linked identifier in a deck's details goes to what the app holds for it"""

import shutil

import pytest

from tarot_canvas.models.arcana_backend import load_deck
from tarot_canvas.models.esoterica import RWS
from tarot_canvas.settings import LIBRARY_VIEW_DECKS
from tarot_canvas.ui.catalog.client import deck_catalog
from tarot_canvas.ui.library.decks.model import EntryRole
from tarot_canvas.ui.library.tab import LibraryTab
from tarot_canvas.ui.main_window import MainWindow
from tarot_canvas.ui.tabs.deck_view_tab import DeckViewTab
from tests.conftest import MINIMAL_DECK_PATH
from tests.unit.test_library_model import catalog_entry

SOURCE = "x.test/deck/source"
TARGET = "x.test/deck/target"
CATALOGUED = "land.arcana/deck/aquatic-tarot"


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
