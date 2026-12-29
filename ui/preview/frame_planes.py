"""Whole film frames standing in an orthogonal volume in the 3D view.

One plane per source frame.  Changing the list only shows, hides or adds these
planes, so the slit pictures and the camera are never touched.  A frame whose
picture hasn't arrived is an outline with its number.

Nothing else may change these actors; use the methods here.
"""

import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkBillboardTextActor3D

from utils.language import tr

MAX_SHOWN = 120   # more would hide each other
_MAX_HIDDEN = 24  # kept for showing again without decoding

_WAITING = "#d0a0a0"


def picture_limit(width, height, budget):
    """Largest ``(width, height)`` with which every possible plane fits."""
    pixels = budget / (4 * (MAX_SHOWN + _MAX_HIDDEN))
    scale = min(1.0, (pixels / (width * height)) ** 0.5)
    return max(1, int(width * scale)), max(1, int(height * scale))


class FramePlanes:
    """The planes of one volume, *width* x *height* x *depth*."""

    def __init__(self, plotter):
        self._plotter = plotter
        self.clear()

    def clear(self):
        """Remove everything."""
        for frame in list(getattr(self, "_planes", {})):
            self._remove_plane(frame)
        for frame in list(getattr(self, "_outlines", {})):
            self._remove_outline(frame)
        self._planes = {}    # frame -> actor with its picture, longest hidden first
        self._outlines = {}  # frame -> (outline actor, number actor)
        self._broken = set()
        self._opacity = 1.0
        self._wireframe = False
        self._time_map = None
        self.frames = []

    @property
    def active(self):
        return self._time_map is not None

    def start(self, width, height, depth, time_map):
        """Begin an empty volume."""
        self.clear()
        self._time_map, self._depth = time_map, depth
        corners = np.array([[0, 0, 0], [width, 0, 0], [width, height, 0], [0, height, 0]],
                           np.float32)
        self._corner = (0.0, float(height), 0.0)
        self._mesh = pv.PolyData(corners, np.array([4, 0, 1, 2, 3]))
        # Mirrored, because the camera looks from the side where +x is left
        self._mesh.active_texture_coordinates = np.array(
            [[1, 0], [0, 0], [0, 1], [1, 1]], np.float32)
        self._outline = pv.PolyData(corners, lines=np.array([5, 0, 1, 2, 3, 0]))

    def set_frames(self, frames):
        """Show exactly these source frames.  Returns those without a picture."""
        self.frames = sorted(set(frames))
        shown = set(self.frames)
        for frame, actor in self._planes.items():
            actor.SetVisibility(frame in shown)
        for frame in shown & self._planes.keys():
            self._planes[frame] = self._planes.pop(frame)  # used last
        hidden = [frame for frame in self._planes if frame not in shown]
        for frame in hidden[:max(0, len(hidden) - _MAX_HIDDEN)]:
            self._remove_plane(frame)
        for frame in self._outlines.keys() - shown:
            self._remove_outline(frame)
        waiting = [frame for frame in self.frames if frame not in self._planes]
        for frame in waiting:
            if frame not in self._outlines:
                self._add_outline(frame)
        return [frame for frame in waiting if frame not in self._broken]

    def set_picture(self, frame, picture):
        """Give a frame its picture; None if it can't be read.

        Returns False for a frame that isn't wanted any more.
        """
        if frame not in self.frames:
            return False
        if picture is None:
            self._broken.add(frame)
            self._outlines[frame][1].SetInput(tr("{frame}: can't be read", frame=frame))
            return True
        texture = pv.numpy_to_texture(np.ascontiguousarray(picture))
        if frame in self._planes:
            self._planes[frame].texture = texture
            return True
        self._broken.discard(frame)
        self._remove_outline(frame)
        actor = self._plotter.add_mesh(
            self._mesh, texture=texture, smooth_shading=False, copy_mesh=False,
            name=f"frame_{frame}", reset_camera=False, render=False)
        actor.SetPosition(0.0, 0.0, self._z(frame))
        actor.GetProperty().SetOpacity(self._opacity)
        self._planes[frame] = actor
        self._style(actor)
        return True

    def set_opacity(self, opacity):
        self._opacity = opacity
        for actor in self._planes.values():
            actor.GetProperty().SetOpacity(opacity)

    def set_wireframe(self, on):
        self._wireframe = on
        for actor in self._planes.values():
            self._style(actor)

    def actors(self):
        """Actors of the shown pictures, by frame."""
        return {frame: self._planes[frame] for frame in self.frames
                if frame in self._planes}

    def waiting(self):
        """Frames that are only an outline."""
        return sorted(self._outlines)

    # --- actors ---

    def _z(self, frame):
        return self._time_map.position_of(frame, self._depth)

    def _style(self, actor):
        if self._wireframe:
            actor.GetProperty().SetRepresentationToWireframe()
        else:
            actor.GetProperty().SetRepresentationToSurface()

    def _add_outline(self, frame):
        outline = self._plotter.add_mesh(
            self._outline, color=_WAITING, line_width=2, copy_mesh=False, lighting=False,
            name=f"outline_{frame}", reset_camera=False, render=False)
        outline.SetPosition(0.0, 0.0, self._z(frame))
        number = vtkBillboardTextActor3D()
        text = tr("{frame}: can't be read", frame=frame) if frame in self._broken else str(frame)
        number.SetInput(text)
        number.SetPosition(self._corner[0], self._corner[1], self._z(frame))
        number.GetTextProperty().SetFontSize(14)
        number.GetTextProperty().SetColor(pv.Color(_WAITING).float_rgb)
        self._plotter.renderer.AddViewProp(number)
        self._outlines[frame] = (outline, number)

    def _remove_outline(self, frame):
        actors = self._outlines.pop(frame, None)
        if actors:
            self._plotter.remove_actor(actors[0], reset_camera=False, render=False)
            self._plotter.renderer.RemoveViewProp(actors[1])

    def _remove_plane(self, frame):
        self._plotter.remove_actor(
            self._planes.pop(frame), reset_camera=False, render=False)
