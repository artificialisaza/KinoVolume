"""Recently used video frames, kept in memory within a limit."""

from collections import OrderedDict

from PySide6.QtCore import QObject, Signal

_MAX_BYTES = 512 * 1024 * 1024


class FrameCache(QObject):
    """Full-size frames of one film.

    Ask :meth:`get` first; it answers at once or not at all.  :meth:`request`
    names the frames that are needed now.  Each arrives through :attr:`ready`
    and should be fetched there, because a later one may push it out.
    """

    ready = Signal(int)   # this frame can be fetched now
    failed = Signal(int)  # this frame can't be decoded

    def __init__(self, service, max_bytes=_MAX_BYTES, parent=None):
        super().__init__(parent)
        self._service = service
        self._max_bytes = max_bytes
        self._frames = OrderedDict()  # least recently used first
        self._bytes = 0
        service.wanted_ready.connect(self.add)

    def set_video(self, path):
        """Work on another film; ``None`` for none."""
        self._frames.clear()
        self._bytes = 0
        self._service.set_video(path)

    def get(self, index):
        """The RGB picture of a frame, or None if it isn't in memory."""
        frame = self._frames.get(index)
        if frame is not None:
            self._frames.move_to_end(index)
        return frame

    def request(self, indices):
        """Decode these frames, nearest first.  Replaces the previous request."""
        self._service.want([i for i in indices if i not in self._frames])

    def bytes_used(self):
        return self._bytes

    def add(self, index, picture):
        """Keep a decoded frame and announce it; None means it can't be decoded."""
        if picture is None:
            self.failed.emit(index)
            return
        old = self._frames.pop(index, None)
        self._bytes += picture.nbytes - (old.nbytes if old is not None else 0)
        self._frames[index] = picture
        while self._bytes > self._max_bytes and len(self._frames) > 1:
            self._bytes -= self._frames.popitem(last=False)[1].nbytes
        self.ready.emit(index)
