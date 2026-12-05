import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QAction, QKeySequence, QShortcut
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import (
    QWIDGETSIZE_MAX,
    QApplication,
    QInputDialog,
    QMessageBox,
    QTabWidget,
    QToolButton,
)

from tarot_canvas.settings import EXPLORER_VISIBLE_KEY, get_settings
from tarot_canvas.ui import commands
from tarot_canvas.ui import main_window as main_window_module
from tarot_canvas.ui.canvas.card_item import DraggableCardItem
from tarot_canvas.ui.card_transfer import CARD_MIME
from tarot_canvas.ui.library.tab import LibraryTab
from tarot_canvas.ui.main_window import MainWindow, corner_search_button
from tarot_canvas.ui.strings import COMMANDS, MAIN_WINDOW
from tarot_canvas.ui.style.theme_manager import ThemeType
from tarot_canvas.ui.tabs.canvas_tab import CanvasTab
from tarot_canvas.ui.tabs.card_view_tab import CardViewTab
from tarot_canvas.ui.tabs.deck_view_tab import DeckViewTab
from tests.conftest import MINIMAL_DECK_PATH
from tests.keys import combination


@pytest.fixture(autouse=True)
def no_stored_explorer_visibility():
    """Qt resolves the QSettings path once per process, so the file outlives a test."""
    get_settings().remove(EXPLORER_VISIBLE_KEY)
    yield
    get_settings().remove(EXPLORER_VISIBLE_KEY)


def test_main_window_opens_with_welcome_tab(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    tab_widget = window.findChild(QTabWidget)
    assert tab_widget is not None
    assert tab_widget.count() >= 1
    assert tab_widget.tabText(0) == "Welcome"
    assert not tab_widget.tabIcon(0).isNull()


def test_a_raster_window_holds_no_gl_widget(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    assert window.findChild(QOpenGLWidget) is None


def test_a_gl_window_holds_a_hidden_gl_widget(qtbot, monkeypatch):
    monkeypatch.setattr(main_window_module, "canvas_uses_gl", lambda: True)
    window = MainWindow()
    qtbot.addWidget(window)

    assert window.findChild(QOpenGLWidget).isHidden()


def test_canvases_are_numbered_from_the_second(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    tabs = [window.new_canvas_tab() for _ in range(3)]

    names = [window.tab_widget.tabText(window.tab_widget.indexOf(tab)) for tab in tabs]
    assert names == ["Canvas", "Canvas (2)", "Canvas (3)"]
    assert [tab.tab_name for tab in tabs] == names


def test_a_new_canvas_takes_the_lowest_free_name(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.new_canvas_tab()
    second = window.new_canvas_tab()
    window.new_canvas_tab()

    window.close_tab(window.tab_widget.indexOf(second))
    fourth = window.new_canvas_tab()

    assert window.tab_widget.tabText(window.tab_widget.indexOf(fourth)) == "Canvas (2)"


def make_window_with_canvas(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    tab = window.new_canvas_tab()
    return window, tab


def test_canvas_fullscreen_hides_chrome_and_puts_it_back(qtbot):
    window, tab = make_window_with_canvas(qtbot)
    explorer_before = window.card_explorer.isVisible()

    tab.on_toggle_fullscreen()
    assert window.fullscreen_tab is tab
    assert not window.menuBar().isVisible()
    assert not window.tab_widget.tabBar().isVisible()
    assert not window.card_explorer.isVisible()
    assert tab.fullscreen_action.isChecked()

    tab.on_escape_pressed()
    assert window.fullscreen_tab is None
    assert window.menuBar().isVisible()
    assert window.tab_widget.tabBar().isVisible()
    assert window.card_explorer.isVisible() == explorer_before
    assert not tab.fullscreen_action.isChecked()
    assert not window.fullscreen_tab_action.isChecked()


def test_leaving_fullscreen_puts_a_maximized_window_back_as_maximized(qtbot):
    window, tab = make_window_with_canvas(qtbot)
    window.showMaximized()
    qtbot.waitUntil(window.isMaximized)

    tab.on_toggle_fullscreen()
    assert window.isFullScreen()

    tab.on_escape_pressed()
    qtbot.waitUntil(window.isMaximized)
    assert not window.isFullScreen()


def test_the_canvas_grows_with_the_window(qtbot):
    window, tab = make_window_with_canvas(qtbot)
    window.resize(1200, 1400)
    qtbot.waitUntil(lambda: tab.height() > 900)

    assert tab.maximumHeight() == QWIDGETSIZE_MAX


def test_escape_still_clears_the_selection_when_not_fullscreen(qtbot):
    window, tab = make_window_with_canvas(qtbot)
    tab.scene.addRect(0, 0, 10, 10).setSelected(True)

    tab.on_escape_pressed()
    assert tab.scene.selectedItems() == []
    assert window.fullscreen_tab is None


def test_switching_tabs_leaves_canvas_fullscreen(qtbot):
    window, tab = make_window_with_canvas(qtbot)
    other = window.new_canvas_tab()
    window.tab_widget.setCurrentWidget(tab)

    tab.on_toggle_fullscreen()
    assert window.fullscreen_tab is tab

    window.tab_widget.setCurrentWidget(other)
    assert window.fullscreen_tab is None
    assert window.menuBar().isVisible()


def test_a_standalone_canvas_tab_ignores_fullscreen(qtbot):
    tab = CanvasTab()
    qtbot.addWidget(tab)

    tab.on_toggle_fullscreen()  # no main window to hide chrome on
    assert not tab.is_fullscreen()


def test_the_f_key_drives_it_from_the_canvas(qtbot):
    window, tab = make_window_with_canvas(qtbot)
    window.activateWindow()
    qtbot.waitActive(window)
    tab.view.setFocus()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is tab.view)

    qtbot.keyClick(tab.view, Qt.Key.Key_F)
    assert window.fullscreen_tab is tab

    qtbot.keyClick(tab.view, Qt.Key.Key_Escape)
    assert window.fullscreen_tab is None


def test_f11_fullscreens_the_canvas_from_anywhere_in_the_window(qtbot):
    window, tab = make_window_with_canvas(qtbot)
    window.activateWindow()
    qtbot.waitActive(window)
    # F11 is window-scope, so send it somewhere that is not the canvas
    window.card_explorer.setFocus()
    qtbot.waitUntil(lambda: window.isActiveWindow())

    qtbot.keyClick(window, Qt.Key.Key_F11)
    assert window.fullscreen_tab is tab

    qtbot.keyClick(window, Qt.Key.Key_F11)
    assert window.fullscreen_tab is None
    assert window.menuBar().isVisible()


def test_f11_on_a_tab_that_opts_out_does_nothing(qtbot):
    window, tab = make_window_with_canvas(qtbot)
    # new_canvas_tab() closes the Welcome tab, so put a non-canvas tab back
    window.add_welcome_tab()
    window.tab_widget.setCurrentIndex(window.tab_widget.count() - 1)
    assert not isinstance(window.tab_widget.currentWidget(), CanvasTab)

    window.toggle_tab_fullscreen()
    assert window.fullscreen_tab is None
    assert window.menuBar().isVisible()
    assert not window.fullscreen_tab_action.isChecked()


def test_the_library_tab_opts_out_of_fullscreen(qtbot):
    """Capability, not isinstance: a tab is fullscreened only if it says so."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    window.new_library_tab()

    assert not window.tab_widget.currentWidget().supports_fullscreen()
    window.toggle_tab_fullscreen()
    assert window.fullscreen_tab is None


def test_fullscreen_is_offered_only_by_a_tab_that_supports_it(qtbot):
    window, card_view = make_window_with_card_view(qtbot)
    assert window.fullscreen_tab_action.isEnabled()

    window.new_library_tab()
    assert not window.fullscreen_tab_action.isEnabled()

    window.tab_widget.setCurrentWidget(card_view)
    assert window.fullscreen_tab_action.isEnabled()

    # Still enabled while fullscreen, so the same action can leave it
    window.fullscreen_tab_action.trigger()
    assert window.fullscreen_tab is card_view
    assert window.fullscreen_tab_action.isEnabled()
    window.fullscreen_tab_action.trigger()
    assert window.fullscreen_tab is None


def make_window_with_card_view(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    window.new_card_view_tab()
    return window, window.tab_widget.currentWidget()


def test_card_view_fullscreen_shows_the_artwork_alone(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    assert tab.card_bar.isVisibleTo(tab)
    sizes_before = tab.splitter.sizes()

    window.toggle_tab_fullscreen()
    assert window.fullscreen_tab is tab
    assert not window.menuBar().isVisible()
    assert not tab.card_bar.isVisibleTo(tab)
    assert not tab.bar_seam.isVisibleTo(tab)
    assert tab.splitter.sizes()[1] == 0  # info pane collapsed

    window.toggle_tab_fullscreen()
    assert window.fullscreen_tab is None
    assert window.menuBar().isVisible()
    assert tab.card_bar.isVisibleTo(tab)
    assert tab.bar_seam.isVisibleTo(tab)
    assert tab.splitter.sizes() == sizes_before


def test_escape_leaves_card_view_fullscreen(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    window.toggle_tab_fullscreen()

    tab.on_escape_pressed()
    assert window.fullscreen_tab is None


def test_escape_still_resets_the_zoom_when_not_fullscreen(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    view = tab.image_view
    view.zoom_to(4.0 * view.native_scale())

    tab.on_escape_pressed()
    assert view.is_at_fit()
    assert window.fullscreen_tab is None


def test_ctrl_shift_f_fullscreens_the_current_tab(qtbot):
    """The KDE standard shortcut, and the one the HIG wants on a laptop."""
    window, tab = make_window_with_card_view(qtbot)
    window.activateWindow()
    qtbot.waitUntil(lambda: window.isActiveWindow())

    qtbot.keyClick(
        window,
        Qt.Key.Key_F,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    assert window.fullscreen_tab is tab

    qtbot.keyClick(
        window,
        Qt.Key.Key_F,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    assert window.fullscreen_tab is None


def test_nothing_overlays_the_artwork_until_fullscreen(qtbot):
    """Windowed, the card owns the pane: no button, no toast on top of it."""
    window, tab = make_window_with_card_view(qtbot)

    assert not tab.exit_fullscreen_button.isVisible()
    assert not tab.toast.isVisible()
    assert window.fullscreen_tab is None


def test_fullscreen_offers_a_button_and_a_hint_at_the_key(qtbot):
    window, tab = make_window_with_card_view(qtbot)

    window.toggle_tab_fullscreen()
    assert tab.exit_fullscreen_button.isVisible()
    assert tab.toast.isVisible()
    assert "Esc" in tab.toast.text()

    # the button is the way out for anyone who does not read the hint
    qtbot.mouseClick(tab.exit_fullscreen_button, Qt.MouseButton.LeftButton)
    assert window.fullscreen_tab is None
    assert not tab.exit_fullscreen_button.isVisible()
    # the hint described a mode that is over; it must not linger over the layout
    assert not tab.toast.isVisible()


def test_fullscreen_offers_a_way_back_to_the_card_details(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    width_before = tab.splitter.sizes()[1]
    assert width_before > 0

    window.toggle_tab_fullscreen()
    assert tab.info_pane_button.isVisible()
    assert not tab.info_pane_is_open()
    assert "Show card details" in tab.info_pane_button.toolTip()
    assert "Esc" in tab.toast.text()

    qtbot.mouseClick(tab.info_pane_button, Qt.MouseButton.LeftButton)
    assert tab.info_pane_is_open()
    assert tab.splitter.sizes()[1] == width_before
    assert "Hide card details" in tab.info_pane_button.toolTip()

    qtbot.mouseClick(tab.info_pane_button, Qt.MouseButton.LeftButton)
    assert not tab.info_pane_is_open()


def test_the_i_key_toggles_the_card_details(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    window.toggle_tab_fullscreen()
    window.activateWindow()
    qtbot.waitActive(window)
    tab.image_view.setFocus()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is tab.image_view)

    qtbot.keyClick(tab.image_view, Qt.Key.Key_I)
    assert tab.info_pane_is_open()

    qtbot.keyClick(tab.image_view, Qt.Key.Key_I)
    assert not tab.info_pane_is_open()


def test_dragging_the_pane_open_updates_the_button(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    window.toggle_tab_fullscreen()
    total = sum(tab.splitter.sizes())

    tab.splitter.setSizes([total - 300, 300])
    tab.splitter.splitterMoved.emit(total - 300, 1)
    assert "Hide card details" in tab.info_pane_button.toolTip()


def test_the_fullscreen_tabs_share_the_pane_between_them(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    bar = tab.info_tabs.tabBar()
    windowed = bar.width()

    window.toggle_tab_fullscreen()
    tab.toggle_info_pane()
    qtbot.waitUntil(lambda: bar.width() > windowed)

    widths = [bar.tabRect(i).width() for i in range(bar.count())]
    assert sum(widths) >= bar.width() - 4  # they fill it
    assert max(widths) - min(widths) <= 2  # in equal shares


def test_a_seam_marks_off_the_info_pane(qtbot):
    """Something for the splitter handle to sit against, so it reads as one."""
    window, tab = make_window_with_card_view(qtbot)
    assert tab.pane_seam.width() > 0

    # and it collapses with the pane rather than leaving a stray line
    window.toggle_tab_fullscreen()
    qtbot.waitUntil(lambda: tab.pane_seam.width() == 0)


def test_switching_tabs_leaves_card_view_fullscreen(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    other = window.new_canvas_tab()
    window.tab_widget.setCurrentWidget(tab)
    window.toggle_tab_fullscreen()
    assert window.fullscreen_tab is tab

    window.tab_widget.setCurrentWidget(other)
    assert window.fullscreen_tab is None
    assert tab.card_bar.isVisibleTo(tab)


def test_the_bar_fullscreen_button_tracks_the_state(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    action = tab.card_bar.fullscreen_action

    action.trigger()
    assert window.fullscreen_tab is tab
    assert action.isChecked()

    tab.on_escape_pressed()
    assert window.fullscreen_tab is None
    assert not action.isChecked()


def test_the_deck_bar_stays_down_while_fullscreen(qtbot, minimal_deck, stub_deck_library):
    """Stepping to another card in fullscreen must not bring the header back."""
    stub_deck_library.decks = lambda: [minimal_deck, minimal_deck]
    window, tab = make_window_with_card_view(qtbot)
    assert tab.deck_bar.isVisibleTo(tab)

    window.toggle_tab_fullscreen()
    assert not tab.deck_bar.isVisibleTo(tab)
    tab.draw_card()
    assert not tab.deck_bar.isVisibleTo(tab)

    window.toggle_tab_fullscreen()
    assert tab.deck_bar.isVisibleTo(tab)


def test_ctrl_p_is_bound_exactly_once(qtbot):
    """Two bindings of one key make Qt fire neither; Ctrl+P was dead that way."""
    window = make_shown_window(qtbot)
    ctrl_p = QKeySequence("Ctrl+P")

    actions = [a for a in window.findChildren(QAction) if ctrl_p in a.shortcuts()]
    shortcuts = [s for s in window.findChildren(QShortcut) if s.key() == ctrl_p]

    assert len(actions) + len(shortcuts) == 1
    assert actions[0] in window.actions()  # survives the menu bar hiding in fullscreen


def test_the_go_menu_asks_the_card_view(qtbot):
    window, tab = make_window_with_card_view(qtbot)
    cards = tab.deck.cards
    tab.show_card(cards[0])
    go = window.go_actions

    window.update_go_actions()
    assert not go["previous"].isEnabled()
    assert not go["first"].isEnabled()
    assert go["next"].isEnabled()
    assert go["last"].isEnabled()
    assert go["random"].isEnabled()
    assert not go["next_deck"].isEnabled()  # the stub has one deck

    go["next"].trigger()
    assert tab.card.canonical_id == cards[1].canonical_id

    window.update_go_actions()
    assert go["previous"].isEnabled()
    assert not go["next"].isEnabled()


def test_the_go_menu_is_disabled_off_a_card_view(qtbot):
    window = make_shown_window(qtbot)

    window.update_go_actions()

    assert not any(action.isEnabled() for action in window.go_actions.values())


def test_no_go_entry_binds_its_key(qtbot):
    """The keys live on the card art; binding them here too would make Qt fire neither."""
    window = make_shown_window(qtbot)

    assert all(action.shortcut().isEmpty() for action in window.go_actions.values())


def test_the_explorer_is_open_on_a_first_launch(qtbot):
    window = make_shown_window(qtbot)
    assert window.card_explorer.isVisible()
    assert window.explorer_action.isChecked()


def test_the_explorer_close_button_hides_it(qtbot):
    window = make_shown_window(qtbot)

    window.card_explorer.close_button.click()

    assert not window.card_explorer.isVisible()
    assert not window.explorer_action.isChecked()
    assert not get_settings().value(EXPLORER_VISIBLE_KEY, True, type=bool)


def test_a_closed_explorer_stays_closed_next_session(qtbot):
    first = make_shown_window(qtbot)
    first.card_explorer.close_button.click()

    second = make_shown_window(qtbot)
    assert not second.card_explorer.isVisible()
    assert not second.explorer_action.isChecked()

    second.explorer_action.trigger()
    assert second.card_explorer.isVisible()

    third = make_shown_window(qtbot)
    assert third.card_explorer.isVisible()
    assert third.explorer_action.isChecked()


def test_the_explorer_opens_at_its_content_width(qtbot):
    """The window grows when shown, and that space goes to the tabs."""
    window = make_shown_window(qtbot)
    assert window.main_splitter.sizes()[0] == window.card_explorer.preferred_width()

    window.resize(window.width() + 200, window.height())
    assert window.main_splitter.sizes()[0] == window.card_explorer.preferred_width()


def test_the_window_reopens_at_the_size_it_was_closed(qtbot):
    first = make_shown_window(qtbot)
    opened_at = first.size()
    # The window may refuse to be this narrow: how narrow it can be grows with the font
    first.resize(720, 480)
    closed_at = first.size()
    assert closed_at != opened_at
    first.close()

    second = make_shown_window(qtbot)
    assert second.size() == closed_at


def test_opening_the_same_deck_twice_reuses_its_tab(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    first = window.new_deck_view_tab(deck_path=str(MINIMAL_DECK_PATH))
    count_after_first = window.tab_widget.count()
    window.new_canvas_tab()
    window.tab_widget.setCurrentIndex(window.tab_widget.count() - 1)

    second = window.new_deck_view_tab(deck_path=str(MINIMAL_DECK_PATH))

    assert second is first
    assert window.tab_widget.count() == count_after_first + 1  # only the canvas tab
    assert window.tab_widget.currentWidget() is first


def test_the_same_deck_reached_by_a_path_object_reuses_its_tab(qtbot):
    """The reference deck is a Path for some reason."""
    window = MainWindow()
    qtbot.addWidget(window)

    first = window.new_deck_view_tab(deck_path=str(MINIMAL_DECK_PATH))
    second = window.new_deck_view_tab(deck_path=MINIMAL_DECK_PATH)

    assert second is first


def test_a_deck_that_wont_parse_warns_and_opens_no_tab(qtbot, tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    (tmp_path / "deck.toml").write_text("[deck\n")
    window = MainWindow()
    qtbot.addWidget(window)
    count = window.tab_widget.count()

    assert window.new_deck_view_tab(deck_path=str(tmp_path)) is None

    assert len(warnings) == 1
    assert window.tab_widget.count() == count


def test_a_deck_views_selection_opens_on_a_new_canvas(qtbot):
    window = make_shown_window(qtbot)
    deck_tab = window.new_deck_view_tab(deck_path=str(MINIMAL_DECK_PATH))
    deck_tab.grid.selectAll()
    tabs_before = window.tab_widget.count()

    deck_tab.new_canvas_from_selection()

    canvas = window.tab_widget.currentWidget()
    assert isinstance(canvas, CanvasTab)
    assert window.tab_widget.count() == tabs_before + 1
    placed = [item for item in canvas.scene.items() if isinstance(item, DraggableCardItem)]
    assert sorted(item.card_data.canonical_id for item in placed) == [
        "major_arcana.00",
        "major_arcana.01",
    ]
    assert all(item.deck is deck_tab.deck for item in placed)


def test_a_deck_link_from_a_card_view_reuses_the_open_deck_tab(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    first = window.new_deck_view_tab(deck_path=str(MINIMAL_DECK_PATH))
    count_before = window.tab_widget.count()
    window.new_canvas_tab()
    window.tab_widget.setCurrentIndex(window.tab_widget.count() - 1)

    window.handle_tab_navigation("open_deck_view", {"deck_path": str(MINIMAL_DECK_PATH)})

    assert window.tab_widget.count() == count_before + 1
    assert window.tab_widget.currentWidget() is first


def make_shown_window(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    return window


def middle_click(qtbot, tab_bar, index, release_index=None):
    """Press and release the middle button over tabs."""
    press = tab_bar.tabRect(index).center()
    release = tab_bar.tabRect(index if release_index is None else release_index).center()
    qtbot.mousePress(tab_bar, Qt.MouseButton.MiddleButton, pos=press)
    qtbot.mouseRelease(tab_bar, Qt.MouseButton.MiddleButton, pos=release)


def test_middle_click_closes_exactly_one_tab(qtbot):
    window = make_shown_window(qtbot)
    for _ in range(4):
        window.new_canvas_tab()
    tab_bar = window.tab_widget.tabBar()
    count_before = window.tab_widget.count()
    doomed = window.tab_widget.widget(1)
    survivor = window.tab_widget.widget(2)

    middle_click(qtbot, tab_bar, 1)

    assert window.tab_widget.count() == count_before - 1
    assert window.tab_widget.indexOf(doomed) == -1
    assert window.tab_widget.indexOf(survivor) != -1


def canvases(window):
    tabs = window.tab_widget
    return [tabs.widget(i) for i in range(tabs.count()) if isinstance(tabs.widget(i), CanvasTab)]


def test_double_clicking_beside_the_tabs_opens_one_canvas(qtbot):
    window = make_shown_window(qtbot)
    window.new_canvas_tab()
    tab_bar = window.tab_widget.tabBar()
    last = tab_bar.tabRect(tab_bar.count() - 1)
    beside = last.center() + QPoint(last.width(), 0)
    assert tab_bar.rect().contains(beside), "the bar runs on past its tabs"

    qtbot.mouseDClick(tab_bar, Qt.MouseButton.LeftButton, pos=beside)

    assert len(canvases(window)) == 2
    assert window.tab_widget.currentWidget() is canvases(window)[-1]


def stub_rename_dialog(monkeypatch, answer=("", False)):
    calls = []

    def get_text(*args, **kwargs):
        calls.append(kwargs.get("text"))
        return answer

    monkeypatch.setattr(QInputDialog, "getText", get_text)
    return calls


def test_double_clicking_a_tab_neither_opens_nor_renames(qtbot, monkeypatch):
    renames = stub_rename_dialog(monkeypatch)
    window = make_shown_window(qtbot)
    window.new_canvas_tab()
    tab_bar = window.tab_widget.tabBar()

    qtbot.mouseDClick(tab_bar, Qt.MouseButton.LeftButton, pos=tab_bar.tabRect(0).center())

    assert len(canvases(window)) == 1
    assert renames == []


def test_double_clicking_below_the_strip_opens_nothing(qtbot):
    window = make_shown_window(qtbot)
    window.new_canvas_tab()

    page = window.tab_widget.rect().center()
    qtbot.mouseDClick(window.tab_widget, Qt.MouseButton.LeftButton, pos=page)

    assert len(canvases(window)) == 1


def menu_labels(menu):
    return [action.text() for action in menu.actions() if not action.isSeparator()]


def test_a_tabs_context_menu_offers_rename_and_close(qtbot):
    window = make_shown_window(qtbot)
    window.new_canvas_tab()

    menu = window.tab_context_menu(0)

    assert menu_labels(menu) == ["Rename tab…", "Close tab"]
    assert all(action.isEnabled() for action in menu.actions())


def test_only_a_canvas_tab_can_be_renamed(qtbot):
    window = make_shown_window(qtbot)
    window.new_library_action.trigger()
    window.new_canvas_tab()

    rename, close = window.tab_context_menu(0).actions()

    assert not rename.isEnabled()
    assert close.isEnabled()


def test_rename_tab_renames_the_tab_it_was_opened_on(qtbot, monkeypatch):
    renames = stub_rename_dialog(monkeypatch, answer=("Celtic Cross", True))
    window = make_shown_window(qtbot)
    first = window.new_canvas_tab()
    window.new_canvas_tab()  # current, and not the one clicked

    rename, _ = window.tab_context_menu(window.tab_widget.indexOf(first)).actions()
    rename.trigger()

    assert renames == ["Canvas"]
    assert window.tab_widget.tabText(window.tab_widget.indexOf(first)) == "Celtic Cross"
    assert first.tab_name == "Celtic Cross"


def test_close_tab_closes_the_tab_it_was_opened_on(qtbot):
    window = make_shown_window(qtbot)
    doomed = window.new_canvas_tab()
    survivor = window.new_canvas_tab()  # current, and not the one clicked

    _, close = window.tab_context_menu(window.tab_widget.indexOf(doomed)).actions()
    close.trigger()

    assert window.tab_widget.indexOf(doomed) == -1
    assert window.tab_widget.indexOf(survivor) != -1


def test_the_welcome_tab_can_be_closed_but_not_renamed(qtbot):
    window = make_shown_window(qtbot)
    assert window.tab_widget.tabText(0) == "Welcome"

    rename, close = window.tab_context_menu(0).actions()

    assert not rename.isEnabled()
    assert close.isEnabled()


def test_a_canvas_renamed_welcome_is_not_taken_for_the_welcome_tab(qtbot, monkeypatch):
    stub_rename_dialog(monkeypatch, answer=("Welcome", True))
    window = make_shown_window(qtbot)
    canvas = window.new_canvas_tab()
    window.show_tab_rename_dialog(window.tab_widget.indexOf(canvas))

    rename, close = window.tab_context_menu(window.tab_widget.indexOf(canvas)).actions()
    assert rename.isEnabled() and close.isEnabled()

    window.new_library_action.trigger()
    assert window.tab_widget.indexOf(canvas) != -1


def file_menu(window):
    return window.menuBar().actions()[0].menu()


def test_opening_a_tab_takes_no_drill_down(qtbot):
    """The New submenu is gone: three items did not earn a level of navigation.

    The one submenu is the spreads a reading starts from, which is a list, not a level.
    """
    window = MainWindow()
    qtbot.addWidget(window)
    actions = file_menu(window).actions()
    submenus = [action for action in actions if action.menu()]
    assert submenus == [window.new_reading_menu.menuAction()]


def test_file_makes_then_opens_then_saves_then_handles_tabs(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    blocks = [[]]
    for action in file_menu(window).actions():
        if action.isSeparator():
            blocks.append([])
        else:
            blocks[-1].append(action.text())

    assert blocks == [
        [
            COMMANDS["new_canvas"],
            MAIN_WINDOW["new_reading_from_spread"],
            COMMANDS["new_spread"],
            COMMANDS["new_deck"],
        ],
        [COMMANDS["open_deck"], COMMANDS["open_deck_folder"]],
        [window.save_action.text()],
        [COMMANDS["new_card_view"], COMMANDS["close_tab"]],
        [COMMANDS["quit"]],
    ]


def test_the_new_tab_shortcuts_survived_the_flattening(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    shortcuts = {
        action.text(): action.shortcut().toString() for action in file_menu(window).actions()
    }
    assert shortcuts[COMMANDS["new_canvas"]] == "Ctrl+N"
    assert shortcuts[COMMANDS["new_card_view"]] == "Ctrl+T"
    assert window.new_library_action.shortcut().toString() == "Ctrl+L"


def test_the_tab_bar_has_a_new_tab_button(qtbot):
    """What every tabbed app has: one click for the default tab, an arrow for the rest."""
    window = MainWindow()
    qtbot.addWidget(window)
    corner = window.tab_widget.cornerWidget(Qt.Corner.TopRightCorner)
    buttons = corner.findChildren(QToolButton)
    new_tab = next(b for b in buttons if b.menu() is not None)

    assert new_tab.defaultAction() is window.new_canvas_action
    assert new_tab.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
    assert new_tab.menu().actions() == [
        window.new_canvas_action,
        window.new_library_action,
        window.new_card_view_action,
        window.new_spread_action,
        window.new_reading_menu.menuAction(),
    ]


def test_the_new_tab_button_actually_opens_a_tab(qtbot):
    """The button's default action is the shared QAction, so triggering it is the click."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.new_canvas_action.trigger()
    # The new-tab helpers close the Welcome tab as they open, so the count is unchanged.
    assert isinstance(window.tab_widget.currentWidget(), CanvasTab)

    window.new_library_action.trigger()
    assert isinstance(window.tab_widget.currentWidget(), LibraryTab)


def test_opening_a_card_closes_the_welcome_tab(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    tab = window.add_card_tab(CardViewTab())

    titles = [window.tab_widget.tabText(i) for i in range(window.tab_widget.count())]
    assert titles == [tab.card.display_name]


def test_a_new_card_view_is_labelled_as_it_is_added(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    window.new_card_view_tab()

    tab = window.tab_widget.currentWidget()
    index = window.tab_widget.currentIndex()
    assert window.tab_widget.tabText(index) == tab.card.display_name
    assert not window.tab_widget.tabIcon(index).isNull()


def test_the_search_button_is_still_reachable(qtbot):
    """It shared the corner with nothing before; now it shares a container."""
    window = MainWindow()
    qtbot.addWidget(window)
    corner = window.tab_widget.cornerWidget(Qt.Corner.TopRightCorner)
    assert len(corner.findChildren(QToolButton)) == 2


SEARCH_BUTTON_STYLESHEET = """
            QToolButton {
                border: none;
                background-color: transparent;
                margin: 2px;
            }
            QToolButton:hover {
                background-color: rgba(128, 128, 128, 0.2);
                border-radius: 2px;
            }
        """


def test_only_the_mac_search_button_takes_the_styles_own_metrics(qtbot):
    """Under macOS a stylesheet sets it higher than the + beside it."""
    linux = corner_search_button(platform="linux")
    mac = corner_search_button(platform="darwin")
    qtbot.addWidget(linux)
    qtbot.addWidget(mac)

    assert linux.styleSheet() == SEARCH_BUTTON_STYLESHEET
    assert not linux.autoRaise()
    assert mac.styleSheet() == ""
    assert mac.autoRaise()


def help_menu(window):
    return next(
        action.menu()
        for action in window.menuBar().actions()
        if action.text().replace("&", "") == "Help"
    )


def test_help_menu_offers_a_path_to_the_bug_tracker(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    labels = [action.text().replace("&", "") for action in help_menu(window).actions()]

    assert labels == [
        "Welcome",
        "Frequently Asked Questions",
        "Report Bug",
        "Community and Q/A",
        "",  # separator
        "About Tarot Canvas",
    ]


def test_the_help_menu_opens_the_community(qtbot, monkeypatch):
    from tarot_canvas.ui import main_window as main_window_module
    from tarot_canvas.ui.metainfo import load_about_data

    opened = []
    monkeypatch.setattr(
        main_window_module.QDesktopServices, "openUrl", lambda url: opened.append(url.toString())
    )
    window = MainWindow()
    qtbot.addWidget(window)

    (action,) = (a for a in help_menu(window).actions() if a.text() == MAIN_WINDOW["community"])
    action.trigger()

    assert opened == [load_about_data().community]


def test_the_faq_url_also_comes_from_the_metainfo(qtbot, monkeypatch):
    from tarot_canvas.ui import main_window as main_window_module
    from tarot_canvas.ui.metainfo import load_about_data

    opened = []
    monkeypatch.setattr(
        main_window_module.QDesktopServices, "openUrl", lambda url: opened.append(url.toString())
    )

    window = MainWindow()
    qtbot.addWidget(window)
    window.show_faqs()

    assert opened == [load_about_data().faq]


def deck_link(tab):
    """The href behind the deck's name in the overview pane."""
    return tab.overview_tab.deck_value.text().split("'")[1]


@pytest.mark.parametrize(
    "open_a_card",
    [
        pytest.param(lambda w, card, deck: w.new_card_view_tab(), id="File > New Card View"),
        pytest.param(lambda w, card, deck: w.open_card_view(card, deck), id="open_card_view"),
        pytest.param(
            lambda w, card, deck: w.handle_tab_navigation(
                "open_card_view", {"card": card, "deck": deck}
            ),
            id="navigation request",
        ),
    ],
)
def test_the_deck_link_opens_the_deck_however_the_card_was_opened(
    qtbot, open_a_card, stub_deck_library
):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    deck = stub_deck_library.reference()
    open_a_card(window, deck.random_card(), deck)
    tab = window.tab_widget.currentWidget()

    tab.overview_tab.on_deck_link_clicked(deck_link(tab))

    assert isinstance(window.tab_widget.currentWidget(), DeckViewTab)


# -- card clipboard ------------------------------------------------------------


def edit_menu(window):
    return next(
        action.menu()
        for action in window.menuBar().actions()
        if action.text().replace("&", "") == "Edit"
    )


def activate(qtbot, window, widget):
    """Shortcuts only fire in the active window, at whatever has focus."""
    window.activateWindow()
    qtbot.waitActive(window)
    widget.setFocus()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is widget)


def ctrl(qtbot, widget, key):
    qtbot.keyClick(widget, key, Qt.KeyboardModifier.ControlModifier)


def test_the_edit_menu_lists_its_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    entries = [action.objectName() for action in edit_menu(window).actions()]

    assert entries == [
        "window.cut",
        "window.copy_card",
        "window.paste_card",
        "window.delete",
        "",
        "window.select_all",
        "window.deselect",
        "",
        "window.find",
    ]
    assert window.copy_card_action.shortcut().toString() == "Ctrl+C"
    assert window.paste_card_action.shortcut().toString() == "Ctrl+V"


def top_menus(window):
    return {action.text().replace("&", ""): action.menu() for action in window.menuBar().actions()}


def test_the_settings_menu_holds_the_theme_and_the_configure_action(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    menus = top_menus(window)
    titles = list(menus)
    settings_title = next(
        title for title, menu in menus.items() if window.preferences_action in menu.actions()
    )
    settings_menu = menus[settings_title]

    # Between Tools and Help, as KDE apps place it
    position = titles.index(settings_title)
    assert titles[position - 1 : position + 2] == ["Tools", settings_title, "Help"]

    theme_entry, separator, configure = settings_menu.actions()
    assert window.theme_actions[ThemeType.DARK] in theme_entry.menu().actions()
    assert separator.isSeparator()
    assert configure is window.preferences_action
    assert configure.menuRole() == QAction.MenuRole.PreferencesRole


def test_the_view_menu_no_longer_holds_the_theme(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    view_menu = top_menus(window)["View"]

    assert all(action.menu() is None for action in view_menu.actions())


def test_ctrl_c_and_ctrl_v_are_bound_exactly_once(qtbot):
    """Two bindings of one key make Qt fire neither; that is the Ctrl+P bug."""
    from PyQt6.QtGui import QAction, QKeySequence, QShortcut

    window, card_view = make_window_with_card_view(qtbot)
    window.new_canvas_tab()

    for key in ("Ctrl+C", "Ctrl+V"):
        sequence = QKeySequence(key)
        bound = [a for a in window.findChildren(QAction) if sequence in a.shortcuts()]
        bound += [s for s in window.findChildren(QShortcut) if s.key() == sequence]
        assert len(bound) == 1, key


def test_copy_card_is_offered_by_a_card_view_and_not_an_empty_canvas(qtbot):
    window, card_view = make_window_with_card_view(qtbot)
    assert window.copy_card_action.isEnabled()

    window.new_canvas_tab()
    assert not window.copy_card_action.isEnabled()

    window.tab_widget.setCurrentWidget(card_view)
    assert window.copy_card_action.isEnabled()


def test_a_card_copied_in_one_deck_is_pasted_from_that_deck(qtbot, clipboard, other_deck):
    window = make_shown_window(qtbot)
    window.open_card_view(other_deck.find_card("major_arcana.01"), other_deck)
    window.copy_card_action.trigger()

    canvas = window.new_canvas_tab()
    assert window.paste_card_action.isEnabled()
    window.paste_card_action.trigger()

    cards = [item for item in canvas.scene.items() if isinstance(item, DraggableCardItem)]
    assert len(cards) == 1
    assert cards[0].card_data.canonical_id == "major_arcana.01"
    assert cards[0].card_data.default_image().startswith(str(other_deck.root_path))


def test_a_canvas_card_opens_from_its_own_deck(qtbot, other_deck):
    window, canvas = make_window_with_canvas(qtbot)
    assert canvas.deck is not other_deck
    centre = canvas.view.viewport().rect().center()
    item = canvas.add_specific_card(
        other_deck.find_card("major_arcana.01"),
        card_deck=other_deck,
        at=canvas.view.mapToScene(centre),
    )

    qtbot.mouseDClick(
        canvas.view.viewport(),
        Qt.MouseButton.LeftButton,
        pos=canvas.view.mapFromScene(item.sceneBoundingRect().center()),
    )

    card_view = window.tab_widget.currentWidget()
    assert isinstance(card_view, CardViewTab)
    assert card_view.deck is other_deck


def test_paste_waits_for_a_card_on_the_clipboard(qtbot, clipboard):
    window, canvas = make_window_with_canvas(qtbot)
    assert not window.paste_card_action.isEnabled()
    assert not canvas.paste_action.isEnabled()

    clipboard.setText("just some text")
    assert not window.paste_card_action.isEnabled()

    window.open_card_view(canvas.deck.random_card(), canvas.deck)
    window.copy_card_action.trigger()
    assert not window.paste_card_action.isEnabled(), "a card view has nowhere to paste"

    window.tab_widget.setCurrentWidget(canvas)
    assert window.paste_card_action.isEnabled()
    assert canvas.paste_action.isEnabled()


def test_ctrl_c_copies_the_card_and_ctrl_v_places_it(qtbot, clipboard):
    window, card_view = make_window_with_card_view(qtbot)
    activate(qtbot, window, card_view.image_view)
    ctrl(qtbot, card_view.image_view, Qt.Key.Key_C)
    assert clipboard.mimeData().hasFormat(CARD_MIME)

    canvas = window.new_canvas_tab()
    activate(qtbot, window, canvas.view)
    ctrl(qtbot, canvas.view, Qt.Key.Key_V)

    cards = [item for item in canvas.scene.items() if isinstance(item, DraggableCardItem)]
    assert [c.card_data.canonical_id for c in cards] == [card_view.card.canonical_id]

    ctrl(qtbot, canvas.view, Qt.Key.Key_V)
    cards = [item for item in canvas.scene.items() if isinstance(item, DraggableCardItem)]
    assert len(cards) == 2


def test_a_copy_pastes_again_on_the_same_canvas(qtbot, clipboard):
    window, card_view = make_window_with_card_view(qtbot)
    window.copy_card_action.trigger()
    canvas = window.new_canvas_tab()
    window.paste_card_action.trigger()
    assert window.paste_card_action.isEnabled()

    window.paste_card_action.trigger()
    cards = [item for item in canvas.scene.items() if isinstance(item, DraggableCardItem)]
    assert len(cards) == 2


def test_ctrl_c_still_copies_in_fullscreen(qtbot, clipboard):
    """The menu bar is hidden there, which would take its shortcuts with it."""
    window, card_view = make_window_with_card_view(qtbot)
    window.toggle_tab_fullscreen()
    assert not window.menuBar().isVisible()

    activate(qtbot, window, card_view.image_view)
    ctrl(qtbot, card_view.image_view, Qt.Key.Key_C)

    assert clipboard.mimeData().hasFormat(CARD_MIME)


def test_ctrl_c_in_a_note_copies_the_text_not_the_card(qtbot, clipboard):
    window, card_view = make_window_with_card_view(qtbot)
    notes = card_view.notes_tab
    card_view.info_tabs.setCurrentWidget(notes)
    notes.stack.setCurrentWidget(notes.editor_page)
    editor = notes.note_editor
    editor.setEnabled(True)
    editor.setPlainText("The Tower, again")
    editor.selectAll()

    activate(qtbot, window, editor)
    ctrl(qtbot, editor, Qt.Key.Key_C)

    assert clipboard.text() == "The Tower, again"
    assert not clipboard.mimeData().hasFormat(CARD_MIME)


def test_ctrl_c_in_esoterica_copies_the_text_not_the_card(qtbot, clipboard, monkeypatch):
    from types import SimpleNamespace

    from PyQt6.QtWidgets import QLabel

    from tarot_canvas.models.esoterica import Entry, SourceReading
    from tarot_canvas.models.esoterica_registry import Role
    from tarot_canvas.ui.card_view import esoterica_tab

    entry = Entry("passages", "text", Role.PRINCIPAL, "Selectable passage text.")
    readings = [SourceReading("A Source", None, (entry,), ())]
    manager = SimpleNamespace(
        read_card=lambda _card_id, deck=None: readings,
        has_enabled_sources=lambda: True,
        families_present=frozenset,
    )
    monkeypatch.setattr(esoterica_tab, "get_esoterica_manager", lambda: manager)

    window, card_view = make_window_with_card_view(qtbot)
    card_view.info_tabs.setCurrentWidget(card_view.esoterica_tab)
    text = card_view.esoterica_tab.passage_widgets[0].findChildren(QLabel)[-1]
    qtbot.waitUntil(text.isVisible)

    activate(qtbot, window, text)
    text.setSelection(0, len("Selectable"))
    assert text.selectedText() == "Selectable"
    ctrl(qtbot, text, Qt.Key.Key_C)

    assert clipboard.text() == "Selectable"
    assert not clipboard.mimeData().hasFormat(CARD_MIME)


def window_with_tabs(qtbot, count):
    window = make_shown_window(qtbot)
    while window.tab_widget.count() < count:
        window.new_canvas_tab()
    window.tab_widget.setCurrentIndex(0)
    window.activateWindow()
    qtbot.waitActive(window)
    # A shortcut needs a focus widget to be delivered from
    window.card_explorer.setFocus()
    qtbot.waitUntil(window.isActiveWindow)
    return window


def alt(qtbot, widget, number: int) -> None:
    """Alt and a digit, or Cmd on the Mac"""
    qtbot.keyClick(widget, *combination(f"window.tab_{number}"))


def test_alt_and_a_number_picks_the_tab_at_that_position(qtbot):
    window = window_with_tabs(qtbot, 3)

    alt(qtbot, window, 3)
    assert window.tab_widget.currentIndex() == 2

    alt(qtbot, window, 1)
    assert window.tab_widget.currentIndex() == 0


def test_alt_and_a_number_past_the_last_tab_does_nothing(qtbot):
    window = window_with_tabs(qtbot, 2)

    alt(qtbot, window, 5)
    assert window.tab_widget.currentIndex() == 0


def test_alt_9_picks_the_last_tab_however_many_there_are(qtbot):
    window = window_with_tabs(qtbot, 3)
    alt(qtbot, window, 9)
    assert window.tab_widget.currentIndex() == 2

    while window.tab_widget.count() < 12:
        window.new_canvas_tab()
    alt(qtbot, window, 9)
    assert window.tab_widget.currentIndex() == 11


def test_alt_8_still_means_the_eighth_tab(qtbot):
    window = window_with_tabs(qtbot, 12)

    alt(qtbot, window, 8)
    assert window.tab_widget.currentIndex() == 7


def test_alt_and_a_number_works_from_inside_a_tab(qtbot):
    window = window_with_tabs(qtbot, 2)
    tab = window.tab_widget.widget(0)
    tab.view.setFocus()

    alt(qtbot, tab.view, 2)
    assert window.tab_widget.currentIndex() == 1


def test_the_tab_numbers_are_bound_exactly_once_and_survive_fullscreen(qtbot):
    window = make_shown_window(qtbot)
    for number in range(1, 10):
        key = commands.default_keys(f"window.tab_{number}")[0]
        actions = [a for a in window.findChildren(QAction) if key in a.shortcuts()]
        shortcuts = [s for s in window.findChildren(QShortcut) if s.key() == key]
        assert len(actions) + len(shortcuts) == 1
        assert actions[0] in window.actions()


def test_the_tab_numbers_use_cmd_on_macos(qtbot):
    window = make_shown_window(qtbot)
    window.add_tab_number_shortcuts(platform="darwin")

    shortcuts = [action.shortcut() for action in window.actions()]
    assert QKeySequence("Ctrl+1") in shortcuts
    assert QKeySequence("Ctrl+9") in shortcuts


def test_a_first_launch_fits_the_screen_and_a_kept_geometry_comes_back(qtbot):
    from PyQt6.QtCore import QSize

    from tarot_canvas.settings import MAIN_WINDOW_GEOMETRY_KEY, get_settings
    from tarot_canvas.ui.main_window import FIRST_LAUNCH_SIZE, first_launch_size

    assert first_launch_size(QSize(3840, 2160)) == FIRST_LAUNCH_SIZE
    assert first_launch_size(QSize(1366, 720)) == QSize(1280, 720)

    window = MainWindow()
    qtbot.addWidget(window)
    assert window.size() == first_launch_size(window.screen().availableGeometry().size())

    window.resize(500, 400)
    get_settings().setValue(MAIN_WINDOW_GEOMETRY_KEY, window.saveGeometry())
    again = MainWindow()
    qtbot.addWidget(again)
    assert again.size() == QSize(500, 400)


@pytest.mark.parametrize(
    ("picked", "opened"), [("/tmp/x.tarotdeck", ["/tmp/x.tarotdeck"]), ("", [])]
)
def test_open_deck_opens_the_tarotdeck_picked(qtbot, monkeypatch, picked, opened):
    window = MainWindow()
    qtbot.addWidget(window)
    calls = []
    monkeypatch.setattr(
        main_window_module.QFileDialog, "getOpenFileName", lambda *args: (picked, "")
    )
    monkeypatch.setattr(window, "open_deck_file_temporarily", calls.append)

    window.open_deck_file()

    assert calls == opened
