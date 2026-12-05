"""Keys as the app binds and shows them on the platform the suite runs on.

The Mac moves some defaults (Alt+digit is Cmd+digit, a view's Ctrl+digit is Cmd+Option+digit)
and names keys by symbol (PgUp is ⇞). A test that presses or reads a key goes through these
rather than spelling Linux's.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence

from tarot_canvas.ui import commands


def combination(command_id: str) -> tuple[Qt.Key, Qt.KeyboardModifier]:
    """The key and modifiers of a command's first default key, for qtbot.keyClick"""
    first = commands.default_keys(command_id)[0][0]
    return first.key(), first.keyboardModifiers()


def native(portable: str) -> str:
    """A key as the app shows it: PgUp on Linux, ⇞ on the Mac"""
    return QKeySequence(portable).toString(QKeySequence.SequenceFormat.NativeText)
