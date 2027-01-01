"""Turns mouse movement over the 3D view into movement along the line of time."""

import numpy as np

from ui.preview import camera_math

_SHORTEST = 15      # pixels; a time axis shorter than this can't be followed
_WHOLE_HEIGHT = 0.8  # of the view, to cross the volume by moving up instead
_NEAR = 0.01        # of the camera distance; what is nearer isn't projected
_SKIPPING = 0.15    # of a pixel, for each pixel that is skipped of a bent line


def is_inside(x, y, corners):
    """Whether a pixel is inside a convex shape on screen."""
    edges = np.roll(corners, -1, axis=0) - corners
    offset = np.array([x, y]) - corners
    side = edges[:, 0] * offset[:, 1] - edges[:, 1] * offset[:, 0]
    return bool((side >= 0).all() or (side <= 0).all())


class AxisDrag:
    """One drag along the line through (*point*) from depth 0 to *depth*."""

    def __init__(self, pose, viewport, point, depth, x, y):
        self._depth = depth
        ends = np.array([[point[0], point[1], 0.0], [point[0], point[1], depth]])
        _, away = camera_math.project(pose, ends, viewport)
        near = _NEAR * pose.distance
        self._part = 0.0, 1.0      # of the axis that is in front of the camera
        if away.min() < near < away.max():
            cut = (near - away[0]) / (away[1] - away[0])
            self._part = (cut, 1.0) if away[0] < near else (0.0, cut)
            ends[:, 2] = np.array(self._part) * depth
        pixels, self._away = camera_math.project(pose, ends, viewport)
        if pose.parallel:
            self._away = np.ones(2)
        self._from, self._line = pixels[0], pixels[1] - pixels[0]
        self._length = float(np.hypot(*self._line))
        self._vertical = self._length < _SHORTEST
        self._start = y, point[2]
        self._height = viewport[1]
        self._offset = 0.0 if self._vertical else point[2] - self._z_at(x, y)

    @property
    def is_vertical(self):
        """The axis points at the viewer, so moving up goes away from the start."""
        return self._vertical

    def z(self, x, y):
        """Where the frame should stand now that the mouse is at this pixel."""
        if self._vertical:
            moved = (self._start[0] - y) / (_WHOLE_HEIGHT * self._height)
            z = self._start[1] + moved * self._depth
        else:
            z = self._z_at(x, y) + self._offset
        return min(max(z, 0.0), self._depth)

    def _z_at(self, x, y):
        """Depth of the point of the axis whose pixel is nearest."""
        part = np.dot(np.array([x, y]) - self._from, self._line) / self._length ** 2
        part = min(max(part, 0.0), 1.0)
        # Equal pixels aren't equal lengths in perspective
        first, last = self._away
        part = part * first / (last - part * (last - first))
        low, high = self._part
        return (low + part * (high - low)) * self._depth


class LineDrag:
    """The same along a bent line: *points*, one for each depth of *z*.

    *here* is the depth where it begins.  Where the line crosses itself on screen, the
    mouse stays on the part that it was on.
    """

    def __init__(self, pose, viewport, points, z, here, x, y):
        self._z = np.asarray(z, float)
        self._pixels, away = camera_math.project(pose, points, viewport)
        seen = (away > _NEAR * pose.distance) | pose.parallel
        # Steps with an end behind the viewer have no place on screen
        self._usable = seen[1:] & seen[:-1]
        steps = np.hypot(*np.diff(self._pixels, axis=0).T) * self._usable
        self._along = np.insert(np.cumsum(steps), 0, 0.0)
        self._begin = here, y
        self._height = viewport[1]
        self._now = float(np.interp(here, self._z, self._along))
        start = [np.interp(self._now, self._along, axis) for axis in self._pixels.T]
        self._offset = np.subtract(start, (x, y))

    @property
    def is_vertical(self):
        """The line can't be followed on screen, so moving up goes on in time."""
        return self._along[-1] < _SHORTEST

    def z(self, x, y):
        """Where the frame should stand now that the mouse is at this pixel."""
        if self.is_vertical:
            moved = (self._begin[1] - y) / (_WHOLE_HEIGHT * self._height)
            return min(max(self._begin[0] + moved * self._z[-1], 0.0), float(self._z[-1]))
        mouse = np.array([x, y]) + self._offset
        first, step = self._pixels[:-1], np.diff(self._pixels, axis=0)
        long = np.einsum("ij,ij->i", step, step)
        share = np.einsum("ij,ij->i", mouse - first, step) / np.maximum(long, 1e-9)
        share = np.clip(share, 0.0, 1.0)
        far = np.hypot(*(first + step * share[:, None] - mouse).T)
        along = self._along[:-1] + share * np.diff(self._along)
        cost = np.where(self._usable, far + _SKIPPING * np.abs(along - self._now), np.inf)
        best = int(np.argmin(cost))
        self._now = float(along[best])
        return float(self._z[best] + share[best] * (self._z[best + 1] - self._z[best]))
