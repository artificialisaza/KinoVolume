"""The first minutes: what the Lab shows while there is nothing, or not much, to study yet."""

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget)

from ui import icons
from ui.lab.parts import FlowRow
from ui.widgets.short_label import ShortLabel
from utils.language import tr
from utils.settings import load_setting, save_setting

_CLOSED = "lab_first_steps_closed"
_WIDE = 560
ADD, ANALYSE, WORDS = "add_film", "analyse", "words"
#: What to do first: (name, title, text, button)
STEPS = (
    (ADD, tr("Add a film"), tr("Choose one, or drop it on this window."), tr("Add a Film…")),
    (ANALYSE, tr("Analyse it"), tr("KinoVolume finds the shots and measures light and colour."),
     tr("Analyse the Film")),
    (WORDS, tr("Say what is there"), tr("Put your own words on shots, and compare films by them."),
     tr("Add a First Word")))
#: What a page is for, while there is no film
_PAGES = {
    "one_film": (tr("Study a film"), ""),
    "films": (tr("Films side by side"),
              tr("All films as strips, with what they have in common in the same colour.")),
    "sections": (tr("Sections as volumes"),
                 tr("Shots, words or whole films as small volumes, beside each other.")),
    "pictures": (tr("One picture for each shot"),
                 tr("Stills, averages or movement, to see a whole film at once.")),
    "charts": (tr("Charts of your films"),
               tr("Shot lengths, words, light and colour, drawn to be printed."))}
#: What a page lacks while there is a film: (text, button, what it does)
_ANALYSIS = tr("Find the shots now"), ANALYSE
_HINTS = {
    "one_film": (tr("This film wasn't analysed yet. That gives its cuts, brightness and colour."),
                 tr("Analyse the Film"), ANALYSE),
    "films": (tr("Words and groups give these strips their colours. There are none yet."),
              tr("Put Words on a Film"), "one_film"),
    "sections": (tr("Only whole films can be shown so far. An analysis finds the shots."),
                 *_ANALYSIS),
    "pictures": (tr("Only whole films can be shown so far. An analysis finds the shots."),
                 *_ANALYSIS),
    "charts": (tr("Most charts count shots, and none were found yet."), *_ANALYSIS)}
_STEPS = "steps"


def done(project):
    """Which of the steps were done, as their names."""
    return {name for name, is_done in (
        (ADD, project.sources), (ANALYSE, project.shots),
        (WORDS, project.annotations or project.groups)) if is_done}


def _mark(number, is_done):
    """The number of a step, or its tick."""
    mark = QLabel(str(number))
    mark.setObjectName("stepDone" if is_done else "stepNumber")
    mark.setFixedSize(24, 24)
    mark.setAlignment(Qt.AlignCenter)
    if is_done:
        mark.setPixmap(icons.icon("check", "#e0e0e0", 15).pixmap(QSize(15, 15)))
        mark.setAccessibleName(tr("Done"))
    return mark


def _button(text, work, name=""):
    button = QPushButton(text)
    button.setObjectName(name)
    button.clicked.connect(lambda _=False: work())
    return button


class Welcome(QWidget):
    """Instead of a page, as long as the project has no film."""

    asked = Signal(str)                 # a command of ``ui/commands.py``, or "example"
    film_wanted = Signal(str)           # the path of the film that is open in the other views

    def __init__(self, parent=None):
        super().__init__(parent)
        self._film = ""
        card = QWidget()
        card.setMaximumWidth(_WIDE)
        self.title, self.text = QLabel(), QLabel()
        self.title.setObjectName("welcomeTitle")
        self.text.setObjectName("aside")
        for label in (self.title, self.text):
            label.setWordWrap(True)
        self.add = _button(tr("Add a Film…"), lambda: self.asked.emit(ADD), "firstButton")
        self.open_film = _button("", lambda: self.film_wanted.emit(self._film), "firstButton")
        self.steps = QWidget()
        rows = QGridLayout(self.steps)
        rows.setContentsMargins(0, 10, 0, 10)
        rows.setHorizontalSpacing(12)
        rows.setVerticalSpacing(16)
        rows.setColumnStretch(1, 1)
        for row, (name, title, text, _) in enumerate(STEPS):
            words = QLabel(title)
            words.setObjectName("stepTitle")
            about = QLabel(text)
            about.setObjectName("aside")
            about.setWordWrap(True)
            column = QVBoxLayout()
            column.setSpacing(2)
            column.addWidget(words)
            column.addWidget(about)
            rows.addWidget(_mark(row + 1, False), row, 0, Qt.AlignTop)
            rows.addLayout(column, row, 1)
        inside = QVBoxLayout(card)
        inside.setSpacing(10)
        for widget in (self.title, self.text, self.steps):
            inside.addWidget(widget)
        inside.addLayout(FlowRow(self.open_film, self.add, gap=8))
        line = QFrame()
        line.setObjectName("thinLine")
        line.setFixedHeight(1)
        inside.addSpacing(6)
        inside.addWidget(line)
        inside.addLayout(FlowRow(
            _button(tr("Open a Project…"), lambda: self.asked.emit("open"), "linkButton"),
            _button(tr("Try the Example Film"), lambda: self.asked.emit("example"), "linkButton"),
            _button(tr("Show Me Around"), lambda: self.asked.emit("lab_steps"), "linkButton"),
            gap=14))
        across = QHBoxLayout()
        across.addStretch(1)
        across.addWidget(card, 20)
        across.addStretch(1)
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 24, 24, 24)
        column.addStretch(2)
        column.addLayout(across)
        column.addStretch(3)
        self.show_page("one_film", "")

    def show_page(self, name, film):
        """*film*: the path of one that could be added at once."""
        title, text = _PAGES[name]
        self._film = film or ""
        self.title.setText(title)
        self.text.setText(text)
        self.text.setVisible(bool(text))
        self.steps.setVisible(name == "one_film")
        self.open_film.setText(tr("Add “{name}”", name=os.path.basename(self._film)))
        self.open_film.setVisible(bool(self._film))
        name = "" if self._film else "firstButton"          # one button stands out
        if self.add.objectName() != name:
            self.add.setObjectName(name)
            self.add.style().unpolish(self.add)
            self.add.style().polish(self.add)


class NextStep(QWidget):
    """A line above a page: the first steps with their ticks, or what the page still needs."""

    asked = Signal(str)                 # the name of a step or of a page

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("nextStep")
        self.setAttribute(Qt.WA_StyledBackground)
        self._shown = None
        self._closed = set()            # pages, and films, whose hint was closed
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(10, 5, 6, 5)
        self._row.setSpacing(8)
        self.button = None
        self.hide()

    def renew(self, page, project, source_id=None, may_analyse=True):
        """Show what comes next on *page*, or nothing.

        *source_id* is the film on screen, which may lack what other films have.
        """
        found = done(project)
        if page == "one_film" and source_id and not project.in_source("shots", source_id):
            found.discard(ANALYSE)      # another film was analysed, not this one
        wanted = None
        if not project.sources or page in self._closed:
            pass
        elif page == "one_film":
            if WORDS not in found and not load_setting(_CLOSED, False):
                wanted = _STEPS, source_id, *sorted(found)
            elif (ANALYSE not in found and source_id and may_analyse
                    and source_id not in self._closed):
                wanted = page, source_id
        elif (WORDS not in found if page == "films" else not project.shots):
            wanted = page, page
        if wanted != self._shown:
            self._shown = wanted
            self._build(found)
        self.setVisible(wanted is not None)

    def _build(self, found):
        while self._row.count():
            widget = self._row.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.button = None
        if self._shown is None:
            return
        name, closes, *_ = self._shown
        if name == _STEPS:
            self._show_steps(found)
        else:
            text, title, name = _HINTS[name]
            words = ShortLabel()
            words.setText(text)
            words.setToolTip(text)
            self._row.addWidget(words, 1)
            self._add_button(title, name)
        close = QToolButton()
        close.setObjectName("infoButton")
        icons.put(close, "close", 13)
        close.setAccessibleName(tr("Close this line"))
        close.setToolTip(tr("Close this line. “Show Me Around the Lab” in the help menu shows "
                            "the way again"))
        close.clicked.connect(lambda: self._close(closes))
        self._row.addWidget(close)

    def _show_steps(self, found):
        following = next(step for step in STEPS if step[0] not in found)
        for number, (name, title, text, button) in enumerate(STEPS, 1):
            self._row.addWidget(_mark(number, name in found))
            words = QLabel(title)
            words.setObjectName("stepTitle" if name == following[0] else "aside")
            words.setToolTip(text)
            self._row.addWidget(words)
            if name == following[0]:
                self._add_button(button, name)
            self._row.addSpacing(10)
        self._row.addStretch(1)

    def _add_button(self, title, name):
        self.button = _button(title, lambda: self.asked.emit(name), "small")
        self._row.addWidget(self.button)

    def _close(self, what):
        """Not again for this page or film; the steps are closed for good."""
        if self._shown[0] == _STEPS:
            save_setting(_CLOSED, True)
        self._closed.add(what)
        self._shown = None
        self.hide()
