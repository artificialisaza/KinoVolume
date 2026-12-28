"""Shows which part of the 3D view gets into a video."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QWidget

_COLOR = "#e07050"


class SafeFrame(QObject):
    """Four thin lines over the 3D picture.

    Solid widgets, because Qt can't put anything see-through over a picture that
    the graphics card draws.  They never get into a video or a capture.
    """

    def __init__(self, parent, picture):
        super().__init__(parent)
        self._picture = picture
        self._aspect = None
        self._lines = [QWidget(parent) for _ in range(4)]
        for line in self._lines:
            line.setStyleSheet(f"background: {_COLOR};")
            line.setAttribute(Qt.WA_TransparentForMouseEvents)
            line.hide()
        picture.installEventFilter(self)

    def show(self, aspect):
        """A frame of this width by height, or none."""
        self._aspect = aspect
        self._place()

    def rectangle(self):
        """``(x, y, width, height)`` inside the picture."""
        width, height = self._picture.width(), self._picture.height()
        wide = min(width, round(height * self._aspect))
        high = min(height, round(width / self._aspect))
        return (width - wide) // 2, (height - high) // 2, wide, high

    def _place(self):
        if self._aspect is None:
            for line in self._lines:
                line.hide()
            return
        x, y, wide, high = self.rectangle()
        corner = self._picture.pos()
        x, y = x + corner.x(), y + corner.y()
        places = ((x, y, wide, 1), (x, y + high - 1, wide, 1),
                  (x, y, 1, high), (x + wide - 1, y, 1, high))
        for line, place in zip(self._lines, places):
            line.setGeometry(*place)
            line.stackUnder(self._picture)  # then just above it: under all panels
            self._picture.stackUnder(line)
            line.show()

    def eventFilter(self, _watched, event):
        if event.type() in (QEvent.Resize, QEvent.Move):
            self._place()
        return False
