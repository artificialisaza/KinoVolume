"""The line along which the frames of a Fill volume stand: straight, bent, twisted or drawn.

A shape says how much the line of time has turned at each part of it, and how much the
frames have turned around it.  From that come the place and the turn of every frame.
Bends are never tighter than half a picture, so that neighbouring frames don't cut
through each other: a tighter bend makes the line longer instead.

The 3D preview, the exported files and the printed body all use :func:`placed`, so they
can't disagree.  No Qt or VTK here.
"""

import math
from collections import namedtuple
from dataclasses import asdict, dataclass, replace
from functools import lru_cache

import numpy as np

from utils.language import tr

STRAIGHT, ARC, TWIST, STAIRS, SNAIL, WAVE, PATH = (
    "straight", "arc", "twist", "stairs", "snail", "wave", "path")

Kind = namedtuple("Kind", "text tip unit most usual")
#: name -> what it is; an amount of 0 is always a straight line
KINDS = {
    STRAIGHT: Kind(tr("Straight"), tr("Time runs in a straight line"), "", 0, 0),
    ARC: Kind(tr("Arc"), tr("Time turns to one side, like the pages of an open book.\n"
                            "360° closes the circle."), "°", 360, 180),
    TWIST: Kind(tr("Twist"), tr("The frames turn like a corkscrew while time goes on"),
                "°", 1440, 180),
    STAIRS: Kind(tr("Spiral staircase"), tr("Time goes round and climbs"), "°", 2160, 720),
    SNAIL: Kind(tr("Snail"), tr("Time goes round and gets farther from the middle, "
                                "where the film begins"), "°", 2160, 720),
    WAVE: Kind(tr("Wave"), tr("Time swings from side to side"), "°", 90, 50),
    PATH: Kind(tr("Drawn line"), tr("Time follows a line that you draw"), "%", 100, 100),
}
MOST_WAVES = 12

_SAMPLES = 1025         # of the line; what is between them is straight
_TIGHTEST = 0.51        # radius of a bend, in pictures: half of one and a little air
_APART = 1.08           # between the rounds of a spiral, in pictures
_ROUGH = 0.05           # a drawn line is smoothed over this part of its length
_LONGEST = 12.0         # pictures that a drawn line gets for its sharpest corner
_POINTS = 64            # that a drawn line keeps
#: a drawn line to begin with
USUAL_PATH = tuple((round(0.35 * math.sin(2 * math.pi * i / 63) + 0.35, 4), round(i / 63, 4))
                   for i in range(64))


@dataclass(frozen=True)
class TimeShape:
    """What a :class:`~export.fill_scene.FillLayout` needs to know about its line."""

    kind: str = STRAIGHT
    amount: float = 0.0     # in the unit of its kind
    upwards: bool = False   # turns up instead of to the side
    other_way: bool = False
    waves: int = 2
    path: tuple = ()        # of a drawn line: (across, away) seen from above

    @classmethod
    def of(cls, kind, **more):
        """The usual one of its kind."""
        if kind == PATH:
            more.setdefault("path", USUAL_PATH)
        return cls(kind, float(KINDS[kind].usual), **more)

    @property
    def is_straight(self):
        return (self.kind == STRAIGHT or abs(self.amount) < 1e-6
                or self.kind == PATH and len(self.path) < 2)

    def to_json(self):
        data = asdict(self)
        data["path"] = [list(point) for point in self.path]
        if self.kind != PATH:
            del data["path"]
        return data


def from_json(data):
    """The shape of a file; raises ValueError if it can't be one."""
    kind = data.get("kind") if isinstance(data, dict) else None
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError(data)
    try:
        amount = float(data.get("amount", KINDS[kind].usual))
        waves = int(data.get("waves", 2))
        points = tuple((float(x), float(z)) for x, z in data.get("path", ()))
    except (TypeError, OverflowError) as error:
        raise ValueError(data) from error
    if not math.isfinite(amount) or not all(map(math.isfinite, sum(points, ()))):
        raise ValueError(data)
    return TimeShape(kind, min(max(amount, 0.0), KINDS[kind].most),
                     data.get("upwards") is True, data.get("other_way") is True,
                     min(max(waves, 1), MOST_WAVES), drawn(points) if points else ())


def drawn(points):
    """A line of the mouse as an even one with few points, 1 long at its longer side.

    Returns an empty tuple for something too short to be a line.
    """
    points = np.asarray(points, float).reshape(-1, 2)
    if len(points) < 2:
        return ()
    size = np.ptp(points, axis=0).max()
    if size <= 0:
        return ()
    points = (points - points.min(axis=0)) / size
    along = _along(points)
    even = np.linspace(0, along[-1], _POINTS)
    return tuple((round(float(x), 4), round(float(z), 4)) for x, z in zip(
        np.interp(even, along, points[:, 0]), np.interp(even, along, points[:, 1])))


def _along(points):
    """The length of the line up to each of its points."""
    steps = np.hypot(*np.diff(points, axis=0).T)
    # Two equal points in a row would stop np.interp
    return np.insert(np.cumsum(np.maximum(steps, 1e-9)), 0, 0.0)


# --- the line ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Placed:
    """Where frames stand.  *turns* has the directions of each frame in its columns:
    its width, its height, and the way that time goes."""

    centres: np.ndarray     # of the frames, one row each
    turns: np.ndarray       # n x 3 x 3

    def corners(self, width, height):
        """The four corners of each frame, n x 4 x 3."""
        flat = np.array([[-width, -height, 0], [width, -height, 0],
                         [width, height, 0], [-width, height, 0]]) / 2
        return self.centres[:, None] + np.einsum("nij,kj->nki", self.turns, flat)

    def at(self, x, y):
        """The point of each frame at (*x*, *y*) from its middle."""
        return (self.centres + self.turns[:, :, 0] * np.reshape(x, (-1, 1))
                + self.turns[:, :, 1] * np.reshape(y, (-1, 1)))

    def lifted(self, x):
        """Each frame pulled out along its own width."""
        return replace(self, centres=self.at(x, 0.0))

    def matrices(self, width, height):
        """What puts a picture with a corner at the origin into its place, n x 4 x 4."""
        found = np.zeros((len(self.centres), 4, 4))
        found[:, :3, :3], found[:, 3, 3] = self.turns, 1.0
        found[:, :3, 3] = self.at(-width / 2, -height / 2)
        return found


def straight(width, height, z):
    """Frames one behind the other, as nearly always."""
    z = np.atleast_1d(np.asarray(z, float))
    centres = np.column_stack([np.full(len(z), width / 2), np.full(len(z), height / 2), z])
    return Placed(centres, np.broadcast_to(np.eye(3), (len(z), 3, 3)))


def placed(shape, width, height, depth, z):
    """Where the frames at *z* of the straight volume stand; *z* goes from 0 to *depth*."""
    if shape.is_straight:
        return straight(width, height, z)
    parts = np.clip(np.atleast_1d(np.asarray(z, float)) / max(depth, 1e-9), 0.0, 1.0)
    line = _line(shape, float(width), float(height), float(depth))
    found = _at(line, parts)
    return Placed(found.centres - line.corner, found.turns)


def bounds(shape, width, height, depth):
    """The size of the whole volume: (width, height, depth)."""
    if shape.is_straight:
        return float(width), float(height), float(depth)
    return _line(shape, float(width), float(height), float(depth)).box


def length(shape, width, height, depth):
    """How long the line is, through the middles of the frames."""
    if shape.is_straight:
        return float(depth)
    return _line(shape, float(width), float(height), float(depth)).length


@dataclass(frozen=True)
class _Line:
    length: float
    centres: np.ndarray     # one row for each sample
    turned: np.ndarray      # how much the line has turned, in radians
    rolled: np.ndarray      # how much the frames have turned around it
    upwards: bool
    corner: np.ndarray = None
    box: tuple = None


@lru_cache(maxsize=64)
def _line(shape, width, height, depth):
    """The line of a shape, for pictures of this size."""
    s = np.linspace(0, 1, _SAMPLES)
    across, beside = (height, width) if shape.upwards else (width, height)
    side = -1.0 if not shape.other_way else 1.0   # the viewer of the first frame sees +x left
    if shape.upwards:
        side = -side
    turned, rolled = np.zeros_like(s), np.zeros_like(s)
    climb, length = 0.0, depth
    amount = shape.amount / 100 if shape.kind == PATH else math.radians(shape.amount)
    if shape.kind == TWIST:
        rolled = side * amount * s
    else:
        if shape.kind == SNAIL:
            turned, length = _snail(s, amount, across, depth)
        else:
            if shape.kind == WAVE:
                turned = amount * np.sin(2 * math.pi * shape.waves * s)
            elif shape.kind == PATH:
                turned = amount * _drawn_turns(shape.path, s)
            else:
                turned = amount * s
            tightest = np.abs(np.gradient(turned, s)).max() * _TIGHTEST * across
            length = depth + min(tightest, _LONGEST * across
                                 if shape.kind == PATH else math.inf)
        if shape.kind == STAIRS:
            climb = _APART * beside * amount / (2 * math.pi)
        turned = side * turned
    # The sum of all small steps, each in the direction of its middle
    middle = (turned[1:] + turned[:-1]) / 2
    step = length / (len(s) - 1)
    away = np.insert(np.cumsum(np.cos(middle)) * step, 0, 0.0)
    aside = np.insert(np.cumsum(np.sin(middle)) * step, 0, 0.0)
    centres = (np.column_stack([climb * s, aside, away]) if shape.upwards
               else np.column_stack([aside, climb * s, away]))
    line = _Line(length, centres, turned, rolled, shape.upwards)
    corners = _at(line, s[::4]).corners(width, height).reshape(-1, 3)
    low, high = corners.min(axis=0), corners.max(axis=0)
    return replace(line, corner=low, box=tuple((high - low).tolist()))


def _snail(s, amount, across, depth):
    """A spiral whose rounds are a picture apart, from the middle outwards."""
    grows = _APART * across / (2 * math.pi)
    first = _TIGHTEST * across + depth / amount
    angle = np.linspace(0, amount, 4 * _SAMPLES)
    radius = first + grows * angle
    points = np.column_stack([radius * np.cos(angle), radius * np.sin(angle)])
    along = _along(points)
    ways = np.diff(points, axis=0)
    turned = np.unwrap(np.arctan2(ways[:, 1], ways[:, 0]))
    middles = (along[1:] + along[:-1]) / 2
    turned = np.interp(s * along[-1], middles, turned)
    return turned - turned[0], along[-1]


def _drawn_turns(path, s):
    """The direction of a drawn line at each part of its length, without its trembling."""
    points = np.asarray(path, float)
    along = _along(points)
    even = np.column_stack([np.interp(s * along[-1], along, points[:, axis])
                            for axis in (0, 1)])
    ways = np.diff(even, axis=0)
    # "away" on the paper is up; the viewer of the first frame sees +x on the left
    turned = np.unwrap(np.arctan2(-ways[:, 0], ways[:, 1]))
    wide = max(1, round(_ROUGH * len(turned)))
    reach = np.arange(-3 * wide, 3 * wide + 1)
    weights = np.exp(-0.5 * (reach / wide) ** 2)
    turned = np.convolve(np.pad(turned, 3 * wide, mode="edge"), weights / weights.sum(),
                         mode="valid")
    return -np.interp(s, (s[1:] + s[:-1]) / 2, turned)


def _at(line, parts):
    """The frames at these parts of a line, from 0 to 1."""
    places = np.linspace(0, 1, len(line.turned))
    centres = np.column_stack([np.interp(parts, places, line.centres[:, axis])
                               for axis in range(3)])
    turned, rolled = (np.interp(parts, places, angles) for angles in (line.turned, line.rolled))
    cos, sin, zero, one = np.cos(turned), np.sin(turned), np.zeros(len(parts)), np.ones(len(parts))
    if line.upwards:        # around the width
        around = [[one, zero, zero], [zero, cos, sin], [zero, -sin, cos]]
    else:                   # around the height
        around = [[cos, zero, sin], [zero, one, zero], [-sin, zero, cos]]
    cos, sin = np.cos(rolled), np.sin(rolled)
    roll = [[cos, -sin, zero], [sin, cos, zero], [zero, zero, one]]
    turns = np.einsum("ijn,jkn->nik", np.array(around), np.array(roll))
    return Placed(centres, turns)


# --- seen from somewhere --------------------------------------------------------------------

def far_to_near(centres, position, ahead, parallel):
    """The order in which see-through frames must be drawn for a viewer at *position*.

    The nearer middle is in front.  For two neighbours on a line that is exact.
    """
    away = (centres @ np.asarray(ahead, float) if parallel
            else np.linalg.norm(centres - np.asarray(position, float), axis=1))
    return np.argsort(-away, kind="stable")


def quaternion(turn):
    """A turn, a 3 x 3 matrix, as (w, x, y, z)."""
    # Shepperd's way: the largest part first, so nothing is divided by almost 0
    m = np.asarray(turn, float)
    squares = np.array([np.trace(m), m[0, 0], m[1, 1], m[2, 2]])
    k = int(np.argmax(squares))
    if k == 0:
        q = np.array([1 + squares[0], m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1]])
    else:
        i = k - 1
        j, n = (i + 1) % 3, (i + 2) % 3
        q = np.zeros(4)
        q[0] = m[n, j] - m[j, n]
        q[1 + i] = 1 + m[i, i] - m[j, j] - m[n, n]
        q[1 + j], q[1 + n] = m[j, i] + m[i, j], m[n, i] + m[i, n]
    return q / np.linalg.norm(q)
