"""The sound of the film beside the volume in the 3D view.  An extra: off until asked for.

Joins the film's sound, the surface that shows it and its marks.  Everything lies along the
volume's own line of time, so that a moment's sound is beside its frame.
"""

from dataclasses import replace

import numpy as np
from PySide6.QtCore import QObject, Signal

from export import time_shape
from models.result import result_kind
from models.time_map import TimeMap
from ui.preview import sound_picture
from ui.preview.sound_loader import SoundLoader
from ui.preview.sound_picture import Moments
from ui.preview.sound_wall import SoundLook, SoundWall, edges
from utils.find_video import find_video
from utils.language import tr


def clock_of(result):
    """Which frame of the film each layer of *result* holds, a :class:`TimeMap`, or None."""
    kind, layers = result_kind(result), (result or {}).get("frames_processed")
    if not layers:
        return None
    if kind == "cuboid_fill":
        if result.get("source_start") is None:
            return None
        return TimeMap(int(result["source_start"]), int(result.get("source_step", 1)), int(layers))
    if kind in ("cuboid_void", "cylinder", "orthogonal"):
        return TimeMap.from_result(result)
    sampling = result.get("sampling")
    if kind in ("slittear", "slitscan_planar") and sampling:
        return TimeMap(int(sampling["start"]), int(sampling["skip"]), int(layers),
                       bool(sampling.get("reversed")))
    return None


class VolumeSound(QObject):
    """The sound of the volume on screen."""

    changed = Signal()                  # draw the scene
    note_changed = Signal(str, bool)    # what is missing or happening; offer to find the film

    def __init__(self, view, plotter):
        super().__init__(view)
        self._view = view
        self.on = False
        self.look = SoundLook()
        self.wall = SoundWall(plotter)
        self._loader = None             # made when first needed: it has a thread
        self._result = self._clock = None
        self._path = None               # of the film, once it was found
        self._asked = False             # whether the film was looked for
        self._sound = None
        self.note, self.offers_film = "", False

    # --- which volume -------------------------------------------------------------------

    def set_result(self, result):
        """What is about to be drawn; None for something that isn't a result."""
        if result is self._result:
            return
        self._result, self._clock = result, clock_of(result)
        self._path, self._asked, self._sound = None, False, None
        if self._loader is not None:
            self._loader.load(None)
        self._say("")

    def is_available(self):
        """Whether anybody knows which moments of the film the volume shows."""
        return self._clock is not None

    def is_ready(self):
        """Nothing that belongs in the scene is still being read."""
        return not self.on or self._loader is None or not self._loader.is_busy()

    def close(self):
        return self._loader is None or self._loader.close()

    # --- on and off ---------------------------------------------------------------------

    def start(self):
        if self.on or not self.is_available():
            return
        self.on = True
        if not self._asked:
            self.use_film(*find_video(self._result.get("source_video") or {},
                                      self._result.get("output_dir") or ""))

    def stop(self):
        self.on = False
        self.wall.clear()

    def use_film(self, path, note=""):
        """Listen to this file; *note* says why there is none."""
        self._path, self._asked, self._sound = path, True, None
        if path is None:
            self._say(tr("{note}. Its sound is in the film.", note=note), True)
        elif self.on:
            self._listen()

    def _listen(self):
        if self._loader is None:
            self._loader = SoundLoader(self)
            self._loader.heard.connect(self._on_heard)
            self._loader.failed.connect(self._on_failed)
            self._loader.progressed.connect(
                lambda percent: self._say(tr("Listening, {percent} %", percent=percent)))
        self._say(tr("Listening, {percent} %", percent=0))
        self._loader.load(self._path)

    def _on_heard(self, sound):
        self._sound = sound
        self._say(tr("The film is silent from beginning to end") if sound.is_silent() else "")
        self.changed.emit()

    def _on_failed(self, why):
        self._say(why)

    def _say(self, note, offers_film=False):
        self.note, self.offers_film = note, offers_film
        self.note_changed.emit(note, offers_film)

    # --- what the 3D view asks --------------------------------------------------------------

    def is_heard(self):
        """Whether there is something to show."""
        return self.on and self._sound is not None and not self._sound.is_silent()

    def set_look(self, **changes):
        self.look = replace(self.look, **changes)

    def draw(self):
        """Put the surface where the volume is now.  Doesn't draw the scene."""
        dims = self._view.dims()
        if not self.is_heard() or dims is None:
            self.wall.clear()
            return
        layout = self._view.fill_view()[1] if self._view.is_fill() else None
        if layout is None:
            places, frames = [0.0, dims[2]], self._ends()
            size = dims[:2]

            def placed(z):
                return time_shape.straight(*size, z)
        else:
            places, size, placed = layout.z, (layout.width, layout.height), layout.placed
            frames = [frame + 0.5 for frame in self._view.scan.plane_frames()]
            if len(places) < 2:
                places, frames = [0.0, layout.depth], self._ends()
        self.wall.show(self._sound, Moments(places, frames), self.look, size, placed,
                       layout is None or layout.shape.is_straight, self._on_light())

    def _ends(self):
        """The film at both ends of a volume without planes."""
        clock = self._clock
        ends = [clock.start, clock.start + clock.layers * clock.skip]
        turned = clock.reverse != (self._view.is_inverted() and not self._view.is_fill())
        return ends[::-1] if turned else ends

    def _on_light(self):
        background = self._view.background()
        if not background or background[0] != "#":
            return False
        red, green, blue = (int(background[i:i + 2], 16) for i in (1, 3, 5))
        return 0.299 * red + 0.587 * green + 0.114 * blue > 128

    def line(self, width, height):
        """The surface at one moment: two points in a picture, or None."""
        return edges(self.look.place, width, height, self.look.size) if self.is_heard() else None

    def fades(self):
        """Whether quiet moments of a filled volume are less solid."""
        return self.is_heard() and self.look.fade > 0 and self._view.is_fill()

    def strengths(self):
        """What the opacity of each plane is multiplied with."""
        frames = self._view.scan.plane_frames()
        return 1 - self.look.fade * (1 - sound_picture.levels(self._sound, np.array(frames)))
