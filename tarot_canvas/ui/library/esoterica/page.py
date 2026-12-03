from functools import partial

from PyQt6.QtCore import Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QMenu

from tarot_canvas.models.esoterica import get_esoterica_manager
from tarot_canvas.models.esoterica_events import esoterica_events
from tarot_canvas.models.library_curation import set_esoterica_pinned
from tarot_canvas.ui.library.cards import card_name
from tarot_canvas.ui.library.esoterica.details_pane import SourceDetailsPane, details_for
from tarot_canvas.ui.library.esoterica.model import (
    EsotericaListModel,
    IdentifierRole,
    KindRole,
    RowKind,
)
from tarot_canvas.ui.library.esoterica.row_delegate import SourceRowDelegate
from tarot_canvas.ui.library.list_page import LibraryListPage
from tarot_canvas.ui.library.roles import PinnedRole
from tarot_canvas.ui.strings import SPREADS, label_for
from tarot_canvas.ui.widgets.reorder_list import ReorderListView


class SourceListView(ReorderListView):
    """Pinned rows move among themselves; elsewhere a drop shows no indicator"""

    def dragMoveEvent(self, event):
        if self.model().accepts_drop_at(self.drop_row(event.position().toPoint())):
            super().dragMoveEvent(event)
            return
        # Without the indicator, the base clears the one drawn at the last position
        self.setDropIndicatorShown(False)
        super().dragMoveEvent(event)
        self.setDropIndicatorShown(True)
        event.ignore()


class EsotericaPage(LibraryListPage):
    """Every esoterica source the app found"""

    LIST_VIEW = SourceListView

    # A row was activated
    details_requested = pyqtSignal()
    # A covered card in the pane's grid was clicked
    card_activated = pyqtSignal(str)  # the canonical card id

    def __init__(self, manager=None, deck=None, parent=None):
        manager = manager if manager is not None else get_esoterica_manager()
        super().__init__(
            EsotericaListModel(manager), SourceRowDelegate, SourceDetailsPane(), parent
        )
        self._manager = manager
        # Only names the grid's cells
        self._deck = deck

        self.details_pane.coverage_grid.card_name = lambda card_id: card_name(self._deck, card_id)
        self.details_pane.open_card_requested.connect(self.card_activated)

        self.list_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_view.customContextMenuRequested.connect(self._on_context_menu)

        # Also how a checkbox's, a pin's or a move's own write comes back
        esoterica_events().sources_changed.connect(self.refresh)

        self._update_empty_state()

    # -- what the library asks of a page ----------------------------------

    def search_placeholder(self):
        return label_for("library.search_placeholder")

    def details_toggle_tooltip(self, is_open):
        return label_for(
            "library.details_toggle_hide" if is_open else "library.details_toggle_show"
        )

    @pyqtSlot()
    def refresh(self):
        """Rebuild the rows, keeping the selected source or file selected"""
        shown = self.details_pane.details()
        selected = self._selected_key()
        self.list_model.refresh()
        if selected is not None:
            self.select(selected)
        self._update_empty_state()
        if shown is not None:
            self._show_details(self._index_for(_key_of(shown)))

    def select(self, key):
        """Select a source by identifier, or a skipped file by path"""
        return self._select_index(self._index_for(key))

    def show_source(self, key):
        """Select a source and open its details, as activating its row does"""
        index = self._index_for(key)
        if self._select_index(index):
            self._on_activated(index)

    # -- the row menu -----------------------------------------------------

    def row_menu(self, index):
        """A source row's menu: Pin, or Move up, Move down and Unpin; None for any other row"""
        if not index.isValid() or index.data(KindRole) != RowKind.SOURCE:
            return None
        identifier = index.data(IdentifierRole)
        menu = QMenu(self)
        if not index.data(PinnedRole):
            menu.addAction(
                QIcon.fromTheme("window-pin"),
                SPREADS["pin"],
                lambda: set_esoterica_pinned(identifier, True),
            )
            return menu

        row = index.row()
        rows = self.list_model.pinned_rows()
        movable = self.list_model.can_move()
        for icon, text, step, end in (
            ("go-up", SPREADS["move_earlier"], -1, rows.start),
            ("go-down", SPREADS["move_later"], 1, rows.stop - 1),
        ):
            action = menu.addAction(QIcon.fromTheme(icon), text)
            action.triggered.connect(partial(self.list_view.step_row, row, step))
            action.setEnabled(movable and row != end)
        menu.addSeparator()
        menu.addAction(
            QIcon.fromTheme("window-unpin"),
            SPREADS["unpin"],
            lambda: set_esoterica_pinned(identifier, False),
        )
        return menu

    def _on_context_menu(self, pos):
        index = self.list_view.indexAt(pos)
        menu = self.row_menu(index)
        if menu is not None:
            menu.exec(self.list_view.viewport().mapToGlobal(pos))
            menu.deleteLater()

    # -- selection --------------------------------------------------------

    def _empty_text(self, searching):
        return label_for("library.empty_no_match" if searching else "library.empty")

    def _details_for(self, index):
        if not index.isValid():
            return None
        return details_for(index, self._manager)

    def _index_for(self, key):
        index = self.list_model.index_for_identifier(key)
        if not index.isValid():
            index = self.list_model.index_for_path(key)
        return index

    def _selected_key(self):
        index = self.list_view.currentIndex()
        if not index.isValid() or not self.list_view.selectionModel().isSelected(index):
            return None
        details = self._details_for(index)
        return None if details is None else _key_of(details)

    def _on_activated(self, index):
        if self._details_for(index) is not None:
            self._show_details(index)
            self.details_requested.emit()


def _key_of(details):
    return details.identifier if details.identifier is not None else details.path
