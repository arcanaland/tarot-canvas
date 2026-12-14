from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QFontMetricsF, QIcon, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFormLayout,
    QLabel,
    QProxyStyle,
    QStyle,
    QStyleFactory,
    QToolButton,
)

from tarot_canvas.models.deck_types import Card, CardKind, DeckMetadata, DeckRelation
from tarot_canvas.models.esoterica import Entry, EsotericaManager, GroupReading, SourceReading
from tarot_canvas.models.esoterica_events import esoterica_events
from tarot_canvas.models.esoterica_registry import (
    CORRESPONDENCES,
    PASSAGES,
    SYMBOLS,
    Role,
    role_of,
)
from tarot_canvas.models.library_curation import set_esoterica_disabled
from tarot_canvas.settings import set_esoterica_expanded
from tarot_canvas.ui import strings, typography
from tarot_canvas.ui.card_view import esoterica_tab
from tarot_canvas.ui.card_view.esoterica_tab import (
    PASSAGES_PAGE,
    PLACEHOLDER_PAGE,
    EsotericaTab,
    PassageWidget,
)
from tarot_canvas.ui.palette import muted_text
from tarot_canvas.ui.passage_metrics import (
    CREDIT_TO_LEAD,
    HEADER_TO_ROWS,
    PADDING,
    TITLE_TO_AUTHOR,
    body_html,
    column_width,
)
from tarot_canvas.ui.widgets import contextual_help

CARD = Card(
    canonical_id="major_arcana.17", kind=CardKind.MAJOR, display_name="The Star", position=17
)


# Formats rather than labels; they keep their shipped values
FORMATS = ("joiner", "count", "reversed_label")


def listed(items):
    return strings.label_for("joiner").join(items)


@pytest.fixture(autouse=True)
def blank_labels(monkeypatch):
    """Every test starts with every label empty and fills the ones it needs, so none depends
    on what the edition ships"""
    for key in strings.ESOTERICA:
        if key not in FORMATS:
            monkeypatch.setitem(strings.ESOTERICA, key, "")


@pytest.fixture
def stub_manager(monkeypatch):
    """Nothing in this file may touch the user's esoterica directory."""

    def _apply(readings, has_sources=True, families=frozenset()):
        # A dict gives each card id its own readings
        by_card = readings if isinstance(readings, dict) else None
        manager = SimpleNamespace(
            read_card=lambda card_id, deck=None: by_card.get(card_id, []) if by_card else readings,
            has_enabled_sources=lambda: has_sources,
            families_present=lambda: frozenset(families),
        )
        monkeypatch.setattr(esoterica_tab, "get_esoterica_manager", lambda: manager)

    return _apply


def essay(name, author, text):
    """A source that has only prose for the card, as most hand-written notes do"""
    return SourceReading(name, author, (Entry(PASSAGES, "text", Role.PRINCIPAL, text),), ())


def labels(widget):
    """Every label's text, and every fold header's, in creation order"""
    return [child.text() for child in widget.findChildren((QLabel, QToolButton)) if child.text()]


def text_colour(label):
    return label.palette().color(label.foregroundRole())


def make_widget(qtbot, reading, card=None):
    widget = PassageWidget(reading, card)
    qtbot.addWidget(widget)
    return widget


def make_tab(qtbot):
    tab = EsotericaTab(CARD)
    qtbot.addWidget(tab)
    return tab


def test_markup_in_a_passage_is_shown_rather_than_rendered(qtbot):
    widget = make_widget(qtbot, essay("Notes", None, '<img src="http://evil/x.png">'))

    assert "&lt;img" in labels(widget)[-1]


def test_paragraph_breaks_still_become_markup(qtbot):
    widget = make_widget(qtbot, essay("Notes", None, "First.\n\nSecond.\nSame paragraph."))

    body = labels(widget)[-1]
    assert body.count("<p ") == 2
    assert ">First.</p>" in body
    assert ">Second.<br>Same paragraph.</p>" in body


def test_a_source_with_no_author_is_credited_by_name_alone(qtbot):
    widget = make_widget(qtbot, essay("my-notes", None, "Body."))

    assert labels(widget)[:-1] == ["my-notes"]


def test_a_declared_author_leads_the_source_line_as_owner_and_work(qtbot):
    widget = make_widget(qtbot, linked("Example", "Jane Done"))
    show(qtbot, widget, 400, 300)

    author, source = widget.credit.author, widget.source
    assert author.text() == "Jane Done /"
    assert author.accessibleName() == "Jane Done"
    assert author.foregroundRole() == QPalette.ColorRole.PlaceholderText
    small = typography.font(typography.Role.SMALL, reading=True)
    assert author.font().pointSizeF() == small.pointSizeF()
    assert not author.font().italic()
    assert widget.credit.title_beside()
    assert author.geometry().right() < source.geometry().left()
    # Level on the line, to the pixel the two labels' heights round to
    assert abs(author.geometry().center().y() - source.geometry().center().y()) <= 1


def test_only_the_work_in_the_source_line_opens_the_source(qtbot):
    widget = make_widget(qtbot, linked("Example", "Jane Done"))
    show(qtbot, widget, 400, 300)

    assert widget.credit.author.cursor().shape() != Qt.CursorShape.PointingHandCursor
    with qtbot.assertNotEmitted(widget.source_activated):
        qtbot.mouseClick(widget.credit.author, Qt.MouseButton.LeftButton)
    with qtbot.waitSignal(widget.source_activated):
        qtbot.mouseClick(widget.source, Qt.MouseButton.LeftButton)


def test_on_a_narrow_frame_the_work_takes_its_own_line_under_the_author(qtbot):
    widget = make_widget(qtbot, essay("A rather long name for a source", "Jane Done", "Body."))
    show(qtbot, widget, 400, 300)
    author = widget.credit.author
    narrow = author.fontMetrics().horizontalAdvance(author.text()) + 2 * PADDING + 60

    widget.resize(narrow, 300)
    qtbot.waitUntil(lambda: not widget.credit.title_beside())
    # At its own height, so no spare height parts the lines
    widget.resize(narrow, widget.heightForWidth(narrow))
    QApplication.processEvents()

    source = widget.source
    assert source.y() - author.geometry().bottom() - 1 == TITLE_TO_AUTHOR
    assert source.x() == author.x()

    widget.resize(800, 300)
    qtbot.waitUntil(widget.credit.title_beside)


def test_a_source_with_no_author_has_no_author_line(qtbot):
    widget = make_widget(qtbot, essay("my-notes", None, "Body."))

    assert widget.credit.author is None


def test_the_source_line_is_quiet_and_follows_the_palette(qtbot, theme_palette):
    widget = make_widget(qtbot, essay("Example", "Jane Done", "Body."))

    widget.setPalette(theme_palette)

    assert not widget.source.font().bold()
    assert widget.source.font().pointSizeF() < QLabel().font().pointSizeF()
    # The work in the text colour, against its muted author
    assert text_colour(widget.source) != muted_text(theme_palette)
    assert widget.styleSheet() == ""


def test_two_sources_render_as_two_widgets_rather_than_merging(qtbot, stub_manager):
    stub_manager([essay("A", None, "One."), essay("B", None, "Two.")])

    tab = make_tab(qtbot)

    assert [w.source.text() for w in tab.passage_widgets] == ["A", "B"]


def test_a_card_with_nothing_written_about_it_says_so(qtbot, stub_manager):
    """Sources are loaded, just none for this card"""
    stub_manager([])

    tab = make_tab(qtbot)

    assert tab.stack.currentIndex() == PASSAGES_PAGE
    assert tab.passage_widgets == []
    assert not tab.no_content.isHidden()
    assert tab.no_content.heading.text() == strings.CARD_VIEW["esoterica_no_content"]


def test_with_no_sources_at_all_the_placeholder_shows(qtbot, stub_manager):
    stub_manager([], has_sources=False)

    tab = make_tab(qtbot)

    assert tab.stack.currentIndex() == PLACEHOLDER_PAGE
    assert tab.passage_widgets == []
    assert not tab.header_label.isVisibleTo(tab)


def test_the_faq_token_becomes_a_link_to_the_esoterica_section(qtbot, stub_manager, monkeypatch):
    stub_manager([], has_sources=False)
    monkeypatch.setitem(strings.CARD_VIEW, "esoterica_explanation", '<a href="{faq}">x</a>')

    tab = make_tab(qtbot)

    url = esoterica_tab.esoterica_faq_url()
    assert url.endswith("/tarot-canvas/faqs/#" + esoterica_tab.ESOTERICA_FAQ_ANCHOR)
    assert f'href="{url}"' in tab.placeholder.explanation.text()


def test_the_header_names_the_tab_as_the_empty_page_does(qtbot, stub_manager):
    stub_manager([essay("A", None, "One.")])

    tab = make_tab(qtbot)

    assert tab.header_label.text() == strings.CARD_VIEW["esoterica_heading"]


@pytest.fixture
def opaque_header_icon(monkeypatch, tmp_path):
    """The header's icon file is an opaque square"""
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.GlobalColor.black)
    path = tmp_path / "opaque.png"
    pixmap.save(str(path))
    monkeypatch.setattr(esoterica_tab, "HEADER_ICON", path)


def test_the_header_icon_takes_the_header_text_colour(
    qtbot, stub_manager, opaque_header_icon, theme_palette
):
    stub_manager([essay("A", None, "One.")])
    tab = make_tab(qtbot)

    tab.setPalette(theme_palette)

    image = tab.header_icon.grab().toImage()
    text = theme_palette.color(QPalette.ColorRole.WindowText).rgb()
    assert tab.header_icon.width() == esoterica_tab.HEADER_ICON_SIZE
    assert image.pixelColor(image.rect().center()).rgb() == text


def test_with_no_header_icon_the_header_is_text_alone(qtbot, stub_manager, monkeypatch):
    monkeypatch.setattr(esoterica_tab, "HEADER_ICON", None)
    stub_manager([essay("A", None, "One.")])

    tab = make_tab(qtbot)

    assert tab.header_icon is None


def test_nothing_for_this_card_shows_the_tabs_icon(qtbot, stub_manager):
    stub_manager([])

    tab = make_tab(qtbot)

    assert tab.no_content.icon_slot is not None


LONG_TEXT = "word " * 400


def show(qtbot, widget, width, height=800):
    widget.resize(width, height)
    widget.show()
    qtbot.waitExposed(widget)


def test_source_and_lead_group_apart_from_the_body(qtbot):
    reading = essay("Example", "Jane Done", "Body.")
    reading = SourceReading(
        reading.name, reading.author, (entry("x_subtitle", "Lead"), *reading.entries), ()
    )
    widget = make_widget(qtbot, reading)
    show(qtbot, widget, 400, 300)

    credit, lead, body = widget.credit, widget.lead, widget.body
    assert credit.x() == widget.frameWidth() + PADDING
    assert lead.y() - credit.geometry().bottom() - 1 == CREDIT_TO_LEAD
    assert body.y() - lead.geometry().bottom() - 1 == HEADER_TO_ROWS


def test_body_lines_are_spaced_wider_than_the_font_sets_them(qtbot):
    widget = make_widget(qtbot, essay("Example", None, LONG_TEXT))
    plain = QLabel(LONG_TEXT)
    plain.setWordWrap(True)
    qtbot.addWidget(plain)

    assert widget.body.heightForWidth(300) > 1.2 * plain.heightForWidth(300)


def test_a_wide_view_centres_a_capped_reading_column(qtbot, stub_manager):
    stub_manager([essay("A", "B", LONG_TEXT)])
    tab = make_tab(qtbot)
    show(qtbot, tab, 1600)

    column, viewport = tab.content_widget, tab.content_widget.parentWidget()
    assert column.width() == column_width(column.font()) < viewport.width()
    assert abs(column.x() - (viewport.width() - column.width()) / 2) <= 1


def test_a_narrow_view_gives_the_column_all_its_width(qtbot, stub_manager, help_icon):
    stub_manager([essay("A", "B", LONG_TEXT)])
    tab = make_tab(qtbot)
    show(qtbot, tab, 400)

    column, viewport = tab.content_widget, tab.content_widget.parentWidget()
    assert column.width() == viewport.width()


def test_the_header_lines_up_with_the_passages(qtbot, stub_manager):
    stub_manager([essay("A", "B", LONG_TEXT)])
    tab = make_tab(qtbot)
    show(qtbot, tab, 1600)

    first_in_header = tab.header_icon or tab.header_label
    assert first_in_header.x() == tab.passage_widgets[0].x()


# A source with more than prose: rows, families and groups


QUEEN = Card(
    canonical_id="minor_arcana.cups.queen",
    kind=CardKind.MINOR,
    display_name="Queen of Cups",
    display_suit="Chalices",
)


def entry(key, value, slot=PASSAGES):
    return Entry(slot, key, role_of(slot, key), value)


def correspondence(key, value):
    return entry(key, value, CORRESPONDENCES)


def symbol(name, text, label=None):
    return Entry(SYMBOLS, name, Role.SYMBOLS, text, label)


def many_rows(name="The Queen's Book", entries=(), groups=()):
    """Shaped like a book that writes many short sections per card, in registry order"""
    return SourceReading(
        name,
        "A. Writer",
        (
            *entries,
            entry("keywords", ("intuition", "care")),
            entry("light", "Light prose."),
            entry("shadow", "Shadow prose."),
            entry("personality", "Personality prose."),
            entry("questions", ("Who <listens>?", "Why?")),
            entry("affirmation", "I listen."),
            entry("advice.relationships", "Relationship advice."),
            entry("advice.work", "Work advice."),
            symbol("the_cup", "The cup prose.", "The Cup"),
            symbol("the_sea", "The sea prose."),
            entry("advice.timing", "Timing prose."),
            correspondence("element", "water"),
            correspondence("astrology", "saturn in libra"),
            correspondence("hebrew_letter_value", 20),
            correspondence("x_hebrew_letter_alt", "kaph"),
            entry("x_unknown_thing", "Unknown prose."),
        ),
        groups,
    )


@pytest.fixture
def label(monkeypatch):
    """Fill one label for the test, as the edition one day will"""

    def _apply(key, text):
        monkeypatch.setitem(strings.ESOTERICA, key, text)

    return _apply


@pytest.fixture
def every_label(label):
    for key in strings.ESOTERICA:
        if key not in FORMATS:
            label(key, f"[{key}]")


def all_text(widget):
    return "\n".join(labels(widget))


def test_a_prose_only_source_looks_as_it_always_has(qtbot):
    widget = make_widget(qtbot, essay("Example", "Jane Done", "Body."))

    assert labels(widget) == ["Jane Done /", "Example", body_html("Body.")]
    assert widget.body.text() == body_html("Body.")
    assert widget.lead is None


def test_with_every_label_empty_only_the_keywords_show_and_they_lead(qtbot, stub_manager):
    stub_manager([many_rows()])

    tab = make_tab(qtbot)

    (frame,) = tab.passage_widgets
    keywords = listed(["intuition", "care"])
    assert labels(frame) == ["A. Writer /", "The Queen's Book", keywords]
    assert frame.lead.text() == keywords
    assert frame.lead.font() == typography.font(typography.Role.HEADING_2, primary=True)
    assert frame.headings == []


def test_a_frame_with_every_row_hidden_is_still_drawn(qtbot, stub_manager):
    stub_manager([SourceReading("Terse", None, (entry("light", "Light prose."),), ())])

    tab = make_tab(qtbot)

    (frame,) = tab.passage_widgets
    assert labels(frame) == ["Terse"]
    assert tab.no_content.isHidden()


def test_a_filled_label_shows_its_row_under_it(qtbot, label):
    label("light", "On the light side")

    widget = make_widget(qtbot, many_rows())

    texts = labels(widget)
    heading = texts.index("On the light side")
    assert "Light prose." in texts[heading + 1]
    assert "Shadow prose." not in all_text(widget)


def test_the_epithet_leads_and_the_keywords_follow_as_body_text(qtbot, theme_palette):
    reading = many_rows(entries=(entry("x_subtitle", "The Dreamer"),))
    widget = make_widget(qtbot, reading)
    widget.setPalette(theme_palette)

    keywords = listed(["intuition", "care"])
    assert labels(widget)[:4] == ["A. Writer /", "The Queen's Book", "The Dreamer", keywords]
    assert widget.lead.text() == "The Dreamer"
    assert widget.lead.font() == typography.font(typography.Role.HEADING_2, primary=True)
    assert text_colour(widget.lead) != muted_text(theme_palette)
    (row,) = (label for label in widget.findChildren(QLabel) if label.text() == keywords)
    assert row.font() == widget.font()


def test_the_lead_is_the_frames_only_heading(qtbot):
    reading = many_rows(entries=(entry("x_subtitle", "The Dreamer"),))
    widget = make_widget(qtbot, reading)
    heading = typography.font(typography.Role.HEADING_2, primary=True)

    assert [label.text() for label in widget.findChildren(QLabel) if label.font() == heading] == [
        "The Dreamer"
    ]


def test_a_label_is_muted_and_follows_the_palette(qtbot, label, theme_palette):
    label("light", "On the light side")
    widget = make_widget(qtbot, many_rows())
    (heading,) = widget.headings
    plain_size = QLabel().font().pointSizeF()

    widget.setPalette(theme_palette)

    assert heading.font() == typography.font(typography.Role.SMALL, primary=True)
    assert heading.font().pointSizeF() < plain_size
    assert text_colour(heading) == muted_text(theme_palette)


def form_rows(widget):
    (form,) = widget.findChildren(QFormLayout)
    role = QFormLayout.ItemRole
    return [
        (
            form.itemAt(row, role.LabelRole).widget().text(),
            form.itemAt(row, role.FieldRole).widget().text(),
        )
        for row in range(form.rowCount())
    ]


def test_correspondences_are_verbatim_and_in_registry_order(qtbot, every_label):
    widget = make_widget(qtbot, many_rows())

    assert form_rows(widget) == [
        ("[element]", "water"),
        ("[astrology]", "saturn in libra"),
        ("[hebrew_letter_value]", "20"),
        ("[x_hebrew_letter_alt]", "kaph"),
    ]


def test_a_correspondence_without_a_label_is_not_drawn(qtbot, label):
    label("family.correspondences", "Correspondences")
    label("astrology", "Astrology")

    widget = make_widget(qtbot, many_rows())

    assert form_rows(widget) == [("Astrology", "saturn in libra")]


class FieldsStayAtSizeHint(QProxyStyle):
    """Lays out forms as Breeze and macOS do"""

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_FormLayoutFieldGrowthPolicy:
            return QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint.value
        return super().styleHint(hint, option, widget, returnData)


@pytest.fixture
def size_hint_forms(qapp):
    original = qapp.style().name()
    qapp.setStyle(FieldsStayAtSizeHint(QStyleFactory.create(original)))
    yield
    qapp.setStyle(QStyleFactory.create(original))


def test_a_wrapping_correspondence_is_never_cut_to_one_line(qtbot, label, size_hint_forms):
    label("family.correspondences", "Correspondences")
    label("numerology", "Numerology")
    reading = SourceReading(
        "A", None, (correspondence("numerology", "9 (fullness, readiness, ripeness)"),), ()
    )
    widget = make_widget(qtbot, reading)
    widget.folds["correspondences"][0].header.click()
    show(qtbot, widget, 700, 300)

    (form,) = widget.findChildren(QFormLayout)
    value = form.itemAt(0, QFormLayout.ItemRole.FieldRole).widget()
    assert value.height() >= value.heightForWidth(value.width())
    assert value.heightForWidth(value.width()) == value.fontMetrics().height()


def test_questions_are_spaced_apart_like_the_prose(qtbot):
    questions = ("What would happen?", "How can I?", "Who has walked this path?")
    spaced = esoterica_tab.list_row(questions)
    tight = QLabel("<ul>" + "".join(f"<li>{q}</li>" for q in questions) + "</ul>")
    tight.setWordWrap(True)
    qtbot.addWidget(spaced)
    qtbot.addWidget(tight)

    gaps = 2 * esoterica_tab.LIST_ITEM_GAP
    assert spaced.heightForWidth(600) > tight.heightForWidth(600) + gaps


def test_correspondence_values_are_spelled_as_toml_spells_them():
    assert esoterica_tab._spelled(True) == "true"
    assert esoterica_tab._spelled(20) == "20"
    assert esoterica_tab._spelled(("fire", 3)) == "fire\n3"


def test_an_array_value_is_one_item_to_a_line_and_keywords_are_one_list(qtbot):
    assert esoterica_tab.line_row(("fire", "water")).text() == "fire\nwater"
    assert esoterica_tab.listed_row((("fire", "water"), "air")).text() == listed(
        ["fire", "water", "air"]
    )


def test_divination_is_its_own_block_after_the_symbols(qtbot, every_label):
    widget = make_widget(qtbot, many_rows())

    text = all_text(widget)
    advice, symbols = text.index("[family.advice]"), text.index("[family.symbols]")
    divinatory = text.index("[family.divinatory]")
    assert advice < text.index("Work advice.") < symbols < divinatory < text.index("Timing prose.")


def test_a_symbol_has_no_heading_of_its_own(qtbot, every_label):
    widget = make_widget(qtbot, many_rows())

    assert "The cup prose." in all_text(widget)
    assert "the_cup" not in all_text(widget)
    assert "the_sea" not in all_text(widget)


def symbols_fold(widget):
    (fold,) = widget.folds["symbols"]
    return fold


def label_with(widget, text):
    (found,) = (label for label in widget.findChildren(QLabel) if text in label.text())
    return found


def test_a_printed_heading_sits_above_its_symbol_in_the_paragraphs_face(
    qtbot, theme_palette, label
):
    label("family.symbols", "Symbols")
    widget = make_widget(qtbot, many_rows())
    widget.setPalette(theme_palette)
    symbols_fold(widget).header.click()
    show(qtbot, widget, 600)

    heading, paragraph = label_with(widget, "The Cup"), label_with(widget, "The cup prose.")
    assert heading.text() == "The Cup"
    above = heading.mapTo(widget, heading.rect().bottomLeft()).y()
    assert above <= paragraph.mapTo(widget, paragraph.rect().topLeft()).y()
    assert heading.font().family() == paragraph.font().family()
    assert heading.font().pointSizeF() == paragraph.font().pointSizeF()
    assert heading.font().bold()
    assert not paragraph.font().bold()
    # The source's words, not the edition's
    assert heading not in widget.headings
    assert text_colour(heading) == text_colour(paragraph)


def test_a_symbol_without_a_printed_heading_is_its_paragraph_alone(qtbot, label):
    label("family.symbols", "Symbols")
    widget = make_widget(qtbot, many_rows())

    texts = [found.text() for found in symbols_fold(widget).content.findChildren(QLabel)]
    assert texts == [
        "The Cup",
        body_html("The cup prose."),
        body_html("The sea prose."),
    ]
    assert symbols_fold(widget).header.text() == "Symbols 2"


def marseille_reading():
    """Symbols, then the image, in registry order as the manager gives them"""
    return SourceReading(
        "A Guide",
        None,
        (
            symbol("the_sun", "The sun prose.", "The Sun"),
            symbol("the_moon", "The moon prose."),
            entry("x_marseille_image", "Two batons."),
            entry("advice.timing", "Timing prose."),
        ),
        (),
    )


def test_the_marseille_image_is_hidden_while_its_label_is_empty(qtbot, label):
    label("family.symbols", "Symbols")
    widget = make_widget(qtbot, marseille_reading())

    assert "Two batons." not in all_text(widget)
    assert symbols_fold(widget).header.text() == "Symbols 2"


def test_a_labelled_marseille_image_is_the_last_row_in_the_symbols_fold(qtbot, label):
    label("family.symbols", "Symbols")
    label("x_marseille_image", "The Marseille card")
    widget = make_widget(qtbot, marseille_reading())

    fold = symbols_fold(widget)
    texts = [found.text() for found in fold.content.findChildren(QLabel)]
    assert texts[:2] == ["The Sun", body_html("The sun prose.")]
    assert texts[-2] == "The Marseille card"
    assert texts[-1] == body_html("Two batons.")
    assert fold.header.text() == "Symbols 3"


def test_questions_are_a_list_of_escaped_strings(qtbot, label):
    label("questions", "Ask yourself")

    widget = make_widget(qtbot, many_rows())

    (questions,) = (text for text in labels(widget) if "<ul>" in text)
    assert questions.count("<li ") == 2
    assert "Who &lt;listens&gt;?" in questions


def test_an_unknown_key_is_never_drawn(qtbot, every_label):
    widget = make_widget(qtbot, many_rows())

    assert "Unknown prose." not in all_text(widget)


def test_sources_keep_their_order_and_never_share_a_frame(qtbot, stub_manager, every_label):
    stub_manager([many_rows("A"), essay("B", None, "Two.")])
    tab = make_tab(qtbot)

    for card in (CARD, QUEEN):
        tab.update_card_info(card)

        assert [frame.source.text() for frame in tab.passage_widgets] == ["A", "B"]
        for frame in tab.passage_widgets:
            for text in frame.findChildren(QLabel):
                frames, parent = 0, text
                while parent is not None:
                    frames += isinstance(parent, PassageWidget)
                    parent = parent.parentWidget()
                assert frames == 1


def suit_group(text="Water and feeling."):
    return GroupReading("suits.cups", "suits", (entry("text", text),))


def test_the_suit_group_names_the_suit_in_the_decks_own_word(qtbot, label):
    label("family.groups", "Groups")
    label("group.suits", "On {suit}")

    widget = make_widget(qtbot, many_rows(groups=(suit_group(),)), QUEEN)

    texts = labels(widget)
    assert "Water and feeling." in texts[texts.index("On Chalices 1") + 1]


def test_a_group_without_a_label_is_not_drawn(qtbot):
    widget = make_widget(qtbot, SourceReading("A", None, (), (suit_group(),)), QUEEN)

    assert labels(widget) == ["A"]


def test_a_groups_prose_is_not_the_cards_body(qtbot, label):
    label("family.groups", "Groups")
    label("group.suits", "On {suit}")

    widget = make_widget(qtbot, SourceReading("A", None, (), (suit_group(),)), QUEEN)

    assert "group.suits" in widget.folds
    assert widget.body is None


def court_groups():
    rank = GroupReading("ranks.queen", "ranks", (entry("text", "Queens."),))
    court = GroupReading("classes.court", "classes", (entry("text", "Courts."),))
    return (suit_group(), rank, court)


def test_every_group_folds_inside_one_groups_fold(qtbot, every_label):
    widget = make_widget(qtbot, many_rows(groups=court_groups()), QUEEN)

    (outer,) = widget.folds["groups"]
    assert outer.header.text() == "[family.groups] 3"
    assert not outer.is_expanded()
    inner = [widget.folds[key][0] for key in ("group.suits", "group.ranks", "group.classes")]
    assert all(outer.content.isAncestorOf(fold) for fold in inner)


def test_the_groups_fold_is_the_frames_last_row(qtbot, every_label):
    widget = make_widget(qtbot, many_rows(groups=court_groups()), QUEEN)

    rows = [widget.layout().itemAt(i).widget() for i in range(widget.layout().count())]
    assert [row for row in rows if row is not None][-1] is widget.folds["groups"][0]


def test_without_a_groups_label_no_group_is_drawn(qtbot, every_label, label):
    label("family.groups", "")

    widget = make_widget(qtbot, many_rows(groups=court_groups()), QUEEN)

    assert not any(key.startswith("group") for key in widget.folds)
    assert "Queens." not in all_text(widget)


# Folds and the show menu


SWORDS = Card(
    canonical_id="minor_arcana.swords.queen",
    kind=CardKind.MINOR,
    display_name="Queen of Swords",
    display_suit="Swords",
)

COURT_FAMILIES = {"advice", "symbols", "divinatory", "correspondences", "groups"}


def first_fold(tab, fold_id, frame=0):
    return tab.passage_widgets[frame].folds[fold_id][0]


def is_open(tab, fold_id):
    folds = [fold for frame in tab.passage_widgets for fold in frame.folds.get(fold_id, [])]
    assert folds
    return all(fold.is_expanded() and not fold.content.isHidden() for fold in folds)


def test_every_fold_starts_closed_and_says_how_many_rows_it_holds(qtbot, stub_manager, every_label):
    stub_manager([many_rows()])
    tab = make_tab(qtbot)

    (frame,) = tab.passage_widgets
    assert set(frame.folds) == {"advice", "symbols", "divinatory", "correspondences"}
    assert not any(fold.is_expanded() for folds in frame.folds.values() for fold in folds)
    assert first_fold(tab, "advice").header.text() == "[family.advice] 2"
    assert first_fold(tab, "correspondences").header.text() == "[family.correspondences] 4"


def test_the_rows_outside_any_family_are_never_folded(qtbot, stub_manager, every_label):
    stub_manager([many_rows()])
    tab = make_tab(qtbot)

    folded = {
        label
        for folds in tab.passage_widgets[0].folds.values()
        for fold in folds
        for label in fold.content.findChildren(QLabel)
    }
    light = next(label for label in frame_labels(tab) if "Light prose." in label.text())
    assert light not in folded
    assert not light.isHidden()


def test_an_open_fold_stays_open_on_the_next_card(qtbot, stub_manager, every_label):
    stub_manager([many_rows()])
    tab = make_tab(qtbot)

    first_fold(tab, "advice").header.click()
    tab.update_card_info(QUEEN)

    assert is_open(tab, "advice")
    assert not is_open(tab, "symbols")


def test_opening_a_fold_in_one_card_tab_opens_it_in_another(qtbot, stub_manager, every_label):
    stub_manager([many_rows()])
    here, there = make_tab(qtbot), make_tab(qtbot)

    first_fold(here, "symbols").header.click()

    assert is_open(there, "symbols")
    first_fold(there, "symbols").header.click()
    assert not is_open(here, "symbols")


def test_a_suits_fold_opened_on_cups_is_open_on_swords(qtbot, stub_manager, every_label):
    swords = GroupReading("suits.swords", "suits", (entry("text", "Air and thought."),))
    stub_manager(
        {
            QUEEN.canonical_id: [many_rows(groups=(suit_group(),))],
            SWORDS.canonical_id: [many_rows(groups=(swords,))],
        }
    )
    tab = EsotericaTab(QUEEN)
    qtbot.addWidget(tab)

    first_fold(tab, "group.suits").header.click()
    tab.update_card_info(SWORDS)

    assert is_open(tab, "group.suits")
    assert "Air and thought." in all_text(first_fold(tab, "group.suits"))


@pytest.fixture
def menu_icon(monkeypatch):
    """The theme has an icon for the show menu"""
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.GlobalColor.black)
    monkeypatch.setattr(esoterica_tab, "_show_menu_icon", lambda: QIcon(pixmap))


def menu_entries(tab):
    return [action.text() for action in tab.show_menu.actions()]


def frame_labels(tab):
    """The current frames' labels; frames a re-render replaced may not be deleted yet"""
    return [label for frame in tab.passage_widgets for label in frame.findChildren(QLabel)]


def divinatory_text(tab):
    return [label for label in frame_labels(tab) if "Timing prose." in label.text()]


def test_hiding_a_family_removes_it_from_every_frame_in_every_tab(
    qtbot, stub_manager, every_label, menu_icon
):
    stub_manager([many_rows("A"), many_rows("B")], families=COURT_FAMILIES)
    here, there = make_tab(qtbot), make_tab(qtbot)
    first_fold(here, "divinatory").header.click()

    here.show_actions["divinatory"].setChecked(False)

    for tab in (here, there):
        assert [frame.folds.get("divinatory") for frame in tab.passage_widgets] == [None, None]
        assert divinatory_text(tab) == []
        assert not tab.show_actions["divinatory"].isChecked()
        assert any("Work advice." in label.text() for label in frame_labels(tab))

    there.show_actions["divinatory"].setChecked(True)

    for tab in (here, there):
        assert is_open(tab, "divinatory")
        assert len(divinatory_text(tab)) == 2


def test_hiding_groups_hides_every_group_fold(qtbot, stub_manager, every_label, menu_icon):
    stub_manager([many_rows(groups=(suit_group(),))], families=COURT_FAMILIES)
    tab = EsotericaTab(QUEEN)
    qtbot.addWidget(tab)

    tab.show_actions["groups"].setChecked(False)

    (frame,) = tab.passage_widgets
    assert "group.suits" not in frame.folds
    assert not any("Water and feeling." in label.text() for label in frame_labels(tab))


def test_a_frame_left_empty_by_hiding_is_still_drawn(qtbot, stub_manager, every_label, menu_icon):
    only_advice = SourceReading("Terse", None, (entry("advice.work", "Work advice."),), ())
    stub_manager([only_advice], families={"advice"})
    tab = make_tab(qtbot)

    tab.show_actions["advice"].setChecked(False)

    (frame,) = tab.passage_widgets
    assert labels(frame) == ["Terse"]


def test_with_only_essays_there_is_no_show_menu(qtbot, stub_manager, every_label, menu_icon):
    stub_manager([essay("A", None, "One.")])
    tab = make_tab(qtbot)

    assert tab.show_actions == {}
    assert tab.show_button.isHidden()


def test_the_menu_offers_only_the_families_sources_have_in_order(
    qtbot, stub_manager, every_label, menu_icon
):
    stub_manager([many_rows()], families={"groups", "divinatory", "advice"})
    tab = make_tab(qtbot)

    assert menu_entries(tab) == ["[family.advice]", "[family.divinatory]", "[family.groups]"]
    assert all(action.isChecked() for action in tab.show_menu.actions())
    assert not tab.show_button.isHidden()


def test_a_family_with_no_label_has_no_menu_entry(
    qtbot, stub_manager, every_label, label, menu_icon
):
    label("family.symbols", "")
    stub_manager([many_rows()], families=COURT_FAMILIES)
    tab = make_tab(qtbot)

    assert "symbols" not in tab.show_actions
    assert len(menu_entries(tab)) == 4


def test_without_a_theme_icon_the_menu_shows_its_label_or_nothing(
    qtbot, stub_manager, label, monkeypatch
):
    monkeypatch.setattr(esoterica_tab, "_show_menu_icon", lambda: QIcon())
    label("family.advice", "Advice")
    stub_manager([many_rows()], families={"advice"})
    assert make_tab(qtbot).show_button.isHidden()

    label("show_menu", "Show")
    label("show_menu_tooltip", "Which families to show")
    tab = make_tab(qtbot)

    assert not tab.show_button.isHidden()
    assert tab.show_button.text() == "Show"
    assert tab.show_button.toolTip() == "Which families to show"


def test_a_deleted_tab_no_longer_hears_display_changes(qtbot, stub_manager, every_label):
    stub_manager([many_rows()])
    events = esoterica_events()
    before = events.receivers(events.display_changed)
    tab = EsotericaTab(CARD)
    assert events.receivers(events.display_changed) == before + 1

    tab.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)

    assert events.receivers(events.display_changed) == before
    set_esoterica_expanded(["advice"])


def test_the_tab_that_opened_a_fold_keeps_its_scroll_position(qtbot, stub_manager, every_label):
    stub_manager([many_rows(str(i)) for i in range(6)])
    tab = make_tab(qtbot)
    show(qtbot, tab, 600, 400)
    bar = tab.scroll_area.verticalScrollBar()
    assert bar.maximum() > 300
    bar.setValue(300)

    first_fold(tab, "advice", frame=3).header.click()
    # The new frames are laid out and the old ones deleted
    qtbot.wait(50)

    assert bar.value() == 300


# The sources change while a tab is open


def source_file(root, identifier, body):
    path = root / f"{identifier}.toml"
    path.write_text(f'[meta]\nidentifier = "{identifier}"\nname = "{identifier}"\n{body}')


STAR_ADVICE = f'[card."{CARD.canonical_id}".passages]\nadvice.work = "Advice for the star."\n'
STAR_SYMBOLS = f'[card."{CARD.canonical_id}".symbols.bird]\ntext = "The bird in the tree."\n'
STAR_ESSAY = f'[card."{CARD.canonical_id}".passages]\ntext = "An essay on the star."\n'


@pytest.fixture
def scratch_sources(monkeypatch, tmp_path):
    """A real manager over a scratch root holding one file per source"""

    def _apply(**sources):
        for identifier, body in sources.items():
            source_file(tmp_path, identifier, body)
        manager = EsotericaManager([tmp_path])
        monkeypatch.setattr(esoterica_tab, "get_esoterica_manager", lambda: manager)
        return manager

    return _apply


def test_disabling_the_only_source_flips_the_open_tab_to_the_placeholder_and_back(
    qtbot, scratch_sources, every_label
):
    scratch_sources(advice=STAR_ADVICE)
    tab = make_tab(qtbot)
    assert tab.stack.currentIndex() == PASSAGES_PAGE

    set_esoterica_disabled(["advice"])

    assert tab.stack.currentIndex() == PLACEHOLDER_PAGE
    assert tab.passage_widgets == []

    set_esoterica_disabled([])

    assert tab.stack.currentIndex() == PASSAGES_PAGE
    assert "Advice for the star." in all_text(tab.passage_widgets[0])


def test_every_open_tab_follows_the_sources(qtbot, scratch_sources, every_label):
    scratch_sources(advice=STAR_ADVICE)
    tabs = [make_tab(qtbot), make_tab(qtbot)]

    set_esoterica_disabled(["advice"])

    assert [tab.stack.currentIndex() for tab in tabs] == [PLACEHOLDER_PAGE] * 2


def test_disabling_the_source_with_symbols_drops_them_from_the_show_menu(
    qtbot, scratch_sources, every_label, menu_icon
):
    scratch_sources(advice=STAR_ADVICE, symbols=STAR_SYMBOLS)
    tab = make_tab(qtbot)
    assert set(tab.show_actions) == {"advice", "symbols"}

    set_esoterica_disabled(["symbols"])

    assert set(tab.show_actions) == {"advice"}
    assert menu_entries(tab) == ["[family.advice]"]
    assert not tab.show_button.isHidden()


def test_the_show_menu_hides_when_the_sources_left_have_no_families(
    qtbot, scratch_sources, every_label, menu_icon
):
    scratch_sources(essay=STAR_ESSAY, symbols=STAR_SYMBOLS)
    tab = make_tab(qtbot)
    assert not tab.show_button.isHidden()

    set_esoterica_disabled(["symbols"])

    assert tab.stack.currentIndex() == PASSAGES_PAGE
    assert tab.show_actions == {}
    assert menu_entries(tab) == []
    assert tab.show_button.isHidden()


def test_a_deleted_tab_no_longer_hears_source_changes(qtbot, scratch_sources, every_label):
    scratch_sources(advice=STAR_ADVICE)
    events = esoterica_events()
    before = events.receivers(events.sources_changed)
    tab = EsotericaTab(CARD)
    assert events.receivers(events.sources_changed) == before + 1

    tab.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)

    assert events.receivers(events.sources_changed) == before
    set_esoterica_disabled(["advice"])


def test_a_source_change_keeps_the_scroll_position(qtbot, scratch_sources, every_label):
    scratch_sources(
        **{
            f"essay{i}": f'[card."{CARD.canonical_id}".passages]\ntext = "{LONG_TEXT}"\n'
            for i in range(3)
        },
        symbols=STAR_SYMBOLS,
    )
    tab = make_tab(qtbot)
    show(qtbot, tab, 600, 400)
    bar = tab.scroll_area.verticalScrollBar()
    bar.setValue(300)

    set_esoterica_disabled(["symbols"])
    qtbot.wait(50)

    assert bar.value() == 300


# The help button


@pytest.fixture
def help_icon(monkeypatch):
    """The theme has a help icon"""
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.GlobalColor.black)
    monkeypatch.setattr(contextual_help, "_help_icon", lambda: QIcon(pixmap))


def header_items(tab):
    header = tab.content_layout.itemAt(0).layout()
    return [header.itemAt(i) for i in range(header.count())]


def test_the_help_button_sits_between_the_stretch_and_the_show_menu(qtbot, stub_manager):
    stub_manager([essay("A", None, "One.")])
    tab = make_tab(qtbot)

    items = header_items(tab)
    widgets = [item.widget() for item in items]
    help_at = widgets.index(tab.help_button)
    assert items[help_at - 1].spacerItem() is not None
    assert widgets[help_at + 1] is tab.show_button


def open_help(qtbot, tab):
    show(qtbot, tab, 800)
    qtbot.mouseClick(tab.help_button, Qt.MouseButton.LeftButton)
    popup = tab.help_button.popup
    qtbot.waitUntil(popup.isVisible)
    return popup


def test_the_help_button_opens_the_placeholders_explanation_and_faq_link(
    qtbot, stub_manager, help_icon
):
    stub_manager([essay("A", None, "One.")])
    tab = make_tab(qtbot)

    popup = open_help(qtbot, tab)

    url = esoterica_tab.esoterica_faq_url()
    assert popup.label.text() == strings.CARD_VIEW["esoterica_explanation"].replace("{faq}", url)
    assert f'href="{url}"' in popup.label.text()
    assert popup.label.openExternalLinks()
    assert popup.label.textFormat() == Qt.TextFormat.RichText
    assert popup.y() >= tab.help_button.mapToGlobal(tab.help_button.rect().bottomLeft()).y()


def test_the_help_popup_wraps_at_a_paragraphs_width(qtbot, stub_manager, help_icon):
    stub_manager([essay("A", None, "One.")])
    tab = make_tab(qtbot)

    popup = open_help(qtbot, tab)

    assert popup.label.wordWrap()
    assert popup.label.width() <= contextual_help.MAX_TEXT_WIDTH


def test_escape_closes_the_help_popup(qtbot, stub_manager, help_icon):
    stub_manager([essay("A", None, "One.")])
    tab = make_tab(qtbot)
    popup = open_help(qtbot, tab)

    qtbot.keyClick(popup, Qt.Key.Key_Escape)

    qtbot.waitUntil(lambda: not popup.isVisible())


def test_clicking_the_help_button_again_closes_the_popup_for_good(qtbot, stub_manager, help_icon):
    stub_manager([essay("A", None, "One.")])
    tab = make_tab(qtbot)
    popup = open_help(qtbot, tab)

    qtbot.mouseClick(tab.help_button, Qt.MouseButton.LeftButton)
    qtbot.wait(50)

    assert not popup.isVisible()


SCREEN = QRect(0, 0, 800, 600)


@pytest.mark.parametrize(
    ("anchor", "expected"),
    [
        (QPoint(100, 100), QPoint(100, 100)),  # room below and to the right
        (QPoint(700, 100), QPoint(500, 100)),  # pulled back from the right edge
        (QPoint(100, 550), QPoint(100, 500)),  # lifted off the bottom
        (QPoint(-50, -50), QPoint(0, 0)),  # pushed in from the top left
    ],
)
def test_the_help_popup_is_placed_on_screen(anchor, expected):
    position = contextual_help.placed(anchor, QSize(300, 100), SCREEN)

    assert position == expected
    assert SCREEN.contains(QRect(position, QSize(300, 100)))


def test_the_help_button_is_not_on_the_placeholder(qtbot, stub_manager, help_icon):
    stub_manager([], has_sources=False)
    tab = make_tab(qtbot)
    show(qtbot, tab, 800)

    assert not tab.help_button.isVisible()


def test_without_a_theme_icon_the_help_button_shows_its_tooltip(qtbot, stub_manager, monkeypatch):
    monkeypatch.setattr(contextual_help, "_help_icon", lambda: QIcon())
    monkeypatch.setitem(strings.CARD_VIEW, "esoterica_help_tooltip", "Help")
    stub_manager([essay("A", None, "One.")])

    tab = make_tab(qtbot)

    assert tab.help_button.icon().isNull()
    assert tab.help_button.text() == "Help"
    assert not tab.help_button.isHidden()


def test_with_no_icon_and_no_tooltip_there_is_no_help_button(qtbot, stub_manager, monkeypatch):
    monkeypatch.setattr(contextual_help, "_help_icon", lambda: QIcon())
    monkeypatch.setitem(strings.CARD_VIEW, "esoterica_help_tooltip", "")
    stub_manager([essay("A", None, "One.")])

    assert make_tab(qtbot).help_button.isHidden()


def test_the_help_button_is_named_and_tipped_by_its_constants(qtbot, stub_manager, help_icon):
    stub_manager([essay("A", None, "One.")])

    tab = make_tab(qtbot)

    assert tab.help_button.toolTip() == strings.CARD_VIEW["esoterica_help_tooltip"]
    assert tab.help_button.accessibleName() == strings.CARD_VIEW["esoterica_help_name"]
    assert tab.help_button.text() == ""
    assert not tab.help_button.icon().isNull()


# A card the source wrote at another seat

MARSEILLE = SimpleNamespace(
    metadata=DeckMetadata(
        name="Marseille",
        related=(DeckRelation("pattern", "land.arcana/pattern/tarot-de-marseille"),),
    ),
    find_card=lambda card_id: {
        "major_arcana.11": Card(
            canonical_id="major_arcana.11", kind=CardKind.MAJOR, display_name="La <Force>"
        )
    }.get(card_id),
)


def reseated(written_at="major_arcana.11"):
    return SourceReading(
        "A Guide",
        "An Author",
        (Entry(PASSAGES, "text", Role.PRINCIPAL, "Strength."),),
        (),
        written_at=written_at,
        pattern="land.arcana/pattern/rider-waite-smith",
    )


@pytest.fixture
def reseat_labels(monkeypatch):
    for key, value in {
        "reseated": "from {card} ({card_id}): {deck_pattern} / {source_pattern}",
        "pattern.land.arcana/pattern/rider-waite-smith": "RWS",
        "pattern.land.arcana/pattern/tarot-de-marseille": "TdM",
    }.items():
        monkeypatch.setitem(strings.ESOTERICA, key, value)


def test_a_reseated_reading_has_an_info_icon_beside_the_byline_tipped_with_where(
    qtbot, reseat_labels
):
    widget = PassageWidget(reseated(), CARD, deck=MARSEILLE)
    qtbot.addWidget(widget)
    widget.show()

    icon = widget.reseated
    assert icon.isVisible()
    assert icon.text() == ""
    assert icon.toolTip() == "from La &lt;Force&gt; (<code>major_arcana.11</code>): TdM / RWS"
    assert icon.pixmap().deviceIndependentSize().height() == widget.source.fontMetrics().height()
    assert icon.geometry().center().y() == widget.source.geometry().center().y()
    assert icon.geometry().left() > widget.source.geometry().left()


def test_a_card_the_deck_lacks_is_named_by_its_id(qtbot, reseat_labels):
    widget = PassageWidget(reseated("major_arcana.08"), CARD, deck=MARSEILLE)
    qtbot.addWidget(widget)

    assert widget.reseated.toolTip().startswith(
        "from major_arcana.08 (<code>major_arcana.08</code>)"
    )


def test_a_reading_where_it_is_has_no_icon(qtbot, reseat_labels):
    widget = PassageWidget(reseated(None), CARD, deck=MARSEILLE)
    qtbot.addWidget(widget)
    widget.show()

    assert not widget.reseated.isVisible()
    assert widget.reseated.toolTip() == ""


def test_the_tab_reads_for_the_deck_it_was_given_and_keeps_it(qtbot, monkeypatch):
    asked = []
    manager = SimpleNamespace(
        read_card=lambda card_id, deck=None: asked.append(deck) or [],
        has_enabled_sources=lambda: True,
        families_present=frozenset,
    )
    monkeypatch.setattr(esoterica_tab, "get_esoterica_manager", lambda: manager)
    other = SimpleNamespace()

    tab = EsotericaTab(CARD, MARSEILLE)
    qtbot.addWidget(tab)
    tab.update_card_info(CARD)
    tab.update_card_info(CARD, other)
    tab.update_card_info(CARD)

    assert asked[0] is MARSEILLE
    assert asked[-3:] == [MARSEILLE, other, other]


def fortune_both_ways(name="Both Ways"):
    return SourceReading(
        name,
        None,
        (
            entry("advice.fortune_telling", "Upright future."),
            entry("reversed.advice.fortune_telling", "Reversed future."),
            entry("advice.timing", "Timing prose."),
        ),
        (),
    )


def test_a_reversed_passage_follows_its_upright_under_its_own_label_in_the_same_fold(
    qtbot, every_label
):
    widget = make_widget(qtbot, fortune_both_ways())

    (fold,) = widget.folds["divinatory"]
    assert labels(fold.content) == [
        "[advice.fortune_telling]",
        body_html("Upright future."),
        "[advice.fortune_telling] (Reversed)",
        body_html("Reversed future."),
        "[advice.timing]",
        body_html("Timing prose."),
    ]
    assert widget.body is None


def test_hiding_divination_hides_a_reversed_passage_with_its_upright(
    qtbot, stub_manager, every_label, menu_icon
):
    stub_manager([fortune_both_ways()], families={"divinatory"})
    tab = make_tab(qtbot)

    def text():
        return "\n".join(label.text() for label in frame_labels(tab))

    assert "Upright future." in text() and "Reversed future." in text()

    tab.show_actions["divinatory"].setChecked(False)

    assert "Upright future." not in text()
    assert "Reversed future." not in text()


def test_reversed_keywords_never_lead(qtbot):
    reading = SourceReading(
        "Upside Down",
        None,
        (
            Entry(PASSAGES, "reversed.keywords", Role.KEYWORDS, ("c", "d")),
            entry("text", "Body."),
        ),
        (),
    )

    widget = make_widget(qtbot, reading)

    assert widget.lead is None
    assert widget.body.text() == body_html("Body.")


def test_a_reversed_text_is_never_the_body_and_the_body_has_no_label(qtbot, label):
    label("text", "Text")
    label("reversed.text", "Text (Reversed)")
    reading = SourceReading(
        "Upside Down",
        None,
        (entry("text", "Upright."), entry("reversed.text", "Reversed.")),
        (),
    )

    widget = make_widget(qtbot, reading)

    assert widget.body.text() == body_html("Upright.")
    assert labels(widget)[1:] == [
        body_html("Upright."),
        "Text (Reversed)",
        body_html("Reversed."),
    ]


# -- an arrow after the byline opens the source in the Library ----------------------------------


def linked(name, author, identifier="me/example"):
    return SourceReading(
        name, author, (Entry(PASSAGES, "text", Role.PRINCIPAL, "Body."),), (), identifier=identifier
    )


def ink(button):
    """The colour of the arrow's drawn pixels"""
    image = button.icon().pixmap(button.iconSize()).toImage()
    pixels = (image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height()))
    return {colour.rgb() for colour in pixels if colour.alpha() == 255}


def test_a_source_with_an_identifier_has_a_plain_byline_and_an_arrow_after_it(qtbot):
    widget = make_widget(qtbot, linked("Example", "Jane Done"))

    assert widget.source.textFormat() == Qt.TextFormat.PlainText
    assert widget.source.text() == "Example"
    assert widget.to_source is not None
    assert widget.to_source.autoRaise()
    assert widget.to_source.toolTip() == "Example"
    assert widget.to_source.accessibleName() == "Example"
    cap = QFontMetricsF(widget.source.font()).capHeight()
    line = widget.source.fontMetrics().height()
    assert widget.to_source.iconSize().height() == min(
        round(cap / esoterica_tab.ARROW_INK), line - 1
    )
    assert widget.to_source.iconSize().height() < line


def test_the_arrow_stays_shorter_than_the_line_when_the_capitals_would_make_it_fill_it(
    qtbot, monkeypatch
):
    monkeypatch.setattr(esoterica_tab, "ARROW_INK", 0.1)

    widget = make_widget(qtbot, linked("Example", "Jane Done"))

    assert widget.to_source.iconSize().height() == widget.source.fontMetrics().height() - 1


def test_the_arrow_comes_between_the_byline_and_the_reseated_icon(qtbot):
    widget = make_widget(qtbot, linked("Example", None))

    row = widget.credit.layout().itemAt(0).layout()
    order = [row.itemAt(i).widget() for i in range(row.count() - 1)]
    assert widget.credit.author is None
    assert order == [widget.source, widget.to_source, widget.reseated]


def test_clicking_the_arrow_gives_the_sources_identifier(qtbot):
    widget = make_widget(qtbot, linked("Example", None))

    with qtbot.waitSignal(widget.source_activated) as blocker:
        widget.to_source.click()

    assert blocker.args == ["me/example"]


def test_clicking_the_byline_gives_the_sources_identifier(qtbot):
    widget = make_widget(qtbot, linked("Example", None))
    widget.show()
    qtbot.waitExposed(widget)

    assert widget.source.cursor().shape() == Qt.CursorShape.PointingHandCursor
    with qtbot.waitSignal(widget.source_activated) as blocker:
        qtbot.mouseClick(widget.source, Qt.MouseButton.LeftButton)

    assert blocker.args == ["me/example"]


def test_a_reading_without_an_identifier_has_no_arrow_and_its_byline_does_nothing(qtbot):
    widget = make_widget(qtbot, essay("Example", "Jane Done", "Body."))

    assert widget.to_source is None
    assert widget.findChild(QToolButton, "to_source") is None
    assert widget.source.cursor().shape() != Qt.CursorShape.PointingHandCursor
    with qtbot.assertNotEmitted(widget.source_activated):
        qtbot.mouseClick(widget.source, Qt.MouseButton.LeftButton)


def test_the_arrow_takes_the_muted_colour_after_a_palette_change(qtbot, theme_palette):
    widget = make_widget(qtbot, linked("Example", None))

    widget.setPalette(theme_palette)

    assert ink(widget.to_source) == {muted_text(theme_palette).rgb()}


def test_the_tab_passes_a_source_arrow_on(qtbot, stub_manager):
    stub_manager([linked("Example", None)])
    tab = make_tab(qtbot)

    with qtbot.waitSignal(tab.source_activated) as blocker:
        tab.passage_widgets[0].to_source.click()

    assert blocker.args == ["me/example"]
