"""Numbers of groups side by side, and how to lay sections of films next to each other.

Films differ in size and speed, so only seconds and shares are compared, never frames.
"""

from dataclasses import dataclass

import numpy as np

from lab import LabError
from lab.measure import covered
from lab.sound import HEARD, MEASURES
from lab.stats import describe
from lab.units import percent, seconds
from utils.language import tr

_FEATURES = ("brightness", "contrast", "colorfulness", "green_red", "blue_yellow", "edges",
             "change_brightness", "motion", *HEARD)


@dataclass(frozen=True)
class Numbers:
    """What is known about some sections, of one film or of all.

    *time* counts frames that lie in several sections once; *stats* has the lengths of
    the sections themselves.  *means* are weighted by time: feature -> value or None.
    """

    sections: int
    films: int
    time: float
    share: float | None         # % of the films that have a section
    stats: object
    means: dict


def spans_of(project, group):
    """``(source id, start, end)`` for each section of a group."""
    return [(member.source, *project.span_of(member)) for member in group.members]


def numbers(project, spans, features=None):
    """The :class:`Numbers` of some ``(source id, start, end)``.

    *features* is source id -> name -> one value per frame, as for the tables.
    """
    by_film = {}
    for source, start, end in spans:
        by_film.setdefault(source, []).append((start, end))
    time = sum(seconds(covered(parts), project.sources[source].fps)
               for source, parts in by_film.items())
    whole = sum(seconds(project.sources[source].frame_count, project.sources[source].fps)
                for source in by_film)
    lengths = [seconds(end - start, project.sources[source].fps) for source, start, end in spans]
    return Numbers(len(spans), len(by_film), time, percent(time, whole) if whole else None,
                   describe(lengths), _means(project, by_film, features or {}))


def _means(project, by_film, features):
    result = {}
    for name in _FEATURES:
        total = weight = 0.0
        for source, parts in by_film.items():
            values = features.get(source, {}).get(name)
            if values is None:
                continue
            inside = np.zeros(len(values), bool)
            for start, end in parts:
                inside[start:end] = True
            known = np.asarray(values, np.float64)[inside]
            known = known[~np.isnan(known)]
            frame = 1 / float(project.sources[source].fps)      # so that films weigh by time
            total += known.sum() * frame
            weight += len(known) * frame
        result[name] = float(total / weight) if weight else None
    return result


def per_film(project, group, features=None):
    """``(source, Numbers)`` for each film with a section of the group."""
    spans = spans_of(project, group)
    return [(source, numbers(project, [span for span in spans if span[0] == source.id], features))
            for source in project.sources.values() if any(span[0] == source.id for span in spans)]


@dataclass(frozen=True)
class Row:
    """One number of two groups.  None: not known, or it makes no sense."""

    name: str
    unit: str
    first: float | None
    second: float | None
    difference: float | None
    ratio: float | None


_SHOT_ROWS = ((tr("ASL (mean length)"), "s", "asl"), (tr("MSL (median length)"), "s", "msl"),
              (tr("SD of all these"), "s", "sd"), (tr("Shortest"), "s", "shortest"),
              (tr("Longest"), "s", "longest"), (tr("Variation (SD / ASL)"), "", "variation"),
              (tr("Sections per minute"), "/min", "per_minute"))
# Their zero isn't nothing: it is grey, or the loudest there can be
_NO_RATIO = ("green_red", "blue_yellow", "loudness")


def rows(first, second=None):
    """Two :class:`Numbers` as a table: the second minus and divided by the first."""
    def value(entry, get):
        return None if entry is None else get(entry)

    result = [_row(tr("Sections"), "", value(first, lambda n: n.sections),
                   value(second, lambda n: n.sections)),
              _row(tr("Films"), "", value(first, lambda n: n.films),
                   value(second, lambda n: n.films),
                   False),
              _row(tr("Total time"), "s", value(first, lambda n: n.time),
                   value(second, lambda n: n.time)),
              _row(tr("Share of these films"), "%", value(first, lambda n: n.share),
                   value(second, lambda n: n.share))]
    for title, unit, name in _SHOT_ROWS:
        result.append(_row(title, unit, value(first, lambda n: getattr(n.stats, name)),
                           value(second, lambda n: getattr(n.stats, name))))
    for name in _FEATURES:
        pair = value(first, lambda n: n.means[name]), value(second, lambda n: n.means[name])
        if pair != (None, None):
            result.append(_row(MEASURES[name].label, MEASURES[name].unit, *pair,
                               name not in _NO_RATIO))
    return result


def _row(name, unit, first, second, with_ratio=True):
    both = first is not None and second is not None
    return Row(name, unit, first, second, second - first if both else None,
               second / first if both and with_ratio and first else None)


# -- laying sections beside each other ------------------------------------------------

ALIGNMENTS = {"time": tr("Real time in the film"), "start": tr("Same start"),
              "length": tr("Same length (%)")}


@dataclass(frozen=True)
class Placed:
    """A section on a common scale, from *start* to *end* of 0 to 1."""

    source: str
    first: int
    last: int
    start: float
    end: float


def aligned(project, spans, alignment="start"):
    """Sections on one scale, and what that scale is: ``(placed, length, unit)``.

    *length* is the number of seconds, or 100 %, between 0 and 1.
    """
    if alignment not in ALIGNMENTS:
        raise LabError(tr("“{alignment}” isn't a way to align", alignment=alignment))
    if not spans:
        return [], 0.0, "s"
    times = [(seconds(start, project.sources[source].fps), seconds(end, project.sources[source].fps))
             for source, start, end in spans]
    if alignment == "length":
        return [Placed(*span, 0.0, 1.0) for span in spans], 100.0, "%"
    if alignment == "time":
        whole = max(seconds(project.sources[source].frame_count, project.sources[source].fps)
                    for source, _, _ in spans)
        return ([Placed(*span, start / whole, end / whole)
                 for span, (start, end) in zip(spans, times)], whole, "s")
    longest = max(end - start for start, end in times)
    return ([Placed(*span, 0.0, (end - start) / longest) for span, (start, end)
             in zip(spans, times)], longest, "s")


def box_sizes(project, spans, equal="scale", height=1.0, longest=3.0):
    """Width, height and depth to draw sections with, as volumes side by side.

    With an equal "scale" one second is as deep in all of them, whatever the frame rate;
    the longest is *longest* deep.  With an equal "size" all are.
    """
    lengths = [seconds(end - start, project.sources[source].fps) for source, start, end in spans]
    most = max(lengths, default=1.0)
    result = []
    for (source, _, _), length in zip(spans, lengths):
        film = project.sources[source]
        width = height * film.width * float(film.pixel_aspect) / film.height
        result.append((width, height, longest * (length / most if equal == "scale" else 1.0)))
    return result
