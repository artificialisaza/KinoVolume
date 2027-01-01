"""Buttons that open something of their own, with the same small arrow as one with a menu."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QPushButton, QStyleOptionButton, QStyleOptionToolButton, QToolButton,
)

_BESIDE_TEXT = 30           # the edges and the arrow of a button in a column


class PopupButton(QToolButton):
    """The theme draws the arrow for menus only; this says that there is one."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPopupMode(QToolButton.InstantPopup)

    def initStyleOption(self, option):
        super().initStyleOption(option)
        option.features |= QStyleOptionToolButton.HasMenu


class SideMenuButton(QPushButton):
    """A button in a column of settings that looks like the lists around it.

    Qt moves the text of a button with a menu to the very edge when it stands on the left.  So
    Qt isn't told of the menu, and the theme gives this kind of button its arrow.
    """

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setObjectName("sideMenu")

    def initStyleOption(self, option):
        super().initStyleOption(option)
        option.features &= ~QStyleOptionButton.HasMenu
        room = self.width() - _BESIDE_TEXT
        if not option.icon.isNull():
            room -= option.iconSize.width() + 4
        option.text = option.fontMetrics.elidedText(option.text, Qt.ElideRight, room)
