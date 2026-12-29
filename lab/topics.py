"""Topics: what is found in several films under one name.

A topic is a group, a word of a track, or a label that was written on anything.  Taken by
name, a word and a label that are written alike are the same topic.  Subtitles are what is
said, not names, so they are none.
"""

from collections import namedtuple
from dataclasses import dataclass

from lab.coding import PALETTE, SUBTITLES
from lab.units import seconds

NAMES, GROUPS, LABELS = "names", "groups", "labels"
IN_ORDER, EVERY = "order", "every"

Stretch = namedtuple("Stretch", "source start end item")


@dataclass(frozen=True)
class Topic:
    """*stretches* are sorted by film, in the order of the project, and by time."""

    id: str
    name: str
    color: str
    code: str                           # short, for narrow sections
    stretches: tuple

    def in_source(self, source_id):
        return [entry for entry in self.stretches if entry.source == source_id]

    def sources(self):
        """The ids of the films that have it, in their order."""
        return list(dict.fromkeys(entry.source for entry in self.stretches))


@dataclass(frozen=True)
class Totals:
    """How much of a topic there is in one film.  What overlaps is counted once."""

    count: int
    time: float                         # seconds
    share: float                        # of the film, 0 to 1
    mean: float | None                  # seconds of one stretch


def plain(name):
    """How names are compared: "Door " and "door" are the same."""
    return " ".join(name.split()).casefold()


def topics(project, key=NAMES, groups=None):
    """The topics of a project that are used at least once.

    *key*: ``NAMES`` for groups, words and labels together, ``GROUPS``, ``LABELS`` or the id
    of a track.  *groups*: ids of the only groups to take, or None.
    """
    result = []
    if key in (NAMES, GROUPS):
        for group in project.groups.values():
            if not groups or group.id in groups:
                result.append(_topic(project, group.id, group.name, group.color, group.code, [
                    Stretch(member.source, *project.span_of(member), member.ref)
                    for member in group.members]))
    if key == LABELS or key == NAMES and not groups:
        result += _by_name(project, with_words=key == NAMES)
    if key in project.tracks:
        for word_id in project.tracks[key].categories:
            word = project.categories[word_id]
            result.append(_topic(project, word.id, word.name, word.color, word.name, [
                _stretch(item) for item in project.annotations.values()
                if item.track == key and item.category == word_id]))
    return [topic for topic in result if topic.stretches]


def _by_name(project, with_words):
    """Everything that has a word or a label, collected under its name."""
    names, colors, found = {}, {}, {}

    def put(name, color, item):
        key = plain(name)
        if not key:
            return
        names.setdefault(key, " ".join(name.split()))
        if color:
            colors.setdefault(key, color)
        found.setdefault(key, {})[item.id] = _stretch(item)
    if with_words:
        for item in project.annotations.values():
            word = project.categories.get(item.category)
            if word is not None:
                put(word.name, word.color, item)
    said = {track.id for track in project.tracks.values() if SUBTITLES in track.tags}
    for items in (project.annotations, project.measurements, project.shots):
        for item in items.values():
            if item.end > item.start and getattr(item, "track", "") not in said:
                put(item.label, "", item)
    result = []
    for place, (key, stretches) in enumerate(found.items()):
        # A label has no colour of its own: it gets one by its place, the same in all films
        color = colors.get(key) or PALETTE[place % len(PALETTE)]
        result.append(_topic(project, f"name:{key}", names[key], color, names[key],
                             stretches.values()))
    return result


def _stretch(item):
    return Stretch(item.source, item.start, item.end, item.id)


def _topic(project, topic_id, name, color, code, stretches):
    order = {source_id: place for place, source_id in enumerate(project.sources)}
    return Topic(topic_id, name, color, code or name, tuple(sorted(
        stretches, key=lambda entry: (order[entry.source], entry.start, entry.end))))


def covered(spans):
    """How many frames these ``(start, end)`` have together, each frame once."""
    total, last = 0, None
    for start, end in sorted(spans):
        start = start if last is None else max(start, last)
        if end > start:
            total += end - start
            last = end
    return total


def totals(project, topic, source_id):
    """The :class:`Totals` of a topic in one film."""
    source, found = project.sources[source_id], topic.in_source(source_id)
    frames = covered([(entry.start, entry.end) for entry in found])
    lengths = [float(seconds(entry.end - entry.start, source.fps)) for entry in found]
    return Totals(len(found), float(seconds(frames, source.fps)), frames / source.frame_count,
                  sum(lengths) / len(lengths) if lengths else None)


def links(topic, how=IN_ORDER):
    """Pairs of stretches to connect, each from a film to the next one that has the topic."""
    films = [topic.in_source(source_id) for source_id in topic.sources()]
    result = []
    for here, there in zip(films, films[1:]):
        result += (zip(here, there) if how == IN_ORDER else
                   ((first, second) for first in here for second in there))
    return result
