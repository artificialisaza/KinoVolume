"""Statistics of shots, as film studies uses them.

The standard deviation is that of the population, not of a sample: the shots of a
film are all there are.  Quartiles interpolate linearly, as R and NumPy do.
"""

from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from lab import LabError
from lab.shots import is_partial
from lab.units import frame_rate
from utils.language import tr

METHOD = "shot_statistics/1"


@dataclass(frozen=True)
class Stats:
    """Lengths in seconds.  None where there are too few shots to say."""

    count: int
    total: float
    asl: float | None = None            # average shot length
    msl: float | None = None            # median
    sd: float | None = None
    shortest: float | None = None
    longest: float | None = None
    spread: float | None = None         # longest - shortest
    quartile_1: float | None = None
    quartile_3: float | None = None
    variation: float | None = None      # sd / asl, so that films of any speed compare
    per_minute: float | None = None     # each shot counts with the cut that begins it


def describe(lengths):
    """The statistics of some lengths in seconds."""
    lengths = np.asarray(list(lengths), np.float64)
    if not len(lengths):
        return Stats(0, 0.0)
    if lengths.min() <= 0:
        raise LabError(tr("A shot has a length above zero"))
    mean, sd, total = lengths.mean(), lengths.std(), lengths.sum()
    q1, median, q3 = np.percentile(lengths, (25, 50, 75))
    return Stats(*(value if isinstance(value, int) else float(value) for value in (
        len(lengths), total, mean, median, sd, lengths.min(), lengths.max(),
        np.ptp(lengths), q1, q3, sd / mean, 60 * len(lengths) / total)))


@dataclass(frozen=True)
class Selection:
    """The shots of a section, and those whose length it doesn't show."""

    shots: tuple
    left_out: tuple = ()


def select(project, source_id, start=0, end=None, with_partial=False):
    """The shots of a film, or between two frames.

    One that the section cuts off, or whose beginning or end wasn't analysed, is left
    out: its length would be too short.  *with_partial* takes them in all the same,
    with their whole known length.
    """
    end = project.sources[source_id].frame_count if end is None else end
    inside, cut_off = [], []
    for shot in project.in_source("shots", source_id):
        if shot.end > start and shot.start < end:
            whole = shot.start >= start and shot.end <= end and not is_partial(project, shot)
            (inside if whole or with_partial else cut_off).append(shot)
    return Selection(tuple(inside), tuple(cut_off))


def lengths(project, items):
    """The lengths in seconds of shots or other sections, from any film."""
    return [float((item.end - item.start) / project.sources[item.source].fps) for item in items]


@dataclass(frozen=True)
class Difference:
    """The second selection compared with the first."""

    asl: float                          # seconds
    asl_percent: float
    msl: float
    variation: float


def difference(first, second):
    """How a selection's :class:`Stats` differ from another's; None if one is empty.

    It describes these shots.  It doesn't say whether the difference is chance.
    """
    if not first.count or not second.count:
        return None
    return Difference(second.asl - first.asl, 100 * (second.asl / first.asl - 1),
                      second.msl - first.msl, second.variation - first.variation)


# -- rhythm -------------------------------------------------------------------------


def moving_average(values, window):
    """The average of *window* neighbours around each value; fewer at both ends."""
    if window < 1 or window % 2 == 0:
        raise LabError(tr("The window of a moving average is an odd number"))
    values = np.asarray(values, np.float64)
    sums = np.concatenate(([0.0], np.cumsum(values)))
    places = np.arange(len(values))
    first = np.maximum(places - window // 2, 0)
    last = np.minimum(places + window // 2 + 1, len(values))
    return (sums[last] - sums[first]) / (last - first)


@dataclass(frozen=True)
class Trend:
    """A polynomial through the lengths; *fit* is R², from 0 to 1."""

    curve: object
    degree: int
    fit: float

    def __call__(self, places):
        return self.curve(np.asarray(places, np.float64))


def trend(places, values, degree=3):
    """The polynomial that comes closest to *values*, as in Cinemetrics' graphs."""
    places, values = np.asarray(places, np.float64), np.asarray(values, np.float64)
    if degree < 1:
        raise LabError(tr("The degree of a trend is at least 1"))
    if len(places) <= degree or np.ptp(places) == 0:
        raise LabError(tr("A trend of degree {degree} needs at least {value} shots", degree=degree,
                          value=degree + 1))
    curve = np.polynomial.Polynomial.fit(places, values, degree)
    around = ((values - values.mean()) ** 2).sum()
    left = ((values - curve(places)) ** 2).sum()
    return Trend(curve, degree, float(1 - left / around) if around > 0 else 1.0)


# -- films of different length ------------------------------------------------------


@dataclass(frozen=True)
class Part:
    """One of the equal parts of a film: its shots, counted with fractions."""

    start: float                        # seconds
    end: float
    shots: float
    asl: float | None                   # None: no shot is known here


def equal_parts(shots, number, fps, start, end):
    """The ASL in each of *number* equal parts of the section from *start* to *end*.

    A shot that crosses a border counts in both parts, with the share of it that lies
    in each.  So films of any length can be laid over each other.
    """
    if number < 1 or end <= start:
        raise LabError(tr("There must be at least one part, and a section to divide"))
    fps, result = frame_rate(fps), []
    for index in range(number):
        first = start + Fraction((end - start) * index, number)
        last = start + Fraction((end - start) * (index + 1), number)
        count = time = Fraction(0)
        for shot in shots:
            shared = min(last, shot.end) - max(first, shot.start)
            if shared > 0:
                count += Fraction(shared) / (shot.end - shot.start)
                time += shared
        result.append(Part(float(first / fps), float(last / fps), float(count),
                           float(time / count / fps) if count else None))
    return result
