"""A credit: what a work is called, and who made it"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPalette, QResizeEvent
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from tarot_canvas.ui import typography, units
from tarot_canvas.ui.passage_metrics import TITLE_TO_AUTHOR
from tarot_canvas.ui.widgets.pane_text import pane_text


def byline_row(byline: QLabel, *icons: QWidget) -> QHBoxLayout:
    """The byline with the icons just after it"""
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(units.SMALL_SPACING)
    row.addWidget(byline)
    for icon in icons:
        row.addWidget(icon)
    row.addStretch(1)
    return row


# Between an author and their work, as between an owner and a repository
OWNER_SEPARATOR = " /"


class CreditPair(QWidget):
    """A title and its author: the title a label the caller made, with any icons just after it,
    and the author, when there is one, small and muted.

    Stacked, the author is under the title, as the HIG's title and subtitle. As a breadcrumb,
    the author leads the title's line, `Author / Title`, and the title moves onto a line of its
    own under the author only when the line is too narrow for both.
    """

    def __init__(
        self,
        title: QLabel,
        author: str | None,
        *beside: QWidget,
        reading: bool = False,
        breadcrumb: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.title = title
        self.author: QLabel | None = None
        if author:
            text = f"{author}{OWNER_SEPARATOR}" if breadcrumb else author
            self.author = typography.apply(pane_text(text), typography.Role.SMALL, reading=reading)
            self.author.setForegroundRole(QPalette.ColorRole.PlaceholderText)
            # Read as the name, not as "slash"
            self.author.setAccessibleName(author)

        self._breadcrumb = breadcrumb and self.author is not None
        if self._breadcrumb:
            self._grid = QGridLayout(self)
            self._grid.setContentsMargins(0, 0, 0, 0)
            self._grid.setHorizontalSpacing(units.SMALL_SPACING)
            self._grid.setVerticalSpacing(TITLE_TO_AUTHOR)
            self._grid.setColumnStretch(1, 1)
            self._title_row = byline_row(title, *beside)
            # One line, so its width is its name's
            self.author.setWordWrap(False)
            self._beside = False
            self._place(beside=True)
            return

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(TITLE_TO_AUTHOR)
        if beside:
            column.addLayout(byline_row(title, *beside))
        else:
            # Alone, a wrapping title takes the whole width rather than its guess at one
            column.addWidget(title)
        if self.author is not None:
            column.addWidget(self.author)

    def title_beside(self) -> bool:
        """Whether a breadcrumb's title is on its author's line"""
        return self._breadcrumb and self._beside

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._breadcrumb:
            needed = (
                self.author.fontMetrics().horizontalAdvance(self.author.text())
                + units.SMALL_SPACING
                + self._title_row.sizeHint().width()
            )
            self._place(beside=needed <= event.size().width())

    def _place(self, beside: bool) -> None:
        if beside == self._beside:
            return
        self._beside = beside
        self._grid.removeWidget(self.author)
        self._grid.removeItem(self._title_row)
        if beside:
            self._grid.addWidget(self.author, 0, 0, Qt.AlignmentFlag.AlignVCenter)
            self._grid.addLayout(self._title_row, 0, 1)
        else:
            self._grid.addWidget(self.author, 0, 0, 1, 2)
            self._grid.addLayout(self._title_row, 1, 0, 1, 2)
