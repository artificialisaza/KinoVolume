"""A part of a panel: a title that folds it, and a line that says what is inside."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from ui import icons
from ui.widgets.info_button import InfoButton
from ui.widgets.short_label import ShortLabel
from utils.language import tr
from utils.settings import load_setting, save_setting

_KEPT = "open_sections"                 # name -> open or not, between sessions


class Section(QWidget):
    """Put the contents into ``body``, a column.

    *name*: under which it is remembered whether it is open; without one it can't be folded.
    *about*: an explanation from ``ui/explanations.py``, behind a small “i”.
    *closes*: a small × at the right, for a part that belongs to a tool; it says ``closed``.
    """

    opened = Signal(bool)
    closed = Signal()

    def __init__(self, title, name="", about="", opens=True, closes=False, parent=None):
        super().__init__(parent)
        self.setObjectName("section")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._name, self._summary = name, ""
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self._head = head = QHBoxLayout()
        head.setContentsMargins(0, 7, 0, 5)
        head.setSpacing(4)
        self.title = QPushButton(title)
        self.title.setObjectName("sectionTitle")
        self.title.setFlat(True)
        self.title.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        head.addWidget(self.title)
        self.info = InfoButton(about) if about else None
        if about:
            head.addWidget(self.info)
        self._line = ShortLabel(least=20)
        self._line.setObjectName("sectionSummary")
        self._line.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        head.addWidget(self._line, 1)
        if closes:
            close = QToolButton()
            close.setObjectName("infoButton")
            icons.put(close, "close", 13, "#8a8a8a")
            close.setFixedSize(20, 20)
            close.setToolTip(tr("Close {title}", title=title))
            close.setAccessibleName(tr("Close {title}", title=title))
            close.setFocusPolicy(Qt.TabFocus)
            close.clicked.connect(self.closed)
            head.addWidget(close)
        column.addLayout(head)
        self._inside = QWidget()
        self._inside.setObjectName("sectionBody")
        self.body = QVBoxLayout(self._inside)
        self.body.setContentsMargins(2, 2, 0, 9)
        self.body.setSpacing(7)
        column.addWidget(self._inside)
        if name:
            self.title.setIconSize(QSize(11, 11))
            self.title.setCursor(Qt.PointingHandCursor)
            self.title.clicked.connect(lambda _=False: self.set_open(not self.is_open(), True))
            kept = load_setting(_KEPT, {})
            opens = bool(kept.get(name, opens)) if isinstance(kept, dict) else opens
        else:
            self.title.setFocusPolicy(Qt.NoFocus)
            self.title.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._open = None
        self.set_open(opens)

    def add_to_head(self, widget):
        """Something small at the right end of the title line."""
        self._head.addWidget(widget)

    def is_open(self):
        return self._open

    def set_open(self, on, keep=False):
        """*keep*: somebody wants it so, next time too."""
        if on == self._open:
            return
        self._open = on
        self._inside.setVisible(on)
        if self._name:
            self.title.setIcon(icons.icon("down" if on else "right", "#8a8a8a", 11))
            self.title.setAccessibleDescription(tr("open") if on else tr("folded"))
            if keep:
                kept = load_setting(_KEPT, {})
                save_setting(_KEPT, {**(kept if isinstance(kept, dict) else {}), self._name: on})
        self._show_summary()
        self.opened.emit(on)

    def set_summary(self, text):
        """What the contents are set to, in a few words; seen while it is folded."""
        self._summary = text
        self._show_summary()

    def _show_summary(self):
        self._line.setText("" if self._open else self._summary)
