import html
import os
from dataclasses import replace
from pathlib import Path

import pytest
from PyQt6.QtCore import QPointF, QSize, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette, QPixmap
from PyQt6.QtWidgets import QLabel, QMenu, QMessageBox, QStyleOptionViewItem

from tarot_canvas.models import spreads, staged_delete
from tarot_canvas.models.deck_types import Card, CardKind
from tarot_canvas.models.spread_events import spread_events
from tarot_canvas.models.spreads import Position, Spread
from tarot_canvas.settings import (
    LIBRARY_SORT_KEY,
    LIBRARY_SPREADS_SORT_KEY,
    LIBRARY_VIEW_DECKS,
    LIBRARY_VIEW_KEY,
    LIBRARY_VIEW_NOTES,
    LIBRARY_VIEW_SPREADS,
    LIBRARY_VIEWS,
    get_settings,
)
from tarot_canvas.ui import commands
from tarot_canvas.ui.canvas.card_item import DraggableCardItem
from tarot_canvas.ui.canvas.tab_icon import (
    DIAGRAM,
    MINIMAP,
    layout_marks,
    render_spread,
    spread_marks,
)
from tarot_canvas.ui.card_colours import SLOT_COLOUR
from tarot_canvas.ui.library.decks.model import SORT_AUTHOR
from tarot_canvas.ui.library.roles import (
    SORT_COUNT,
    SORT_NAME,
    DimmedRole,
    PinnedRole,
    PreviewRole,
    SubtitleRole,
    ToggleRole,
)
from tarot_canvas.ui.library.section_row import is_section
from tarot_canvas.ui.library.spreads.details_pane import SpreadDetails
from tarot_canvas.ui.library.spreads.model import SORT_EDITED, SORT_NEWEST, SpreadPathRole
from tarot_canvas.ui.library.spreads.page import SpreadsPage
from tarot_canvas.ui.library.spreads.row_delegate import SpreadRowDelegate
from tarot_canvas.ui.library.tab import LibraryTab
from tarot_canvas.ui.main_window import MainWindow
from tarot_canvas.ui.strings import READINGS, SPREADS
from tarot_canvas.ui.tabs.canvas_tab import CanvasTab
from tarot_canvas.ui.tabs.spread_tab import SpreadTab

Answer = QMessageBox.StandardButton
UNIT = QSize(200, 340)


@pytest.fixture(autouse=True)
def card_unit(monkeypatch):
    """The stub deck's art is one pixel square"""
    for module in (
        "canvas.slot_item",
        "tabs.spread_tab",
        "tabs.canvas_tab",
        "library.spreads.model",
        "library.spreads.details_pane",
    ):
        monkeypatch.setattr(f"tarot_canvas.ui.{module}.card_unit_size", lambda: UNIT)


@pytest.fixture(autouse=True)
def discard_on_teardown(monkeypatch):
    """A window left with unsaved work would otherwise wait on a dialog as it closes"""
    monkeypatch.setattr(
        "tarot_canvas.ui.main_window.QMessageBox.warning", lambda *_: Answer.Discard
    )


def store(base, stamp, spread):
    folder = base / str(stamp)
    folder.mkdir(parents=True)
    spreads.save(folder, spread)
    return folder


def two_slots(name="Two"):
    return Spread(
        name=name,
        description="First paragraph\nstill first.\n\nSecond paragraph.",
        sources=({"url": "https://example.org/a", "author": "Jane", "note": "from a zine"},),
        positions=(
            Position(id="p1", label="Past", meaning="What led here", x=-1.0, y=0.5),
            Position(id="p2", label="Future", meaning="Whither", x=1.0, y=-0.5, rotation=90.0),
        ),
    )


@pytest.fixture
def page(qtbot, spreads_base):
    store(spreads_base, 1000, two_slots("Older"))
    store(
        spreads_base, 2000, Spread(name="Newer", positions=(Position(id="p1", meaning="Zephyr"),))
    )
    page = SpreadsPage()
    qtbot.addWidget(page)
    page.resize(600, 500)
    return page


def listed(page):
    """(is a heading, text) of every row, in order"""
    model = page.list_model
    indexes = [model.index(row, 0) for row in range(model.rowCount())]
    return [(is_section(index), index.data()) for index in indexes]


def names(page):
    """The spreads' names, in order, without the headings"""
    return [text for heading, text in listed(page) if not heading]


def index_of(page, name):
    texts = [text for _heading, text in listed(page)]
    return page.list_model.index(texts.index(name), 0)


def first_spread(page):
    return index_of(page, names(page)[0])


@pytest.fixture
def window(qtbot, spreads_base):
    window = MainWindow()
    qtbot.addWidget(window)
    return window


def open_library(window):
    library = LibraryTab()
    window.tab_widget.addTab(library, "Library")
    window.tab_widget.setCurrentWidget(library)
    library.show_view(LIBRARY_VIEW_SPREADS)
    return library


# -- marks


def test_a_spread_gives_one_slot_mark_per_position_keeping_its_shape():
    marks = layout_marks(spread_marks(two_slots(), UNIT), MINIMAP.max_fill)

    assert [mark.colour for mark in marks] == [SLOT_COLOUR, SLOT_COLOUR]
    left, right = marks
    assert left.x < right.x
    assert left.y > right.y
    assert right.angle == 90.0
    assert left.h / left.w == pytest.approx(UNIT.height() / UNIT.width())


def test_a_spreads_marks_paint(qapp):
    marks = layout_marks(spread_marks(two_slots(), UNIT), MINIMAP.max_fill)
    image = render_spread(marks, MINIMAP, 64)
    empty = render_spread((), MINIMAP, 64)

    assert image != empty


def test_a_spread_with_no_positions_has_no_marks():
    assert layout_marks(spread_marks(Spread(), UNIT)) == ()


# -- the list


def test_rows_are_newest_first_by_folder_number(qtbot, spreads_base):
    for stamp in (9, 10, 100):
        store(spreads_base, stamp, Spread(name=str(stamp)))
    page = SpreadsPage()
    qtbot.addWidget(page)

    assert names(page) == ["100", "10", "9"]


def test_a_row_says_its_name_slot_count_and_first_paragraph(page):
    older = index_of(page, "Older")

    assert older.data(SubtitleRole) == SPREADS["slot_count"].format(count=2)
    assert older.data(PreviewRole) == "First paragraph still first."
    assert index_of(page, "Newer").data(SubtitleRole) == SPREADS["slot_count_one"]


def test_a_spread_with_no_name_is_listed_as_untitled(qtbot, spreads_base):
    store(spreads_base, 1, Spread())
    page = SpreadsPage()
    qtbot.addWidget(page)

    assert names(page) == [SPREADS["untitled"]]


@pytest.mark.parametrize(
    "word, found",
    [
        ("older", ["Older"]),
        ("second paragraph", ["Older"]),
        ("FUTURE", ["Older"]),
        ("zephyr", ["Newer"]),
        ("Jane", ["Older"]),
        ("zine", ["Older"]),
        ("example.org", []),
    ],
)
def test_search_reads_the_name_prose_slots_and_sources(page, word, found):
    page.set_search(word)

    assert names(page) == found


def test_a_source_value_that_is_not_text_does_not_break_search(qtbot, spreads_base):
    store(spreads_base, 1, Spread(name="Odd", sources=({"author": 3},)))
    page = SpreadsPage()
    qtbot.addWidget(page)

    page.set_search("3")

    assert names(page) == ["Odd"]


def test_no_spreads_says_so_and_no_match_says_that(qtbot, spreads_base, page):
    page.set_search("nothing has this")
    assert page.empty_label.text() == SPREADS["empty_no_match"]

    empty = SpreadsPage(base=spreads_base / "none")
    qtbot.addWidget(empty)
    assert empty.empty_label.text() == SPREADS["empty"]


def test_the_list_follows_saving(page, spreads_base):
    store(spreads_base, 3000, Spread(name="Newest"))

    spread_events().spreads_changed.emit()

    assert names(page)[0] == "Newest"


# -- sorting


def slots(count):
    return tuple(Position(id=f"p{number}") for number in range(1, count + 1))


@pytest.fixture
def sorted_page(qtbot, spreads_base):
    """Oldest to newest: Banana has 3 slots, apple 1 and Cherry 2. Banana was edited last"""
    paths = [
        store(spreads_base, 1000, Spread(name="Banana", positions=slots(3))),
        store(spreads_base, 2000, Spread(name="apple", positions=slots(1))),
        store(spreads_base, 3000, Spread(name="Cherry", positions=slots(2))),
    ]
    for edited, path in zip((300, 100, 200), paths, strict=True):
        os.utime(path / spreads.SPREAD_FILE, (edited, edited))
    page = SpreadsPage()
    qtbot.addWidget(page)
    return page


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        (SORT_NEWEST, ["Cherry", "apple", "Banana"]),
        (SORT_NAME, ["apple", "Banana", "Cherry"]),
        (SORT_COUNT, ["apple", "Cherry", "Banana"]),
        (SORT_EDITED, ["Banana", "Cherry", "apple"]),
    ],
)
def test_each_sort_orders_the_rows(sorted_page, sort, expected):
    sorted_page.set_sort_key(sort)

    assert names(sorted_page) == expected


def test_a_tie_goes_by_name(qtbot, spreads_base):
    store(spreads_base, 1000, Spread(name="Zebra", positions=slots(2)))
    store(spreads_base, 2000, Spread(name="Ant", positions=slots(2)))
    page = SpreadsPage()
    qtbot.addWidget(page)

    page.set_sort_key(SORT_COUNT)

    assert names(page) == ["Ant", "Zebra"]


def test_an_untitled_spread_sorts_by_the_name_it_shows(qtbot, spreads_base):
    store(spreads_base, 1000, Spread())
    store(spreads_base, 2000, Spread(name="Zebra"))
    store(spreads_base, 3000, Spread(name="Ant"))
    page = SpreadsPage()
    qtbot.addWidget(page)

    page.set_sort_key(SORT_NAME)

    assert names(page) == ["Ant", SPREADS["untitled"], "Zebra"]


def test_a_sort_change_keeps_the_selection(sorted_page):
    sorted_page.select(index_of(sorted_page, "apple").data(SpreadPathRole))

    sorted_page.set_sort_key(SORT_NAME)

    assert sorted_page._selected_path() == index_of(sorted_page, "apple").data(SpreadPathRole)


def test_a_search_keeps_the_sort(sorted_page):
    sorted_page.set_sort_key(SORT_NAME)

    sorted_page.set_search("an")

    assert names(sorted_page) == ["Banana"]
    sorted_page.set_search("")
    assert names(sorted_page) == ["apple", "Banana", "Cherry"]


def test_saving_moves_a_spread_to_the_top_of_recently_edited(sorted_page):
    sorted_page.set_sort_key(SORT_EDITED)
    path = index_of(sorted_page, "apple").data(SpreadPathRole)

    spreads.save(path, Spread(name="apple", positions=slots(1)))
    spread_events().spreads_changed.emit()

    assert names(sorted_page)[0] == "apple"


def test_a_page_opens_on_the_saved_sort(qtbot, sorted_page):
    sorted_page.set_sort_key(SORT_NAME)

    again = SpreadsPage()
    qtbot.addWidget(again)

    assert names(again) == ["apple", "Banana", "Cherry"]


def test_an_unknown_saved_sort_is_newest(qtbot, sorted_page):
    get_settings().setValue(LIBRARY_SPREADS_SORT_KEY, "nonsense")

    again = SpreadsPage()
    qtbot.addWidget(again)

    assert again.sort_key() == SORT_NEWEST


def sort_keys(library):
    combo = library.sort_combo
    return [combo.itemData(row) for row in range(combo.count())]


def test_the_combo_offers_each_views_own_sorts(window, spreads_base):
    library = open_library(window)

    assert not library.sort_combo.isHidden()
    assert sort_keys(library) == [SORT_NEWEST, SORT_NAME, SORT_COUNT, SORT_EDITED]
    assert library.sort_combo.toolTip() == SPREADS["sort_tooltip"]

    library.show_view(LIBRARY_VIEW_DECKS)
    assert SORT_AUTHOR in sort_keys(library)
    assert SORT_EDITED not in sort_keys(library)

    library.show_view(LIBRARY_VIEW_NOTES)
    assert library.sort_combo.isHidden()


def test_each_view_keeps_its_own_sort(window, spreads_base):
    library = open_library(window)
    combo = library.sort_combo
    combo.setCurrentIndex(combo.findData(SORT_EDITED))

    library.show_view(LIBRARY_VIEW_DECKS)
    combo.setCurrentIndex(combo.findData(SORT_AUTHOR))
    library.show_view(LIBRARY_VIEW_SPREADS)

    assert combo.currentData() == SORT_EDITED
    assert library.spreads_page.sort_key() == SORT_EDITED
    assert library.decks_page.list_model.sort_key() == SORT_AUTHOR
    settings = get_settings()
    assert settings.value(LIBRARY_SPREADS_SORT_KEY, type=str) == SORT_EDITED
    assert settings.value(LIBRARY_SORT_KEY, type=str) == SORT_AUTHOR


def test_opening_on_spreads_keeps_the_decks_saved_sort(window, spreads_base):
    get_settings().setValue(LIBRARY_VIEW_KEY, LIBRARY_VIEW_SPREADS)
    get_settings().setValue(LIBRARY_SORT_KEY, SORT_AUTHOR)

    library = LibraryTab()
    window.tab_widget.addTab(library, "Library")

    assert library.decks_page.list_model.sort_key() == SORT_AUTHOR
    assert library.sort_combo.currentData() == SORT_NEWEST


# -- new spread


def test_the_new_spread_button_is_the_spread_views_alone(window, spreads_base):
    library = open_library(window)
    button = library.new_spread_button

    assert not button.isHidden()
    assert button.text() == commands.by_id("window.new_spread").text

    for view in LIBRARY_VIEWS:
        library.show_view(view)
        assert button.isHidden() == (view != LIBRARY_VIEW_SPREADS)


def test_the_new_spread_button_opens_an_unsaved_spread(window, spreads_base):
    library = open_library(window)

    library.new_spread_button.click()

    tab = window.tab_widget.currentWidget()
    assert isinstance(tab, SpreadTab)
    assert tab.spread_path is None


def test_a_row_paints_the_spreads_shape(page):
    delegate = SpreadRowDelegate(page.list_view)
    side = 120
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("white"))
    painter = QPainter(image)

    delegate._paint_well(painter, image.rect(), page.palette(), index_of(page, "Older"))
    painter.end()

    assert image.pixelColor(side // 2, 4) != QColor("white")


def numbered_cross():
    """Two same-centred slots, the second across the first and above it"""
    return Spread(
        positions=(
            Position(id="a", x=0, y=0, z=0),
            Position(id="b", x=0, y=0, rotation=90, z=1),
        )
    )


def test_a_numberless_spread_has_no_numbers_in_its_marks():
    assert all(mark.number is None for mark in layout_marks(spread_marks(numbered_cross(), UNIT)))


def test_numbers_are_drawn_when_a_mark_has_one(qapp):
    spread = numbered_cross()
    plain = layout_marks(spread_marks(spread, UNIT), DIAGRAM.max_fill)
    numbered = layout_marks(spread_marks(spread, UNIT, numbered=True), DIAGRAM.max_fill)

    assert render_spread(numbered, DIAGRAM, 200) != render_spread(plain, DIAGRAM, 200)


def test_a_number_too_small_to_read_is_left_out(qapp):
    spread = numbered_cross()
    plain = layout_marks(spread_marks(spread, UNIT), DIAGRAM.max_fill)
    numbered = layout_marks(spread_marks(spread, UNIT, numbered=True), DIAGRAM.max_fill)
    style = replace(DIAGRAM, min_number=1.0)

    assert render_spread(numbered, style, 200) == render_spread(plain, style, 200)


def test_a_covered_slot_keeps_its_number(qapp):
    spread = numbered_cross()
    marks = layout_marks(spread_marks(spread, UNIT, numbered=True), DIAGRAM.max_fill)
    bottom, top = marks

    only_top = render_spread((bottom._replace(number=None), top), DIAGRAM, 200)

    assert render_spread(marks, DIAGRAM, 200) != only_top


# -- the details pane


def shown_text(page):
    return [label.text() for label in page.details_pane.section_labels()]


def test_the_pane_shows_the_spread_with_its_slots_in_number_order(page):
    page._select_index(index_of(page, "Older"))

    pane = page.details_pane
    assert pane.heading_label.text() == "Older"
    texts = shown_text(page)
    assert "Second paragraph." in texts[1]
    assert texts[1].count("<p ") == 2
    assert texts[2:7] == [
        SPREADS["slots_title"],
        "1. Past",
        "What led here",
        "2. Future",
        "Whither",
    ]
    # The source comes last, as a credit under no heading
    assert len(texts) == 7
    (credit,) = pane.credits()
    assert credit.pair.title.text() == '<a href="https://example.org/a">Jane</a>'
    assert credit.pair.author is None
    assert credit.note.text() == "from a zine"


def credit_shown(qtbot, spreads_base, *sources):
    store(spreads_base, 1, Spread(name="X", sources=sources))
    page = SpreadsPage()
    qtbot.addWidget(page)
    page._select_index(first_spread(page))
    credits = page.details_pane.credits()
    return credits[0] if len(sources) == 1 else credits


def test_a_source_is_its_work_over_its_author(qtbot, spreads_base):
    source = {"name": "Holistic Tarot", "author": "Benebell Wen", "publisher": "N"}

    credit = credit_shown(qtbot, spreads_base, source)

    assert credit.pair.title.text() == "Holistic Tarot"
    assert credit.pair.author.text() == "Benebell Wen"
    assert credit.note is None and credit.address is None


def test_a_linked_source_links_its_work(qtbot, spreads_base):
    source = {"name": "Holistic Tarot", "author": "B", "url": "https://example.org/h"}

    credit = credit_shown(qtbot, spreads_base, source)

    assert credit.pair.title.text() == '<a href="https://example.org/h">Holistic Tarot</a>'
    assert credit.pair.title.openExternalLinks()
    assert credit.address is None


def test_a_source_s_year_follows_its_author(qtbot, spreads_base):
    source = {"name": "Holistic Tarot", "author": "Benebell Wen", "year": 2015}

    credit = credit_shown(qtbot, spreads_base, source)

    assert credit.pair.title.text() == "Holistic Tarot"
    assert credit.pair.author.text() == SPREADS["source_year"].format(
        source="Benebell Wen", year=2015
    )


def test_with_no_author_the_year_follows_the_work(qtbot, spreads_base):
    credit = credit_shown(qtbot, spreads_base, {"name": "Holistic Tarot", "year": 2015})

    assert credit.pair.title.text() == SPREADS["source_year"].format(
        source="Holistic Tarot", year=2015
    )
    assert credit.pair.author is None


def test_with_no_work_the_author_is_the_title(qtbot, spreads_base):
    credit = credit_shown(qtbot, spreads_base, {"author": "A"})

    assert credit.pair.title.text() == "A"
    assert credit.pair.author is None


def test_the_note_follows_the_author_muted(qtbot, spreads_base):
    credit = credit_shown(qtbot, spreads_base, {"author": "A", "note": "p. 12"})
    column = credit.layout()

    assert column.indexOf(credit.note) > column.indexOf(credit.pair)
    assert credit.note.text() == "p. 12"
    assert credit.note.wordWrap()
    assert credit.note.foregroundRole() == QPalette.ColorRole.PlaceholderText


def test_what_was_taken_is_not_shown(qtbot, spreads_base):
    source = {"name": "Holistic Tarot", "author": "B", "took": ["layout", "positions"]}

    credit = credit_shown(qtbot, spreads_base, source)

    assert not hasattr(credit, "took")
    shown = [label.text() for label in credit.findChildren(QLabel)]
    assert shown == ["Holistic Tarot", "B"]


def test_an_address_that_is_not_a_link_is_its_own_line_after_the_note(qtbot, spreads_base):
    source = {"author": "A", "note": "p. 12", "url": "a shop in Leeds"}

    credit = credit_shown(qtbot, spreads_base, source)
    column = credit.layout()

    assert credit.address.text() == "a shop in Leeds"
    assert column.indexOf(credit.address) > column.indexOf(credit.note)
    assert credit.address.foregroundRole() == QPalette.ColorRole.PlaceholderText


def test_each_source_is_its_own_block_in_order(qtbot, spreads_base):
    credits = credit_shown(qtbot, spreads_base, {"author": "A"}, {"author": "B"})

    assert [credit.pair.title.text() for credit in credits] == ["A", "B"]


def test_a_source_is_small_and_its_author_dim(page):
    page._select_index(index_of(page, "Older"))

    (credit,) = page.details_pane.credits()
    body = page.details_pane.section_labels()[1]
    assert credit.pair.title.font().pointSizeF() < body.font().pointSizeF()
    assert credit.note.font().pointSizeF() < body.font().pointSizeF()
    assert credit.note.foregroundRole() == QPalette.ColorRole.PlaceholderText


def test_the_pane_draws_a_spread_beside_its_text(page):
    page._select_index(index_of(page, "Older"))

    pane = page.details_pane
    assert pane.diagram.isVisibleTo(pane)
    assert shown_text(page)


def test_a_spread_with_no_positions_has_no_diagram(page):
    page._select_index(index_of(page, "Older"))

    pane = page.details_pane
    pane.show_details(SpreadDetails(Path("empty"), Spread(name="Empty", description="Words")))

    assert not pane.diagram.isVisibleTo(pane)
    assert shown_text(page)


def test_clearing_the_pane_clears_the_diagram(page):
    page._select_index(index_of(page, "Older"))

    pane = page.details_pane
    pane.show_details(None)

    assert not pane.diagram.isVisibleTo(pane)


def test_showing_another_spread_leaves_none_of_the_last_on_screen(page):
    page._select_index(index_of(page, "Older"))
    before = page.details_pane.section_labels() + page.details_pane.credits()

    page._select_index(index_of(page, "Newer"))

    assert not any(label.isVisibleTo(page.details_pane) for label in before)


def test_description_and_a_source_are_escaped(qtbot, spreads_base):
    spread = Spread(
        name="X",
        description="<b>bold</b>",
        sources=({"author": "<i>A</i>", "url": "not a link"},),
    )
    store(spreads_base, 1, spread)
    page = SpreadsPage()
    qtbot.addWidget(page)

    page._select_index(first_spread(page))

    description = shown_text(page)[1]
    (credit,) = page.details_pane.credits()
    assert "<b>" not in description
    assert credit.pair.title.text() == html.escape("<i>A</i>")
    assert credit.address.textFormat() == Qt.TextFormat.PlainText
    assert credit.address.text() == "not a link"


def test_a_slot_with_no_label_or_meaning_is_only_its_number(qtbot, spreads_base):
    store(spreads_base, 1, Spread(name="X", positions=(Position(id="p1"),)))
    page = SpreadsPage()
    qtbot.addWidget(page)

    page._select_index(first_spread(page))

    assert shown_text(page) == [SPREADS["slots_title"], "1."]


# -- opening


def test_activating_a_row_opens_its_pane_and_no_tab(window, spreads_base):
    folder = store(spreads_base, 1000, two_slots())
    library = open_library(window)
    page = library.spreads_page
    tabs = window.tab_widget.count()

    page.list_view.activated.emit(first_spread(page))

    assert window.tab_widget.count() == tabs
    assert window.tab_widget.currentWidget() is library
    assert library.details_pane_is_open()
    assert page.details_pane.details().path == folder


def test_the_panes_edit_opens_the_spreads_tab(window, spreads_base):
    folder = store(spreads_base, 1000, two_slots())
    library = open_library(window)
    page = library.spreads_page
    page.select(folder)

    page.details_pane.edit_button.click()

    tab = window.tab_widget.currentWidget()
    assert isinstance(tab, SpreadTab)
    assert tab.spread_path == folder
    assert [slot.label for slot in tab.slots()] == ["Past", "Future"]
    assert not tab.has_unsaved_changes()


def test_the_panes_edit_sits_on_the_titles_line_at_its_end(qtbot, page):
    pane = page.details_pane
    pane.resize(500, 400)
    pane.show()
    qtbot.waitExposed(pane)
    page._select_index(index_of(page, "Older"))

    title, edit = pane.heading_label.geometry(), pane.edit_button.geometry()
    assert edit.left() > title.right()
    assert edit.top() < title.bottom() and title.top() < edit.bottom()
    assert edit.right() > pane.width() - 2 * edit.width()


def test_the_panes_edit_raises_a_tab_already_open(window, spreads_base):
    folder = store(spreads_base, 1000, two_slots())
    library = open_library(window)
    tab = window.open_spread(folder)
    window.tab_widget.setCurrentWidget(library)
    tabs = window.tab_widget.count()
    library.spreads_page.select(folder)

    library.spreads_page.details_pane.edit_button.click()

    assert window.tab_widget.count() == tabs
    assert window.tab_widget.currentWidget() is tab


def test_the_panes_edit_opens_a_built_in_unmodified(window, spreads_base, included_base):
    folder = ship(included_base, "celtic", two_slots("Celtic"))
    library = open_library(window)
    library.spreads_page.select(folder)

    library.spreads_page.details_pane.edit_button.click()

    tab = window.tab_widget.currentWidget()
    assert isinstance(tab, SpreadTab)
    assert tab.spread_path == folder
    assert window.tab_widget.tabText(window.tab_widget.currentIndex()) == "Celtic"


# -- deleting


def test_deleting_takes_the_row_and_undo_brings_it_back_selected(page, spreads_base):
    folder = spreads_base / "1000"

    page.delete(folder)

    assert names(page) == ["Newer"]
    assert not folder.exists()
    assert page.message.isVisibleTo(page)

    page.undo_action.trigger()

    assert names(page) == ["Newer", "Older"]
    assert spreads.load(folder).name == "Older"
    assert not page.message.isVisibleTo(page)
    assert page.list_view.currentIndex().data(SpreadPathRole) == folder


def test_dismissing_the_message_makes_the_delete_final(page, spreads_base):
    page.delete(spreads_base / "1000")

    page.message.dismiss()

    assert sorted(path.name for path in spreads_base.iterdir()) == ["2000"]


def test_a_second_delete_makes_the_first_final(page, spreads_base):
    page.delete(spreads_base / "1000")
    page.delete(spreads_base / "2000")

    page.undo_action.trigger()

    assert names(page) == ["Newer"]
    assert sorted(path.name for path in spreads_base.iterdir()) == ["2000"]


def test_a_delete_that_fails_keeps_the_row_and_says_so(page, spreads_base, monkeypatch):
    def refuse(_path):
        raise OSError("no")

    monkeypatch.setattr(staged_delete, "stage", refuse)

    page.delete(spreads_base / "1000")

    assert names(page) == ["Newer", "Older"]
    assert page.message.label.text() == SPREADS["delete_failed"]
    assert page.staged is None


def menu_entries(menu):
    """Each entry's label, without the key it shows"""
    return [
        None if action.isSeparator() else action.text().split("\t")[0] for action in menu.actions()
    ]


def menu_action(menu, text):
    return next(action for action in menu.actions() if action.text() == text)


# Start Reading first, destructive last
READING_ENTRIES = [READINGS["open"], READINGS["open_with"], None]


def test_a_users_rows_menu_starts_a_reading_edits_duplicates_and_deletes(page, qtbot, spreads_base):
    menu = page.row_menu(index_of(page, "Older"))
    assert menu_entries(menu) == [
        *READING_ENTRIES,
        SPREADS["pin"],
        SPREADS["edit"],
        SPREADS["duplicate"],
        None,
        SPREADS["delete"],
    ]
    reading, _with, _, _pin, edit, duplicate, _separator, delete = menu.actions()

    for action, signal in [
        (reading, page.reading_requested),
        (edit, page.edit_requested),
        (duplicate, page.duplicate_requested),
        (delete, page.delete_requested),
    ]:
        with qtbot.waitSignal(signal) as requested:
            action.trigger()
        assert requested.args == [spreads_base / "1000"]


def test_the_menus_edit_opens_the_spreads_tab(window, spreads_base):
    folder = store(spreads_base, 1000, two_slots())
    library = open_library(window)
    page = library.spreads_page

    menu_action(page.row_menu(first_spread(page)), SPREADS["edit"]).trigger()

    tab = window.tab_widget.currentWidget()
    assert isinstance(tab, SpreadTab)
    assert tab.spread_path == folder


def test_deleting_the_shown_spread_empties_and_closes_the_pane(window, spreads_base):
    folder = store(spreads_base, 1000, two_slots())
    store(spreads_base, 2000, Spread(name="Other"))
    library = open_library(window)
    page = library.spreads_page
    page.select(folder)
    library.toggle_details_pane()
    assert library.details_pane_is_open()

    page.delete_requested.emit(folder)

    assert page.details_pane.details() is None
    assert not library.details_pane_is_open()
    assert not library.details_toggle.isEnabled()


def test_a_spread_saved_again_updates_the_pane(page, spreads_base):
    page._select_index(index_of(page, "Older"))
    folder = spreads_base / "1000"
    spreads.save(folder, Spread(name="Renamed"))

    page.refresh()

    assert page.details_pane.heading_label.text() == "Renamed"
    assert page.list_view.currentIndex().data() == "Renamed"


def test_deleting_an_open_spread_closes_its_tab_first(window, spreads_base):
    folder = store(spreads_base, 1000, two_slots())
    library = open_library(window)
    tab = window.open_spread(folder)

    library.spreads_page.delete_requested.emit(folder)

    assert window.tab_widget.indexOf(tab) == -1
    assert not folder.exists()
    assert window.tab_widget.currentWidget() is library


def test_cancelling_the_tabs_close_cancels_the_delete(window, spreads_base, monkeypatch):
    folder = store(spreads_base, 1000, two_slots())
    library = open_library(window)
    tab = window.open_spread(folder)
    tab.mark_modified()
    monkeypatch.setattr("tarot_canvas.ui.main_window.QMessageBox.warning", lambda *_: Answer.Cancel)

    library.spreads_page.delete_requested.emit(folder)

    assert window.tab_widget.indexOf(tab) != -1
    assert folder.exists()
    assert library.spreads_page.staged is None
    tab._modified = False


def test_closing_the_library_makes_a_pending_delete_final(window, spreads_base):
    folder = store(spreads_base, 1000, two_slots())
    library = open_library(window)
    library.spreads_page.delete(folder)

    window.close_tab(window.tab_widget.indexOf(library))

    assert list(spreads_base.iterdir()) == []


# -- saving a layout


def add_card(tab, centre, z, orient=0):
    card = DraggableCardItem(
        _pixmap(), Card(canonical_id=f"card{z}", kind=CardKind.MAJOR, display_name=f"card{z}"), tab
    )
    card.setPos(centre - card.boundingRect().center())
    card.setZValue(z)
    card.set_orient(orient)
    tab.scene.addItem(card)
    return card


def _pixmap():
    pixmap = QPixmap(150, 260)
    pixmap.fill(QColor("white"))
    return pixmap


def centre(item):
    return item.pos() + item.boundingRect().center()


def test_a_layout_becomes_an_unsaved_spread_of_numbered_slots(window, spreads_base):
    canvas = window.new_canvas_tab()
    add_card(canvas, QPointF(0, 0), 1)
    add_card(canvas, QPointF(400, 0), 3)
    add_card(canvas, QPointF(200, 200), 2, orient=90)

    canvas.commands["canvas.save_layout_as_spread"].trigger()

    tab = window.tab_widget.currentWidget()
    assert isinstance(tab, SpreadTab) and tab is not canvas
    slots = tab.slots()
    assert [slot.number for slot in slots] == [1, 2, 3]
    assert [slot.position_id for slot in slots] == ["p1", "p2", "p3"]
    assert [slot.orient for slot in slots] == [0, 90, 0]
    assert [slot.zValue() for slot in slots] == [1, 2, 3]
    assert [slot.label for slot in slots] == ["", "", ""]

    # Where the cards were, from the first
    first = centre(slots[0])
    for slot, (x, y) in zip(slots[1:], ((200, 200), (400, 0)), strict=True):
        assert centre(slot).x() - first.x() == pytest.approx(x, abs=0.5)
        assert centre(slot).y() - first.y() == pytest.approx(y, abs=0.5)

    assert len(canvas.cards()) == 3
    assert tab.spread_path is None and tab.has_unsaved_changes()
    assert list(spreads_base.glob("*")) == []


def test_ctrl_s_keeps_the_new_spread(window, spreads_base):
    canvas = window.new_canvas_tab()
    add_card(canvas, QPointF(0, 0), 1)
    canvas.on_save_layout_as_spread()

    assert window.tab_widget.currentWidget().save()

    (folder,) = spreads_base.iterdir()
    assert len(spreads.load(folder).positions) == 1


def test_the_command_needs_a_card(qtbot, window):
    canvas = window.new_canvas_tab()
    action = canvas.commands["canvas.save_layout_as_spread"]
    assert not action.isEnabled()

    card = add_card(canvas, QPointF(0, 0), 1)
    assert action.isEnabled()

    canvas.scene.removeItem(card)
    assert not action.isEnabled()


def test_it_is_on_a_canvass_toolbar_after_align_with_no_default_key(window):
    canvas = window.new_canvas_tab()
    actions = canvas.toolbar.actions()
    align = actions.index(canvas.commands["canvas.align"])

    assert actions[align + 1] is canvas.commands["canvas.save_layout_as_spread"]
    assert commands.by_id("canvas.save_layout_as_spread").defaults == ()


def test_a_spread_tab_has_no_such_command(window):
    tab = window.new_spread_tab()

    assert "canvas.save_layout_as_spread" not in tab.commands


# -- nothing selected, nothing changed


@pytest.mark.parametrize(
    "command",
    ["canvas.rotate", "canvas.delete", "canvas.bring_to_front", "canvas.send_to_back"],
)
def test_a_command_with_nothing_selected_leaves_a_saved_spread_unmodified(
    window, spreads_base, command
):
    tab = window.open_spread(store(spreads_base, 1000, two_slots()))

    tab.commands[command].setEnabled(True)
    tab.commands[command].trigger()

    assert not tab.has_unsaved_changes()


def test_a_plain_canvas_rotate_with_nothing_selected_reports_no_change(qtbot, window):
    canvas = window.new_canvas_tab()
    assert isinstance(canvas, CanvasTab)

    with qtbot.assertNotEmitted(canvas.layout_changed):
        canvas.on_flip_card()


# -- the spreads that ship with the app


def ship(included_base, slug, spread):
    folder = included_base / slug
    folder.mkdir(parents=True)
    spreads.save(folder, spread)
    return folder


@pytest.fixture
def shipped_page(qtbot, spreads_base, included_base):
    store(spreads_base, 1000, Spread(name="Mine old", positions=slots(1)))
    store(spreads_base, 2000, Spread(name="Mine new", positions=slots(3)))
    ship(included_base, "a", Spread(name="zodiac", positions=slots(2)))
    ship(included_base, "b", Spread(name="Celtic", positions=slots(4)))
    page = SpreadsPage()
    qtbot.addWidget(page)
    return page


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        (SORT_NEWEST, ["Mine new", "Mine old", "Celtic", "zodiac"]),
        (SORT_EDITED, ["Mine new", "Mine old", "Celtic", "zodiac"]),
        (SORT_NAME, ["Mine new", "Mine old", "Celtic", "zodiac"]),
        (SORT_COUNT, ["Mine old", "Mine new", "zodiac", "Celtic"]),
    ],
)
def test_included_spreads_follow_the_users_in_their_own_order(shipped_page, sort, expected):
    shipped_page.set_sort_key(sort)

    assert names(shipped_page) == expected


def test_the_users_and_the_included_are_each_under_a_heading(shipped_page):
    assert listed(shipped_page) == [
        (True, SPREADS["section_mine"]),
        (False, "Mine new"),
        (False, "Mine old"),
        (True, SPREADS["section_included"]),
        (False, "Celtic"),
        (False, "zodiac"),
    ]


def test_an_included_row_says_only_its_slot_count(shipped_page):
    subtitle = index_of(shipped_page, "Celtic").data(SubtitleRole)

    assert subtitle == SPREADS["slot_count"].format(count=4)


def test_a_heading_cannot_be_selected(qtbot, shipped_page):
    shipped_page.resize(600, 500)
    shipped_page.show()
    qtbot.waitExposed(shipped_page)
    heading = index_of(shipped_page, SPREADS["section_included"])

    qtbot.mouseClick(
        shipped_page.list_view.viewport(),
        Qt.MouseButton.LeftButton,
        pos=shipped_page.list_view.visualRect(heading).center(),
    )

    assert heading not in shipped_page.list_view.selectionModel().selectedIndexes()
    assert shipped_page.list_view.currentIndex() != heading


def test_the_arrow_keys_step_over_a_heading(qtbot, shipped_page):
    shipped_page.resize(600, 500)
    shipped_page.show()
    qtbot.waitExposed(shipped_page)
    view = shipped_page.list_view
    shipped_page.select(index_of(shipped_page, "Mine old").data(SpreadPathRole))
    view.setFocus()

    qtbot.keyClick(view, Qt.Key.Key_Down)
    assert view.currentIndex().data() == "Celtic"

    qtbot.keyClick(view, Qt.Key.Key_Up)
    assert view.currentIndex().data() == "Mine old"


def test_a_heading_is_shorter_than_a_spread_row(shipped_page):
    view = shipped_page.list_view
    heading = view.visualRect(index_of(shipped_page, SPREADS["section_included"]))
    row = view.visualRect(index_of(shipped_page, "Celtic"))

    assert 0 < heading.height() < row.height()


def test_search_covers_included_spreads_too_and_keeps_only_sections_with_rows(shipped_page):
    shipped_page.set_search("celtic")
    assert listed(shipped_page) == [(True, SPREADS["section_included"]), (False, "Celtic")]

    shipped_page.set_search("mine")
    assert listed(shipped_page) == [
        (True, SPREADS["section_mine"]),
        (False, "Mine new"),
        (False, "Mine old"),
    ]


def test_only_included_spreads_is_not_empty(qtbot, spreads_base, included_base):
    ship(included_base, "a", Spread(name="Line", positions=slots(3)))
    page = SpreadsPage()
    qtbot.addWidget(page)

    # A section with no rows has no heading
    assert listed(page) == [(True, SPREADS["section_included"]), (False, "Line")]
    assert page.list_model.has_items()


def test_an_included_rows_menu_starts_a_reading_and_duplicates_and_a_heading_has_none(
    qtbot, shipped_page, monkeypatch
):
    executed = []
    monkeypatch.setattr(QMenu, "exec", lambda menu, *_: executed.append(menu_entries(menu)))
    shipped_page.resize(600, 500)
    shipped_page.show()
    qtbot.waitExposed(shipped_page)

    def right_click(name):
        rect = shipped_page.list_view.visualRect(index_of(shipped_page, name))
        assert shipped_page.list_view.indexAt(rect.center()).data() == name
        shipped_page._on_context_menu(rect.center())

    assert shipped_page.row_menu(index_of(shipped_page, SPREADS["section_included"])) is None
    right_click(SPREADS["section_included"])
    assert executed == []

    right_click("Celtic")
    right_click("Mine new")
    assert executed == [
        [*READING_ENTRIES, SPREADS["pin"], SPREADS["duplicate"], None, SPREADS["hide"]],
        [
            *READING_ENTRIES,
            SPREADS["pin"],
            SPREADS["edit"],
            SPREADS["duplicate"],
            None,
            SPREADS["delete"],
        ],
    ]


# -- the menu button


def menu_button_centre(page, index):
    view = page.list_view
    option = QStyleOptionViewItem()
    option.initFrom(view)
    option.rect = view.visualRect(index)
    return page.row_delegate._layout(option).menu.center()


def test_pressing_a_rows_menu_button_opens_its_menu(qtbot, shipped_page, monkeypatch):
    executed = []
    monkeypatch.setattr(QMenu, "exec", lambda menu, *_: executed.append(menu_entries(menu)))
    shipped_page.resize(600, 500)
    shipped_page.show()
    qtbot.waitExposed(shipped_page)
    viewport = shipped_page.list_view.viewport()

    for name in ("Mine new", "Celtic"):
        centre = menu_button_centre(shipped_page, index_of(shipped_page, name))
        qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=centre)

    assert executed == [
        [
            *READING_ENTRIES,
            SPREADS["pin"],
            SPREADS["edit"],
            SPREADS["duplicate"],
            None,
            SPREADS["delete"],
        ],
        [*READING_ENTRIES, SPREADS["pin"], SPREADS["duplicate"], None, SPREADS["hide"]],
    ]


def test_a_heading_has_no_menu_button(qtbot, shipped_page, monkeypatch):
    executed = []
    monkeypatch.setattr(QMenu, "exec", lambda menu, *_: executed.append(menu))
    shipped_page.resize(600, 500)
    shipped_page.show()
    qtbot.waitExposed(shipped_page)
    heading = index_of(shipped_page, SPREADS["section_included"])
    centre = shipped_page.list_view.visualRect(heading)
    centre = QPointF(centre.right() - 20, centre.center().y()).toPoint()

    qtbot.mouseClick(shipped_page.list_view.viewport(), Qt.MouseButton.LeftButton, pos=centre)

    assert executed == []


def test_duplicating_a_built_in_opens_an_unsaved_copy_saved_as_the_users(
    window, spreads_base, included_base
):
    folder = ship(included_base, "celtic", two_slots("Celtic"))
    before = (folder / spreads.SPREAD_FILE).read_bytes()
    library = open_library(window)
    page = library.spreads_page

    menu_action(page.row_menu(index_of(page, "Celtic")), SPREADS["duplicate"]).trigger()

    tab = window.tab_widget.currentWidget()
    assert isinstance(tab, SpreadTab)
    assert tab.spread_path is None
    assert window.tab_widget.tabText(window.tab_widget.currentIndex()) == SPREADS[
        "unsaved_tab"
    ].format(title="Celtic")

    tab.save()

    assert tab.spread_path.parent == spreads_base
    saved = spreads.load(tab.spread_path)
    assert saved.name == "Celtic"
    assert saved.sources == ()
    assert (folder / spreads.SPREAD_FILE).read_bytes() == before


def test_a_duplicate_that_cannot_load_says_so(window, spreads_base, monkeypatch):
    shown = []
    monkeypatch.setattr(window.toast, "show_message", shown.append)
    tabs = window.tab_widget.count()

    assert window.duplicate_spread(spreads_base / "missing") is None

    assert shown == [SPREADS["open_failed"]]
    assert window.tab_widget.count() == tabs


def test_delete_refuses_an_included_spread(shipped_page, included_base):
    folder = index_of(shipped_page, "Celtic").data(SpreadPathRole)
    before = (folder / spreads.SPREAD_FILE).read_bytes()

    shipped_page.delete(folder)

    assert (folder / spreads.SPREAD_FILE).read_bytes() == before
    assert shipped_page.staged is None
    assert "Celtic" in names(shipped_page)


# -- pin and hide ------------------------------------------------------------


def trigger(page, name, text):
    menu_action(page.row_menu(index_of(page, name)), text).trigger()


def toggle_row(page):
    model = page.list_model
    return next(
        index
        for index in (model.index(row, 0) for row in range(model.rowCount()))
        if index.data(ToggleRole)
    )


def test_a_pinned_spread_leads_under_pinned_and_leaves_its_section(shipped_page):
    trigger(shipped_page, "Celtic", SPREADS["pin"])
    trigger(shipped_page, "Mine old", SPREADS["pin"])

    assert listed(shipped_page) == [
        (True, SPREADS["section_pinned"]),
        (False, "Mine old"),  # newest first, and an included spread has no date
        (False, "Celtic"),
        (True, SPREADS["section_mine"]),
        (False, "Mine new"),
        (True, SPREADS["section_included"]),
        (False, "zodiac"),
    ]
    assert index_of(shipped_page, "Celtic").data(PinnedRole)
    assert (
        menu_entries(shipped_page.row_menu(index_of(shipped_page, "Celtic")))[3]
        == (SPREADS["unpin"])
    )


def test_pinned_follows_the_views_sort(shipped_page):
    for name in ("Celtic", "zodiac"):
        trigger(shipped_page, name, SPREADS["pin"])

    shipped_page.set_sort_key(SORT_COUNT)
    assert names(shipped_page)[:2] == ["zodiac", "Celtic"]
    shipped_page.set_sort_key(SORT_NAME)
    assert names(shipped_page)[:2] == ["Celtic", "zodiac"]


def test_unpinning_puts_it_back_and_a_search_reaches_into_pinned(shipped_page):
    trigger(shipped_page, "Mine new", SPREADS["pin"])
    shipped_page.list_model.set_search("zod")
    assert listed(shipped_page) == [(True, SPREADS["section_included"]), (False, "zodiac")]

    shipped_page.list_model.set_search("Mine new")
    assert listed(shipped_page) == [(True, SPREADS["section_pinned"]), (False, "Mine new")]

    shipped_page.list_model.set_search("")
    trigger(shipped_page, "Mine new", SPREADS["unpin"])
    assert SPREADS["section_pinned"] not in [text for _, text in listed(shipped_page)]


def test_a_hidden_spread_leaves_included_for_a_quiet_row_that_shows_it_dimmed(shipped_page):
    trigger(shipped_page, "Celtic", SPREADS["hide"])

    assert names(shipped_page) == [
        "Mine new",
        "Mine old",
        "zodiac",
        SPREADS["hidden_show"].format(count=1),
    ]
    assert not toggle_row(shipped_page).flags() & Qt.ItemFlag.ItemIsSelectable

    shipped_page.list_view.clicked.emit(toggle_row(shipped_page))
    assert names(shipped_page) == [
        "Mine new",
        "Mine old",
        "Celtic",
        "zodiac",
        SPREADS["hidden_collapse"].format(count=1),
    ]
    celtic = index_of(shipped_page, "Celtic")
    assert celtic.data(DimmedRole)
    assert menu_entries(shipped_page.row_menu(celtic))[-1] == SPREADS["unhide"]

    trigger(shipped_page, "Celtic", SPREADS["unhide"])
    assert not index_of(shipped_page, "Celtic").data(DimmedRole)
    assert not any(
        index.data(ToggleRole)
        for index in map(
            lambda row: shipped_page.list_model.index(row, 0),
            range(shipped_page.list_model.rowCount()),
        )
    )


def test_return_on_the_quiet_row_shows_the_hidden_spreads(shipped_page):
    trigger(shipped_page, "Celtic", SPREADS["hide"])

    shipped_page.list_view.activated.emit(toggle_row(shipped_page))

    assert "Celtic" in names(shipped_page)


def test_a_search_finds_a_hidden_spread_dimmed_without_the_quiet_row(shipped_page):
    trigger(shipped_page, "Celtic", SPREADS["hide"])

    shipped_page.list_model.set_search("celt")

    assert listed(shipped_page) == [(True, SPREADS["section_included"]), (False, "Celtic")]
    assert index_of(shipped_page, "Celtic").data(DimmedRole)


def test_with_every_included_spread_hidden_the_section_keeps_its_quiet_row(qtbot, included_base):
    ship(included_base, "b", Spread(name="Celtic", positions=slots(4)))
    page = SpreadsPage()
    qtbot.addWidget(page)

    trigger(page, "Celtic", SPREADS["hide"])

    assert listed(page) == [
        (True, SPREADS["section_included"]),
        (False, SPREADS["hidden_show"].format(count=1)),
    ]
    assert page.list_model.has_items()
    assert not page.empty_label.isVisibleTo(page)


def test_pinning_a_hidden_spread_unhides_it(shipped_page):
    trigger(shipped_page, "Celtic", SPREADS["hide"])
    shipped_page.toggle_hidden()

    trigger(shipped_page, "Celtic", SPREADS["pin"])

    assert names(shipped_page)[0] == "Celtic"
    assert not index_of(shipped_page, "Celtic").data(DimmedRole)


def test_a_deleted_spread_takes_its_pin_once_the_delete_is_final(page, curation_file):
    trigger(page, "Older", SPREADS["pin"])
    older = index_of(page, "Older").data(SpreadPathRole)

    page.delete(older)
    assert "1000" in curation_file.read_text()  # Undo would bring it back pinned
    page.commit_pending_delete()

    assert "1000" not in curation_file.read_text()
