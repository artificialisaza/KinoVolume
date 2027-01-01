"""The cuts of a film that was analysed before, for the timelines.

Nothing is analysed here: a film without an analysis has no known cuts.
"""

import logging
import os
import threading
from bisect import bisect_right
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from lab import LabError
from lab.features import FeatureCache, local_folder
from lab.films import fingerprint
from lab.shots import find_cuts
from models.video_source import VideoSource

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class KnownCuts:
    """First frames of shots, and the stretches ``(start, end)`` that were looked at."""

    frames: tuple = ()
    stretches: tuple = ()
    frame_count: int = 0

    def nearest(self, start, direction):
        """The next cut after *start*, or the last one up to and including it.

        Returns ``(cut, None)``, ``(None, place)`` if only the film can tell from
        *place* on, or ``(None, None)`` if there is none.
        """
        stretch = next(((a, b) for a, b in self.stretches if a <= start < b), None)
        if stretch is None:
            return None, start
        first, end = stretch
        place = bisect_right(self.frames, start)
        if direction > 0:
            if place < len(self.frames) and self.frames[place] < end:
                return self.frames[place], None
            return None, None if end >= self.frame_count else end - 1
        if place and self.frames[place - 1] > first:
            return self.frames[place - 1], None
        return None, None if first <= 0 else first


def cached_cuts(path):
    """The :class:`KnownCuts` of the film at *path*, or None if it wasn't analysed."""
    folder = local_folder()
    try:
        files = os.listdir(folder)
        mark = fingerprint(path)
    except OSError:
        return None
    if not any(name.startswith(mark[:16]) and name.endswith(".npz") for name in files):
        return None
    with VideoSource(path) as video:
        film = _Film(mark, video.frame_count)
    features = FeatureCache().best(film)
    if not features.done.any():
        return None
    return KnownCuts(tuple(cut.frame for cut in find_cuts(features)),
                     tuple(features.known()), film.frame_count)


@dataclass(frozen=True)
class _Film:
    """As much of a film as the cache needs."""

    fingerprint: str
    frame_count: int


class CutLoader(QObject):
    """Reads the known cuts of one film at a time, without holding up the interface."""

    #: :class:`KnownCuts`, or None.  Only for the film that was asked for last.
    loaded = Signal(object)
    _arrived = Signal(int, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._number = 0
        self._arrived.connect(self._on_arrived)

    def load(self, path):
        """Look for the cuts of the film at *path*; None forgets the last request."""
        self._number += 1
        if path is not None:
            threading.Thread(target=self._read, args=(self._number, path),
                             name="known-cuts", daemon=True).start()

    def _read(self, number, path):
        try:
            cuts = cached_cuts(path)
        except (OSError, ValueError, LabError):
            logger.exception("The known cuts of %s can't be read", path)
            cuts = None
        try:
            self._arrived.emit(number, cuts)
        except RuntimeError:
            pass        # the window was closed meanwhile

    def _on_arrived(self, number, cuts):
        if number == self._number:
            self.loaded.emit(cuts)
