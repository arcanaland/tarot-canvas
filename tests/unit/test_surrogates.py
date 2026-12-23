import shutil

import pytest
from PyQt6.QtCore import QRectF, QSize
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap

from tarot_canvas.models import deck_library as deck_library_module
from tarot_canvas.models.deck_library import DeckLibrary
from tarot_canvas.models.deck_types import Card, CardImage, CardKind, Surrogate
from tarot_canvas.models.reference_deck import ReferenceDeck
from tarot_canvas.ui.covers.cache import PixmapBudget
from tarot_canvas.ui.surrogate import face_pixmap, fractions, paint_face, paint_row, row_entries
from tests.conftest import SURROGATE_DECK_PATH

RED, GREEN, BLUE = "#ff0000", "#00ff00", "#0000ff"


# -- reading ------------------------------------------------------------


def test_a_surrogate_deck_reads_each_face_as_its_palette_in_file_order(surrogate_deck):
    fool = surrogate_deck.find_card("major_arcana.00")

    assert fool.surrogate == Surrogate(
        ("#dddbc0", "#869c73", "#cec075", "#366e3f", "#cd922c"),
        (0.386, 0.180, 0.175, 0.167, 0.092),
    )
    assert fool.images == ()
    assert surrogate_deck.is_surrogate_deck


def test_a_card_with_no_surrogate_file_has_none(surrogate_deck):
    assert surrogate_deck.find_card("major_arcana.02").surrogate is None


def test_a_back_reads_its_surrogate(surrogate_deck):
    backs = surrogate_deck.get_card_back_surrogates()

    assert backs["default"].colours[0] == "#caa859"


def test_a_deck_with_art_is_not_a_surrogate_deck(minimal_deck):
    assert not minimal_deck.is_surrogate_deck
    assert minimal_deck.find_card("major_arcana.00").surrogate is None


def test_the_deck_aspect_ratio_is_read(surrogate_deck):
    assert surrogate_deck.metadata.aspect_ratio == pytest.approx(0.6786)


# -- painting -------------------------------------------------------------


def _render(surrogate, width=100, height=200):
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    paint_face(painter, QRectF(0, 0, width, height), surrogate, radius=0)
    painter.end()
    return image


def test_bands_stack_top_down_as_tall_as_their_weights(qapp):
    image = _render(Surrogate((RED, GREEN, BLUE), (0.5, 0.3, 0.2)))

    assert image.pixelColor(50, 50) == QColor(RED)
    assert image.pixelColor(50, 130) == QColor(GREEN)
    assert image.pixelColor(50, 180) == QColor(BLUE)
    # 0.5 of 200 is row 100, and 0.8 is row 160
    assert image.pixelColor(50, 99) == QColor(RED)
    assert image.pixelColor(50, 100) == QColor(GREEN)
    assert image.pixelColor(50, 159) == QColor(GREEN)
    assert image.pixelColor(50, 160) == QColor(BLUE)


def test_bands_are_equal_without_weights(qapp):
    image = _render(Surrogate((RED, GREEN), ()), height=100)

    assert image.pixelColor(50, 49) == QColor(RED)
    assert image.pixelColor(50, 50) == QColor(GREEN)


def test_weights_are_normalised():
    assert fractions(Surrogate((RED, GREEN), (2.0, 6.0))) == (0.25, 0.75)


def test_an_empty_palette_paints_the_well_not_white(qapp):
    image = _render(Surrogate((), ()))

    assert image.pixelColor(50, 100) != QColor("white")


def test_the_face_is_clipped_to_its_rounded_corner(qapp):
    image = QImage(100, 200, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    paint_face(painter, QRectF(0, 0, 100, 200), Surrogate((RED,), ()), radius=10)
    painter.end()

    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(50, 100) == QColor(RED)


def test_face_pixmaps_are_cached_and_sized_in_device_pixels(qapp):
    surrogate = Surrogate((RED,), ())

    first = face_pixmap(surrogate, QSize(30, 50), 2.0)

    assert first.size() == QSize(60, 100)
    assert first.devicePixelRatio() == 2.0
    assert face_pixmap(Surrogate((RED,), ()), QSize(30, 50), 2.0).cacheKey() == first.cacheKey()


def _card(colours, weights=()):
    return Card("major_arcana.00", CardKind.MAJOR, "Fool", surrogate=Surrogate(colours, weights))


def test_the_row_puts_a_near_grey_after_a_hue():
    entries = row_entries([_card(("#808080", RED), (0.5, 0.5))])

    assert [colour.name() for colour, _ in entries] == [RED, "#808080"]


def test_the_row_sorts_greys_light_to_dark_and_widths_are_per_card():
    entries = row_entries([_card(("#202020",), ()), _card(("#e0e0e0", BLUE), (1.0, 3.0))])

    assert [(colour.name(), share) for colour, share in entries] == [
        (BLUE, 0.75),
        ("#e0e0e0", 0.25),
        ("#202020", 1.0),
    ]


# -- merging --------------------------------------------------------------

TARGET = "land.arcana/deck/target"


def _write(root, directory, identifier, surrogate_for=None):
    path = root / directory
    path.mkdir(parents=True)
    toml = f'[deck]\nschema_version = "2.0"\nname = "{directory}"\nversion = "1.0"\n'
    toml += f'identifier = "{identifier}"\n'
    if surrogate_for:
        toml += f'related = [{{ rel = "surrogate_for", target = "{surrogate_for}" }}]\n'
    (path / "deck.toml").write_text(toml)
    return path


@pytest.fixture
def root(tmp_path, monkeypatch):
    decks = tmp_path / "decks"
    decks.mkdir()
    monkeypatch.setattr(deck_library_module, "get_decks_directory", lambda: [decks])
    monkeypatch.setattr(ReferenceDeck, "is_reference_deck_present", staticmethod(lambda: False))
    return decks


def _names(decks):
    return [deck.metadata.name for deck in decks]


def test_a_surrogate_deck_hides_behind_its_target_and_returns_when_it_goes(root):
    target = _write(root, "A", TARGET)
    _write(root, "S", "land.arcana/deck/s", surrogate_for=TARGET)
    library = DeckLibrary()

    assert _names(library.decks()) == ["A"]
    [a] = library.decks()
    assert _names(library.extras_for(a)) == ["S"]
    assert _names(library.installed()) == ["A", "S"]
    assert _names(library.find_by_identifier("land.arcana/deck/s")) == ["S"]

    shutil.rmtree(target)
    library.rescan()
    assert _names(library.decks()) == ["S"]


def test_a_surrogate_deck_with_no_target_loaded_shows(root):
    _write(root, "S", "land.arcana/deck/s", surrogate_for=TARGET)

    assert _names(DeckLibrary().decks()) == ["S"]


def test_two_surrogate_decks_naming_each_other_both_show(root):
    _write(root, "S1", "x/deck/one", surrogate_for="x/deck/two")
    _write(root, "S2", "x/deck/two", surrogate_for="x/deck/one")

    assert _names(DeckLibrary().decks()) == ["S1", "S2"]


def test_the_reference_deck_can_be_the_target(root, tmp_path, monkeypatch):
    reference = _write(tmp_path, "Rider-Waite-Smith", TARGET)
    monkeypatch.setattr(ReferenceDeck, "is_reference_deck_present", staticmethod(lambda: True))
    monkeypatch.setattr(ReferenceDeck, "get_reference_deck_path", staticmethod(lambda: reference))
    _write(root, "RWS surrogate", "land.arcana/deck/s", surrogate_for=TARGET)
    library = DeckLibrary()

    assert _names(library.decks()) == ["Rider-Waite-Smith"]
    assert _names(library.extras_for(library.reference())) == ["RWS surrogate"]


def test_the_fixture_surrogate_deck_hides_behind_a_deck_it_names(root):
    shutil.copytree(SURROGATE_DECK_PATH, root / "thoth")
    toml = root / "thoth" / "deck.toml"
    toml.write_text(
        toml.read_text().replace(
            'version = "0.1"\n',
            f'version = "0.1"\nrelated = [{{ rel = "surrogate_for", target = "{TARGET}" }}]\n',
        )
    )
    _write(root, "A", TARGET)
    library = DeckLibrary()

    assert _names(library.decks()) == ["A"]


def test_a_palette_is_a_face_a_deck_can_be_switched_to(root):
    shutil.copytree(SURROGATE_DECK_PATH, root / "thoth")
    library = DeckLibrary()

    [(deck, card)] = library.decks_containing("major_arcana.00")

    assert card.surrogate is not None
    assert deck.metadata.name == "Thoth Tarot"
    assert library.decks_containing("major_arcana.02") == []


def test_an_extra_is_not_offered_as_another_decks_card(root):
    shutil.copytree(SURROGATE_DECK_PATH, root / "thoth")
    toml = root / "thoth" / "deck.toml"
    related = f'related = [{{ rel = "surrogate_for", target = "{TARGET}" }}]'
    toml.write_text(toml.read_text().replace('version = "0.1"\n', f'version = "0.1"\n{related}\n'))
    _write(root, "A", TARGET)

    assert DeckLibrary().decks_containing("major_arcana.00") == []


def test_art_missing_from_disk_gives_way_to_the_palette(tmp_path):
    palette = Surrogate((RED,), ())
    gone = CardImage(str(tmp_path / "gone.png"), "raster")
    there = tmp_path / "there.png"
    there.touch()

    def card(image, surrogate):
        return Card("x", CardKind.MAJOR, "Fool", images=(image,), surrogate=surrogate)

    assert card(gone, palette).face_surrogate() == palette
    assert card(CardImage(str(there), "raster"), palette).face_surrogate() is None
    assert not card(gone, Surrogate((), ())).has_face()


def test_the_pixmap_budget_drops_the_least_recently_used(qapp):
    def draw():
        return QPixmap(10, 10)

    each = draw().width() * draw().height() * draw().depth() // 8
    budget = PixmapBudget(2 * each)
    first = budget.get("a", draw).cacheKey()
    second = budget.get("b", draw).cacheKey()
    budget.get("a", draw)
    budget.get("c", draw)

    assert len(budget) == 2
    assert budget.used == 2 * each
    assert budget.get("a", draw).cacheKey() == first
    assert budget.get("b", draw).cacheKey() != second


def test_a_pixmap_over_the_whole_budget_is_drawn_and_not_kept(qapp):
    budget = PixmapBudget(1)

    assert not budget.get("a", lambda: QPixmap(10, 10)).isNull()
    assert (len(budget), budget.used) == (0, 0)


def test_a_row_of_sub_pixel_entries_is_opaque(qapp):
    cards = [_card((f"#{i:02x}{255 - i:02x}80",), ()) for i in range(0, 250, 2)]
    image = QImage(40, 10, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    paint_row(painter, QRectF(0, 0, 40, 10), cards)
    painter.end()

    assert {image.pixelColor(x, 5).alpha() for x in range(40)} == {255}


def test_a_band_edge_inside_a_pixel_is_opaque(qapp):
    image = QImage(10, 10, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    paint_face(painter, QRectF(0, 0, 10, 10), Surrogate((RED, BLUE), (0.55, 0.45)), radius=0)
    painter.end()

    assert image.pixelColor(5, 5).alpha() == 255
