"""Asks what a program should look and listen for, and says how far to trust it."""

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QLabel,
    QPushButton, QVBoxLayout)

from lab import on_screen, speech_music
from processing import models
from processing.picture_finder import PeopleCache, ThingsCache, find_people, find_things
from processing.speech_finder import ScoreCache
from processing.speech_finder import find as find_in_sound
from ui.lab.parts import head
from ui.widgets.allow import allow
from utils.language import counted, tr
from utils.settings import load_setting, save_setting

_LAST = "lab_find"
_COLUMNS, _COLUMN_WIDTH = 3, 138        # of boxes to tick


@dataclass(frozen=True)
class Finder:
    """What one model finds.  *look* gives numbers, *put* makes sections of them."""

    name: str
    title: str
    kinds: dict                         # name -> title
    about: str
    model: models.Model
    look: object                        # (path, source, cache, progress) -> numbers
    cache: object                       # (path of the project) -> cache
    put: object                         # (history, film, numbers, kinds, sensitivity)


FINDERS = (
    Finder("sound", tr("In the sound"), speech_music.TITLES,
           tr("Singing, and speech under music, are often missed."),
           models.YAMNET, find_in_sound, ScoreCache, speech_music.put),
    Finder("people", tr("In the picture"),
           {name: kind.title for name, kind in on_screen.PEOPLE.items()},
           tr("Dark faces, faces in profile, backs and people far away are often missed."),
           models.YUNET, find_people, PeopleCache, on_screen.put),
    Finder("things", "",
           {name: kind.title for name, kind in on_screen.THINGS.items()},
           tr("Less than half of the animals and about half of the vehicles are found."),
           models.YOLOX, find_things, ThingsCache, on_screen.put_things),
)

_SENSITIVITY = (("few", tr("Only what is clear")), ("normal", tr("Normal", sense="search")),
                ("many", tr("Also what is doubtful")))


class FindDialog(QDialog):
    """Starts the search for one film or for all; it runs in the background."""

    def __init__(self, session, explain, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle(tr("Find automatically"))
        self.setMinimumWidth(440)
        intro = QLabel(tr(
            "A program marks these as sections of their own tracks. They stay marked as found "
            "automatically until you say that they are right or change them. It makes mistakes: "
            "check what you want to count."))
        intro.setWordWrap(True)
        column = QVBoxLayout(self)
        column.setSpacing(10)
        column.addWidget(intro)

        last = load_setting(_LAST)
        last = last if isinstance(last, dict) else {}
        self.boxes = {}
        for finder in FINDERS:
            if finder.title:
                column.addLayout(head(finder.title))
            grid = QGridLayout()
            grid.setHorizontalSpacing(0)
            for index, (name, title) in enumerate(finder.kinds.items()):
                box = QCheckBox(title)
                box.setChecked(name in last.get("kinds", ("speech", "music")))
                box.toggled.connect(self.renew)
                self.boxes[name] = box
                grid.addWidget(box, index // _COLUMNS, index % _COLUMNS)
            for place in range(_COLUMNS):
                grid.setColumnMinimumWidth(place, _COLUMN_WIDTH)
                grid.setColumnStretch(place, 1)
            column.addLayout(grid)
            about = QLabel(finder.about)
            about.setWordWrap(True)
            about.setEnabled(False)
            column.addWidget(about)

        self.films = QComboBox()
        self.films.addItem(session.source.title, "this")
        here = [source_id for source_id in session.project.sources if session.file_of(source_id)]
        if len(here) > 1:
            self.films.addItem(counted(len(here), "1 film", "All {n} films"), "all")
        self.sensitivity = QComboBox()
        for name, title in _SENSITIVITY:
            self.sensitivity.addItem(title, name)
        self.sensitivity.setCurrentIndex(
            max(0, self.sensitivity.findData(last.get("sensitivity", "normal"))))
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        for title, field in ((tr("Film"), self.films), (tr("Find"), self.sensitivity)):
            field.setAccessibleName(title)
            form.addRow(tr("{title}:", title=title), field)
        self.films.currentIndexChanged.connect(self.renew)
        column.addLayout(form)

        self.words = QLabel()
        self.words.setWordWrap(True)
        self.words.setTextInteractionFlags(Qt.TextSelectableByMouse)
        column.addWidget(self.words)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.find = QPushButton(tr("Find"))
        self.find.setDefault(True)
        buttons.addButton(self.find, QDialogButtonBox.AcceptRole)
        more = QPushButton(tr("How It Works"))
        more.setAutoDefault(False)
        more.clicked.connect(lambda: explain(
            f"{(self._wanted() or [(FINDERS[0], [])])[0][0].name}_found"))
        buttons.addButton(more, QDialogButtonBox.HelpRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addStretch(1)
        column.addWidget(buttons)
        session.replaced.connect(self.reject)
        self.renew()

    def _wanted(self):
        """``[(finder, names of its kinds)]`` of what is ticked."""
        found = [(finder, [name for name in finder.kinds if self.boxes[name].isChecked()])
                 for finder in FINDERS]
        return [(finder, names) for finder, names in found if names]

    def renew(self, *_):
        wanted = self._wanted()
        allow(self.find, wanted, tr("Tick what should be found first"))
        missing = [finder.model for finder, _ in wanted if not models.is_here(finder.model)]
        text = tr("Everything happens on this computer.") if not missing else tr(
            "The first time it needs {models}, fetched from {host} ({size} MB). After that no "
            "internet is needed. Nothing of the film leaves this computer.",
            models=tr(" and ").join(model.name for model in missing),
            host=tr(" and ").join(dict.fromkeys(model.host for model in missing)),
            size=round(sum(model.megabytes for model in missing), 1))
        kinds = [name for _, names in wanted for name in names]
        if "scale" in kinds and not all(on_screen.has_shots(self.session.project, film)
                                        for film in self._chosen()):
            text = tr("The shot scale is said for each shot: find the cuts first, with “Analyse”. "
                      "Films without shots get none.") + "\n\n" + text
        self.words.setText(text)
        self._grow()

    def _grow(self):
        """A window doesn't get higher by itself when a text in it gets longer."""
        self.ensurePolished()
        needed = self.layout().totalHeightForWidth(self.width())
        if needed > self.height():
            self.resize(self.width(), needed)

    def showEvent(self, event):
        super().showEvent(event)
        self._grow()

    def _chosen(self):
        session = self.session
        return [session.source_id] if self.films.currentData() == "this" else [
            source_id for source_id in session.project.sources if session.file_of(source_id)]

    def accept(self):
        wanted = self._wanted()
        if not wanted:
            return
        self.session.replaced.disconnect(self.reject)
        sensitivity = self.sensitivity.currentData()
        save_setting(_LAST, {"kinds": [name for _, names in wanted for name in names],
                             "sensitivity": sensitivity})
        for source_id in self._chosen():
            for finder, names in wanted:
                self.session.find_things(source_id, finder, names, sensitivity)
        super().accept()
