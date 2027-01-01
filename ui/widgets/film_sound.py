"""The film's own sound while its pictures play, if somebody turned it on.

The pictures keep the time and the sound follows them: Qt's player reads the sound of the same
file, and is put right when the two are further apart than an ear or eye would notice.  Until it
is turned on, no player exists and the file isn't opened a second time.
"""

import logging
import time

from PySide6.QtCore import QObject, QUrl, Signal

from utils.language import tr
from utils.settings import load_setting, save_setting

logger = logging.getLogger(__name__)

_APART = 0.12   # seconds; the player says where it is in steps of 0.04
_REST = 0.6     # seconds between two corrections, each of which can be heard


def _make_player(parent):
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    player = QMediaPlayer(parent)
    player.setAudioOutput(QAudioOutput(player))
    return player


class FilmSound(QObject):
    """Belongs to one bar of buttons and its film.  *name* is where the choice is kept."""

    silent = Signal(str)  # why nothing is heard

    def __init__(self, bar, name, parent=None):
        super().__init__(parent)
        self._button = bar.buttons["sound"]
        self._name = f"sound_on_{name}"
        self._player = None
        self._path, self._opened, self._fps = None, None, 25.0
        self._now = None          # (frame, rate) while the pictures play forwards
        self._began = None        # where the player was asked to begin, until it moves
        self._corrected = 0.0
        self._button.setChecked(bool(load_setting(self._name, False)))
        self._button.toggled.connect(self._turned)

    def set_film(self, path, fps):
        """Another film, or None."""
        self.pause()
        self._path, self._fps = path, float(fps) if fps else 25.0
        if self._player is not None and self._opened is not None:
            self._opened = None
            self._player.setSource(QUrl())  # let go of the file

    def play(self, frame, rate, forwards):
        """The pictures begin to play at *frame*.  Backwards there is nothing to hear."""
        if not forwards:
            self.pause()
            return
        self._now = frame, rate
        if self._button.isChecked() and self._path is not None:
            self._begin()

    def follow(self, frame):
        """This frame is on screen now."""
        if self._now is None:
            return
        self._now = frame, self._now[1]
        if self._player is None or not self._button.isChecked() or self._opened is None:
            return
        at, wanted = self._player.position(), self._milliseconds(frame)
        if at == self._began:
            return                          # the loudspeaker is still waking up
        self._began = None
        now = time.monotonic()
        if (abs(at - wanted) > 1000 * _APART * max(1.0, self._now[1])
                and now - self._corrected > _REST):
            self._corrected = now
            self._player.setPosition(wanted)

    def pause(self):
        self._now = None
        if self._player is not None:
            self._player.pause()

    def close(self):
        """Let go of the file and the loudspeaker."""
        self.pause()
        if self._player is not None:
            self._player.setSource(QUrl())
            self._player.deleteLater()
            self._player = None
        self._path = self._opened = None

    # -- inside -----------------------------------------------------------------------

    def _milliseconds(self, frame):
        return round(1000 * frame / self._fps)

    def _begin(self):
        if self._player is None:
            self._player = _make_player(self)
            self._player.mediaStatusChanged.connect(self._loaded)
            self._player.errorOccurred.connect(self._failed)
        if self._opened != self._path:
            self._opened = self._path
            self._player.setSource(QUrl.fromLocalFile(str(self._path)))
        frame, rate = self._now
        self._player.setPlaybackRate(rate)
        self._began = self._milliseconds(frame)
        self._corrected = time.monotonic()
        self._player.setPosition(self._began)
        self._player.play()

    def _turned(self, on):
        save_setting(self._name, on)
        if self._now is None:
            return
        if on and self._path is not None:
            self._begin()
        elif self._player is not None:
            self._player.pause()

    def _loaded(self, status):
        from PySide6.QtMultimedia import QMediaPlayer
        if status == QMediaPlayer.LoadedMedia and self._now and not self._player.hasAudio():
            self.silent.emit(tr("This film has no sound"))

    def _failed(self, _, reason):
        logger.info("The sound of %s can't be played: %s", self._path, reason)
        if self._now is not None:
            self.silent.emit(tr("The sound can't be read: {reason}", reason=reason))
