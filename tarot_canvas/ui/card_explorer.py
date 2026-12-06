import os

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QDrag, QIcon, QPixmap, QStandardItem, QStandardItemModel
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from tarot_canvas.models.deck_choices import deck_choices
from tarot_canvas.models.deck_events import deck_events
from tarot_canvas.models.deck_library import DeckLibrary
from tarot_canvas.models.deck_types import Card, CardKind, Deck
from tarot_canvas.ui import typography
from tarot_canvas.ui.card_transfer import CARD_MIME, card_mime_data, copy_card_to_clipboard
from tarot_canvas.ui.card_view.card_bar import TitleButton
from tarot_canvas.ui.commands import set_tooltip_with_keys
from tarot_canvas.ui.library.decks.menu import deck_menu
from tarot_canvas.ui.strings import EXPLORER
from tarot_canvas.ui.surrogate import face_pixmap, sized


def card_row(index):
    """The row's {"type": "card", "card", "deck"} dict, or None for a group row"""
    data = index.data(Qt.ItemDataRole.UserRole) if index.isValid() else None
    return data if data and data.get("type") == "card" else None


class CardTreeModel(QStandardItemModel):
    """Card rows drag as the card payload; group rows do not drag at all."""

    def mimeTypes(self):
        return [CARD_MIME]

    def mimeData(self, indexes):
        for index in indexes:
            row = card_row(index)
            if row:
                return card_mime_data(row["card"], row["deck"])
        return None

    def flags(self, index):
        flags = super().flags(index)
        if card_row(index):
            return flags | Qt.ItemFlag.ItemIsDragEnabled
        return flags & ~Qt.ItemFlag.ItemIsDragEnabled


class CardTreeView(QTreeView):
    """Shows the card's art under the pointer while it is dragged, not the text row."""

    DRAG_HEIGHT = 120

    def startDrag(self, supported_actions):
        indexes = [index for index in self.selectedIndexes() if card_row(index)]
        mime = self.model().mimeData(indexes) if indexes else None
        if mime is None:
            return

        drag = QDrag(self)
        drag.setMimeData(mime)
        row = card_row(indexes[0])
        pixmap = self.drag_pixmap(row["card"], row.get("deck"))
        if pixmap is not None:
            drag.setPixmap(pixmap)
            size = pixmap.deviceIndependentSize()
            drag.setHotSpot(QPoint(round(size.width() / 2), round(size.height() / 2)))
        drag.exec(supported_actions, Qt.DropAction.CopyAction)

    def drag_pixmap(self, card: Card, deck: Deck | None = None) -> QPixmap | None:
        path = card.default_image()
        dpr = self.devicePixelRatioF()
        if not path and card.surrogate is not None and card.surrogate.colours:
            box = QSize(self.DRAG_HEIGHT, self.DRAG_HEIGHT)
            size = sized(box, deck.metadata.aspect_ratio if deck is not None else None)
            return face_pixmap(card.surrogate, size, dpr, radius=0)
        if not path or not os.path.exists(path):
            return None
        source = QPixmap(path)
        if source.isNull():
            return None
        pixmap = source.scaledToHeight(
            round(self.DRAG_HEIGHT * dpr), Qt.TransformationMode.SmoothTransformation
        )
        pixmap.setDevicePixelRatio(dpr)
        return pixmap


class CardExplorerPanel(QWidget):
    # Narrower than this and the deck's name elides rather than pinning the panel wide
    MIN_DECK_BUTTON_WIDTH = 80

    # Signal emitted when a card action is requested
    card_action_requested = pyqtSignal(str, object, object)  # action, card, deck
    # Signal emitted when the header's close button is clicked
    close_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_deck = None
        self.setup_ui()
        self.populate_deck_selector()
        deck_events().decks_changed.connect(self.refresh)

    def setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header label with a close button
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)

        header = QLabel(EXPLORER["title"])
        header.setMargin(5)
        typography.apply(header, typography.Role.BODY, primary=True)
        header_layout.addWidget(header, 1)

        self.close_button = QToolButton()
        self.close_button.setAutoRaise(True)
        close_icon = QIcon.fromTheme("window-close")
        if close_icon.isNull():
            self.close_button.setText("\N{MULTIPLICATION SIGN}")
        else:
            self.close_button.setIcon(close_icon)
        set_tooltip_with_keys(self.close_button, EXPLORER["hide"], "window.card_explorer")
        self.close_button.setAccessibleName(EXPLORER["hide"])
        self.close_button.clicked.connect(self.close_requested)
        header_layout.addWidget(self.close_button)

        layout.addLayout(header_layout)

        # Tree view for cards
        self.tree_view = CardTreeView()
        self.tree_view.setFrameShape(QFrame.Shape.NoFrame)
        self.tree_view.setHeaderHidden(True)
        self.tree_view.setAnimated(True)
        self.tree_view.setIndentation(15)
        self.tree_view.setEditTriggers(QTreeView.EditTrigger.NoEditTriggers)

        # Card rows drag onto a canvas
        self.tree_view.setDragEnabled(True)
        self.tree_view.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)

        # Connect signals
        self.tree_view.doubleClicked.connect(self.on_item_double_clicked)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.customContextMenuRequested.connect(self.show_card_menu)

        # Create model
        self.model = CardTreeModel()
        self.tree_view.setModel(self.model)

        layout.addWidget(self.tree_view, 1)  # 1 = stretch factor

        # The separator and deck selector
        self.deck_bar = QWidget()
        deck_bar_layout = QVBoxLayout(self.deck_bar)
        deck_bar_layout.setContentsMargins(0, 0, 0, 0)
        deck_bar_layout.setSpacing(0)

        # Add a separator line
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        deck_bar_layout.addWidget(separator)

        # Create deck selector at the bottom
        deck_layout = QHBoxLayout()
        deck_layout.setContentsMargins(5, 5, 5, 5)

        self.deck_selector = TitleButton(bold=False)
        self.deck_selector.setMinimumWidth(self.MIN_DECK_BUTTON_WIDTH)
        self.deck_selector.setMenu(
            deck_menu(self.deck_selector, on_chosen=self.choose_deck, current=self.chosen_deck)
        )
        deck_layout.addWidget(self.deck_selector, 1)  # 1 = stretch factor

        deck_bar_layout.addLayout(deck_layout)
        layout.addWidget(self.deck_bar)

        self.setMaximumWidth(300)

    def preferred_width(self):
        """Width at which the widest row in the card list fits without eliding."""
        tree = self.tree_view
        width = tree.sizeHintForColumn(0)
        width += 2 * tree.frameWidth()

        # the scrollbar is a permanent fixture
        width += tree.verticalScrollBar().sizeHint().width()
        margins = self.layout().contentsMargins()
        width += margins.left() + margins.right()

        return min(max(width, self.minimumSizeHint().width()), self.maximumWidth())

    def populate_deck_selector(self):
        """Choose again among the decks: the same folder, else the first."""
        pinned, rest = deck_choices(current=self.current_deck)
        decks = pinned + rest
        current = self.current_deck and DeckLibrary.path_key(self.current_deck.root_path)
        deck = next(
            (each for each in decks if DeckLibrary.path_key(each.root_path) == current),
            decks[0] if decks else None,
        )
        self.choose_deck(deck)

        # hide the bar if there's only one deck
        self.deck_bar.setVisible(len(decks) > 1)

    def chosen_deck(self):
        return self.current_deck

    def choose_deck(self, deck):
        self.deck_selector.set_title(deck.metadata.name if deck is not None else "")
        # The same object has the same cards, so its tree keeps what is collapsed
        if deck is not self.current_deck:
            self.current_deck = deck
            self.populate_tree()

    def populate_tree(self):
        """Populate the tree with cards from the selected deck"""
        self.model.clear()
        self.model.setHorizontalHeaderLabels([EXPLORER["header"]])

        if not self.current_deck:
            return

        # Create Major Arcana group
        major_group = QStandardItem(EXPLORER["major_arcana"])
        major_group.setData(
            {"type": "group", "group": "major_arcana", "deck": self.current_deck},
            Qt.ItemDataRole.UserRole,
        )

        # Add Major Arcana cards
        major_cards = self.current_deck.cards_of_kind(CardKind.MAJOR)
        if major_cards:  # Only add if there are cards
            for card in major_cards:
                card_item = QStandardItem(card.display_name)
                card_item.setData(
                    {"type": "card", "card": card, "deck": self.current_deck},
                    Qt.ItemDataRole.UserRole,
                )
                major_group.appendRow(card_item)

            self.model.appendRow(major_group)

        # Create suit groups
        for suit in self.current_deck.suits:
            if suit.excluded:
                continue

            suit_group = QStandardItem(suit.name)
            suit_group.setData(
                {"type": "group", "group": suit.key, "deck": self.current_deck},
                Qt.ItemDataRole.UserRole,
            )

            # Add cards for this suit
            suit_cards = self.current_deck.cards_in_suit(suit.key)
            if suit_cards:  # Only add if there are cards
                for card in suit_cards:
                    card_item = QStandardItem(card.display_name)
                    card_item.setData(
                        {"type": "card", "card": card, "deck": self.current_deck},
                        Qt.ItemDataRole.UserRole,
                    )
                    suit_group.appendRow(card_item)

                self.model.appendRow(suit_group)

        # Expand all top-level items by default
        for i in range(self.model.rowCount()):
            index = self.model.index(i, 0)
            self.tree_view.expand(index)

    def on_item_double_clicked(self, index):
        """Handle double clicks with context-sensitive actions"""
        item = self.model.itemFromIndex(index)
        data = item.data(Qt.ItemDataRole.UserRole)

        if data and data["type"] == "card":
            # Emit the action signal - main window will decide what to do based on context
            self.card_action_requested.emit("double_click", data["card"], data["deck"])

    def card_menu(self, index):
        """Open and Copy for a card row; None for a group row or empty space"""
        row = card_row(index)
        if not row:
            return None
        card, deck = row["card"], row["deck"]

        menu = QMenu(self)
        open_action = menu.addAction(QIcon.fromTheme("document-open"), EXPLORER["open_card"])
        open_action.triggered.connect(
            lambda: self.card_action_requested.emit("view_card", card, deck)
        )
        copy_action = menu.addAction(QIcon.fromTheme("edit-copy"), EXPLORER["copy_card"])
        copy_action.triggered.connect(lambda: copy_card_to_clipboard(card, deck))
        return menu

    def show_card_menu(self, pos):
        menu = self.card_menu(self.tree_view.indexAt(pos))
        if menu is not None:
            menu.exec(self.tree_view.viewport().mapToGlobal(pos))
            menu.deleteLater()

    @pyqtSlot()
    def refresh(self):
        """Refresh the deck selector, and the tree if its deck changed"""
        self.populate_deck_selector()
