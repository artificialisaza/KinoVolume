"""Listens to one film at a time in a thread; what was heard once is kept on this computer."""

import logging
import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from lab import LabError
from lab.films import fingerprint
from lab.sound import SoundCache
from models.video_source import VideoSource
from processing.sound_reader import listen
from utils.language import tr

logger = logging.getLogger(__name__)

_LONGEST_WAIT = 3.0      # seconds for the thread to end


class _Stopped(Exception):
    pass


@dataclass(frozen=True)
class _Film:
    """As much of a film as the reader and its cache need."""

    fingerprint: str
    frame_count: int
    fps: float


class SoundLoader(QObject):
    """Reads the sound of the film that was asked for last."""

    heard = Signal(object)          # a lab.sound.Sound
    failed = Signal(str)            # why there is none
    progressed = Signal(int)        # percent
    _arrived = Signal(int, object)
    _advanced = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._number = 0            # of the newest request; older ones stop
        self._thread = None
        self._arrived.connect(self._on_arrived)
        self._advanced.connect(self._on_advanced)

    def load(self, path):
        """Listen to the film at *path*; None only ends what is running."""
        self._number += 1
        self._thread = None
        if path is not None:
            self._thread = threading.Thread(target=self._work, args=(self._number, path),
                                            name="sound", daemon=True)
            self._thread.start()

    def is_busy(self):
        return self._thread is not None

    def close(self):
        """End the work.  Returns whether it ended in time."""
        thread = self._thread
        self.load(None)
        if thread is not None:
            thread.join(_LONGEST_WAIT)
        return thread is None or not thread.is_alive()

    # --- in the thread ----------------------------------------------------------------

    def _work(self, number, path):
        def progress(done, total):
            if number != self._number:
                raise _Stopped
            self._advanced.emit(number, 100 * done // max(1, total))

        try:
            with VideoSource(path) as video:
                film = _Film(fingerprint(path), video.frame_count, float(video.fps))
            found = listen(path, film, SoundCache(), progress)
        except _Stopped:
            return
        except LabError as error:
            found = str(error)
        except Exception as error:  # noqa: BLE001 - the volume is there without its sound
            logger.exception("The sound of %s can't be read", path)
            found = tr("The sound can't be read: {reason}", reason=error)
        try:
            self._arrived.emit(number, found)
        except RuntimeError:
            pass                    # the window was closed meanwhile

    # --- in the window ----------------------------------------------------------------

    def _on_advanced(self, number, percent):
        if number == self._number:
            self.progressed.emit(percent)

    def _on_arrived(self, number, found):
        if number != self._number:
            return
        self._thread = None
        if isinstance(found, str):
            self.failed.emit(found)
        else:
            self.heard.emit(found)
