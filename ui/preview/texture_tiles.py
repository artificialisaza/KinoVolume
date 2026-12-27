"""Splitting pictures that are larger than the graphics card allows.

A texture may not exceed a size set by the graphics card (16384 pixels a side
is common).  Beyond it, detail is dropped without any message.  A long picture
is therefore drawn as several pieces that meet exactly.
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Tile:
    """A piece of a picture and the part of the surface it covers.

    ``u`` runs left to right and ``v`` bottom to top over the whole picture,
    both 0..1.  The image holds one extra pixel at each inner edge, so colours
    are blended across a joint exactly as they are inside the full picture.
    """

    image: np.ndarray
    u_range: tuple
    v_range: tuple
    _u_map: tuple  # (offset, scale) from surface u to texture u
    _v_map: tuple

    def texture_coordinates(self, u, v):
        """Where the surface point (u, v) lies in this tile's own image."""
        return np.column_stack([
            (np.asarray(u) - self._u_map[0]) * self._u_map[1],
            (np.asarray(v) - self._v_map[0]) * self._v_map[1],
        ])


def _pieces(size, limit):
    """Cut *size* pixels into ``(start, end, padded start, padded end)``."""
    if size <= limit:
        return [(0, size, 0, size)]
    count = int(np.ceil(size / (limit - 2)))
    edges = np.linspace(0, size, count + 1).round().astype(int)
    return [(a, b, max(0, a - 1), min(size, b + 1))
            for a, b in zip(edges[:-1], edges[1:])]


def split_for_texture(image, limit):
    """Cut *image* (H, W[, C]) into tiles of at most *limit* pixels a side."""
    if limit < 3:
        raise ValueError("limit must be at least 3")
    height, width = image.shape[:2]
    tiles = []
    for top, bottom, pad_top, pad_bottom in _pieces(height, limit):
        for left, right, pad_left, pad_right in _pieces(width, limit):
            tiles.append(Tile(
                image=image[pad_top:pad_bottom, pad_left:pad_right],
                u_range=(left / width, right / width),
                v_range=(1 - bottom / height, 1 - top / height),
                _u_map=(pad_left / width, width / (pad_right - pad_left)),
                _v_map=(1 - pad_bottom / height, height / (pad_bottom - pad_top)),
            ))
    return tiles


def breaks_within(values, low, high):
    """The grid lines *values* that fall in [low, high], plus both ends.

    Keeps the direction of *values*.
    """
    values = np.asarray(values, dtype=np.float64)
    inside = values[(values > low) & (values < high)]
    ends = (low, high) if values[0] <= values[-1] else (high, low)
    return np.concatenate([[ends[0]], inside, [ends[1]]])


def grid_mesh(position, us, vs):
    """Points, quads and surface coordinates of a grid over (us, vs).

    ``position(u, v)`` takes two arrays and returns an (N, 3) array.
    """
    u, v = (a.ravel() for a in np.meshgrid(us, vs))
    columns, rows = len(us), len(vs)
    first = (np.arange(rows - 1)[:, None] * columns + np.arange(columns - 1)).ravel()
    quads = np.column_stack([
        np.full(len(first), 4), first, first + 1, first + columns + 1, first + columns,
    ])
    return np.asarray(position(u, v), dtype=np.float32), quads.ravel(), u, v


def quad_position(corners, coordinates):
    """The position function of a flat rectangle or parallelogram.

    *corners* are four 3D points and *coordinates* their (u, v).
    """
    system = np.column_stack([np.asarray(coordinates, dtype=float), np.ones(4)])
    solution = np.linalg.lstsq(system, np.asarray(corners, dtype=float), rcond=None)[0]
    return lambda u, v: np.column_stack([u, v, np.ones(len(u))]) @ solution


def bilinear_position(p00, p10, p11, p01):
    """The position function through four corners that may not lie in a plane."""
    p00, p10, p11, p01 = (np.asarray(p, dtype=float) for p in (p00, p10, p11, p01))

    def position(u, v):
        u, v = np.asarray(u)[:, None], np.asarray(v)[:, None]
        return ((1 - u) * (1 - v) * p00 + u * (1 - v) * p10
                + u * v * p11 + (1 - u) * v * p01)
    return position
