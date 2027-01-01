"""Chooses the line along which the frames of a Fill volume stand."""

from dataclasses import replace

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QLabel, QPushButton, QSlider, QSpinBox, QWidget,
)

from export.time_shape import (
    KINDS, MOST_WAVES, PATH, TWIST, USUAL_PATH, WAVE, TimeShape, drawn,
)
from utils.language import tr

_LINE = "#a05050"  # the red of the stylesheet that can still be seen as a thin line


class ShapeControls(QWidget):
    """A list, a slider for how much, and a pop-up with the finer settings."""

    #: The user changed something; carries a ``TimeShape``.
    changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._shape = TimeShape()
        self._last = {}          # kind -> the values it had last
        self._updating = False
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        grid.addWidget(QLabel(tr("Shape:")), 0, 0)
        self.kind = QComboBox()
        self.kind.setAccessibleName(tr("Shape of time"))
        self.kind.setToolTip(tr("The line along which the frames stand"))
        for index, (name, kind) in enumerate(KINDS.items()):
            self.kind.addItem(kind.text, name)
            self.kind.setItemData(index, kind.tip, Qt.ToolTipRole)
        grid.addWidget(self.kind, 0, 1, 1, 2)
        self.more = QPushButton(tr("More…"))
        self.more.setObjectName("linkButton")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setAccessibleName(tr("Finer settings of the shape of time"))
        self.more.setToolTip(tr("To which side it turns, how many waves, your own line"))
        self.more.clicked.connect(self._open_details)
        grid.addWidget(self.more, 2, 1, 1, 2, Qt.AlignLeft)
        self.amount = QSlider(Qt.Horizontal)
        self.amount.setAccessibleName(tr("How much time is bent"))
        self.amount.setToolTip(tr("How much the line is bent; at the left end it is straight.\n"
                                  "Double-click for the usual value."))
        self.amount_note = QLabel()
        self.amount_note.setObjectName("rowNote")
        self.amount_note.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._rows = [QLabel(tr("Bend:")), self.amount, self.amount_note]
        for column, widget in enumerate(self._rows):
            grid.addWidget(widget, 1, column)

        self.details = QFrame(self, Qt.Popup)
        self.details.setFrameShape(QFrame.StyledPanel)
        form = QGridLayout(self.details)
        self.pad_note = QLabel()
        self.pad_note.setWordWrap(True)
        form.addWidget(self.pad_note, 0, 0, 1, 2)
        self.pad = LinePad()
        form.addWidget(self.pad, 1, 0, 1, 2)
        self.waves = QSpinBox()
        self.waves.setRange(1, MOST_WAVES)
        self.waves.setKeyboardTracking(False)
        self.waves.setAccessibleName(tr("Number of waves"))
        self.waves_label = QLabel(tr("Waves:"))
        form.addWidget(self.waves_label, 2, 0)
        form.addWidget(self.waves, 2, 1)
        self.upwards = QCheckBox(tr("Turn upwards"))
        self.upwards.setToolTip(tr("Up and down instead of to the sides"))
        form.addWidget(self.upwards, 3, 0, 1, 2)
        self.other_way = QCheckBox(tr("The other way round"))
        self.other_way.setToolTip(tr("Left instead of right, down instead of up"))
        form.addWidget(self.other_way, 4, 0, 1, 2)

        self.kind.activated.connect(self._on_kind)
        self.amount.valueChanged.connect(lambda value: self._change(amount=float(value)))
        self.waves.valueChanged.connect(lambda value: self._change(waves=value))
        self.upwards.toggled.connect(lambda on: self._change(upwards=on))
        self.other_way.toggled.connect(lambda on: self._change(other_way=on))
        self.pad.drawn.connect(lambda path: self._change(path=path))
        self.amount.installEventFilter(self)
        self._refresh()

    def _open_details(self):
        self.details.adjustSize()
        corner = self.more.mapToGlobal(self.more.rect().bottomRight())
        self.details.move(corner - QPoint(self.details.width(), 0))
        self.details.show()

    def value(self):
        return self._shape

    def set_value(self, shape):
        """Show this without telling anybody."""
        self._shape = shape
        self._last[shape.kind] = shape
        self._refresh()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonDblClick:
            self._change(amount=float(KINDS[self._shape.kind].usual))
            return True
        return super().eventFilter(watched, event)

    def _on_kind(self, _index):
        kind = self.kind.currentData()
        if kind != self._shape.kind:
            now = self._shape
            self.set_value(self._last.get(kind) or TimeShape.of(
                kind, upwards=now.upwards and kind != TWIST, other_way=now.other_way))
            self.changed.emit(self._shape)
            if kind == PATH and self.isVisible():
                self._open_details()  # nobody would look for the drawing area

    def _change(self, **changes):
        if not self._updating:
            self.set_value(replace(self._shape, **changes))
            self.changed.emit(self._shape)

    def _refresh(self):
        shape = self._shape
        kind = KINDS[shape.kind]
        self._updating = True
        self.kind.setCurrentIndex(self.kind.findData(shape.kind))
        self.amount.setRange(0, kind.most)
        self.amount.setPageStep(max(1, kind.most // 24))
        self.amount.setValue(round(shape.amount))
        self.waves.setValue(shape.waves)
        self.upwards.setChecked(shape.upwards)
        self.other_way.setChecked(shape.other_way)
        self._updating = False
        self.amount_note.setText(f"{round(shape.amount)}{' ' * (kind.unit == '%')}{kind.unit}")
        self.pad.set_path(shape.path, shape.upwards)
        self.pad_note.setText(
            tr("Draw how time goes, seen from the side. It begins at the dot.") if shape.upwards
            else tr("Draw how time goes, seen from above. It begins at the dot."))
        for widget in (*self._rows, self.more):
            widget.setVisible(kind.most > 0)
        for widget in (self.pad, self.pad_note):
            widget.setVisible(shape.kind == PATH)
        for widget in (self.waves, self.waves_label):
            widget.setVisible(shape.kind == WAVE)
        self.upwards.setVisible(shape.kind != TWIST)
        if self.details.isVisible():
            self.details.adjustSize()


class LinePad(QWidget):
    """A sheet to draw a line on with the mouse.  Up is the way that the film goes."""

    #: A new line; carries the ``path`` of a ``TimeShape``.
    drawn = Signal(object)

    _SIDE, _MARGIN = 220, 18
    _SHORTEST = 10           # pixels; less was only a click

    def __init__(self, parent=None):
        super().__init__(parent)
        self._path = USUAL_PATH
        self._sideways = False
        self._mouse = []         # pixels of the line that is being drawn
        self.setFixedSize(self._SIDE, self._SIDE)
        self.setCursor(Qt.CrossCursor)
        self.setAccessibleName(tr("Your own line of time"))
        self.setToolTip(tr("Draw with the mouse; double-click for the usual line"))

    def set_path(self, path, sideways=False):
        """Show this line; *sideways* if the film goes to the right instead of up."""
        self._path, self._sideways = path or USUAL_PATH, sideways
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._mouse = [event.position()]
            self.update()

    def mouseMoveEvent(self, event):
        if self._mouse:
            self._mouse.append(event.position())
            self.update()

    def mouseReleaseEvent(self, _event):
        line, self._mouse = self._mouse, []
        self.update()
        box = QPolygonF(line).boundingRect()
        if max(box.width(), box.height()) > self._SHORTEST:
            self.drawn.emit(drawn([self._from_paper(p.x(), p.y()) for p in line]))

    def mouseDoubleClickEvent(self, _event):
        self._mouse = []
        self.drawn.emit(USUAL_PATH)

    def _from_paper(self, x, y):
        """(across, away) of a pixel."""
        return (-y, x) if self._sideways else (x, -y)

    def _pixels(self):
        """The line in the middle of the sheet."""
        points = [(away, -across) if self._sideways else (across, -away)
                  for across, away in self._path]
        room = self._SIDE - 2 * self._MARGIN
        low = [min(axis) for axis in zip(*points)]
        size = [max(axis) - least for axis, least in zip(zip(*points), low)]
        scale = room / max(*size, 1e-6)
        return [QPointF(*(self._SIDE / 2 + scale * (value - least - long / 2)
                          for value, least, long in zip(point, low, size)))
                for point in points]

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        faint = palette.text().color()
        faint.setAlpha(40)
        painter.setPen(faint)
        for step in range(1, 4):
            place = step * self._SIDE / 4
            painter.drawLine(QPointF(place, 0), QPointF(place, self._SIDE))
            painter.drawLine(QPointF(0, place), QPointF(self._SIDE, place))
        painter.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        points = self._mouse or self._pixels()
        accent = QColor(_LINE)
        painter.setPen(QPen(accent, 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPolyline(QPolygonF(points))
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(points[0], 6, 6)
