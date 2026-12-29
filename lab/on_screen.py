"""What a film shows: faces, how near people are, people, animals and vehicles.

Networks look at two pictures of each second: YuNet finds faces and NanoDet people; YOLOX, a
larger one, animals and vehicles.  Here what they saw becomes sections of five tracks, marked
as found by a program.  Sections that a person made, changed or confirmed always stay.

No model here: ``processing.picture_finder`` runs them and hands over one row per picture.
"""

from dataclasses import dataclass

import numpy as np

from lab import coding
from utils.language import tr

STEP = 0.5                      # seconds from one picture that is looked at to the next
METHOD, THINGS_METHOD = "yunet-nanodet/1", "yolox-s/1"
KEPT = 5                        # faces and people of a picture that are remembered
WIDTH = 1 + 4 * KEPT            # columns of a row, see `row`

#: How high a score has to be, for faces, people, vehicles and animals
SENSITIVITY = {"few": (0.8, 0.5, 0.65, 0.85), "normal": (0.7, 0.4, 0.5, 0.75),
               "many": (0.55, 0.3, 0.35, 0.6)}
_LASTS = 0.75                   # of the score: what is there stays until it falls below this

_GAP = 3                        # pictures: who looks away for a moment hasn't left
CLOSE, MEDIUM = 0.3, 0.1        # height of a face in parts of the picture's height
_NEAR = 0.45                    # the same for the width of a person without a visible face
_FACES, _PEOPLE = 0.25, 0.5     # part of a shot that they have to be in to say how near it is

_NOTE = tr("Found by {names} in two pictures of each second. Check what matters.")


@dataclass(frozen=True)
class Kind:
    """One track.  *words*: ``[(name inside, title, colour)]``."""

    name: str
    title: str
    words: tuple

    @property
    def tag(self):
        """Finds its track again, whatever people call it."""
        return f"found:{self.name}"


PEOPLE = {kind.name: kind for kind in (
    Kind("faces", tr("Faces"), (("one", tr("One face"), "#f0e442"),
                                ("two", tr("Two faces"), "#e69f00"),
                                ("more", tr("Three or more"), "#e8743b"))),
    Kind("scale", tr("Shot scale"), (("close", tr("Close-up"), "#e8743b"),
                                     ("medium", tr("Medium", sense="shot"), "#8c7ae6"),
                                     ("long", tr("Long"), "#4f8fd0"))),
    Kind("people", tr("People"), (("people", tr("People"), "#1fbf92"),)),
)}
THINGS = {kind.name: kind for kind in (
    Kind("animals", tr("Animals"), (("animals", tr("Animals"), "#b98252"),)),
    Kind("vehicles", tr("Vehicles"), (("vehicles", tr("Vehicles"), "#6fd3d0"),)),
)}


def row(frame, faces, people):
    """What is remembered of a picture for faces and people.

    *faces* are ``(score, height)`` and *people* ``(score, width)``, in parts of the picture's
    height.  A row for things is the frame, the best score of a vehicle and that of an animal.
    """
    values = np.zeros(WIDTH, np.float32)
    values[0] = frame
    for first, found in ((1, faces), (1 + 2 * KEPT, people)):
        for index, pair in enumerate(sorted(found, reverse=True)[:KEPT]):
            values[first + 2 * index:first + 2 * index + 2] = pair
    return values


class _Looks:
    """The frames that were looked at, with the shots they belong to."""

    def __init__(self, rows, source, spans):
        self.frames = rows[:, 0].astype(np.int64)
        cuts = np.asarray(sorted(start for start, _ in spans if start), int)
        self.starts, self.ends = self._reach(source.frame_count, cuts)

    def _reach(self, count, cuts):
        """The frames that each row speaks for, and the first row of each shot.

        It is as far as half way to the next one, but never over a cut.
        """
        frames = self.frames
        middle = (frames[:-1] + frames[1:] + 1) // 2
        first = np.searchsorted(cuts, frames[:-1], side="right")
        last = np.searchsorted(cuts, frames[1:], side="right")
        is_cut = last > first
        ends, starts = middle.copy(), middle.copy()
        ends[is_cut], starts[is_cut] = cuts[first[is_cut]], cuts[last[is_cut] - 1]
        edges = [0, *(np.flatnonzero(is_cut) + 1).tolist(), len(frames)]
        self.shots = list(zip(edges[:-1], edges[1:]))
        return np.concatenate([[0], starts]), np.concatenate([ends, [count]])

    def on(self, scores, high):
        """Where something is.  It is judged in each shot by itself."""
        found = np.zeros(len(scores), bool)
        for first, last in self.shots:
            runs = []
            for start, end in _runs(scores[first:last] >= high * _LASTS):
                if scores[first + start:first + end].max() < high:
                    continue
                if runs and start - runs[-1][1] < _GAP:
                    runs[-1][1] = end
                else:
                    runs.append([start, end])
            for start, end in runs:
                # One picture alone is most often a mistake, unless the shot has no other
                if end - start > 1 or last - first == 1:
                    found[first + start:first + end] = True
        return found

    def sections(self, words, scores):
        """``[(start, end, word, how sure)]`` of a word per row, "" for none."""
        words = np.asarray(words, dtype=object)
        edges = np.flatnonzero(words[1:] != words[:-1]) + 1
        edges = [0, *edges.tolist(), len(words)]
        return [(int(self.starts[first]), int(self.ends[last - 1]), words[first],
                 float(np.clip(scores[first:last].mean(), 0, 1)))
                for first, last in zip(edges[:-1], edges[1:]) if words[first]]


def stretches(rows, source, spans=(), sensitivity="normal"):
    """Kind of ``PEOPLE`` -> ``[(start, end, word, how sure)]`` in frames.

    *spans* are the ``(start, end)`` of the shots; without them there is no shot scale.
    """
    if not len(rows):
        return {name: [] for name in PEOPLE}
    seen = _Looks(rows, source, spans)
    faces = rows[:, 1:1 + 2 * KEPT].reshape(-1, KEPT, 2)
    people = rows[:, 1 + 2 * KEPT:].reshape(-1, KEPT, 2)
    face, person = SENSITIVITY[sensitivity][:2]
    best_face, best_person = faces[:, 0, 0], people[:, 0, 0]
    with_face = seen.on(best_face, face)
    # Who has a face is a person, also if NanoDet didn't see one
    with_person = seen.on(best_person, person) | with_face
    return {
        "faces": seen.sections(_counted(seen, faces, with_face, face), best_face),
        "scale": _scales(seen, spans, (faces, with_face, _largest(faces, face)),
                         (people, with_person, _largest(people, person))),
        "people": seen.sections(np.where(with_person, "people", ""),
                                np.maximum(best_person, best_face * with_face))}


def stretches_of_things(rows, source, spans=(), sensitivity="normal"):
    """The same for ``THINGS``."""
    if not len(rows):
        return {name: [] for name in THINGS}
    seen = _Looks(rows, source, spans)
    vehicle, animal = SENSITIVITY[sensitivity][2:]
    return {name: seen.sections(np.where(seen.on(scores, high), name, ""), scores)
            for name, scores, high in (("animals", rows[:, 2], animal),
                                       ("vehicles", rows[:, 1], vehicle))}


def _counted(seen, faces, there, high):
    """How many faces each row has, as a word; a number of one row alone joins its neighbour."""
    names = ("", *(name for name, _, _ in PEOPLE["faces"].words))
    numbers = np.clip((faces[:, :, 0] >= high).sum(axis=1), 1, 3) * there
    for first, last in seen.shots:
        for start, end in _runs(there[first:last]):
            part = numbers[first + start:first + end]
            edges = [0, *(np.flatnonzero(np.diff(part)) + 1).tolist(), len(part)]
            for begin, stop in zip(edges[:-1], edges[1:]):
                if stop - begin == 1 and len(part) > 2:
                    part[begin] = part[begin - 1] if begin else part[stop]
    return [names[number] for number in numbers]


def _scales(seen, spans, faces, people):
    """One word per shot, from the largest face or, without one, from the widest person.

    *faces* and *people*: what was seen, in which rows it counts and the largest size in each.
    """
    found = []
    for start, end in spans:
        first, last = np.searchsorted(seen.frames, (start, end))
        for (scores, there, size), least, limits in (
                (faces, _FACES, (("close", CLOSE), ("medium", MEDIUM), ("long", 0))),
                (people, _PEOPLE, (("medium", _NEAR), ("long", 0)))):
            rows = first + np.flatnonzero(there[first:last] & (size[first:last] > 0))
            if len(rows) and len(rows) >= least * (last - first):
                near = np.median(size[rows])
                word = next(word for word, limit in limits if near >= limit)
                found.append((start, end, word, float(np.clip(scores[rows, 0, 0].mean(), 0, 1))))
                break
    return found


def _largest(found, high):
    """The largest size among those that are sure enough, 0 without one."""
    return np.where(found[:, :, 0] >= high * _LASTS, found[:, :, 1], 0).max(axis=1)


def _runs(on):
    edges = np.flatnonzero(np.diff(np.concatenate([[False], on, [False]]).astype(np.int8)))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def put(history, source_id, rows, names=tuple(PEOPLE), sensitivity="normal"):
    """Make sections of faces and people; one step to undo.  Returns kind -> how many there are.

    Earlier ones that nobody has confirmed are replaced.
    """
    return _put(history, source_id, stretches, rows, names, sensitivity, PEOPLE,
                tr("YuNet and NanoDet"))


def put_things(history, source_id, rows, names=tuple(THINGS), sensitivity="normal"):
    """The same for things."""
    return _put(history, source_id, stretches_of_things, rows, names, sensitivity, THINGS,
                "YOLOX")


def _put(history, source_id, find, rows, names, sensitivity, kinds, by):
    project = history.project
    spans = [(shot.start, shot.end) for shot in project.in_source("shots", source_id)]
    found = find(rows, project.sources[source_id], spans, sensitivity)
    made = {}
    with history.group(tr("Find faces, people and things")):
        for name in names:
            kind = kinds[name]
            track, words = coding.found_track(history, kind.tag, kind.title,
                                              _NOTE.format(names=by), kind.words,
                                              bool(found[name]))
            made[name] = 0 if track is None else coding.put_found(history, track, source_id, [
                (start, end, words[word], sure) for start, end, word, sure in found[name]])
    return made


def has_shots(project, source_id):
    """Whether the shot scale of a film can be found."""
    return bool(project.in_source("shots", source_id))
