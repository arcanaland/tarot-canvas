from collections.abc import Callable

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QApplication, QLabel, QMenu

from tarot_canvas.ui.strings import DECK_VIEW


def add_copy_menu(label: QLabel, text_of: Callable[[], str]) -> None:
    """A context menu on label whose one item copies all of text_of()"""
    label.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def show(pos: QPoint) -> None:
        menu = QMenu(label)
        menu.addAction(
            DECK_VIEW["copy_identifier"], lambda: QApplication.clipboard().setText(text_of())
        )
        menu.exec(label.mapToGlobal(pos))

    label.customContextMenuRequested.connect(show)
