from functools import lru_cache
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QItemSelectionModel, QPoint, Qt
from PyQt6.QtWidgets import QFrame, QListView, QMenu

from tarot_canvas.models.catalog import INDEX_URL
from tarot_canvas.settings import (
    LIBRARY_DENSITY_KEY,
    LIBRARY_DETAILS_PANE_KEY,
    LIBRARY_SORT_KEY,
    LIBRARY_VIEW_SPREADS,
    SHOW_AVAILABLE_DECKS_KEY,
    get_settings,
)
from tarot_canvas.ui import units
from tarot_canvas.ui.catalog import client as catalog_client
from tarot_canvas.ui.catalog.client import DeckCatalog, deck_catalog
from tarot_canvas.ui.catalog.downloads import DeckState, deck_downloads
from tarot_canvas.ui.library.decks.model import (
    SORT_AUTHOR,
    DeckRole,
    EntryRole,
    ProgressRole,
    StateRole,
)
from tarot_canvas.ui.library.roles import CoverPathRole
from tarot_canvas.ui.library.spreads.model import SpreadPathRole
from tarot_canvas.ui.library.tab import LibraryTab
from tarot_canvas.ui.strings import DOWNLOAD, LIBRARY
from tests.gui.test_catalog_client import FakeTransport
from tests.gui.test_spreads_view import index_of, menu_button_centre, store, two_slots
from tests.keys import combination
from tests.unit.test_catalog import index, raw_entry
from tests.unit.test_library_model import catalog_entry, fake_deck

DECKS = [
    fake_deck("Zodiac", author="Alice", majors=22, minors=56),
    fake_deck("Aurora", author="Zeno", majors=22, minors=0),
]


@lru_cache(maxsize=1)
def _reference_deck():
    from tarot_canvas.models.arcana_backend import load_deck
    from tests.conftest import MINIMAL_DECK_PATH

    return load_deck(str(MINIMAL_DECK_PATH))


def deck_library_stub(decks):
    """The notes list draws the reference deck, so a library needs one either way."""
    return SimpleNamespace(
        decks=lambda: list(decks),
        installed=lambda: list(decks),
        extras=lambda: (),
        reference=_reference_deck,
        rescan=lambda: None,
    )


def stub_deck_library(monkeypatch, stub):
    """The tab reads the reference deck, its Decks page every deck"""
    for module in ("tarot_canvas.ui.library.tab", "tarot_canvas.ui.library.decks.page"):
        monkeypatch.setattr(f"{module}.deck_library", stub)


@pytest.fixture
def library(qtbot, monkeypatch):
    stub_deck_library(monkeypatch, deck_library_stub(DECKS))
    tab = LibraryTab()
    qtbot.addWidget(tab)
    return tab


def names(tab):
    return [
        tab.decks_page.list_model.index(row, 0).data()
        for row in range(tab.decks_page.list_model.rowCount())
    ]


def test_the_view_draws_no_frame_of_its_own(library):
    assert library.decks_page.list_view.frameShape() == QFrame.Shape.NoFrame
    assert library.decks_page.list_view.viewMode() == QListView.ViewMode.IconMode


def test_no_stylesheet_hardcodes_colours(library):
    assert library.styleSheet() == ""
    assert library.decks_page.list_view.styleSheet() == ""
    assert library.sidebar.styleSheet() == ""
    assert library.notes_page.list_view.styleSheet() == ""
    assert library.notes_page.details_pane.styleSheet() == ""


def test_the_grid_is_not_capped_at_four_columns(library):
    assert library.decks_page.list_view.resizeMode() == QListView.ResizeMode.Adjust
    assert library.decks_page.list_view.isWrapping()


def test_search_filters_the_view(library, qtbot):
    library.search_field.setText("aur")
    assert names(library) == ["Aurora"]

    library.search_field.setText("alice")
    assert names(library) == ["Zodiac"]

    library.search_field.clear()
    assert sorted(names(library)) == ["Aurora", "Zodiac"]


def test_empty_search_result_shows_a_message_instead_of_a_blank_grid(library):
    library.search_field.setText("nothing matches this")
    assert library.decks_page.empty_label.isVisibleTo(library)
    assert not library.decks_page.list_view.isVisibleTo(library)

    library.search_field.clear()
    assert not library.decks_page.empty_label.isVisibleTo(library)


def test_selection_emits_deck_selected(library, qtbot):
    index = library.decks_page.list_model.index(0, 0)
    with qtbot.waitSignal(library.decks_page.deck_selected, timeout=1000) as blocker:
        library.decks_page.list_view.selectionModel().setCurrentIndex(
            index, QItemSelectionModel.SelectionFlag.ClearAndSelect
        )
    assert blocker.args[0] is index.data(DeckRole)


def test_activation_opens_the_deck_in_a_tab(library, monkeypatch):
    opened = []
    monkeypatch.setattr(
        library,
        "window",
        lambda: SimpleNamespace(new_deck_view_tab=lambda deck_path: opened.append(deck_path)),
    )

    index = library.decks_page.list_model.index(0, 0)
    library.decks_page.list_view.activated.emit(index)
    assert opened == [index.data(DeckRole).root_path]


def test_activation_records_recency(library, monkeypatch):
    from tarot_canvas.settings import get_recent_decks

    monkeypatch.setattr(library, "window", lambda: SimpleNamespace())
    index = library.decks_page.list_model.index(0, 0)
    library.decks_page.list_view.activated.emit(index)

    assert index.data(DeckRole).root_path in get_recent_decks()


def test_sort_and_density_persist(library, qtbot):
    library.sort_combo.setCurrentIndex(library.sort_combo.findData(SORT_AUTHOR))
    # It opens at Large, the Library's default
    library.zoom_slider.out_button.click()

    settings = get_settings()
    assert settings.value(LIBRARY_SORT_KEY, type=str) == SORT_AUTHOR
    assert settings.value(LIBRARY_DENSITY_KEY, type=str) == units.DENSITY_MEDIUM
    assert library.decks_page.row_delegate.density == units.DENSITY_MEDIUM
    assert names(library) == ["Zodiac", "Aurora"]


def test_saved_density_is_restored_on_a_new_tab(library, qtbot, monkeypatch):
    library.zoom_slider.slider.setValue(units.DENSITIES.index(units.DENSITY_SMALL))

    stub_deck_library(monkeypatch, deck_library_stub(DECKS))
    reopened = LibraryTab()
    qtbot.addWidget(reopened)
    assert reopened.decks_page.row_delegate.density == units.DENSITY_SMALL


def test_refresh_keeps_the_selected_deck_selected(library):
    index = library.decks_page.list_model.index(0, 0)
    library.decks_page.list_view.selectionModel().setCurrentIndex(
        index, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )
    selected = library.decks_page.current_deck()

    library.decks_page.refresh()
    assert library.decks_page.current_deck() is selected


def test_keyboard_navigation_reaches_the_grid(library, qtbot):
    library.show()
    qtbot.waitExposed(library)
    library.decks_page.list_view.setFocus()
    library.decks_page.list_view.setCurrentIndex(library.decks_page.list_model.index(0, 0))
    qtbot.keyClick(library.decks_page.list_view, Qt.Key.Key_Right)
    assert library.decks_page.list_view.currentIndex().row() == 1


def test_decks_changed_refreshes_an_open_library(qtbot, monkeypatch):
    from tarot_canvas.models.deck_events import deck_events

    decks = list(DECKS)
    stub_deck_library(monkeypatch, deck_library_stub(decks))
    tab = LibraryTab()
    qtbot.addWidget(tab)
    assert tab.decks_page.list_model.rowCount() == 2

    decks.append(fake_deck("Aquatic", author="Andreas", majors=22, minors=56))
    deck_events().decks_changed.emit()

    assert "Aquatic" in names(tab)


def test_decks_changed_after_a_library_is_deleted_does_not_crash(qtbot, monkeypatch):
    from PyQt6 import sip
    from PyQt6.QtCore import QCoreApplication, QEvent

    from tarot_canvas.models.deck_events import deck_events

    stub_deck_library(monkeypatch, deck_library_stub(DECKS))
    tab = LibraryTab()
    tab.show()
    tab.close()
    tab.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert sip.isdeleted(tab)

    deck_events().decks_changed.emit()
    qtbot.wait(10)


def test_decks_changed_after_a_library_is_closed_does_not_crash(qtbot, monkeypatch):
    """A closed tab is removeTab'd, not deleted, so it lives on hidden and refreshes."""
    from tarot_canvas.models.deck_events import deck_events

    stub_deck_library(monkeypatch, deck_library_stub(DECKS))
    tab = LibraryTab()
    qtbot.addWidget(tab)
    tab.show()
    tab.close()

    deck_events().decks_changed.emit()
    assert tab.decks_page.list_model.rowCount() == 2


# -- ghosts --------------------------------------------------------------

AQUATIC = catalog_entry("aquatic-tarot")
INDEX_BODY = index(raw_entry("aquatic-tarot"))


@pytest.fixture(autouse=True)
def switches_unset(qapp):
    """QSettings is shared across the process, so a test that turns a switch off leaks."""
    for key in (SHOW_AVAILABLE_DECKS_KEY, LIBRARY_DETAILS_PANE_KEY):
        get_settings().remove(key)
    yield
    for key in (SHOW_AVAILABLE_DECKS_KEY, LIBRARY_DETAILS_PANE_KEY):
        get_settings().remove(key)


@pytest.fixture
def installed(monkeypatch):
    decks = list(DECKS)
    stub_deck_library(monkeypatch, deck_library_stub(decks))
    return decks


@pytest.fixture
def transport(monkeypatch, tmp_path):
    """The app-wide catalog, answering from a transport the test drives."""
    fake = FakeTransport()
    catalog = DeckCatalog(transport=fake, cache_dir=tmp_path / "catalog")
    monkeypatch.setattr(catalog_client, "_instance", catalog)
    return fake


@pytest.fixture
def ghost_library(qtbot, installed, transport):
    tab = LibraryTab()
    qtbot.addWidget(tab)
    transport.reply(INDEX_URL, body=INDEX_BODY, etag='"v1"')
    return tab


def ghost_of(tab):
    for row in range(tab.decks_page.list_model.rowCount()):
        index = tab.decks_page.list_model.index(row, 0)
        if index.data(EntryRole) is not None:
            return index
    return None


def delete(tab):
    from PyQt6 import sip
    from PyQt6.QtCore import QCoreApplication, QEvent

    tab.close()
    tab.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert sip.isdeleted(tab)


def shown(tab):
    return tab.decks_page.details_pane.details()


def select(tab, row):
    """Make a row current the way code does, not the way a user does"""
    tab.decks_page.list_view.selectionModel().setCurrentIndex(
        tab.decks_page.list_model.index(row, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect
    )


def click(tab, qtbot, row):
    rect = tab.decks_page.list_view.visualRect(tab.decks_page.list_model.index(row, 0))
    qtbot.mouseClick(
        tab.decks_page.list_view.viewport(), Qt.MouseButton.LeftButton, pos=rect.center()
    )


@pytest.fixture
def shown_library(library, qtbot):
    library.resize(1200, 800)
    # Active, so the grid's hasFocus is true when the keyboard path asks it
    with qtbot.waitActive(library):
        library.show()
        library.activateWindow()
    return library


# -- the details pane ----------------------------------------------------


def test_the_pane_starts_hidden_with_its_toggle_disabled(library):
    assert not library.details_pane_is_open()
    assert not library.details_toggle.isEnabled()


def test_a_click_opens_the_pane_on_the_clicked_deck(shown_library, qtbot):
    click(shown_library, qtbot, 1)
    assert shown_library.details_pane_is_open()
    assert shown(shown_library).deck is shown_library.decks_page.current_deck()
    assert shown_library.details_toggle.isChecked()


def test_a_keyboard_move_opens_the_pane(shown_library, qtbot):
    shown_library.decks_page.list_view.setFocus()
    # Zodiac, which the default name sort puts second, so Left has somewhere to go
    shown_library.decks_page.select_deck_path(DECKS[0].root_path)
    assert not shown_library.details_pane_is_open()

    qtbot.keyClick(shown_library.decks_page.list_view, Qt.Key.Key_Left)
    assert shown_library.details_pane_is_open()


def test_focusing_the_grid_does_not_open_the_pane(shown_library, qtbot):
    """The view makes its first deck current on focus in, which selects nothing"""
    shown_library.search_field.setFocus()
    qtbot.keyClick(shown_library.search_field, Qt.Key.Key_Tab)
    shown_library.decks_page.list_view.setFocus(Qt.FocusReason.TabFocusReason)
    assert not shown_library.details_pane_is_open()


def test_selection_by_code_never_opens_the_pane(library):
    library.decks_page.select_deck_path(DECKS[1].root_path)
    library.decks_page.refresh()
    assert not library.details_pane_is_open()
    # but it does fill it, and enables the toggle
    assert shown(library).deck is DECKS[1]
    assert library.details_toggle.isEnabled()


def test_the_pane_follows_the_selection_once_open(shown_library, qtbot):
    click(shown_library, qtbot, 0)
    select(shown_library, 1)
    assert shown(shown_library).deck is shown_library.decks_page.current_deck()


def test_a_close_is_remembered_and_selection_stops_opening_the_pane(
    shown_library, qtbot, monkeypatch
):
    click(shown_library, qtbot, 0)
    shown_library.details_toggle.click()

    assert not shown_library.details_pane_is_open()
    assert get_settings().value(LIBRARY_DETAILS_PANE_KEY, type=bool) is False
    click(shown_library, qtbot, 1)
    assert not shown_library.details_pane_is_open()

    stub_deck_library(monkeypatch, deck_library_stub(DECKS))
    reopened = LibraryTab()
    qtbot.addWidget(reopened)
    with qtbot.waitExposed(reopened):
        reopened.show()
    click(reopened, qtbot, 0)
    assert not reopened.details_pane_is_open()


def test_opening_through_the_toggle_is_remembered(shown_library, qtbot):
    get_settings().setValue(LIBRARY_DETAILS_PANE_KEY, False)
    select(shown_library, 0)
    shown_library.details_toggle.click()
    assert shown_library.details_pane_is_open()
    assert get_settings().value(LIBRARY_DETAILS_PANE_KEY, type=bool) is True


def test_ctrl_i_toggles_the_pane(shown_library, qtbot):
    select(shown_library, 0)
    shown_library.decks_page.list_view.setFocus()

    qtbot.keyClick(
        shown_library.decks_page.list_view, Qt.Key.Key_I, Qt.KeyboardModifier.ControlModifier
    )
    assert shown_library.details_pane_is_open()
    qtbot.keyClick(
        shown_library.decks_page.list_view, Qt.Key.Key_I, Qt.KeyboardModifier.ControlModifier
    )
    assert not shown_library.details_pane_is_open()


def test_ctrl_digit_picks_a_view_by_its_row_and_remembers_it(shown_library, qtbot):
    shown_library.search_field.setFocus()
    _key, view_digit = combination("library.view_4")
    qtbot.keyClick(shown_library.search_field, Qt.Key.Key_4, view_digit)
    assert shown_library.current_view() == LIBRARY_VIEW_SPREADS
    assert shown_library.search_field.hasFocus()

    # No ninth view
    qtbot.keyClick(shown_library.search_field, Qt.Key.Key_9, view_digit)
    assert shown_library.current_view() == LIBRARY_VIEW_SPREADS

    again = LibraryTab()
    qtbot.addWidget(again)
    assert again.current_view() == LIBRARY_VIEW_SPREADS


def test_ctrl_i_does_nothing_with_nothing_to_show(shown_library, qtbot):
    shown_library.search_field.setFocus()
    qtbot.keyClick(shown_library.search_field, Qt.Key.Key_I, Qt.KeyboardModifier.ControlModifier)
    assert not shown_library.details_pane_is_open()


def click_nowhere(tab, qtbot):
    viewport = tab.decks_page.list_view.viewport()
    spot = QPoint(viewport.width() - 5, viewport.height() - 5)
    assert not tab.decks_page.list_view.indexAt(spot).isValid()
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=spot)


def test_a_click_on_no_deck_deselects_and_the_pane_keeps_the_deck(shown_library, qtbot):
    click(shown_library, qtbot, 0)
    deck = shown_library.decks_page.current_deck()

    click_nowhere(shown_library, qtbot)

    assert shown_library.decks_page.list_view.selectionModel().selectedIndexes() == []
    assert shown_library.decks_page.current_deck() is None
    assert shown_library.details_pane_is_open()
    assert shown(shown_library).deck is deck
    assert shown_library.details_toggle.isEnabled()


def test_esc_deselects(shown_library, qtbot):
    click(shown_library, qtbot, 0)
    qtbot.keyClick(shown_library.decks_page.list_view, Qt.Key.Key_Escape)

    assert shown_library.decks_page.current_deck() is None
    assert shown_library.details_pane_is_open()


def test_a_deselected_library_stays_deselected_through_a_refresh(shown_library, qtbot):
    click(shown_library, qtbot, 0)
    click_nowhere(shown_library, qtbot)
    shown_library.decks_page.refresh()
    assert shown_library.decks_page.current_deck() is None


def test_the_pane_opens_at_a_share_of_the_width_and_keeps_a_resized_width(shown_library):
    select(shown_library, 0)
    shown_library.details_toggle.click()
    grid, pane = shown_library.splitter.sizes()
    assert pane == pytest.approx((grid + pane) * LibraryTab.DETAILS_PANE_SHARE, abs=2)

    shown_library.splitter.setSizes([grid + pane - 400, 400])
    shown_library.details_toggle.click()
    shown_library.details_toggle.click()
    assert shown_library.splitter.sizes()[1] == 400


def test_the_pane_keeps_its_minimum_width(shown_library):
    select(shown_library, 0)
    shown_library.details_toggle.click()
    total = sum(shown_library.splitter.sizes())
    shown_library.splitter.setSizes([total, 0])
    assert shown_library.splitter.sizes()[1] >= LibraryTab.DETAILS_PANE_MIN_WIDTH
    assert not shown_library.splitter.isCollapsible(0)


def test_a_deck_the_search_hides_stays_shown(library):
    select(library, 0)
    deck = library.decks_page.current_deck()
    library.search_field.setText("nothing matches this")
    assert shown(library).deck is deck
    assert library.details_toggle.isEnabled()


# -- ghosts in the pane --------------------------------------------------


def test_a_catalog_deck_you_lack_trails_the_installed_decks(ghost_library):
    assert names(ghost_library)[-1] == "Aquatic Tarot"
    assert names(ghost_library)[-2] == LIBRARY["shelf_available"]
    assert sorted(names(ghost_library)[:-2]) == ["Aurora", "Zodiac"]
    assert ghost_of(ghost_library).data(DeckRole) is None


def test_activating_a_ghost_shows_it_with_download_focused_and_starts_nothing(
    ghost_library, fake_downloads, qtbot
):
    # Only an active window's widgets report hasFocus
    with qtbot.waitActive(ghost_library):
        ghost_library.show()
        ghost_library.activateWindow()
    ghost_library.decks_page.list_view.activated.emit(ghost_of(ghost_library))

    assert ghost_library.details_pane_is_open()
    assert shown(ghost_library).entry == AQUATIC
    assert ghost_library.decks_page.details_pane.action_button.text() == "Download"
    assert ghost_library.decks_page.details_pane.action_button.hasFocus()
    assert fake_downloads == []


def test_activating_a_ghost_opens_the_pane_the_user_closed(ghost_library, fake_downloads):
    select(ghost_library, 0)
    ghost_library.toggle_details_pane()  # open
    ghost_library.toggle_details_pane()  # and closed, remembered
    assert not ghost_library.details_pane_is_open()

    ghost_library.decks_page.list_view.activated.emit(ghost_of(ghost_library))
    assert ghost_library.details_pane_is_open()
    assert fake_downloads == []


def test_download_starts_the_shown_deck(ghost_library, fake_downloads):
    ghost_library.decks_page.list_view.activated.emit(ghost_of(ghost_library))
    ghost_library.decks_page.details_pane.action_button.click()

    (job,) = fake_downloads
    assert job.dest.name == "aquatic-tarot"
    assert ghost_of(ghost_library).data(StateRole) is DeckState.DOWNLOADING
    assert ghost_library.decks_page.details_pane.action_button.text() == "Cancel"


def test_cancel_asks_nothing(ghost_library, fake_downloads, monkeypatch):
    def no_questions(*args, **kwargs):
        raise AssertionError("cancelling asked a question")

    for name in ("question", "warning", "information", "critical", "exec"):
        monkeypatch.setattr(f"PyQt6.QtWidgets.QMessageBox.{name}", no_questions)
    ghost_library.decks_page.list_view.activated.emit(ghost_of(ghost_library))
    ghost_library.decks_page.details_pane.action_button.click()

    ghost_library.decks_page.details_pane.action_button.click()

    assert fake_downloads[0].cancelled
    assert ghost_of(ghost_library).data(StateRole) is DeckState.AVAILABLE
    assert ghost_library.decks_page.details_pane.action_button.text() == "Download"


def test_try_again_restarts_a_failed_download(ghost_library, fake_downloads):
    from tarot_canvas.utils.package_download import DownloadFailure, FailureKind

    ghost_library.decks_page.list_view.activated.emit(ghost_of(ghost_library))
    ghost_library.decks_page.details_pane.action_button.click()
    fake_downloads[0].failed.emit(DownloadFailure(FailureKind.NETWORK, "offline"))

    pane = ghost_library.decks_page.details_pane
    assert pane.action_button.text() == "Try Again"
    assert pane.failure_label.text() == DOWNLOAD["failed: network"]

    pane.action_button.click()
    assert len(fake_downloads) == 2
    assert ghost_of(ghost_library).data(StateRole) is DeckState.DOWNLOADING


def test_open_opens_the_deck_tab(library, monkeypatch):
    opened = []
    monkeypatch.setattr(
        library,
        "window",
        lambda: SimpleNamespace(new_deck_view_tab=lambda deck_path: opened.append(deck_path)),
    )
    select(library, 0)

    assert library.decks_page.details_pane.action_button.text() == "Open"
    library.decks_page.details_pane.action_button.click()
    assert opened == [library.decks_page.current_deck().root_path]


def test_progress_moves_the_pane_bar(ghost_library, fake_downloads):
    ghost_library.decks_page.list_view.activated.emit(ghost_of(ghost_library))
    ghost_library.decks_page.details_pane.action_button.click()
    cancel = ghost_library.decks_page.details_pane.action_button

    fake_downloads[0].progress.emit(40, 100)

    assert ghost_library.decks_page.details_pane.progress_bar.value() == 40
    assert ghost_library.decks_page.details_pane.action_button is cancel


def test_a_shown_ghost_that_installs_becomes_its_deck(ghost_library, installed, fake_downloads):
    from tarot_canvas.models.deck_events import deck_events

    select(ghost_library, ghost_of(ghost_library).row())
    ghost_library.decks_page.details_pane.action_button.click()

    installed.append(fake_deck("Aquatic Tarot", identifier=AQUATIC.identifier))
    fake_downloads[0].succeeded.emit(str(fake_downloads[0].dest))
    deck_events().decks_changed.emit()  # the stub deck_library's rescan emits nothing

    assert ghost_of(ghost_library) is None
    assert ghost_library.decks_page.current_deck() is installed[-1]
    assert shown(ghost_library).deck is installed[-1]
    assert ghost_library.decks_page.details_pane.action_button.text() == "Open"


def test_a_ghost_the_search_hides_stays_shown_and_downloadable(ghost_library, fake_downloads):
    ghost_library.decks_page.list_view.activated.emit(ghost_of(ghost_library))
    ghost_library.search_field.setText("Zodiac")
    assert ghost_of(ghost_library) is None

    assert shown(ghost_library).entry == AQUATIC
    ghost_library.decks_page.details_pane.action_button.click()
    assert len(fake_downloads) == 1
    # The source model's row still reaches the pane
    fake_downloads[0].progress.emit(40, 100)
    assert ghost_library.decks_page.details_pane.progress_bar.value() == 40


def test_the_switch_off_shows_no_ghosts_and_asks_nothing(qtbot, installed, transport):
    get_settings().setValue(SHOW_AVAILABLE_DECKS_KEY, False)
    tab = LibraryTab()
    qtbot.addWidget(tab)

    assert transport.requests == []
    assert ghost_of(tab) is None


def test_the_switch_changes_an_open_library(qtbot, installed, transport):
    get_settings().setValue(SHOW_AVAILABLE_DECKS_KEY, False)
    tab = LibraryTab()
    qtbot.addWidget(tab)

    deck_catalog().set_enabled(True)
    transport.reply(INDEX_URL, body=INDEX_BODY)
    assert ghost_of(tab) is not None

    deck_catalog().set_enabled(False)
    assert ghost_of(tab) is None


def test_an_installed_deck_replaces_its_ghost(ghost_library, installed):
    from tarot_canvas.models.deck_events import deck_events

    installed.append(fake_deck("Aquatic Tarot", identifier=AQUATIC.identifier))
    deck_events().decks_changed.emit()

    assert names(ghost_library).count("Aquatic Tarot") == 1
    assert ghost_of(ghost_library) is None


def test_reopening_a_library_asks_for_the_index_only_once(qtbot, installed, transport):
    first = LibraryTab()  # not qtbot's: it would close the deleted tab at teardown
    transport.reply(INDEX_URL, body=INDEX_BODY)
    delete(first)

    reopened = LibraryTab()
    qtbot.addWidget(reopened)

    assert len(transport.index_requests()) == 1
    assert ghost_of(reopened) is not None


def test_a_download_outlives_the_library_that_started_it(
    qtbot, installed, transport, fake_downloads
):
    first = LibraryTab()  # not qtbot's: it would close the deleted tab at teardown
    transport.reply(INDEX_URL, body=INDEX_BODY)
    first.decks_page.list_view.activated.emit(ghost_of(first))
    first.decks_page.details_pane.action_button.click()
    fake_downloads[0].progress.emit(40, 100)
    delete(first)

    reopened = LibraryTab()
    qtbot.addWidget(reopened)
    ghost = ghost_of(reopened)
    assert ghost.data(StateRole) is DeckState.DOWNLOADING
    assert ghost.data(ProgressRole) == pytest.approx(0.4)


def test_a_fetched_cover_repaints_the_ghost(ghost_library, transport):
    changed = []
    ghost_library.decks_page.list_model.dataChanged.connect(
        lambda top, *_: changed.append(top.row())
    )
    assert ghost_of(ghost_library).data(CoverPathRole) is None

    transport.reply(AQUATIC.cover, body=b"jpeg bytes")

    assert changed == [ghost_of(ghost_library).row()]
    assert ghost_of(ghost_library).data(CoverPathRole) is not None


def test_every_app_wide_signal_is_safe_after_a_library_is_deleted(
    qtbot, installed, transport, fake_downloads
):
    from tarot_canvas.models.deck_events import deck_events

    tab = LibraryTab()
    tab.show()
    transport.reply(INDEX_URL, body=INDEX_BODY)
    tab.decks_page.list_view.activated.emit(ghost_of(tab))  # a ghost in the pane, to be updated
    tab.decks_page.details_pane.action_button.click()
    delete(tab)

    deck_events().decks_changed.emit()
    deck_catalog().entries_changed.emit()
    deck_catalog().cover_ready.emit(AQUATIC.cover)
    deck_downloads().changed.emit(AQUATIC.slug)
    qtbot.wait(10)


def test_a_finished_download_raises_the_main_window_toast(qtbot, fake_downloads):
    from tarot_canvas.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)

    deck_downloads().start(AQUATIC)
    fake_downloads[0].succeeded.emit(str(fake_downloads[0].dest))

    assert window.toast.text() == DOWNLOAD["installed_toast"].format(name=AQUATIC.name)
    assert window.toast.isVisibleTo(window)


# -- the esoterica view ---------------------------------------------------


@pytest.fixture
def sources(monkeypatch, tmp_path):
    """The esoterica view reads a manager over a fixture root"""
    from tarot_canvas.models.esoterica import EsotericaManager
    from tarot_canvas.ui.library.esoterica import page as esoterica_page
    from tests.unit.test_esoterica import THREE_LINES, write

    root = tmp_path / "esoterica"
    write(root, "book.toml", '[meta]\nname = "A Book"\nauthor = "Ann"\n' + THREE_LINES, "me/book")
    write(root, "notes.toml", '[meta]\nname = "Notes"\n' + THREE_LINES, "me/notes")
    manager = EsotericaManager([root])
    monkeypatch.setattr(esoterica_page, "get_esoterica_manager", lambda: manager)
    return manager


def esoterica_names(tab):
    from tarot_canvas.ui.library.esoterica.model import KindRole, RowKind

    model = tab.esoterica_page.list_model
    indexes = [model.index(row, 0) for row in range(model.rowCount())]
    return [index.data() for index in indexes if index.data(KindRole) == RowKind.SOURCE]


def test_the_last_row_shows_the_esoterica_page_and_its_pane(sources, library):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA, LIBRARY_VIEWS
    from tarot_canvas.ui.strings import label_for

    row = LIBRARY_VIEWS.index(LIBRARY_VIEW_ESOTERICA)
    assert row == len(LIBRARY_VIEWS) - 1
    assert library.sidebar.item(row).text() == label_for("library.view_name")

    library.sidebar.setCurrentRow(row)

    assert library.pages.currentWidget() is library.esoterica_page
    assert library.current_details_pane() is library.esoterica_page.details_pane


def test_the_esoterica_view_hides_sort_size_and_open_deck(sources, library, qtbot):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA

    library.show()
    qtbot.waitExposed(library)

    library.show_view(LIBRARY_VIEW_ESOTERICA)

    assert not library.sort_combo.isVisible()
    assert not library.zoom_slider.isVisible()
    assert not library.new_deck_button.isVisible()
    assert library.search_field.isVisible()
    assert library.details_toggle.isVisible()


def test_the_esoterica_view_is_restored(qtbot, monkeypatch, sources):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA, LIBRARY_VIEW_KEY

    stub_deck_library(monkeypatch, deck_library_stub(DECKS))
    get_settings().setValue(LIBRARY_VIEW_KEY, LIBRARY_VIEW_ESOTERICA)

    tab = LibraryTab()
    qtbot.addWidget(tab)

    assert tab.current_view() == LIBRARY_VIEW_ESOTERICA
    assert tab.pages.currentWidget() is tab.esoterica_page


def test_search_filters_sources_and_leaves_the_decks_alone(sources, library):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA

    library.show_view(LIBRARY_VIEW_ESOTERICA)
    library.search_field.setText("ann")

    assert esoterica_names(library) == ["A Book"]
    assert sorted(names(library)) == ["Aurora", "Zodiac"]


def test_selecting_a_source_enables_the_details_toggle(sources, library):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA

    library.show_view(LIBRARY_VIEW_ESOTERICA)
    assert not library.details_toggle.isEnabled()

    library.esoterica_page.select("me/notes")

    assert library.details_toggle.isEnabled()


def test_an_empty_esoterica_key_hides_its_element(sources, library, monkeypatch):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA
    from tarot_canvas.ui import strings

    monkeypatch.setitem(strings.ESOTERICA, "library.empty_no_match", "")
    monkeypatch.setitem(strings.ESOTERICA, "library.search_placeholder", "")
    monkeypatch.setitem(strings.ESOTERICA, "library.details_toggle_show", "")
    library.show_view(LIBRARY_VIEW_ESOTERICA)
    page = library.esoterica_page

    library.search_field.setText("nothing matches this")

    assert library.search_field.placeholderText() == ""
    assert library.details_toggle.toolTip() == ""
    assert not page.empty_label.isVisibleTo(library)
    assert not page.list_view.isVisibleTo(library)


def test_a_filled_empty_key_shows_its_element(sources, library, monkeypatch):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA
    from tarot_canvas.ui import strings

    monkeypatch.setitem(strings.ESOTERICA, "library.empty_no_match", "None")
    library.show_view(LIBRARY_VIEW_ESOTERICA)

    library.search_field.setText("nothing matches this")

    assert library.esoterica_page.empty_label.isVisibleTo(library)
    assert library.esoterica_page.empty_label.text() == "None"


def test_the_notes_and_esoterica_panes_sit_below_their_lists(sources, library):
    from tarot_canvas.settings import LIBRARY_VIEW_DECKS, LIBRARY_VIEW_ESOTERICA, LIBRARY_VIEW_NOTES

    for view in (LIBRARY_VIEW_NOTES, LIBRARY_VIEW_ESOTERICA):
        library.show_view(view)
        assert library.details_pane_is_below()
        assert library._details_seam.frameShape() == QFrame.Shape.HLine

    library.show_view(LIBRARY_VIEW_DECKS)
    assert not library.details_pane_is_below()
    assert library._details_seam.frameShape() == QFrame.Shape.VLine


def open_source_pane(library):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA

    library.show_view(LIBRARY_VIEW_ESOTERICA)
    library.esoterica_page.select("me/notes")
    if not library.details_pane_is_open():
        library.details_toggle.click()


def test_a_view_with_nothing_selected_does_not_inherit_an_open_pane(sources, library):
    """Esoterica's pane open on a source, then Notes with no card: no empty pane there"""
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA, LIBRARY_VIEW_NOTES

    open_source_pane(library)
    assert library.details_pane_is_open()

    library.show_view(LIBRARY_VIEW_NOTES)
    assert library.notes_page.details_pane.details() is None
    assert not library.details_pane_is_open()
    assert not library.details_toggle.isEnabled()

    # Back to the source it was open on: open again, as it was left
    library.show_view(LIBRARY_VIEW_ESOTERICA)
    assert library.details_pane_is_open()


def test_a_pane_the_user_closed_stays_closed_across_views(sources, library):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA, LIBRARY_VIEW_NOTES

    open_source_pane(library)
    library.details_toggle.click()
    assert not library.details_pane_is_open()

    library.show_view(LIBRARY_VIEW_NOTES)
    library.show_view(LIBRARY_VIEW_ESOTERICA)

    assert not library.details_pane_is_open()


def drag_pane_to(library, extent):
    total = sum(library.splitter.sizes())
    library.splitter.setSizes([total - extent, extent])
    library.splitter.splitterMoved.emit(total - extent, 1)


def below_share(library):
    page, pane = library.splitter.sizes()
    return pane / (page + pane)


def test_the_pane_below_opens_at_three_fifths_of_the_height(sources, shown_library):
    from tarot_canvas.settings import LIBRARY_DETAILS_BELOW_SHARE_DEFAULT

    open_source_pane(shown_library)

    assert LIBRARY_DETAILS_BELOW_SHARE_DEFAULT == 0.6
    assert below_share(shown_library) == pytest.approx(0.6, abs=0.01)


def test_the_pane_below_grows_with_the_window_and_the_pane_beside_does_not(
    sources, shown_library, qtbot
):
    from tarot_canvas.settings import LIBRARY_VIEW_DECKS

    open_source_pane(shown_library)
    shown_library.resize(1200, 1000)
    qtbot.waitUntil(lambda: sum(shown_library.splitter.sizes()) > 900)
    assert below_share(shown_library) == pytest.approx(0.6, abs=0.01)

    shown_library.show_view(LIBRARY_VIEW_DECKS)
    select(shown_library, 0)
    width = shown_library.splitter.sizes()[1]
    total = sum(shown_library.splitter.sizes())
    shown_library.resize(1400, 1000)
    qtbot.waitUntil(lambda: sum(shown_library.splitter.sizes()) > total)
    assert shown_library.splitter.sizes()[1] == width


def test_the_pane_keeps_a_width_beside_and_a_share_below(sources, shown_library):
    from tarot_canvas.settings import LIBRARY_VIEW_DECKS, LIBRARY_VIEW_ESOTERICA

    select(shown_library, 0)
    if not shown_library.details_pane_is_open():
        shown_library.details_toggle.click()
    drag_pane_to(shown_library, 400)

    open_source_pane(shown_library)
    total = sum(shown_library.splitter.sizes())
    drag_pane_to(shown_library, round(total * 0.3))

    shown_library.show_view(LIBRARY_VIEW_DECKS)
    assert shown_library.splitter.sizes()[1] == 400
    shown_library.show_view(LIBRARY_VIEW_ESOTERICA)
    assert below_share(shown_library) == pytest.approx(0.3, abs=0.01)


def test_the_share_below_is_saved_for_the_next_library(sources, shown_library, qtbot, monkeypatch):
    from tarot_canvas.settings import LIBRARY_DETAILS_BELOW_SHARE_KEY

    open_source_pane(shown_library)
    total = sum(shown_library.splitter.sizes())
    drag_pane_to(shown_library, round(total * 0.75))
    assert get_settings().value(LIBRARY_DETAILS_BELOW_SHARE_KEY, type=float) == pytest.approx(
        0.75, abs=0.01
    )

    tab = LibraryTab()
    qtbot.addWidget(tab)
    tab.resize(1200, 800)
    tab.show()
    qtbot.waitExposed(tab)
    open_source_pane(tab)
    assert below_share(tab) == pytest.approx(0.75, abs=0.01)


@pytest.mark.parametrize("saved", [0.0, 0.97, "not a number"])
def test_a_share_below_out_of_range_opens_at_the_default(sources, qtbot, monkeypatch, saved):
    from tarot_canvas.settings import LIBRARY_DETAILS_BELOW_SHARE_KEY

    stub_deck_library(monkeypatch, deck_library_stub(DECKS))
    get_settings().setValue(LIBRARY_DETAILS_BELOW_SHARE_KEY, saved)

    tab = LibraryTab()
    qtbot.addWidget(tab)
    tab.resize(1200, 800)
    tab.show()
    qtbot.waitExposed(tab)
    open_source_pane(tab)

    assert below_share(tab) == pytest.approx(0.6, abs=0.01)


def test_the_pane_below_keeps_its_minimum_height(sources, shown_library):
    from tarot_canvas.settings import LIBRARY_VIEW_ESOTERICA

    shown_library.show_view(LIBRARY_VIEW_ESOTERICA)
    shown_library.esoterica_page.select("me/notes")
    if not shown_library.details_pane_is_open():
        shown_library.details_toggle.click()
    total = sum(shown_library.splitter.sizes())
    shown_library.splitter.setSizes([total, 0])

    assert shown_library.splitter.sizes()[1] >= LibraryTab.DETAILS_PANE_MIN_HEIGHT


def test_view_zoom_sizes_the_covers_and_resets_to_large(library):
    assert library.zoom_slider.key() == units.DENSITY_LARGE
    assert not library.can_zoom("reset")

    library.zoom("in")
    assert library.decks_page.row_delegate.density == units.DENSITY_EXTRA_LARGE
    assert not library.can_zoom("in")
    library.zoom("reset")

    library.zoom("out")
    library.zoom("out")
    assert library.decks_page.row_delegate.density == units.DENSITY_SMALL
    assert not library.can_zoom("out")

    library.zoom("reset")
    assert library.decks_page.row_delegate.density == units.DENSITY_LARGE


def test_ctrl_wheel_over_the_grid_sizes_the_covers(library, qtbot):
    from PyQt6.QtCore import QPoint, QPointF
    from PyQt6.QtGui import QWheelEvent
    from PyQt6.QtWidgets import QApplication

    library.show()
    qtbot.waitExposed(library)
    viewport = library.decks_page.list_view.viewport()
    centre = viewport.rect().center()
    event = QWheelEvent(
        QPointF(centre),
        QPointF(viewport.mapToGlobal(centre)),
        QPoint(),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.ControlModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(viewport, event)

    assert library.decks_page.row_delegate.density == units.DENSITY_MEDIUM


def test_view_zoom_is_off_where_there_are_no_covers(library, qtbot):
    from tarot_canvas.settings import LIBRARY_VIEW_NOTES

    library.show_view(LIBRARY_VIEW_NOTES)
    assert not any(library.can_zoom(how) for how in ("in", "out", "reset"))


# -- the spreads view's pane


@pytest.fixture
def spreads_library(shown_library, spreads_base, qtbot, monkeypatch):
    store(spreads_base, 1000, two_slots("Older"))
    store(spreads_base, 2000, two_slots("Newer"))
    shown_library.spreads_page.refresh()
    shown_library.show_view(LIBRARY_VIEW_SPREADS)
    edits = []
    monkeypatch.setattr(shown_library, "on_spread_edit_requested", edits.append)
    shown_library.spread_edits = edits
    return shown_library


def spread_row_centre(library, name):
    page = library.spreads_page
    return page.list_view.visualRect(index_of(page, name)).center()


def click_spread(library, qtbot, name):
    viewport = library.spreads_page.list_view.viewport()
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=spread_row_centre(library, name))


def double_click_spread(library, qtbot, name):
    viewport = library.spreads_page.list_view.viewport()
    pos = spread_row_centre(library, name)
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=pos)
    qtbot.mouseDClick(viewport, Qt.MouseButton.LeftButton, pos=pos)


def close_with_the_toggle(library, qtbot):
    click_spread(library, qtbot, "Older")
    assert library.details_pane_is_open()
    library.toggle_details_pane()
    assert not library.details_pane_is_open()


def test_a_click_on_a_spread_opens_its_pane(spreads_library, qtbot):
    assert not spreads_library.details_pane_is_open()

    click_spread(spreads_library, qtbot, "Older")

    assert spreads_library.details_pane_is_open()
    assert spreads_library.spreads_page.details_pane.heading_label.text() == "Older"
    assert spreads_library.spread_edits == []


def test_a_click_keeps_closed_the_pane_the_toggle_closed(spreads_library, qtbot):
    close_with_the_toggle(spreads_library, qtbot)

    click_spread(spreads_library, qtbot, "Newer")

    assert not spreads_library.details_pane_is_open()
    assert spreads_library.spreads_page.details_pane.heading_label.text() == "Newer"


def test_a_double_click_opens_the_pane_the_toggle_closed(spreads_library, qtbot):
    close_with_the_toggle(spreads_library, qtbot)

    double_click_spread(spreads_library, qtbot, "Newer")

    assert spreads_library.details_pane_is_open()
    assert spreads_library.spreads_page.details_pane.heading_label.text() == "Newer"
    assert spreads_library.spread_edits == []


def test_enter_opens_the_pane_and_no_tab(spreads_library, qtbot):
    close_with_the_toggle(spreads_library, qtbot)
    view = spreads_library.spreads_page.list_view
    view.setFocus()

    qtbot.keyClick(view, Qt.Key.Key_Return)

    assert spreads_library.details_pane_is_open()
    assert spreads_library.spread_edits == []


def test_a_keyboard_move_opens_the_spreads_pane(spreads_library, qtbot):
    page = spreads_library.spreads_page
    page.select(index_of(page, "Newer").data(SpreadPathRole))
    assert not spreads_library.details_pane_is_open()
    page.list_view.setFocus()

    qtbot.keyClick(page.list_view, Qt.Key.Key_Down)

    assert page.details_pane.heading_label.text() == "Older"
    assert spreads_library.details_pane_is_open()


def test_a_spread_selected_by_code_does_not_open_the_pane(spreads_library):
    page = spreads_library.spreads_page
    page.list_view.setFocus()

    page.select(index_of(page, "Older").data(SpreadPathRole))

    assert not spreads_library.details_pane_is_open()


@pytest.mark.parametrize("before", ["never opened", "open", "closed by the toggle"])
def test_a_menu_button_press_leaves_the_pane_as_it_was(spreads_library, qtbot, monkeypatch, before):
    executed = []
    monkeypatch.setattr(QMenu, "exec", lambda menu, *_: executed.append(menu))
    if before == "open":
        click_spread(spreads_library, qtbot, "Older")
    elif before == "closed by the toggle":
        close_with_the_toggle(spreads_library, qtbot)
    was_open = spreads_library.details_pane_is_open()
    page = spreads_library.spreads_page

    qtbot.mouseClick(
        page.list_view.viewport(),
        Qt.MouseButton.LeftButton,
        pos=menu_button_centre(page, index_of(page, "Newer")),
    )

    assert len(executed) == 1
    assert spreads_library.details_pane_is_open() == was_open
    assert spreads_library.spread_edits == []


def test_a_menu_button_press_does_not_swallow_the_next_click(spreads_library, qtbot, monkeypatch):
    monkeypatch.setattr(QMenu, "exec", lambda *_: None)
    page = spreads_library.spreads_page
    qtbot.mouseClick(
        page.list_view.viewport(),
        Qt.MouseButton.LeftButton,
        pos=menu_button_centre(page, index_of(page, "Newer")),
    )
    assert not spreads_library.details_pane_is_open()

    click_spread(spreads_library, qtbot, "Older")

    assert spreads_library.details_pane_is_open()


def test_new_deck_runs_the_windows_new_deck(library, monkeypatch):
    calls = []
    monkeypatch.setattr(
        library, "window", lambda: SimpleNamespace(new_deck=lambda: calls.append(1))
    )

    library.new_deck_button.click()

    assert calls == [1]
