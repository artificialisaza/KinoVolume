"""Mouse, wheel and trackpad over the 3D view.

Everything is handled here and nothing reaches VTK, which has its own ideas
about the same events (and keys: ``q`` closes the view).
"""

import math
import weakref

from PySide6.QtCore import QEvent, QObject, Qt, Signal

from utils import preferences

DEGREES_PER_PIXEL = 0.25
WHEEL_NOTCH = 1.08       # how much closer one notch goes
_NOTCH = 120             # what Qt reports for it
_ZOOM_PER_PIXEL = 0.005
_KEYS = QEvent.KeyPress, QEvent.KeyRelease
_BUTTONS = {
    (Qt.LeftButton, Qt.NoModifier): "orbit",
    (Qt.LeftButton, Qt.ShiftModifier): "pan",
    (Qt.LeftButton, Qt.ControlModifier): "roll",
    (Qt.MiddleButton, Qt.NoModifier): "pan",
    (Qt.RightButton, Qt.NoModifier): "zoom",
}


class NavigationSettings:
    """How zooming feels to this user; remembered between sessions.

    Every volume has one of these, and they all follow when one of them is changed.
    """

    NAMES = "zoom_speed", "invert_zoom", "scroll_zooms"
    _all = weakref.WeakSet()

    def __init__(self):
        self._load()
        self._all.add(self)

    def _load(self):
        for name in self.NAMES:
            setattr(self, name, preferences.get(name))

    def save(self):
        for name in self.NAMES:
            preferences.put(name, getattr(self, name))
        self.follow()

    @classmethod
    def follow(cls):
        """What is written down counts for every volume from now on."""
        for settings in cls._all:
            settings._load()


class Navigation(QObject):
    """Turns input on *widget* into camera moves of *camera*."""

    #: Double click, in pixels of the widget.
    picked = Signal(float, float)

    def __init__(self, widget, camera, settings, parent=None):
        super().__init__(parent)
        self._widget, self._camera, self.settings = widget, camera, settings
        self._drag = None  # what the held button does
        self._at = None
        self.grabber = None  # may take the left button: hover, grab, drag, release
        self.enabled = True  # off: VTK gets everything, as its own widgets need
        widget.setMouseTracking(True)  # to hear of moves without a button too
        widget.installEventFilter(self)

    def _viewport(self):
        return self._widget.width(), self._widget.height()

    def eventFilter(self, _watched, event):
        if not self.enabled:
            return False
        kind = event.type()
        if kind == QEvent.Wheel:
            self._scroll(event)
        elif kind == QEvent.NativeGesture:
            self._gesture(event)
        elif kind == QEvent.MouseButtonPress:
            self._press(event)
        elif kind == QEvent.MouseMove:
            self._move(event)
        elif kind == QEvent.MouseButtonRelease:
            if self._drag == "grab":
                self.grabber.release()
                self._hover(event)
            self._drag = None
            self._camera.hold(False)
        elif kind == QEvent.MouseButtonDblClick:
            if event.button() == Qt.LeftButton:
                self.picked.emit(event.position().x(), event.position().y())
        elif kind in _KEYS:
            event.ignore()  # on to the parents, but not to VTK
            return True
        else:
            return False
        event.accept()
        return True

    # --- buttons ---------------------------------------------------------------

    def _press(self, event):
        modifiers = event.modifiers() & (
            Qt.ShiftModifier | Qt.ControlModifier)
        self._drag = _BUTTONS.get((event.button(), modifiers))
        self._at = event.position()
        if self._drag == "orbit" and self.grabber is not None and self.grabber.grab(
                self._at.x(), self._at.y(), self._viewport()):
            self._drag = "grab"
            self._widget.setCursor(Qt.ClosedHandCursor)
        if self._drag:
            self._camera.hold(True)

    def _move(self, event):
        if self._drag is None:
            self._hover(event)
            return
        if self._drag == "grab":
            self.grabber.drag(event.position().x(), event.position().y())
            return
        moved, self._at = event.position() - self._at, event.position()
        dx, dy = moved.x(), moved.y()
        if self._drag == "orbit":
            self._orbit(dx, dy)
        elif self._drag == "pan":
            self._camera.pan(dx, dy, self._viewport())
        elif self._drag == "roll":
            self._camera.roll(dx * DEGREES_PER_PIXEL)
        else:
            self._zoom(math.exp(-dy * _ZOOM_PER_PIXEL))

    def _hover(self, event):
        """Show what a press would do here."""
        if self.grabber is not None:
            at = event.position()
            cursor = self.grabber.hover(at.x(), at.y(), self._viewport())
            if cursor is None:
                self._widget.unsetCursor()
            else:
                self._widget.setCursor(cursor)

    def _orbit(self, dx, dy):
        """The volume follows the hand, so the camera goes the other way."""
        self._camera.orbit(-dx * DEGREES_PER_PIXEL, dy * DEGREES_PER_PIXEL)

    # --- wheel and trackpad ------------------------------------------------------

    def _zoom(self, factor, position=None):
        factor = factor ** self.settings.zoom_speed
        if self.settings.invert_zoom:
            factor = 1 / factor
        pointer = None if position is None else (position.x(), position.y())
        self._camera.zoom_by(factor, pointer, self._viewport())

    @staticmethod
    def _is_trackpad(event):
        """Only a trackpad says when fingers come and go."""
        if event.phase() != Qt.NoScrollPhase:
            return True
        device = event.device()
        return (not event.pixelDelta().isNull() and device is not None
                and device.type() == device.DeviceType.TouchPad)

    def _scroll(self, event):
        if not self._is_trackpad(event):
            angle = event.angleDelta()
            # Shift and Alt turn a wheel sideways on some systems
            notches = (angle.y() or angle.x()) / _NOTCH
            self._zoom(WHEEL_NOTCH ** max(-4.0, min(4.0, notches)), event.position())
            return
        if event.phase() == Qt.ScrollMomentum:
            return  # the fingers are gone: stop where they left it
        moved = event.pixelDelta()
        if moved.isNull():
            moved = event.angleDelta() / 8
        if event.modifiers() & Qt.ShiftModifier:
            self._camera.pan(moved.x(), moved.y(), self._viewport())
        elif bool(event.modifiers() & Qt.ControlModifier) != self.settings.scroll_zooms:
            self._zoom(math.exp(moved.y() * _ZOOM_PER_PIXEL), event.position())
        else:
            self._orbit(moved.x(), moved.y())

    def _gesture(self, event):
        if event.gestureType() == Qt.ZoomNativeGesture:
            self._zoom(max(0.2, 1 + event.value()), event.position())
