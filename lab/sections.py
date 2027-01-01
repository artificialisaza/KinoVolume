"""The film as a block that can be cut open: small, but there at once.

A :class:`Window` says which frames the columns of a slice stand for.  A
:class:`SmallVolume` holds those frames as small pictures, so that a slice at any place
is only a matter of looking.  :func:`sharp_columns` reads the same slices from the film
in full size, for one place.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from lab import LabError
from utils.language import tr

MAX_LAYERS = 1000           # about as many as a slice has pixels on screen
WIDTH = 240                 # of the small pictures
_COARSE = 16                # the first round takes every so many layers
_JUMP_FROM = 4              # frames per layer


@dataclass(frozen=True)
class Window:
    """A stretch of film, ``start`` up to but not including ``end``, in layers.

    Each layer shows one frame and stands for *step* of them.
    """

    start: int
    end: int
    step: int = 1

    @classmethod
    def of(cls, start, end, most=MAX_LAYERS):
        """All frames if there are few enough, else evenly spread ones."""
        if end <= start:
            raise LabError("A window needs at least one frame")
        return cls(start, end, max(1, -(-(end - start) // most)))

    @property
    def layers(self):
        return -(-(self.end - self.start) // self.step)

    def frame(self, layer):
        """The frame that a layer shows."""
        return self.start + layer * self.step

    def layer(self, frame):
        """The layer that stands for a frame."""
        return min(max((frame - self.start) // self.step, 0), self.layers - 1)

    def order(self):
        """Every layer once: in a long stretch first an even selection, then the rest.

        The selection gives an overview of the whole at once.  Reading on in order is
        much faster than jumping, so a short stretch is simply read through.
        """
        if self.step < _JUMP_FROM or self.layers <= 2 * _COARSE:
            return list(range(self.layers))
        first = range(0, self.layers, _COARSE)
        return [*first, *(layer for layer in range(self.layers) if layer % _COARSE)]


def _filled(done):
    """For each layer the nearest one before it that is there, or the first one after."""
    known = np.flatnonzero(done)
    if not len(known):
        return None
    places = np.searchsorted(known, np.arange(len(done)), side="right") - 1
    return known[np.maximum(places, 0)]


class SmallVolume:
    """Small pictures of all layers of a window.  One thread fills it, others may look."""

    def __init__(self, window, size, width=WIDTH):
        """*size* is that of the film's picture, ``(width, height)``."""
        self.window, self.size = window, size
        self.width = min(width, size[0])
        self.height = max(1, round(size[1] * self.width / size[0]))
        self.pictures = np.zeros((window.layers, self.height, self.width, 3), np.uint8)
        self.done = np.zeros(window.layers, bool)

    def put(self, layer, picture):
        """Take a full-size picture; None for a frame that can't be read."""
        if picture is not None:
            self.pictures[layer] = cv2.resize(
                picture, (self.width, self.height), interpolation=cv2.INTER_AREA)
            self.done[layer] = True

    def side(self, x):
        """What the column *x* of the film shows over time: rows are y, columns time."""
        layers = _filled(self.done)
        if layers is None:
            return None
        column = min(int(x * self.width / self.size[0]), self.width - 1)
        return self.pictures[layers, :, column].transpose(1, 0, 2)

    def top(self, y):
        """What the row *y* shows over time: rows are x, columns time."""
        layers = _filled(self.done)
        if layers is None:
            return None
        row = min(int(y * self.height / self.size[1]), self.height - 1)
        return self.pictures[layers, row].transpose(1, 0, 2)

    def nearest(self, frame):
        """The small picture closest before *frame*, or None."""
        layers = _filled(self.done)
        return None if layers is None else self.pictures[layers[self.window.layer(frame)]]


class SharpSlices:
    """Both slices at one place, in full size, collected frame by frame."""

    def __init__(self, window, size, x, y):
        self.window, self.x, self.y = window, x, y
        self._side = np.zeros((window.layers, size[1], 3), np.uint8)
        self._top = np.zeros((window.layers, size[0], 3), np.uint8)
        self.done = np.zeros(window.layers, bool)

    def put(self, layer, picture):
        if picture is not None:
            self._side[layer] = picture[:, self.x]
            self._top[layer] = picture[self.y]
            self.done[layer] = True

    def side(self):
        return self._side.transpose(1, 0, 2)

    def top(self):
        return self._top.transpose(1, 0, 2)


def read_sides(get_frame, window, size, columns, rows, progress=lambda done, total: None):
    """Slices in full size at some *columns* and *rows* of the film, read in one go.

    Returns them by ``("x", column)`` and ``("y", row)``, with time across.  A layer that
    can't be read repeats the one before.
    """
    found = {("x", x): np.zeros((window.layers, size[1], 3), np.uint8) for x in columns}
    found |= {("y", y): np.zeros((window.layers, size[0], 3), np.uint8) for y in rows}
    done = np.zeros(window.layers, bool)
    for layer in range(window.layers):
        progress(layer, window.layers)
        picture = get_frame(window.frame(layer))
        if picture is None:
            continue
        done[layer] = True
        for (axis, at), pixels in found.items():
            pixels[layer] = picture[:, at] if axis == "x" else picture[at]
    layers = _filled(done)
    if layers is None:
        raise LabError(tr("No frame of this stretch can be read"))
    return {key: (pixels if done.all() else pixels[layers]).transpose(1, 0, 2)
            for key, pixels in found.items()}


def envelope(values, start, end, columns):
    """The lowest and highest value in each of *columns* equal parts, NaN if unknown.

    That is what a curve of a long film looks like on few pixels.  A peak of one frame
    stays visible, which an average would hide.
    """
    if end <= start or columns < 1:
        raise LabError("A curve needs some frames and some columns")
    edges = start + (end - start) * np.arange(columns + 1) / columns
    first = np.floor(edges[:-1]).astype(int)
    last = np.maximum(np.ceil(edges[1:]).astype(int), first + 1)
    values = np.asarray(values, np.float64)
    low, high = np.full(columns, np.nan), np.full(columns, np.nan)
    first, last = np.clip(first, 0, len(values)), np.clip(last, 0, len(values))
    some = np.flatnonzero(first < last)
    if len(some):
        # The parts may share a frame at their edges, so begin and end alternate
        padded = np.append(values, np.nan)
        places = np.column_stack((first[some], last[some])).ravel()
        low[some] = np.fmin.reduceat(padded, places)[::2]
        high[some] = np.fmax.reduceat(padded, places)[::2]
    return low, high


def limits(values):
    """The lowest and highest known value, or None."""
    values = np.asarray(values)
    known = values[~np.isnan(values)]
    return (float(known.min()), float(known.max())) if len(known) else None
