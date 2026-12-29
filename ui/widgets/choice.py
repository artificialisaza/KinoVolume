"""A list of names that the program uses itself."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox

from utils.language import tr


class Choice(QComboBox):
    """Shows its texts in the language of the interface, but knows them in English.

    For lists whose text is also a name in settings, recipes or files: everything that is
    put in or asked for is that name.  Only the screen sees the translation.
    """

    name_changed = Signal(str)          # the name; ``currentTextChanged`` tells what is shown

    def __init__(self, names=(), parent=None):
        super().__init__(parent)
        self._names = {}                # what is shown -> the name
        self.currentIndexChanged.connect(
            lambda _: self.name_changed.emit(self.currentText()))
        self.addItems(names)

    def _shown(self, name):
        shown = tr(name) if any(map(str.isalpha, name)) else name
        self._names[shown] = name
        return shown

    def addItem(self, name, data=None):
        super().addItem(self._shown(name), data)

    def addItems(self, names):
        super().addItems([self._shown(name) for name in names])

    def itemText(self, index):
        shown = super().itemText(index)
        return self._names.get(shown, shown)

    def currentText(self):
        shown = super().currentText()
        return self._names.get(shown, shown)

    def findText(self, name):
        return next((index for index in range(self.count()) if self.itemText(index) == name), -1)

    def setCurrentText(self, name):
        index = self.findText(name)
        if index >= 0:
            self.setCurrentIndex(index)
