"""Reads small copies of pictures in one background thread."""

import logging
import queue
import threading

from PySide6.QtCore import QObject, Qt, Signal

from export.small_pictures import small_picture

logger = logging.getLogger(__name__)

_JOIN_SECONDS = 3.0


class SmallReader(QObject):
    """:meth:`read` puts a picture in line; :attr:`arrived` brings it, or None if it failed."""

    arrived = Signal(object, object)    # key, picture
    _read = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tasks = queue.SimpleQueue()
        self._closed = False
        self._read.connect(self._deliver, Qt.QueuedConnection)
        self._thread = None

    def read(self, key, path, width, height, keep_shape=True, keep_clear=False):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="SmallReader", daemon=True)
            self._thread.start()
        self._tasks.put((key, path, width, height, keep_shape, keep_clear))

    def close(self):
        """End the thread; what is still in line isn't read."""
        self._closed = True
        if self._thread is not None:
            self._tasks.put(None)
            self._thread.join(_JOIN_SECONDS)

    def _deliver(self, key, picture):
        if not self._closed:
            self.arrived.emit(key, picture)

    def _run(self):
        while (task := self._tasks.get()) is not None and not self._closed:
            key, *what = task
            try:
                picture = small_picture(*what)
            except Exception:  # noqa: BLE001 - a missing or damaged file, or no memory
                logger.exception("No small copy of a picture")
                picture = None
            self._read.emit(key, picture)
