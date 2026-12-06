from functools import lru_cache

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QPainter, QPixmap

from tarot_canvas.models.deck_types import Deck, Surrogate
from tarot_canvas.ui.house_back import HOUSE_EDGE_PX, paint_house_back
from tarot_canvas.ui.surrogate import face_pixmap


def back_path(deck):
    """The deck's default back, or any back it has, or None for the house back"""
    if deck is None:
        return None
    backs, default = deck.get_card_backs()
    if default in backs:
        return backs[default]
    return next(iter(backs.values()), None)


def back_surrogate(deck: Deck | None) -> Surrogate | None:
    """The default back's surrogate, or any back's, for a deck whose backs have no art"""
    if deck is None or back_path(deck):
        return None
    surrogates = deck.get_card_back_surrogates()
    _, default = deck.get_card_backs()
    found = surrogates.get(default) or next(iter(surrogates.values()), None)
    return found if found is not None and found.colours else None


@lru_cache(maxsize=16)
def _house_back(w, h):
    """Our custom plum card back"""
    pixmap = QPixmap(w, h)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    paint_house_back(painter, w, h, HOUSE_EDGE_PX)
    painter.end()
    return pixmap


def house_back(size: QSize) -> QPixmap:
    """The app's own back at size, drawn once per size"""
    return _house_back(size.width(), size.height())


def back_pixmap(deck, size: QSize) -> tuple[QPixmap, bool]:
    """The deck's back at size, and whether it is the house back"""
    path = back_path(deck)
    if path:
        source = QPixmap(path)
        if not source.isNull():
            scaled = source.scaled(
                size,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            return scaled, False
    surrogate = back_surrogate(deck)
    if surrogate is not None:
        return face_pixmap(surrogate, size, 1.0, radius=0), False
    return house_back(size), True
