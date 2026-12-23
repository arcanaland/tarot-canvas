from types import SimpleNamespace

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette, QStandardItem, QStandardItemModel
from PyQt6.QtWidgets import QStyle, QStyleOptionViewItem

from tarot_canvas.models.deck_types import Card, CardImage, CardKind
from tarot_canvas.ui import units
from tarot_canvas.ui.library.notes.model import NotesListModel
from tarot_canvas.ui.library.roles import BadgeRole, SubtitleBadgeRole
from tarot_canvas.ui.library.row_delegate import NoteRowDelegate, paint_trailing
from tests.gui.test_library_delegate import write_card
from tests.unit.test_notes_model import note

FOOL = "major_arcana.00"
ROW_WIDTH = 480


def test_the_art_is_drawn_in_the_well(qapp, tmp_path):
    art = write_card(tmp_path, 600, 1050, "red")
    deck = SimpleNamespace(
        find_card=lambda card_id: Card(
            canonical_id=card_id,
            kind=CardKind.MAJOR,
            display_name=card_id,
            images=(CardImage(art, "raster"),),
        )
    )
    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "Written", body="a leap\n")]}, deck)
    delegate = NoteRowDelegate()

    option = QStyleOptionViewItem()
    option.font = qapp.font()
    option.palette = qapp.palette()
    option.state = QStyle.StateFlag.State_Enabled
    option.rect = QRect(0, 0, ROW_WIDTH, delegate.sizeHint(option, None).height())

    image = QImage(option.rect.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    delegate.paint(painter, option, model.index(0, 0))
    painter.end()

    assert image.pixelColor(delegate._layout(option).well.center()) == QColor("red")


def make_option(qapp, delegate, width=ROW_WIDTH):
    option = QStyleOptionViewItem()
    option.font = qapp.font()
    option.palette = qapp.palette()
    option.state = QStyle.StateFlag.State_Enabled
    option.rect = QRect(0, 0, width, delegate.sizeHint(option, None).height())
    return option


def test_the_library_row_has_a_well_and_no_menu_button(qapp):
    delegate = NoteRowDelegate()
    layout = delegate._layout(make_option(qapp, delegate))

    assert layout.well.width() > 0
    assert layout.title.left() > layout.well.right()
    assert layout.menu.isNull()
    assert layout.title.right() == ROW_WIDTH - 1 - units.LARGE_SPACING


def test_without_a_thumbnail_the_title_starts_at_the_margin(qapp):
    delegate = NoteRowDelegate(thumbnail=False)
    layout = delegate._layout(make_option(qapp, delegate))

    assert layout.title.left() == units.LARGE_SPACING
    assert layout.well.width() == 0


def test_the_menu_button_sits_centred_at_the_right_and_the_text_stops_short(qapp):
    delegate = NoteRowDelegate(thumbnail=False, menu_button=True)
    option = make_option(qapp, delegate)
    layout = delegate._layout(option)

    assert layout.menu.right() == ROW_WIDTH - 1 - units.LARGE_SPACING
    assert abs(layout.menu.center().y() - option.rect.center().y()) <= 1
    for rect in (layout.title, layout.subtitle, layout.preview):
        assert rect.right() < layout.menu.left()


def mouse(kind, pos, button=Qt.MouseButton.LeftButton):
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QMouseEvent

    return QMouseEvent(
        kind, QPointF(pos), QPointF(pos), button, button, Qt.KeyboardModifier.NoModifier
    )


def test_a_release_elsewhere_on_the_row_is_left_to_the_view(qapp, tmp_path):
    from PyQt6.QtCore import QEvent

    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "Written")]}, None)
    delegate = NoteRowDelegate(thumbnail=False, menu_button=True)
    option = make_option(qapp, delegate)
    asked = []
    delegate.menuRequested.connect(lambda *args: asked.append(args))

    consumed = delegate.editorEvent(
        mouse(QEvent.Type.MouseButtonRelease, delegate._layout(option).title.center()),
        model,
        option,
        model.index(0, 0),
    )

    assert not consumed
    assert asked == []


def test_the_rename_editor_covers_the_title(qtbot, qapp, tmp_path):
    from PyQt6.QtWidgets import QWidget

    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "Written")]}, None, editable=True)
    delegate = NoteRowDelegate(thumbnail=False, menu_button=True)
    parent = QWidget()
    qtbot.addWidget(parent)
    option = make_option(qapp, delegate)
    index = model.index(0, 0)

    editor = delegate.createEditor(parent, option, index)
    delegate.setEditorData(editor, index)
    delegate.updateEditorGeometry(editor, option, index)

    title = delegate._layout(option).title
    assert editor.text() == "Written"
    assert editor.geometry().left() == title.left()
    assert editor.geometry().width() == title.width()
    assert editor.geometry().contains(title.center())


def test_a_row_without_a_subtitle_moves_the_preview_up_and_is_a_line_shorter(qapp):
    with_line = NoteRowDelegate(thumbnail=False)
    without = NoteRowDelegate(thumbnail=False, subtitle=False)
    option = make_option(qapp, with_line)
    layout = with_line._layout(option)
    bare = without._layout(option)

    assert bare.subtitle.isNull()
    assert bare.preview.top() == layout.subtitle.top()
    assert with_line._text_height(option) - without._text_height(option) == (
        layout.subtitle.height()
    )


def test_a_row_without_a_subtitle_or_preview_is_its_title(qapp):
    delegate = NoteRowDelegate(thumbnail=False, subtitle=False, preview=False)
    option = make_option(qapp, delegate)
    layout = delegate._layout(option)

    assert layout.subtitle.isNull()
    assert layout.preview.isNull()
    assert delegate._text_height(option) == layout.title.height()


def test_a_badge_narrows_every_text_line_by_its_width_and_a_gap(qapp):
    delegate = NoteRowDelegate(thumbnail=False)
    layout = delegate._layout(make_option(qapp, delegate))
    narrowed = layout.narrowed(40)

    for before, after in (
        (layout.title, narrowed.title),
        (layout.subtitle, narrowed.subtitle),
        (layout.preview, narrowed.preview),
    ):
        assert after.left() == before.left()
        assert after.width() == before.width() - 40 - units.LARGE_SPACING


def test_a_badge_leaves_an_absent_subtitle_absent(qapp):
    delegate = NoteRowDelegate(thumbnail=False, subtitle=False)
    narrowed = delegate._layout(make_option(qapp, delegate)).narrowed(40)

    assert narrowed.subtitle.isNull()
    assert not narrowed.preview.isNull()


def test_the_badge_is_drawn_on_the_title_line(qapp):
    line = QRect(0, 10, 200, 20)
    image = QImage(240, 60, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    width = paint_trailing(painter, line, "MMMM", qapp.font(), QColor("black"))
    painter.end()

    inked = [
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha()
    ]
    assert width > 0
    assert inked
    assert min(x for x, _ in inked) >= line.right() + 1 - width
    assert max(x for x, _ in inked) <= line.right()
    assert all(line.top() <= y <= line.bottom() for _, y in inked)


def test_a_subtitle_badge_narrows_the_subtitle_alone(qapp):
    delegate = NoteRowDelegate(thumbnail=False)
    layout = delegate._layout(make_option(qapp, delegate))
    narrowed = layout.subtitle_narrowed(40)

    assert narrowed.title == layout.title
    assert narrowed.preview == layout.preview
    assert narrowed.subtitle.left() == layout.subtitle.left()
    assert narrowed.subtitle.width() == layout.subtitle.width() - 40 - units.LARGE_SPACING


def test_both_badges_trail_their_own_line_in_their_own_colour(qapp):
    model = QStandardItemModel()
    item = QStandardItem()
    item.setData("MMMM", BadgeRole)
    item.setData("WWWW", SubtitleBadgeRole)
    model.appendRow(item)
    delegate = NoteRowDelegate(thumbnail=False, preview=False)
    option = make_option(qapp, delegate)
    palette = QPalette(option.palette)
    palette.setColor(QPalette.ColorRole.Text, QColor("red"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("blue"))
    option.palette = palette

    image = QImage(option.rect.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    delegate.paint(painter, option, model.index(0, 0))
    painter.end()

    layout = delegate._layout(option)
    inked = [
        (x, y, image.pixelColor(x, y))
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha() > 128
    ]
    muted = [(x, y) for x, y, colour in inked if colour.blue() > colour.red()]
    title_coloured = [(x, y) for x, y, colour in inked if colour.red() > colour.blue()]
    assert muted
    assert title_coloured
    assert all(layout.title.contains(x, y) for x, y in muted)
    assert all(layout.subtitle.contains(x, y) for x, y in title_coloured)
    middle = layout.title.center().x()
    assert min(x for x, _ in muted + title_coloured) > middle
