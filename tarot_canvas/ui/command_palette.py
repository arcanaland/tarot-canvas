from dataclasses import dataclass

from PyQt6.QtCore import QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
)

from tarot_canvas.models.card_search import CardTerms, Query
from tarot_canvas.models.deck_library import deck_library
from tarot_canvas.models.deck_types import CardKind
from tarot_canvas.ui import typography
from tarot_canvas.ui.covers.cache import CoverCache
from tarot_canvas.ui.strings import PALETTE
from tarot_canvas.ui.surrogate import face_pixmap

THUMBNAIL_SIZE = QSize(25, 40)
CARD_ROW_HEIGHT = 60
ROW_MARGIN = 5
TRAILING_SPACING = 12
FAINT_ALPHA = 0.6
# A row's card and deck, and what it draws
CARD_ROLE = Qt.ItemDataRole.UserRole
ROW_ROLE = Qt.ItemDataRole.UserRole + 1

# Shared by every palette, so reopening one decodes nothing
_THUMBNAILS = CoverCache(capacity=128)


@dataclass(frozen=True)
class Row:
    """What a row shows: a card's art, its name over its kind and deck, and what Enter does"""

    card: object
    title: str
    subtitle: str
    hint: str


def card_row(card, deck, hint):
    if card.kind is CardKind.MINOR:
        kind = f"{(card.suit_key or '').title()} {(card.rank_key or '').title()}"
    else:
        kind = card.kind.value.replace("_", " ").title()
    return Row(card, card.display_name, f"{kind} - {deck.metadata.name}", hint)


class RowDelegate(QStyledItemDelegate):
    """Paints a Row; a card's art is decoded only once its row is painted"""

    def sizeHint(self, option, index):
        return QSize(0, CARD_ROW_HEIGHT)

    def paint(self, painter, option, index):
        row = index.data(ROW_ROLE)
        widget = option.widget
        style = widget.style() if widget else QApplication.style()
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, widget)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        palette = option.palette
        ink = palette.highlightedText().color() if selected else palette.text().color()
        faint = QColor(ink)
        faint.setAlphaF(FAINT_ALPHA)

        painter.save()
        rect = option.rect.adjusted(ROW_MARGIN, ROW_MARGIN, -ROW_MARGIN, -ROW_MARGIN)
        lead = QRect(rect.left(), rect.top(), THUMBNAIL_SIZE.width(), rect.height())
        ratio = widget.devicePixelRatioF() if widget else 1.0
        pixmap = _THUMBNAILS.get(row.card.default_image(), THUMBNAIL_SIZE, ratio)
        surrogate = row.card.surrogate
        if pixmap is None and not row.card.default_image() and surrogate and surrogate.colours:
            pixmap = face_pixmap(surrogate, THUMBNAIL_SIZE, ratio, radius=0)
        if pixmap is not None:
            target = QRect(QPoint(), pixmap.deviceIndependentSize().toSize())
            target.moveCenter(lead.center())
            painter.drawPixmap(target, pixmap)

        small = typography.font(typography.Role.SMALL)
        painter.setFont(small)
        painter.setPen(faint)
        width = QFontMetrics(small).horizontalAdvance(row.hint)
        hint = QRect(rect.right() - width, rect.top(), width, rect.height())
        painter.drawText(
            hint, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, row.hint
        )

        text = QRect(lead.right() + TRAILING_SPACING, rect.top(), 0, rect.height())
        text.setRight(hint.left() - TRAILING_SPACING)
        title_rect, subtitle_rect = QRect(text), QRect(text)
        title_rect.setBottom(text.center().y())
        subtitle_rect.setTop(text.center().y())
        painter.drawText(subtitle_rect, Qt.AlignmentFlag.AlignTop, row.subtitle)
        title_font = QFont(option.font)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(ink)
        elided = QFontMetrics(title_font).elidedText(
            row.title, Qt.TextElideMode.ElideRight, title_rect.width()
        )
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignBottom, elided)
        painter.restore()


class ResultItem(QListWidgetItem):
    """A row that sorts by search tier, then by deck order"""

    def __init__(self, terms, position):
        super().__init__()
        self.terms = terms
        self.position = position
        self.order = (False, 0, position)

    def rank(self, query):
        """Where the row sorts for a query; first, whether it misses"""
        tier = self.terms.tier(query)
        return (tier is None, tier or 0, self.position)

    def __lt__(self, other):
        return self.order < other.order


class CommandPalette(QDialog):
    card_selected = pyqtSignal(object, object)  # Card, Deck

    def __init__(self, parent=None, active_tab_type=None):
        super().__init__(parent)
        self.setWindowTitle(PALETTE["title"])
        self.setMinimumWidth(500)
        self.setMinimumHeight(400)

        # Store active tab type to determine behavior
        self.active_tab_type = active_tab_type

        # Remove window decorations for a cleaner look
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)

        self.setup_ui()
        self.load_cards()
        self.filter_results()

        # Escape closes the dialog
        self.escape_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self.escape_shortcut.activated.connect(self.close)

    def setup_ui(self):
        layout = QVBoxLayout(self)

        # Search input
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(PALETTE["search"])
        self.search_input.textChanged.connect(self.filter_results)
        layout.addWidget(self.search_input)

        # Context indicator
        action_text = (
            PALETTE["add_to_canvas"]
            if self.active_tab_type == "canvas"
            else PALETTE["open_card_view"]
        )
        context_label = QLabel(PALETTE["hint"].format(action=action_text))
        context_label.setStyleSheet("color: #666; font-style: italic;")
        context_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(context_label)

        # Results list
        self.results_list = QListWidget()
        self.results_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.results_list.setItemDelegate(RowDelegate(self.results_list))
        self.results_list.itemActivated.connect(self.on_item_activated)
        layout.addWidget(self.results_list)

        # Set focus to search input
        self.search_input.setFocus()

    def load_cards(self):
        """The reference deck's cards, in deck order"""
        reference = deck_library.reference()
        self.cards = [(card, reference) for card in reference.cards] if reference else []
        self.build_results()

    def build_results(self):
        """One row per card; filtering hides rows rather than rebuilding them"""
        hint = PALETTE["add_to_canvas"] if self.active_tab_type == "canvas" else PALETTE["open"]
        for position, (card, deck) in enumerate(self.cards):
            item = ResultItem(CardTerms(card, deck.metadata.name), position)
            item.setData(CARD_ROLE, (card, deck))
            item.setData(ROW_ROLE, card_row(card, deck, hint))
            self.results_list.addItem(item)

    def visible_rows(self):
        return [
            row
            for row in range(self.results_list.count())
            if not self.results_list.isRowHidden(row)
        ]

    def select_first_visible(self):
        rows = self.visible_rows()
        self.results_list.setCurrentRow(rows[0] if rows else -1)

    def filter_results(self):
        """Hide the cards that don't match, and rank the rest best first"""
        query = Query(self.search_input.text())

        items = [self.results_list.item(row) for row in range(self.results_list.count())]
        for item in items:
            item.order = item.rank(query)

        self.results_list.sortItems()
        for item in items:
            item.setHidden(item.order[0])

        self.select_first_visible()

    def step_selection(self, step):
        """Move the selection by one visible row, wrapping at either end"""
        rows = self.visible_rows()
        if not rows:
            return
        current = self.results_list.currentRow()
        if current not in rows:
            self.results_list.setCurrentRow(rows[0])
            return
        self.results_list.setCurrentRow(rows[(rows.index(current) + step) % len(rows)])

    def on_item_activated(self, item):
        """Handle item activation (double-click or Enter key)"""
        self.card_selected.emit(*item.data(CARD_ROLE))
        self.accept()

    def keyPressEvent(self, event):
        """Handle key press events"""
        if event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
            # If an item is selected, activate it
            current_item = self.results_list.currentItem()
            if current_item and not current_item.isHidden():
                self.on_item_activated(current_item)
        elif event.key() == Qt.Key.Key_Up:
            # Handle up key when in search input
            if self.search_input.hasFocus() and self.visible_rows():
                self.step_selection(-1)
                event.accept()
                return
        elif event.key() == Qt.Key.Key_Down:
            # Handle down key when in search input
            if self.search_input.hasFocus() and self.visible_rows():
                self.step_selection(1)
                event.accept()
                return

        # Pass unhandled events to parent
        super().keyPressEvent(event)
