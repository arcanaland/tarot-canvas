from types import SimpleNamespace

from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtGui import QColor, QImage

from tarot_canvas.ui import command_palette
from tarot_canvas.ui.canvas.backs import back_pixmap
from tarot_canvas.ui.card_transfer import card_mime_data
from tarot_canvas.ui.catalog.downloads import DeckState
from tarot_canvas.ui.command_palette import CommandPalette
from tarot_canvas.ui.covers.cache import CoverCache
from tarot_canvas.ui.deck_view.card_model import CardRole
from tarot_canvas.ui.library.decks.details import DeckDetails
from tarot_canvas.ui.library.decks.details_pane import DeckDetailsPane
from tarot_canvas.ui.library.decks.header import DeckHeader, DetailsForm
from tarot_canvas.ui.library.decks.model import DeckListModel, deck_subtitle
from tarot_canvas.ui.strings import DECK_VIEW
from tarot_canvas.ui.tabs.canvas_tab import CanvasTab
from tarot_canvas.ui.tabs.card_view_tab import CardViewTab
from tarot_canvas.ui.tabs.deck_view_tab import DeckViewTab
from tests.conftest import SURROGATE_DECK_PATH

FOOL_TOP = QColor("#dddbc0")
BACK_TOP = QColor("#caa859")


def holds(image: QImage, rect: QRect, colour: QColor) -> bool:
    rect = rect.intersected(image.rect())
    return any(
        image.pixelColor(x, y) == colour
        for y in range(rect.top(), rect.bottom() + 1, 2)
        for x in range(rect.left(), rect.right() + 1, 2)
    )


def shown(qtbot, widget, width=900, height=700):
    qtbot.addWidget(widget)
    widget.resize(width, height)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def test_the_deck_view_grid_paints_a_surrogate_face(qtbot):
    tab = shown(qtbot, DeckViewTab(str(SURROGATE_DECK_PATH)))
    grid = tab.grid
    model = grid.model()
    fool = next(
        model.index(row, 0)
        for row in range(model.rowCount())
        if (card := model.index(row, 0).data(CardRole)) is not None
        and card.canonical_id == "major_arcana.00"
    )
    grid.scrollTo(fool)

    image = grid.viewport().grab().toImage()

    assert holds(image, grid.visualRect(fool), FOOL_TOP)


def test_the_card_view_shows_a_surrogate_held_at_fit_and_says_so(qtbot, surrogate_deck):
    fool = surrogate_deck.find_card("major_arcana.00")
    tab = shown(qtbot, CardViewTab(card=fool, deck=surrogate_deck))

    assert tab.image_view.has_image()
    assert not tab.image_view.is_zoomable()
    assert tab.card_bar.surrogate_action.isVisible()
    assert not tab.card_bar.zoom_button.isEnabled()

    tab.image_view.zoom_in()
    assert tab.image_view.is_at_fit()


def test_the_card_view_hides_the_line_for_art(qtbot, minimal_deck):
    card = minimal_deck.find_card("major_arcana.00")
    tab = shown(qtbot, CardViewTab(card=card, deck=minimal_deck))

    assert not tab.card_bar.surrogate_action.isVisible()


def test_a_surrogate_card_can_go_on_a_canvas(qtbot, surrogate_deck):
    tab = shown(qtbot, CanvasTab())
    fool = surrogate_deck.find_card("major_arcana.00")

    item = tab.make_card_item(fool, surrogate_deck, False)

    assert item is not None
    face = item.face_pixmap().toImage()
    assert face.pixelColor(face.width() // 2, 2) == FOOL_TOP
    # The deck's shape, not the art box's
    assert abs(face.width() / face.height() - 0.6786) < 0.01


def test_a_card_of_an_extra_can_be_dropped_on_a_canvas(qtbot, stub_deck_library, surrogate_deck):
    stub_deck_library.installed = lambda: [*stub_deck_library.decks(), surrogate_deck]
    tab = shown(qtbot, CanvasTab())
    fool = surrogate_deck.find_card("major_arcana.00")

    item = tab.place_card(card_mime_data(fool, surrogate_deck))

    assert item is not None
    assert item.deck is surrogate_deck


def test_an_extras_catalog_entry_is_not_offered_for_download(minimal_deck, surrogate_deck):
    entry = SimpleNamespace(identifier=surrogate_deck.metadata.identifier, slug="thoth-surrogate")

    without = DeckListModel([minimal_deck], entries=[entry])
    extras = DeckListModel([minimal_deck], entries=[entry], extras=[surrogate_deck])

    assert without.rowCount() - extras.rowCount() == 2  # the ghost and its heading


def test_a_read_only_grid_shapes_a_surrogate_by_the_decks_ratio(qtbot):
    tab = shown(qtbot, DeckViewTab(str(SURROGATE_DECK_PATH)))

    assert not tab.editable
    slot = tab.delegate._slot_rect(QRect(0, 0, 200, 300))
    assert abs(slot.width() / slot.height() - 0.6786) < 0.01


def test_a_palette_result_shows_its_surrogate(
    qtbot, monkeypatch, stub_deck_library, surrogate_deck
):
    stub_deck_library.reference = lambda: surrogate_deck
    stub_deck_library.decks = lambda: [surrogate_deck]
    monkeypatch.setattr(command_palette, "_THUMBNAILS", CoverCache())
    palette = shown(qtbot, CommandPalette(), 500, 400)
    palette.search_input.setText("Fool")
    palette.results_list.doItemsLayout()

    image = palette.results_list.viewport().grab().toImage()
    item = palette.results_list.item(palette.visible_rows()[0])

    assert item.data(Qt.ItemDataRole.UserRole)[0].canonical_id == "major_arcana.00"
    assert holds(image, palette.results_list.visualItemRect(item), FOOL_TOP)


def test_a_surrogate_back_paints_its_bands(qapp, surrogate_deck):
    pixmap, house = back_pixmap(surrogate_deck, QSize(60, 100))

    assert not house
    assert pixmap.toImage().pixelColor(30, 5) == BACK_TOP


def test_only_a_surrogate_deck_is_marked_in_the_library(surrogate_deck, minimal_deck):
    assert deck_subtitle(surrogate_deck) == f"Frieda Harris ({DECK_VIEW['surrogate_deck']})"
    assert DECK_VIEW["surrogate_deck"] not in deck_subtitle(minimal_deck)


def test_a_surrogate_deck_header_is_marked_and_bannered_by_its_row(qtbot, surrogate_deck):
    header = shown(qtbot, DeckHeader(surrogate_deck, decks=(), entries=()))

    assert "surrogate" in header.facts
    assert not header.banner_rect().isEmpty()
    assert not header.cover.empty


def test_a_deck_with_art_has_no_mark(qtbot, minimal_deck):
    header = shown(qtbot, DeckHeader(minimal_deck, decks=(), entries=()))

    assert "surrogate" not in header.facts


def test_the_about_pane_lists_extras(qtbot, minimal_deck, surrogate_deck):
    form = shown(qtbot, DetailsForm(minimal_deck, decks=(), entries=(), extras=(surrogate_deck,)))

    links = form.labels["extras"]
    assert "Thoth Tarot</a>" in links.text()
    with qtbot.waitSignal(form.deck_activated) as opened:
        links.linkActivated.emit("0")
    assert opened.args == [str(surrogate_deck.root_path)]


def test_the_about_pane_has_no_extras_row_without_extras(qtbot, minimal_deck):
    form = shown(qtbot, DetailsForm(minimal_deck, decks=(), entries=(), extras=()))

    assert "extras" not in form.labels


def test_the_library_side_pane_shows_a_surrogate_decks_row(qtbot, surrogate_deck):
    pane = DeckDetailsPane()
    shown(qtbot, pane, 400, 600)
    pane.show_details(
        DeckDetails(
            name="Thoth Tarot",
            artist=None,
            cover_path=None,
            card_count=78,
            version=None,
            license=None,
            attribution=None,
            description=None,
            size=None,
            state=DeckState.INSTALLED,
            progress=None,
            failure=None,
            deck=surrogate_deck,
            entry=None,
        )
    )

    assert pane.header.is_on_banner()
    cover = pane.header.cover.grab().toImage()
    centre = cover.pixelColor(cover.width() // 2, cover.height() // 2)
    assert centre.alpha() == 255
