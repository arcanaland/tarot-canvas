import math
import os
import sys

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAction, QFontMetricsF, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QAbstractScrollArea,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QWidget,
    QWidgetAction,
)

from tarot_canvas.models import library_curation
from tarot_canvas.models.deck_choices import deck_choices
from tarot_canvas.models.deck_library import DeckLibrary
from tarot_canvas.models.deck_types import Card
from tarot_canvas.ui.commands import set_menu_text, set_tooltip_with_keys
from tarot_canvas.ui.strings import CARD_VIEW, LIBRARY
from tarot_canvas.ui.surrogate import face_pixmap, sized

# A row of the deck list: its index into compatible_decks
DeckIndexRole = Qt.ItemDataRole.UserRole


class TitleButton(QToolButton):
    """A flat, bold button that reads as a heading, eliding rather than pinning its pane wide"""

    def __init__(self, parent=None, bold=True):
        super().__init__(parent)
        self._title = ""
        self.setAutoRaise(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        if bold:
            font = self.font()
            font.setBold(True)
            self.setFont(font)

    def title(self):
        return self._title

    def set_title(self, title):
        self._title = title
        self._elide()
        self.updateGeometry()

    def _chrome_width(self):
        """Everything in the button that isn't text: margins and the menu arrow"""
        return super().sizeHint().width() - self.fontMetrics().horizontalAdvance(self.text())

    def _title_width(self):
        # Rounded up: the integer advance can be a fraction short of the real
        # width, and elidedText then cuts a title it was given exactly the room for
        # (Noto Sans 10 bold: 154 px for 154.48, so the reference deck lost "ot")
        return math.ceil(QFontMetricsF(self.font()).horizontalAdvance(self._title))

    def sizeHint(self):
        # As wide as the whole title, whatever is showing now, so it can grow back
        hint = super().sizeHint()
        hint.setWidth(self._chrome_width() + self._title_width())
        return hint

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        room = max(0, self.width() - self._chrome_width())
        if room >= self._title_width():
            text = self._title
        else:
            text = self.fontMetrics().elidedText(self._title, Qt.TextElideMode.ElideRight, room)
        self.setText(text.replace("&", "&&"))  # a deck name is not a mnemonic


class DeckBar(QWidget):
    """Which deck's art is showing, above the card.

    Only worth a row when there is a choice: the tab hides it when a single deck
    has this card. The Overview pane names the deck either way. The menu shows
    this card as each deck draws it, so a deck is chosen by its art.
    """

    MAX_BUTTON_WIDTH = 240
    # Narrower than this and the name elides rather than pinning the pane wide
    MIN_BUTTON_WIDTH = 80
    THUMBNAIL_SIZE = QSize(40, 64)
    # Taller than this many rows and the list scrolls
    MAX_VISIBLE_ROWS = 6

    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab
        # (deck, card), the pinned ones first
        self.compatible_decks = []
        self.pinned_count = 0
        self.current_index = 0

        self.deck_button = TitleButton()
        self.deck_button.setMinimumWidth(self.MIN_BUTTON_WIDTH)
        self.deck_button.setMaximumWidth(self.MAX_BUTTON_WIDTH)
        self.deck_button.setToolTip(CARD_VIEW["other_decks_tooltip"])

        # A list inside the menu, not menu items: a list draws its icons at the
        # size it is given, where a menu item's icon size is the style's to pick
        self.deck_list = QListWidget()
        self.deck_list.setIconSize(self.THUMBNAIL_SIZE)
        self.deck_list.setFrameShape(QFrame.Shape.NoFrame)
        self.deck_list.setSizeAdjustPolicy(QAbstractScrollArea.SizeAdjustPolicy.AdjustToContents)
        self.deck_list.itemClicked.connect(self.on_item_chosen)
        self.deck_list.itemActivated.connect(self.on_item_chosen)

        self.deck_menu = QMenu(self.deck_button)
        list_action = QWidgetAction(self.deck_menu)
        list_action.setDefaultWidget(self.deck_list)
        self.deck_menu.addAction(list_action)
        self.deck_menu.aboutToShow.connect(self.fill_deck_list)
        self.deck_button.setMenu(self.deck_menu)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        # Centred over the card, not the pane's leading edge
        layout.addStretch()
        layout.addWidget(self.deck_button)
        layout.addStretch()

    def has_choice(self):
        return len(self.compatible_decks) > 1

    def update_decks(self, card, current_deck):
        """List every deck that has this card, current_deck selected."""
        card_id = card.canonical_id if card else None
        pinned, rest = deck_choices(current_deck, card_id) if card_id else ([], [])

        current = DeckLibrary.path_key(current_deck.root_path)
        if not any(DeckLibrary.path_key(deck.root_path) == current for deck, _ in pinned + rest):
            # A deck opened from outside the library is still the one on screen
            pins = library_curation.deck_pins()
            (pinned if current_deck.metadata.identifier in pins else rest).insert(
                0, (current_deck, card)
            )

        self.compatible_decks = pinned + rest
        self.pinned_count = len(pinned)
        self.current_index = next(
            i
            for i, (deck, _) in enumerate(self.compatible_decks)
            if DeckLibrary.path_key(deck.root_path) == current
        )
        self.deck_button.set_title(current_deck.metadata.name)

    def fill_deck_list(self):
        """Built as the menu opens: stepping through cards shouldn't decode every deck's art"""
        self.deck_list.clear()
        for index, (deck, card) in enumerate(self.compatible_decks):
            if index == 0 and self.pinned_count:
                heading = QListWidgetItem(LIBRARY["pinned_heading"])
                heading.setFlags(Qt.ItemFlag.NoItemFlags)
                self.deck_list.addItem(heading)
            item = QListWidgetItem(self._thumbnail(card), deck.metadata.name)
            item.setToolTip(deck.metadata.name)
            item.setData(DeckIndexRole, index)
            self.deck_list.addItem(item)
            if index == self.current_index:
                self.deck_list.setCurrentItem(item)

        shown = min(self.deck_list.count(), self.MAX_VISIBLE_ROWS)
        height = sum(self.deck_list.sizeHintForRow(row) for row in range(shown))
        self.deck_list.setMaximumHeight(height + 2 * self.deck_list.frameWidth())
        self.deck_list.setFocus()

    def _thumbnail(self, card: Card) -> QIcon:
        image = card.default_image()
        if (not image or not os.path.exists(image)) and card.surrogate is not None:
            if not card.surrogate.colours:
                return QIcon()
            size = sized(self.THUMBNAIL_SIZE, self.tab.deck.metadata.aspect_ratio)
            return QIcon(face_pixmap(card.surrogate, size, self.devicePixelRatioF()))
        if not image or not os.path.exists(image):
            return QIcon()
        size = self.THUMBNAIL_SIZE * self.devicePixelRatioF()
        pixmap = QPixmap(image).scaled(
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pixmap.setDevicePixelRatio(self.devicePixelRatioF())
        return QIcon(pixmap)

    def on_item_chosen(self, item):
        index = item.data(DeckIndexRole)
        if index is None:
            return
        self.deck_menu.hide()
        self.select(index)

    def select(self, index):
        if not 0 <= index < len(self.compatible_decks):
            return
        new_deck, new_card = self.compatible_decks[index]
        if DeckLibrary.path_key(new_deck.root_path) == DeckLibrary.path_key(
            self.tab.deck.root_path
        ):
            return
        self.tab.show_card(new_card, new_deck)

    def step(self, delta):
        """The same card in the previous or next deck, wrapping"""
        if self.has_choice():
            self.select((self.current_index + delta) % len(self.compatible_decks))


class CardBar(QToolBar):
    """What to do with the card on screen."""

    # The macOS style's toolbar size is 32
    MAC_ICON_SIZE = QSize(16, 16)

    def __init__(self, tab, platform=sys.platform):
        super().__init__(tab)
        self.tab = tab

        self.setMovable(False)
        self.setFloatable(False)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        if platform == "darwin":
            self.setIconSize(self.MAC_ICON_SIZE)

        image_view = tab.image_view
        self.copy_action = self._add("edit-copy", CARD_VIEW["copy"], tab.copy_card)
        set_tooltip_with_keys(self.copy_action, CARD_VIEW["copy_tooltip"], "window.copy_card")

        # One button for the zoom state; the menu is the discoverable half of the
        # wheel, Ctrl+± and double-click. Text after a tab is only displayed.
        menu = QMenu(self)
        self.zoom_in_action = self._menu_item(menu, "zoom-in", image_view.zoom_in)
        set_menu_text(self.zoom_in_action, CARD_VIEW["zoom_in"], "window.zoom_in")
        self.zoom_out_action = self._menu_item(menu, "zoom-out", image_view.zoom_out)
        set_menu_text(self.zoom_out_action, CARD_VIEW["zoom_out"], "window.zoom_out")
        menu.addSeparator()
        self.fit_action = self._menu_item(menu, "zoom-fit-best", image_view.reset_to_fit)
        set_menu_text(self.fit_action, CARD_VIEW["fit"], "window.reset_zoom")
        self.native_action = self._menu_item(menu, "zoom-original", image_view.zoom_to_native)
        self.native_action.setText(CARD_VIEW["actual_size"])
        self.zoom_button = QToolButton()
        self.zoom_button.setMenu(menu)
        self.zoom_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.zoom_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.zoom_button.setToolTip(CARD_VIEW["zoom"])
        # As wide as the widest label, so the bar doesn't shift as the zoom changes
        self.zoom_button.setText("400%")
        self.zoom_button.setMinimumWidth(self.zoom_button.sizeHint().width())
        self.addWidget(self.zoom_button)

        # Says the face on screen is a palette, not the art
        self.surrogate_label = QLabel(CARD_VIEW["surrogate_face"])
        self.surrogate_action = self.addWidget(self.surrogate_label)
        self.surrogate_action.setVisible(False)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.addWidget(spacer)

        self.fullscreen_action = self._add(
            "view-fullscreen", CARD_VIEW["fullscreen"], tab.request_fullscreen_toggle
        )
        set_tooltip_with_keys(
            self.fullscreen_action, CARD_VIEW["fullscreen"], "card_image.fullscreen"
        )
        self.fullscreen_action.setCheckable(True)
        self.info_pane_action = self._add(
            "sidebar-collapse-right", CARD_VIEW["details"], tab.toggle_info_pane
        )
        set_tooltip_with_keys(
            self.info_pane_action, CARD_VIEW["hide_details"], "card_image.toggle_details"
        )

        image_view.zoom_changed.connect(self.sync_zoom)
        self.sync_zoom()

    def _add(self, icon_name, text, slot):
        """An icon-only action; text is what shows when the theme has no such icon."""
        action = QAction(QIcon.fromTheme(icon_name), text, self)
        action.triggered.connect(slot)
        self.addAction(action)
        return action

    def _menu_item(self, menu, icon_name, slot):
        action = menu.addAction(QIcon.fromTheme(icon_name), "")
        action.triggered.connect(slot)
        return action

    # -- state the tab owns ------------------------------------------------

    def sync_surrogate(self, shown: bool) -> None:
        self.surrogate_action.setVisible(shown)

    def sync_zoom(self):
        view = self.tab.image_view
        if not view.is_zoomable():
            self.zoom_button.setText(CARD_VIEW["fit"])
            self.zoom_button.setEnabled(False)
            return
        self.zoom_button.setEnabled(True)
        at_fit = view.is_at_fit()
        percent = round(100 * view.current_scale() / view.native_scale())
        self.zoom_button.setText(CARD_VIEW["fit"] if at_fit else f"{percent}%")
        self.zoom_out_action.setEnabled(not at_fit)
        self.fit_action.setEnabled(not at_fit)
        self.zoom_in_action.setEnabled(view.current_scale() < view.max_scale())

    def sync_fullscreen(self, full):
        self.fullscreen_action.setChecked(full)

    def sync_info_pane(self, is_open):
        """Say what the next press will do"""
        if is_open:
            self.info_pane_action.setIcon(QIcon.fromTheme("sidebar-collapse-right"))
            set_tooltip_with_keys(
                self.info_pane_action, CARD_VIEW["hide_details"], "card_image.toggle_details"
            )
        else:
            self.info_pane_action.setIcon(QIcon.fromTheme("sidebar-expand-right"))
            set_tooltip_with_keys(
                self.info_pane_action, CARD_VIEW["show_details"], "card_image.toggle_details"
            )
