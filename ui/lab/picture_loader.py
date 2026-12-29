"""Makes the pictures of the page “Pictures” beside the window, for the cells on screen."""

import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal, Slot

from lab import pictures
from models.video_source import VideoSource

logger = logging.getLogger(__name__)

_KEEP_BYTES = 300_000_000
_TELL_EVERY = 0.15
_JOIN_SECONDS = 3.0


@dataclass(frozen=True)
class Wanted:
    """All that a picture depends on, so that it can be found again."""

    path: str
    kind: str
    start: int
    end: int
    fps: float
    cuts: tuple = ()        # those inside the section
    width: int = 320

    def making(self, most=pictures.QUICK):
        return pictures.Making(self.kind, self.start, self.end, self.fps, self.cuts, most,
                               self.width)


class PictureLoader(QObject):
    """Use it from the main thread; :attr:`changed` says that there is more to see."""

    changed = Signal()
    _arrived = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._made = OrderedDict()      # Wanted -> Made, or None if it can't be made
        self._condition = threading.Condition()
        self._queue = []
        self._told = self._closed = False
        self._arrived.connect(self._deliver, Qt.QueuedConnection)
        self._thread = threading.Thread(target=self._run, name="PictureLoader", daemon=True)
        self._thread.start()

    def want(self, places):
        """Make these, the first ones first, and nothing else any more."""
        with self._condition:
            for place in places:
                if place in self._made:
                    self._made.move_to_end(place)
            self._queue = [place for place in dict.fromkeys(places) if place not in self._made]
            self._condition.notify()

    def made(self, place):
        """``(whether it was tried, the picture or None)``."""
        with self._condition:
            return place in self._made, self._made.get(place)

    def is_working(self):
        with self._condition:
            return bool(self._queue)

    def close(self):
        """End the thread.  Returns whether it ended in time."""
        with self._condition:
            self._closed = True
            self._condition.notify()
        self._thread.join(_JOIN_SECONDS)
        return not self._thread.is_alive()

    @Slot()
    def _deliver(self):
        with self._condition:
            self._told = False
        self.changed.emit()

    def _tell(self):
        with self._condition:
            told, self._told = self._told, True
        if not told:
            self._arrived.emit()

    # -- in the thread --------------------------------------------------------------------

    def _next(self):
        """The picture to make next; None at the end."""
        with self._condition:
            while not self._queue and not self._closed:
                self._condition.wait()
            return None if self._closed else self._queue[0]

    def _is_wanted(self, place):
        with self._condition:
            return not self._closed and place in self._queue

    def _run(self):
        source, path, told = None, None, 0.0
        while (place := self._next()) is not None:
            result = None
            try:
                if place.path != path or source is None:
                    if source is not None:
                        source.close()
                    source, path = None, place.path
                    source = VideoSource(path)
                making = place.making()
                for frame in making.frames:
                    if not self._is_wanted(place):      # scrolled away meanwhile
                        break
                    making.take(frame, source.get_frame(frame))
                    time.sleep(0.0005)      # let the interface have Python's lock
                else:
                    result = making.result()
                if result is None and not self._is_wanted(place):
                    continue
            except Exception:
                logger.exception("A picture of a section can't be made")
            self._keep(place, result)
            now = time.monotonic()
            if now - told > _TELL_EVERY or not self.is_working():
                told = now
                self._tell()
        if source is not None:
            source.close()

    def _keep(self, place, result):
        with self._condition:
            self._made[place] = result
            if place in self._queue:
                self._queue.remove(place)
            size = sum(map(_bytes, self._made.values()))
            while size > _KEEP_BYTES and len(self._made) > 1:
                size -= _bytes(self._made.popitem(last=False)[1])


def _bytes(made):
    return 0 if made is None else made.picture.nbytes + (
        0 if made.heat is None else made.heat.nbytes)
