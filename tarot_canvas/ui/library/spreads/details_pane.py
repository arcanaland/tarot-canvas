from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPalette
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from tarot_canvas.models.spreads import Spread
from tarot_canvas.ui import typography, units
from tarot_canvas.ui.canvas.detail import card_unit_size
from tarot_canvas.ui.canvas.tab_icon import DIAGRAM, layout_marks, spread_marks
from tarot_canvas.ui.commands import set_tooltip_with_keys
from tarot_canvas.ui.library.decks.menu import deck_menu
from tarot_canvas.ui.library.diagram import LayoutDiagram
from tarot_canvas.ui.passage_metrics import body_html
from tarot_canvas.ui.strings import READINGS, SPREADS
from tarot_canvas.ui.widgets.credit import CreditPair
from tarot_canvas.ui.widgets.pane_text import is_link, link_html, linked_html, pane_text


@dataclass(frozen=True)
class SpreadDetails:
    path: Path
    spread: Spread


def _section_title(text):
    return typography.apply(pane_text(text), typography.Role.HEADING_4)


def _rich_text(text):
    label = pane_text(text)
    label.setTextFormat(Qt.TextFormat.RichText)
    return label


@dataclass(frozen=True)
class Credit:
    """A spread's source, as its file gives it; "" for what it leaves out"""

    name: str
    author: str
    year: str
    note: str
    url: str


def _text(value: object) -> str:
    """A value as text, or "" for none"""
    return "" if value is None else str(value)


def parse_credit(source: object) -> Credit:
    match source:
        case dict():
            return Credit(
                name=_text(source.get("name")),
                author=_text(source.get("author")),
                year=_text(source.get("year")),
                note=_text(source.get("note")),
                url=_text(source.get("url")),
            )
        case _:
            return Credit("", "", "", "", "")


def _muted(label: QLabel) -> QLabel:
    typography.apply(label, typography.Role.SMALL)
    label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    return label


class SourceCredit(QWidget):
    """One source: its work, linked, over its author; its note; an address
    that isn't a link. A credit, not a section, so small and mostly muted"""

    def __init__(self, credit: Credit, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.credit = credit
        self.pair: CreditPair | None = None
        self.note: QLabel | None = None
        self.address: QLabel | None = None

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(units.SMALL_SPACING)

        # The work over its author; with no work named, the author is the title
        title, author = (credit.name, credit.author) if credit.name else (credit.author, "")
        if credit.year:
            if author:
                author = SPREADS["source_year"].format(source=author, year=credit.year)
            elif title:
                title = SPREADS["source_year"].format(source=title, year=credit.year)
        link = credit.url if is_link(credit.url) else None
        if title or link:
            if title and link:
                text = linked_html(title, link)
            else:
                text = link_html(title, [link] if link else [])
            label = typography.apply(_rich_text(text), typography.Role.SMALL)
            label.setOpenExternalLinks(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            self.pair = CreditPair(label, author or None)
            column.addWidget(self.pair)

        if credit.note:
            self.note = _muted(pane_text(credit.note))
            column.addWidget(self.note)
        if credit.url and link is None:
            self.address = _muted(pane_text(credit.url))
            column.addWidget(self.address)


def _position_widgets(number, position):
    row = SPREADS["slot_row"].format(number=number, label=position.label).strip()
    yield pane_text(row)
    if position.meaning:
        meaning = pane_text(position.meaning)
        meaning.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        yield meaning


class SpreadDetailsPane(QWidget):
    edit_requested = pyqtSignal(object)  # the shown spread's folder
    reading_requested = pyqtSignal(object)  # the shown spread's folder

    def __init__(self, parent=None):
        super().__init__(parent)
        self._details = None

        self.heading_label = typography.apply(pane_text(), typography.Role.HEADING_1, primary=True)

        # Starts with the remembered deck; its arrow chooses another
        self.reading_button = QToolButton()
        self.reading_button.setIcon(QIcon.fromTheme("media-playback-start"))
        self.reading_button.setText(READINGS["open"])
        self.reading_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.reading_button.setAutoRaise(True)
        set_tooltip_with_keys(self.reading_button, READINGS["open"], "library.start_reading")
        self.reading_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.reading_button.setMenu(deck_menu(self.reading_button, self._on_reading))
        self.reading_button.clicked.connect(self._on_reading)

        self.edit_button = QToolButton()
        self.edit_button.setIcon(QIcon.fromTheme("document-edit"))
        self.edit_button.setText(SPREADS["edit"])
        self.edit_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.edit_button.setAutoRaise(True)
        self.edit_button.clicked.connect(self._on_edit)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(units.LARGE_SPACING)
        # A long name wraps before the button, which stays level with its first line
        title_row.addWidget(self.heading_label, 1)
        title_row.addWidget(self.reading_button, 0, Qt.AlignmentFlag.AlignTop)
        title_row.addWidget(self.edit_button, 0, Qt.AlignmentFlag.AlignTop)

        self.sections = QVBoxLayout()
        self.sections.setContentsMargins(0, 0, 0, 0)
        self.sections.setSpacing(units.SMALL_SPACING)

        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(self.sections)
        column.addStretch(1)

        self.scroll_area = QScrollArea()
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(content)

        self.diagram = LayoutDiagram()

        body = QHBoxLayout()
        body.setSpacing(units.GRID_UNIT)
        body.addWidget(self.diagram)
        body.addWidget(self.scroll_area, 1)

        margin = units.GRID_UNIT
        layout = QVBoxLayout(self)
        layout.setContentsMargins(margin, 2 * units.LARGE_SPACING, margin, units.LARGE_SPACING)
        layout.setSpacing(units.LARGE_SPACING)
        layout.addLayout(title_row)
        layout.addLayout(body, 1)

    def details(self):
        return self._details

    def show_details(self, details):
        previous, self._details = self._details, details
        self._clear_sections()
        if details is None:
            self.diagram.hide()
            return

        spread = details.spread
        self.diagram.show_marks(
            layout_marks(spread_marks(spread, card_unit_size(), numbered=True), DIAGRAM.max_fill)
        )
        self.heading_label.setText(spread.name or SPREADS["untitled"])

        if spread.description:
            self._add_section(
                SPREADS["description_title"], [_rich_text(body_html(spread.description))]
            )
        if spread.positions:
            rows = [
                widget
                for number, position in enumerate(spread.positions, start=1)
                for widget in _position_widgets(number, position)
            ]
            self._add_section(SPREADS["slots_title"], rows)
        if spread.sources:
            self._add_credits(SourceCredit(parse_credit(source)) for source in spread.sources)

        if previous is None or previous.path != details.path:
            self.scroll_area.verticalScrollBar().setValue(0)

    def _on_edit(self):
        if self._details is not None:
            self.edit_requested.emit(self._details.path)

    def _on_reading(self):
        if self._details is not None:
            self.reading_requested.emit(self._details.path)

    def section_labels(self):
        """Every label in the scrolling part, top to bottom"""
        items = (self.sections.itemAt(i).widget() for i in range(self.sections.count()))
        return [item for item in items if isinstance(item, QLabel)]

    def _add_section(self, title, widgets):
        if self.sections.count():
            self.sections.addSpacing(units.LARGE_SPACING)
        self.sections.addWidget(_section_title(title))
        for widget in widgets:
            self.sections.addWidget(widget)

    def credits(self) -> list[SourceCredit]:
        """Each source's credit, in the spread's order"""
        items = (self.sections.itemAt(i).widget() for i in range(self.sections.count()))
        return [item for item in items if isinstance(item, SourceCredit)]

    def _add_credits(self, widgets: Iterable[SourceCredit]) -> None:
        """Last, under no heading, set apart from each other"""
        for widget in widgets:
            if self.sections.count():
                self.sections.addSpacing(units.LARGE_SPACING)
            self.sections.addWidget(widget)

    def _clear_sections(self):
        while (item := self.sections.takeAt(0)) is not None:
            if item.widget() is not None:
                # Until it's deleted it would paint under the next section
                item.widget().hide()
                item.widget().deleteLater()
