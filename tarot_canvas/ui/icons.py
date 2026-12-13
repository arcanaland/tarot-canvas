"""One icon per noun, wherever the noun appears."""

from importlib.resources import files

from PyQt6.QtGui import QIcon

from tarot_canvas.settings import (
    LIBRARY_VIEW_DECKS,
    LIBRARY_VIEW_ESOTERICA,
    LIBRARY_VIEW_NOTES,
    LIBRARY_VIEW_READINGS,
    LIBRARY_VIEW_SPREADS,
)
from tarot_canvas.ui.metainfo import load_about_data
from tarot_canvas.ui.widgets.placeholder_message import tinted_icon
from tarot_canvas.ui.windows.about import app_icon

LIBRARY_ICON = "view-institution"
SPREAD_ICON = "view-grid"
CANVAS_ICON = "draw-rectangle"

DECK_ICON = files("tarot_canvas.resources.icons").joinpath("deck.svg")
ESOTERICA_VIEW_ICON = files("tarot_canvas.resources.icons").joinpath("esoterica.svg")
TABLEAU_ICON = files("tarot_canvas.resources.icons").joinpath("tableau.svg")
MAJORS_ICON = files("tarot_canvas.resources.icons").joinpath("crown.svg")
WELCOME_ICON = ESOTERICA_VIEW_ICON


def deck_icon():
    """had to draw this one myself in inkscape :3"""
    return tinted_icon(DECK_ICON)


def tableau_icon() -> QIcon:
    """A deck laid out as a tableau (rotated icon from Breeze)"""
    return tinted_icon(TABLEAU_ICON)


def majors_icon() -> QIcon:
    """A deck of the major arcana alone"""
    return tinted_icon(MAJORS_ICON)


def welcome_icon():
    return tinted_icon(WELCOME_ICON)


def about_icon():
    """The app's own icon"""
    return app_icon(load_about_data().app_id)


def library_view_icon(view):
    """A Library view's icon for a specific page"""
    if view == LIBRARY_VIEW_DECKS:
        return deck_icon()
    if view == LIBRARY_VIEW_ESOTERICA:
        return tinted_icon(ESOTERICA_VIEW_ICON)
    return QIcon.fromTheme(
        {
            LIBRARY_VIEW_READINGS: "view-calendar-list",
            LIBRARY_VIEW_NOTES: "story-editor",
            LIBRARY_VIEW_SPREADS: SPREAD_ICON,
        }[view]
    )
