"""Chooses which parts of the frames of a Fill volume are visible."""

from dataclasses import replace

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QLabel, QPushButton, QSlider, QSpinBox, QWidget,
)

from processing.visible_parts import CHOICES, MAX_REACH, Show
from utils.language import tr

_LEAST_TIP = (tr("How strong something must be to stay visible.\n"
                 "0 % shows everything, 100 % nothing. Double-click for the usual value."))


class VisibleControls(QWidget):
    """A list, the slider that its choice needs, and a pop-up with the finer settings."""

    #: The user changed something; carries a ``Show``.
    changed = Signal(object)

    def __init__(self, parent=None, label=tr("Show:")):
        super().__init__(parent)
        self._show = Show()
        self._last = {}          # what -> the values it had last
        self._updating = False
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        self.title = QLabel(label)
        grid.addWidget(self.title, 0, 0)
        self.what = QComboBox()
        self.what.setAccessibleName(tr("Visible parts of the frames"))
        self.what.setToolTip(tr("Which parts of the frames are visible; the rest is see-through"))
        for index, (name, choice) in enumerate(CHOICES.items()):
            self.what.addItem(choice.text, name)
            self.what.setItemData(index, choice.tip, Qt.ToolTipRole)
        grid.addWidget(self.what, 0, 1, 1, 2)
        self.more = QPushButton(tr("More…"))
        self.more.setObjectName("linkButton")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setAccessibleName(tr("Finer settings of what is visible"))
        self.more.setToolTip(tr("Softness, distance between compared frames, camera movement"))
        self.more.clicked.connect(self._open_details)
        grid.addWidget(self.more, 2, 1, 1, 2, Qt.AlignLeft)
        self.least = self._slider(tr("Strength needed to be visible"), _LEAST_TIP)
        self.least_note = QLabel()
        self.least_note.setObjectName("rowNote")
        self.least_note.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._rows = [QLabel(tr("From:")), self.least, self.least_note]
        for column, widget in enumerate(self._rows):
            grid.addWidget(widget, 1, column)

        self.details = QFrame(self, Qt.Popup)
        self.details.setFrameShape(QFrame.StyledPanel)
        form = QGridLayout(self.details)
        self.soft = self._slider(tr("Softness of the border"),
                                 tr("How gradually the visible parts end"))
        self.soft.setMinimumWidth(120)
        self.soft_note = QLabel()
        self.soft_note.setFixedWidth(36)
        for column, widget in enumerate((QLabel(tr("Softness:")), self.soft, self.soft_note)):
            form.addWidget(widget, 0, column)
        self.reach = QSpinBox()
        self.reach.setRange(1, MAX_REACH)
        self.reach.setPrefix("± ")
        self.reach.setSuffix(tr(" frames"))
        self.reach.setKeyboardTracking(False)
        self.reach.setAccessibleName(tr("Frames to compare with"))
        self.reach.setToolTip(tr("Each frame is compared with frames up to this far away.\n"
                                 "More finds slower movements."))
        reach_label = QLabel(tr("Compare with:"))
        form.addWidget(reach_label, 1, 0)
        form.addWidget(self.reach, 1, 1, 1, 2)
        self.steady = QCheckBox(tr("Ignore the camera's movement"))
        self.steady.setToolTip(tr("When the camera turns or shakes, only what moves by itself "
                                  "counts.\nOff: a moving camera makes everything move."))
        form.addWidget(self.steady, 2, 0, 1, 3)
        self._comparing = [reach_label, self.reach, self.steady]

        self.what.activated.connect(self._on_what)
        self.least.valueChanged.connect(lambda value: self._change(least=value / 100))
        self.soft.valueChanged.connect(lambda value: self._change(soft=value / 100))
        self.reach.valueChanged.connect(lambda value: self._change(reach=value))
        self.steady.toggled.connect(lambda on: self._change(steady=on))
        self.least.installEventFilter(self)
        self._refresh()

    def _open_details(self):
        self.details.adjustSize()
        corner = self.more.mapToGlobal(self.more.rect().bottomRight())
        self.details.move(corner - QPoint(self.details.width(), 0))
        self.details.show()

    @staticmethod
    def _slider(name, tip):
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setAccessibleName(name)
        slider.setToolTip(tip)
        return slider

    def value(self):
        return self._show

    def set_value(self, show):
        """Show this without telling anybody."""
        self._show = show
        self._last[show.what] = show
        self._refresh()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonDblClick:
            self._change(least=self._show.choice.least)
            return True
        return super().eventFilter(watched, event)

    def _on_what(self, _index):
        what = self.what.currentData()
        if what != self._show.what:
            self.set_value(self._last.get(what) or Show.of(what, self._show.steady))
            self.changed.emit(self._show)

    def _change(self, **changes):
        if not self._updating:
            self.set_value(replace(self._show, **changes))
            self.changed.emit(self._show)

    def _refresh(self):
        show = self._show
        self._updating = True
        self.what.setCurrentIndex(self.what.findData(show.what))
        self.least.setValue(round(100 * show.least))
        self.soft.setValue(round(100 * show.soft))
        self.reach.setValue(show.reach)
        self.steady.setChecked(show.steady)
        self._updating = False
        self.least_note.setText(f"{round(100 * show.least)} %")
        self.soft_note.setText(f"{round(100 * show.soft)} %")
        for widget in (*self._rows, self.more):
            widget.setVisible(show.on)
        for widget in self._comparing:
            widget.setVisible(bool(show.choice.reach))
