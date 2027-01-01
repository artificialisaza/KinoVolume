"""Shows where the lines of a subtitle file would come in a film, before they do."""

import os
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)
from ui.widgets.allow import allow

from lab import LabError, imports, subtitles
from lab.units import clock, seconds
from lab.wording import number, with_unit
from ui.widgets.number_field import NumberField
from utils.language import counted, tr

_LANGUAGE = re.compile(r"\.([a-z]{2})(?:-[a-z]{2,4})?\.\w+$", re.IGNORECASE)     # film.es.srt
_LONGEST = 24 * 3600            # seconds that they can be moved


class SubtitleDialog(QDialog):
    """One subtitle file, for one film."""

    def __init__(self, session, path, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Import subtitles"))
        self.resize(660, 640)
        self.session = session
        self.plan = None
        self._lines = subtitles.read(path)
        if not session.project.sources:
            raise LabError(tr("Add the film first, so that the subtitles have something to "
                              "belong to"))
        name = os.path.basename(path)
        head = QLabel(name)
        head.setStyleSheet("font-weight: bold")
        head.setWordWrap(True)

        self.film = QComboBox()
        for source in session.project.sources.values():
            self.film.addItem(source.title, source.id)
        self.film.setCurrentIndex(max(0, self.film.findData(_film_of(name, session))))
        self.name = QLineEdit(_name_of(name))
        self.shift = NumberField()
        self.shift.setRange(-_LONGEST, _LONGEST)
        self.shift.setDecimals(2)
        self.shift.setSingleStep(0.1)
        self.shift.setSuffix(" s")
        self.shift.setToolTip(tr("More than 0 shows them later, less than 0 earlier"))
        here = QPushButton(tr("First One Here"))
        here.setToolTip(tr("Move all, so that the first one begins at the frame that the Lab "
                           "shows now"))
        here.setAutoDefault(False)
        here.clicked.connect(self._put_here)
        self.speed = QComboBox()
        self.speed.addItem(tr("This film"), None)
        for rate in subtitles.RATES:
            self.speed.addItem(tr("A copy with {fps} frames per second",
                                  fps=number(float(rate), 5)), rate)
        self.speed.setToolTip(tr("If they fit at the beginning and are further off the longer the "
                                 "film lasts, they were made for a copy with another speed"))
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        beside = QHBoxLayout()
        beside.addWidget(self.shift, 1)
        beside.addWidget(here)
        for title, field, row in (
                (tr("Film"), self.film, self.film), (tr("Name of the track"), self.name, self.name),
                (tr("Move by"), self.shift, beside), (tr("Made for"), self.speed, self.speed)):
            field.setAccessibleName(title)
            form.addRow(tr("{title}:", title=title), row)

        self.preview = QTableWidget(0, 3)
        self.preview.setTabKeyNavigation(False)
        self.preview.setAccessibleName(tr("Subtitles"))
        self.preview.setHorizontalHeaderLabels([tr("Start"), tr("Length"), tr("Text")])
        self.preview.verticalHeader().hide()
        self.preview.verticalHeader().setDefaultSectionSize(22)
        self.preview.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.preview.horizontalHeader().setStretchLastSection(True)
        self.preview.setEditTriggers(QTableWidget.NoEditTriggers)
        self.preview.setSelectionBehavior(QTableWidget.SelectRows)
        self.preview.setToolTip(tr("Click one to see its frame in the Lab, and whether it fits"))
        self.preview.cellClicked.connect(self._show)
        self.words = QLabel()
        self.words.setWordWrap(True)
        self.problems = QPlainTextEdit()
        self.problems.setReadOnly(True)
        self.problems.setMaximumHeight(80)
        self.problems.setAccessibleName(tr("Problems"))
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.take = QPushButton(tr("Import"))
        buttons.addButton(self.take, QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column = QVBoxLayout(self)
        column.setSpacing(10)
        column.addWidget(head)
        column.addLayout(form)
        column.addWidget(self.preview, 1)
        for widget in (self.words, self.problems, buttons):
            column.addWidget(widget)

        self.renew()
        self.film.activated.connect(self.renew)
        self.speed.activated.connect(self.renew)
        self.shift.valueChanged.connect(self.renew)
        self.name.textChanged.connect(self.renew)
        session.replaced.connect(self.reject)

    def _source(self):
        return self.session.project.sources.get(self.film.currentData())

    def renew(self, *_):
        """Calculate the times again and show them."""
        source, found = self._source(), []
        try:
            if source is None:
                raise LabError(tr("The film isn't in the project any more"))
            found, problems = subtitles.sections(self._lines, source, self.shift.value(),
                                                 self.speed.currentData())
            self.plan = imports.plan_subtitles(self.session.project, source.id, found,
                                               self.name.text(), problems)
            if self.plan.same:
                text = tr("The film has the same ones already.")
            else:
                text = counted(len(found), "1 subtitle", "{n} subtitles") + tr(
                    ", from {start} to {end} of {whole}.", start=_time(found[0][0], source),
                    end=_time(found[-1][1], source), whole=_time(source.frame_count, source))
                name = next((item.name for item in self.plan.new if hasattr(item, "name")), "")
                if name and name != self.name.text().strip():
                    text += tr(" The track will be called “{name}”.", name=name)
        except LabError as error:
            self.plan, text = None, str(error)
        self.words.setText(text)
        self.preview.setRowCount(len(found))
        for row, (start, end, said) in enumerate(found):
            for column, words in enumerate((clock(start, source.fps), with_unit(
                    seconds(end - start, source.fps), "s"), said)):
                cell = QTableWidgetItem(words)
                cell.setData(Qt.UserRole, start)
                self.preview.setItem(row, column, cell)
        self.problems.setPlainText("\n".join(self.plan.problems if self.plan else ()))
        self.problems.setVisible(bool(self.plan and self.plan.problems))
        allow(self.take, self.plan and self.plan.new, tr("There is nothing new in this file"))

    def _put_here(self):
        """Move them all: the first one begins at the frame on screen."""
        source = self._source()
        if source is None:
            return
        if self.session.source_id != source.id:
            self.session.show_film(source.id)
        speed = self.speed.currentData()
        first = self._lines[0].start * (speed / source.fps if speed else 1)
        self.shift.setValue(float(seconds(self.session.cursor.frame, source.fps) - first))

    def _show(self, row, _column):
        if self._source() is not None:
            self.session.show_film(self.film.currentData())
            self.session.go_to(self.preview.item(row, 0).data(Qt.UserRole))

    def accept(self):
        if self.plan is None or not self.plan.new:
            return
        self.session.replaced.disconnect(self.reject)
        plan = self.plan
        if self.session.attempt(imports.apply, self.session.history, plan) is not None:
            said = sum(hasattr(item, "start") for item in plan.new)
            self.session.show_film(self.film.currentData())
            self.session.message.emit(counted(
                said, "1 subtitle imported", "{n} subtitles imported. The filter of the table "
                "“Observations” finds words in them"))
        super().accept()


def _time(frame, source):
    return clock(frame, source.fps).split(".")[0]


def _name_of(file_name):
    """What to call the track, with the language if the name of the file says it."""
    language = _LANGUAGE.search(file_name)
    return tr("Subtitles") + (f" {language.group(1).lower()}" if language else "")


def _film_of(file_name, session):
    """The film whose name the file begins with, or else the one on screen."""
    def begins(source):
        stem = os.path.splitext(source.name)[0].casefold()
        return len(stem) if stem and file_name.casefold().startswith(stem) else 0
    best = max(session.project.sources.values(), key=begins)
    return best.id if begins(best) else session.source_id
