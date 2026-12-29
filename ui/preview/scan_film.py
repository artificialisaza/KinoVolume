"""Film frames for a scan through a volume that has none inside.

An orthogonal result, a Void cuboid and a cylinder only hold pictures of their
surfaces.  The frame that travels through them is read from the film.
"""

from collections import OrderedDict
from dataclasses import dataclass, field

import cv2
import numpy as np
from PySide6.QtCore import QObject, Signal

from models.frame_service import FrameService
from models.result import result_kind
from models.time_map import TimeMap

_MAX_SIDE = 1024      # of a picture; it moves, and hundreds must fit in memory
_MAX_STEPS = 240      # different frames in one crossing
_MAX_BYTES = 384 * 1024 * 1024
_EXACT = 8            # frames off the usual steps that are kept


@dataclass(frozen=True)
class FilmPart:
    """The part of the film that a result was made from."""

    time_map: TimeMap
    crop: tuple | None = None    # x, y, width, height; None for the whole picture
    round: bool = False          # only the circle inside the crop
    info: dict = field(default_factory=dict)  # describes the film
    folder: str = ""

    @classmethod
    def of(cls, result):
        """What *result* needs, or None if a scan has no use for the film."""
        kind = result_kind(result)
        if "frames_processed" not in result:
            return None  # an old folder; nobody knows which frames it shows
        crop = None
        if kind in ("cuboid_void", "cylinder"):
            if "crop" not in result:
                return None
            crop = tuple(result["crop"][key] for key in ("x", "y", "width", "height"))
        elif kind != "orthogonal":
            return None
        return cls(TimeMap.from_result(result), crop, kind == "cylinder",
                   result.get("source_video") or {}, result.get("output_dir") or "")

    def cut(self, picture, largest=_MAX_SIDE):
        """The part of a film frame that belongs in the volume, made smaller.

        *largest* is its longest side in pixels.
        """
        if self.crop is not None:
            x, y, width, height = self.crop
            rows, columns = picture.shape[:2]
            if x >= 0 and y >= 0 and x + width <= columns and y + height <= rows:
                picture = picture[y:y + height, x:x + width]
            else:  # a cylinder may reach over the border; its caps repeat the edge
                picture = picture[np.clip(np.arange(y, y + height), 0, rows - 1)][
                    :, np.clip(np.arange(x, x + width), 0, columns - 1)]
        height, width = picture.shape[:2]
        scale = largest / max(width, height)
        if scale < 1:
            picture = cv2.resize(picture, (max(1, round(width * scale)),
                                           max(1, round(height * scale))),
                                 interpolation=cv2.INTER_AREA)
        if self.round:
            height, width = picture.shape[:2]
            y, x = np.ogrid[:height, :width]
            inside = ((2 * x + 1) / width - 1) ** 2 + ((2 * y + 1) / height - 1) ** 2 <= 1
            picture = np.dstack([picture[..., :3], np.uint8(inside) * 255])
        return np.ascontiguousarray(picture)


class ScanFilm(QObject):
    """Has the frames ready: evenly spread ones to play, any other on request."""

    arrived = Signal(int)  # this frame can be shown now
    failed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._service = FrameService(self)
        self._service.wanted_ready.connect(self._on_step)
        self._service.frame_ready.connect(self._on_exact)
        self._service.failed.connect(self.failed)
        self._part = None
        self._steps, self._exact = {}, OrderedDict()
        self._frames = []

    def open(self, part, path):
        """Start reading; ``None`` for *path* only forgets the last film."""
        self._part = part
        self._steps, self._exact = {}, OrderedDict()
        self._frames = part.time_map.spread(_MAX_STEPS) if path else []
        self._service.set_video(path)
        self._service.want(self._frames)

    def close(self):
        return self._service.close()

    def progress(self):
        """``(ready, wanted)`` pictures for playing."""
        return len(self._steps), len(self._frames)

    def get(self, frame):
        """The picture of exactly this frame, or None."""
        picture = self._steps.get(frame)
        return picture if picture is not None else self._exact.get(frame)

    def nearest(self, frame):
        """The frame nearest to this one that is ready, or None."""
        return min(self._steps, key=lambda f: abs(f - frame), default=None)

    def request(self, frame):
        """Read exactly this frame now; only the newest request counts."""
        self._service.request(frame)

    def _on_step(self, frame, picture):
        if picture is None:
            self._frames = [f for f in self._frames if f != frame]
            self.failed.emit(frame)
            return
        picture = self._part.cut(picture)
        if not self._steps:  # large pictures: fewer steps, still evenly spread
            most = max(2, _MAX_BYTES // picture.nbytes)
            if most < len(self._frames):
                self._frames = self._part.time_map.spread(most)
                self._service.want([f for f in self._frames if f != frame])
        self._steps[frame] = picture
        self.arrived.emit(frame)

    def _on_exact(self, frame, picture):
        self._exact[frame] = self._part.cut(picture)
        while len(self._exact) > _EXACT:
            self._exact.popitem(last=False)
        self.arrived.emit(frame)
