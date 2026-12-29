"""Where a film has speech and where it has music, found by a program and marked so.

YAMNet, a small network of Google, says for each half second how much it sounds like each of
521 things.  Here its scores become sections of two tracks: one word may be spoken over music.
Sections that a person made, changed or confirmed always stay.

No model here: ``processing.speech_finder`` runs it and hands over the scores.
"""

from dataclasses import dataclass

import numpy as np

from lab import coding
from lab.model import Category
from utils.language import tr

STEP, LENGTH = 0.48, 0.96       # seconds from one score to the next, and that each one hears
METHOD = "yamnet/1"

#: How high a score has to be; lower ones find more, also what isn't there
SENSITIVITY = {"few": 0.5, "normal": 0.3, "many": 0.15}

_GAP = 1.5                      # seconds: shorter pauses don't divide a section
_SHORTEST = 1.0                 # seconds: shorter ones are most often mistakes


@dataclass(frozen=True)
class Kind:
    """One of the two.  *classes* are those of the model that mean it."""

    name: str
    color: str
    classes: tuple

    @property
    def tag(self):
        """Finds its track again, whatever people call it."""
        return f"found:{self.name}"


KINDS = {
    "speech": Kind("speech", "#56b4e9", (0, 1, 2, 3, 6, 9, 10, 12)),
    "music": Kind("music", "#cc79a7", tuple(range(132, 277))),
}
TITLES = {"speech": tr("Speech"), "music": tr("Music")}


def columns(scores):
    """What is needed of the 521 scores: one column per kind, the best of its classes."""
    return np.stack([scores[:, list(kind.classes)].max(axis=1) for kind in KINDS.values()],
                    axis=1).astype(np.float32)


def stretches(scores, source, sensitivity="normal"):
    """Kind -> ``[(start, end, how sure)]`` in frames, from what :func:`columns` gave."""
    high = SENSITIVITY[sensitivity]
    fps, count = float(source.fps), source.frame_count
    found = {}
    for name, values in zip(KINDS, scores.T):
        found[name] = []
        for first, last in _above(values, high):
            # A score hears nearly a second; what it says holds for its middle
            start = 0 if first == 0 else (first + 0.5) * STEP
            end = (last + 0.5) * STEP + (LENGTH if last == len(values) else 0)
            start, end = round(start * fps), min(count, round(end * fps))
            if end > start:
                found[name].append((start, end, float(np.clip(values[first:last].mean(), 0, 1))))
    return found


def _above(values, high):
    """Runs of scores: they begin at *high* and last until half of it, without short pauses."""
    runs = []
    for first, last in _runs(values >= high / 2):
        if values[first:last].max() >= high:
            if runs and (first - runs[-1][1]) * STEP < _GAP:
                runs[-1][1] = last
            else:
                runs.append([first, last])
    return [run for run in runs if (run[1] - run[0]) * STEP >= _SHORTEST]


def _runs(on):
    edges = np.flatnonzero(np.diff(np.concatenate([[False], on, [False]]).astype(np.int8)))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def put(history, source_id, scores, names=tuple(KINDS), sensitivity="normal"):
    """Make sections of the scores; one step to undo.  Returns kind -> how many there are now.

    Earlier ones that nobody has confirmed are replaced.
    """
    found = stretches(scores, history.project.sources[source_id], sensitivity)
    made = {}
    with history.group(tr("Find speech and music")):
        for name in names:
            track, word = _track_for(history, KINDS[name], TITLES[name], bool(found[name]))
            made[name] = 0 if track is None else coding.put_found(history, track, source_id, [
                (start, end, word, sure) for start, end, sure in found[name]])
    return made


def _track_for(history, kind, title, is_needed=True):
    """The track of a kind and its word; both are made if *is_needed* and they aren't there."""
    project = history.project
    track = next((entry for entry in project.tracks.values() if kind.tag in entry.tags), None)
    if track is not None and track.categories:
        return track.id, track.categories[0]
    if not is_needed:
        return None, None
    if track is None:
        track = coding.add_track(history, title)
        history.change(track.id, tags=(kind.tag,), note=tr(
            "Found by YAMNet, a program that listens. Check what matters."))
    word = Category(name=title, color=kind.color, key=coding.free_key(project, track.id))
    history.add(word)
    history.change(track.id, categories=(word.id,))
    return track.id, word.id
