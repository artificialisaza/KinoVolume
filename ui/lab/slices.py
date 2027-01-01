"""Cuts the shown stretch of film open in the background, for the slices and the volume.

One thread reads every layer of the window once.  Each frame goes into a small volume,
which can be cut anywhere at once, and gives its column and row at the crosshair for the
sharp slices.  When the crosshair moves, only the sharp slices are read again.
"""

import logging
import threading
import time
from collections import OrderedDict

import numpy as np
from PySide6.QtCore import QObject, Qt, Signal, Slot

from lab.sections import SharpSlices, SmallVolume, Window
from models.video_source import VideoSource

logger = logging.getLogger(__name__)

_TELL_EVERY = 0.08              # seconds
_KEEP_VOLUMES = 2               # about 100 MB each
_KEEP_SLICES = 8
_JOIN_SECONDS = 3.0


class _Reading:
    """What is being read: a volume, and slices at one place."""

    def __init__(self, volume, slices):
        self.volume, self.slices = volume, slices
        self.order = volume.window.order()
        self.tried = np.zeros(volume.window.layers, bool), np.zeros(volume.window.layers, bool)
        self.tried[0][volume.done] = True
        self.tried[1][slices.done] = True
        self._next = [0, 0]

    def next_layer(self):
        """The volume comes first, because it gives an overview of everything."""
        for which in (0, 1):
            while self._next[which] < len(self.order):
                layer = self.order[self._next[which]]
                if not self.tried[which][layer]:
                    return layer
                self._next[which] += 1
        return None

    def put(self, layer, picture):
        if not self.tried[0][layer]:
            self.volume.put(layer, picture)
        if not self.tried[1][layer]:
            self.slices.put(layer, picture)
        self.tried[0][layer] = self.tried[1][layer] = True

    def share(self):
        """How much is read, 0 to 1."""
        return float(sum(tried.sum() for tried in self.tried)) / (2 * len(self.order))


class SliceService(QObject):
    """Use it from the main thread; :attr:`changed` says that there is more to see."""

    changed = Signal()
    _arrived = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.volume = None          # SmallVolume, filled while one looks at it
        self.slices = None          # SharpSlices
        self.share = 1.0
        self._condition = threading.Condition()
        self._order = None
        self._told = False
        self._closed = False
        self._volumes, self._sharp = OrderedDict(), OrderedDict()
        self._path = None
        self._arrived.connect(self._deliver, Qt.QueuedConnection)
        self._thread = threading.Thread(target=self._run, name="SliceService", daemon=True)
        self._thread.start()

    def show(self, path, size, span, x, y):
        """Read this stretch of a film; with None as *path* there is nothing to see."""
        if path != self._path:
            self._volumes.clear()
            self._sharp.clear()
            self._path = path
        if path is None:
            self.volume = self.slices = None
            self.share = 1.0
            self._give((None, None))
            self.changed.emit()
            return
        window = Window.of(*span)
        volume = self._kept(self._volumes, window, _KEEP_VOLUMES,
                            lambda: SmallVolume(window, size))
        slices = self._kept(self._sharp, (window, x, y), _KEEP_SLICES,
                            lambda: SharpSlices(window, size, x, y))
        if volume is self.volume and slices is self.slices:
            return
        self.volume, self.slices = volume, slices
        reading = _Reading(volume, slices)
        self.share = reading.share()
        self._give((path, reading))
        self.changed.emit()

    @staticmethod
    def _kept(cache, key, most, make):
        if key not in cache:
            cache[key] = make()
        cache.move_to_end(key)
        while len(cache) > most:
            cache.popitem(last=False)
        return cache[key]

    def is_reading(self):
        return self.share < 1.0

    def close(self):
        """End the thread.  Returns whether it ended in time."""
        with self._condition:
            self._closed = True
            self._condition.notify()
        self._thread.join(_JOIN_SECONDS)
        return not self._thread.is_alive()

    def _give(self, order):
        with self._condition:
            self._order = order
            self._condition.notify()

    @Slot()
    def _deliver(self):
        with self._condition:
            self._told = False
            share, reading = self._news
        if reading.volume is self.volume and reading.slices is self.slices:
            self.share = share
            self.changed.emit()

    # -- the thread -------------------------------------------------------------------

    def _tell(self, reading, share):
        with self._condition:
            self._news = share, reading
            told, self._told = self._told, True
        if not told:
            self._arrived.emit()

    def _run(self):
        source, path, reading, told = None, None, None, 0.0
        while True:
            with self._condition:
                while self._order is None and reading is None and not self._closed:
                    self._condition.wait()
                if self._closed:
                    break
                order, self._order = self._order, None
            try:
                if order is not None:
                    new_path, reading = order
                    if new_path != path or source is None:
                        if source is not None:
                            source.close()
                        path = new_path
                        source = VideoSource(path) if path else None
                if reading is None:
                    continue
                layer = reading.next_layer()
                if layer is not None:
                    reading.put(layer, source.get_frame(reading.volume.window.frame(layer)))
                now = time.monotonic()
                if layer is None or now - told > _TELL_EVERY:
                    told = now
                    self._tell(reading, 1.0 if layer is None else min(reading.share(), 0.999))
                if layer is None:
                    reading = None
                else:
                    time.sleep(0.0005)      # let the interface have Python's lock
            except Exception:
                logger.exception("The slices can't be read")
                if reading is not None:
                    self._tell(reading, 1.0)
                source = reading = None
        if source is not None:
            source.close()
