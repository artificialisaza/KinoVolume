"""Python's garbage is collected by the interface only.

Python looks for garbage in whatever thread happens to be at work.  If that is a thread that
draws a chart or reads a film, and the garbage is a closed window, Qt's objects are taken apart
beside the thread they belong to, and the program crashes.  So the automatic search is off, and
a timer of the interface does it instead, as often as Python would.
"""

import gc

from PySide6.QtCore import QObject, QTimer

_EVERY_MS = 1000


class GarbageCollector(QObject):
    """Made in the thread of the interface, once."""

    def __init__(self, parent=None):
        super().__init__(parent)
        gc.disable()
        self._timer = QTimer(self, interval=_EVERY_MS)
        self._timer.timeout.connect(self.check)
        self._timer.start()

    def check(self):
        """Collect the oldest generation that is due, and with it the younger ones."""
        for generation in (2, 1, 0):
            if gc.get_count()[generation] > gc.get_threshold()[generation]:
                gc.collect(generation)
                return
