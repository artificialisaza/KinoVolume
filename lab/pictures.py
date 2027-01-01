"""One picture for a whole section: a still, an average, what changed, where it moved.

:class:`Making` says which frames it needs and takes them one after the other, so that a
picture of a long section can be made in the background and be stopped.
"""

import math
from bisect import bisect_right
from dataclasses import dataclass

import cv2
import numpy as np

from lab.features import shrink
from lab.sound import MEASURES
from lab.tables import means
from lab.units import seconds
from lab.wording import NOT_KNOWN, number, unit_name
from processing.visible_parts import alike, held_still, in_same_light, landmarks, small
from utils.language import tr

MIDDLE, FIRST, LAST = "middle", "first", "last"
AVERAGE, BRIGHTEST, DIFFERENCE = "average", "brightest", "difference"
MOVEMENT, MOVEMENT_STEADY = "movement", "movement_steady"
STILLS = MIDDLE, FIRST, LAST
MAPS = MOVEMENT, MOVEMENT_STEADY

QUICK, THOROUGH = 48, 1500      # frames of a section that are looked at: on screen, for a file
_APART = 1 / 12                 # seconds between the two frames that are compared for movement
_GRAIN = 8                      # of 255: what grain and compression change at most
_WITHIN = 80                    # percent of the maps that a common scale has to cover
_STEPS = 1, 2, 5                # round ends of a scale, times a power of ten
_COLORFUL = 3.0                 # below this chroma (CIELAB) a picture has no hue


@dataclass(frozen=True)
class Kind:
    title: str
    about: str


KINDS = {
    MIDDLE: Kind(tr("Still: the middle"), tr("The frame in the middle of the section")),
    FIRST: Kind(tr("Still: the first frame"), tr("The first frame of the section")),
    LAST: Kind(tr("Still: the last frame"), tr("The last frame of the section")),
    AVERAGE: Kind(tr("Average"), tr("All frames mixed equally. What stays is sharp, what moves "
                                    "becomes a veil")),
    BRIGHTEST: Kind(tr("Brightest"), tr("Each place as bright as it ever gets: lamps, flames and "
                                        "white clothes leave trails")),
    DIFFERENCE: Kind(tr("Difference: first and last"),
                     tr("The last frame minus the first. Black is what is the same in both")),
    MOVEMENT: Kind(tr("Movement"), tr("How much each place changes from one moment to the next, as "
                                      "colours over a dark still")),
    MOVEMENT_STEADY: Kind(tr("Movement without the camera"), tr("The same after the camera's own "
                                                            "movement was taken out")),
}


# -- making them --------------------------------------------------------------------------

def spread(start, end, most):
    """Up to *most* frames of a section at equal distances, each in the middle of its part."""
    count = max(1, min(end - start, most))
    return [start + int((index + 0.5) * (end - start) / count) for index in range(count)]


def middle(start, end):
    return start + (end - start - 1) // 2


class Making:
    """The picture of one section, frame by frame: give :meth:`take` each of ``frames``.

    *cuts* are first frames of shots.  Two frames of different shots aren't compared, because
    a cut isn't movement.  *width* is the largest wanted; None keeps that of the film.
    """

    def __init__(self, kind, start, end, fps, cuts=(), most=QUICK, width=None):
        if end <= start:
            raise ValueError("A section needs at least one frame")
        self.kind, self.start, self.end, self.width = kind, start, end, width
        self._still = middle(start, end)
        self._sum = self._heat = self._ground = None
        self._count = 0
        self._waiting = {}              # frame -> small picture whose partner comes later
        self._partners = {}             # frame -> the ones before it to compare with
        if kind in STILLS:
            self.frames = [{MIDDLE: self._still, FIRST: start, LAST: end - 1}[kind]]
        elif kind == DIFFERENCE:
            self.frames = sorted({start, end - 1})
        elif kind in (AVERAGE, BRIGHTEST):
            self.frames = spread(start, end, most)
        else:
            self._plan(sorted(cuts), max(1, round(float(fps) * _APART)), most)

    def _plan(self, cuts, apart, most):
        """Pairs of frames that are *apart*, none across a cut."""
        def shot(frame):
            return bisect_right(cuts, frame)
        firsts = [frame for frame in range(self.start, self.end - apart)
                  if shot(frame) == shot(frame + apart)]
        pairs = max(1, most // 2) if len(firsts) > most else most
        if len(firsts) > pairs:
            firsts = [firsts[place] for place in spread(0, len(firsts), pairs)]
        for frame in firsts:
            self._partners.setdefault(frame + apart, []).append(frame)
        self._needed = set(firsts)
        self.frames = sorted({self._still, *firsts, *self._partners})

    def take(self, frame, picture):
        """A full-size RGB picture of *frame*, or None if it can't be read."""
        if picture is None:
            return
        if self.kind in MAPS:
            self._compare(frame, picture)
            return
        picture = self._sized(picture)
        if self.kind in STILLS:
            self._sum = picture
        elif self.kind == DIFFERENCE:
            self._sum = picture if self._sum is None else cv2.absdiff(picture, self._sum)
        elif self.kind == BRIGHTEST:
            self._sum = picture if self._sum is None else cv2.max(self._sum, picture)
        else:
            if self._sum is None:
                self._sum = np.zeros(picture.shape, np.float32)
            cv2.accumulate(picture, self._sum)
        self._count += 1

    def _sized(self, picture):
        return picture if self.width is None else shrink(picture, self.width)

    def _compare(self, frame, picture):
        if frame == self._still:
            self._ground = self._sized(picture)
        partners = self._partners.get(frame, ())
        if not partners and frame not in self._needed:
            return
        now = small(picture)
        for other in partners:
            before = self._waiting.pop(other, None)
            if before is None or not alike(before, now):
                continue                # a cut that nobody marked
            before, there = in_same_light(before, now), ...
            if self.kind == MOVEMENT_STEADY:
                before, there, together = held_still(before, now, landmarks(now))
                if not together:
                    continue            # the camera can't be told from what it shows
            changed = np.zeros(now.shape[:2], np.float32)
            changed[there] = _apart(before, now, there)[there]
            self._heat = changed if self._heat is None else self._heat + changed
            self._count += 1
        if frame in self._needed:
            self._waiting[frame] = now

    def result(self):
        """A :class:`Made`, or None if no frame could be read."""
        if self.kind in MAPS:
            if self._ground is None:
                return None
            heat = np.zeros((1, 1), np.float32) if self._heat is None \
                else self._heat / (255 * self._count)
            return Made(self.kind, self._ground, heat, self._count)
        if self._sum is None:
            return None
        if self.kind == AVERAGE:
            return Made(self.kind, np.uint8(np.rint(self._sum / self._count)), None, self._count)
        if self.kind == DIFFERENCE and self._count < 2 and self.end - self.start > 1:
            return None
        picture = np.zeros_like(self._sum) if self.kind == DIFFERENCE and self._count < 2 \
            else self._sum
        return Made(self.kind, picture, None, self._count)


def _apart(before, now, there):
    """How much two pictures differ in each place, 0 to 255, without the grain.

    Grain differs everywhere, so a usual difference says nothing.  But when the camera
    moves over many details everything differs too, and that isn't grain.
    """
    apart = cv2.absdiff(before, now).max(axis=2)
    grain = min(2 * float(np.median(apart[there])), _GRAIN)
    return np.float32(cv2.subtract(apart, grain))


@dataclass(frozen=True)
class Made:
    """*heat* is 0 to 1 for each place: the average change in a twelfth of a second."""

    kind: str
    picture: np.ndarray
    heat: np.ndarray | None = None
    looked_at: int = 0          # frames, or pairs of frames

    def strongest(self):
        """The change of the liveliest places, without the odd single pixel."""
        return 0.0 if self.heat is None else float(np.percentile(self.heat, 99.5))

    def painted(self, top=None):
        """RGB for the screen; *top* is the change that gets the brightest colour."""
        if self.heat is None:
            return self.picture
        return heated(self.picture, self.heat, top or scale_end([self.strongest()]))


def make(read, kind, start, end, fps, cuts=(), most=QUICK, width=None,
         progress=lambda done, total: None):
    """All at once: ``read(frame)`` gives a picture or None."""
    making = Making(kind, start, end, fps, cuts, most, width)
    for index, frame in enumerate(making.frames):
        progress(index, len(making.frames))
        making.take(frame, read(frame))
    return making.result()


# -- colours for a map ---------------------------------------------------------------------

def scale_end(strongest):
    """One round end for the scale of several maps, so that their colours can be compared.

    One in five may go beyond it: a single dissolve would leave all others without colour.
    """
    known = [value for value in strongest if value > 0]
    if not known:
        return 0.01
    most = float(np.percentile(known, _WITHIN, method="higher"))
    power = 10.0 ** math.floor(math.log10(most))
    end = next((step * power for step in _STEPS if step * power >= most * 0.999), 10 * power)
    return min(max(end, 0.01), 1.0)


_COLORS = cv2.applyColorMap(np.arange(256, dtype=np.uint8), cv2.COLORMAP_INFERNO)[:, 0, ::-1]
_CLEAR = 0.3                    # of the scale: from here on the still doesn't show through


def heated(still, heat, top):
    """The colours of *heat* over a dark, grey copy of *still*."""
    height, width = still.shape[:2]
    share = np.clip(cv2.resize(heat, (width, height), interpolation=cv2.INTER_LINEAR) / top, 0, 1)
    colors = _COLORS[np.uint8(np.rint(255 * share))]
    cover = np.clip(share / _CLEAR, 0, 1)
    cover = (cover * cover * (3 - 2 * cover))[..., None]
    grey = cv2.cvtColor(still, cv2.COLOR_RGB2GRAY)[..., None] * 0.45
    return np.uint8(np.rint(grey * (1 - cover) + colors * cover))


def scale_colors(count=64):
    """The colours of a scale from nothing to its end, as RGB."""
    grey = np.full((1, count, 3), 128, np.uint8)
    return heated(grey, np.linspace(0, 1, count, dtype=np.float32)[None], 1.0)[0]


# -- putting them in order --------------------------------------------------------------------

TIME, LENGTH, NAME, HUE = "time", "length", "name", "hue"


def measures(names):
    """``name -> (title, unit)`` of all that sections can be sorted by.

    *names* are the values that are known of at least one film.
    """
    result = {TIME: (tr("Order in the film"), ""), LENGTH: (tr("Length"), "s"),
              NAME: (tr("Word or label"), "")}
    if "green_red" in names and "blue_yellow" in names:
        result[HUE] = (tr("Hue of the average colour"), "°")
    result |= {name: (feature.label, feature.unit) for name, feature in MEASURES.items()
               if name in names}
    return result


def values(project, spans, series, measure, names=()):
    """What each ``(source id, start, end)`` has of a measure; None where it isn't known.

    *series* is film -> name -> one value per frame, *names* the words of the sections.
    """
    if measure == TIME:
        films = {source: number for number, source in enumerate(project.sources)}
        return [(films[source], start, end) for source, start, end in spans]
    if measure == LENGTH:
        return [seconds(end - start, project.sources[source].fps) for source, start, end in spans]
    if measure == NAME:
        return [name.casefold() or None for name in names]
    if measure == HUE:
        return [_hue(*means(series, ("green_red", "blue_yellow"), *span).values())
                for span in spans]
    return [means(series, (measure,), *span)[measure] for span in spans]


def _hue(green_red, blue_yellow):
    """The angle in CIELAB: 0 is red, 90 yellow, 180 green, 270 blue.  Grey has none."""
    if green_red is None or blue_yellow is None:
        return None
    if math.hypot(green_red, blue_yellow) < _COLORFUL:
        return None
    return math.degrees(math.atan2(blue_yellow, green_red)) % 360


def in_order(found, falling=False):
    """The places of *found* sorted by value.  What isn't known comes last, either way."""
    known = [place for place, value in enumerate(found) if value is not None]
    known.sort(key=found.__getitem__, reverse=falling)
    return known + [place for place, value in enumerate(found) if value is None]


def said(value, unit, short=False):
    """A value for under a picture.  Units that are only a range, as "0 to 1", aren't said.

    *short* is for a sheet, where the heading says the rest.
    """
    text = number(value, 3)
    if text == NOT_KNOWN or unit not in ("s", "°", "% of width/s"):
        return text
    return f"{text} {unit[:1] if short else unit_name(unit)}"


def percent(share):
    """The end of a scale of movement, for example ``5 %``."""
    return f"{100 * share:.3g} %"


def shared_end(share):
    """The end of a common scale in words: some pictures can go beyond it."""
    return tr("{percent} or more", percent=percent(share))
