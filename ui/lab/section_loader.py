"""Reads small volumes of many sections, from any film, for the ones that are on screen."""

import logging
import threading
import time
from collections import OrderedDict

from PySide6.QtCore import QObject, Qt, Signal, Slot

from lab.sections import SmallVolume, Window
from models.video_source import VideoSource

logger = logging.getLogger(__name__)

LAYERS = 150                    # a section is a few hundred pixels long at most
WIDTH = 160
FINE = 320, 360                 # layers and width of the one that fills the page
_KEEP = 24                      # about 6 MB each
_KEEP_FINE = 3                  # about 60 MB each
_TELL_EVERY = 0.1
_JOIN_SECONDS = 3.0


class _Entry:
    def __init__(self, path, size, span, layers=LAYERS, width=WIDTH):
        self.path = path
        self.volume = SmallVolume(Window.of(*span, layers), size, width)
        self.left = self.volume.window.order()  # the thread takes them away


class SectionLoader(QObject):
    """Use it from the main thread; :attr:`changed` says that there is more to see."""

    changed = Signal()
    _arrived = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries = OrderedDict()
        self._condition = threading.Condition()
        self._wanted = []
        self._told = self._closed = False
        self._arrived.connect(self._deliver, Qt.QueuedConnection)
        self._thread = threading.Thread(target=self._run, name="SectionLoader", daemon=True)
        self._thread.start()

    def want(self, places):
        """Load these ``(path, size, span)``, the first ones first.  Others can wait.

        ``(path, size, span, *FINE)`` is the same with more to see from near.
        """
        entries = []
        for place in places:
            if place not in self._entries:
                self._entries[place] = _Entry(*place)
            self._entries.move_to_end(place)
            entries.append(self._entries[place])
        while len(self._entries) > max(_KEEP, len(entries)):
            self._entries.popitem(last=False)
        fine = [place for place in self._entries if len(place) > 3]
        for place in fine[:-_KEEP_FINE]:
            del self._entries[place]
        with self._condition:
            self._wanted = entries
            self._condition.notify()

    def volume(self, place):
        """The volume as far as it was read, or None if nobody wanted it."""
        entry = self._entries.get(place)
        return entry.volume if entry is not None else None

    def is_reading(self):
        with self._condition:
            return any(entry.left for entry in self._wanted)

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

    def _run(self):
        source, path, told = None, None, 0.0
        while True:
            with self._condition:
                entry = next((entry for entry in self._wanted if entry.left), None)
                while entry is None and not self._closed:
                    self._condition.wait()
                    entry = next((entry for entry in self._wanted if entry.left), None)
                if self._closed:
                    break
            try:
                if entry.path != path or source is None:
                    if source is not None:
                        source.close()
                    source, path = None, entry.path
                    source = VideoSource(path)
                layer = entry.left[0]
                entry.volume.put(layer, source.get_frame(entry.volume.window.frame(layer)))
                entry.left.pop(0)
            except Exception:
                logger.exception("A section can't be read")
                entry.left.clear()
            now = time.monotonic()
            if not entry.left or now - told > _TELL_EVERY:
                told = now
                self._tell()
            time.sleep(0.0005)          # let the interface have Python's lock
        if source is not None:
            source.close()
