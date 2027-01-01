"""Controls below each other: the labels in one column, what they name in another."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QGridLayout, QLabel


class Rows(QGridLayout):
    """A grid with label, control and a small changing note."""

    def __init__(self, parent=None):
        super().__init__(parent)
        set_up(self)

    def row(self, text, widget, note=None):
        """Add a labelled control, with a changing *note* after it; returns its widgets."""
        at, label = self.rowCount(), QLabel(text)
        self.addWidget(label, at, 0)
        if note is None:
            self.addWidget(widget, at, 1, 1, 2)
            return [label, widget]
        self.addWidget(widget, at, 1)
        self.note(note, at)
        return [label, widget, note]

    def note(self, note, at):
        """Put a *note* at the end of the row *at*."""
        note.setObjectName("rowNote")
        note.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.addWidget(note, at, 2)

    def under(self, widget):
        """Add something without a label, below the control it belongs to."""
        self.addWidget(widget, self.rowCount(), 1, 1, 2)

    def wide(self, item):
        """Add a control or layout across all columns."""
        add = self.addLayout if isinstance(item, QBoxLayout) else self.addWidget
        add(item, self.rowCount(), 0, 1, 3)


def set_up(grid):
    """The same gaps for every such grid."""
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(8)
    grid.setVerticalSpacing(7)
    grid.setColumnStretch(1, 1)


def align(grids):
    """Let the controls of several *grids* begin at the same place.

    Labels that are hidden count, too, so that nothing moves when they appear.
    """
    labels, noted = [], []
    for grid in grids:
        set_up(grid)
        for index in range(grid.count()):
            widget = grid.itemAt(index).widget()
            _row, column, _rows, columns = grid.getItemPosition(index)
            if widget is not None and column == 0 and columns == 1:
                labels.append(widget.sizeHint().width())
            if widget is not None and widget.objectName() == "rowNote":
                noted.append((grid, widget.fontMetrics().horizontalAdvance("-180°/s")))
    for grid in grids:
        grid.setColumnMinimumWidth(0, max(labels))
    for grid, wide in noted:
        grid.setColumnMinimumWidth(2, wide)
