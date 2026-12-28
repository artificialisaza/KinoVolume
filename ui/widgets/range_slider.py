"""Slider with In and Out marks and an independent playhead."""

from PySide6.QtCore import QPointF, QRect, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget


class RangeSlider(QWidget):
    """A track with a ball (the playhead) and two marks below it, [low, high].

    Only a mark's own tab moves that mark.  A press anywhere else moves the
    playhead, which never changes the marks.  The In tab hangs to the left of
    its frame and the Out tab to the right, so they can't cover each other, and
    both are below the ball, so all three can always be grabbed.
    """

    range_changed = Signal(int, int)
    handle_dragged = Signal(int)  # emits the value of whichever handle is being dragged
    playhead_moved = Signal(int)  # by the mouse only
    shot_selected = Signal(int, int)  # emits (start, end) of the clicked shot segment

    MARGIN = 16  # room for the tabs beside the first and last frame
    TRACK_Y = 7
    TRACK_HEIGHT = 6
    BALL_RADIUS = 6
    TAB_WIDTH = 12
    TAB_TOP = 18
    TAB_HEIGHT = 14
    GRAB_SLOP = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self._minimum = 0
        self._maximum = 100
        self._low = 0
        self._high = 100
        self._playhead = 0
        self._dragging = None  # "low", "high", "playhead", or None
        self._grab_offset = 0
        self._markers = []  # list of int frame indices for cut markers
        self.setFixedHeight(self.TAB_TOP + self.TAB_HEIGHT + 2)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Timeline")

    def set_range(self, minimum, maximum):
        """Set the limits.  Both marks are kept if they still fit."""
        self._minimum = minimum
        self._maximum = max(minimum, maximum)
        self.set_values(self._low, self._high)
        self.set_playhead(self._playhead)

    def set_values(self, low, high):
        """Move both marks together.

        This is the only way to change them from code.  Setting one at a time
        would limit the first by the *old* position of the second.  The marks
        stay at least one step apart whenever the range has room for that.
        """
        low, high = sorted((low, high))
        gap = self._gap()
        self._low = max(self._minimum, min(low, self._maximum - gap))
        self._high = max(self._low + gap, min(high, self._maximum))
        self.update()

    def _gap(self):
        return 1 if self._maximum > self._minimum else 0

    def low(self):
        return self._low

    def high(self):
        return self._high

    def playhead(self):
        return self._playhead

    def set_playhead(self, value):
        """Move the ball.  It may be outside the marks and never moves them."""
        value = max(self._minimum, min(int(value), self._maximum))
        if value != self._playhead:
            self._playhead = value
            self.update()

    def set_markers(self, markers):
        """Set cut detection marker positions (list of int frame indices)."""
        self._markers = sorted(markers)
        self.update()

    def markers(self):
        return list(self._markers)

    def _val_to_x(self, value):
        """Map a value to a pixel x-coordinate."""
        span = self._maximum - self._minimum
        if span <= 0:
            return self.MARGIN
        usable = self.width() - 2 * self.MARGIN
        return round(self.MARGIN + (value - self._minimum) / span * usable)

    def _x_to_val(self, x):
        """Map a pixel x-coordinate to a value."""
        usable = self.width() - 2 * self.MARGIN
        if usable <= 0:
            return self._minimum
        frac = max(0.0, min(1.0, (x - self.MARGIN) / usable))
        return round(self._minimum + frac * (self._maximum - self._minimum))

    def _tab_rect(self, which):
        x = self._val_to_x(self._low if which == "low" else self._high)
        left = x - self.TAB_WIDTH if which == "low" else x
        return QRect(left, self.TAB_TOP, self.TAB_WIDTH, self.TAB_HEIGHT)

    def _part_at(self, x, y):
        """What a press at this place takes hold of."""
        if y >= self.TAB_TOP - 1:
            slop = self.GRAB_SLOP
            hits = [which for which in ("low", "high")
                    if self._tab_rect(which).adjusted(-slop, 0, slop, 0).contains(
                        int(x), max(int(y), self.TAB_TOP))]
            if hits:
                return min(hits, key=lambda which: abs(
                    self._tab_rect(which).center().x() - x))
        return "playhead"

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        track_bottom = self.TRACK_Y + self.TRACK_HEIGHT

        # Background track
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor("#3a3a3a")))
        p.drawRoundedRect(
            self.MARGIN, self.TRACK_Y, max(0, self.width() - 2 * self.MARGIN),
            self.TRACK_HEIGHT, 2, 2)

        # Selected range highlight
        x_low = self._val_to_x(self._low)
        x_high = self._val_to_x(self._high)
        p.setBrush(QBrush(QColor("#b83030")))
        p.drawRect(x_low, self.TRACK_Y, x_high - x_low, self.TRACK_HEIGHT)

        # Cut detection markers (vertical lines across the track)
        p.setPen(QPen(QColor("#ffcc00"), 1))
        for m in self._markers:
            if self._minimum <= m <= self._maximum:
                mx = self._val_to_x(m)
                p.drawLine(mx, self.TRACK_Y - 3, mx, track_bottom + 3)

        # Marks: a line up to the track and a tab pointing at the range
        for which, x in (("low", x_low), ("high", x_high)):
            color = QColor("#ff4444" if self._dragging == which else "#cc3333")
            rect = self._tab_rect(which)
            p.setPen(QPen(color, 2))
            p.drawLine(x, self.TRACK_Y, x, rect.bottom())
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(color))
            outer = rect.left() if which == "low" else rect.right() + 1
            slope = 4 if which == "low" else -4
            p.drawPolygon(QPolygonF([
                QPointF(x, rect.top()), QPointF(outer + slope, rect.top()),
                QPointF(outer, rect.top() + 4), QPointF(outer, rect.bottom() + 1),
                QPointF(x, rect.bottom() + 1)]))

        # Playhead: a white ball with a thin line, on top of everything
        x = self._val_to_x(self._playhead)
        middle = self.TRACK_Y + self.TRACK_HEIGHT / 2
        p.setPen(QPen(QColor("#ffffff"), 1))
        p.drawLine(QPointF(x, 0), QPointF(x, self.TAB_TOP + self.TAB_HEIGHT))
        p.setPen(QPen(QColor("#222222"), 1))
        p.setBrush(QBrush(QColor("#ffffff")))
        p.drawEllipse(QPointF(x, middle), self.BALL_RADIUS, self.BALL_RADIUS)
        p.end()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        position = event.position()
        self._dragging = self._part_at(position.x(), position.y())
        self.update()
        # Taking hold of a mark must not move it: the tab is beside its frame.
        self._grab_offset = 0
        if self._dragging != "playhead":
            value = self._low if self._dragging == "low" else self._high
            self._grab_offset = self._val_to_x(value) - position.x()
        else:
            # Announced even if the ball was here already: holding it stops playback
            self.set_playhead(self._x_to_val(position.x()))
            self.playhead_moved.emit(self._playhead)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._move_handle(event.position().x() + self._grab_offset)

    def mouseReleaseEvent(self, event):
        self._dragging = None
        self.update()

    def mouseDoubleClickEvent(self, event):
        """Double-click between markers to select that shot segment."""
        if not self._markers or event.button() != Qt.LeftButton:
            return
        val = self._x_to_val(event.position().x())
        # Build boundaries: [minimum, *markers, maximum]
        bounds = [self._minimum] + self._markers + [self._maximum]
        for i in range(len(bounds) - 1):
            if bounds[i] <= val <= bounds[i + 1]:
                start = bounds[i]
                end = bounds[i + 1]
                self.shot_selected.emit(start, end)
                break

    def _move_handle(self, x):
        val = self._x_to_val(x)
        if self._dragging == "low":
            val = max(min(val, self._high - self._gap()), self._minimum)
            if val != self._low:
                self._low = val
                self.update()
                self.range_changed.emit(self._low, self._high)
                self.handle_dragged.emit(val)
        elif self._dragging == "high":
            val = min(max(val, self._low + self._gap()), self._maximum)
            if val != self._high:
                self._high = val
                self.update()
                self.range_changed.emit(self._low, self._high)
                self.handle_dragged.emit(val)
        elif self._dragging == "playhead" and val != self._playhead:
            self.set_playhead(val)
            self.playhead_moved.emit(val)
