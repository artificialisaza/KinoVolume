"""A line above the views that offers something without stopping the work."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from utils.language import tr


class Notice(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("notice")
        self.setAttribute(Qt.WA_StyledBackground)
        self.words = QLabel()
        self.words.setWordWrap(True)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(10, 4, 8, 4)
        self._row.addWidget(self.words, 1)
        self.buttons = []
        self.hide()

    def offer(self, text, *choices, close=tr("Not now")):
        """Show *text* and a button for each ``(title, action)``; each closes the line."""
        self.clear()
        self.words.setText(text)
        for title, action in (*choices, (close, None)):
            button = QPushButton(title)
            button.clicked.connect(lambda _=False, action=action: self._do(action))
            self._row.addWidget(button)
            self.buttons.append(button)
        self.show()

    def _do(self, action):
        self.clear()
        if action is not None:
            action()

    def clear(self):
        for button in self.buttons:
            button.hide()
            button.deleteLater()
        self.buttons = []
        self.hide()
