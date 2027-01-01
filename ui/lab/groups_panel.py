"""Groups: sections of any film under one colour, and two of them compared.

A group is also called a theme when it goes across films.  All numbers come from
``lab.compare``.
"""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHeaderView, QLabel, QMenu, QScrollArea, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from lab import compare
from lab.wording import NOT_KNOWN, change, number, unit_name, with_unit
from ui.lab import actions, style
from ui.lab.choices import choices, fill, sections_of
from ui.lab.parts import head
from ui.lab.side_panel import ask_for_color, row_of_buttons, set_text, swatch
from ui.widgets.section import Section
from utils.language import counted, tr

_ID = Qt.UserRole
_BAR, _GAP = 9, 2
_MOST_BARS = 120
_NAME = 112                     # pixels for the names in a table
_SECOND = "#7f7f7f"             # when both sides have the same colour


class GroupList(QWidget):
    """The groups.  A tick shows only those that are ticked, everywhere."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels([tr("Group"), tr("Code"), tr("Key"), tr("Sections"), tr("Films")])
        self.tree.setAccessibleName(tr("Groups"))
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditKeyPressed |
                                  QAbstractItemView.SelectedClicked)
        self.tree.setMinimumHeight(90)
        self.tree.setStyleSheet(style.TICKS)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column, width in ((1, 40), (2, 32), (3, 56), (4, 40)):
            header.setSectionResizeMode(column, QHeaderView.Fixed)
            header.resizeSection(column, width)
        self.tree.itemChanged.connect(self._on_edit)
        self.tree.itemDoubleClicked.connect(lambda entry, column: self.choose_sections()
                                            if column > 2 else None)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addLayout(head(tr("Groups and themes"), "groups"))
        column.addWidget(self.tree, 1)
        column.addLayout(row_of_buttons(
            (tr("New group"), tr("Make a group of what is chosen, marked, or the shot here"),
             self.new),
            (tr("In / out"), tr("Put what is chosen in this group, or take it out"),
             lambda: self._with_one(lambda group: actions.put_in_theme(session, group.id))),
            (tr("Colour…"), tr("Change the colour of this group"), self.recolor),
            (tr("Delete group"), tr("Delete these groups. Their sections stay"), self.delete)))
        for signal in (session.replaced, session.changed, session.highlight_changed):
            signal.connect(self.renew)
        self._filling = False
        self.renew()

    def renew(self):
        project = self.session.project
        self._filling = True
        try:
            ids = [self.tree.topLevelItem(index).data(0, _ID)
                   for index in range(self.tree.topLevelItemCount())]
            if ids != list(project.groups):
                chosen = self.chosen_ids()
                self.tree.clear()
                for group_id in project.groups:
                    entry = QTreeWidgetItem([""])
                    entry.setData(0, _ID, group_id)
                    entry.setFlags(entry.flags() | Qt.ItemIsEditable | Qt.ItemIsUserCheckable)
                    self.tree.addTopLevelItem(entry)
                    entry.setSelected(group_id in chosen)
            for index, group in enumerate(project.groups.values()):
                entry = self.tree.topLevelItem(index)
                films = {member.source for member in group.members}
                for column, text in enumerate((group.name, group.code, group.key,
                                               str(len(group.members)), str(len(films)))):
                    set_text(entry, column, text)
                if entry.data(0, _ID + 1) != group.color:
                    entry.setData(0, _ID + 1, group.color)
                    entry.setIcon(0, swatch(group.color))
                entry.setCheckState(0, Qt.Checked if group.id in self.session.highlight
                                    else Qt.Unchecked)
                entry.setToolTip(0, tr("Tick: show only this. Shift+{value} puts what is chosen "
                                       "in, or takes it out", value=group.key or group.code))
        finally:
            self._filling = False

    def chosen_ids(self):
        return [entry.data(0, _ID) for entry in self.tree.selectedItems()]

    def _on_edit(self, entry, column):
        if self._filling:
            return
        group = self.session.project.groups.get(entry.data(0, _ID))
        if group is None:
            return
        shown = entry.checkState(0) == Qt.Checked
        if shown != (group.id in self.session.highlight):
            self.session.set_highlight(self.session.highlight ^ {group.id})
            return
        text = entry.text(column).strip()
        if column == 0 and text:
            self._change(group, tr("Rename"), name=text)
        elif column in (1, 2):
            text = text.upper()
            taken = any(text and text in (other.code.upper(), other.key.upper())
                        for other in self.session.project.groups.values() if other.id != group.id)
            if taken:
                self.session.message.emit(tr("Another group has “{words}”", words=text))
            elif column == 2 and text and not text.isalpha():
                self.session.message.emit(tr("The key of a group is a letter, used with Shift"))
            elif column == 1 and text:
                self._change(group, tr("Change code"), code=text)
            elif column == 2:
                self._change(group, tr("Change key"), key=text)
        self.renew()

    def _change(self, group, title, **values):
        self.session.attempt(self.session.history.change, group.id, title, **values)

    def _with_one(self, work):
        chosen = self.chosen_ids()
        if len(chosen) != 1:
            self.session.message.emit(tr("Choose one group in the list first"))
            return
        work(self.session.project.groups[chosen[0]])

    def new(self):
        group = actions.new_theme(self.session)
        if group is not None:
            self.renew()
            for index in range(self.tree.topLevelItemCount()):
                entry = self.tree.topLevelItem(index)
                entry.setSelected(entry.data(0, _ID) == group.id)
                if entry.data(0, _ID) == group.id:
                    self.tree.setCurrentItem(entry)

    def recolor(self):
        def work(group):
            color = ask_for_color(self, group.color)
            if color:
                self._change(group, tr("Change colour"), color=color)
        self._with_one(work)

    def delete(self):
        chosen = self.chosen_ids()
        if chosen:
            self.session.attempt(self.session.history.delete, *chosen, text=tr("Delete groups"))

    def choose_sections(self):
        """Choose the items that are in these groups."""
        groups = [self.session.project.groups[entry] for entry in self.chosen_ids()]
        found = [member.ref for group in groups for member in group.members if member.ref]
        self.session.select(*found)
        if not found:
            self.session.message.emit(tr("These groups have no shots or sections to choose"))

    def _menu(self, place):
        menu = QMenu(self)
        menu.addAction(tr("Choose Its Sections"), self.choose_sections)
        menu.addAction(tr("Show All Again"), lambda: self.session.set_highlight(()))
        menu.addSeparator()
        menu.addAction(tr("Two Groups from the Halves of the Film"),
                       lambda: actions.halves(self.session))
        menu.exec(self.tree.viewport().mapToGlobal(place))


class AlignedBars(QWidget):
    """The sections of two groups as bars on one scale."""

    taken = Signal(object)              # a Section

    def __init__(self, parent=None):
        super().__init__(parent)
        self._groups, self._end = [], ""
        self._places = []
        self.setAccessibleName(tr("Sections on one scale"))

    def show_groups(self, project, groups, alignment):
        """*groups*: ``(sections, colour, code)`` for each side."""
        every = [section for sections, _, _ in groups for section in sections]
        placed, length, unit = compare.aligned(project, [entry.span for entry in every], alignment)
        self._end = with_unit(length, unit) if every else ""
        placed, self._groups = iter(placed), []
        for sections, color, code in groups:
            pairs = [(section, next(placed)) for section in sections]
            self._groups.append((pairs[:_MOST_BARS], len(pairs) - _MOST_BARS, color, code))
        rows = sum(len(pairs) + (more > 0) * 2 for pairs, more, _, _ in self._groups)
        self.setFixedHeight(rows * (_BAR + _GAP) + 8 * len(groups) + 18)
        self.update()

    def paintEvent(self, _event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), style.BACKGROUND)
            painter.setFont(style.small(10))
            left, wide = 24.0, self.width() - 32.0
            y, self._places = 4.0, []
            for pairs, more, color, code in self._groups:
                painter.setPen(style.color_of(color))
                painter.drawText(QRectF(2, y - 2, 20, 14), Qt.AlignCenter, code)
                for section, place in pairs:
                    bar = QRectF(left + place.start * wide, y,
                                 max(1.5, (place.end - place.start) * wide), _BAR)
                    painter.fillRect(bar, style.color_of(color))
                    self._places.append((QRectF(left, y, wide, _BAR + _GAP), section))
                    y += _BAR + _GAP
                if more > 0:
                    painter.setPen(style.DIM)
                    painter.drawText(QPointF(left, y + 12), tr("and {more} more", more=more))
                    y += 2 * (_BAR + _GAP)
                y += 8
            painter.setPen(style.DIM)
            foot = QRectF(left, self.height() - 16, wide, 14)
            painter.drawText(foot, Qt.AlignLeft, "0")
            painter.drawText(foot, Qt.AlignRight, self._end)

    def mousePressEvent(self, event):
        for place, section in self._places:
            if place.contains(event.position()):
                self.taken.emit(section)
                return


def _table(columns, name):
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.setAccessibleName(name)
    table.setTabKeyNavigation(False)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(20)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.NoSelection)
    table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    table.setStyleSheet("font-size: 10px")      # the theme sets it, so setFont does nothing
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    table.horizontalHeader().setMinimumSectionSize(20)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    return table


def _fill_table(table, rows):
    table.setRowCount(len(rows))
    for row, texts in enumerate(rows):
        for column, text in enumerate(texts):
            entry = QTableWidgetItem(text)
            entry.setToolTip(text)
            if column:
                entry.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(row, column, entry)
    # The panel scrolls if it is too narrow to read the names
    header = table.horizontalHeader()
    table.setMinimumWidth(_NAME + sum(max(header.sectionSizeHint(column),
                                          table.sizeHintForColumn(column))
                                      for column in range(1, table.columnCount())) + 2)
    table.setFixedHeight(table.horizontalHeader().sizeHint().height() + 20 * len(rows) + 4)


class ComparePanel(QWidget):
    """Two groups side by side: every number, difference, ratio, and the bars."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.sides = QComboBox(), QComboBox()
        for box, name in zip(self.sides, (tr("First"), tr("Second"))):
            box.setAccessibleName(tr("{name} group", name=name))
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.activated.connect(lambda _: self.renew())
        self.numbers = _table(["", "1", "2", "2 − 1", "2 ÷ 1"], tr("Numbers of both groups"))
        self.films = _table([tr("Film"), "", "n", tr("Time"), "%", tr("ASL")],
                            tr("Numbers of each film"))
        self.alignment = QComboBox()
        self.alignment.setAccessibleName(tr("Align sections"))
        for key, title in compare.ALIGNMENTS.items():
            self.alignment.addItem(title, key)
        self.alignment.setCurrentIndex(1)
        self.alignment.activated.connect(lambda _: self.renew())
        self.bars = AlignedBars()
        self.bars.taken.connect(self._take)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setObjectName("aside")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 6, 0, 0)
        column.setSpacing(4)
        for title, name, about, widgets in (
                (tr("Compare"), "compare", "compare", (*self.sides, self.numbers, self.warning)),
                (tr("Each film"), "films", "each_film", (self.films,)),
                (tr("Beside each other"), "beside", "beside", (self.alignment, self.bars))):
            section = Section(title, f"lab_groups_{name}", about)
            for widget in widgets:
                section.body.addWidget(widget)
            column.addWidget(section)
        column.addStretch(1)
        self._old = True
        for signal in (session.replaced, session.changed, session.features_changed,
                       session.selection_changed):
            signal.connect(self.later)

    def later(self):
        self._old = True
        if self.isVisible():
            self.renew()

    def showEvent(self, event):
        super().showEvent(event)
        if self._old:
            self.renew()

    def renew(self):
        self._old = False
        entries = choices(self.session)
        for place, box in enumerate(self.sides):
            fill(box, [("—", None), *entries] if place else entries,
                 (2 if len(self.session.project.groups) > 1 else 0) if place else 0)
        keys = [box.currentData() for box in self.sides]
        sections = [sections_of(self.session, key) for key in keys]
        project, series = self.session.project, self.session.series()
        found = [compare.numbers(project, [entry.span for entry in part], series)
                 if key is not None else None for key, part in zip(keys, sections)]
        rows = []
        for row in compare.rows(*found):
            told = row.unit in ("", "0 to 1", "/min") or f"({row.unit})" in row.name
            name = row.name if told else f"{row.name}, {unit_name(row.unit)}"
            both = change(row) if found[1] is not None else ("", "")
            rows.append((name, number(row.first), "" if found[1] is None else number(row.second),
                         *both))
        _fill_table(self.numbers, rows)
        films = [counted(entry.films, "1 film", "{n} films") for entry in found if entry]
        self.warning.setText(
            tr("From {join}. Sections of one film aren't independent cases. SD is that of all "
               "these sections (population SD). Time counts overlaps once.",
               join=tr(" and ").join(films)))
        _fill_table(self.films, self._by_film(keys, sections, series))
        sides = [(part, *self._look(key, place)) for place, (key, part)
                 in enumerate(zip(keys, sections)) if key is not None]
        self.bars.show_groups(project, sides, self.alignment.currentData())

    def _look(self, key, place):
        group = self.session.project.groups.get(key)
        first = self.session.project.groups.get(self.sides[0].currentData())
        color = group.color if group else style.NO_COLOR
        if place and first is not None and first.color == color:
            color = _SECOND
        return color, group.code if group else str(place + 1)

    def _by_film(self, keys, sections, series):
        project, rows = self.session.project, []
        for source in project.sources.values():
            for place, (key, part) in enumerate(zip(keys, sections)):
                spans = [entry.span for entry in part if entry.source == source.id]
                if key is None or not spans:
                    continue
                now = compare.numbers(project, spans, series)
                rows.append((source.title, self._look(key, place)[1], number(now.sections),
                             with_unit(now.time, "s"), number(now.share, 3),
                             NOT_KNOWN if now.stats.asl is None else with_unit(now.stats.asl,
                                                                               "s")))
        return rows

    def _take(self, section):
        if section.item:
            self.session.select(section.item, go=True)
        else:
            self.session.show_film(section.source)
            self.session.go_to(section.start)

    def state(self):
        return {"first": self.sides[0].currentData(), "second": self.sides[1].currentData(),
                "alignment": self.alignment.currentData()}

    def restore(self, state):
        self.renew()
        for box, name in zip(self.sides, ("first", "second")):
            place = box.findData(state.get(name))
            if place >= 0:
                box.setCurrentIndex(place)
        self.alignment.setCurrentIndex(max(0, self.alignment.findData(
            state.get("alignment", "start"))))
        self.renew()


class GroupsPanel(QScrollArea):
    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.groups, self.compare = GroupList(session), ComparePanel(session)
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(8, 6, 8, 6)
        column.addWidget(self.groups)
        column.addWidget(self.compare, 1)
        self.setWidget(page)
        self.setWidgetResizable(True)
        self.setAccessibleName(tr("Groups"))
