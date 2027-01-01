"""Shows a solid body that can be turned, and makes it beside the window."""

import logging
import threading
import time
from dataclasses import dataclass, replace

from PySide6.QtCore import QObject, QPointF, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from export.fill_scene import FillLayout
from export.print_picture import Picture
from export.print_solid import NothingSolid, Outlines, Print, make
from processing.visible_parts import Show
from utils.language import tr

logger = logging.getLogger(__name__)

_CELLS = 110                # along the longest side of a preview
_JOIN_SECONDS = 5.0
_STILL = 180                # ms after the last movement, until it is drawn finely
_BACK = 30, 30, 30
_DEGREES = 0.5              # for each pixel
_ZOOMS = 0.5, 6.0


@dataclass(frozen=True)
class Wanted:
    """What to make a preview of."""

    layout: FillLayout
    how: Print
    show: Show
    colors: bool = False

    def coarse(self):
        """*how* with cells just fine enough for the screen."""
        return replace(self.how, detail=max(self.how.detail, self.how.size / _CELLS))


class _Outdated(Exception):
    pass


class BodyMaker(QObject):
    """Makes the body that was asked for last.  Use it from the main thread."""

    #: ``(Wanted, Body, Picture, None)`` or ``(Wanted, None, None, reason)``.
    made = Signal(object, object, object, object)
    _arrived = Signal(object)

    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self._paths = list(paths)
        self._condition = threading.Condition()
        self._wanted, self._closed = None, False
        self._arrived.connect(self._deliver, Qt.QueuedConnection)
        self._thread = threading.Thread(target=self._run, name="BodyMaker", daemon=True)
        self._thread.start()

    def want(self, wanted):
        with self._condition:
            self._wanted = wanted
            self._condition.notify()

    def close(self):
        """End the thread.  Returns whether it ended in time."""
        with self._condition:
            self._closed, self._wanted = True, None
            self._condition.notify()
        self._thread.join(_JOIN_SECONDS)
        return not self._thread.is_alive()

    @Slot(object)
    def _deliver(self, answer):
        if answer[0] is self._wanted:       # nothing newer was asked for meanwhile
            self.made.emit(*answer)

    # -- in the thread --------------------------------------------------------------------

    def _run(self):
        outlines, done = None, None
        while True:
            with self._condition:
                while not self._closed and (self._wanted is None or self._wanted is done):
                    self._condition.wait()
                if self._closed:
                    return
                wanted = self._wanted
            if outlines is None or outlines.show != (wanted.show if wanted.show.on else None):
                outlines = Outlines(self._paths, wanted.show)

            def progress(_done, _total, wanted=wanted):
                if self._wanted is not wanted:
                    raise _Outdated
                time.sleep(0.0005)          # let the interface have Python's lock

            try:
                body = make(outlines, wanted.layout, wanted.coarse(), progress, wanted.colors)
                answer = wanted, body, Picture(body), None
            except _Outdated:
                continue
            except NothingSolid as reason:
                answer = wanted, None, None, str(reason)
            except Exception as error:
                logger.exception("The body can't be made")
                answer = wanted, None, None, tr("This can't be made: {error}", error=error)
            done = wanted
            self._arrived.emit(answer)


class BodyView(QWidget):
    """A body from any side.  Drag to turn it, use the wheel to come closer."""

    def __init__(self, parent=None, start=(30.0, 20.0)):
        super().__init__(parent)
        self._start = *start, 1.0
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 300)
        self.setCursor(Qt.OpenHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(tr("Preview of the printed body"))
        self.setToolTip(tr("Drag to turn it, scroll to come closer, double-click for the start"))
        self.turn, self.tilt, self.zoom = self._start
        self.picture, self._note, self._busy = None, "", False
        self._drawn, self._from, self._fine = None, None, False
        self._still = QTimer(self, singleShot=True, interval=_STILL)
        self._still.timeout.connect(self._draw_finely)

    def sizeHint(self):
        return QSize(520, 440)

    def show_body(self, picture):
        self.picture, self._note = picture, ""
        self._changed()

    def show_note(self, text):
        """Say why there is nothing to see."""
        self.picture, self._note = None, text
        self._changed()

    def set_busy(self, busy):
        """Whether a newer body is on its way."""
        if busy != self._busy:
            self._busy = busy
            self.update()

    def look_from(self, turn, tilt, zoom=1.0):
        self.turn = turn % 360
        self.tilt = min(max(tilt, -89.0), 89.0)
        self.zoom = min(max(zoom, _ZOOMS[0]), _ZOOMS[1])
        self._changed()

    def _changed(self):
        self._drawn, self._fine = None, False
        self._still.start()
        self.update()

    def _draw_finely(self):
        if self._from is None:
            self._drawn, self._fine = None, True
            self.update()

    def _draw(self):
        ratio = self.devicePixelRatioF()
        wide, high = (max(1, round(side * ratio)) for side in (self.width(), self.height()))
        # Twice the size and made smaller: no jagged borders.  While it moves, half of it.
        factor = 2 if self._fine else 1 / ratio
        drawn = self.picture.draw(max(1, round(wide * factor)), max(1, round(high * factor)),
                                  self.turn, self.tilt, _BACK, self.zoom)
        image = QImage(drawn.data, drawn.shape[1], drawn.shape[0], 3 * drawn.shape[1],
                       QImage.Format_RGB888)
        image = image.scaled(wide, high, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        image.setDevicePixelRatio(ratio)
        return image

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(*_BACK))
        if self.picture is not None:
            if self._drawn is None:
                self._drawn = self._draw()
            painter.drawImage(QPointF(0, 0), self._drawn)
        painter.setPen(QColor(190, 190, 190))
        if self._note:
            painter.drawText(self.rect().adjusted(40, 0, -40, 0),
                             Qt.AlignCenter | Qt.TextWordWrap, self._note)
        elif self._busy:
            painter.drawText(self.rect().adjusted(12, 8, -12, -8), Qt.AlignTop | Qt.AlignLeft,
                             tr("Working…"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._changed()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._from = event.position(), self.turn, self.tilt
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._from is None:
            return
        start, turn, tilt = self._from
        way = event.position() - start
        self.look_from(turn - way.x() * _DEGREES, tilt + way.y() * _DEGREES, self.zoom)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._from is not None:
            self._from = None
            self.setCursor(Qt.OpenHandCursor)
            self._still.start()

    def mouseDoubleClickEvent(self, _event):
        self.look_from(*self._start)

    def wheelEvent(self, event):
        way = event.pixelDelta().y() / 4 or event.angleDelta().y() / 8
        self.look_from(self.turn, self.tilt, self.zoom * 1.01 ** way)
        event.accept()

    def keyPressEvent(self, event):
        steps = {Qt.Key_Left: (15, 0, 1), Qt.Key_Right: (-15, 0, 1), Qt.Key_Up: (0, 10, 1),
                 Qt.Key_Down: (0, -10, 1), Qt.Key_Plus: (0, 0, 1.2), Qt.Key_Minus: (0, 0, 1 / 1.2)}
        if event.key() not in steps:
            super().keyPressEvent(event)
            return
        turn, tilt, factor = steps[event.key()]
        self.look_from(self.turn + turn, self.tilt + tilt, self.zoom * factor)
