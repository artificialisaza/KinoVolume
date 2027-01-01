"""The films of the project and the researcher's own tracks and words."""

import os

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QColorDialog, QFileDialog, QHeaderView, QInputDialog, QLabel, QMenu,
    QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from lab import coding, codebooks, films
from lab.model import Category, Track
from lab.units import clock
from ui import icons
from ui.lab import actions, style
from ui.lab.on_volume import WORD
from ui.lab.parts import FlowRow, head
from ui.locate_video import confirm_other_film
from utils.language import counted, tr

_ID = Qt.UserRole
FILMS = tr("Films (*.mp4 *.mov *.avi *.mkv *.m4v *.webm *.mpg *.mpeg *.wmv);;All files (*)")
_CODEBOOKS = tr("Codebooks (*{suffix})", suffix=codebooks.SUFFIX)


def swatch(color):
    """A small square of a colour, for lists."""
    pixmap = QPixmap(24, 24)
    pixmap.fill(QColor(color or style.NO_COLOR))
    icon = QIcon()
    icon.addPixmap(pixmap)
    return icon


def ask_for_color(parent, color):
    """Another colour as ``#rrggbb``, or None.  The palette is offered first."""
    for index, entry in enumerate(coding.PALETTE):
        QColorDialog.setCustomColor(index, QColor(entry))
    chosen = QColorDialog.getColor(QColor(color or style.NO_COLOR), parent, tr("Choose a colour"))
    return chosen.name() if chosen.isValid() else None


def row_of_buttons(*buttons):
    """Small buttons from ``(text, tip, action)``; narrow panels get a second line of them."""
    row = FlowRow()
    for text, tip, action in buttons:
        row.addWidget(small_button(text, tip, action))
    return row


def small_button(text, tip, action=None, icon="", menu=None):
    """With an *icon* only that is seen, and *text* is its name."""
    button = QPushButton("" if icon else text)
    button.setObjectName("small")
    button.setAccessibleName(text)
    button.setToolTip(tip)
    if icon:
        icons.put(button, icon, 15)
    if action is not None:
        button.clicked.connect(lambda _=False: action())
    if menu is not None:
        button.setProperty("menu", True)
        button.setMenu(menu)
    return button


def set_text(entry, column, text):
    if entry.text(column) != text:
        entry.setText(column, text)


class FilmList(QWidget):
    """The films, and below each the volumes that were made from it."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setAccessibleName(tr("Films"))
        self.tree.setMinimumHeight(70)
        self.tree.itemClicked.connect(self._on_click)
        self.tree.itemActivated.connect(self._on_click)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        column = QVBoxLayout(self)
        column.setContentsMargins(6, 6, 6, 6)
        column.setSpacing(4)
        self.find = small_button(tr("Find File…"), "", self.locate)
        column.addLayout(head(tr("Films"), "project", small_button(
            tr("Remove film"), tr("Take the film out of the project. The file stays"),
            self.remove, "trash")))
        column.addWidget(self.tree, 1)
        column.addLayout(FlowRow(
            small_button(tr("Add Film…"), tr("Add a film to the project"), self.add), self.find))
        for signal in (session.replaced, session.films_changed, session.film_changed,
                       session.changed):
            signal.connect(self.renew)
        self._drawn = None
        self.renew()

    def renew(self):
        project = self.session.project
        state = [(source.id, source.title, self.session.file_of(source.id) is None)
                 for source in project.sources.values()], [
                     (volume.id, volume.title) for volume in project.volumes.values()], (
                         self.session.source_id)
        if state == self._drawn:
            return
        self._drawn = state
        source = project.sources.get(self.session.source_id)
        self.find.setEnabled(source is not None and self.session.file_of(source.id) is None)
        self.find.setToolTip(
            tr("Say where the film is on this computer") if self.find.isEnabled() else
            tr("This film was found. For a film that is somewhere else now, choose it first"))
        self.tree.clear()
        for source in project.sources.values():
            missing = self.session.file_of(source.id) is None
            entry = QTreeWidgetItem([source.title + (tr("  (not found)") if missing else "")])
            entry.setData(0, _ID, source.id)
            entry.setToolTip(0, tr("{name}\n"
                                   "{clock}, {float:.5g} frames/s", name=source.name,
                                   clock=clock(source.frame_count, source.fps),
                                   float=float(source.fps)))
            font = entry.font(0)
            font.setBold(source.id == self.session.source_id)
            entry.setFont(0, font)
            if missing:
                entry.setForeground(0, style.DIM)
            self.tree.addTopLevelItem(entry)
            for volume in project.volumes.values():
                if volume.source == source.id:
                    child = QTreeWidgetItem([f"{volume.title}  {volume.start}–{volume.end}"])
                    child.setData(0, _ID, volume.id)
                    child.setToolTip(0, tr("Shows its stretch of the film. Every {skip}. frame "
                                           "is a layer", skip=volume.skip) if volume.skip > 1 else
                                     tr("Shows its stretch of the film"))
                    entry.addChild(child)
            entry.setExpanded(True)

    def _on_click(self, entry, _column=0):
        self.open(entry.data(0, _ID))

    def open(self, item_id):
        """Show a film, or the stretch of it that a volume holds."""
        item = self.session.project.find(item_id)
        if item_id in self.session.project.sources:
            self.session.show_film(item_id)
        elif item is not None:
            self.session.show_film(item.source)
            self.session.set_window(item.start, item.end)
            self.session.go_to(item.start)

    def _menu(self, place):
        entry = self.tree.itemAt(place)
        if entry is None:
            return
        self.open(entry.data(0, _ID))
        menu = QMenu(self)
        menu.addAction(tr("Find on This Computer…"), self.locate)
        menu.addAction(tr("Remove from the Project"), self.remove)
        menu.exec(self.tree.viewport().mapToGlobal(place))

    def add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Add films"), "", FILMS)
        for path in paths:
            self.session.add_film(path)

    def locate(self):
        source = self.session.source
        if source is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, tr("Find {name}", name=source.name), "", FILMS)
        if path:
            self.use_file(source, path)

    def use_file(self, source, path):
        """Take the file at *path* for a film; another film only if the user agrees."""
        found = self.session.attempt(films.compare, source, path)
        if found is None:
            return
        if found.same_file:
            films.remember(source, path)
        elif confirm_other_film(self, path, found.serious + found.other or
                                (tr("the content of the file is different"),)):
            def accept():
                films.accept_other_file(self.session.history, source.id, path, found)
                return True
            if not self.session.attempt(accept):
                return
        else:
            return
        self.session.film_found(source.id, path)

    def remove(self):
        session, source = self.session, self.session.source
        if source is None:
            return
        entry = self.tree.currentItem()
        volume = session.project.volumes.get(entry.data(0, _ID)) if entry else None
        if volume is not None:
            session.attempt(session.history.delete, volume.id, text=tr("Remove volume"))
            return
        lost = len(session.history.dependents(source.id)) - 1
        if lost and QMessageBox.question(
                self, tr("Remove film"),
                tr("{title} has {lost} shots, sections and measurements. They go with it. "
                   "You can undo this.", title=source.title, lost=lost)) != QMessageBox.Yes:
            return
        session.attempt(session.history.delete, source.id, text=tr("Remove film"))


class _WordTree(QTreeWidget):
    """Its words can be dragged to the timeline and to a volume."""

    is_word = staticmethod(lambda item_id: False)

    def mimeTypes(self):
        return [WORD]

    def mimeData(self, entries):
        word = next((entry.data(0, _ID) for entry in entries), "")
        if not self.is_word(word):
            return None
        data = QMimeData()
        data.setData(WORD, word.encode())
        return data


class TrackList(QWidget):
    """The tracks with their words.  The bold one gets what number keys say."""

    def __init__(self, session, tools, parent=None):
        super().__init__(parent)
        self.session, self.tools = session, tools
        self.tree = _WordTree()
        self.tree.is_word = lambda item_id: item_id in session.project.categories
        self.tree.setDragEnabled(True)
        self.tree.setToolTip(tr("Drag a word to the timeline, or double click it to put it on what "
                                "is named below"))
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels([tr("Track, word"), tr("Key"), tr("Used")])
        self.tree.setAccessibleName(tr("Tracks and words"))
        self.tree.setIndentation(12)
        self.tree.setStyleSheet(style.TICKS)
        self.tree.setEditTriggers(QAbstractItemView.EditKeyPressed |
                                  QAbstractItemView.SelectedClicked)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column, width in ((1, 32), (2, 40)):
            header.setSectionResizeMode(column, QHeaderView.Fixed)
            header.resizeSection(column, max(width, header.sectionSizeHint(column)))
        self.tree.itemChanged.connect(self._on_edit)
        self.tree.currentItemChanged.connect(lambda *_: self._on_current())
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self.menu = QMenu(self)
        for text, work in (
                (tr("New Track with Words"), lambda: self.add_track("category")),
                (tr("New Track for Free Text"), lambda: self.add_track("text")), (None, None),
                (tr("Use the Starter: Shot Scale, Camera Movement"), self.add_starter),
                (tr("Load a Codebook…"), self.load), (tr("Save as a Codebook…"), self.save)):
            if text is None:
                self.menu.addSeparator()
            else:
                self.menu.addAction(text, work)
        self.change_menu = QMenu(self)
        self.change_menu.aboutToShow.connect(self._fill_change_menu)
        self._fill_change_menu()
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_menu)
        column = QVBoxLayout(self)
        column.setContentsMargins(6, 4, 6, 6)
        column.setSpacing(4)
        column.addLayout(head(tr("Words"), "tracks", small_button(
            tr("Delete word or track"), tr("Delete the chosen word or track"), self.delete,
            "trash")))
        column.addWidget(self.tree, 1)
        self.goal = QLabel()
        self.goal.setWordWrap(True)
        self.goal.setObjectName("aside")
        self.goal.setToolTip(tr("What gets the next word.  Of what you marked and what you chose, "
                                "the newest counts"))
        column.addWidget(self.goal)
        column.addLayout(FlowRow(
            small_button(tr("+ Word"), tr("Add a word to this track"), self.add_word),
            small_button(tr("Track"), tr("New tracks, and codebooks: tracks with words that can "
                                         "be used again"), menu=self.menu),
            small_button(tr("Change"), tr("The name, colour and key of the chosen word or track"),
                         menu=self.change_menu)))
        self._filling = False
        self._drawn = None
        for signal in (session.replaced, session.changed, session.selection_changed,
                       tools.hidden_changed):
            signal.connect(self.renew)
        for signal in (session.replaced, session.changed, session.selection_changed,
                       session.marks_changed, session.film_changed, session.cursor.moved):
            signal.connect(self._show_goal)
        self._show_goal()
        self.renew()

    def _fill_change_menu(self):
        item = self.session.project.find(self.current_id())
        is_word = isinstance(item, Category)
        self.change_menu.clear()
        for text, work, can in (
                (tr("Rename"), lambda: self.tree.editItem(self.tree.currentItem(), 0),
                 item is not None),
                (tr("Colour…"), self.recolor, is_word), (tr("Key…"), self.change_key, is_word),
                (tr("Delete"), self.delete, item is not None)):
            self.change_menu.addAction(text, work).setEnabled(can)
        self.change_menu.setToolTipsVisible(True)
        if not is_word:
            for action in self.change_menu.actions()[1:3]:
                action.setToolTip(tr("Choose a word in the list first"))

    def _show_menu(self, place):
        if self.tree.itemAt(place) is not None:
            self.change_menu.exec(self.tree.viewport().mapToGlobal(place))

    # -- showing ----------------------------------------------------------------------

    def renew(self):
        project = self.session.project
        used = {}
        for item in project.annotations.values():
            used[item.track] = used.get(item.track, 0) + 1
            used[item.category] = used.get(item.category, 0) + 1
        structure = [(track.id, track.categories) for track in project.tracks.values()]
        self._filling = True
        try:
            if structure != self._drawn:
                self._build(project)
                self._drawn = structure
            for index in range(self.tree.topLevelItemCount()):
                entry = self.tree.topLevelItem(index)
                track = project.tracks[entry.data(0, _ID)]
                active = track.id == self.session.track_id
                set_text(entry, 0, track.name)
                set_text(entry, 2, str(used.get(track.id, "")))
                font = entry.font(0)
                if font.bold() != active:
                    font.setBold(active)
                    entry.setFont(0, font)
                entry.setCheckState(0, Qt.Unchecked if track.id in self.tools.hidden
                                    else Qt.Checked)
                for place in range(entry.childCount()):
                    child = entry.child(place)
                    word = project.categories[child.data(0, _ID)]
                    set_text(child, 0, word.name)
                    set_text(child, 1, word.key)
                    set_text(child, 2, str(used.get(word.id, "")))
                    if child.data(0, _ID + 1) != word.color:
                        child.setData(0, _ID + 1, word.color)
                        child.setIcon(0, swatch(word.color))
                    child.setToolTip(0, word.note or tr("Press {key} to use it on what is "
                                                        "chosen, marked, or the shot here",
                                                        key=word.key) if word.key else word.note)
        finally:
            self._filling = False

    def _build(self, project):
        current = self.current_id()
        closed = {self.tree.topLevelItem(index).data(0, _ID)
                  for index in range(self.tree.topLevelItemCount())
                  if not self.tree.topLevelItem(index).isExpanded()}
        self.tree.clear()
        for track in project.tracks.values():
            entry = QTreeWidgetItem([track.name])
            entry.setData(0, _ID, track.id)
            entry.setFlags(entry.flags() | Qt.ItemIsEditable | Qt.ItemIsUserCheckable)
            entry.setToolTip(0, tr("Free text for each section") if track.kind == "text" else
                             tr("Keys 0 to 9 write in the bold track. The box shows or hides it"))
            self.tree.addTopLevelItem(entry)
            for category_id in track.categories:
                child = QTreeWidgetItem([""])
                child.setData(0, _ID, category_id)
                child.setFlags(child.flags() | Qt.ItemIsEditable)
                entry.addChild(child)
            entry.setExpanded(track.id not in closed)
        self.choose(current)

    def current_id(self):
        entry = self.tree.currentItem()
        return entry.data(0, _ID) if entry is not None else ""

    def choose(self, item_id):
        for index in range(self.tree.topLevelItemCount()):
            entry = self.tree.topLevelItem(index)
            for candidate in [entry, *(entry.child(place) for place in range(entry.childCount()))]:
                if candidate.data(0, _ID) == item_id:
                    self.tree.setCurrentItem(candidate)
                    return

    def _track(self):
        """The track that is chosen here, or whose word is."""
        project, current = self.session.project, self.current_id()
        if current in project.categories:
            return project.track_of(current)
        return project.tracks.get(current) or project.tracks.get(self.session.track_id)

    def _word(self):
        word = self.session.project.categories.get(self.current_id())
        if word is None:
            self.session.message.emit(tr("Choose a word in the list first"))
        return word

    def _on_current(self):
        track = self._track()
        if not self._filling and track is not None and track.id != self.session.track_id:
            self.session.track_id = track.id
            self.session.selection_changed.emit()

    def _show_goal(self):
        goal = self.session.goal_text()
        text = tr("The next word goes on ") + goal if goal else tr(
            "The next word has no place yet: choose a shot, or mark a stretch with I and O")
        if text != self.goal.text():
            self.goal.setText(text)

    def _on_double_click(self, entry, column):
        """A double click on a word codes, like its key."""
        if entry.data(0, _ID) in self.session.project.categories:
            actions.code(self.session, entry.data(0, _ID))

    # -- changing ---------------------------------------------------------------------

    def _on_edit(self, entry, column):
        if self._filling:
            return
        item_id = entry.data(0, _ID)
        item = self.session.project.find(item_id)
        if item is None:
            return
        shown = entry.checkState(0) != Qt.Unchecked
        if isinstance(item, Track) and shown == (item_id in self.tools.hidden):
            self.tools.hide(self.tools.hidden - {item_id} if shown
                            else self.tools.hidden | {item_id})
            return
        if column == 0:
            self.rename(item_id, entry.text(0).strip())
        elif column == 1 and isinstance(item, Category):
            self.set_key(item, entry.text(1).strip())
        self.renew()

    def rename(self, item_id, name):
        item = self.session.project.find(item_id)
        if name and name != item.name:
            self.session.attempt(self.session.history.change, item_id, tr("Rename"), name=name)

    def set_key(self, word, key):
        if key == word.key:
            return
        if key and (len(key) != 1 or not key.isdigit()):
            self.session.message.emit(tr("The key of a word is a digit, 0 to 9"))
            return
        track = self.session.project.track_of(word.id)
        other = coding.category_for_key(self.session.project, track.id, key) if key else None
        with self.session.history.group(tr("Change key")):
            if other is not None:           # the two swap; no two may have one at any time
                self.session.attempt(self.session.history.change, word.id, key="")
                self.session.attempt(self.session.history.change, other.id, key=word.key)
            self.session.attempt(self.session.history.change, word.id, key=key)

    def change_key(self):
        word = self._word()
        if word is not None:
            key, ok = QInputDialog.getText(self, tr("Key"),
                                           tr("Digit for “{name}”:", name=word.name),
                                           text=word.key)
            if ok:
                self.set_key(word, key.strip())

    def add_track(self, kind):
        track = self.session.attempt(coding.add_track, self.session.history,
                                     tr("Notes") if kind == "text" else tr("New track"), kind)
        if track is not None:
            self.session.track_id = track.id
            self.renew()
            self.choose(track.id)
            self.tree.editItem(self.tree.currentItem(), 0)

    def add_word(self):
        track = self._track()
        if track is None:
            track = self.session.attempt(coding.add_track, self.session.history, tr("New track"))
        names = {self.session.project.categories[entry].name for entry in track.categories}
        name = next(name for name in (tr("Word {number}",
                                         number=number) for number in range(1, 10_000))
                    if name not in names)
        word = self.session.attempt(coding.add_category, self.session.history, track.id, name)
        if word is not None:
            self.renew()
            self.choose(word.id)
            self.tree.editItem(self.tree.currentItem(), 0)

    def recolor(self):
        word = self._word()
        if word is not None:
            color = ask_for_color(self, word.color)
            if color:
                self.session.attempt(self.session.history.change, word.id, tr("Change colour"),
                                     color=color)

    def delete(self):
        """A word or track that is in use isn't deleted without asking."""
        project, item = self.session.project, self.session.project.find(self.current_id())
        if item is None:
            self.session.message.emit(tr("Choose a track or a word in the list first"))
            return
        if isinstance(item, Track):
            used = sum(entry.track == item.id for entry in project.annotations.values())
            lost = tr("They are deleted too.")
        else:
            used = coding.uses(project, item.id)
            lost = tr("They stay, without a word.")
        if used and not self.confirm(item.name, used, lost):
            return
        self.session.attempt(self.session.history.delete, item.id,
                             text=tr("Delete “{name}”", name=item.name))

    def confirm(self, name, used, lost):
        return QMessageBox.question(
            self, tr("Delete"), counted(
                used, "1 section uses “{name}”. {lost} You can undo this.",
                "{n} sections use “{name}”. {lost} You can undo this.",
                name=name, lost=lost)) == QMessageBox.Yes

    # -- codebooks --------------------------------------------------------------------

    def add_starter(self):
        self.session.attempt(codebooks.add, self.session.history, codebooks.starter())

    def load(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Load a codebook"), "", _CODEBOOKS)
        document = self.session.attempt(codebooks.load, path) if path else None
        if document is not None:
            self.session.attempt(codebooks.add, self.session.history, document)

    def save(self):
        if not self.session.project.tracks:
            self.session.message.emit(tr("There are no tracks to save yet"))
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Save as a codebook"), "", _CODEBOOKS)
        if path:
            if not path.endswith(codebooks.SUFFIX):
                path += codebooks.SUFFIX
            self.session.attempt(codebooks.save, self.session.project, path)
            self.session.message.emit(tr("Saved {basename}", basename=os.path.basename(path)))
