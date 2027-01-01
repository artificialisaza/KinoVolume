"""What the settings of every kind have in common: even rows, and a line about the result."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget

from ui.widgets.section import Section
from utils.language import tr

_NAMES = 84             # px that the column of names has at least, so that the rows stand in line
_NUMBER = 86            # px that a number with its unit has at least


class Rows(QGridLayout):
    """Names at the left, what they name beside them, all in line."""

    def __init__(self):
        super().__init__()
        self.setContentsMargins(0, 0, 0, 0)
        self.setHorizontalSpacing(8)
        self.setVerticalSpacing(7)
        self.setColumnMinimumWidth(0, _NAMES)
        self.setColumnStretch(1, 1)
        self.setColumnStretch(2, 1)

    def add(self, name, *widgets, tip=""):
        """One row.  Returns everything in it, to show and hide together."""
        row = self.rowCount()
        label = QLabel(name)
        label.setToolTip(tip or widgets[0].toolTip())
        self.addWidget(label, row, 0)
        if all(isinstance(widget, QSpinBox) for widget in widgets):
            for column, widget in enumerate(widgets, 1):        # each takes one half
                self.addWidget(widget, row, column)
            return [label, *widgets]
        beside = QHBoxLayout()
        beside.setSpacing(8)
        for widget in widgets:
            beside.addWidget(widget, 0 if isinstance(widget, (QLabel, QSpinBox)) else 1)
        self.addLayout(beside, row, 1, 1, 2)
        return [label, *widgets]

    def wide(self, widget):
        """Something that has no name beside it."""
        self.addWidget(widget, self.rowCount(), 0, 1, 3)
        return widget


class Borders(QGridLayout):
    """How much of the picture is left out at each side: two rows of two numbers."""

    def __init__(self, tips, most=(0, 0)):
        super().__init__()
        self.setContentsMargins(0, 0, 0, 0)
        self.setHorizontalSpacing(8)
        self.setVerticalSpacing(7)
        self.setColumnStretch(1, 1)
        self.setColumnStretch(3, 1)
        self.setColumnMinimumWidth(2, 60)
        names = tr("Left:"), tr("Right:"), tr("Top:"), tr("Bottom:")
        self.spins = []
        for number, (name, tip) in enumerate(zip(names, tips)):
            row, side = divmod(number, 2)
            label, spin = QLabel(name), number_box(0, most[row], tip)
            label.setToolTip(tip)
            spin.setAccessibleName(name.rstrip(":"))
            if side:
                label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.addWidget(label, row, 2 * side)
            self.addWidget(spin, row, 2 * side + 1)
            self.spins.append(spin)


def number_box(least, most, tip="", suffix=" px"):
    box = QSpinBox()
    box.setRange(least, most)
    box.setSuffix(suffix)
    box.setToolTip(tip)
    box.setMinimumWidth(_NUMBER)
    return box


def note(text=""):
    """Small grey words below something."""
    label = QLabel(text)
    label.setObjectName("infoLabel")
    label.setWordWrap(True)
    return label


class Panel(QWidget):
    """The settings of one kind of volume, in sections."""

    settings_changed = Signal()
    result_told = Signal()      # ``result`` says something else

    def __init__(self, project_state, parent=None):
        super().__init__(parent)
        self._state = project_state
        self.result = "", ""    # what will be made: in a line, and with all its numbers
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(0)

    def section(self, title, *args, **more):
        made = Section(title, *args, **more)
        self.column.addWidget(made)
        return made

    def tell(self, line="", details=""):
        """Say what will be made with these settings."""
        if (line, details) != self.result:
            self.result = line, details
            self.result_told.emit()
