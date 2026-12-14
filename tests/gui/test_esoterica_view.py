import pytest
from PyQt6.QtCore import QItemSelectionModel, QMimeData, QModelIndex, QPoint, QPointF, Qt
from PyQt6.QtGui import QDropEvent, QGuiApplication, QIcon, QPalette
from PyQt6.QtWidgets import QStyleOptionViewItem

from tarot_canvas.models.coverage import CellState
from tarot_canvas.models.esoterica import EsotericaManager
from tarot_canvas.models.esoterica_events import esoterica_events
from tarot_canvas.models.library_curation import (
    esoterica_disabled,
    esoterica_pins,
    set_esoterica_disabled,
    set_esoterica_pin_order,
    set_esoterica_pinned,
)
from tarot_canvas.ui import strings, units
from tarot_canvas.ui.card_view.overview_tab import headline_of
from tarot_canvas.ui.library.esoterica import page as page_module
from tarot_canvas.ui.library.esoterica import row_delegate as source_row_delegate
from tarot_canvas.ui.library.esoterica.model import (
    CountRole,
    IdentifierRole,
    KindRole,
    RowKind,
)
from tarot_canvas.ui.library.esoterica.page import EsotericaPage
from tarot_canvas.ui.library.esoterica.row_delegate import GENERIC_ICON, type_icon
from tarot_canvas.ui.library.roles import PinnedRole, SubtitleRole
from tarot_canvas.ui.strings import label_for
from tarot_canvas.utils.path_helper import BUNDLED_ESOTERICA_PATH
from tests.unit.test_esoterica import every_card, write

FOOL = '[card."major_arcana.00".passages]\ntext = "The Fool."\n'


def source(name, author=None, license="CC0-1.0", extra=""):
    meta = f'[meta]\nname = "{name}"\nlicense = "{license}"\n'
    if author:
        meta += f'author = "{author}"\n'
    return meta + extra + FOOL


@pytest.fixture
def roots(tmp_path):
    return [tmp_path / "user", tmp_path / "bundled"]


@pytest.fixture
def manager(roots):
    user, bundled = roots
    write(user, "zeta.toml", source("zeta notes", "Zed"), identifier="me/zeta")
    write(
        user,
        "alpha.toml",
        source("Alpha Book", "Ann", extra='type = "book"\n'),
        identifier="me/alpha",
    )
    write(user, "anonymous.toml", FOOL, identifier=None)
    write(user, "a-old.toml", '[meta]\nid = "old"\n\n[passages]\ntext = "Old."\n')
    write(bundled, "alpha.toml", source("Alpha Book"), identifier="me/alpha")
    return EsotericaManager(roots)


@pytest.fixture
def page(qtbot, manager):
    page = EsotericaPage(manager)
    qtbot.addWidget(page)
    page.resize(800, 400)
    page.show()
    qtbot.waitExposed(page)
    return page


def rows(page):
    model = page.list_model
    return [
        (model.index(row, 0).data(KindRole), model.index(row, 0).data())
        for row in range(model.rowCount())
    ]


def row_of(page, name):
    model = page.list_model
    for row in range(model.rowCount()):
        index = model.index(row, 0)
        if index.data() == name:
            return index
    raise AssertionError(f"no row {name!r}")


def option_for(page, index):
    view = page.list_view
    option = QStyleOptionViewItem()
    view.initViewItemOption(option)
    option.rect = view.visualRect(index)
    return option


def checkbox_centre(page, index):
    return page.row_delegate._layout(option_for(page, index), index).checkbox.center()


def click_checkbox(qtbot, page, name):
    index = row_of(page, name)
    qtbot.mouseClick(
        page.list_view.viewport(),
        Qt.MouseButton.LeftButton,
        pos=checkbox_centre(page, index),
    )


# -- rows and sections ----------------------------------------------------


def test_your_sources_sort_by_name_and_skipped_files_follow_by_path(page):
    yours = label_for("library.section.yours")
    not_read = label_for("library.section.not_read")

    assert rows(page) == [
        (RowKind.SECTION, yours),
        (RowKind.SOURCE, "Alpha Book"),
        (RowKind.SOURCE, "zeta notes"),
        (RowKind.SECTION, not_read),
        (RowKind.NOT_READ, "a-old.toml"),
        (RowKind.NOT_READ, "anonymous.toml"),
    ]


def test_a_section_with_no_rows_has_no_heading(qtbot, roots):
    write(roots[0], "only.toml", source("Only"), identifier="me/only")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)

    assert [kind for kind, _ in rows(page)] == [RowKind.SECTION, RowKind.SOURCE]


def test_the_second_line_is_the_author_alone(page, roots):
    assert row_of(page, "zeta notes").data(SubtitleRole) == "Zed"
    # The bundled copy, with no author, is shadowed; the user's copy has one
    assert row_of(page, "Alpha Book").data(SubtitleRole) == "Ann"


def test_an_unknown_license_shows_as_written(qtbot, roots):
    write(roots[0], "odd.toml", source("Odd", license="Ask me first"), identifier="me/odd")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)

    # Not on the row, which carries the author alone
    assert row_of(page, "Odd").data(SubtitleRole) == ""
    page.select("me/odd")
    assert page.details_pane.license_label.text() == "Ask me first"


def test_a_skipped_file_shows_its_reason(page):
    reason = label_for("library.reason.no_identifier")

    assert row_of(page, "anonymous.toml").data(SubtitleRole) == reason


def test_the_count_is_the_cards_the_reader_shows(qtbot, roots):
    write(roots[0], "all.toml", every_card('text = "A."'), identifier="me/all")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)

    assert row_of(page, "all").data(CountRole) == 78


def test_a_section_row_cannot_be_selected(qtbot, page):
    heading = page.list_model.index(0, 0)
    qtbot.mouseClick(
        page.list_view.viewport(),
        Qt.MouseButton.LeftButton,
        pos=page.list_view.visualRect(heading).center(),
    )

    assert heading not in page.list_view.selectionModel().selectedIndexes()
    assert page.list_view.currentIndex() != heading


def test_search_matches_name_author_and_identifier(page):
    page.set_search("ALPHA")
    assert [name for kind, name in rows(page) if kind == RowKind.SOURCE] == ["Alpha Book"]

    page.set_search("zed")
    assert [name for kind, name in rows(page) if kind == RowKind.SOURCE] == ["zeta notes"]

    page.set_search("me/zeta")
    assert [name for kind, name in rows(page) if kind == RowKind.SOURCE] == ["zeta notes"]
    # Neither skipped file matches, so their section goes too
    assert [kind for kind, _ in rows(page)] == [RowKind.SECTION, RowKind.SOURCE]


def test_the_strip_hides_before_the_name_elides(page):
    index = row_of(page, "Alpha Book")
    option = option_for(page, index)
    delegate = page.row_delegate

    wide = delegate._layout(option, index)
    assert not wide.strip.isNull()

    option.rect.setWidth(wide.title.left() + 150)
    narrow = delegate._layout(option, index)
    assert narrow.strip.isNull()
    assert not narrow.checkbox.isNull()


# -- the checkbox ----------------------------------------------------------


def test_unchecking_a_row_turns_its_source_off_and_says_so(qtbot, page):
    with qtbot.waitSignal(esoterica_events().sources_changed, timeout=1000):
        click_checkbox(qtbot, page, "zeta notes")

    assert esoterica_disabled() == ["me/zeta"]
    assert row_of(page, "zeta notes").data(Qt.ItemDataRole.CheckStateRole) == (
        Qt.CheckState.Unchecked
    )

    with qtbot.waitSignal(esoterica_events().sources_changed, timeout=1000):
        click_checkbox(qtbot, page, "zeta notes")

    assert esoterica_disabled() == []
    assert row_of(page, "zeta notes").data(Qt.ItemDataRole.CheckStateRole) == (
        Qt.CheckState.Checked
    )


def test_space_toggles_the_current_row(qtbot, page):
    index = row_of(page, "Alpha Book")
    page.list_view.setFocus()
    page.list_view.selectionModel().setCurrentIndex(
        index, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )

    qtbot.keyClick(page.list_view, Qt.Key.Key_Space)

    assert esoterica_disabled() == ["me/alpha"]


def test_a_toggle_keeps_identifiers_it_did_not_read(qtbot, page):
    set_esoterica_disabled(["x/from-another-machine"])

    click_checkbox(qtbot, page, "zeta notes")

    assert esoterica_disabled() == ["x/from-another-machine", "me/zeta"]


def test_a_toggle_reads_no_file_again(qtbot, page, manager, monkeypatch):
    monkeypatch.setattr(manager, "reload", lambda: pytest.fail("reloaded on a toggle"))

    click_checkbox(qtbot, page, "zeta notes")

    assert manager.has_enabled_sources()


def test_a_skipped_file_has_no_checkbox(page):
    index = row_of(page, "anonymous.toml")
    layout = page.row_delegate._layout(option_for(page, index), index)

    assert layout.checkbox.isNull()
    assert layout.strip.isNull()
    assert layout.count.isNull()
    assert index.data(Qt.ItemDataRole.CheckStateRole) is None
    assert not page.list_model.flags(index) & Qt.ItemFlag.ItemIsUserCheckable


def test_a_change_elsewhere_keeps_the_selection(qtbot, page):
    page.select("me/zeta")

    set_esoterica_disabled(["me/alpha"])

    assert page.list_view.currentIndex().data(IdentifierRole) == "me/zeta"
    assert page.details_pane.details().identifier == "me/zeta"


# -- type icons ------------------------------------------------------------


@pytest.fixture
def generic_icons(monkeypatch):
    """The paths type_icon draws the app's own icon from"""
    seen = []

    def recording(path):
        seen.append(path)
        return QIcon()

    monkeypatch.setattr(source_row_delegate, "tinted_icon", recording)
    return seen


@pytest.mark.parametrize("source_type", [None, "x_lecture", 3])
def test_an_absent_or_unknown_type_gets_the_apps_icon(qapp, source_type, generic_icons):
    type_icon(source_type)

    assert generic_icons == [GENERIC_ICON]


def test_a_known_type_gets_its_theme_icon(qapp, generic_icons, monkeypatch):
    monkeypatch.setattr(source_row_delegate.QIcon, "hasThemeIcon", staticmethod(lambda _: True))

    type_icon("book")

    assert generic_icons == []


def test_a_theme_icon_the_theme_lacks_draws_nothing(qapp, monkeypatch):
    monkeypatch.setitem(source_row_delegate.SOURCE_TYPE_ICONS, "book", "no-such-icon-anywhere")

    assert type_icon("book") is None


def test_the_apps_icon_takes_the_text_colour_of_a_dark_scheme(qapp, theme_palette):
    """As a monochrome theme icon does, rather than staying black"""
    previous = QGuiApplication.palette()
    palette = QPalette(theme_palette)
    palette.setColor(QPalette.ColorRole.Text, theme_palette.color(QPalette.ColorRole.WindowText))
    QGuiApplication.setPalette(palette)
    try:
        image = type_icon(None).pixmap(64, 64).toImage()
    finally:
        QGuiApplication.setPalette(previous)

    opaque = [
        image.pixelColor(x, y)
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha() == 255
    ]
    assert opaque
    assert {colour.rgb() for colour in opaque} == {palette.color(QPalette.ColorRole.Text).rgb()}


# -- the details pane -------------------------------------------------------

ANNOTATES = """[meta]
name = "Notes on a Book"
author = "The Note Taker"
license = "CC-BY-4.0"
relation = "annotates"
version = "3"
copyright = "(c) The Note Taker"

[meta.work]
name = "A Book"
author = "The Book's Author"
published_date = "1980"
isbn = "0-00-000000-0"
url = "https://example.com/a-book?x=1&y=2"
"""


def pane_texts(pane, exclude=None):
    from PyQt6.QtWidgets import QLabel

    labels = pane.findChildren(QLabel)
    excluded = set(exclude.findChildren(QLabel)) if exclude is not None else set()
    return [label.text() for label in labels if label not in excluded and label.isVisibleTo(pane)]


def test_the_works_author_appears_only_in_the_work_group(qtbot, roots):
    write(roots[0], "notes.toml", ANNOTATES + FOOL, identifier="me/notes")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    pane = page.details_pane

    page.select("me/notes")

    assert pane.author_label.text() == "The Note Taker"
    assert pane.work_group.isVisibleTo(pane)
    assert pane.work_author_label.text() == "The Book's Author"
    assert pane.work_name_label.text() == "A Book"
    assert "The Book's Author" not in pane_texts(pane, exclude=pane.work_group)


def test_the_works_url_is_a_link(qtbot, roots):
    write(roots[0], "notes.toml", ANNOTATES + FOOL, identifier="me/notes")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    label = page.details_pane.work_url_label

    page.select("me/notes")

    assert label.openExternalLinks()
    assert label.text() == (
        '<a href="https://example.com/a-book?x=1&amp;y=2">example.com/a-book?x=1&amp;y=2</a>'
    )


def test_a_works_url_that_is_not_http_stays_plain_text(qtbot, roots):
    source = ANNOTATES.replace("https://example.com/a-book?x=1&y=2", "<b>ftp://a.book</b>")
    write(roots[0], "notes.toml", source + FOOL, identifier="me/notes")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    label = page.details_pane.work_url_label

    page.select("me/notes")

    assert label.textFormat() == Qt.TextFormat.PlainText
    assert not label.openExternalLinks()
    assert label.text() == "<b>ftp://a.book</b>"


def test_a_source_with_no_work_has_no_work_group(page):
    page.select("me/zeta")

    assert not page.details_pane.work_group.isVisibleTo(page.details_pane)


def test_the_pane_shows_the_copy_it_shadows(page, roots):
    _, bundled = roots
    page.select("me/alpha")
    pane = page.details_pane

    assert pane.identifier_label.text() == "me/alpha"
    assert pane.shadows_label.text() == str(bundled / "alpha.toml")
    assert pane.coverage_grid.isVisibleTo(pane)
    assert pane.coverage_grid.states()[0] == CellState.FILLED


def test_a_skipped_files_pane_shows_its_reason(page, roots):
    page.select(roots[0] / "anonymous.toml")
    pane = page.details_pane

    assert pane.heading_label.text() == "anonymous.toml"
    assert pane.author_label.text() == label_for("library.reason.no_identifier")
    assert not pane.coverage_grid.isVisibleTo(pane)
    assert not pane.identifier_label.isVisibleTo(pane)


def test_a_skipped_file_shows_its_path_and_no_source_file_group(page, roots):
    pane = page.details_pane
    pane.set_source_file_open(True)

    page.select(roots[0] / "anonymous.toml")

    assert pane.file_label.isVisibleTo(pane)
    assert pane.file_label.text() == str(roots[0] / "anonymous.toml")
    assert not pane.source_file_button.isVisibleTo(pane)
    assert not pane.source_file_group.isVisibleTo(pane)


def test_a_read_source_shows_no_path_outside_the_source_file_group(page, roots):
    page.select("me/alpha")
    pane = page.details_pane

    assert not pane.file_label.isVisibleTo(pane)
    assert not any(str(roots[0]) in text for text in pane_texts(pane))


def test_the_source_file_group_starts_closed_and_stays_as_left(page):
    pane = page.details_pane
    page.select("me/alpha")

    assert pane.source_file_button.isVisibleTo(pane)
    assert not pane.identifier_label.isVisibleTo(pane)

    pane.source_file_button.click()
    assert pane.identifier_label.isVisibleTo(pane)

    page.select("me/zeta")
    assert pane.source_file_open()
    assert pane.identifier_label.text() == "me/zeta"
    assert pane.identifier_label.isVisibleTo(pane)

    pane.source_file_button.click()
    page.select("me/alpha")
    assert not pane.identifier_label.isVisibleTo(pane)


def test_an_empty_source_file_heading_hides_the_group(qtbot, roots, monkeypatch):
    monkeypatch.setitem(strings.ESOTERICA, "library.source_file_heading", "")
    write(roots[0], "notes.toml", ANNOTATES + FOOL, identifier="me/notes")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    pane = page.details_pane
    pane.set_source_file_open(True)

    page.select("me/notes")

    assert not pane.source_file_button.isVisibleTo(pane)
    assert not pane.source_file_group.isVisibleTo(pane)


@pytest.mark.parametrize(
    ("relation", "key"),
    [
        ("annotates", "library.relation.annotates"),
        ("transcribes", "library.relation.transcribes"),
        ("x_responds_to", "library.work_heading"),
        (None, "library.work_heading"),
    ],
)
def test_the_work_group_is_headed_by_its_relation(qtbot, roots, relation, key):
    text = ANNOTATES.replace('relation = "annotates"\n', "")
    if relation is not None:
        text = text.replace("[meta]\n", f'[meta]\nrelation = "{relation}"\n', 1)
    write(roots[0], "notes.toml", text + FOOL, identifier="me/notes")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)

    page.select("me/notes")

    assert page.details_pane.work_heading.text() == label_for(key)


RELATED = """related = [
  { rel = "pattern", target = "land.arcana/pattern/rider-waite-smith" },
  { rel = "about", target = "com.example/deck/one", title = "Deck One" },
  { rel = "about", target = "com.example/deck/untitled" },
  { rel = "about", target = "land.arcana/pattern/thoth" },
]
"""


def test_pattern_and_about_come_from_related(qtbot, roots):
    write(roots[0], "r.toml", source("R", extra=RELATED), identifier="me/r")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    pane = page.details_pane

    page.select("me/r")

    assert pane.pattern_label.text() == label_for("pattern.land.arcana/pattern/rider-waite-smith")
    assert pane.about_label.text() == "\n".join(
        ["Deck One", label_for("pattern.land.arcana/pattern/thoth")]
    )


@pytest.mark.parametrize(
    "related",
    [
        'related = "land.arcana/pattern/thoth"\n',
        "related = [1, []]\n",
        'related = [{ rel = "pattern", target = 3 }, { rel = 1, target = "x" }]\n',
        'related = [{ rel = "pattern", target = "com.example/pattern/unknown" }]\n',
    ],
)
def test_a_malformed_or_unknown_related_shows_nothing(qtbot, roots, related):
    write(roots[0], "r.toml", source("R", extra=related), identifier="me/r")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    pane = page.details_pane

    page.select("me/r")

    assert not pane.pattern_label.isVisibleTo(pane)
    assert not pane.about_label.isVisibleTo(pane)


def test_the_pane_lists_the_groups_a_source_writes_under(qtbot, roots):
    groups = '[group.suits.wands.passages]\ntext = "Fire."\n[group.all.passages]\ntext = "All."\n'
    write(roots[0], "g.toml", source("G") + groups, identifier="me/g")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)

    page.select("me/g")

    pane = page.details_pane
    assert pane.groups_chips.tags == ("suits.wands", "all")
    pane.set_source_file_open(True)
    assert pane.groups_chips.isVisibleTo(pane)


def test_a_source_with_no_groups_hides_the_groups_row(qtbot, roots):
    write(roots[0], "notes.toml", ANNOTATES + FOOL, identifier="me/notes")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    pane = page.details_pane

    page.select("me/notes")
    pane.set_source_file_open(True)

    assert pane.groups_chips.tags == ()
    assert not pane.groups_chips.isVisibleTo(pane)


def test_an_empty_form_label_hides_its_row(qtbot, roots, monkeypatch):
    monkeypatch.setitem(strings.ESOTERICA, "library.form.copyright", "")
    write(roots[0], "notes.toml", ANNOTATES + FOOL, identifier="me/notes")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)

    page.select("me/notes")

    assert not page.details_pane.copyright_label.isVisibleTo(page.details_pane)
    assert page.details_pane.license_label.isVisibleTo(page.details_pane)


def test_placeholders_render_as_written(qtbot, page):
    """A tagged label must show its tag, not swallow it as markup"""
    page.select("me/alpha")
    pane = page.details_pane
    name = pane.form.labelForField(pane.pattern_label)

    assert name.textFormat() == Qt.TextFormat.PlainText


def test_the_pane_stacks_its_columns_when_narrow(page, qtbot):
    from PyQt6.QtWidgets import QBoxLayout

    pane = page.details_pane
    # Outside a LibraryTab it has no parent, so showing it opens a window of its own
    qtbot.addWidget(pane)
    page.select("me/zeta")
    pane.show()
    qtbot.waitExposed(pane)

    pane.resize(pane.TWO_COLUMN_MIN_WIDTH + 100, 300)
    qtbot.waitUntil(lambda: pane.columns.direction() == QBoxLayout.Direction.LeftToRight)
    pane.resize(pane.TWO_COLUMN_MIN_WIDTH - 100, 300)
    qtbot.waitUntil(lambda: pane.columns.direction() == QBoxLayout.Direction.TopToBottom)


def every_card_source(name):
    return source(name).replace(FOOL, "") + every_card('text = "A passage."')


def test_a_source_that_covers_every_card_shows_a_full_grid(qtbot, roots):
    write(roots[0], "all.toml", every_card_source("All"), identifier="me/all")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    pane = page.details_pane

    page.select("me/all")

    assert pane.coverage_grid.isVisibleTo(pane)
    assert pane.coverage_grid.states() == (CellState.FILLED,) * 78


TWO_OF_CUPS = "minor_arcana.cups.two"


@pytest.fixture
def grid_page(qtbot, roots):
    one_card = (
        '[meta]\nname = "One"\nlicense = "CC0-1.0"\n'
        f'[card."{TWO_OF_CUPS}".passages]\ntext = "Two."\n'
        '[card."major_arcana.01".x_unshown]\nnote = "Not a passage."\n'
    )
    write(roots[0], "one.toml", one_card, identifier="me/one")
    page = EsotericaPage(EsotericaManager(roots))
    qtbot.addWidget(page)
    page.resize(900, 600)
    page.show()
    qtbot.waitExposed(page)
    page.select("me/one")
    grid = page.details_pane.coverage_grid
    grid.show()
    qtbot.waitUntil(lambda: grid.width() > 0 and grid.height() > 0)
    return page


def cell_centre(grid, card_id):
    from tarot_canvas.models.card_ids import CANONICAL_CARD_IDS
    from tarot_canvas.ui.library.esoterica.coverage_strip import grid_cell_rects

    rects = grid_cell_rects(grid.rect(), grid._label_width())
    return rects[CANONICAL_CARD_IDS.index(card_id)].center().toPoint()


def test_clicking_a_covered_cell_asks_for_its_card(qtbot, grid_page):
    grid = grid_page.details_pane.coverage_grid

    with qtbot.waitSignal(grid_page.card_activated) as caught:
        qtbot.mouseClick(grid, Qt.MouseButton.LeftButton, pos=cell_centre(grid, TWO_OF_CUPS))

    assert caught.args == [TWO_OF_CUPS]


@pytest.mark.parametrize("card_id", ["major_arcana.00", "major_arcana.01"])
def test_an_empty_or_faint_cell_is_not_a_link(qtbot, grid_page, card_id):
    grid = grid_page.details_pane.coverage_grid
    assert grid.cell_at(cell_centre(grid, card_id)) is not None

    with qtbot.assertNotEmitted(grid_page.card_activated):
        qtbot.mouseClick(grid, Qt.MouseButton.LeftButton, pos=cell_centre(grid, card_id))
    assert grid.link_at(cell_centre(grid, card_id)) is None


def test_hovering_a_covered_cell_shows_a_link_cursor(qtbot, grid_page):
    grid = grid_page.details_pane.coverage_grid

    # Sent, not QTest.mouseMove: offscreen, a move with no button held doesn't reach the widget
    move(grid, cell_centre(grid, TWO_OF_CUPS))
    assert grid.cursor().shape() == Qt.CursorShape.PointingHandCursor

    move(grid, cell_centre(grid, "major_arcana.00"))
    assert grid.cursor().shape() == Qt.CursorShape.ArrowCursor


def move(widget, pos):
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication

    local = QPointF(pos)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        local,
        QPointF(widget.mapToGlobal(pos)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def test_a_cell_is_named_by_the_pages_deck(qtbot, roots, minimal_deck):
    page = EsotericaPage(EsotericaManager(roots), deck=minimal_deck)
    qtbot.addWidget(page)

    name = page.details_pane.coverage_grid.card_name("major_arcana.00")

    assert name == minimal_deck.find_card("major_arcana.00").display_name


# -- pinned sources -------------------------------------------------------------------------


def keyworded(name, keywords, extra=""):
    return (
        f'[meta]\nname = "{name}"\n{extra}'
        f'[card."major_arcana.00".passages]\nkeywords = ["{keywords}"]\n'
    )


@pytest.fixture
def four(roots):
    """Four sources whose names sort opposite to their paths, and one skipped file"""
    user, _ = roots
    for path, name in (("a", "Delta"), ("b", "Charlie"), ("c", "Bravo"), ("d", "Alpha")):
        write(user, f"{path}.toml", keyworded(name, name.lower()), identifier=f"me/{name.lower()}")
    write(user, "anonymous.toml", FOOL, identifier=None)
    return EsotericaManager(roots)


def make_page(qtbot, manager):
    page = EsotericaPage(manager)
    qtbot.addWidget(page)
    page.resize(800, 600)
    page.show()
    qtbot.waitExposed(page)
    return page


def pin(*identifiers):
    for identifier in identifiers:
        set_esoterica_pinned(identifier, True)


def sources_shown(page):
    return [name for kind, name in rows(page) if kind == RowKind.SOURCE]


PINNED = strings.SPREADS["section_pinned"]
YOURS = label_for("library.section.yours")
INSTALLED = label_for("library.section.installed")


def test_with_no_pins_sources_are_in_name_order_and_there_is_no_pinned_heading(qtbot, four):
    page = make_page(qtbot, four)

    assert rows(page)[:5] == [
        (RowKind.SECTION, YOURS),
        (RowKind.SOURCE, "Alpha"),
        (RowKind.SOURCE, "Bravo"),
        (RowKind.SOURCE, "Charlie"),
        (RowKind.SOURCE, "Delta"),
    ]
    assert not any(row_of(page, name).data(PinnedRole) for name in sources_shown(page))


def test_a_pinned_source_sits_under_pinned_above_yours_in_pin_order(qtbot, four):
    pin("me/delta", "me/bravo")
    page = make_page(qtbot, four)

    assert rows(page) == [
        (RowKind.SECTION, PINNED),
        (RowKind.SOURCE, "Delta"),
        (RowKind.SOURCE, "Bravo"),
        (RowKind.SECTION, YOURS),
        (RowKind.SOURCE, "Alpha"),
        (RowKind.SOURCE, "Charlie"),
        (RowKind.SECTION, label_for("library.section.not_read")),
        (RowKind.NOT_READ, "anonymous.toml"),
    ]
    assert [row_of(page, name).data(PinnedRole) for name in sources_shown(page)] == [
        True,
        True,
        False,
        False,
    ]


def test_a_disabled_pinned_source_is_under_pinned_and_unchecked(qtbot, four):
    pin("me/delta")
    set_esoterica_disabled(["me/delta"])
    page = make_page(qtbot, four)

    assert rows(page)[:2] == [(RowKind.SECTION, PINNED), (RowKind.SOURCE, "Delta")]
    check = row_of(page, "Delta").data(Qt.ItemDataRole.CheckStateRole)
    assert check == Qt.CheckState.Unchecked


def test_search_keeps_the_sections_and_their_order(qtbot, four):
    pin("me/delta", "me/charlie")
    page = make_page(qtbot, four)

    page.list_model.set_search("l")  # every name but Bravo

    assert rows(page)[:5] == [
        (RowKind.SECTION, PINNED),
        (RowKind.SOURCE, "Delta"),
        (RowKind.SOURCE, "Charlie"),
        (RowKind.SECTION, YOURS),
        (RowKind.SOURCE, "Alpha"),
    ]


# -- yours and installed -----------------------------------------------------------------------


MCELROY = "A Guide to Tarot Card Meanings"
WAITE = "The Pictorial Key to the Tarot"
MCELROY_ID = "land.arcana/esoterica/mcelroy-a-guide-to-tarot-card-meanings-2014"
WAITE_ID = "land.arcana/esoterica/waite-the-pictorial-key-to-the-tarot-1910"


@pytest.fixture
def with_bundle(tmp_path):
    """A user root with one source of the user's own, before the real bundle"""
    user = tmp_path / "user"
    write(user, "mine.toml", source("My Notes"), identifier="me/mine")
    return EsotericaManager([user, BUNDLED_ESOTERICA_PATH])


def headings(page):
    return [name for kind, name in rows(page) if kind == RowKind.SECTION]


def test_your_sources_lead_what_came_with_the_app(qtbot, with_bundle):
    page = make_page(qtbot, with_bundle)

    assert rows(page) == [
        (RowKind.SECTION, YOURS),
        (RowKind.SOURCE, "My Notes"),
        (RowKind.SECTION, INSTALLED),
        (RowKind.SOURCE, MCELROY),
        (RowKind.SOURCE, WAITE),
    ]


def test_pinning_your_only_source_drops_its_heading_and_leaves_installed_alone(qtbot, with_bundle):
    pin("me/mine")
    page = make_page(qtbot, with_bundle)

    assert rows(page) == [
        (RowKind.SECTION, PINNED),
        (RowKind.SOURCE, "My Notes"),
        (RowKind.SECTION, INSTALLED),
        (RowKind.SOURCE, MCELROY),
        (RowKind.SOURCE, WAITE),
    ]


def test_with_nothing_of_your_own_there_is_no_yours_heading(qtbot, tmp_path):
    page = make_page(qtbot, EsotericaManager([tmp_path / "user", BUNDLED_ESOTERICA_PATH]))

    assert headings(page) == [INSTALLED]


def test_a_search_that_hides_all_of_yours_hides_its_heading(qtbot, with_bundle):
    page = make_page(qtbot, with_bundle)

    page.list_model.set_search("guide")

    assert headings(page) == [INSTALLED]


def test_your_copy_of_a_bundled_source_is_yours(qtbot, tmp_path):
    user = tmp_path / "user"
    user.mkdir()
    bundled = next(BUNDLED_ESOTERICA_PATH.glob("mcelroy/mcelroy-*.toml"))
    (user / "copy.toml").write_text(bundled.read_text(encoding="utf-8"), encoding="utf-8")
    page = make_page(qtbot, EsotericaManager([user, BUNDLED_ESOTERICA_PATH]))

    assert rows(page) == [
        (RowKind.SECTION, YOURS),
        (RowKind.SOURCE, MCELROY),
        (RowKind.SECTION, INSTALLED),
        (RowKind.SOURCE, WAITE),
    ]


def test_your_copy_of_bundled_waite_is_yours(qtbot, tmp_path):
    user = tmp_path / "user"
    user.mkdir()
    bundled = next(BUNDLED_ESOTERICA_PATH.glob("waite/waite-*.toml"))
    (user / "copy.toml").write_text(bundled.read_text(encoding="utf-8"), encoding="utf-8")
    page = make_page(qtbot, EsotericaManager([user, BUNDLED_ESOTERICA_PATH]))

    assert rows(page) == [
        (RowKind.SECTION, YOURS),
        (RowKind.SOURCE, WAITE),
        (RowKind.SECTION, INSTALLED),
        (RowKind.SOURCE, MCELROY),
    ]


# -- the licence row ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("identifier", "shown", "written"),
    [
        (WAITE_ID, "Public Domain", "CC0-1.0 AND CC-PDM-1.0"),
        (MCELROY_ID, "Uncopyright", "LicenseRef-McElroy-Uncopyright"),
    ],
)
def test_a_named_licence_shows_its_name_with_the_licence_as_written_in_a_tooltip(
    qtbot, tmp_path, identifier, shown, written
):
    page = make_page(qtbot, EsotericaManager([tmp_path / "user", BUNDLED_ESOTERICA_PATH]))

    page.select(identifier)

    assert page.details_pane.license_label.text() == shown
    assert page.details_pane.license_label.toolTip() == written


def test_an_unknown_licence_has_no_tooltip_after_a_named_one(qtbot, tmp_path):
    user = tmp_path / "user"
    write(user, "odd.toml", source("Odd", license="Ask me first"), identifier="me/odd")
    page = make_page(qtbot, EsotericaManager([user, BUNDLED_ESOTERICA_PATH]))

    page.select(WAITE_ID)
    page.select("me/odd")

    assert page.details_pane.license_label.text() == "Ask me first"
    assert page.details_pane.license_label.toolTip() == ""


# -- the row menu ---------------------------------------------------------------------------


@pytest.fixture
def theme_icons(monkeypatch):
    """The theme icon names the page's menus ask for"""
    asked = []
    real = page_module.QIcon

    class Recording:
        @staticmethod
        def fromTheme(name):
            asked.append(name)
            return real()

    monkeypatch.setattr(page_module, "QIcon", Recording)
    return asked


def menu_items(menu):
    return [(action.text(), action.isEnabled()) for action in menu.actions()]


def trigger(menu, text):
    next(action for action in menu.actions() if action.text() == text).trigger()


def test_an_unpinned_source_offers_pin_and_pinning_keeps_it_selected(qtbot, four, theme_icons):
    pin("me/delta")
    page = make_page(qtbot, four)
    page.select("me/alpha")

    menu = page.row_menu(row_of(page, "Alpha"))
    assert menu_items(menu) == [(strings.SPREADS["pin"], True)]
    assert theme_icons == ["window-pin"]

    trigger(menu, strings.SPREADS["pin"])

    assert esoterica_pins() == ["me/delta", "me/alpha"]
    assert sources_shown(page)[:2] == ["Delta", "Alpha"]
    assert page.list_view.currentIndex().data(IdentifierRole) == "me/alpha"
    assert page.list_view.selectionModel().isSelected(page.list_view.currentIndex())


def test_a_pinned_source_offers_move_up_move_down_and_unpin(qtbot, four, theme_icons):
    pin("me/delta", "me/bravo", "me/alpha")
    page = make_page(qtbot, four)
    up, down, unpin = (
        strings.SPREADS["move_earlier"],
        strings.SPREADS["move_later"],
        strings.SPREADS["unpin"],
    )

    first = page.row_menu(row_of(page, "Delta"))
    middle = page.row_menu(row_of(page, "Bravo"))
    last = page.row_menu(row_of(page, "Alpha"))

    assert menu_items(first) == [(up, False), (down, True), ("", True), (unpin, True)]
    assert menu_items(middle) == [(up, True), (down, True), ("", True), (unpin, True)]
    assert menu_items(last) == [(up, True), (down, False), ("", True), (unpin, True)]
    assert first.actions()[2].isSeparator()
    assert theme_icons[:3] == ["go-up", "go-down", "window-unpin"]

    trigger(middle, unpin)
    assert esoterica_pins() == ["me/delta", "me/alpha"]


def test_a_heading_and_a_skipped_file_have_no_menu(qtbot, four):
    pin("me/delta")
    page = make_page(qtbot, four)

    assert page.row_menu(page.list_model.index(0, 0)) is None
    assert page.row_menu(row_of(page, "anonymous.toml")) is None


def test_while_searching_the_move_items_are_disabled(qtbot, four):
    pin("me/delta", "me/charlie")
    page = make_page(qtbot, four)
    page.list_model.set_search("l")

    menu = page.row_menu(row_of(page, "Delta"))

    assert menu_items(menu)[:2] == [
        (strings.SPREADS["move_earlier"], False),
        (strings.SPREADS["move_later"], False),
    ]


# -- moving pinned sources ------------------------------------------------------------------


@pytest.fixture
def arranged(qtbot, four):
    """Three pinned, Delta then Bravo then Alpha, and Charlie installed"""
    pin("me/delta", "me/bravo", "me/alpha")
    return make_page(qtbot, four)


def alt(qtbot, page, key):
    qtbot.keyClick(page.list_view, key, Qt.KeyboardModifier.AltModifier)


def current(page):
    return page.list_view.currentIndex().data(IdentifierRole)


def test_alt_down_swaps_the_first_pinned_with_the_second_and_keeps_it_selected(qtbot, arranged):
    arranged.select("me/delta")

    alt(qtbot, arranged, Qt.Key.Key_Down)

    assert esoterica_pins() == ["me/bravo", "me/delta", "me/alpha"]
    assert sources_shown(arranged)[:3] == ["Bravo", "Delta", "Alpha"]
    assert current(arranged) == "me/delta"
    assert arranged.list_view.selectionModel().isSelected(arranged.list_view.currentIndex())

    alt(qtbot, arranged, Qt.Key.Key_Up)
    assert esoterica_pins() == ["me/delta", "me/bravo", "me/alpha"]
    assert current(arranged) == "me/delta"


def test_alt_arrows_stop_at_the_ends_of_pinned(qtbot, arranged):
    arranged.select("me/alpha")
    alt(qtbot, arranged, Qt.Key.Key_Down)
    arranged.select("me/delta")
    alt(qtbot, arranged, Qt.Key.Key_Up)

    assert esoterica_pins() == ["me/delta", "me/bravo", "me/alpha"]
    assert rows(arranged)[0] == (RowKind.SECTION, PINNED)
    assert sources_shown(arranged) == ["Delta", "Bravo", "Alpha", "Charlie"]


def test_alt_arrows_move_no_installed_row(qtbot, arranged):
    arranged.select("me/charlie")

    alt(qtbot, arranged, Qt.Key.Key_Up)
    alt(qtbot, arranged, Qt.Key.Key_Down)

    assert sources_shown(arranged) == ["Delta", "Bravo", "Alpha", "Charlie"]
    assert esoterica_pins() == ["me/delta", "me/bravo", "me/alpha"]


def test_a_move_across_the_pinned_border_is_refused_and_writes_nothing(qtbot, arranged):
    model = arranged.list_model
    pinned, charlie = model.pinned_rows(), row_of(arranged, "Charlie").row()
    before = rows(arranged)

    assert not model.moveRow(QModelIndex(), charlie, QModelIndex(), pinned.start)
    assert not model.moveRow(QModelIndex(), pinned.start, QModelIndex(), charlie + 1)
    assert not model.moveRow(QModelIndex(), pinned.start, QModelIndex(), 0)

    assert rows(arranged) == before
    assert esoterica_pins() == ["me/delta", "me/bravo", "me/alpha"]


def test_only_pinned_rows_can_be_picked_up(qtbot, arranged):
    def draggable(name):
        return bool(row_of(arranged, name).flags() & Qt.ItemFlag.ItemIsDragEnabled)

    assert [draggable(name) for name in ("Delta", "Bravo", "Alpha", "Charlie")] == [
        True,
        True,
        True,
        False,
    ]
    assert not arranged.list_model.index(0, 0).flags() & Qt.ItemFlag.ItemIsDragEnabled
    assert not row_of(arranged, "anonymous.toml").flags() & Qt.ItemFlag.ItemIsDragEnabled


def lower_half(view, index):
    rect = view.visualRect(index)
    return QPoint(rect.center().x(), rect.bottom() - 1)


def test_a_drop_within_pinned_moves_the_row_and_is_not_reported_as_a_move(qtbot, arranged):
    view = arranged.list_view
    arranged.select("me/delta")
    count = arranged.list_model.rowCount()

    event = QDropEvent(
        QPointF(lower_half(view, row_of(arranged, "Alpha"))),
        Qt.DropAction.MoveAction,
        QMimeData(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.dropEvent(event)

    assert esoterica_pins() == ["me/bravo", "me/alpha", "me/delta"]
    assert sources_shown(arranged)[:3] == ["Bravo", "Alpha", "Delta"]
    assert event.isAccepted()
    assert event.dropAction() != Qt.DropAction.MoveAction
    assert arranged.list_model.rowCount() == count


def test_a_drop_below_pinned_is_refused(qtbot, arranged):
    view = arranged.list_view
    arranged.select("me/delta")

    event = QDropEvent(
        QPointF(lower_half(view, row_of(arranged, "Charlie"))),
        Qt.DropAction.MoveAction,
        QMimeData(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.dropEvent(event)

    assert esoterica_pins() == ["me/delta", "me/bravo", "me/alpha"]


def test_while_searching_no_pinned_row_moves(qtbot, arranged):
    arranged.list_model.set_search("a")
    arranged.select("me/delta")

    assert not row_of(arranged, "Delta").flags() & Qt.ItemFlag.ItemIsDragEnabled
    alt(qtbot, arranged, Qt.Key.Key_Down)

    assert esoterica_pins() == ["me/delta", "me/bravo", "me/alpha"]


def test_the_menus_move_items_do_what_alt_arrows_do(qtbot, arranged):
    arranged.select("me/delta")

    trigger(arranged.row_menu(row_of(arranged, "Delta")), strings.SPREADS["move_later"])
    assert esoterica_pins() == ["me/bravo", "me/delta", "me/alpha"]
    assert current(arranged) == "me/delta"

    trigger(arranged.row_menu(row_of(arranged, "Delta")), strings.SPREADS["move_earlier"])
    assert esoterica_pins() == ["me/delta", "me/bravo", "me/alpha"]


def test_unread_pins_keep_their_place_after_the_read_ones_when_a_move_is_written(qtbot, four):
    set_esoterica_pin_order(["x/gone", "me/delta", "x/elsewhere", "me/bravo"])
    page = make_page(qtbot, four)
    page.select("me/delta")

    alt(qtbot, page, Qt.Key.Key_Down)

    assert esoterica_pins() == ["me/bravo", "me/delta", "x/gone", "x/elsewhere"]


def test_after_a_move_the_card_and_its_headline_follow_the_new_order(qtbot, arranged, four):
    def read():
        return four.read_card("major_arcana.00")

    assert headline_of(read())[0].name == "Delta"

    arranged.select("me/delta")
    alt(qtbot, arranged, Qt.Key.Key_Down)

    assert [reading.name for reading in read()] == ["Bravo", "Delta", "Alpha", "Charlie"]
    assert headline_of(read())[0].name == "Bravo"


def test_the_library_lists_sources_in_the_order_a_card_reads_them(qtbot, roots):
    """Pinned in a moved order, unpinned, disabled and about-a-deck sources, all on one card"""
    user, bundled = roots
    about = 'related = [{ rel = "about", target = "x/deck/mine" }]\n'
    for root, path, name, extra in (
        (user, "a.toml", "Echo", ""),
        (user, "b.toml", "Delta", about),
        (user, "books/c.toml", "Charlie", ""),
        (bundled, "d.toml", "Bravo", about),
        (bundled, "e.toml", "Alpha", ""),
        (bundled, "f.toml", "Foxtrot", ""),
    ):
        write(root, path, keyworded(name, name, extra), identifier=f"me/{name.lower()}")
    manager = EsotericaManager(roots)
    pin("me/echo", "me/alpha", "me/delta")
    set_esoterica_disabled(["me/charlie", "me/alpha"])
    page = make_page(qtbot, manager)
    page.select("me/delta")
    trigger(page.row_menu(row_of(page, "Delta")), strings.SPREADS["move_earlier"])

    listed = [
        index.data()
        for index in map(
            lambda row: page.list_model.index(row, 0), range(page.list_model.rowCount())
        )
        if index.data(KindRole) == RowKind.SOURCE
        and index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
    ]

    assert listed == ["Echo", "Delta", "Bravo", "Foxtrot"]
    assert [reading.name for reading in manager.read_card("major_arcana.00")] == listed


def test_only_a_pinned_row_has_a_grip_and_every_row_keeps_its_column(qtbot, arranged):
    def layout(name):
        index = row_of(arranged, name)
        return arranged.row_delegate._layout(option_for(arranged, index), index)

    pinned, installed, skipped = layout("Delta"), layout("Charlie"), layout("anonymous.toml")

    assert not pinned.grip.isNull()
    assert installed.grip.isNull() and skipped.grip.isNull()
    assert pinned.grip.right() < pinned.icon.left()
    assert pinned.icon.left() == installed.icon.left() == skipped.icon.left()


def test_without_a_pinned_row_shown_no_row_makes_room_for_a_grip(qtbot, four):
    page = make_page(qtbot, four)

    for name in ("Alpha", "Delta", "anonymous.toml"):
        index = row_of(page, name)
        option = option_for(page, index)
        layout = page.row_delegate._layout(option, index)
        assert layout.grip.isNull()
        assert layout.icon.left() == option.rect.left() + units.LARGE_SPACING


def test_a_search_that_hides_every_pinned_row_drops_the_grip_column(qtbot, arranged):
    arranged.list_model.set_search("charlie")
    index = row_of(arranged, "Charlie")
    option = option_for(arranged, index)

    layout = arranged.row_delegate._layout(option, index)

    assert layout.icon.left() == option.rect.left() + units.LARGE_SPACING
