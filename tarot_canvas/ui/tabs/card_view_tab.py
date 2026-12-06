import os
import platform
import random
from functools import partial

from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QIcon, QKeySequence, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from tarot_canvas.models.deck_events import deck_events
from tarot_canvas.models.deck_library import deck_library
from tarot_canvas.settings import READING_TEXT_SCALE_DEFAULT, READING_TEXT_SCALE_STEPS
from tarot_canvas.ui import commands, typography
from tarot_canvas.ui.card_colours import card_colour
from tarot_canvas.ui.card_transfer import copy_card_to_clipboard
from tarot_canvas.ui.card_view.card_bar import CardBar, DeckBar
from tarot_canvas.ui.card_view.color_dot import ColorDot
from tarot_canvas.ui.card_view.esoterica_tab import EsotericaTab
from tarot_canvas.ui.card_view.notes_tab import NotesTab
from tarot_canvas.ui.card_view.overview_tab import OverviewTab
from tarot_canvas.ui.commands import Scope, set_tooltip_with_keys
from tarot_canvas.ui.strings import CARD_VIEW
from tarot_canvas.ui.surrogate import face_pixmap, sized
from tarot_canvas.ui.tabs.base_tab import BaseTab
from tarot_canvas.ui.widgets.overlay_button import OverlayButton
from tarot_canvas.ui.widgets.toast import Toast
from tarot_canvas.ui.widgets.zoomable_image_view import ZoomableImageView

# The box a surrogate face is drawn in before the view fits it
SURROGATE_FACE_SIZE = QSize(1200, 1200)


class CardViewTab(BaseTab):
    # Signal to notify the main window that we want to navigate
    navigation_requested = pyqtSignal(str, object)
    # A linked identifier, for the main window to open
    identifier_activated = pyqtSignal(str)

    # Define color mapping for card types and suits
    # Smallest the image pane may become.
    MIN_IMAGE_PANE_WIDTH = 120

    def __init__(self, card=None, deck=None, parent=None, show_notes=False):
        super().__init__(parent)
        # The library's notes list opens a card to read what is written on it
        self._show_notes = show_notes
        self.card = card
        self.deck = deck or deck_library.reference()
        self.deck_library = deck_library
        self.id = f"card_{id(self)}"
        # How wide to bring the info pane back when it is toggled open
        self._info_pane_width = 0

        if card is None and self.deck:
            self.card = self.deck.random_card()

        # Set the tab name to the card name when it's created
        self.tab_name = self.card.display_name if self.card else CARD_VIEW["tab_fallback"]

        self.setup_ui()

    def setup_ui(self):
        """Set up the card view tab UI"""
        main_layout = QVBoxLayout()

        if not self.deck or not self.card:
            self.layout.addWidget(QLabel(CARD_VIEW["no_card"]))
            return

        self.splitter = splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left side - card image
        self.image_container = QWidget()
        image_layout = QVBoxLayout(self.image_container)
        image_layout.setContentsMargins(5, 5, 5, 5)

        self.image_view = ZoomableImageView(self)
        image_layout.addWidget(self.image_view, 1)

        self.exit_fullscreen_button = OverlayButton(
            self.image_view,
            "view-restore",
            "⛶",
            CARD_VIEW["leave_fullscreen"],
            self.request_fullscreen_toggle,
            row=0,
        )

        self.info_pane_button = OverlayButton(
            self.image_view,
            "sidebar-expand-right",
            "<",
            "",
            self.toggle_info_pane,
            row=1,
        )
        set_tooltip_with_keys(
            self.info_pane_button, CARD_VIEW["show_details"], "card_image.toggle_details"
        )
        self.toast = Toast(self.image_view)

        # Which deck above the card, what to do with it below
        self.deck_bar = DeckBar(self)
        image_layout.insertWidget(0, self.deck_bar)

        self.card_bar = CardBar(self)
        self.bar_seam = QFrame()
        self.bar_seam.setFrameShape(QFrame.Shape.HLine)
        self.bar_seam.setFrameShadow(QFrame.Shadow.Sunken)
        image_layout.addWidget(self.bar_seam)
        image_layout.addWidget(self.card_bar)

        self.image_container.setMinimumWidth(self.MIN_IMAGE_PANE_WIDTH)

        self.load_image()

        self.deck_bar.update_decks(self.card, self.deck)
        self.sync_deck_bar()
        # A slot, so Qt drops the app-wide connection when the tab is deleted
        deck_events().decks_changed.connect(self.on_decks_changed)

        self.setup_key_bindings()

        splitter.addWidget(self.image_container)

        # Right side - tabbed card information
        info_widget = QWidget()
        # A click anywhere in the details takes the keyboard off the art, so the zoom keys
        # zoom the text there and not the image
        info_widget.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        info_layout = QHBoxLayout(info_widget)
        info_layout.setContentsMargins(0, 0, 0, 0)

        # A line the splitter handle sits
        # alone a draggable one.
        self.pane_seam = QFrame()
        self.pane_seam.setFrameShape(QFrame.Shape.VLine)
        self.pane_seam.setFrameShadow(QFrame.Shadow.Sunken)
        info_layout.addWidget(self.pane_seam)

        self.info_tabs = QTabWidget()

        # East on the normal view, but North for fullscreen
        self.info_tabs.setTabPosition(QTabWidget.TabPosition.East)

        # looks weird on macOS if it's East and not doc mode
        if platform.system() == "Darwin":
            self.info_tabs.setDocumentMode(True)

        # Tab 1: Overview
        self.overview_tab = OverviewTab(self.card, self.deck, self)
        self.info_tabs.addTab(self.overview_tab, CARD_VIEW["tab_overview"])

        # Tab 2: Esoterica
        self.esoterica_tab = EsotericaTab(self.card, self.deck, self)
        self.esoterica_tab.source_activated.connect(self.identifier_activated)
        self.info_tabs.addTab(self.esoterica_tab, CARD_VIEW["tab_esoterica"])

        # Tab 3: Notes
        self.notes_tab = NotesTab(self)
        self.info_tabs.addTab(self.notes_tab, CARD_VIEW["tab_notes"])
        self.notes_tab.list_view.selectionModel().currentChanged.connect(self.edit_state_changed)

        # Raising another tab of this card is leaving the editor, and leaving the
        # editor saves
        self.info_tabs.currentChanged.connect(self.on_info_tab_changed)

        # Load the notes for this card
        self.notes_tab.load_card_notes(self.card)
        # The Overview reads its sibling's index, which only exists after that call
        self.overview_tab.refresh_notes()

        if self._show_notes:
            self.show_notes_tab()

        # Add the tabbed widget to the info layout
        info_layout.addWidget(self.info_tabs)

        splitter.addWidget(info_widget)

        # Set initial splitter sizes, and keep that 40/60 split as the window resizes
        splitter.setSizes([int(self.width() * 0.4), int(self.width() * 0.6)])
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 6)
        splitter.splitterMoved.connect(self.sync_info_pane_button)
        self.sync_info_pane_button()

        # Add splitter to main layout
        main_layout.addWidget(splitter)

        # Set the main layout
        self.layout.addLayout(main_layout)

    def show_info_tab(self, index):
        """Raise the info tab at this position, opening the pane to show it"""
        if not 0 <= index < self.info_tabs.count():
            return
        if not self.info_pane_is_open():
            self.toggle_info_pane()
        self.info_tabs.setCurrentIndex(index)

    def show_notes_tab(self):
        """Raise the Notes tab, whichever position it sits in."""
        self.info_tabs.setCurrentWidget(self.notes_tab)

    def show_esoterica_tab(self):
        """Raise the Esoterica tab, whichever position it sits in."""
        self.info_tabs.setCurrentWidget(self.esoterica_tab)

    def open_note(self, file_path):
        """Open one of this card's notes where notes are edited, which is the Notes tab."""
        self.show_notes_tab()
        self.notes_tab.open_note_path(file_path)

    def on_info_tab_changed(self, _index):
        self.notes_tab.save_if_modified()

    def flush_pending_edits(self):
        """This card's tab is no longer the visible one; the open note is written."""
        self.notes_tab.save_if_modified()

    def about_to_close(self):
        self.notes_tab.save_if_modified()
        # Its Undo goes with the tab
        self.notes_tab.commit_pending_delete()

    def load_image(self) -> None:
        """Load the card image into the zoomable view, or its surrogate, held at fit"""
        image = self.card.default_image() if self.card else None
        surrogate = self.card.surrogate if self.card else None
        if image and os.path.exists(image):
            self.image_view.set_pixmap(QPixmap(image))
        elif surrogate is not None and surrogate.colours:
            size = sized(SURROGATE_FACE_SIZE, self.deck.metadata.aspect_ratio)
            self.image_view.set_pixmap(face_pixmap(surrogate, size, 1.0, radius=0), zoomable=False)
        else:
            self.image_view.set_message(CARD_VIEW["no_image"])
        self.card_bar.sync_surrogate(self.shows_surrogate())

    def shows_surrogate(self) -> bool:
        return self.image_view.has_image() and not self.image_view.is_zoomable()

    def setup_key_bindings(self):
        """Keys on the whole tab, then the ones only the art takes. The zoom keys are the
        image view's own while it has focus, and zoom reading text elsewhere"""
        commands.bind(
            self,
            Scope.CARD,
            {
                "card.toggle_details": self.toggle_info_pane,
                "card.cancel": self.on_escape_pressed,
                **{f"card.view_{n}": partial(self.show_info_tab, n - 1) for n in range(1, 4)},
            },
        )

        # Only while the art has focus, so typing in the details pane is left alone
        commands.bind(
            self.image_view,
            Scope.CARD_IMAGE,
            {
                "card_image.fullscreen": self.request_fullscreen_toggle,
                "card_image.toggle_details": self.toggle_info_pane,
                "card_image.previous": partial(self.go, "previous"),
                "card_image.next": partial(self.go, "next"),
                "card_image.first": partial(self.go, "first"),
                "card_image.last": partial(self.go, "last"),
                "card_image.previous_deck": partial(self.go, "previous_deck"),
                "card_image.next_deck": partial(self.go, "next_deck"),
                "card_image.random": partial(self.go, "random"),
            },
        )

        # Left and Right pan a zoomed card, so the view decides
        self.image_view.step_requested.connect(self.step_card)

    def on_escape_pressed(self):
        """Leave fullscreen if in it, otherwise put the card back at fit"""
        if self.is_fullscreen():
            self.request_fullscreen_toggle()
            return
        self.image_view.reset_to_fit()

    def fullscreen_focus_widget(self):
        return self.image_view

    def supports_fullscreen(self):
        return self.card is not None and self.deck is not None

    def event(self, event):
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.matches(QKeySequence.StandardKey.Copy)
            and isinstance(QApplication.focusWidget(), QLabel)
            and QApplication.focusWidget().hasSelectedText()
        ):
            event.accept()
            return True
        return super().event(event)

    def can_copy_card(self):
        return self.card is not None and self.deck is not None

    def copy_card(self):
        if not self.can_copy_card():
            return
        copy_card_to_clipboard(self.card, self.deck)
        self.toast.show_message(CARD_VIEW["copied"].format(name=self.card.display_name))

    def can_delete(self):
        """Only while the Notes list has focus, as its own Delete did"""
        view = self.notes_tab.list_view
        focus = QApplication.focusWidget()
        in_list = focus is not None and (focus is view or view.isAncestorOf(focus))
        return in_list and self.notes_tab.path_at(view.currentIndex()) is not None

    def delete(self):
        self.notes_tab.delete_target()

    def enter_fullscreen(self):
        state = (
            self.splitter.sizes(),
            self.card_bar.isVisibleTo(self),
            (
                self.info_tabs.tabPosition(),
                self.info_tabs.documentMode(),
                self.info_tabs.tabBar().expanding(),
            ),
        )

        # Bring the pane back at the width it had, if it is asked for again
        self._info_pane_width = state[0][1] or self._info_pane_width
        self.deck_bar.setVisible(False)
        self.card_bar.setVisible(False)
        self.bar_seam.setVisible(False)
        self.splitter.setSizes([sum(state[0]), 0])

        # horizontal tabs
        self.info_tabs.setTabPosition(QTabWidget.TabPosition.North)
        self.info_tabs.setDocumentMode(True)
        self.info_tabs.tabBar().setExpanding(True)

        return state

    def exit_fullscreen(self, state):
        sizes, bar_visible, tab_style = state
        self.card_bar.setVisible(bar_visible)
        self.bar_seam.setVisible(bar_visible)
        # The card may have changed underneath, and with it the decks that have it
        self.sync_deck_bar()
        self.splitter.setSizes(sizes)
        position, document_mode, expanding = tab_style

        # switch tabs back to vertical
        self.info_tabs.setTabPosition(position)
        self.info_tabs.setDocumentMode(document_mode)
        self.info_tabs.tabBar().setExpanding(expanding)

    def info_pane_is_open(self):
        return self.splitter.sizes()[1] > 0

    def toggle_info_pane(self):
        """Show or hide the card details beside the artwork."""
        sizes = self.splitter.sizes()
        total = sum(sizes)

        if self.info_pane_is_open():
            self._info_pane_width = sizes[1]
            self.splitter.setSizes([total, 0])
        else:
            width = self._info_pane_width or int(total * 0.4)
            self.splitter.setSizes([max(self.MIN_IMAGE_PANE_WIDTH, total - width), width])

        self.sync_info_pane_button()

    def sync_info_pane_button(self):
        """Keep the button saying what the next press will do"""
        self.card_bar.sync_info_pane(self.info_pane_is_open())
        if self.info_pane_is_open():
            self.info_pane_button.set_icon("sidebar-collapse-right", ">")
            set_tooltip_with_keys(
                self.info_pane_button, CARD_VIEW["hide_details"], "card_image.toggle_details"
            )
        else:
            self.info_pane_button.set_icon("sidebar-expand-right", "<")
            set_tooltip_with_keys(
                self.info_pane_button, CARD_VIEW["show_details"], "card_image.toggle_details"
            )

    def on_fullscreen_changed(self):
        full = self.is_fullscreen()
        self.exit_fullscreen_button.setVisible(full)
        self.info_pane_button.setVisible(full)
        self.card_bar.sync_fullscreen(full)
        self.sync_info_pane_button()
        if full:
            self.toast.show_message(CARD_VIEW["exit_fullscreen_hint"])
        else:
            self.toast.dismiss()

    def tab_title(self):
        return self.card.display_name if self.card else CARD_VIEW["tab_fallback"]

    def tab_icon(self):
        return ColorDot(card_colour(self.card)) if self.card else QIcon()

    def show_card(self, card, deck=None):
        """Put card on screen in this tab from deck or the one already showing"""
        # Batch the repaint
        self.setUpdatesEnabled(False)
        try:
            self.deck = deck or self.deck
            self.card = card
            self.tab_name = card.display_name

            self.load_image()
            self.overview_tab.update_card_info(card, self.deck)
            self.notes_tab.load_card_notes(card)
            # update_card_info ran against the outgoing card's index
            self.overview_tab.refresh_notes()
            if hasattr(self.esoterica_tab, "update_card_info"):
                self.esoterica_tab.update_card_info(card, self.deck)
            self.tab_label_changed.emit()

            self.deck_bar.update_decks(card, self.deck)
            self.sync_deck_bar()
        finally:
            self.setUpdatesEnabled(True)

    def sync_deck_bar(self):
        """A deck picker with one deck in it is dead space"""
        self.deck_bar.setVisible(self.deck_bar.has_choice() and not self.is_fullscreen())

    @pyqtSlot()
    def on_decks_changed(self):
        """A deck installed: list again the decks that have this card, for the bar and Go"""
        if self.card is None or self.deck is None:
            return
        self.deck_bar.update_decks(self.card, self.deck)
        self.sync_deck_bar()

    # -- zoom --------------------------------------------------------------

    def zoom_art(self):
        """The art while it has the keyboard; otherwise the zoom is the reading text's"""
        if self.window().focusWidget() is self.image_view:
            return self.image_view
        return None

    def can_zoom(self, how):
        art = self.zoom_art()
        if art is not None:
            return art.can_zoom_in() if how == "in" else not art.is_at_fit()
        scale = typography.reading_scale()
        steps = READING_TEXT_SCALE_STEPS
        return {
            "in": scale < steps[-1],
            "out": scale > steps[0],
            "reset": scale != READING_TEXT_SCALE_DEFAULT,
        }[how]

    def zoom(self, how):
        art = self.zoom_art()
        if art is not None:
            {"in": art.zoom_in, "out": art.zoom_out, "reset": art.reset_to_fit}[how]()
        else:
            {"in": typography.zoom_in, "out": typography.zoom_out, "reset": typography.reset_zoom}[
                how
            ]()

    # -- moving through the deck -------------------------------------------

    def can_go(self, where):
        if self.card is None or self.deck is None:
            return False
        cards = self.deck.cards
        index = self._card_index(cards)
        if where in ("previous", "first"):
            return index is not None and index > 0
        if where in ("next", "last"):
            return index is not None and index < len(cards) - 1
        if where == "random":
            return len(cards) > 1
        if where in ("previous_deck", "next_deck"):
            return self.deck_bar.has_choice()
        return False

    def go(self, where):
        moves = {
            "previous": partial(self.step_card, -1),
            "next": partial(self.step_card, 1),
            "first": partial(self.show_card_at, 0),
            "last": partial(self.show_card_at, -1),
            "random": self.draw_card,
            "previous_deck": partial(self.deck_bar.step, -1),
            "next_deck": partial(self.deck_bar.step, 1),
        }
        moves[where]()

    def _card_index(self, cards):
        card_id = self.card.canonical_id
        return next((i for i, c in enumerate(cards) if c.canonical_id == card_id), None)

    def step_card(self, delta):
        """The previous or next card in the deck's order; nothing past either end"""
        cards = self.deck.cards
        index = self._card_index(cards)
        if index is not None and 0 <= index + delta < len(cards):
            self.show_card(cards[index + delta])

    def show_card_at(self, index):
        """The card at index in the deck's order; negative counts from the end"""
        cards = self.deck.cards
        if cards and cards[index].canonical_id != self.card.canonical_id:
            self.show_card(cards[index])

    def draw_card(self):
        """Any other card from this deck, the card view's Summon Card"""
        card_id = self.card.canonical_id
        others = [c for c in self.deck.cards if c.canonical_id != card_id]
        if others:
            self.show_card(random.choice(others))
