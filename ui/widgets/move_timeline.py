"""The keyframes of a move on a line, to be moved with the mouse."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from utils.language import tr

_MARGIN = 14
_REACH = 8           # pixels around a keyframe that still take hold of it
_DRAG = 3            # pixels before a press becomes a drag
_LINE, _TEXT = QColor("#5a5a5a"), QColor("#aaaaaa")
_KEY, _CHOSEN, _HEAD = QColor("#e0e0e0"), QColor("#e07050"), QColor("#e07050")
_STEPS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300)


def tick_step(length, width):
    """Seconds between two numbers, so that they don't touch."""
    return next((s for s in _STEPS if s / length * width >= 38), 600)


class MoveTimeline(QWidget):
    """Shows a :class:`~ui.preview.motion_timeline.Move`; whoever listens changes it."""

    sought = Signal(float)              # look at this moment
    chosen = Signal(int)                # a keyframe was clicked
    drag_began = Signal(bool)           # of the chosen keyframe; True: a copy of it
    dragged = Signal(float)             # the chosen keyframe should be here
    delete_wanted = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._move, self._t, self._index = None, 0.0, -1
        self._press = None              # (x, keyframe or -1, copy)
        self._dragging = False
        self.setFixedHeight(46)
        self.setMinimumWidth(200)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setMouseTracking(True)
        self.setAccessibleName(tr("Timeline of the move"))
        self.setToolTip(tr("Click to see a moment. Drag a keyframe to another time, with ⌥ to "
                           "copy it. Delete removes the chosen one."))

    def show_move(self, move, t, index):
        self._move, self._t, self._index = move, t, index
        self.update()

    # --- places -------------------------------------------------------------------

    def x_of(self, t):
        return _MARGIN + t / self._move.length * (self.width() - 2 * _MARGIN)

    def time_at(self, x):
        share = (x - _MARGIN) / max(1, self.width() - 2 * _MARGIN)
        return min(max(share, 0.0), 1.0) * self._move.length

    def keyframe_at(self, x):
        """The nearest keyframe within reach, or -1."""
        near = [(abs(self.x_of(k.t) - x), i) for i, k in enumerate(self._move.keyframes)]
        distance, index = min(near, default=(_REACH + 1, -1))
        return index if distance <= _REACH else -1

    # --- mouse and keys ----------------------------------------------------------------

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or self._move is None:
            return
        x = event.position().x()
        index = self.keyframe_at(x)
        self._press = (x, index, bool(event.modifiers() & Qt.AltModifier))
        self._dragging = False
        if index >= 0:
            self.chosen.emit(index)
        else:
            self.sought.emit(self.time_at(x))

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if self._press is None:
            over = self._move is not None and self.keyframe_at(x) >= 0
            self.setCursor(Qt.SizeHorCursor if over else Qt.ArrowCursor)
            return
        begin, index, copy = self._press
        if index < 0:
            self.sought.emit(self.time_at(x))
            return
        if not self._dragging:
            if abs(x - begin) < _DRAG:
                return
            self._dragging = True
            self.drag_began.emit(copy)
        self.dragged.emit(self.time_at(x))

    def mouseReleaseEvent(self, _event):
        self._press, self._dragging = None, False

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_wanted.emit()
        else:
            super().keyPressEvent(event)

    # --- drawing ---------------------------------------------------------------------------

    def paintEvent(self, _event):
        if self._move is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font()
        font.setPixelSize(10)
        painter.setFont(font)
        length, line = self._move.length, 18
        painter.setPen(QPen(_LINE, 2))
        painter.drawLine(QPointF(_MARGIN, line), QPointF(self.width() - _MARGIN, line))
        step = tick_step(length, self.width() - 2 * _MARGIN)
        for i in range(int(length / step + 1e-6) + 1):
            x = self.x_of(i * step)
            painter.setPen(_LINE)
            painter.drawLine(QPointF(x, line), QPointF(x, line + 8))
            painter.setPen(_TEXT)
            painter.drawText(QRectF(x - 20, line + 11, 40, 14), Qt.AlignCenter, f"{i * step:g}")
        x = self.x_of(min(self._t, length))
        painter.setPen(QPen(_HEAD, 2))
        painter.drawLine(QPointF(x, 2), QPointF(x, line + 10))
        for index, keyframe in enumerate(self._move.keyframes):
            x = self.x_of(keyframe.t)
            painter.setPen(QPen(QColor("#202020"), 1))
            painter.setBrush(_CHOSEN if index == self._index else _KEY)
            size = 7 if index == self._index else 6
            painter.drawPolygon(QPolygonF([
                QPointF(x, line - size), QPointF(x + size, line),
                QPointF(x, line + size), QPointF(x - size, line)]))
