"""Draws stretches of film as blocks in a parallel projection.

Parallel means that equal lengths stay equal wherever they are, so blocks beside each
other can be compared by eye; a perspective would make the nearer one look longer.
Positions are places in the film: ``(frame, x, y)``.
"""

import math
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QTransform

from ui.lab import style

VIEWS = {"Angle": (35.0, 24.0), "Front (x, y)": (0.0, 0.0), "Side (time, y)": (90.0, 0.0),
         "Top (time, x)": (90.0, 90.0)}
_ZOOM = 0.2, 40.0
_FLAT = 0.02                    # a plane seen this much from its edge is left out
_NEXT = {"t": ("x", "y"), "x": ("t", "y"), "y": ("t", "x")}


@dataclass(frozen=True)
class Look:
    """From where one looks, as plain data."""

    yaw: float
    pitch: float
    zoom: float = 1.0
    shift: tuple = (0.0, 0.0)

    def axes(self):
        """Where right, up and away in the block point: rows of (right, up, away) on screen."""
        a, b = math.radians(self.yaw), math.radians(self.pitch)
        return np.array([[math.cos(a), -math.sin(a) * math.sin(b), -math.sin(a) * math.cos(b)],
                         [0.0, math.cos(b), -math.sin(b)],
                         [math.sin(a), math.cos(a) * math.sin(b), math.cos(a) * math.cos(b)]])


def clamp_zoom(zoom):
    return min(max(zoom, _ZOOM[0]), _ZOOM[1])


class BoxCamera(QObject):
    """From where one looks.  Views that share one are linked."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.yaw, self.pitch = VIEWS["Angle"]
        self.zoom, self.shift = 1.0, (0.0, 0.0)
        self.held = False           # being moved: draw quickly

    def view(self, name):
        self.yaw, self.pitch = VIEWS[name]
        self.zoom, self.shift = 1.0, (0.0, 0.0)
        self.changed.emit()

    # What ui.preview.navigation asks of a camera, so that the hand feels the same

    def hold(self, on):
        if on != self.held:
            self.held = on
            self.changed.emit()

    def orbit(self, yaw, pitch):
        self.yaw = (self.yaw + yaw + 180) % 360 - 180
        self.pitch = min(max(self.pitch + pitch, -90.0), 90.0)
        self.changed.emit()

    def pan(self, dx, dy, _viewport):
        self.shift = self.shift[0] + dx, self.shift[1] + dy
        self.changed.emit()

    def roll(self, _degrees):
        """The horizon stays level here."""

    def zoom_by(self, factor, pointer, viewport):
        zoom = clamp_zoom(self.zoom * factor)
        factor, self.zoom = zoom / self.zoom, zoom
        at = (0.0, 0.0) if pointer is None else (pointer[0] - viewport[0] / 2,
                                                 pointer[1] - viewport[1] / 2)
        self.shift = tuple(place + (old - place) * factor for old, place in zip(self.shift, at))
        self.changed.emit()

    def look(self):
        return Look(self.yaw, self.pitch, self.zoom, self.shift)

    def look_from(self, look):
        self.yaw, self.pitch, self.zoom, self.shift = look.yaw, look.pitch, look.zoom, look.shift
        self.changed.emit()

    def axes(self):
        return Look(self.yaw, self.pitch).axes()


class Block:
    """One block on the screen: where places of the film are, and what hides what."""

    def __init__(self, camera, middle, scale, size, picture, span):
        """*size* is (width, height, depth) in units of *scale* pixels; *picture* the
        film's (width, height) in pixels and *span* its first frame and the one after."""
        self.span, self.picture = span, picture
        self.size = size
        axes = camera.axes()
        width, height, depth = size
        frames = max(1, span[1] - span[0])
        # What one frame, one column and one row add on the screen (and in depth)
        self._steps = {"t": axes[2] * depth / frames, "x": axes[0] * width / picture[0],
                       "y": -axes[1] * height / picture[1]}
        corner = -axes[0] * width / 2 + axes[1] * height / 2 - axes[2] * depth / 2
        self._scale = scale
        self._origin = (middle[0] + corner[0] * scale - self._steps["t"][0] * span[0] * scale,
                        middle[1] - corner[1] * scale + self._steps["t"][1] * span[0] * scale)

    def places(self, points):
        """``(frame, x, y)`` rows as rows of (across, down) on the screen."""
        points = np.asarray(points, float)
        steps = np.array([self._steps[name][:2] * (1, -1) for name in "txy"]) * self._scale
        return points @ steps + self._origin

    def place(self, frame, x, y):
        return QPointF(*self.places([(frame, x, y)])[0])

    def length(self, axis):
        """How long the block is on the screen when one looks at it from the side."""
        return self.size["xyt".index(axis)] * self._scale

    def is_away(self, axis):
        """Whether going along an axis leads away from the viewer."""
        return self._steps[axis][2] > 0

    def limits(self, axis):
        return self.span if axis == "t" else (0, self.picture[0 if axis == "x" else 1])

    def _transform(self, axis, at):
        """From positions in a plane across *axis* to the screen; None from its edge."""
        first, second = _NEXT[axis]
        origin = dict.fromkeys("txy", 0.0)
        origin[axis] = at
        x, y = self.places([[origin[name] for name in "txy"]])[0]
        (a, b), (c, d) = (self._steps[name][:2] * (1, -1) * self._scale
                          for name in (first, second))
        long = math.hypot(a, b) * math.hypot(c, d)
        flat = self._extent(first) * self._extent(second)
        if not long or abs(a * d - b * c) * flat < 1 or abs(a * d - b * c) < _FLAT * long:
            return None
        return QTransform(a, b, c, d, x, y)

    def _extent(self, axis):
        low, high = self.limits(axis)
        return high - low

    def draw_plane(self, painter, axis, at, image, covers, part=None):
        """A picture in the plane across *axis* at a position.

        *covers* is the rectangle of film places that the picture stands for, *part*
        the one to draw; both in the two other axes, time or x across, y or x down.
        """
        transform = self._transform(axis, at)
        if transform is None or image is None:
            return
        part = covers if part is None else part.intersected(covers)
        if part.isEmpty():
            return
        wide, high = image.width() / covers.width(), image.height() / covers.height()
        source = QRectF((part.x() - covers.x()) * wide, (part.y() - covers.y()) * high,
                        part.width() * wide, part.height() * high)
        before = painter.transform()
        painter.setTransform(transform, True)
        painter.drawImage(part, image, source)
        painter.setTransform(before)

    def fill_plane(self, painter, axis, at, part, color):
        transform = self._transform(axis, at)
        if transform is not None:
            before = painter.transform()
            painter.setTransform(transform, True)
            painter.fillRect(part, color)
            painter.setTransform(before)

    def locate(self, axis, at, place, beyond=False):
        """The film place in a plane that is under a place on the screen, or None.

        *beyond*: also where the plane would go on past the edge of the block.
        """
        transform = self._transform(axis, at)
        if transform is None:
            return None
        inside = transform.inverted()[0].map(QPointF(place))
        first, second = _NEXT[axis]
        found = {axis: at, first: inside.x(), second: inside.y()}
        for name in (first, second):
            low, high = self.limits(name)
            if not (beyond or low <= found[name] < high):
                return None
        return tuple(found[name] for name in "txy")

    def edges(self, start=None, end=None, box=None):
        """The twelve edges of the block or a part of it, as pairs of places."""
        start = self.span[0] if start is None else start
        end = self.span[1] if end is None else end
        left, top, right, bottom = box or (0, 0, *self.picture)
        corners = [(x, y) for x, y in ((left, top), (right, top), (right, bottom), (left, bottom))]
        lines = []
        for index, corner in enumerate(corners):
            after = corners[(index + 1) % 4]
            lines += [((start, *corner), (start, *after)), ((end, *corner), (end, *after)),
                      ((start, *corner), (end, *corner))]
        return lines


def draw_lines(painter, block, pairs, color, width=1.0, dark=True, kind=Qt.SolidLine):
    """Straight lines between places of the film."""
    if not len(pairs):
        return
    points = block.places(np.asarray(pairs, float).reshape(-1, 3))
    lines = [(QPointF(*first), QPointF(*second)) for first, second in
             zip(points[::2], points[1::2])]

    def draw():
        for first, second in lines:
            painter.drawLine(first, second)
    if dark:
        style.draw_twice(painter, draw, color, width, kind)
    else:
        painter.setPen(QPen(color, width, kind))
        draw()


class Pictures:
    """The images of one small volume, made when they are needed."""

    def __init__(self, volume, to_image):
        self.volume, self._to_image = volume, to_image
        self._kept = {}

    def forget(self):
        self._kept = {}

    def get(self, axis, at):
        """``(image, the film places it stands for)`` of the plane across *axis*."""
        window = self.volume.window
        key = axis, window.layer(at) if axis == "t" else int(at)
        if self._kept.get(axis, (None,))[0] != key:
            pixels = (self.volume.nearest(at) if axis == "t" else
                      self.volume.side(at) if axis == "x" else self.volume.top(at))
            self._kept[axis] = key, None if pixels is None else self._to_image(pixels)
        width, height = self.volume.size
        covers = (QRectF(0, 0, width, height) if axis == "t" else
                  QRectF(window.start, 0, window.frame(window.layers) - window.start,
                         height if axis == "x" else width))
        return self._kept[axis][1], covers


def draw_solid(painter, block, pictures, front, smooth=True):
    """The block from the frame *front* on, from outside: the sides that can be seen.

    Returns the planes drawn, the nearest last, for finding what is under the pointer.
    """
    painter.setRenderHint(QPainter.SmoothPixmapTransform, smooth)
    start, end = max(block.span[0], min(front, block.span[1] - 1)), block.span[1]
    width, height = block.picture
    planes = []
    for axis, near, far in (("t", start, end - 1), ("x", 0, width - 1), ("y", 0, height - 1)):
        at = near if block.is_away(axis) else far
        image, covers = pictures.get(axis, at)
        # The picture of the last frame stands on the far side of that frame
        edge = at if at == near else at + 1
        part = None if axis == "t" else QRectF(start, 0, end - start,
                                               height if axis == "x" else width)
        block.draw_plane(painter, axis, edge, image, covers, part)
        planes.append((axis, edge, part or covers))
    painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
    return planes


def draw_crossing(painter, block, pictures, frame, x, y, smooth=True):
    """Three planes that cross at a place, drawn from the back to the front."""
    painter.setRenderHint(QPainter.SmoothPixmapTransform, smooth)
    at = {"t": frame + 0.5, "x": x + 0.5, "y": y + 0.5}
    image = {"t": pictures.get("t", frame), "x": pictures.get("x", x), "y": pictures.get("y", y)}
    order = []

    def walk(axes, limits):
        """Halve the block at a plane: first what lies behind it, then it, then the front."""
        if not axes:
            return
        axis = axes[0]
        low, high = limits[axis]
        halves = [(low, at[axis]), (at[axis], high)]
        if block.is_away(axis):
            halves.reverse()
        walk(axes[1:], {**limits, axis: halves[0]})
        order.append((axis, {name: limits[name] for name in _NEXT[axis]}))
        walk(axes[1:], {**limits, axis: halves[1]})

    walk("xyt", {name: block.limits(name) for name in "txy"})
    planes = []
    for axis, limits in order:
        first, second = _NEXT[axis]
        (left, right), (top, bottom) = limits[first], limits[second]
        part = QRectF(left, top, right - left, bottom - top)
        block.draw_plane(painter, axis, at[axis], *image[axis], part)
        planes.append((axis, at[axis], part))
    painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
    return planes


def plane_under(block, planes, pointer):
    """The nearest drawn plane under the pointer, ``(axis, at, part)``, or None."""
    for axis, at, part in reversed(planes):
        found = block.locate(axis, at, pointer)
        if found is not None:
            across, down = (found["txy".index(name)] for name in _NEXT[axis])
            if part.left() <= across < part.right() and part.top() <= down < part.bottom():
                return axis, at, part
    return None


def place_under(block, planes, pointer):
    """``(frame, x, y)`` of the nearest drawn plane under the pointer, or None."""
    plane = plane_under(block, planes, pointer)
    if plane is None:
        return None
    limits = [block.limits(name) for name in "txy"]
    return tuple(min(max(int(value), low), high - 1)
                 for value, (low, high) in zip(block.locate(*plane[:2], pointer), limits))
