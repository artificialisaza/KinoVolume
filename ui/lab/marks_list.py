"""One list with ticks for everything that can be drawn on a film.

The 3D view, the Sections page and the window that saves a picture use the same list, so
that a mark is found at the same place in all of them.
"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QGridLayout, QHeaderView, QMenu, QToolButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget, QWidgetAction)

from lab.coding import no_word
from lab.units import clock
from ui import icons
from ui.lab import style
from ui.lab.side_panel import row_of_buttons, swatch
from ui.lab.volume_drawing import EVERYTHING
from ui.widgets.allow import allow
from utils.language import tr

KINDS = (("sections", tr("Sections"), tr("The brackets of all tracks")),
         ("groups", tr("Groups"), tr("The stretches that belong to a group")),
         ("measurements", tr("Measurements"), tr("Points, regions, paths and time spans")),
         ("cuts", tr("Cuts"), tr("A short line at each cut")),
         ("names", tr("Names"), tr("The names of all these")))
_ID = Qt.UserRole
HEADINGS = "Tracks and words", "Groups", "Measurements"
_KINDS_OF_MEASUREMENT = {
    "time_span": tr("Time spans"), "count": tr("Counts"), "point": tr("Points"),
    "distance": tr("Distances"),
    "angle": tr("Angles"), "box": tr("Regions"), "region_time": tr("Regions with a time"),
    "path": tr("Paths"), "motion_slope": tr("Slopes")}


def marks_of(project, source_ids):
    """What there is to tick: ``[(id, title, colour, [(id, title, colour)])]`` by heading."""
    source_ids = set(source_ids)
    here = [item for item in project.annotations.values() if item.source in source_ids]
    bare = {item.track for item in here if not item.category}
    used = {item.track for item in here}
    tracks = []
    for track in project.tracks.values():
        if track.kind == "shots":
            continue
        words = [(entry, project.categories[entry].name, project.categories[entry].color)
                 for entry in track.categories if entry in project.categories]
        if track.id in bare and words:
            words.append((no_word(track.id), tr("without a word"), ""))
        if words or track.id in used:
            tracks.append((track.id, track.name, None, words))
    groups = [(group.id, group.name if group.name == group.code or not group.code
               else f"{group.code}  {group.name}", group.color, [])
              for group in project.groups.values()]
    kinds = {}
    for item in project.measurements.values():
        if item.source in source_ids:
            kinds.setdefault(item.kind, []).append(item)
    measured = []
    for kind, items in kinds.items():
        entries = []
        for item in sorted(items, key=lambda item: item.start or 0):
            fps = project.sources[item.source].fps
            start = item.start if item.start is not None else item.geometry.get("frame")
            entries.append((item.id, "  ".join(filter(None, (
                item.label, "" if start is None else clock(start, fps)))) or item.title, None))
        measured.append((f"kind:{kind}", _KINDS_OF_MEASUREMENT.get(
            kind, kind.replace("_", " ").capitalize()), None, entries))
    return dict(zip(HEADINGS, (tracks, groups, measured)))


class MarksList(QWidget):
    """Ticks for kinds of marks, and for each track, word, group and measurement."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.boxes = {}
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(5)
        ticks = QGridLayout()
        ticks.setVerticalSpacing(5)
        ticks.setColumnStretch(2, 1)
        column.addLayout(ticks)
        for number, (name, title, about) in enumerate(KINDS):
            box = QCheckBox(title)
            box.setToolTip(about)
            box.setChecked(True)
            box.toggled.connect(lambda _: self._tell())
            self.boxes[name] = box
            ticks.addWidget(box, *divmod(number, 3))
        self.only = QCheckBox(tr("Only what is chosen"))
        self.only.setToolTip(tr("Leave out all other sections and measurements"))
        self.only.toggled.connect(lambda _: self._tell())
        ticks.addWidget(self.only, 2, 0, 1, 3)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setStyleSheet(style.TICKS)
        self.tree.setAccessibleName(tr("Marks to show"))
        self.tree.header().setSectionResizeMode(QHeaderView.Stretch)
        self.tree.itemChanged.connect(self._on_tick)
        column.addWidget(self.tree, 1)
        column.addLayout(row_of_buttons(
            (tr("Show all"), tr("Show every track, word, group and measurement"), self.show_all),
            (tr("Hide all"), tr("Hide them all, to tick a few"), self.hide_all)))
        self._quiet = False

    def sizeHint(self):
        return QSize(300, 380)

    def fill(self, marks, shows=EVERYTHING, hidden=frozenset(), only=False, can_choose=True):
        """Show the ticks as they are now.  Ids that aren't in the list stay hidden."""
        self._quiet = True
        for name, box in self.boxes.items():
            box.setChecked(name in shows)
        self.only.setChecked(only)
        allow(self.only, can_choose or only, tr("Choose one in the list first"))
        place = self.tree.verticalScrollBar().value()
        closed = {entry.data(0, _ID) for entry in self._parents() if not entry.isExpanded()}
        first = self.tree.topLevelItemCount() == 0
        self.tree.clear()
        self._elsewhere = set(hidden)
        for title, entries in marks.items():
            if not entries:
                continue
            top = QTreeWidgetItem([tr(title)])
            top.setData(0, _ID, title)
            top.setFlags(Qt.ItemIsEnabled)
            self.tree.addTopLevelItem(top)
            top.setExpanded(title not in closed)
            for item_id, name, color, children in entries:
                entry = self._entry(top, item_id, name, color, hidden)
                for child in children:
                    self._entry(entry, *child, hidden)
                entry.setExpanded(bool(children) and (
                    item_id not in closed and not (first and len(children) > 8)))
                if item_id.startswith("kind:"):
                    self._sum_up(entry)
        self.tree.verticalScrollBar().setValue(place)
        self._quiet = False

    def _entry(self, parent, item_id, name, color, hidden):
        entry = QTreeWidgetItem(parent, [name])
        entry.setData(0, _ID, item_id)
        entry.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
        entry.setCheckState(0, Qt.Unchecked if item_id in hidden else Qt.Checked)
        if color is not None:
            entry.setIcon(0, swatch(color))
        self._elsewhere.discard(item_id)
        return entry

    def _parents(self):
        for top in (self.tree.topLevelItem(index)
                    for index in range(self.tree.topLevelItemCount())):
            yield top
            yield from (top.child(index) for index in range(top.childCount()))

    def _entries(self):
        for top in (self.tree.topLevelItem(index)
                    for index in range(self.tree.topLevelItemCount())):
            for entry in (top.child(index) for index in range(top.childCount())):
                yield entry
                yield from (entry.child(index) for index in range(entry.childCount()))

    @staticmethod
    def _sum_up(entry):
        """A kind of measurement has no id of its own: it says how its items are."""
        states = {entry.child(index).checkState(0) for index in range(entry.childCount())}
        entry.setCheckState(0, states.pop() if len(states) == 1 else Qt.PartiallyChecked)

    def _on_tick(self, entry, _column):
        if self._quiet:
            return
        self._quiet = True
        if str(entry.data(0, _ID)).startswith("kind:"):
            for index in range(entry.childCount()):
                entry.child(index).setCheckState(0, entry.checkState(0))
        parent = entry.parent()
        if parent is not None and str(parent.data(0, _ID)).startswith("kind:"):
            self._sum_up(parent)
        self._quiet = False
        self._tell()

    def _set_all(self, state):
        self._quiet = True
        for entry in self._entries():
            entry.setCheckState(0, state)
        self._quiet = False
        self._tell()

    def show_all(self):
        self._set_all(Qt.Checked)

    def hide_all(self):
        self._set_all(Qt.Unchecked)

    def _tell(self):
        if not self._quiet:
            self.changed.emit()

    def shows(self):
        return frozenset(name for name, box in self.boxes.items() if box.isChecked())

    def hidden(self):
        return frozenset(self._elsewhere | {
            entry.data(0, _ID) for entry in self._entries()
            if entry.checkState(0) == Qt.Unchecked
            and not entry.data(0, _ID).startswith("kind:")})


class MarksButton(QToolButton):
    """Opens the list; what is ticked goes to the shared tools at once."""

    def __init__(self, session, tools, sources=None, parent=None):
        super().__init__(parent)
        self.session, self.tools = session, tools
        self._sources = sources or (lambda: [session.source_id])
        self.setObjectName("viewTool")
        self.setText(tr("Show"))
        icons.put(self, "tracks", 17)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setToolTip(tr("Choose which sections, groups, measurements and names are drawn"))
        self.setPopupMode(QToolButton.InstantPopup)
        self.list = MarksList()
        self.list.changed.connect(self._use)
        menu, action = QMenu(self), QWidgetAction(self)
        action.setDefaultWidget(self.list)
        menu.addAction(action)
        menu.aboutToShow.connect(self.renew)
        self.setMenu(menu)
        tools.hidden_changed.connect(self._show_state)
        self._show_state()

    def renew(self):
        self.list.fill(marks_of(self.session.project, self._sources()), self.tools.shows,
                       self.tools.hidden, self.tools.only, bool(self.session.selection))

    def _use(self):
        self.tools.show(self.list.shows(), self.list.hidden(), self.list.only.isChecked())

    def _show_state(self):
        """Say on the button that something is missing, or one looks for it in vain."""
        less = self.tools.hidden or self.tools.only or self.tools.shows != EVERYTHING
        self.setText(tr("Show (some hidden)") if less else tr("Show"))
        self.setAccessibleName(self.text())
