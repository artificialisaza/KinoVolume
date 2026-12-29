"""Which parts of a Fill volume's frames are visible: what moves, what is bright, …

Every part of a frame gets a *strength* from 0 to 255: how much it moves, how
much it stands out from its background, how bright or how colourful it is.
:class:`Show` turns a strength into opacity.  The 3D view and the exported files
use the same two steps, so they can't disagree.  No Qt or VTK here.
"""

import threading
from collections import OrderedDict
from dataclasses import dataclass, replace

import cv2
import numpy as np
from PIL import Image

from utils.language import tr

EVERYTHING = "all"
MOVEMENT, BACKGROUND, LIGHT, COLOUR = "movement", "background", "light", "colour"


@dataclass(frozen=True)
class Choice:
    """One entry of the list "Show"."""

    text: str
    tip: str
    measure: str | None = None
    inverted: bool = False    # the weak parts are visible instead of the strong ones
    least: float = 0.2        # where its slider starts
    reach: int = 0            # frames before and after that it looks at; 0 for none


CHOICES = {
    EVERYTHING: Choice(tr("Everything"), tr("The whole frames")),
    "moves": Choice(tr("What moves"), tr("Parts that are somewhere else, or look different, just "
                                         "before and after"), MOVEMENT, reach=2),
    "still": Choice(tr("What stands still"), tr("Parts that stay the same from frame to frame"),
                    MOVEMENT, inverted=True, least=0.8, reach=2),
    "new": Choice(tr("What stands out"), tr("Parts that differ from the background, which is what "
                                            "most of the frames around show. Also finds people who "
                                            "stand still for a moment"), BACKGROUND, reach=48),
    "bright": Choice(tr("Bright parts"), tr("Lights, skies, white clothes"), LIGHT, least=0.5),
    "dark": Choice(tr("Dark parts"), tr("Shadows and silhouettes"), LIGHT, inverted=True,
                   least=0.6),
    "colour": Choice(tr("Strong colours"), tr("Parts far from grey"), COLOUR, least=0.3),
}

MAX_REACH = 500


@dataclass(frozen=True)
class Show:
    """What is visible.

    *least* is the strength needed, from 0 (everything is visible) to 1 (nothing
    is), and *soft* how gradual the border is.  *reach* counts saved frames.  With
    *steady* a moving camera is ignored.
    """

    what: str = EVERYTHING
    least: float = 0.2
    soft: float = 0.2
    reach: int = 2
    steady: bool = True

    @classmethod
    def of(cls, what, steady=True):
        """*what* with the values it starts with."""
        choice = CHOICES[what]
        return cls(what, choice.least, 0.2, choice.reach or 2, steady)

    @property
    def on(self):
        return self.what != EVERYTHING

    @property
    def choice(self):
        return CHOICES[self.what]

    @property
    def inverted(self):
        return self.choice.inverted

    def measured(self):
        """What a strength depends on; None for everything."""
        choice = self.choice
        if not choice.reach:
            return choice.measure and (choice.measure,)
        return choice.measure, self.reach, self.steady

    def edges(self):
        """Strengths from 0 to 1 at which the opacity begins and is complete."""
        soft = max(self.soft, 0.01)
        begins = self.least * (1 + soft) - soft
        return begins, begins + soft

    def opacity(self, strength):
        """The opacity of a strength from 0 to 255, as 0 to 255.

        The graphics card does the same in ``ui.preview.visible_shader``.
        """
        table = np.arange(256) / 255.0
        if self.inverted:
            table = 1 - table
        begins, complete = self.edges()
        x = np.clip((table - begins) / (complete - begins), 0, 1)
        return np.uint8(np.rint(255 * x * x * (3 - 2 * x)))[strength]

    def to_json(self):
        return {"what": self.what, "least": self.least, "soft": self.soft,
                "reach": self.reach, "steady": self.steady}

    @classmethod
    def from_json(cls, data):
        """Raises ValueError for anything that isn't one."""
        try:
            show = cls(str(data["what"]), min(max(float(data["least"]), 0.0), 1.0),
                       min(max(float(data["soft"]), 0.0), 1.0),
                       min(max(int(data["reach"]), 1), MAX_REACH), bool(data["steady"]))
        except (KeyError, TypeError, OverflowError) as error:
            raise ValueError(f"Not a choice of what is visible: {error!r}") from error
        if show.what not in CHOICES:
            raise ValueError(f"Unknown choice {show.what!r}")
        return show

    def at(self, least):
        return replace(self, least=least)


# --- comparing small pictures ---------------------------------------------------------

_SMALL = 480             # longest side of the pictures that are compared
_GAIN = 4.0              # a difference of a quarter of the range is as strong as it gets
_GRAIN = 2.0             # differences up to this many times the usual one are grain
_FAR = 3.0               # small pixels; what goes twice as far counts as moving fully
_SAMPLES = 8             # frames that make up the background
_OTHER_SHOT = 45         # average difference between two thumbnails
_MAX_SMALL_BYTES = 96 * 1024 * 1024
_MAX_MAP_BYTES = 96 * 1024 * 1024


def small(picture):
    """A smaller, slightly soft RGB copy: film grain shouldn't count as movement."""
    height, width = picture.shape[:2]
    share = min(1.0, _SMALL / max(height, width))
    size = max(1, round(width * share)), max(1, round(height * share))
    picture = cv2.resize(picture[..., :3], size, interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(picture, (0, 0), max(0.5, max(size) / _SMALL))


def alike(a, b):
    """Whether two small pictures may belong to the same shot."""
    a, b = (cv2.resize(x, (16, 16), interpolation=cv2.INTER_AREA).astype(np.float32)
            for x in (a, b))
    return float(np.abs(a - b).mean()) < _OTHER_SHOT


def in_same_light(other, now):
    """*other* as bright as *now*, for old films that flicker."""
    before, after = (float(np.median(x)) + 4 for x in (other, now))
    gain = min(max(after / before, 0.8), 1.25)
    return other if abs(gain - 1) < 0.01 else cv2.convertScaleAbs(other, alpha=gain)


def landmarks(now):
    """Places of a small picture that are easy to find again in another one."""
    return cv2.goodFeaturesToTrack(cv2.cvtColor(now, cv2.COLOR_RGB2GRAY), 200, 0.01, 8)


def held_still(other, now, points):
    """*other* as it would look from where the camera is in *now*.

    *points* are the :func:`landmarks` of *now*.
    Returns the picture, where it has something to show, and whether the two
    could be brought together.  If not, it stays as it is.
    """
    everywhere = np.ones(now.shape[:2], bool)
    grey, grey_now = (cv2.cvtColor(x, cv2.COLOR_RGB2GRAY) for x in (other, now))
    if points is None or len(points) < 12:
        return other, everywhere, True  # too plain to tell; most likely it's still
    there, found, _ = cv2.calcOpticalFlowPyrLK(
        grey_now, grey, points, None, winSize=(17, 17), maxLevel=4)
    found = found.ravel() == 1
    if found.sum() < 12:
        return other, everywhere, False
    cv2.setRNGSeed(0)  # the same frames always give the same result
    matrix, fits = cv2.estimateAffinePartial2D(
        points[found], there[found], ransacReprojThreshold=2)
    if matrix is None or fits.mean() < 0.4:
        return other, everywhere, False
    moved = np.abs(matrix - [[1, 0, 0], [0, 1, 0]]) * [[now.shape[1], now.shape[0], 1]] * 2
    if moved.max() < 0.3:
        return other, everywhere, True  # a quarter of a pixel isn't worth the blur
    size = now.shape[1], now.shape[0]
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    there = cv2.warpAffine(np.uint8(everywhere) * 255, matrix, size, flags=flags) > 250
    return cv2.warpAffine(other, matrix, size, flags=flags), there, True


def apart_from(other, now, there=...):
    """How much two pictures differ, without the grain.

    Grain differs everywhere, so a usual difference says nothing.
    """
    apart = cv2.absdiff(other, now).max(axis=2)
    return cv2.subtract(apart, _GRAIN * float(np.median(apart[there])))


def movement(others, now, steady=True):
    """How much each part of *now* moves, 0 to 255.  *others* come before and after.

    Two things are put together.  What differs from **every** other picture has
    certainly changed, but inside a plain coat nothing seems to: that finds edges.
    The flow says how far each part went, also inside, but it guesses where a
    picture is empty; so it counts only where something differs nearby.
    Always the smallest value decides.  Otherwise the place that a figure has
    left would move too, and at a cut everything.
    """
    size = now.shape[:2]
    if not others:
        return np.zeros(size, np.uint8)
    grey = cv2.cvtColor(now, cv2.COLOR_RGB2GRAY)
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    points = landmarks(now) if steady else None
    least, most = np.full(size, 255, np.uint8), np.zeros(size, np.uint8)
    way = np.full(size, np.inf, np.float32)
    for other in others:
        other, there = in_same_light(other, now), np.ones(size, bool)
        if steady:
            other, there, _ = held_still(other, now, points)
        apart = apart_from(other, now, there)
        steps = flow.calc(grey, cv2.cvtColor(other, cv2.COLOR_RGB2GRAY), None)
        far = cv2.magnitude(steps[..., 0], steps[..., 1])
        least[there] = np.minimum(least, apart)[there]
        most[there] = np.maximum(most, apart)[there]
        way[there] = np.minimum(way, far)[there]
    nowhere = np.isinf(way)
    least[nowhere], way[nowhere] = 0, 0
    unit = max(size) / _SMALL
    moved = np.uint8(255 * (1 - np.exp(-way / (_FAR * unit))))
    near = cv2.morphologyEx(cv2.convertScaleAbs(most, alpha=_GAIN),
                            cv2.MORPH_CLOSE, _ellipse(now, 41))
    strength = np.maximum(cv2.convertScaleAbs(least, alpha=_GAIN), np.minimum(near, moved))
    return whole_shapes(strength)


def _ellipse(picture, size):
    """A round brush, *size* pixels wide in a picture as large as they get."""
    size = max(1, round(size * max(picture.shape[:2]) / _SMALL)) | 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def whole_shapes(strength):
    """Strengths with small gaps closed and soft borders."""
    strength = cv2.morphologyEx(strength, cv2.MORPH_CLOSE, _ellipse(strength, 11))
    strength = cv2.dilate(strength, _ellipse(strength, 5))
    return cv2.GaussianBlur(strength, (0, 0), max(0.5, 2.5 * max(strength.shape) / _SMALL))


def background(others, now, steady=True):
    """What most of the small pictures around *now* show, and *now* itself.

    None if there are too few that can be brought together with *now*.
    """
    usable, points = [now], landmarks(now) if steady else None
    for other in others:
        other, there, sure = in_same_light(other, now), ..., True
        if steady:
            other, there, sure = held_still(other, now, points)
        if sure:
            # Where a picture has nothing to show the present one takes its place
            picture = now.copy()
            picture[there] = other[there]
            usable.append(picture)
    if len(usable) - 1 < _SAMPLES // 2:
        return None
    return np.uint8(np.median(np.stack(usable[len(usable) % 2 == 0:]), axis=0))


# --- the strength of a whole frame -------------------------------------------------------

def light(picture):
    """Brightness of each part, 0 to 255."""
    return _calm(cv2.cvtColor(picture[..., :3], cv2.COLOR_RGB2GRAY))


def colour(picture):
    """How far each part is from grey, 0 to 255."""
    parts = picture[..., :3]
    return _calm(cv2.convertScaleAbs(
        cv2.subtract(parts.max(axis=2), parts.min(axis=2)), alpha=1.5))


def _calm(strength):
    """Without the grain, which would make tiny holes."""
    return cv2.GaussianBlur(strength, (0, 0), max(0.5, max(strength.shape) / 960))


class _Shelf:
    """The arrays used last, up to a number of bytes.  Safe to use from threads."""

    def __init__(self, limit):
        self._limit, self._bytes = limit, 0
        self._items = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
            return None

    def put(self, key, value):
        with self._lock:
            if key not in self._items:
                self._items[key] = value
                self._bytes += value.nbytes
            while self._bytes > self._limit and len(self._items) > 1:
                self._bytes -= self._items.popitem(last=False)[1].nbytes


class Strengths:
    """Strengths of the frames in some picture files, in the order of the film.

    Several threads may ask at the same time.
    """

    def __init__(self, paths, read=None):
        self._paths = list(paths)
        self._read = read or read_colours
        self._small = _Shelf(_MAX_SMALL_BYTES)
        self._maps = _Shelf(_MAX_MAP_BYTES)

    def of(self, index, show, picture):
        """Strength of each part of *picture*, which is frame *index* in any size."""
        measure = show.choice.measure
        if measure == LIGHT:
            return light(picture)
        if measure == COLOUR:
            return colour(picture)
        key = index, show.measured()
        strength = self._maps.get(key)
        if strength is None:
            now = self.small(index, picture)
            strength = (self._movement if measure == MOVEMENT
                        else self._standing_out)(index, now, show)
            self._maps.put(key, strength)
        size = picture.shape[1], picture.shape[0]
        return cv2.resize(strength, size, interpolation=cv2.INTER_LINEAR)

    def small(self, index, picture=None):
        """The small version of a frame, which is read unless it's given."""
        found = self._small.get(index)
        if found is None:
            found = small(self._read(self._paths[index]) if picture is None else picture)
            self._small.put(index, found)
        return found

    def _movement(self, index, now, show):
        others = []
        for side in (-1, 1):
            reach = show.reach
            while reach:  # nearer, where the shot is short
                other = index + side * reach
                if 0 <= other < len(self._paths) and alike(self.small(other), now):
                    others.append(self.small(other))
                    break
                reach //= 2
        return movement(others, now, show.steady)

    def _standing_out(self, index, now, show):
        reach = show.reach
        while True:  # nearer, where the shot is short or the camera goes away
            places = np.linspace(max(0, index - reach),
                                 min(len(self._paths) - 1, index + reach), _SAMPLES + 1)
            others = [self.small(place) for place in sorted(
                {int(round(place)) for place in places} - {index})]
            others = [other for other in others if alike(other, now)]
            still = background(others, now, show.steady)
            if still is not None:
                break
            if reach <= _SAMPLES // 2:
                return np.zeros(now.shape[:2], np.uint8)
            reach //= 2
        return whole_shapes(cv2.convertScaleAbs(apart_from(still, now), alpha=_GAIN))


def read_colours(path):
    """A picture file as RGB."""
    with Image.open(path) as image:
        return np.array(image.convert("RGB"))


def cut_out(picture, strength, show):
    """*picture* as RGBA, with only what *show* wants to see."""
    opacity = show.opacity(strength)
    if picture.shape[2] == 4:  # already cut out
        opacity = np.uint8(np.rint(opacity * (picture[..., 3] / 255.0)))
    return np.dstack([picture[..., :3], opacity])
