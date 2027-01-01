"""Draws a film of the 3D view picture by picture and saves it as a video.

Takes as long as it needs, so that no picture is missing or late.  It works in
small steps from a timer, which keeps the window alive.
"""

import logging
import math
import os
import re
import time
from dataclasses import dataclass, field, replace

import cv2
from PySide6.QtCore import QObject, QTimer, Signal

from ui.preview import captions as text
from ui.preview.captions import Captions
from ui.preview.motion_timeline import State
from ui.preview.video_recorder import (
    MP4, PRORES, RecorderError, VideoRecorder, find_ffmpeg, is_transparent,
)
from utils import preferences
from utils.language import tr

#: name -> size in pixels
SIZES = {
    "Full HD, 1920 × 1080": (1920, 1080),
    "4K, 3840 × 2160": (3840, 2160),
    "Square, 1080 × 1080": (1080, 1080),
    "Vertical, 1080 × 1920": (1080, 1920),
}
RATES = (24, 25, 30, 60)
TEST_PICTURES = 5

_PATIENCE = 10.0     # seconds for one frame of the source film
_THUMBNAIL = 480     # pixels, the longer side


@dataclass
class VideoSettings:
    """What stays the same for every film."""

    size: tuple = (1920, 1080)
    fps: int = 25
    kind: str = MP4
    background: str | None = None   # a colour; None is the one on screen
    captions: Captions = field(default_factory=Captions)

    @classmethod
    def at_start(cls):
        """As the settings of the app say."""
        width, height = preferences.get("video_size").split("x")
        kind = preferences.get("video_kind")
        return cls((int(width), int(height)), preferences.get("video_rate"),
                   kind if kind != PRORES or find_ffmpeg() else MP4)


class SpinAndScan:
    """The spinning volume with the travelling frame, just as they are set."""

    name = tr("Spin and scan")
    look = {}
    dims = None

    def __init__(self, view, pose, length, spin=True, scan=True):
        self.length = length
        self._pose, self._spin = pose, spin
        self._camera, self._player = view.camera, view.scan.player
        self._scan = scan and view.scan.on
        self._journey = self._player.journey()

    def uses(self, channel):
        return channel == "scan" and self._scan

    def times(self, fps):
        return [i / fps for i in range(max(1, round(self.length * fps)))]

    def evaluate(self, t):
        pose = self._camera.spun(self._pose, t) if self._spin else self._pose
        scan = self._journey.position(t) / max(1, self._journey.n - 1) if self._scan else None
        return State(pose, scan)

    @staticmethod
    def usual_length(view, spin, scan):
        """Until everything is where it began, or 10 s."""
        seconds = []
        if spin:
            seconds.append(view.camera.turn_seconds())
        if scan:
            journey = view.scan.player.journey()
            seconds.append(min(journey.period, 3600) if journey.period < math.inf
                           else journey.seconds)
        seconds = [s for s in seconds if 0.1 <= s < math.inf]
        return round(max(seconds), 1) if seconds else 10.0


def file_name(name, when=None):
    """A name for a video, without anything that a disk refuses."""
    name = re.sub(r"[^\w\- ]+", "", name).strip().replace(" ", "_")[:60] or "video"
    return f"{name}_{time.strftime('%Y%m%d_%H%M%S', when or time.localtime())}"


def thumbnail(picture, side=_THUMBNAIL):
    scale = side / max(picture.shape[:2])
    if scale >= 1:
        return picture
    size = max(1, round(picture.shape[1] * scale)), max(1, round(picture.shape[0] * scale))
    return cv2.resize(picture, size, interpolation=cv2.INTER_AREA)


class VideoJob(QObject):
    """Saves some films, one after the other.

    With *test* it only draws a few pictures of the first one and keeps them, small,
    in :attr:`pictures`.
    """

    progressed = Signal()
    finished = Signal()

    def __init__(self, view, director, films, settings, folder, test=False,
                 clock=time.perf_counter):
        super().__init__(view)
        self._view, self._director, self._clock = view, director, clock
        self._settings, self._folder, self._test = settings, folder, test
        self._films = [(film, film.times(settings.fps)) for film in films]
        if test:
            film, times = self._films[0]
            last = len(times) - 1
            picks = sorted({round(last * i / (TEST_PICTURES - 1)) for i in range(TEST_PICTURES)})
            self._films = [(film, [times[i] for i in picks])]
        self.total = sum(len(times) for _, times in self._films)
        self.done = 0            # pictures of all films
        self.missing = 0         # of them wait in vain for a frame of the film
        self.saved = []          # paths
        self.pictures = []       # of a test
        self.last = None         # a small copy of the last picture
        self.error = ""
        self.cancelled = False
        self.running = False
        self._film = -1          # which one, and its next picture
        self._index = 0
        self._recorder = None
        self._asked = None       # when the present moment was put on screen
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._step)

    # --- progress -----------------------------------------------------------------

    def film_name(self):
        return self._films[max(0, self._film)][0].name

    def film_number(self):
        """``(which film, how many)``."""
        return max(0, self._film) + 1, len(self._films)

    def seconds_left(self):
        """Measured from the pictures so far; None before there are enough."""
        if self.done < 3:
            return None
        spent = self._clock() - self._first
        return spent / (self.done - 1) * (self.total - self.done)

    def seconds_each(self):
        """What one picture took, without the first one."""
        if self.done < 2:
            return None
        return (self._latest - self._first) / (self.done - 1)

    # --- running --------------------------------------------------------------------

    def start(self):
        self.running = True
        self._active = self._director.active
        self._first = self._latest = self._clock()
        self._timer.start(0)

    def cancel(self):
        """Stop; the video that isn't complete is removed."""
        if self.running:
            self.cancelled = True
            self._end()

    def run(self):
        """Do it all at once, without a window."""
        self.start()
        while self.running:
            self._step()

    def _step(self):
        try:
            self._advance()
        except (RecorderError, ValueError) as error:
            self.error = str(error)
            self._end()
        except MemoryError:
            self.error = tr("There isn't enough memory for pictures of this size")
            self._end()
        except Exception as error:  # it would come back with every picture
            logging.getLogger(__name__).exception("Rendering a video failed")
            self.error = tr("The picture can't be drawn: {error}", error=error)
            self._end()

    def _advance(self):
        if self._film < 0 or self._recorder is None and self._index == self._length():
            self._next_film()
            return
        if self._index == self._length():
            self._timer.setInterval(20)
            if self._recorder.is_over():
                recorder, self._recorder = self._recorder, None
                self.saved.append(recorder.finish())
                self._timer.setInterval(0)
            return
        if self._recorder is not None and self._recorder.is_full():
            self._timer.setInterval(5)
            return
        self._timer.setInterval(0)
        film, times = self._films[self._film]
        t = times[self._index]
        if self._asked is None:
            self._director.show(t, draw=False)
            self._asked = self._clock()
        if not self._director.is_ready():
            if self._clock() - self._asked < _PATIENCE:
                self._timer.setInterval(2)
                return
            self.missing += 1
        self._draw(film, t)
        self._asked = None
        self._index += 1
        self.done += 1
        self._latest = self._clock()
        if self.done == 1:
            self._first = self._latest
        if self._index == self._length() and self._recorder is not None:
            self._recorder.end()
        self.progressed.emit()

    def _length(self):
        return len(self._films[self._film][1])

    def _next_film(self):
        if self._film + 1 == len(self._films):
            self._end()
            return
        self._director.end_pictures()
        self._film += 1
        self._index, self._asked = 0, None
        film = self._films[self._film][0]
        self._director.begin(film)
        settings = self._settings
        self._director.start_pictures(settings.background, is_transparent(settings.kind))
        if not self._test:
            ending = {MP4: ".mp4", PRORES: ".mov"}.get(settings.kind, "")
            self._recorder = VideoRecorder(
                os.path.join(self._folder, file_name(film.name) + ending),
                settings.size, settings.fps, settings.kind)

    def _draw(self, film, t):
        picture = self._director.take(self._settings.size)
        captions = self._settings.captions
        picture = text.draw(picture, replace(captions, fade_in=0.0, fade_out=0.0),
                            self._view.scan.film_place())
        self.last = thumbnail(picture)  # before it gets too dark to see anything
        if self._test:
            self.pictures.append(self.last)
        else:
            self._recorder.add(text.fade(picture, captions.brightness(t, film.length)))

    def _end(self):
        if not self.running:
            return
        self.running = False
        self._timer.stop()
        if self._recorder is not None:
            self._recorder.cancel()
            self._recorder = None
        self._director.end_pictures()
        if not self._active:
            self._director.release()
        self.finished.emit()
