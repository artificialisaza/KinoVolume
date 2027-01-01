"""A button that opens something of its own, with the same small arrow as one with a menu."""

from PySide6.QtWidgets import QStyleOptionToolButton, QToolButton


class PopupButton(QToolButton):
    """The theme draws the arrow for menus only; this says that there is one."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPopupMode(QToolButton.InstantPopup)

    def initStyleOption(self, option):
        super().initStyleOption(option)
        option.features |= QStyleOptionToolButton.HasMenu
