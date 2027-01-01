"""Brings the frames chosen in the strip into the orthogonal 3D view.

The strip keeps the list, the cache decodes, the preview draws; this is the only
place that knows all three.  Nothing is written to disk here.
"""

import logging
import os

import numpy as np
from PIL import Image
from PySide6.QtCore import QObject, QTimer, Signal

from models.frame_cache import FrameCache
from models.frame_service import FrameService
from models.time_map import TimeMap
from ui.locate_video import ask_for_video
from ui.preview.known_cuts import CutLoader
from utils.find_video import find_video
from utils.language import tr

logger = logging.getLogger(__name__)


class OrthogonalFrames(QObject):
    """One result at a time; it has its own decoder, apart from the timeline's."""

    #: The user showed where the film is.
    video_located = Signal(str)

    def __init__(self, preview, strip, parent=None):
        super().__init__(parent)
        self._preview, self._strip = preview, strip
        self._service = FrameService(self)
        self._cache = FrameCache(self._service, parent=self)
        self._result = None
        self._saved = {}    # frame -> picture file, used without the film
        self._path = None
        self._trail = None  # the last picture that arrived during a drag
        self._files = []    # picture files still to be read
        self._file_timer = QTimer(self)
        self._file_timer.setInterval(0)
        self._file_timer.timeout.connect(self._read_file)

        self._cut_loader = CutLoader(self)
        self._cut_loader.loaded.connect(strip.set_cuts)

        strip.changed.connect(self._show)
        strip.locate_clicked.connect(self.locate)
        preview.frames_needed.connect(self._supply)
        self._cache.ready.connect(self._on_ready)
        self._cache.failed.connect(self._on_failed)
        self._service.frame_ready.connect(self._cache.add)
        self._service.failed.connect(self._on_failed)

    def open(self, result):
        """Show the frames of *result*, which the preview has just drawn."""
        if result is self._result:
            return
        self._result = result
        self._trail = None
        self._files = []
        self._saved = {int(frame): path for frame, path in
                       (result.get("display_frames") or {}).items() if os.path.exists(path)}
        info = result.get("source_video") or {}
        self._strip.start(TimeMap.from_result(result), info.get("fps"))
        path, note = find_video(info, result.get("output_dir") or "")
        self._use_video(path)
        if path is None:
            self._strip.set_available(
                sorted(self._saved), tr("{note}. Only frames saved with the result can be shown.",
                                        note=note))
        else:
            self._strip.set_available(None, note)
        self._strip.track.set_frames(result.get("shown_frames", self._saved))

    def video_path(self):
        """The film of the open result, or None if it wasn't found."""
        return self._path

    def saved(self, files):
        """More frames of the open result are on disk now."""
        self._saved.update(files)

    def leave(self):
        """The result goes: read nothing of it any more."""
        self._file_timer.stop()
        self._files, self._saved, self._result = [], {}, None
        self._use_video(None)

    def close(self):
        """End the decoder.  Returns whether it ended in time."""
        self._file_timer.stop()
        self._cut_loader.load(None)
        return self._service.close()

    def _use_video(self, path):
        self._path = path
        self._cache.set_video(path)
        self._cut_loader.load(path)

    # --- showing ---

    def _show(self):
        track = self._strip.track
        shown = track.frames()
        moving = track.moving()
        if moving is None:
            self._trail = None
        else:
            shown.append(moving)
            if self._trail is not None and self._cache.get(moving) is None:
                shown.append(self._trail)  # something to see until it arrives
        if self._result is not None:
            self._result["shown_frames"] = sorted(set(shown))
        self._preview.set_display_frames(shown)

    def _supply(self, frames):
        """The preview shows *frames* without a picture."""
        missing = []
        for frame in frames:
            picture = self._cache.get(frame)
            if picture is None:
                missing.append(frame)
            else:
                self._preview.show_frame(frame, picture)
        if self._path is None:
            self._files = missing
            if missing:
                self._file_timer.start()
            return
        moving = self._strip.track.moving()
        if moving in missing:
            missing.remove(moving)
            self._service.request(moving)  # only the newest place matters
        self._cache.request(missing)

    def _on_ready(self, frame):
        moving = self._strip.track.moving()
        if moving is not None and (frame == moving or
                                   frame not in self._preview.display_frames()):
            self._trail = frame
            self._show()
        self._preview.show_frame(frame, self._cache.get(frame))

    def _on_failed(self, frame):
        logger.warning("Frame %d can't be shown", frame)
        self._preview.show_frame(frame, None)

    def _read_file(self):
        """Read one saved picture; the interface stays usable in between."""
        if not self._files:
            self._file_timer.stop()
            return
        frame = self._files.pop(0)
        try:
            with Image.open(self._saved[frame]) as image:
                self._cache.add(frame, np.array(image.convert("RGB")))
        except (KeyError, OSError):
            self._on_failed(frame)

    # --- finding the film ---

    def locate(self):
        """Ask the user where the film is."""
        info = self._result.get("source_video") or {}
        path, note = ask_for_video(self._strip, info, self._result.get("output_dir") or "")
        if path is not None:
            self.use_located(path, note)

    def use_located(self, path, note=""):
        """Read the frames from this file, which the user pointed out."""
        self._use_video(path)
        self._strip.set_available(None, note)
        self._show()
        self.video_located.emit(path)
