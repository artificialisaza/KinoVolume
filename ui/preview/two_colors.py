"""Asks for a background that goes from one colour to another."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QColorDialog, QDialog, QDialogButtonBox, QGridLayout, QPushButton

from export import backdrop
from utils.language import tr

_SWATCH = QSize(56, 24)


class TwoColors(QDialog):
    """Says every choice at once, so that the volume can be seen on it."""

    changed = Signal(str)

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Background with Two Colours"))
        self._colors = list(backdrop.colors(name))
        self.buttons = [self._button(tr("Colour at the Top…"), 0),
                        self._button(tr("Colour at the Bottom…"), 1)]
        self.swap = QPushButton(tr("Swap"))
        self.swap.setToolTip(tr("What is at the top goes to the bottom"))
        self.swap.clicked.connect(self._swap)
        answers = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        answers.accepted.connect(self.accept)
        answers.rejected.connect(self.reject)
        layout = QGridLayout(self)
        layout.setSpacing(8)
        for row, button in enumerate(self.buttons):
            layout.addWidget(button, row, 0)
        layout.addWidget(self.swap, 0, 1, 2, 1, Qt.AlignVCenter)
        layout.addWidget(answers, 2, 0, 1, 2)
        self._paint()

    def name(self):
        return backdrop.two(*self._colors)

    def _button(self, text, index):
        button = QPushButton(text)
        button.setIconSize(_SWATCH)
        button.setStyleSheet("text-align: left; padding: 6px 12px")
        button.clicked.connect(lambda: self._choose(index))
        return button

    def _choose(self, index):
        chosen = QColorDialog.getColor(QColor(self._colors[index]), self,
                                       self.buttons[index].text().rstrip("…"))
        if chosen.isValid():
            self._colors[index] = chosen.name()
            self._say()

    def _swap(self):
        self._colors.reverse()
        self._say()

    def _say(self):
        self._paint()
        self.changed.emit(self.name())

    def _paint(self):
        for button, color in zip(self.buttons, self._colors):
            swatch = QPixmap(_SWATCH)
            swatch.fill(QColor(color))
            button.setIcon(QIcon(swatch))
