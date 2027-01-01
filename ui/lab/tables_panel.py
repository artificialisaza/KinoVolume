"""Observations, shots, groups and the matrix as tables that are sorted, filtered, edited.

The rows are those of ``lab.tables``, so what one sees is what is exported.
"""

from PySide6.QtCore import QAbstractTableModel, QItemSelection, QItemSelectionModel, Qt, QTimer, \
    Signal
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMenu,
    QStyle, QStyledItemDelegate, QTableView, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from lab import tables
from lab.model import Annotation
from lab.wording import number, unit_name
from ui.lab import style
from ui.widgets.info_button import InfoButton
from utils.language import tr

_DELAY = 120                    # ms after a change, so that a drag isn't a table each time
_WIDEST = 260
_LOOKED_AT = 100                # rows that decide how wide a column is
_EDITED = ("label", "note", "tags", "category")
_CHOICE = Qt.UserRole + 1

# What is shown at first; the rest can be switched on
_FIRST = {
    "observations": ("film_title", "type", "track", "category", "start_timecode", "duration_s",
                     "measure", "value", "unit", "uncertainty", "origin", "label", "note", "tags"),
    "shots": ("film_title", "number", "start_timecode", "duration_s", "transition", "origin",
              "confidence", "brightness", "motion", "label", "note", "tags"),
    "themes": ("theme", "code", "film_title", "start_timecode", "duration_s",
               "share_of_film_percent", "member_type", "label", "note"),
    "matrix": None}                                     # everything but these:
_NO_HEAT = ("number", "start_s")
_HEAT = (34, 34, 40), (150, 62, 62)                     # white can be read on both
_NOT_FIRST = ("unit_id", "source_id")
_FIXED = ("type", "origin", "transition", "member_type")   # their values are words of the program
_TITLES = {"film_title": tr("Film"), "start_timecode": tr("Start"), "end_timecode": tr("End"),
           "duration_s": tr("Duration (s)"), "start_s": tr("Start (s)"), "end_s": tr("End (s)"),
           "share_of_film_percent": tr("Of film (%)"), "value": tr("Value"), "theme": tr("Group"),
           "category": tr("Word")}
_SAID = {"annotation": tr("section")}       # as the rest of the Lab says it; files keep theirs

_COMBINE = ((tr("Mean"), "mean"), (tr("Median"), "median"), (tr("Lowest"), "lowest"),
            (tr("Highest"), "highest"), (tr("Variation"), "variation"))
_SCALES = ((tr("Own units"), "none"), (tr("0 to 1"), "0-1"), ("z", "z"))


def title_of(column):
    """The name of a column for people; the one of a word is *track=word*."""
    if "=" in column:
        return tr("Group: {name}", name=column[len("theme="):]) if column.startswith(
            "theme=") else column
    return _TITLES.get(column) or tr(heading(column))


def heading(column):
    """The name of a column as words: "Film title"."""
    return column[:1].upper() + column[1:].replace("_", " ")


def _order(value):
    """Numbers before words and words before nothing, whichever way one sorts."""
    if value is None or value != value:
        return 2, 0
    if isinstance(value, (bool, int, float)):
        return 0, value
    return 1, str(value).casefold()


def _shown(value, column=""):
    if value is None:
        return ""
    if isinstance(value, bool):
        return tr("yes") if value else tr("no")
    if column == "unit":
        return unit_name(value)
    if column in _FIXED and value:
        return _SAID.get(value) or tr(value, sense="value").replace("_", " ")
    return number(value) if isinstance(value, (int, float)) else str(value)


class TableModel(QAbstractTableModel):
    """One table of the project.  *session* takes the edits."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self._session = session
        self._table = tables.Table("", (), [])
        self._rows = []                 # places in the table, sorted and filtered
        self._sorted = None, Qt.AscendingOrder
        self._words = ()
        self._ids = []
        self.names = {}                 # columns that have another name in a copy
        self.heat = False
        self._ranges = {}               # column -> its lowest and highest number

    def show(self, table):
        self.beginResetModel()
        self._table = table
        self._ranges = {}
        name = next((name for name in ("item_id", "shot_id", "unit_id")
                     if name in table.columns), None)
        self._ids = table.column(name) if name else [None] * len(table.rows)
        self._arrange()
        self.endResetModel()

    def filter(self, text):
        """Keep rows in which every word occurs."""
        self.beginResetModel()
        self._words = tuple(text.casefold().split())
        self._arrange()
        self.endResetModel()

    def sort(self, column, order=Qt.AscendingOrder):
        name = self._table.columns[column] if 0 <= column < len(self._table.columns) else None
        self.beginResetModel()
        self._sorted = name, order
        self._arrange()
        self.endResetModel()

    def _arrange(self):
        rows = self._table.rows
        found = range(len(rows))
        if self._words:
            hidden = {index for index, name in enumerate(self._table.columns)
                      if name.endswith("_id") or name in ("created", "modified")}
            texts = {place: " ".join(
                _shown(value, self._table.columns[index]) for index, value in enumerate(rows[place])
                if index not in hidden).casefold() for place in found}
            found = [place for place in found if all(word in texts[place]
                                                     for word in self._words)]
        name, order = self._sorted
        if name in self._table.columns:
            column = self._table.columns.index(name)
            keys = {place: _order(rows[place][column]) for place in found}
            known = sorted((place for place in found if keys[place][0] < 2),
                           key=keys.get, reverse=order == Qt.DescendingOrder)
            found = known + [place for place in found if keys[place][0] == 2]
        self._rows = list(found)

    # -- for the view -------------------------------------------------------------------

    @property
    def columns(self):
        return self._table.columns

    def has_values(self, name):
        """Whether any row has something in this column that is worth a look."""
        plain = (None, "", "manual")            # what people made themselves needs no word
        return name in self._table.columns and any(
            value not in plain for value in self._table.column(name))

    @property
    def total(self):
        return len(self._table.rows)

    def item_at(self, row):
        return self._ids[self._rows[row]]

    def rows_of(self, item_ids):
        wanted = set(item_ids)
        return [row for row, place in enumerate(self._rows) if self._ids[place] in wanted]

    def visible(self, columns):
        """The filtered table with some columns, for copying."""
        places = [self._table.columns.index(name) for name in columns]
        return tables.Table(self._table.name, tuple(self.names.get(name, name)
                                                    for name in columns), [
            [self._table.rows[row][place] for place in places] for row in self._rows])

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self._rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self._table.columns)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and section < len(self._table.columns):
            name = self._table.columns[section]
            if role == Qt.DisplayRole:
                return self.title(name)
            if role == Qt.ToolTipRole:
                return tr("“{get}” in exported tables", get=self.names.get(name, name))
        elif orientation == Qt.Vertical and role == Qt.DisplayRole:
            return section + 1
        return None

    def title(self, name):
        """The column as people call it, with its scale if it has another one."""
        return title_of(name) + self.names.get(name, name)[len(name):]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        value = self._table.rows[self._rows[index.row()]][index.column()]
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return _shown(value, self._table.columns[index.column()])
        if role == Qt.EditRole:
            return "" if value is None else value
        if role == Qt.TextAlignmentRole and isinstance(value, (int, float)):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.DecorationRole:
            return self._color(index, value)
        if role == Qt.BackgroundRole and self.heat:
            return self._warmth(index.column(), value)
        if role == _CHOICE:
            return self._choices(index)
        return None

    def _warmth(self, column, value):
        """A lighter ground for a higher number of its column; none without a number."""
        if self._table.columns[column] in _NO_HEAT or not tables.is_number(value):
            return None
        if column not in self._ranges:
            known = [row[column] for row in self._table.rows if tables.is_number(row[column])]
            self._ranges[column] = min(known), max(known)
        low, high = self._ranges[column]
        part = float(value - low) / float(high - low) if high > low else 0.0
        return QColor(*(round(cold + (warm - cold) * part) for cold, warm in zip(*_HEAT)))

    def _color(self, index, value):
        name, project = self._table.columns[index.column()], self._session.project
        item = project.find(self.item_at(index.row()) or "")
        if name == "category" and value and isinstance(item, Annotation):
            return QColor(project.categories[item.category].color or style.NO_COLOR)
        if name == "theme" and "color" in self._table.columns:
            row = self._table.rows[self._rows[index.row()]]
            return QColor(row[self._table.columns.index("color")] or style.NO_COLOR)
        return None

    def _choices(self, index):
        """The words that a cell can have, or None if it takes any text."""
        if self._table.columns[index.column()] != "category":
            return None
        project = self._session.project
        item = project.find(self.item_at(index.row()) or "")
        if not isinstance(item, Annotation):
            return ()
        return [("—", ""), *((project.categories[entry].name, entry)
                             for entry in project.tracks[item.track].categories)]

    def flags(self, index):
        base = super().flags(index)
        name = self._table.columns[index.column()] if index.isValid() else ""
        item = self._session.project.find(self.item_at(index.row()) or "") if name else None
        if item is None or name not in _EDITED or (name == "category" and
                                                   len(self._choices(index)) < 2):
            return base
        return base | Qt.ItemIsEditable

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.EditRole or not self.flags(index) & Qt.ItemIsEditable:
            return False
        name, item_id = self._table.columns[index.column()], self.item_at(index.row())
        if name == "tags":
            value = tuple(tag.strip() for tag in value.split(";") if tag.strip())
        elif name != "category":
            value = value.strip()
        history = self._session.history
        return self._session.attempt(history.change, item_id,
                                     tr("Change {name}", name=tr(name, sense="field")),
                                     **{name: value}) is not None


class _Delegate(QStyledItemDelegate):
    """Offers the words of a track instead of a text field."""

    def createEditor(self, parent, option, index):
        choices = index.data(_CHOICE)
        if choices is None:
            return super().createEditor(parent, option, index)
        box = QComboBox(parent)
        for name, category_id in choices:
            box.addItem(name, category_id)
        box.activated.connect(lambda _: (self.commitData.emit(box), self.closeEditor.emit(box)))
        return box

    def setEditorData(self, editor, index):
        if isinstance(editor, QComboBox):
            editor.setCurrentText(index.data() or "—")
        else:
            super().setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentData())
        else:
            super().setModelData(editor, model, index)


class _View(QTableView):
    """Keys that aren't its own go to the workspace."""

    def __init__(self):
        super().__init__()
        self.on_key = None
        self.setTabKeyNavigation(False)         # Tab goes on; arrows go from cell to cell

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            self.parentWidget().copy()
            return
        moves = event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown,
                                Qt.Key_Home, Qt.Key_End, Qt.Key_Left, Qt.Key_Right, Qt.Key_F2,
                                Qt.Key_Tab, Qt.Key_Backtab)
        if not moves and self.on_key is not None and self.on_key(event):
            return
        super().keyPressEvent(event)

    def keyboardSearch(self, _text):
        """Letters are keys of the workspace here; the filter finds rows."""


class DataTable(QWidget):
    """One table with its filter and choice of columns."""

    activated = Signal(str)

    def __init__(self, name, session, make, parent=None, extra=()):
        super().__init__(parent)
        self.name, self.session, self._make = name, session, make
        self.model = TableModel(session, self)
        self.view = _View()
        self.view.setModel(self.model)
        self.view.setItemDelegate(_Delegate(self.view))
        self.view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.view.setEditTriggers(QAbstractItemView.DoubleClicked |
                                  QAbstractItemView.EditKeyPressed)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setAlternatingRowColors(True)
        # In the light look of a system the other rows would be white, with white words
        self.view.setStyleSheet("QTableView { alternate-background-color: #262626 }")
        self.view.setWordWrap(False)
        self.view.setAccessibleName(tr("Table of {name}", name=tr(name, sense="table")))
        self.view.verticalHeader().setDefaultSectionSize(22)
        self.view.verticalHeader().setMinimumWidth(34)
        header = self.view.horizontalHeader()
        header.setSectionsMovable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(-1, Qt.AscendingOrder)
        header.sortIndicatorChanged.connect(self._on_sort)
        self.view.setSortingEnabled(False)
        header.setSectionsClickable(True)
        header.setContextMenuPolicy(Qt.CustomContextMenu)
        header.customContextMenuRequested.connect(
            lambda place: self._columns_menu().exec(header.mapToGlobal(place)))
        self.view.selectionModel().selectionChanged.connect(lambda *_: self._on_select())
        self.view.doubleClicked.connect(self._on_double_click)

        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Filter: rows with all these words"))
        self.search.setAccessibleName(tr("Filter {name}", name=tr(name, sense="table")))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_filter)
        self.count = QLabel()
        self.count.setFont(style.digits(11))
        columns = QToolButton()
        columns.setObjectName("small")
        columns.setText(tr("Columns"))
        columns.setAccessibleName(tr("Choose columns"))
        columns.setPopupMode(QToolButton.InstantPopup)
        self._menu = QMenu(self)
        self._menu.aboutToShow.connect(lambda: self._columns_menu(self._menu))
        columns.setMenu(self._menu)
        copy = QToolButton()
        copy.setObjectName("small")
        copy.setText(tr("Copy"))
        copy.setToolTip(tr("Copy the chosen rows, or all, to paste them into a spreadsheet"))
        copy.clicked.connect(lambda: self.copy())
        bar = QHBoxLayout()
        bar.setContentsMargins(4, 2, 4, 2)
        bar.setSpacing(6)
        bar.addWidget(self.search, 1)
        for widget in (*extra, self.count, columns, copy):
            bar.addWidget(widget)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(bar)
        column.addWidget(self.view, 1)
        self.shown = None               # names of columns; None: as at first
        self._widths = {}
        self._names = {}
        self._laid_out = None
        self._old = True                # what is shown isn't the latest
        self._busy = False
        self._timer = QTimer(self, singleShot=True, interval=_DELAY)
        self._timer.timeout.connect(self.renew)
        for signal in (session.changed, session.replaced):
            signal.connect(self.later)
        session.selection_changed.connect(self._mark)

    def later(self):
        """What is shown is old; read it again soon, or when the table is looked at."""
        self._old = True
        if self.isVisible():
            self._timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        if self._old:
            self.renew()

    def renew(self):
        if self.view.state() == QAbstractItemView.EditingState:
            self._timer.start()         # don't take the field away while one types
            return
        self._old = False
        table = self.session.attempt(self._make)
        if table is None:
            return
        place = self.view.verticalScrollBar().value()
        before = self.model.columns, self._names
        self._busy = True
        try:
            self.model.show(table)
        finally:
            self._busy = False
        self._names = dict(self.model.names)
        first = self._first(), self.model.total > 0
        if (table.columns, self._names) != before or first != self._laid_out:
            if self._names != before[1]:
                self._widths = {}
            self._lay_out()
            self._laid_out = first
        self._tell_count()
        self._mark(scroll=False)
        self.view.verticalScrollBar().setValue(place)

    # -- columns ------------------------------------------------------------------------

    def shown_columns(self):
        """The visible columns, in the order on the screen."""
        header = self.view.horizontalHeader()
        order = sorted(range(len(self.model.columns)), key=header.visualIndex)
        return [self.model.columns[index] for index in order
                if not self.view.isColumnHidden(index)]

    def _first(self):
        first = _FIRST[self.name]
        if first is None:
            return [name for name in self.model.columns if name not in _NOT_FIRST]
        # Columns with nothing in them are in the way, unless something can be written there
        return [name for name in first if name in _EDITED or not self.model.total
                or self.model.has_values(name)]

    def _lay_out(self):
        header, metrics = self.view.horizontalHeader(), self.view.fontMetrics()
        shown = self.shown if self.shown is not None else self._first()
        for index, name in enumerate(self.model.columns):
            self.view.setColumnHidden(index, name not in shown)
            if name in shown and not self._widths.get(name):
                texts = [self.model.title(name) + "    ", *(
                    self.model.data(self.model.index(row, index)) or ""
                    for row in range(min(_LOOKED_AT, self.model.rowCount())))]
                wide = 18 + max(metrics.horizontalAdvance(text) for text in texts)
                if self._has_colors(index):     # a small square stands before the word
                    wide += self.view.style().pixelMetric(QStyle.PM_SmallIconSize) + 8
                wide = min(_WIDEST, wide)
                if self.model.total:            # else it would be only that of the title
                    self._widths[name] = wide
            else:
                wide = self._widths.get(name, 80)
            header.resizeSection(index, wide)
        name, order = self.model._sorted
        header.blockSignals(True)
        header.setSortIndicator(self.model.columns.index(name)
                                if name in self.model.columns else -1, order)
        header.blockSignals(False)

    def _has_colors(self, column):
        return any(self.model.data(self.model.index(row, column), Qt.DecorationRole) is not None
                   for row in range(min(_LOOKED_AT, self.model.rowCount())))

    def _columns_menu(self, menu=None):
        menu = menu or QMenu(self)
        menu.clear()
        for index, name in enumerate(self.model.columns):
            action = menu.addAction(title_of(name))
            action.setCheckable(True)
            action.setChecked(not self.view.isColumnHidden(index))
            action.toggled.connect(lambda on, name=name: self.show_column(name, on))
        menu.addSeparator()
        menu.addAction(tr("As at First"), self.reset_columns)
        return menu

    def show_column(self, name, on):
        # Also those that are only hidden because nothing is in them yet
        before = self.shown or _FIRST[self.name] or self._first()
        shown = [entry for entry in self.model.columns if entry in before]
        if on != (name in shown):
            shown = [*shown, name] if on else [entry for entry in shown if entry != name]
        if shown:
            self.shown = shown
            self._lay_out()

    def reset_columns(self):
        self.shown = None
        self._lay_out()

    def _on_sort(self, column, order):
        self._busy = True
        self.model.sort(column, order)
        self._busy = False
        self._mark(scroll=False)

    def _on_filter(self, text):
        self._busy = True
        self.model.filter(text)
        self._busy = False
        self._tell_count()
        self._mark(scroll=False)

    def _tell_count(self):
        rows, total = self.model.rowCount(), self.model.total
        self.count.setText(f"{total}" if rows == total
                           else tr("{count} of {total}", count=rows, total=total))

    # -- what is chosen -----------------------------------------------------------------

    def _on_select(self):
        if self._busy:
            return
        rows = sorted(index.row() for index in self.view.selectionModel().selectedRows())
        current = self.view.currentIndex().row()
        ids = [self.model.item_at(row) for row in rows if row != current]
        if current in rows:
            ids.append(self.model.item_at(current))     # the last one is shown
        self._busy = True
        try:
            self.session.select(*filter(None, ids), go=len(ids) > 0)
        finally:
            self._busy = False

    def _mark(self, scroll=True):
        """Show in the table what was chosen elsewhere."""
        if self._busy or self._old:
            return
        rows = self.model.rows_of(self.session.selection)
        chosen = QItemSelection()
        last = max(0, len(self.model.columns) - 1)
        start = None
        for place, row in enumerate(rows):             # neighbours in one go
            start = row if start is None else start
            if place + 1 == len(rows) or rows[place + 1] != row + 1:
                chosen.select(self.model.index(start, 0), self.model.index(row, last))
                start = None
        self._busy = True
        self.view.selectionModel().select(chosen, QItemSelectionModel.ClearAndSelect)
        if rows and scroll and self.isVisible():
            column = next((index for index in range(last + 1)
                           if not self.view.isColumnHidden(index)), 0)
            self.view.scrollTo(self.model.index(rows[0], column))
        self._busy = False

    def _on_double_click(self, index):
        if not self.model.flags(index) & Qt.ItemIsEditable and self.model.item_at(index.row()):
            self.activated.emit(self.model.item_at(index.row()))

    def copy(self):
        """The chosen rows, or all, as text with tabs."""
        table = self.model.visible(self.shown_columns())
        rows = sorted(index.row() for index in self.view.selectionModel().selectedRows())
        if rows:
            table = tables.Table(table.name, table.columns, [table.rows[row] for row in rows])
        QApplication.clipboard().setText(tables.to_csv(table, "\t"))
        self.session.message.emit(tr("{rows} rows copied", rows=len(table.rows)))

    def state(self):
        name, order = self.model._sorted
        return {"columns": self.shown, "sort": name, "down": order == Qt.DescendingOrder,
                "filter": self.search.text()}

    def restore(self, state):
        columns = state.get("columns")
        self.shown = list(columns) if isinstance(columns, (list, tuple)) else None
        self.model._sorted = state.get("sort"), (
            Qt.DescendingOrder if state.get("down") else Qt.AscendingOrder)
        self.search.setText(str(state.get("filter") or ""))
        self._lay_out()
        self.later()


class TablesPanel(QTabWidget):
    """The tables of the project under each other's tabs."""

    activated = Signal(str)
    export_wanted = Signal()

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setAccessibleName(tr("Tables"))
        self.setDocumentMode(True)
        self.tabBar().setDrawBase(False)
        export = QToolButton()
        export.setObjectName("small")
        export.setText(tr("Export Tables…"))
        export.setToolTip(tr("Save tables for a spreadsheet or a statistics program"))
        export.clicked.connect(lambda: self.export_wanted.emit())
        corner = QWidget()
        row = QHBoxLayout(corner)
        row.setContentsMargins(0, 0, 5, 0)      # ends where the row below it ends
        row.setSpacing(4)
        row.addWidget(InfoButton("tables"))
        row.addWidget(export)
        self.setCornerWidget(corner)
        self.every_value = QCheckBox(tr("All values"))
        self.every_value.setToolTip(tr("Show each value of a measurement in a row of its own.\n"
                                       "Off: one row for each item, with its main value"))
        self.of_theme = QCheckBox(tr("Shown groups only"))
        self.of_theme.setToolTip(tr("Only the groups that are ticked in the panel on the right"))
        self.unit = QComboBox()
        self.unit.setAccessibleName(tr("One row for each"))
        self.unit.setToolTip(tr("What a row of the matrix is"))
        self.yes_no = QCheckBox(tr("Yes / no"))
        self.yes_no.setToolTip(tr("Whether a word occurs, instead of the share of the time"))
        self.combine = QComboBox()
        self.combine.setAccessibleName(tr("Value of a row"))
        self.combine.setToolTip(tr("What becomes of the values of the frames in a row, such as "
                                   "those of brightness"))
        for title, key in _COMBINE:
            self.combine.addItem(title, key)
        self.scale = QComboBox()
        self.scale.setAccessibleName(tr("Scale of the columns"))
        self.scale.setToolTip(
            tr("To compare columns with different units.\n0 to 1: from the lowest to the highest "
               "value of the column.\nz: standard deviations from the mean of the column.\n"
               "Blank cells stay blank and don't count"))
        for title, key in _SCALES:
            self.scale.addItem(title, key)
        self.heat = QCheckBox(tr("Heat map"))
        self.heat.setToolTip(tr("Lighter red for higher values, for each column by itself.\n"
                                "A cell without colour has no value"))
        self.tables = {
            "observations": DataTable("observations", session, self._observations,
                                      extra=(self.every_value,)),
            "shots": DataTable("shots", session, lambda: tables.shots(
                session.project, session.series())),
            "themes": DataTable("themes", session, self._themes, extra=(self.of_theme,)),
            "matrix": DataTable("matrix", session, self._matrix, extra=(
                self.unit, self.combine, self.scale, self.yes_no, self.heat))}
        for name, title in (("observations", tr("Observations")), ("shots", tr("Shots")),
                            ("themes", tr("Groups")), ("matrix", tr("Matrix"))):
            self.addTab(self.tables[name], title)
            self.tables[name].activated.connect(self.activated)
        self.setTabToolTip(3, tr("One row for each shot, section or stretch; one column for each "
                                 "feature, word and group. For statistics programs"))
        self.every_value.toggled.connect(lambda _: self.tables["observations"].renew())
        self.of_theme.toggled.connect(lambda _: self.tables["themes"].renew())
        self.yes_no.toggled.connect(lambda _: self.tables["matrix"].renew())
        for box in (self.unit, self.combine, self.scale):
            box.activated.connect(lambda _: self.tables["matrix"].renew())
        self.heat.toggled.connect(self._on_heat)
        session.features_changed.connect(self.tables["shots"].later)
        session.features_changed.connect(self.tables["matrix"].later)
        session.highlight_changed.connect(self.tables["themes"].later)
        for signal in (session.changed, session.replaced):
            signal.connect(self._fill_units)
        self._fill_units()

    def set_key_handler(self, handler):
        for table in self.tables.values():
            table.view.on_key = handler

    def current(self):
        return self.currentWidget()

    # -- the tables -----------------------------------------------------------------------

    def _observations(self):
        table = tables.observations(self.session.project)
        if self.every_value.isChecked():
            return table
        seen, rows, place = set(), [], table.columns.index("item_id")
        for row in table.rows:
            if row[place] not in seen:
                seen.add(row[place])
                rows.append(row)
        return tables.Table(table.name, table.columns, rows)

    def _themes(self):
        table = tables.themes(self.session.project)
        shown = self.session.highlight
        if not self.of_theme.isChecked() or not shown:
            return table
        place = table.columns.index("theme_id")
        return tables.Table(table.name, table.columns,
                            [row for row in table.rows if row[place] in shown])

    def _matrix(self):
        table = tables.matrix(self.session.project, self.unit.currentData() or "shot",
                              self.session.series(), self.yes_no.isChecked(),
                              combine=self.combine.currentData())
        scaled = tables.scaled(table, self.scale.currentData())
        # Inside the panel a column keeps its name, so that hidden columns stay hidden
        self.tables["matrix"].model.names = {
            old: new for old, new in zip(table.columns, scaled.columns) if old != new}
        return tables.Table(table.name, table.columns, scaled.rows)

    def _on_heat(self, on):
        table = self.tables["matrix"]
        table.model.heat = on
        table.view.viewport().update()

    def _fill_units(self):
        entries = [(tr("Shot"), "shot"),
                   *((tr("Section of {name}", name=track.name), track.id)
                     for track in self.session.project.tracks.values()),
                   *((f"{length} s" if length < 60 else tr("Minute"), length)
                     for length in (1, 5, 10, 60))]
        if entries == [(self.unit.itemText(index), self.unit.itemData(index))
                       for index in range(self.unit.count())]:
            return
        before = self.unit.currentData()
        self.unit.clear()
        for title, value in entries:
            self.unit.addItem(title, value)
        self.unit.setCurrentIndex(max(0, self.unit.findData(before)))

    def state(self):
        return {"tab": self.currentIndex(), "every_value": self.every_value.isChecked(),
                "of_theme": self.of_theme.isChecked(), "yes_no": self.yes_no.isChecked(),
                "unit": self.unit.currentData(), "combine": self.combine.currentData(),
                "scale": self.scale.currentData(), "heat": self.heat.isChecked(),
                **{name: table.state() for name, table in self.tables.items()}}

    def restore(self, state):
        self.every_value.setChecked(bool(state.get("every_value")))
        self.of_theme.setChecked(bool(state.get("of_theme")))
        self.yes_no.setChecked(bool(state.get("yes_no")))
        self.heat.setChecked(bool(state.get("heat")))
        for box, name in ((self.unit, "unit"), (self.combine, "combine"), (self.scale, "scale")):
            box.setCurrentIndex(max(0, box.findData(state.get(name))))
        for name, table in self.tables.items():
            table.restore(state.get(name) if isinstance(state.get(name), dict) else {})
        self.setCurrentIndex(min(max(int(state.get("tab") or 0), 0), self.count() - 1))
