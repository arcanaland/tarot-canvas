"""A list model over the loaded decks, then the catalog's decks not yet installed"""

from collections.abc import Iterable

from PyQt6.QtCore import (
    QAbstractListModel,
    QLocale,
    QModelIndex,
    QObject,
    QSortFilterProxyModel,
    Qt,
    pyqtSlot,
)

from tarot_canvas.models import library_curation
from tarot_canvas.models.catalog import CatalogEntry, available_entries
from tarot_canvas.models.deck_types import CardKind, Deck
from tarot_canvas.models.deck_writer import BACK
from tarot_canvas.settings import get_recent_decks
from tarot_canvas.ui.catalog.client import deck_catalog
from tarot_canvas.ui.catalog.downloads import DeckState, deck_downloads
from tarot_canvas.ui.library.decks.deck_metadata import pattern_label
from tarot_canvas.ui.library.roles import (
    SORT_COUNT,
    SORT_NAME,
    CoverPathRole,
    SectionRole,
    SubtitleRole,
)
from tarot_canvas.ui.strings import DECK_VIEW, LIBRARY, SPREADS, failure_text

DeckRole = Qt.ItemDataRole.UserRole + 1
AuthorRole = Qt.ItemDataRole.UserRole + 4
CardCountRole = Qt.ItemDataRole.UserRole + 5
DeckPathRole = Qt.ItemDataRole.UserRole + 6
SearchRole = Qt.ItemDataRole.UserRole + 7
StateRole = Qt.ItemDataRole.UserRole + 8
ProgressRole = Qt.ItemDataRole.UserRole + 9
EntryRole = Qt.ItemDataRole.UserRole + 10
HandmadeRole = Qt.ItemDataRole.UserRole + 11  # made in this app
ShelfRole = Qt.ItemDataRole.UserRole + 12  # a cover's, or the one a heading heads
ExpandedRole = Qt.ItemDataRole.UserRole + 13  # on a heading that folds, whether it is open
MajorsOnlyRole = Qt.ItemDataRole.UserRole + 14  # an installed deck of major arcana alone

# The grid's order, under every sort
PINNED_SHELF, DECKS_SHELF, AVAILABLE_SHELF, HIDDEN_SHELF = range(4)

SORT_AUTHOR = "author"
SORT_RECENT = "recent"


def deck_cover_path(deck):
    """The Fool if the deck has one, else any major arcana card with art."""
    major_arcana = deck.cards_of_kind(CardKind.MAJOR)
    for card in major_arcana:
        if card.position == 0 and card.default_image():
            return card.default_image()
    for card in major_arcana:
        if card.default_image():
            return card.default_image()
    return None


def deck_author(deck):
    return deck.metadata.artist or LIBRARY["unknown_author"]


def is_majors_only(deck):
    return bool(deck.cards_of_kind(CardKind.MAJOR)) and not deck.cards_of_kind(CardKind.MINOR)


def empty_cards(deck):
    """The deck's cards with no image, in deck order"""
    return [card for card in deck.cards if not card.default_image()]


def back_image(deck):
    """The classic back's image, or None"""
    return deck.get_card_backs()[0].get("classic")


def fill_progress(deck):
    """(placed, expected) for a handmade deck's cards, not its back"""
    return sum(1 for card in deck.cards if card.default_image()), len(deck.cards)


def placed_minors(deck):
    """How many of the deck's minors have an image"""
    return sum(1 for card in deck.cards_of_kind(CardKind.MINOR) if card.default_image())


def filled_slots(deck):
    """The card IDs with an image, and the back's if it has one"""
    filled = {card.canonical_id for card in deck.cards if card.default_image()}
    if back_image(deck):
        filled.add(BACK)
    return filled


def deck_subtitle(deck: Deck) -> str:
    """The author, marked when the deck is palettes alone"""
    author = deck_author(deck)
    if not deck.is_surrogate_deck:
        return author
    return DECK_VIEW["surrogate_marked"].format(text=author, surrogate=DECK_VIEW["surrogate_deck"])


def fill_count(deck: Deck) -> str:
    """How far a handmade deck is filled, as the grid and its tooltip say it"""
    placed, expected = fill_progress(deck)
    return DECK_VIEW["fill_count"].format(placed=placed, expected=expected)


class DeckListModel(QAbstractListModel):
    """Installed decks, a ghost row per catalog entry no installed deck matches, then
    the shelves' headings. The proxy puts each heading above its shelf."""

    def __init__(
        self,
        decks: Iterable[Deck] | None = None,
        parent: QObject | None = None,
        entries: Iterable[CatalogEntry] | None = None,
        extras: Iterable[Deck] = (),
    ) -> None:
        """extras are installed but have no row: their catalog entries aren't available"""
        super().__init__(parent)
        self._entries = list(entries or [])
        self._take_decks(decks, extras)

    def _take_decks(self, decks: Iterable[Deck] | None, extras: Iterable[Deck]) -> None:
        self._decks = list(decks or [])
        self._extras = list(extras)
        self._handmade = [library_curation.is_handmade(deck.root_path) for deck in self._decks]
        pins, hides = library_curation.deck_pins(), library_curation.deck_hides()
        self._shelves = [_shelf(deck.metadata.identifier, pins, hides) for deck in self._decks]
        self._take_ghosts()

    def _take_ghosts(self):
        self._ghosts = available_entries(self._entries, [*self._decks, *self._extras])
        used = set(self._shelves)
        if self._ghosts:
            used.add(AVAILABLE_SHELF)
        # With nothing pinned the covers come first, unheaded
        if PINNED_SHELF not in used:
            used.discard(DECKS_SHELF)
        self._headings = sorted(used)

    def set_decks(self, decks: Iterable[Deck] | None, extras: Iterable[Deck] = ()) -> None:
        self.beginResetModel()
        self._take_decks(decks, extras)
        self.endResetModel()

    def set_entries(self, entries):
        self.beginResetModel()
        self._entries = list(entries or [])
        self._take_ghosts()
        self.endResetModel()

    @pyqtSlot(str)
    def download_changed(self, slug):
        self._ghosts_changed(lambda entry: entry.slug == slug)

    @pyqtSlot(str)
    def cover_ready(self, url):
        self._ghosts_changed(lambda entry: entry.cover == url)

    def _ghosts_changed(self, matches):
        for offset, entry in enumerate(self._ghosts):
            if matches(entry):
                index = self.index(len(self._decks) + offset, 0)
                self.dataChanged.emit(index, index)

    def _first_heading(self):
        return len(self._decks) + len(self._ghosts)

    def rowCount(self, parent=None):
        if parent is not None and parent.isValid():
            return 0
        return self._first_heading() + len(self._headings)

    def flags(self, index):
        if index.isValid() and index.row() >= self._first_heading():
            return Qt.ItemFlag.NoItemFlags
        return super().flags(index)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < self.rowCount():
            return None

        if index.row() >= self._first_heading():
            return self._heading_data(self._headings[index.row() - self._first_heading()], role)
        if index.row() >= len(self._decks):
            return self._ghost_data(self._ghosts[index.row() - len(self._decks)], role)

        deck = self._decks[index.row()]
        handmade = self._handmade[index.row()]

        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return deck.metadata.name
        if role == DeckRole:
            return deck
        if role == SubtitleRole:
            return deck_subtitle(deck)
        if role == MajorsOnlyRole:
            return is_majors_only(deck)
        if role == CoverPathRole:
            return deck_cover_path(deck)
        if role == AuthorRole:
            return deck_author(deck)
        if role == CardCountRole:
            return fill_progress(deck)[0] if handmade else len(deck.cards)
        if role == DeckPathRole:
            return deck.root_path
        if role == SearchRole:
            label = pattern_label(deck.metadata.pattern)
            return " ".join(filter(None, (deck.metadata.name, deck_author(deck), label)))
        if role == Qt.ItemDataRole.ToolTipRole:
            return deck_tooltip(deck, handmade)
        if role == StateRole:
            return DeckState.INSTALLED
        if role == HandmadeRole:
            return handmade
        if role == ShelfRole:
            return self._shelves[index.row()]
        return None

    def _heading_data(self, shelf, role):
        if role == SectionRole:
            return True
        if role == ShelfRole:
            return shelf
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            if shelf == PINNED_SHELF:
                return SPREADS["section_pinned"]
            if shelf == DECKS_SHELF:
                return LIBRARY["decks_view"]
            if shelf == AVAILABLE_SHELF:
                return LIBRARY["shelf_available"]
            return LIBRARY["shelf_hidden"].format(count=self._shelves.count(HIDDEN_SHELF))
        return None

    @staticmethod
    def _ghost_data(entry, role):
        # everything but DeckRole and no DeckPathRole
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return entry.name
        if role == SubtitleRole:
            return QLocale().formattedDataSize(entry.package_size)
        if role == CoverPathRole:
            return deck_catalog().cover_path(entry)
        if role == AuthorRole:
            return entry.artist
        if role == CardCountRole:
            return entry.card_count
        if role == SearchRole:
            return f"{entry.name} {entry.artist}"
        if role == Qt.ItemDataRole.ToolTipRole:
            failure = deck_downloads().failure(entry.slug)
            if failure is not None:
                return failure_text(failure)
            return f"{entry.name}\n{QLocale().formattedDataSize(entry.package_size)}"
        if role == StateRole:
            return deck_downloads().state(entry.slug)
        if role == ProgressRole:
            return deck_downloads().progress(entry.slug)
        if role == EntryRole:
            return entry
        if role == ShelfRole:
            return AVAILABLE_SHELF
        return None


def deck_tooltip(deck: Deck, handmade: bool) -> str:
    """An installed deck's facts, one to a line"""
    lines = [
        deck.metadata.name,
        deck_subtitle(deck),
        LIBRARY["majors_only"] if is_majors_only(deck) else None,
        fill_count(deck) if handmade else None,
        LIBRARY["handmade_tooltip"] if handmade else None,
    ]
    return "\n".join(line for line in lines if line)


def _shelf(identifier, pins, hides):
    if identifier in pins:
        return PINNED_SHELF
    return HIDDEN_SHELF if identifier in hides else DECKS_SHELF


class DeckFilterProxyModel(QSortFilterProxyModel):
    """Search is case-insensitive over name and author."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFilterRole(SearchRole)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setDynamicSortFilter(True)
        self._sort_key = SORT_NAME
        self._recent = {}
        self._show_hidden = False  # for this session: opening it isn't remembered

    def set_sort_key(self, key):
        valid = (SORT_NAME, SORT_AUTHOR, SORT_COUNT, SORT_RECENT)
        self._sort_key = key if key in valid else SORT_NAME
        if self._sort_key == SORT_RECENT:
            self._recent = get_recent_decks()
        self.invalidate()
        self.sort(0, self.sort_order())

    def sort_key(self):
        return self._sort_key

    def sort_order(self):
        if self._sort_key == SORT_RECENT:
            return Qt.SortOrder.DescendingOrder
        return Qt.SortOrder.AscendingOrder

    def refresh_recent(self):
        if self._sort_key == SORT_RECENT:
            self._recent = get_recent_decks()
            self.invalidate()

    def is_searching(self):
        return bool(self.filterRegularExpression().pattern())

    def toggle_hidden(self):
        self._show_hidden = not self._show_hidden
        # Not a reset: the covers above keep their place and their selection
        self.invalidateFilter()
        for row in range(self.rowCount()):
            index = self.index(row, 0)
            if self._folds(index):
                self.dataChanged.emit(index, index)

    def _folds(self, index):
        return (
            bool(index.data(SectionRole))
            and super().data(index, ShelfRole) == HIDDEN_SHELF
            and not self.is_searching()
        )

    def flags(self, index):
        if index.isValid() and self._folds(index):
            # Clicked or Entered, never selected
            return Qt.ItemFlag.ItemIsEnabled
        return super().flags(index)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        value = super().data(index, role)
        if role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.AccessibleTextRole,
            Qt.ItemDataRole.AccessibleDescriptionRole,
            ExpandedRole,
        ):
            return value
        if super().data(index, ShelfRole) != HIDDEN_SHELF or not super().data(index, SectionRole):
            return value
        searching = self.is_searching()
        if role == ExpandedRole:
            return None if searching else self._show_hidden
        if role == Qt.ItemDataRole.AccessibleDescriptionRole:
            if searching:
                return None
            if self._show_hidden:
                return SPREADS["hidden_collapse"]
            return SPREADS["hidden_show"].format(count=len(self._found(HIDDEN_SHELF)))
        if searching:
            return LIBRARY["shelf_hidden"].format(count=len(self._found(HIDDEN_SHELF)))
        return value

    def _found(self, shelf):
        """The source rows of shelf's covers that the search finds"""
        model = self.sourceModel()
        found = []
        for row in range(model.rowCount()):
            index = model.index(row, 0)
            if index.data(ShelfRole) != shelf or index.data(SectionRole):
                continue
            if super().filterAcceptsRow(row, QModelIndex()):
                found.append(row)
        return found

    def filterAcceptsRow(self, row, parent):
        index = self.sourceModel().index(row, 0, parent)
        searching = self.is_searching()
        shelf = index.data(ShelfRole)
        if index.data(SectionRole):
            return not searching or bool(self._found(shelf))
        if shelf == HIDDEN_SHELF and not (searching or self._show_hidden):
            return False
        return super().filterAcceptsRow(row, parent)

    def lessThan(self, left, right):
        # the shelves keep their order and lead with their headings, whichever way the sort runs
        left_place, right_place = self._place(left), self._place(right)
        if left_place != right_place:
            if self.sort_order() == Qt.SortOrder.DescendingOrder:
                return left_place > right_place
            return left_place < right_place

        model = self.sourceModel()
        if self._sort_key == SORT_AUTHOR:
            return self._compare_with_name_tiebreak(
                model.data(left, AuthorRole), model.data(right, AuthorRole), left, right
            )
        if self._sort_key == SORT_COUNT:
            return self._compare_with_name_tiebreak(
                model.data(left, CardCountRole), model.data(right, CardCountRole), left, right
            )
        if self._sort_key == SORT_RECENT:
            return self._compare_with_name_tiebreak(
                self._recent.get(model.data(left, DeckPathRole), 0.0),
                self._recent.get(model.data(right, DeckPathRole), 0.0),
                left,
                right,
            )
        return self._name_of(left) < self._name_of(right)

    @staticmethod
    def _place(index):
        return index.data(ShelfRole), not index.data(SectionRole)

    def _compare_with_name_tiebreak(self, left_value, right_value, left, right):
        if left_value == right_value:
            name_order = self._name_of(left) < self._name_of(right)

            if self.sort_order() == Qt.SortOrder.DescendingOrder:
                return not name_order

            return name_order
        return left_value < right_value

    def _name_of(self, index):
        return (self.sourceModel().data(index, Qt.ItemDataRole.DisplayRole) or "").casefold()
