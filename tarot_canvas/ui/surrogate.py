"""A card's surrogate, painted wherever its art would go"""

import weakref
from collections.abc import Iterable
from functools import lru_cache

from PyQt6.QtCore import QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPalette, QPixmap

from tarot_canvas.models.deck_types import Card, Deck, Surrogate
from tarot_canvas.ui import units
from tarot_canvas.ui.canvas.ground import oklch
from tarot_canvas.ui.covers.ghost import paint_placeholder_well

# Below this OKLCH chroma an entry sorts as a grey, by lightness, after every hue
GREY_CHROMA = 0.035
_GREYS_AFTER = 1000

FACE_CACHE_SIZE = 512


def fractions(surrogate: Surrogate) -> tuple[float, ...]:
    """Each colour's share of the face, in file order; equal when the weights don't say"""
    count = len(surrogate.colours)
    weights = surrogate.weights
    total = sum(weights) if len(weights) == count else 0.0
    if total <= 0:
        return (1.0 / count,) * count if count else ()
    return tuple(weight / total for weight in weights)


def _rounded(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def paint_face(
    painter: QPainter,
    rect: QRect | QRectF,
    surrogate: Surrogate,
    *,
    name: str = "",
    palette: QPalette | None = None,
    radius: float = units.COVER_RADIUS,
) -> None:
    """Bands top to bottom, as tall as their weights, in rect's rounded shape. With no
    colours, the placeholder well with the card's name in it"""
    rect = QRectF(rect)
    if not surrogate.colours:
        palette = palette or QGuiApplication.palette()
        paint_placeholder_well(painter, rect.toAlignedRect(), palette, QIcon())
        if name:
            painter.save()
            painter.setPen(palette.placeholderText().color())
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            painter.drawText(rect.adjusted(4, 4, -4, -4), int(flags), name)
            painter.restore()
        return

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    shape = _rounded(rect, radius)
    top = rect.top()
    edge = 0.0
    for colour, share in zip(surrogate.colours, fractions(surrogate), strict=True):
        edge += share
        bottom = rect.top() + rect.height() * edge
        band = QPainterPath()
        band.addRect(QRectF(rect.left(), top, rect.width(), bottom - top))
        painter.fillPath(shape.intersected(band), QColor(colour))
        top = bottom
    painter.restore()


@lru_cache(maxsize=FACE_CACHE_SIZE)
def _face(surrogate: Surrogate, width: int, height: int, dpr: float, radius: float) -> QPixmap:
    pixmap = QPixmap(QSize(round(width * dpr), round(height * dpr)))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    paint_face(painter, QRectF(0, 0, width, height), surrogate, radius=radius)
    painter.end()
    return pixmap


def face_pixmap(
    surrogate: Surrogate, size: QSize, dpr: float, radius: float = units.COVER_RADIUS
) -> QPixmap:
    """The face at size logical px, drawn once per surrogate, size and ratio"""
    return _face(surrogate, size.width(), size.height(), round(dpr, 3), radius)


def draw_face(
    painter: QPainter,
    rect: QRect,
    surrogate: Surrogate,
    *,
    name: str = "",
    palette: QPalette | None = None,
    radius: float = units.COVER_RADIUS,
) -> None:
    """The cached face drawn into rect; an empty palette's well is painted directly"""
    if not surrogate.colours:
        paint_face(painter, rect, surrogate, name=name, palette=palette, radius=radius)
        return
    dpr = painter.device().devicePixelRatioF() if painter.device() else 1.0
    painter.drawPixmap(rect.topLeft(), face_pixmap(surrogate, rect.size(), dpr, radius))


def sized(size: QSize, aspect_ratio: float | None) -> QSize:
    """The largest card of aspect_ratio (width / height) inside size; size when unknown"""
    if not aspect_ratio or aspect_ratio <= 0:
        return QSize(size)
    return QSize(round(aspect_ratio * 1000), 1000).scaled(size, Qt.AspectRatioMode.KeepAspectRatio)


def _sort_key(colour: QColor) -> float:
    lightness, chroma, hue = oklch(colour)
    return hue if chroma >= GREY_CHROMA else _GREYS_AFTER + (1 - lightness)


def row_entries(cards: Iterable[Card]) -> list[tuple[QColor, float]]:
    """Every card's colours, each as wide as its share of its own card, hues then greys"""
    entries = [
        (QColor(colour), share)
        for card in cards
        if card.surrogate is not None
        for colour, share in zip(card.surrogate.colours, fractions(card.surrogate), strict=True)
    ]
    return sorted(entries, key=lambda entry: _sort_key(entry[0]))


def paint_row(painter: QPainter, rect: QRect | QRectF, cards: Iterable[Card]) -> None:
    """A deck's colours left to right, full height"""
    entries = row_entries(cards)
    total = sum(share for _, share in entries)
    if total <= 0:
        return
    rect = QRectF(rect)
    painter.save()
    left = rect.left()
    edge = 0.0
    for colour, share in entries:
        edge += share
        right = rect.left() + rect.width() * edge / total
        painter.fillRect(QRectF(left, rect.top(), right - left, rect.height()), colour)
        left = right
    painter.restore()


_ROWS: weakref.WeakKeyDictionary[Deck, dict[tuple[int, int, float, float], QPixmap | None]] = (
    weakref.WeakKeyDictionary()
)


def cover_pixmap(deck: Deck, well: QSize, dpr: float) -> QPixmap | None:
    """A surrogate deck's cover: its colour row, card-shaped inside well"""
    if not deck.is_surrogate_deck:
        return None
    return row_pixmap(deck, sized(well, deck.metadata.aspect_ratio), dpr)


def row_pixmap(
    deck: Deck, size: QSize, dpr: float, radius: float = units.COVER_RADIUS
) -> QPixmap | None:
    """The deck's colour row at size logical px, or None when no card has a surrogate.
    Kept while the deck is"""
    key = (size.width(), size.height(), round(dpr, 3), radius)
    rows = _ROWS.setdefault(deck, {})
    if key not in rows:
        rows[key] = _render_row(deck.cards, size, dpr, radius)
    return rows[key]


def _render_row(cards: Iterable[Card], size: QSize, dpr: float, radius: float) -> QPixmap | None:
    cards = tuple(cards)
    if not row_entries(cards) or size.isEmpty():
        return None
    rect = QRectF(0, 0, size.width(), size.height())
    pixmap = QPixmap(QSize(round(size.width() * dpr), round(size.height() * dpr)))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if radius > 0:
        painter.setClipPath(_rounded(rect, radius))
    paint_row(painter, rect, cards)
    painter.end()
    return pixmap
