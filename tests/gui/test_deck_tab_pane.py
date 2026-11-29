"""The deck tab's details pane: docked right of the page, closed until asked for"""

import pytest

from tarot_canvas.settings import DECK_MAKERS_EXPANDED_KEY, DECK_PANE_OPEN_KEY, get_settings
from tarot_canvas.ui.library.decks.header import DetailsForm
from tarot_canvas.ui.tabs.deck_view_tab import DeckViewTab
from tests.conftest import MINIMAL_DECK_PATH


@pytest.fixture(autouse=True)
def no_stored_pane():
    """Qt resolves the QSettings path once per process, so the file outlives a test."""
    for key in (DECK_PANE_OPEN_KEY, DECK_MAKERS_EXPANDED_KEY):
        get_settings().remove(key)
    yield
    for key in (DECK_PANE_OPEN_KEY, DECK_MAKERS_EXPANDED_KEY):
        get_settings().remove(key)


def shown(qtbot, deck_path=MINIMAL_DECK_PATH, width=1000, height=700):
    tab = DeckViewTab(str(deck_path))
    qtbot.addWidget(tab)
    tab.resize(width, height)
    tab.show()
    qtbot.waitExposed(tab)
    return tab


def test_the_pane_starts_closed_and_its_toggle_is_on_the_header(qtbot):
    tab = shown(qtbot)
    assert not tab.pane.is_open()
    assert not tab.pane_action.isChecked()
    assert tab.header.pane_button.defaultAction() is tab.pane_action
    assert isinstance(tab.details, DetailsForm)
    assert tab.details.parentWidget() is tab.pane.widget()


def test_toggling_the_pane_is_remembered(qtbot):
    first = shown(qtbot)
    first.pane_action.trigger()
    assert first.pane.is_open()
    assert get_settings().value(DECK_PANE_OPEN_KEY, False, type=bool)

    second = shown(qtbot)
    assert second.pane.is_open()
    assert second.pane_action.isChecked()

    second.pane_action.trigger()
    assert not second.pane.is_open()
    assert not get_settings().value(DECK_PANE_OPEN_KEY, True, type=bool)


def test_the_deck_makers_group_starts_collapsed_in_the_pane(qtbot):
    tab = shown(qtbot)
    tab.pane_action.trigger()
    assert not tab.details.makers_expanded()
    assert not tab.details.labels["version"].isVisibleTo(tab)


def test_a_reload_rebuilds_the_rows_and_keeps_the_pane_as_it_was(qtbot):
    tab = shown(qtbot)
    tab.pane_action.trigger()
    tab.details.set_makers_expanded(True)
    before = tab.details

    tab.set_deck(tab.deck)

    assert tab.details is not before
    assert tab.details.parentWidget() is tab.pane.widget()
    assert tab.pane.is_open()
    assert tab.details.makers_expanded()
    assert "version" in tab.details.labels
    assert tab.header.pane_button.defaultAction() is tab.pane_action


def test_the_page_not_the_toolbar_takes_the_tabs_spare_height(qtbot):
    tab = shown(qtbot, height=1200)
    toolbar = tab.search_field.parentWidget()
    assert toolbar.height() < 2 * tab.search_field.sizeHint().height() + 32
    assert tab.splitter.height() > tab.height() - toolbar.height() - 32


def test_a_long_address_does_not_widen_the_pane_past_its_width(qtbot):
    tab = shown(qtbot, width=1400)
    tab.pane_action.trigger()
    tab.details.labels["version"].setText("x" * 400)
    assert tab.details.minimumSizeHint().width() < tab.pane.width()
