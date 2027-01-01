"""The one point of a film that every view of the Lab shows."""

from PySide6.QtCore import QObject, Signal


class LabCursor(QObject):
    """A source frame and a pixel.  It always lies inside the film."""

    moved = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.frame = self.x = self.y = 0
        self._frames, self._size = 1, (1, 1)
        self._telling = False

    def set_film(self, frame_count, size):
        """Limits for another film.  The point goes to the middle of its first frame."""
        self._frames, self._size = frame_count, size
        self.frame, self.x, self.y = 0, size[0] // 2, size[1] // 2
        self._tell()

    def set(self, frame=None, x=None, y=None):
        """Go somewhere; what isn't given stays.  Returns whether anything changed.

        A view that sets the cursor while it is being told about a move changes nothing,
        so views can't chase each other.
        """
        if self._telling:
            return False
        before = self.frame, self.x, self.y
        if frame is not None:
            self.frame = min(max(int(frame), 0), self._frames - 1)
        if x is not None:
            self.x = min(max(int(x), 0), self._size[0] - 1)
        if y is not None:
            self.y = min(max(int(y), 0), self._size[1] - 1)
        if (self.frame, self.x, self.y) == before:
            return False
        self._tell()
        return True

    def _tell(self):
        self._telling = True
        try:
            self.moved.emit()
        finally:
            self._telling = False
