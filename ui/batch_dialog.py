"""Asks which films, or which parts of them, get the same volume."""

import os
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QMenu, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from config import SUPPORTED_VIDEO_FORMATS
from lab.topics import GROUPS, NAMES, topics
from models.job import SAME_PART, SAME_TIME, WHOLE, Film, Stretch, notes, plan, stretch_of
from models.presets import BUILT_IN
from processing import estimates
from processing.generation import reason_against
from ui.results_list import readable_size
from ui.widgets.allow import allow
from utils.language import counted, tr

EVERY, MOST = "every", "most"
_FILM, _LENGTH, _PART, _FRAMES, _NOTE = range(5)
_BAD, _DOUBTFUL = "#e08080", "#f0c987"
_STYLE = """
QTableWidget { background: #1e1e1e; border: 1px solid #3c3c3c; color: #e0e0e0;
               gridline-color: #2d2d2d; font-size: 12px; }
QHeaderView::section { background: #2b2b2b; color: #b0b0b0; border: none; padding: 4px 6px; }
QLabel { background: transparent; }
"""


def clock(seconds):
    minutes, seconds = divmod(int(seconds + 1e-6), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def films_in(paths):
    """The films among *paths*; of a folder, those that lie directly in it."""
    found = []
    for path in paths:
        if os.path.isdir(path):
            inside = sorted(entry.path for entry in os.scandir(path)
                            if entry.is_file() and not entry.name.startswith("."))
            found += [name for name in inside if _is_film(name)]
        elif _is_film(path):
            found.append(path)
    return list(dict.fromkeys(os.path.abspath(path) for path in found))


def _is_film(path):
    return os.path.splitext(path)[1].lower() in SUPPORTED_VIDEO_FORMATS


@dataclass(eq=False)
class _Row:
    """*own* is the stretch from the Lab, as ``(first frame, last frame, label)``."""

    path: str
    own: tuple | None = None
    film: Film | None = None
    error: str = ""
    job: object = None


class BatchDialog(QDialog):
    """The jobs are planned while the user chooses, so that the table shows what comes out."""

    def __init__(self, made, marked, presets, values, lab=None, parent=None):
        """*made*: the recipe of the sidebar.  *marked*: the stretch in the open film, or None.

        *values*: what every job gets besides, see ``models.job.Job``.  *lab*: a Lab session.
        """
        super().__init__(parent)
        self.setWindowTitle(tr("Many films"))
        self.setMinimumSize(820, 560)
        self.setStyleSheet(_STYLE)
        self.setAcceptDrops(True)
        self._made, self._marked, self._values, self._lab = made, marked, values, lab
        self._rows = []
        self._reader = QTimer(self)  # one film at a time: the window stays alive
        self._reader.timeout.connect(self._read_next)
        self._build(presets)
        if marked is not None:
            self._rows.append(_Row(marked.film.path, film=marked.film))
        self._refresh()

    # --- the window ---------------------------------------------------------------------

    def _build(self, presets):
        layout = QVBoxLayout(self)
        head = QLabel(tr("The same volume of every film in the list. They are made one after "
                         "another in the background, and you can go on working. Drop films or a "
                         "folder here to add them."))
        head.setWordWrap(True)
        layout.addWidget(head)

        self.table = QTableWidget(0, 5)
        self.table.setTabKeyNavigation(False)
        self.table.setHorizontalHeaderLabels(
            [tr("Film"), tr("Length"), tr("Part"), tr("Frames taken"), tr("To know")])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        header = self.table.horizontalHeader()
        for column, width in ((_LENGTH, 70), (_PART, 170), (_FRAMES, 100), (_NOTE, 200)):
            self.table.setColumnWidth(column, max(width, header.sectionSizeHint(column)))
        header.setSectionResizeMode(_FILM, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._refresh_buttons)
        layout.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.add_btn = QPushButton(tr("Add Films…"))
        self.add_btn.clicked.connect(self._ask_films)
        self.folder_btn = QPushButton(tr("Add Folder…"))
        self.folder_btn.clicked.connect(self._ask_folder)
        self.lab_btn = QPushButton(tr("From the Lab"))
        self.lab_btn.setProperty("menu", True)
        self.lab_menu = QMenu(self.lab_btn)
        self.lab_menu.aboutToShow.connect(self.fill_lab_menu)
        self.lab_btn.setMenu(self.lab_menu)
        has_films = self._lab is not None and bool(self._lab.project.sources)
        self.lab_btn.setEnabled(has_films)
        self.lab_btn.setToolTip(
            tr("The films of the open project, or the parts of them that have the same group,\n"
               "word or label") if has_films else tr("Open a project in the Lab first"))
        self.remove_btn = QPushButton(tr("Remove"))
        self.remove_btn.clicked.connect(self._remove_chosen)
        for button in (self.add_btn, self.folder_btn, self.lab_btn):
            row.addWidget(button)
        row.addStretch()
        row.addWidget(self.remove_btn)
        layout.addLayout(row)

        self.recipe_combo = QComboBox()
        if self._marked is not None:
            self.recipe_combo.addItem(tr("As set at the left ({made})",
                                         made=tr(self._made["mode"])), self._made)
        for mode in BUILT_IN:
            if self.recipe_combo.count():
                self.recipe_combo.insertSeparator(self.recipe_combo.count())
            named = [(tr(name), made) for name, made in BUILT_IN[mode].items()] + [
                (name, presets.get(mode, name)) for name in presets.names(mode)]
            for name, preset in named:
                self.recipe_combo.addItem(f"{tr(mode)}: {name}", preset)
        self.recipe_combo.setToolTip(
            tr("Places follow the size of each frame; the width of a slit stays the same"))

        self.part_combo = QComboBox()
        self.part_combo.addItem(tr("The whole film"), WHOLE)
        marked = self._marked
        if marked is not None and marked.length < marked.film.frame_count:
            film = marked.film
            if film.fps > 0:
                self.part_combo.addItem(
                    tr("The marked time: {clock} to {clock2}",
                       clock=clock(film.seconds(marked.start)),
                       clock2=clock(film.seconds(marked.end + 1))), SAME_TIME)
            self.part_combo.addItem(
                tr("The marked part: {value:.0f} % to {value2:.0f} % of each film",
                   value=100 * marked.start / film.frame_count,
                   value2=100 * (marked.end + 1) / film.frame_count), SAME_PART)
        self.part_combo.setToolTip(tr("Mark a part of the open film with In and Out to use it here."
                                      "\nParts from the Lab keep their own beginning and end"))

        self.frames_combo = QComboBox()
        self.frames_combo.addItem(tr("Every n-th frame"), EVERY)
        self.frames_combo.addItem(tr("At most, of each film"), MOST)
        self.frames_combo.setToolTip(
            tr("Every n-th: one second is as long in every volume.\n"
               "At most: a short and a long film give volumes of about the same length"))
        self.every_spin, self.most_spin = QSpinBox(), QSpinBox()
        self.every_spin.setRange(1, 9999)
        self.every_spin.setValue(self._made.get("range", {}).get("skip", 1))
        self.every_spin.setPrefix("n = ")
        self.most_spin.setRange(2, 1_000_000)
        self.most_spin.setValue(1000)
        self.most_spin.setSuffix(tr(" frames"))
        frames = QHBoxLayout()
        frames.addWidget(self.frames_combo, 1)
        frames.addWidget(self.every_spin)
        frames.addWidget(self.most_spin)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.addRow(tr("Settings:"), self.recipe_combo)
        form.addRow(tr("Part:"), self.part_combo)
        form.addRow(tr("Frames:"), frames)
        layout.addLayout(form)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        buttons = QDialogButtonBox()
        self.accept_btn = buttons.addButton("", QDialogButtonBox.AcceptRole)
        buttons.addButton(QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.accept_btn.setDefault(True)
        layout.addWidget(buttons)

        for combo in (self.recipe_combo, self.part_combo, self.frames_combo):
            combo.currentIndexChanged.connect(self._refresh)
        for spin in (self.every_spin, self.most_spin):
            spin.valueChanged.connect(self._refresh)

    # --- films --------------------------------------------------------------------------

    def _ask_films(self):
        kinds = " ".join(f"*{extension}" for extension in SUPPORTED_VIDEO_FORMATS)
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("Add films"), "", tr("Films ({kinds})", kinds=kinds))
        self.add_films(paths)

    def _ask_folder(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Add the films of a folder"))
        if folder:
            self.add_films([folder])

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.add_films([url.toLocalFile() for url in event.mimeData().urls()
                        if url.isLocalFile()])

    def add_films(self, paths):
        """Put whole films in the list; those that are there already aren't added again."""
        known = {row.path for row in self._rows if row.own is None}
        self._add([_Row(path) for path in films_in(paths) if path not in known])

    def fill_lab_menu(self):
        """What the open project has: its films, their shots, its groups, words and labels."""
        menu, project = self.lab_menu, self._lab.project
        menu.clear()
        menu.addAction(tr("All films ({sources})",
                          sources=len(project.sources)), self.add_lab_films)
        cut = [(source, len(project.in_source("shots", source))) for source in project.sources]
        if any(count for _, count in cut):
            menu.addSection(tr("Every shot"))
        for source, count in cut:
            if count:
                menu.addAction(counted(count, "{name}   (1 shot)", "{name}   ({n} shots)",
                                       name=project.sources[source].title),
                               lambda source=source: self.add_shots(source))
        groups = topics(project, GROUPS)
        ids = {topic.id for topic in groups}
        words = [topic for topic in topics(project, NAMES) if topic.id not in ids]
        for title, found in ((tr("Groups"), groups), (tr("Words and labels"), words)):
            if not any(topic.stretches for topic in found):
                continue
            menu.addSection(title)
            for topic in found:
                count = len(topic.stretches)
                if count:
                    films = len(topic.sources())
                    menu.addAction(
                        counted(films, "{name}   ({count} in 1 film)",
                                "{name}   ({count} in {n} films)", name=topic.name, count=count),
                        lambda topic=topic: self.add_topic(topic))

    def add_lab_films(self):
        paths = [self._lab.file_of(source) for source in self._lab.project.sources]
        self.add_films([path for path in paths if path])

    def add_topic(self, topic):
        """Every stretch of a topic is a volume of its own."""
        for source in topic.sources():
            self._add_stretches(source, topic.in_source(source), topic.name)

    def add_shots(self, source):
        """Every shot of a film is a volume of its own."""
        self._add_stretches(source, self._lab.project.in_source("shots", source), tr("Shot"))

    def _add_stretches(self, source, stretches, name):
        rows, known = [], {(row.path, row.own) for row in self._rows}
        path = self._lab.file_of(source)
        for number, stretch in enumerate(stretches, 1):
            label = f"{name} {number}" if len(stretches) > 1 else name
            row = _Row(path or "", (int(stretch.start), int(stretch.end) - 1, label))
            if not path:
                row.path = self._lab.project.sources[source].title
                row.error = tr("The Lab doesn't know where this film is.")
            if (row.path, row.own) not in known:
                rows.append(row)
        self._add(rows)

    def _add(self, rows):
        films = {row.path: row.film for row in self._rows if row.film is not None}
        for row in rows:
            row.film = films.get(row.path)
        self._rows += rows
        self._refresh()
        if any(self._is_unread(row) for row in rows):
            self._reader.start(0)

    @staticmethod
    def _is_unread(row):
        return row.film is None and not row.error

    def _read_next(self):
        row = next((row for row in self._rows if self._is_unread(row)), None)
        if row is None:
            self._reader.stop()
            return
        film, error = None, ""
        try:
            film = Film.read(row.path)
        except ValueError as problem:
            error = str(problem)
        for other in self._rows:
            if other.path == row.path and self._is_unread(other):
                other.film, other.error = film, error
        self._refresh()

    def _remove_chosen(self):
        chosen = {index.row() for index in self.table.selectionModel().selectedRows()}
        self._rows = [row for number, row in enumerate(self._rows) if number not in chosen]
        self._refresh()

    # --- what comes out -----------------------------------------------------------------

    def jobs(self):
        """The jobs that can be done, in the order of the list."""
        return [row.job for row in self._rows if row.job is not None and not row.error]

    def _plan(self, row):
        """Give *row* its job, or the reason why there is none."""
        made = self.recipe_combo.currentData()
        most = self.most_spin.value() if self.frames_combo.currentData() == MOST else None
        film = row.film
        if row.own is not None:
            start, end, label = row.own
            end = min(end, film.frame_count - 1)
            if start > end:
                raise ValueError(tr("This part isn't in the film."))
            if start == end:
                raise ValueError(tr("This part is only one frame long."))
            stretch = Stretch(film, start, end, label)
        else:
            stretch = stretch_of(film, self.part_combo.currentData(), self._marked)
        job = plan(made, stretch, self.every_spin.value(), most, **self._values)
        reason = reason_against(job)
        if reason:
            raise ValueError(reason)
        return job

    def _refresh(self, *_):
        for row in self._rows:
            row.job = None
            if row.film is None:
                continue
            row.error = ""
            try:
                row.job = self._plan(row)
            except ValueError as error:
                row.error = str(error)
        self.every_spin.setVisible(self.frames_combo.currentData() == EVERY)
        self.most_spin.setVisible(self.frames_combo.currentData() == MOST)
        allow(self.part_combo, any(row.own is None for row in self._rows) or not self._rows,
              tr("The films of this list have their own parts"))
        self._fill_table()
        self._refresh_summary()
        self._refresh_buttons()

    def _fill_table(self):
        self.table.setRowCount(len(self._rows))
        for number, row in enumerate(self._rows):
            film, job = row.film, row.job
            texts = [film.name if film else os.path.basename(row.path), "", "", "", ""]
            tip = row.path
            if film is not None:
                texts[_LENGTH] = clock(film.seconds(film.frame_count)) if film.fps > 0 else (
                    counted(film.frame_count, "1 frame", "{n} frames"))
                tip += tr("\n"
                          "{width} × {height}, {fps:.3g} frames a second", width=film.width,
                          height=film.height, fps=film.fps)
            if job is not None:
                marks = job.recipe["range"]
                whole = marks["start"] == 0 and marks["end"] == film.frame_count - 1
                span = tr("whole") if whole else (
                    f"{clock(film.seconds(marks['start']))}–"
                    f"{clock(film.seconds(marks['end'] + 1))}" if film.fps > 0 else
                    f"{marks['start']}–{marks['end']}")
                texts[_PART] = f"{job.label} · {span}" if job.label else span
                skip = marks["skip"]
                texts[_FRAMES] = f"{job.frames():,}" + (f"  (n = {skip})" if skip > 1 else "")
                texts[_NOTE] = ", ".join(notes(job))
            elif row.own is not None:
                texts[_PART] = row.own[2]
            if row.error:
                texts[_NOTE] = row.error
            elif film is None:
                texts[_NOTE] = tr("Being read…")
            for column, text in enumerate(texts):
                item = QTableWidgetItem(text)
                item.setToolTip(row.error if column == _NOTE and row.error else tip)
                if row.error:
                    item.setForeground(QColor(_BAD))
                elif column == _NOTE:
                    item.setForeground(QColor(_DOUBTFUL))
                self.table.setItem(number, column, item)

    def _refresh_summary(self):
        jobs, waiting = self.jobs(), any(self._is_unread(row) for row in self._rows)
        size = sum(estimates.rough_bytes(job) for job in jobs)
        free = estimates.free_bytes(self._values.get("base") or os.path.expanduser("~"))
        text = tr("Add at least one film.") if not self._rows else (
            counted(len(jobs), "1 volume, about {size}. {free} are free.",
                    "{n} volumes, together about {size}. {free} are free.",
                    size=readable_size(size), free=readable_size(free)))
        left_out = sum(bool(row.error) for row in self._rows)
        if left_out:
            text += tr(" {left_out} can't be made, see the list.", left_out=left_out)
        self.summary.setText(text)
        self.summary.setStyleSheet(f"color: {_BAD};" if size > free else "color: #b0b0b0;")
        self.accept_btn.setText(
            counted(len(jobs), "Make 1 Volume", "Make {n} Volumes"))
        allow(self.accept_btn, jobs and not waiting,
              tr("The films are still being read") if waiting else text)

    def _refresh_buttons(self):
        allow(self.remove_btn, self.table.selectionModel().hasSelection(),
              tr("Choose films in the list first"))

    def done(self, code):
        self._reader.stop()
        super().done(code)
