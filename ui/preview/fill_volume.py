"""The stacked frame planes of a Fill volume in the 3D view.

Every loaded frame has one actor that is only moved, shown or hidden, so the
sliders never rebuild the scene.  Pictures are read in the background, a few
at a time, and stay within a memory budget.

Nothing else may change these actors; use the methods here.
"""

import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyvista as pv
from PIL import Image
from PySide6.QtCore import QObject, QTimer, Signal

from ui.preview.scan_model import HIDDEN

logger = logging.getLogger(__name__)

_BYTES_PER_PIXEL = 4      # on the graphics card, with or without transparency
_WORKERS = 3
_FIRST_PLANES = 24        # spread over the whole volume before the gaps fill
_SETTLE_MS = 300          # no slider movement for this long: sharpen pictures
_WORTH_RELOADING = 1.25   # difference in pixels that is worth reading again


def fit_size(width, height, limit):
    """Reduce each side to *limit* on its own; 0 means no limit."""
    if not limit:
        return int(width), int(height)
    return min(int(width), int(limit)), min(int(height), int(limit))


def budget_limit(width, height, planes, budget):
    """Largest picture side with which *planes* pictures fit in *budget* bytes."""
    pixels = budget / (_BYTES_PER_PIXEL * max(1, planes))
    if width * height <= pixels:
        return 0
    short = min(width, height)
    return max(1, int(pixels / short if pixels >= short * short else math.sqrt(pixels)))


def loading_order(indices, first=_FIRST_PLANES):
    """An even spread of *first* items, then the gaps from front to back."""
    if len(indices) <= first:
        return list(indices)
    last = len(indices) - 1
    spread = [indices[round(i * last / (first - 1))] for i in range(first)]
    early = set(spread)
    return spread + [index for index in indices if index not in early]


def read_picture(path, limit):
    """Read a frame, no larger than *limit* a side.  Runs in a worker thread."""
    with Image.open(path) as image:
        size = fit_size(*image.size, limit)
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA" if "transparency" in image.info else "RGB")
        if size != image.size:
            image = image.resize(size, Image.LANCZOS)
        return np.array(image)


class _Plane:
    """One frame: its actor and the picture it carries."""

    def __init__(self, actor):
        self.actor = actor
        self.shape = (1, 1)     # width, height of the picture
        self.asked = 0          # pixels it was read for; the file may have fewer
        self.last_shown = 0

    @property
    def pixels(self):
        return self.shape[0] * self.shape[1]

    @property
    def bytes(self):
        return self.pixels * _BYTES_PER_PIXEL

    def show(self, picture, asked):
        self.asked = asked
        if picture is None:
            picture = np.zeros((1, 1, 4), np.uint8)  # an empty plane
        self.actor.texture = pv.numpy_to_texture(picture)
        self.shape = (picture.shape[1], picture.shape[0])


class FillVolume(QObject):
    """Planes for one folder of frames."""

    #: Planes were added, sharpened or given up; the view should be drawn.
    changed = Signal()
    #: A new actor, for settings that belong to the whole scene.
    plane_added = Signal(object)

    _decoded = Signal(int, int, object)  # generation, frame, picture or None

    def __init__(self, plotter, budget, read=read_picture, parent=None):
        super().__init__(parent)
        self._plotter = plotter
        self._budget = budget
        self._read = read
        self._pool = ThreadPoolExecutor(_WORKERS, thread_name_prefix="fill")
        self._decoded.connect(self._on_decoded)
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(_SETTLE_MS)
        self._settle.timeout.connect(self._sharpen)
        self._generation = 0
        self._quality = 0
        self._hardware = 0
        self._reset()

    def _reset(self):
        self._paths = []
        self._signature = None
        self._size = (0, 0)
        self._mesh = None
        self._planes = {}
        self._opacities = {}
        self._z = {}
        self._moved = {}         # frame -> (x, z) while a scan rearranges them
        self._queue = []
        self._reading = {}       # frame -> bytes it will need
        self._stopped = False
        self._clock = 0
        self._direction = None
        self._order_dirty = False
        self.layout = None

    # --- scene ---------------------------------------------------------------

    def load(self, paths, width, height):
        """Use these frame files.  Unchanged files keep their loaded planes."""
        signature = (float(width), float(height), tuple(
            (path, stat.st_mtime_ns, stat.st_size)
            for path in paths for stat in [os.stat(path)]))
        if signature == self._signature:
            return False
        self.clear()
        self._signature = signature
        self._paths = list(paths)
        self._size = (int(width), int(height))
        faces = np.array([4, 0, 1, 2, 3])
        corners = np.array([[0, 0, 0], [width, 0, 0], [width, height, 0], [0, height, 0]],
                           np.float32)
        self._mesh = pv.PolyData(corners, faces)
        return True

    def clear(self):
        """Remove every plane and forget pictures that are still being read."""
        self._generation += 1
        self._settle.stop()
        for plane in self._planes.values():
            self._remove(plane)
        self._reset()

    def close(self):
        self.clear()
        self._pool.shutdown(wait=False, cancel_futures=True)

    @property
    def active(self):
        return self._signature is not None

    # --- what is shown -------------------------------------------------------

    def set_layout(self, layout):
        """Show the planes of *layout*, reading only pictures not yet loaded."""
        old = self.layout
        self.layout = layout
        self._clock += 1
        if old is None or old.picture_flipped != layout.picture_flipped:
            left, right = (1, 0) if layout.picture_flipped else (0, 1)
            self._mesh.active_texture_coordinates = np.array(
                [[left, 0], [right, 0], [right, 1], [left, 1]], np.float32)
        self._z = dict(zip(layout.frame_indices, layout.z))
        for index, plane in self._planes.items():
            self._place(index, plane)
        if old is None or set(old.frame_indices) != set(layout.frame_indices):
            self._stopped = False
        if self._stopped:
            return
        sharpen = [i for i in self._queue if i in self._planes and i in self._z]
        self._queue = self._missing() + sharpen
        self._read_more()
        self._settle.start()

    def set_limits(self, quality, hardware=0):
        """Largest picture side: the chosen quality and the graphics card's."""
        if (quality, hardware) == (self._quality, self._hardware):
            return
        self._quality, self._hardware = quality, hardware
        self._sharpen(exact=True)

    def set_opacities(self, opacities):
        """One value per plane of the layout, front to back."""
        self._opacities = dict(zip(self.layout.frame_indices, opacities))
        for index, opacity in self._opacities.items():
            if index in self._planes:
                self._planes[index].actor.GetProperty().SetOpacity(opacity)
                self._show(index)

    def rearrange(self, x=None, z=None):
        """Move the planes of the layout, front to back; without values, back again."""
        moved = {} if z is None else dict(zip(self.layout.frame_indices, zip(x, z)))
        if moved != self._moved:
            self._moved = moved
            for index, plane in self._planes.items():
                self._place(index, plane)

    def set_order(self, direction):
        """Draw by ascending or descending z.  Returns whether that changed.

        A frame number draws the planes towards that frame from both sides,
        which is right for an eye among them.  Goes through the list of props
        itself: ``RemoveActor`` would throw the pictures off the graphics card
        and send them again.
        """
        if direction == self._direction and not self._order_dirty:
            return False
        renderer = self._plotter.renderer
        props = renderer.GetViewProps()
        order = sorted(self._planes, reverse=direction == "desc")
        if not isinstance(direction, str):
            order = ([i for i in order if i < direction]
                     + [i for i in reversed(order) if i >= direction])
        planes = [self._planes[i].actor for i in order]
        for actor in planes:
            props.RemoveItem(actor)
        for actor in planes:
            props.AddItem(actor)
        renderer.Modified()
        self._direction = direction
        self._order_dirty = False
        return True

    def order(self):
        return self._direction

    def actors(self, hidden=False):
        """Actors of the shown planes, front to back; *hidden* adds the others."""
        return [self._planes[i].actor for i in sorted(self._planes)
                if hidden or i in self._z]

    def actors_of(self, frames):
        """Actors of those *frames* that are loaded."""
        return [self._planes[i].actor for i in frames if i in self._planes]

    # --- loading -------------------------------------------------------------

    def progress(self):
        """``(loaded, wanted)`` for the planes of the layout."""
        return sum(i in self._planes for i in self._z), len(self._z)

    def is_loading(self):
        return bool(self._queue or self._reading)

    def stop_loading(self):
        self._queue = []
        self._stopped = True
        self._settle.stop()

    def resume_loading(self):
        self._stopped = False
        self._queue = self._missing()
        self._read_more()
        self._settle.start()

    def _missing(self):
        return loading_order([i for i in sorted(self._z) if i not in self._planes])

    def loaded_bytes(self):
        return sum(plane.bytes for plane in self._planes.values())

    def detail(self):
        """``(original size, smallest shown size, limited by memory)``."""
        shown = [self._planes[i].shape for i in self._z if i in self._planes]
        if not shown:
            return None
        smallest = min(shown, key=lambda size: size[0] * size[1])
        wanted = fit_size(*self._size, self._requested_limit())
        return self._size, smallest, smallest[0] * smallest[1] < wanted[0] * wanted[1]

    def _requested_limit(self):
        limits = [n for n in (self._quality, self._hardware) if n]
        return min(limits, default=0)

    def _limit(self):
        limits = [n for n in (self._requested_limit(),
                              budget_limit(*self._size, len(self._z), self._budget)) if n]
        return min(limits, default=0)

    def _wanted_pixels(self):
        width, height = fit_size(*self._size, self._limit())
        return width * height

    def _sharpen(self, exact=False):
        """Read shown planes again whose detail no longer suits their number."""
        if self.layout is None or self._stopped:
            return
        wanted = self._wanted_pixels()
        tolerance = 1.0 if exact else _WORTH_RELOADING

        def unsuitable(plane):
            low, high = sorted((plane.asked, wanted))
            return high > low * tolerance
        again = [i for i in sorted(self._z) if i in self._planes
                 and unsuitable(self._planes[i])]
        queued = set(self._queue)
        self._queue += [i for i in loading_order(again) if i not in queued]
        self._read_more()

    def _read_more(self):
        """Keep the workers busy without going over the budget."""
        while self._queue and len(self._reading) < _WORKERS + 1:
            wanted = self._wanted_pixels() * _BYTES_PER_PIXEL
            index = self._queue[0]
            if index in self._reading or index not in self._z:
                self._queue.pop(0)
                continue
            if not self._make_room(index, wanted):
                # Shown planes from when there were fewer are too detailed now.
                index = self._largest_shown(wanted)
                if index is None:
                    return  # wait for the pictures being read
            else:
                self._queue.pop(0)
            self._reading[index] = wanted
            self._pool.submit(self._work, self._generation, index, self._paths[index],
                              self._limit())

    def _make_room(self, index, wanted):
        """Release planes not shown for longest until *index* fits."""
        hidden = sorted((i for i in self._planes if i not in self._z),
                        key=lambda i: self._planes[i].last_shown)
        while self._after_reading(index, wanted) > self._budget:
            if not hidden:
                return False
            self._remove(self._planes.pop(hidden.pop(0)))
        return True

    def _after_reading(self, index, wanted):
        """Most bytes in use while *index* and everything being read arrives.

        A picture being replaced counts at its larger size: the new one may
        arrive after pictures that would only fit once it has shrunk.
        """
        reading = {**self._reading, index: wanted}
        return sum(max(plane.bytes, reading.pop(i, 0))
                   for i, plane in self._planes.items()) + sum(reading.values())

    def _largest_shown(self, wanted):
        larger = [i for i in self._z if i in self._planes and i not in self._reading
                  and self._planes[i].bytes > wanted]
        return max(larger, key=lambda i: self._planes[i].bytes, default=None)

    def _work(self, generation, index, path, limit):
        if generation != self._generation:
            return
        try:
            picture = self._read(path, limit)
        except Exception as error:
            logger.warning("A fill frame can't be read: %s (%s)",
                           os.path.basename(path), type(error).__name__)
            picture = None
        try:
            self._decoded.emit(generation, index, picture)
        except RuntimeError:
            pass  # the window is gone

    def _on_decoded(self, generation, index, picture):
        if generation != self._generation:
            return
        asked = self._reading.pop(index)
        plane = self._planes.get(index) or self._add(index)
        plane.show(picture, asked // _BYTES_PER_PIXEL)
        self._read_more()
        self.changed.emit()

    # --- actors --------------------------------------------------------------

    def _add(self, index):
        actor = self._plotter.add_mesh(
            self._mesh, texture=pv.numpy_to_texture(np.zeros((1, 1, 4), np.uint8)),
            smooth_shading=False, name=f"fill_{index}", copy_mesh=False,
            reset_camera=False, render=False)
        plane = self._planes[index] = _Plane(actor)
        self._place(index, plane)
        if index in self._opacities:
            actor.GetProperty().SetOpacity(self._opacities[index])
        self._order_dirty = True
        self.plane_added.emit(actor)
        return plane

    def _place(self, index, plane):
        z = self._z.get(index)
        self._show(index)
        if z is not None:
            x, z = self._moved.get(index, (0.0, z))
            plane.actor.SetPosition(x, 0.0, z)
            plane.last_shown = self._clock

    def _show(self, index):
        self._planes[index].actor.SetVisibility(
            index in self._z and self._opacities.get(index, 1.0) >= HIDDEN)

    def _remove(self, plane):
        self._plotter.remove_actor(plane.actor, reset_camera=False, render=False)
