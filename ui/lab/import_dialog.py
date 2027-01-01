"""Shows what tables and shot lists would bring into the project, before they do."""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget)

from lab import LabError, imports, shot_lists, tables
from lab.units import clock, seconds
from lab.wording import with_unit
from ui.lab import style
from ui.widgets.allow import allow
from utils.language import counted, tr

FILES = tr("Tables, shot lists and subtitles (*.csv *.tsv *.txt *.json *.edl *.srt *.vtt);;"
           "All files (*)")
_ID = Qt.UserRole
_WORDS = {"Shot": ("1 shot", "{n} shots"), "Annotation": ("1 section", "{n} sections"),
          "Measurement": ("1 measurement", "{n} measurements"), "Track": ("1 track", "{n} tracks"),
          "Category": ("1 word", "{n} words"), "Group": ("1 group", "{n} groups")}
_UNITS = ((tr("Seconds"), "seconds"), (tr("Frames"), "frames"), (tr("Timecode"), "timecode"),
          (tr("Tenths of a second"), "tenths"))
_SHOWN = 100                    # rows of the preview, and sentences about problems


def summary(plan):
    """What would come into the project, in one sentence."""
    parts = [counted(plan.counts()[name], *words) for name, words in _WORDS.items()
             if plan.counts()[name]]
    members = sum(len(entries) for entries in plan.members.values())
    if members:
        parts.append(counted(members, "1 place in a group", "{n} places in groups"))
    text = tr("New: {join}.", join=', '.join(parts)) if parts else tr("Nothing in it is new.")
    if plan.same:
        text += tr(" {same} are here already and the same.", same=plan.same)
    if plan.conflicts:
        text += counted(len(plan.conflicts), " 1 differs, see below.", " {n} differ, see below.")
    return text


class ImportDialog(QDialog):
    """Tables of the Lab, or one shot list from another program."""

    def __init__(self, session, paths, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Import"))
        self.resize(660, 560)
        self.session = session
        self.plan = None
        self.is_list = False
        self._taken = set()             # conflicts where the table is right
        self._films = {}                # id in the table -> its box
        self._tables, self._path, self._left_out = [], "", []
        self._filling = True

        self.head = QLabel()
        self.head.setWordWrap(True)
        self.head.setStyleSheet("font-weight: bold")
        self.about = QWidget()          # of a list, or the films that aren't known
        self.form = QFormLayout(self.about)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.preview = QTableWidget(0, 5)
        self.preview.setTabKeyNavigation(False)
        self.preview.setHorizontalHeaderLabels(["", tr("Start"), tr("Length"), tr("Name"),
                                                tr("Note")])
        self.preview.setAccessibleName(tr("Shots in the list"))
        self.preview.verticalHeader().hide()
        self.preview.verticalHeader().setDefaultSectionSize(22)
        self.preview.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.preview.horizontalHeader().setStretchLastSection(True)
        self.preview.setEditTriggers(QTableWidget.NoEditTriggers)
        self.words = QLabel()
        self.words.setWordWrap(True)
        self.differ = QWidget()
        self.differences = QTreeWidget()
        self.differences.setColumnCount(3)
        self.differences.setHeaderLabels([tr("Take from the table"), tr("Here"),
                                          tr("In the table")])
        self.differences.setStyleSheet(style.TICKS)
        self.differences.setAccessibleName(tr("What differs"))
        self.differences.itemChanged.connect(self._on_tick)
        every = QCheckBox(tr("Take all"))
        every.clicked.connect(self._take_all)
        self.every = every
        below = QVBoxLayout(self.differ)
        below.setContentsMargins(0, 0, 0, 0)
        above = QHBoxLayout()
        above.addWidget(QLabel(tr("What isn't ticked stays as it is here.")), 1)
        above.addWidget(every)
        below.addLayout(above)
        below.addWidget(self.differences)
        self.problems = QPlainTextEdit()
        self.problems.setReadOnly(True)
        self.problems.setMaximumHeight(110)
        self.problems.setAccessibleName(tr("Problems"))
        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.take = QPushButton(tr("Import"))
        self.buttons.addButton(self.take, QDialogButtonBox.AcceptRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        column = QVBoxLayout(self)
        column.setSpacing(10)
        for widget in (self.head, self.about):
            column.addWidget(widget)
        column.addWidget(self.preview, 2)
        column.addWidget(self.words)
        column.addWidget(self.differ, 3)
        column.addWidget(self.problems)
        column.addStretch(0)
        column.addWidget(self.buttons)

        self._read(paths)
        self._filling = False
        self.renew()
        # An analysis that ends meanwhile can bring shots
        session.changed.connect(self.renew)
        session.replaced.connect(self.reject)

    # -- reading ------------------------------------------------------------------------

    def _read(self, paths):
        """Look at the files.  Raises LabError if they don't go together."""
        names = [os.path.basename(path) for path in paths]
        lists = [path for path in paths if path.lower().endswith(".edl")]
        found = [tables.read(path) for path in paths if path not in lists]
        self._tables = [table for table in found if imports.kind_of(table)]
        self._left_out = [table.name for table in found if imports.is_calculated(table)]
        others = [table for table in found if not imports.kind_of(table)
                  and table.name not in self._left_out]
        self.head.setText(names[0] if len(names) == 1 else tr("{names} tables", names=len(names)))
        self.head.setToolTip("\n".join(names))
        if not lists and not others:
            if not self._tables:
                raise LabError(tr("This is calculated from the other tables, so there is nothing "
                                  "to import. Take observations, shots, groups or the codebook"))
            self._make_films()
            return
        if len(paths) > 1:
            strange = os.path.basename(lists[0]) if lists else others[0].name
            raise LabError(tr("{strange} isn't a table of the Lab. Import lists of shots from "
                              "other programs one at a time", strange=strange))
        if not self.session.project.sources:
            raise LabError(tr("Add the film first, so that the shots have something to belong to"))
        self.is_list = True
        self.resize(660, 760)
        self._path = paths[0]
        self._tables = others
        self._make_list()

    @staticmethod
    def _box(name, entries, value=None):
        box = QComboBox()
        box.setAccessibleName(name)
        for title, entry in entries:
            box.addItem(title, entry)
        box.setCurrentIndex(max(0, box.findData(value)))
        return box

    def _film_entries(self):
        return [(source.title, source.id) for source in self.session.project.sources.values()]

    def _make_films(self):
        """A box for each film that the project doesn't know."""
        plan = imports.plan(self.session.project, self._tables)
        for name, (title, rows) in plan.films.items():
            box = self._box(tr("Film for {title}", title=title), [
                (counted(rows, "Leave out (1 row)", "Leave out ({n} rows)"), ""),
                *self._film_entries()])
            box.activated.connect(lambda _: self.renew())
            self._films[name] = box
        if self._films:
            words = QLabel(tr("These films aren't in the project. Which ones are they?"))
            words.setWordWrap(True)
            self.form.addRow(words)
        for name, box in self._films.items():
            self.form.addRow(f"“{plan.films[name][0]}”:", box)

    def _make_list(self):
        self.film = self._box(tr("Film"), self._film_entries(), self.session.source_id)
        self.form.addRow(tr("Film:"), self.film)
        fields = [self.film]
        self.first = QLineEdit()
        self.first.setAccessibleName(tr("The film begins at"))
        self.first.editingFinished.connect(self.renew)
        if self._tables:
            guess = shot_lists.guess_columns(self._tables[0])
            columns = [(tr("None", sense="column"), ""), *((name, name) for name in self._tables[0].columns)]
            self.start = self._box(tr("Column with the start"), columns, guess.start)
            self.end = self._box(tr("Column with the end"), columns, guess.end)
            self.length = self._box(tr("Column with the length"), columns, guess.length)
            self.unit = self._box(tr("Unit"), _UNITS, guess.unit)
            self.included = QCheckBox(tr("The end is the last frame of the shot, not the next one"))
            self.included.toggled.connect(self.renew)
            self.form.addRow(tr("Start of a shot:"), self.start)
            self.form.addRow(tr("End:"), self.end)
            self.form.addRow("", self.included)
            self.form.addRow(tr("Or only its length:"), self.length)
            self.form.addRow(tr("Times are in:"), self.unit)
            self.first.setPlaceholderText(tr("0. Or 1, if frames are counted from 1"))
            fields += [self.start, self.end, self.length, self.unit]
        else:
            self.first.setPlaceholderText(tr("Where the list begins. Or a timecode, 01:00:00:00"))
        self.form.addRow(tr("The film begins at:"), self.first)
        for box in fields:
            box.activated.connect(lambda _: self.renew())

    def _columns(self):
        return shot_lists.Columns(
            self.start.currentData(), self.end.currentData(), self.length.currentData(),
            self.unit.currentData(), self.included.isChecked(), self.first.text().strip())

    def _plan(self):
        """The plan for what is set, and the shots of a list."""
        project = self.session.project
        if not self.is_list:
            films = {name: box.currentData() for name, box in self._films.items()}
            return imports.plan(project, self._tables, films), ()
        source = project.sources.get(self.film.currentData())
        if source is None:
            raise LabError(tr("The film isn't in the project any more"))
        if self._tables:
            by_start = bool(self.start.currentData())
            allow(self.length, not by_start, tr("Only when the list has no beginnings"))
            for field in (self.end, self.included, self.first):
                allow(field, by_start, tr("Say first which column has the beginnings"))
            found = shot_lists.shots_in(self._tables[0], source, self._columns())
        else:
            found = shot_lists.read_edl(self._path, source, self.first.text().strip() or None)
        return imports.plan_shots(project, source.id, found.shots, found.problems), found.shots

    # -- showing ------------------------------------------------------------------------

    def renew(self, *_):
        """Plan again and show it."""
        if self._filling:
            return
        self._filling = True
        try:
            self.plan, shots = self._plan()
            text = self._list_summary(shots) if self.is_list else summary(self.plan)
            if self._left_out:
                text += tr(" Calculated tables aren't read: {join}.",
                           join=', '.join(self._left_out))
        except LabError as error:
            self.plan, shots, text = None, (), str(error)
        self.words.setText(text)
        self._show_shots(shots)
        self._show_conflicts()
        sentences = self.plan.problems if self.plan else ()
        more = len(sentences) - _SHOWN
        self.problems.setPlainText("\n".join([*sentences[:_SHOWN], *(
            [tr("And {more} more", more=more)] if more > 0 else [])]))
        self.problems.setVisible(bool(sentences))
        self.about.setVisible(self.form.rowCount() > 0)
        self._filling = False
        self._check()

    def _list_summary(self, shots):
        text = counted(len(shots), "1 shot in the list.", "{n} shots in the list.")
        here = len(self.session.project.in_source("shots", self.film.currentData()))
        if not self.plan.conflicts:
            return text if self.plan.new else tr("{words} The film has the same ones already.",
                                                 words=text)
        return (tr("{words} The film has {count} already. Tick them to put the list in their "
                   "place. Shots with the same frames keep their notes and groups.", words=text,
                   count=counted(here, *_WORDS["Shot"])))

    def _show_shots(self, shots):
        self.preview.setVisible(self.is_list)
        source = self.session.project.sources.get(self.film.currentData()) if shots else None
        self.preview.setRowCount(min(len(shots), _SHOWN))
        for row, shot in enumerate(shots[:_SHOWN]):
            texts = (str(row + 1), clock(shot.start, source.fps), with_unit(
                seconds(shot.end - shot.start, source.fps), "s"), shot.label, shot.note)
            for column, text in enumerate(texts):
                self.preview.setItem(row, column, QTableWidgetItem(text))

    def _show_conflicts(self):
        conflicts = self.plan.conflicts if self.plan else ()
        self._taken &= {conflict.id for conflict in conflicts}
        self.differences.clear()
        for conflict in conflicts:
            entry = QTreeWidgetItem(self.differences, [conflict.title])
            entry.setData(0, _ID, conflict.id)
            entry.setToolTip(0, conflict.title)
            entry.setCheckState(0, Qt.Checked if conflict.id in self._taken else Qt.Unchecked)
            for difference in conflict.differences:
                line = QTreeWidgetItem(entry, [str(text) for text in difference])
                line.setFlags(Qt.ItemIsEnabled)
                for column, text in enumerate(difference):
                    line.setToolTip(column, str(text))
        self.differences.expandAll()
        for column, width in enumerate((280, 150)):
            self.differences.setColumnWidth(column, width)
        self.differ.setVisible(bool(conflicts))

    def _on_tick(self, entry, _column):
        if not self._filling and entry.data(0, _ID):
            change = self._taken.add if entry.checkState(0) == Qt.Checked else \
                self._taken.discard
            change(entry.data(0, _ID))
            self._check()

    def _take_all(self, on):
        for index in range(self.differences.topLevelItemCount()):
            self.differences.topLevelItem(index).setCheckState(
                0, Qt.Checked if on else Qt.Unchecked)

    def _check(self):
        """There must be something to do."""
        plan = self.plan
        allow(self.take, plan is not None and (
            plan.new or plan.words or plan.members or self._taken),
              tr("There is nothing new in this file"))
        self.every.setChecked(plan is not None and bool(plan.conflicts)
                              and len(self._taken) == len(plan.conflicts))

    # -- doing it -----------------------------------------------------------------------

    def accept(self):
        self.renew()                    # a field may have been left just now
        if not self.take.isEnabled():
            return
        self.session.changed.disconnect(self.renew)
        self.session.replaced.disconnect(self.reject)
        plan, taken = self.plan, set(self._taken)
        problems = self.session.attempt(imports.apply, self.session.history, plan, taken)
        if problems is not None:        # else the reason is shown already
            new = len(plan.new) + sum(len(entries) for entries in plan.members.values())
            text = tr("Imported: {new} new, {taken} changed", new=new, taken=len(taken))
            if problems:
                text += tr(". Not everything: {join}", join='. '.join(problems[:3]))
            self.session.message.emit(text)
        super().accept()
