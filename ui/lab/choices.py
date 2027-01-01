"""What can be laid beside each other: films, shots, a track, a word, a group, what is chosen."""

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QToolButton,
    QVBoxLayout, QWidget, QWidgetAction)

from utils.language import tr

CHOSEN, FILMS, SHOTS, MARKED = "chosen", "films", "shots", "marked"


@dataclass(frozen=True)
class Section:
    """A stretch of a film; *item* is the id of the entry behind it, if there is one."""

    source: str
    start: int
    end: int
    item: str = ""

    @property
    def span(self):
        return self.source, self.start, self.end


def choices(session, with_films=False):
    """``(title, key)`` of everything that can be looked at."""
    project = session.project
    result = [(f"{group.code}  {group.name}", group.id) for group in project.groups.values()]
    result.append((tr("What is chosen"), CHOSEN))
    if with_films:
        result.append((tr("The whole films"), FILMS))
    result += [(tr("Shots of {title}",
                   title=source.title), source.id) for source in project.sources.values()
               if project.in_source("shots", source.id)]
    return result


def kinds(session):
    """``(title, key)`` of what the page Sections can show, in all films or some of them."""
    project = session.project
    result = [(tr("Whole Films"), FILMS)]
    if project.shots:
        result.append((tr("Shots"), SHOTS))
    result += [(tr("What is chosen"), CHOSEN), (tr("The marked stretch"), MARKED)]
    used = {(item.track, item.category) for item in project.annotations.values()}
    for track in project.tracks.values():
        if any(entry == track.id for entry, _ in used):
            result.append((tr("Track: {name}", name=track.name), track.id))
            result += [(f"    {project.categories[word].name}", word)
                       for word in track.categories if (track.id, word) in used]
    result += [(tr("Group: {code}  {name}", code=group.code,
                   name=group.name) if group.code != group.name
                else tr("Group: {name}",
                        name=group.name), group.id) for group in project.groups.values()]
    return result


def sections_of(session, key):
    """The :class:`Section` s behind a key, in the order of the group or of time."""
    project = session.project
    if key == SHOTS:
        return [entry for source in project.sources for entry in sections_of(session, source)]
    if key == MARKED:
        return [Section(session.source_id, *session.marks)] if session.marks else []
    if key in project.tracks or key in project.categories:
        return [Section(source, item.start, item.end, item.id) for source in project.sources
                for item in project.in_source("annotations", source)
                if key in (item.track, item.category)]
    if key in project.groups:
        return [Section(member.source, *project.span_of(member), member.ref)
                for member in project.groups[key].members]
    if key in project.sources:
        return [Section(key, shot.start, shot.end, shot.id)
                for shot in project.in_source("shots", key)]
    if key == FILMS:
        return [Section(source.id, 0, source.frame_count) for source in project.sources.values()]
    if key == CHOSEN:
        return [Section(item.source, item.start, item.end, item.id) for item in session.selected()
                if hasattr(item, "source")]
    return []


def groups_at(project, section):
    """The groups that have exactly this section, by item or by time."""
    return [group for group in project.groups.values() if any(
        member.ref == section.item if section.item or member.ref else
        (member.source, member.start, member.end) == section.span for member in group.members)]


def fill(box, entries, fallback=0):
    """Give a combo box these ``(title, key)``, keeping what was chosen if it is there."""
    old = [(box.itemText(index), box.itemData(index)) for index in range(box.count())]
    if old == entries:
        return
    before = box.currentData()
    box.blockSignals(True)
    box.clear()
    for title, key in entries:
        box.addItem(title, key)
    place = box.findData(before) if before is not None else -1
    box.setCurrentIndex(place if place >= 0 else min(fallback, box.count() - 1))
    box.blockSignals(False)


def open_section(session, section):
    """Show a section: its film, the time around it, and choose its item."""
    session.show_film(section.source)
    around = max(1, (section.end - section.start) // 4)
    session.set_window(section.start - around, section.end + around)
    if section.item:
        session.select(section.item)
    else:
        session.select()
        session.set_marks((section.start, section.end))
    session.go_to(section.start)


class FilmsButton(QToolButton):
    """Which films take part: a tick for each.  What is left out is remembered, so that a film
    that is added later is there by itself."""

    changed = Signal()

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session, self.without = session, frozenset()
        self.setObjectName("choice")
        self.setToolTip(tr("Choose the films to show here: one, some or all"))
        self.setPopupMode(QToolButton.InstantPopup)
        self._quiet = False
        self.list = QListWidget()
        self.list.setMinimumSize(260, 160)
        self.list.setAccessibleName(tr("Films to show"))
        self.list.itemChanged.connect(lambda _: self._use())
        self.list.itemDoubleClicked.connect(lambda entry: self.only(entry.data(Qt.UserRole)))
        every, this = QPushButton(tr("All")), QPushButton(tr("Only the Open Film"))
        every.clicked.connect(lambda: self.leave_out(()))
        this.clicked.connect(lambda: self.only(self.session.source_id))
        hint = QLabel(tr("Double-click a film to see it alone"))
        hint.setStyleSheet("color: #999999")
        panel, row = QWidget(), QHBoxLayout()
        row.addWidget(every)
        row.addWidget(this)
        column = QVBoxLayout(panel)
        column.addWidget(self.list, 1)
        column.addWidget(hint)
        column.addLayout(row)
        menu, action = QMenu(self), QWidgetAction(self)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        self.setMenu(menu)
        for signal in (session.changed, session.replaced):
            signal.connect(self._renew)
        self._renew()

    def _renew(self):
        sources = self.session.project.sources
        self.without &= frozenset(sources)
        self._quiet = True
        if [self.list.item(row).data(Qt.UserRole) for row in range(self.list.count())] \
                != list(sources):
            self.list.clear()
            for source in sources.values():
                entry = QListWidgetItem(source.title)
                entry.setData(Qt.UserRole, source.id)
                entry.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                self.list.addItem(entry)
        for row in range(self.list.count()):
            entry = self.list.item(row)
            entry.setText(sources[entry.data(Qt.UserRole)].title)
            entry.setCheckState(Qt.Unchecked if entry.data(Qt.UserRole) in self.without
                                else Qt.Checked)
        self._quiet = False
        shown = [source for source in sources.values() if source.id not in self.without]
        self.setText(tr("All films") if len(shown) == len(sources) else
                     shown[0].title if len(shown) == 1 else
                     tr("{shown} of {sources} films", shown=len(shown),
                        sources=len(sources)) if shown else tr("No film"))
        self.setVisible(len(sources) > 1)

    def _use(self):
        if not self._quiet:
            self.leave_out(self.list.item(row).data(Qt.UserRole)
                           for row in range(self.list.count())
                           if self.list.item(row).checkState() == Qt.Unchecked)

    def only(self, source_id):
        if source_id in self.session.project.sources:
            self.leave_out(entry for entry in self.session.project.sources if entry != source_id)

    def leave_out(self, sources):
        wanted = frozenset(sources)
        if wanted != self.without:
            self.without = wanted
            self._renew()
            self.changed.emit()

    def takes(self, source_id):
        return source_id not in self.without
