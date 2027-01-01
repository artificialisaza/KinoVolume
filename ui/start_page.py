"""What the window shows before a film is open: the ways to begin."""

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from utils import language, recent
from utils.language import tr

_STYLE = """
QLabel#startTitle { color: #e8e8e8; font-size: 26px; font-weight: 600; }
QLabel#startHint { color: #8c8c8c; font-size: 13px; }
QLabel#startHead { color: #b0b0b0; font-size: 12px; font-weight: 600; }
QPushButton#quiet { background: transparent; border: none; color: #9a9a9a; padding: 4px 10px; }
QPushButton#quiet:hover { color: #ffffff; }
QPushButton#quiet:checked { color: #ffffff; font-weight: 600; }
QListWidget { background: transparent; border: none; color: #d8d8d8; font-size: 13px;
              outline: 0; }
QListWidget::item { padding: 6px 8px; border-radius: 4px; }
QListWidget::item:hover { background: #2d2d2d; }
QListWidget::item:selected { background: #4a2828; color: #ffffff; }
"""
_ROW = 30


class StartPage(QWidget):
    """Only asks; ``ui/session_desk.py`` does what is asked for."""

    film_wanted = Signal()
    session_wanted = Signal()
    go_on_wanted = Signal()
    recent_wanted = Signal(str, str)  # kind, path
    first_steps_wanted = Signal()
    language_wanted = Signal(str)     # a code of utils/language.py
    settings_wanted = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(_STYLE)
        outer = QHBoxLayout(self)
        outer.addStretch(1)
        box = QFrame()
        box.setFixedWidth(460)
        self._box = QVBoxLayout(box)
        self._box.setSpacing(10)
        outer.addWidget(box)
        outer.addStretch(1)

        self._box.addStretch(2)
        title = QLabel(tr("Open a film to begin"))
        title.setObjectName("startTitle")
        title.setAlignment(Qt.AlignCenter)
        self._box.addWidget(title)
        self._box.addWidget(self._hint(tr("Or drop a film, a session or a result folder here.")))
        self._box.addSpacing(8)

        row = QHBoxLayout()
        self.film_button = QPushButton(tr("Open Film…"))
        self.film_button.setObjectName("generateButton")
        self.film_button.clicked.connect(self.film_wanted)
        self.session_button = QPushButton(tr("Open Session…"))
        self.session_button.setToolTip(
            tr("A session brings back the film, the settings and the results together"))
        self.session_button.clicked.connect(self.session_wanted)
        self.session_button.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.MinimumExpanding)
        row.addWidget(self.film_button, 3)
        row.addWidget(self.session_button, 2)
        self._box.addLayout(row)

        self.go_on_button = QPushButton()
        self.go_on_button.setToolTip(tr("The film, the settings and the results of the last time"))
        self.go_on_button.clicked.connect(self.go_on_wanted)
        self._box.addWidget(self.go_on_button)

        self._box.addSpacing(8)
        self.first_hint = self._hint(
            tr("New here? In ten small steps you make a first volume, with a short film that comes "
               "with KinoVolume."))
        self._box.addWidget(self.first_hint)
        self.first_button = QPushButton(tr("First Steps with an Example Film"))
        self.first_button.clicked.connect(self.first_steps_wanted)
        self._box.addWidget(self.first_button)

        self._box.addSpacing(8)
        self.recent_head = QLabel(tr("Recent"))
        self.recent_head.setObjectName("startHead")
        self._box.addWidget(self.recent_head)
        self.recent_list = QListWidget()
        self.recent_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent_list.setTextElideMode(Qt.ElideMiddle)
        self.recent_list.itemClicked.connect(self._on_recent)
        self.recent_list.itemActivated.connect(self._on_recent)
        self._box.addWidget(self.recent_list)
        self._box.addStretch(3)
        self._box.addLayout(self._foot())
        self.refresh("")

    def _foot(self):
        """The languages, each by its own name, and the way to all settings."""
        row = QHBoxLayout()
        row.setSpacing(2)
        row.addStretch()
        self.languages = {}
        for code, name in language.LANGUAGES.items():
            button = self.languages[code] = QPushButton(name)
            button.setObjectName("quiet")
            button.setCheckable(True)
            button.setChecked(code == language.language())
            button.clicked.connect(lambda _=False, code=code: self._on_language(code))
            row.addWidget(button)
        row.addSpacing(14)
        self.settings_button = QPushButton(tr("Settings…"))
        self.settings_button.setObjectName("quiet")
        self.settings_button.clicked.connect(self.settings_wanted)
        row.addWidget(self.settings_button)
        row.addStretch()
        return row

    def _on_language(self, code):
        for other, button in self.languages.items():        # the one that is spoken now
            button.setChecked(other == language.language())
        self.language_wanted.emit(code)

    @staticmethod
    def _hint(text):
        label = QLabel(text)
        label.setObjectName("startHint")
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        return label

    def refresh(self, last, new=False):
        """*last* says what the last time was about; empty if it isn't known.

        *new*: nobody saw the first steps yet.
        """
        self.first_hint.setVisible(new)
        self.go_on_button.setText(tr("Go On: {last}", last=last))
        self.go_on_button.setVisible(bool(last))
        self.recent_list.clear()
        for kind, path in recent.entries()[:7]:
            name = os.path.basename(path)
            if kind == recent.SESSION:
                name = tr("{value}  ·  session", value=os.path.splitext(name)[0])
            row = QListWidgetItem(name)
            row.setData(Qt.UserRole, (kind, path))
            row.setToolTip(path)
            self.recent_list.addItem(row)
        count = self.recent_list.count()
        self.recent_list.setFixedHeight(_ROW * count + 4)
        self.recent_list.setVisible(count > 0)
        self.recent_head.setVisible(count > 0)

    def _on_recent(self, row):
        self.recent_wanted.emit(*row.data(Qt.UserRole))
