import logging
import math

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPalette
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from tarot_canvas.models.ground import drawn, ground_kind
from tarot_canvas.ui import typography, units
from tarot_canvas.ui.canvas.detail import card_unit_size
from tarot_canvas.ui.canvas.reading_note import note_path
from tarot_canvas.ui.canvas.saved_canvas import local_qdatetime
from tarot_canvas.ui.canvas.tab_icon import DIAGRAM, layout_marks, reading_marks
from tarot_canvas.ui.dates import format_qdatetime
from tarot_canvas.ui.library.cards import card_in
from tarot_canvas.ui.library.diagram import LayoutDiagram
from tarot_canvas.ui.library.readings.model import (
    card_row_html,
    card_row_text,
    is_sandbox,
    label,
    open_icon,
    open_text,
    spread_text,
)
from tarot_canvas.ui.strings import READINGS
from tarot_canvas.ui.widgets.expand_button import ExpandButton
from tarot_canvas.ui.widgets.markdown_view import MarkdownView
from tarot_canvas.ui.widgets.pane_text import pane_form, pane_text

log = logging.getLogger(__name__)


def _note_text(folder):
    """The reading's note as its tab edits it, or "" for none"""
    path = note_path(folder)
    if path is None:
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        log.warning("Could not read the reading's note %s: %s", path, error)
        return ""


CARD_LINK = "card:"


class _CardColumns(QWidget):
    """Card rows down a column, flowing into the next past ROWS_PER_COLUMN, each turned card's
    name a link that says which row it is"""

    ROWS_PER_COLUMN = 6

    link_activated = pyqtSignal(int)  # the row's index

    def __init__(self, parent=None):
        super().__init__(parent)
        self._labels = []
        self._texts = []
        self._columns = 0
        self._grid = None
        self._new_grid()

    def _new_grid(self):
        # A fresh grid each time: a QGridLayout keeps every row and column it ever had
        if self._grid is not None:
            QWidget().setLayout(self._grid)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(units.GRID_UNIT)
        self._grid.setVerticalSpacing(units.SMALL_SPACING)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

    def show_rows(self, card_rows):
        for line in self._labels:
            line.deleteLater()
        self._new_grid()
        self._texts = [card_row_text(card_row) for card_row in card_rows]
        self._labels = []
        for number, card_row in enumerate(card_rows):
            line = pane_text()
            line.setTextFormat(Qt.TextFormat.RichText)
            line.setText(card_row_html(card_row, f"{CARD_LINK}{number}"))
            # Wrapped, a label in a left-packed grid takes its narrowest width and clips
            line.setWordWrap(False)
            line.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.LinksAccessibleByMouse
                | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
            )
            line.linkActivated.connect(self._on_link)
            self._labels.append(line)
        count = len(self._labels)
        self._columns = math.ceil(count / self.ROWS_PER_COLUMN)
        if not count:
            return
        rows = math.ceil(count / self._columns)
        for number, line in enumerate(self._labels):
            self._grid.addWidget(line, number % rows, number // rows)

    def lines(self):
        """Each row as plain text"""
        return list(self._texts)

    def labels(self):
        return list(self._labels)

    def _on_link(self, href):
        if href.startswith(CARD_LINK):
            self.link_activated.emit(int(href.removeprefix(CARD_LINK)))

    def columns(self):
        return self._columns


class ReadingDetailsPane(QWidget):
    """A reading's Question, what it was, its layout on its ground beside its cards, its note"""

    open_requested = pyqtSignal(object)  # the reading's folder
    card_requested = pyqtSignal(object, object)  # a turned card and its deck
    # The expand button was clicked, or Esc pressed while expanded: whether to expand
    expand_requested = pyqtSignal(bool)

    # The diagram's largest strip: as wide as the spread pane's, a short band tall
    DIAGRAM_STRIP = QSize(14 * units.GRID_UNIT, 8 * units.GRID_UNIT)
    # The note's widest, so its lines stay a readable length on a wide window
    NOTE_MEASURE = 45 * units.GRID_UNIT

    def __init__(self, parent=None):
        super().__init__(parent)
        self._details = None

        self.heading_label = typography.apply(pane_text(), typography.Role.HEADING_1, primary=True)
        # What it was dealt from and when, small and muted under the heading
        self.facts = pane_form()
        self.facts.setContentsMargins(0, 0, 0, 0)
        self.facts.setVerticalSpacing(0)
        self.spread_label = self._add_fact(READINGS["pane_spread"])
        self.date_label = self._add_fact(READINGS["pane_date"])

        self.open_button = QPushButton(QIcon.fromTheme("document-open"), READINGS["library_open"])
        self.open_button.clicked.connect(self._on_open)

        heading_column = QVBoxLayout()
        heading_column.setContentsMargins(0, 0, 0, 0)
        heading_column.setSpacing(units.SMALL_SPACING)
        heading_column.addWidget(self.heading_label)
        heading_column.addLayout(self.facts)

        heading_row = QHBoxLayout()
        heading_row.setContentsMargins(0, 0, 0, 0)
        heading_row.setSpacing(units.LARGE_SPACING)
        heading_row.addLayout(heading_column, 1)
        heading_row.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignTop)

        # In the corner, after Open
        self._expanded = False
        self.expand_button = ExpandButton(
            READINGS["library_details_expand"], READINGS["library_details_restore"]
        )
        self.expand_button.clicked.connect(lambda: self.expand_requested.emit(not self._expanded))
        self._sync_expand_button()
        heading_row.addWidget(self.expand_button, 0, Qt.AlignmentFlag.AlignTop)

        self.diagram = LayoutDiagram(strip=self.DIAGRAM_STRIP)
        self.cards = _CardColumns()
        self.cards.link_activated.connect(self._on_card_link)

        strip = QHBoxLayout()
        strip.setContentsMargins(0, 0, 0, 0)
        strip.setSpacing(units.GRID_UNIT)
        strip.addWidget(self.diagram, 0, Qt.AlignmentFlag.AlignTop)
        strip.addWidget(self.cards, 1, Qt.AlignmentFlag.AlignTop)

        self.note_rule = QFrame()
        self.note_rule.setFrameShape(QFrame.Shape.HLine)
        self.note_rule.setFrameShadow(QFrame.Shadow.Sunken)
        self.note_view = MarkdownView()
        self.note_view.setMaximumWidth(self.NOTE_MEASURE)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(units.LARGE_SPACING)
        body.addLayout(strip)
        body.addWidget(self.note_rule)
        body.addWidget(self.note_view)
        body.addStretch(1)
        content = QWidget()
        content.setLayout(body)

        # Everything under the heading scrolls as one, the diagram with the note
        self.scroll_area = QScrollArea()
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(content)

        margin = units.GRID_UNIT
        layout = QVBoxLayout(self)
        layout.setContentsMargins(margin, 2 * units.LARGE_SPACING, margin, units.LARGE_SPACING)
        layout.setSpacing(units.LARGE_SPACING)
        layout.addLayout(heading_row)
        layout.addWidget(self.scroll_area, 1)

    def _add_fact(self, text: str) -> QLabel:
        """A muted row of the facts form; its value label"""
        name = typography.apply(QLabel(text), typography.Role.SMALL)
        name.setTextFormat(Qt.TextFormat.PlainText)
        value = typography.apply(pane_text(), typography.Role.SMALL)
        for part in (name, value):
            part.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.facts.addRow(name, value)
        return value

    def details(self):
        """The ReadingRow shown, or None"""
        return self._details

    def is_expanded(self):
        return self._expanded

    def set_expanded(self, expanded):
        """Say whether the pane has the list's room; the Library tab gives it"""
        self._expanded = expanded
        self._sync_expand_button()

    def _sync_expand_button(self):
        self.expand_button.sync(True, self._expanded)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self._expanded:
            self.expand_requested.emit(False)
            return
        super().keyPressEvent(event)

    def card_lines(self):
        """The card rows' text, in reading order: down each column, then the next"""
        return self.cards.lines()

    def card_columns(self):
        return self.cards.columns()

    def show_details(self, row):
        previous, self._details = self._details, row
        if row is None:
            self.diagram.hide()
            return

        reading = row.reading
        self.heading_label.setText(label(reading))
        self.spread_label.setText(spread_text(row))
        self.date_label.setText(format_qdatetime(local_qdatetime(reading.date)))
        self.open_button.setText(open_text(row))
        self.open_button.setIcon(QIcon.fromTheme(open_icon(row)))

        # A sandbox's order means nothing, so its marks go unnumbered
        numbered = not is_sandbox(reading)
        marks = reading_marks(reading, card_unit_size(), numbered=numbered)
        self.diagram.show_marks(
            layout_marks(marks, DIAGRAM.max_fill), drawn(reading.ground, ground_kind(reading))
        )

        self.cards.show_rows(row.card_rows)

        note = _note_text(row.path)
        self.note_view.set_markdown(note, base=row.path)
        self.note_rule.setVisible(bool(note.strip()))
        self.note_view.setVisible(bool(note.strip()))

        if previous is None or previous.path != row.path:
            self.scroll_area.verticalScrollBar().setValue(0)
        self._sync_expand_button()

    def _on_card_link(self, number):
        if self._details is None or not 0 <= number < len(self._details.card_rows):
            return
        card_row = self._details.card_rows[number]
        card = card_in(card_row.deck, card_row.card_id)
        if card is not None:
            self.card_requested.emit(card, card_row.deck)

    def _on_open(self):
        if self._details is not None:
            self.open_requested.emit(self._details.path)
