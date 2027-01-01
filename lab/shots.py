"""Finding the cuts of a film, and correcting them.

Detection reads the features of :mod:`lab.features`, not the film, so trying another
sensitivity takes no time.  What the researcher corrected is never changed by it.
Dissolves and wipes aren't found: add them by hand.
"""

from bisect import bisect_right
from dataclasses import asdict, dataclass

import numpy as np

from lab import LabError
from lab.model import Shot
from utils.language import tr

METHOD = "shots/3"              # raise the number when the method or a default changes
_SETTING = "detection"          # in the project's analysis settings: film -> record
_NEAR = {"cut": 2, "fade": 12}  # frames within which two finds are the same one
_STRAIGHT = 0.95                # see _join_blends
_DETOUR = 0.9                   # the same for changes that are clearly large enough
_STEP = 0.7
_SAME = 0.1                     # see _repeats
_BEATS, _LESS = 1.4, 0.8        # see _hard_cuts
_NEW_SHOT = {"label": "", "note": "", "tags": ()}


@dataclass(frozen=True)
class Detection:
    """How to look for cuts.  *sensitivity* goes from 0 to 100."""

    sensitivity: float = 50.0
    window: int = 2             # neighbours on each side to compare with
    shortest: int = 4           # frames
    black: float = 0.06         # brightness, and contrast, below which it is black
    ignore_flashes: bool = True

    def __post_init__(self):
        if not 0 <= self.sensitivity <= 100:
            raise LabError(tr("The sensitivity goes from 0 to 100"))
        if self.window < 1 or self.shortest < 1:
            raise LabError(tr("The window and the shortest shot are at least one frame"))

    @property
    def ratio(self):
        """How many times more than its neighbours a cut has to change."""
        return 3.0 * 2 ** ((50 - self.sensitivity) / 25)

    @property
    def least(self):
        """How much of the picture has to change at least, from 0 to 1."""
        return 0.05 * 2 ** ((50 - self.sensitivity) / 25)


@dataclass(frozen=True)
class Found:
    """The first frame of a new shot."""

    frame: int
    transition: str = "cut"
    confidence: float = 1.0


# -- finding ------------------------------------------------------------------------


def find_cuts(features, settings=Detection()):
    """Every cut and fade in the stretches that were analysed, in order of time."""
    change = features.values["change_1"]
    result = []
    for start, end in features.known():
        cuts = _hard_cuts(change, features.values, start, end, settings)
        fades, hidden = _fades(features.values, cuts, start, end, settings)
        cuts = [cut for cut in cuts if not any(a <= cut.frame <= b for a, b in hidden)]
        result += sorted(cuts + fades, key=lambda found: found.frame)
    return result


def _hard_cuts(change, values, start, end, settings):
    scores = np.nan_to_num(change[start:end].astype(np.float64))
    scores[0] = 0.0             # compares with a frame that wasn't analysed
    if settings.ignore_flashes:
        _calm_flashes(scores, values, start, settings)
    as_it_is = scores / np.maximum(_neighbours(scores, settings.window), 1e-3)
    frames = np.flatnonzero(~_repeats(scores))
    scores = scores[frames]
    _join_blends(scores, frames, values, start, settings)
    ratio = scores / np.maximum(_neighbours(scores, settings.window), 1e-3)
    # Without the repeats there is more movement beside a cut.  A cut is still higher than each
    # frame near it, while a movement that begins or goes on is not.
    near = np.lib.stride_tricks.sliding_window_view(
        np.pad(scores, settings.window), 2 * settings.window + 1).copy()
    near[:, settings.window] = 0
    clear = ((as_it_is[frames] >= settings.ratio) & (ratio >= _LESS * settings.ratio)
             & (scores >= _BEATS * near.max(axis=1)))
    found = []
    for place in np.flatnonzero(((ratio >= settings.ratio) | clear) & (scores >= settings.least)):
        index = frames[place]
        if index < settings.shortest and start == 0 or index == 0:
            continue
        # Of cuts that are too close, the clearer one stays
        if found and index - frames[found[-1]] < settings.shortest:
            if scores[place] <= scores[found[-1]]:
                continue
            found.pop()
        found.append(place)
    return [Found(int(start + frames[place]), "cut",
                  float(ratio[place] / (ratio[place] + settings.ratio))) for place in found]


def _neighbours(scores, window):
    """The average change of the frames around each one, without itself."""
    padded = np.pad(scores, window)
    known = np.pad(np.ones_like(scores), window)
    kernel = np.ones(2 * window + 1)
    kernel[window] = 0
    return (np.convolve(padded, kernel, "valid")
            / np.maximum(np.convolve(known, kernel, "valid"), 1))


def _repeats(scores):
    """Which frames only show the one before them again, one or two times.

    Silent films were shot with 16 to 20 frames per second.  To fill 24 or 25, some frames
    are there twice; cartoons often have each drawing two or three times.  Such frames change
    nothing, so next to them every movement would look like a cut.  Something has to move
    around them again and again: a picture that stands still between two cuts isn't a repeat.
    """
    repeats = np.zeros(len(scores), bool)
    for run in (1, 2):
        if len(scores) < run + 2:
            break
        # in each row: four frames before the run, the run, and four after it
        rows = np.lib.stride_tricks.sliding_window_view(np.pad(scores, 3), run + 8)
        least = _SAME * np.minimum(rows[:, 3], rows[:, run + 4])
        around = np.maximum(rows[:, :3].max(axis=1), rows[:, run + 5:].max(axis=1))
        found = 1 + np.flatnonzero((rows[:, 4:run + 4].max(axis=1) < least) & (least <= around))
        for shift in range(run):
            repeats[found + shift] = True
    return repeats


def _calm_flashes(scores, values, start, settings):
    """Take out the two peaks around one or two bright, or missing, frames.

    A flash is there if the picture after it is like the one before it.
    """
    for back in (2, 3):
        across = np.nan_to_num(values[f"change_{back}"][start:start + len(scores)], nan=1.0)
        peaks = np.minimum(scores[:len(scores) - back + 1], scores[back - 1:])
        flash = (peaks >= settings.least) & (across[back - 1:] < peaks / settings.ratio)
        for first in np.flatnonzero(flash):
            scores[first:first + back] = across[first + back - 1]


def _join_blends(scores, frames, values, start, settings):
    """Give a cut that is spread over two or three frames to one of them.

    Films that were converted to another frame rate often have a frame at a cut that
    mixes both shots.  It lies on the straight way from one picture to the other, so its
    changes add up to the change across all of them.  Movement takes detours, and a flash
    comes back.  Each of them also has to stand out, though less than a cut in one step.
    """
    for steps in (3, 2):
        if len(scores) <= steps:
            continue
        # Few places have enough change.  None is added below: only such places are changed
        enough = np.convolve(scores >= settings.least, np.ones(steps, int), "valid") == steps
        for first in np.flatnonzero(enough[1:]) + 1:
            parts = scores[first:first + steps]
            last = frames[first + steps - 1]
            span = last - frames[first] + 1             # a repeat may lie between them
            if parts.min() < settings.least or span > 3:
                continue
            across = np.nan_to_num(values[f"change_{span}"][start + last])
            near = np.concatenate((scores[max(0, first - settings.window):first],
                                   scores[first + steps:][:settings.window]))
            near = near.mean() if near.size else 0.0
            clear = across >= 2 * settings.ratio * near     # then a small detour is all right
            if (across < (_DETOUR if clear else _STRAIGHT) * parts.sum()
                    or parts.min() < _STEP * settings.ratio * near):
                continue
            peak = int(parts.argmax())
            parts[:] = near
            parts[peak] = across


def _fades(values, cuts, start, end, settings):
    """Fades through black, and the stretches whose hard cuts belong to them."""
    dark = ((values["brightness"][start:end] < settings.black)
            & (values["contrast"][start:end] < settings.black))
    edges = np.flatnonzero(np.diff(np.concatenate(([False], dark, [False])).astype(np.int8)))
    frames = [cut.frame for cut in cuts]
    found, hidden = [], []
    for first, last in zip(edges[::2] + start, edges[1::2] + start):
        if first == start or last == end:       # comes out of black, or ends in it
            continue
        cut_in = any(abs(frame - first) <= 1 for frame in frames)
        cut_out = any(abs(frame - last) <= 1 for frame in frames)
        if cut_in and cut_out:                  # black between two cuts is no fade
            continue
        place = last if cut_out else first if cut_in else (first + last) // 2
        found.append(Found(int(place), "fade", 1.0))
        hidden.append((first - 1, last + 1))
    return found, hidden


# -- into the project ---------------------------------------------------------------


@dataclass(frozen=True)
class Changes:
    """What a new detection did to the shots of a film."""

    found: int
    new: int
    gone: int
    corrected: int              # cuts of the researcher that stayed


def detection_record(project, source_id):
    """How and what the last detection found, or None: ``settings``, ``found``..."""
    return project.analysis_settings.get(_SETTING, {}).get(source_id)


def starts_with_cut(project, source_id):
    """The shots that follow another directly; the others begin with the film or a gap."""
    result, last = [], None
    for shot in project.in_source("shots", source_id):
        if last is not None and shot.start == last.end:
            result.append(shot)
        last = shot
    return result


def detect(history, source_id, features, settings=Detection()):
    """Look for cuts in all that was analysed and put the shots in the project.

    Cuts that the researcher made, moved or confirmed stay exactly where they are, and
    so do those of shots with a note, a tag or a theme.  Deleted ones don't return.
    """
    project = history.project
    found = find_cuts(features, settings)
    if not features.done.any():
        raise LabError(tr("Nothing of this film was analysed yet"))
    old = project.in_source("shots", source_id)
    record = detection_record(project, source_id) or {}
    settled = record.get("settled", [])
    used = {member.ref for group in project.groups.values() for member in group.members}
    follows = {shot.id for shot in starts_with_cut(project, source_id)}

    # Where the analysis began or ended before is no cut, unless something hangs on it
    starts = {shot.start for shot in old}
    edges = {place for run in record.get("ranges", ()) for place in run}
    edges -= {shot.start for shot in old if shot.id in follows}

    cuts, kept = {}, []         # first frame -> values of the shot
    for shot in old:
        has_data = shot.id in used or any((shot.label, shot.note, shot.tags))
        if has_data or shot.origin == "manual" and shot.start not in edges:
            cuts[shot.start] = {"origin": "manual", "transition": shot.transition,
                                "confidence": 1.0, "found_at": None}
            kept.append((shot.start, shot.found_at))
            if shot.end not in edges | starts:      # a gap follows it, as in some lists
                cuts[shot.end] = {"origin": "manual", "transition": "cut",
                                  "confidence": 1.0, "found_at": None}
        elif shot.id in follows and not any(a <= shot.start < b for a, b in features.known()):
            cuts[shot.start] = {name: getattr(shot, name) for name in (
                "origin", "transition", "confidence", "found_at")}
    kept_frames = sorted(cuts)
    decided = sorted({*settled, *(place for _, place in kept if place is not None)})
    for cut in found:
        near = _nearest(kept_frames, cut)
        moved = [start for start, place in kept
                 if place is not None and abs(place - cut.frame) <= _NEAR[cut.transition]]
        if near is None and moved:
            near = moved[0]
        if near is not None:
            if cuts[near]["found_at"] is None:
                cuts[near]["found_at"] = cut.frame
        elif _nearest(decided, cut) is None:
            cuts[cut.frame] = {"origin": "auto", "transition": cut.transition,
                               "confidence": cut.confidence, "found_at": cut.frame}

    before = {shot.start for shot in old if shot.id in follows}
    with history.group(tr("Find shots")):
        _replace_shots(history, source_id, _spans(features.known(), old, cuts), cuts)
        _write_record(history, source_id, method=METHOD, features=asdict(features.settings),
                      settings=asdict(settings), ranges=[list(run) for run in features.known()],
                      found=[cut.frame for cut in found], settled=settled)
    after = {shot.start for shot in starts_with_cut(project, source_id)}
    return Changes(len(found), len(after - before), len(before - after),
                   sum(shot.origin == "manual" for shot in starts_with_cut(project, source_id)))


def _nearest(frames, cut):
    """The frame of a sorted list that is the same cut, or None."""
    near = [frame for frame in frames[max(0, bisect_right(frames, cut.frame) - 1):][:2]
            if abs(frame - cut.frame) <= _NEAR[cut.transition]]
    return min(near, key=lambda frame: abs(frame - cut.frame), default=None)


def _spans(runs, old, cuts):
    """The shots: all that was analysed or had shots, divided at the cuts."""
    whole = []
    for start, end in sorted([*runs, *((shot.start, shot.end) for shot in old)]):
        if whole and start <= whole[-1][1]:
            whole[-1][1] = max(end, whole[-1][1])
        else:
            whole.append([start, end])
    result = []
    for start, end in whole:
        places = [start, *(frame for frame in sorted(cuts) if start < frame < end), end]
        result += list(zip(places, places[1:]))
    return result


def _replace_shots(history, source_id, spans, cuts):
    """Make the shots of a film these spans.  One with the same beginning keeps its id."""
    old = {shot.start: shot for shot in history.project.in_source("shots", source_id)}
    starts = {start for start, _ in spans}
    history.delete(*(shot.id for start, shot in old.items() if start not in starts))
    for start, end in spans:
        values = {"end": end, **cuts.get(start, {"origin": "auto", "transition": "cut",
                                                 "confidence": 1.0, "found_at": None})}
        if start in old:
            history.change(old[start].id, **values)
        else:
            history.add(Shot(source=source_id, start=start, **values))


def _write_record(history, source_id, **values):
    settings = history.project.analysis_settings
    records = settings.get(_SETTING, {})
    record = {**records.get(source_id, {}), **values}
    history.set_project("analysis_settings",
                        {**settings, _SETTING: {**records, source_id: record}})


# -- correcting ---------------------------------------------------------------------


def add_cut(history, source_id, frame, transition="cut"):
    """Divide the shot at *frame*, which becomes the first of a new one.

    Where there are no shots yet, the empty stretch becomes two.  Returns the new shot.
    """
    source = history.project.sources[source_id]
    if not 0 < frame < source.frame_count:
        raise LabError(tr("A cut needs a frame before and after it"))
    shots = history.project.in_source("shots", source_id)
    at = next((shot for shot in shots if shot.start <= frame < shot.end), None)
    if at is not None and at.start == frame:
        raise LabError(tr("There is a cut already"))
    with history.group(tr("Add cut")):
        if at is not None:
            start, end = at.start, at.end
            history.change(at.id, end=frame)
        else:
            start = max((shot.end for shot in shots if shot.end <= frame), default=0)
            end = min((shot.start for shot in shots if shot.start > frame),
                      default=source.frame_count)
            if start < frame:
                history.add(Shot(source=source_id, start=start, end=frame))
        found = _found_near(history.project, source_id, frame)
        shot = Shot(source=source_id, start=frame, end=end, transition=transition, found_at=found)
        history.add(shot)
    return shot


def _found_near(project, source_id, frame):
    """A place where the detection saw this cut although it was deleted since."""
    record = detection_record(project, source_id) or {}
    taken = {shot.found_at for shot in project.in_source("shots", source_id)}
    return next((place for place in record.get("found", ())
                 if place == frame and place not in taken), None)


def delete_cut(history, shot_id):
    """Join a shot to the one before it.  Returns the joined shot."""
    before = _shot_before(history.project, _shot(history, shot_id))
    if before is None:
        raise LabError(tr("No shot comes directly before this one"))
    return merge(history, [before.id, shot_id], text=tr("Delete cut"))


def merge(history, shot_ids, text=tr("Merge shots")):
    """Make one shot of several that follow each other.

    The first one stays.  It gets the notes, the tags and the themes of all.
    """
    project = history.project
    shots = sorted((_shot(history, shot_id) for shot_id in dict.fromkeys(shot_ids)),
                   key=lambda shot: shot.start)
    if len(shots) < 2:
        raise LabError(tr("Choose at least two shots to merge"))
    for shot, following in zip(shots, shots[1:]):
        if following.source != shot.source or following.start != shot.end:
            raise LabError(tr("Only shots that follow each other can be merged"))
    first, gone = shots[0], {shot.id for shot in shots[1:]}
    with history.group(text):
        for group in list(project.groups.values()):
            if any(member.ref in gone for member in group.members):
                history.change(group.id, members=_joined_members(group.members, first, gone))
        history.delete(*gone)
        history.change(
            first.id, end=shots[-1].end,
            label=next((shot.label for shot in shots if shot.label), ""),
            note="\n".join(shot.note for shot in shots if shot.note),
            tags=tuple(dict.fromkeys(tag for shot in shots for tag in shot.tags)))
        _settle(history, first.source, [shot.found_at for shot in shots[1:]])
    return project.shots[first.id]


def _joined_members(members, first, gone):
    result = []
    for member in members:
        if member.ref in gone or member.ref == first.id:
            if any(other.ref == first.id for other in result):
                continue
            member = type(member)("shot", first.source, first.id, first.start, first.end)
        result.append(member)
    return tuple(result)


def move_cut(history, shot_id, frame, key=None):
    """Let a shot begin at another frame; the one before it ends there.

    Several moves with the same *key* are one step to undo.
    """
    shot = _shot(history, shot_id)
    before = _shot_before(history.project, shot)
    if before is None:
        raise LabError(tr("No shot comes directly before this one"))
    if not before.start < frame < shot.end:
        raise LabError(tr("A shot keeps at least one frame"))
    with history.group(tr("Move cut"), key):
        history.change(before.id, end=frame)
        history.change(shot.id, start=frame, origin="manual", confidence=1.0)
        _settle(history, shot.source, [shot.found_at])
    return history.project.shots[shot.id]


def confirm(history, *shot_ids):
    """Say that the cuts at the beginning of these shots are right."""
    with history.group(tr("Confirm")):
        for shot_id in shot_ids:
            _shot(history, shot_id)
            history.change(shot_id, origin="manual", confidence=1.0)


def _shot(history, shot_id):
    try:
        return history.project.shots[shot_id]
    except KeyError:
        raise LabError(tr("This shot isn't in the project any more")) from None


def _shot_before(project, shot):
    return next((other for other in project.shots.values()
                 if other.source == shot.source and other.end == shot.start), None)


def _settle(history, source_id, frames):
    """Note that the researcher decided about these finds."""
    record = detection_record(history.project, source_id)
    frames = {frame for frame in frames if frame is not None}
    if record is not None and not frames <= set(record["settled"]):
        _write_record(history, source_id, settled=sorted({*record["settled"], *frames}))


# -- how good it was ----------------------------------------------------------------


@dataclass(frozen=True)
class Agreement:
    """What became of the cuts that the detection found.  A paper should say this."""

    found: int
    kept: int
    moved: int
    removed: int
    added: int
    unchecked: int              # of those kept: nobody confirmed them one by one

    @property
    def precision(self):
        """The share of the finds that are cuts."""
        return (self.kept + self.moved) / self.found if self.found else None

    @property
    def recall(self):
        """The share of the cuts that were found."""
        cuts = self.kept + self.moved + self.added
        return (self.kept + self.moved) / cuts if cuts else None


def agreement(project, source_id):
    """Compare the last detection with the shots as they are now; None without one."""
    record = detection_record(project, source_id)
    if record is None:
        return None
    found = set(record["found"])
    shots = starts_with_cut(project, source_id)
    kept = [shot for shot in shots if shot.found_at in found and shot.found_at == shot.start]
    moved = [shot for shot in shots if shot.found_at in found and shot.found_at != shot.start]
    return Agreement(
        len(found), len(kept), len(moved), len(found) - len(kept) - len(moved),
        len(shots) - len(kept) - len(moved), sum(shot.origin == "auto" for shot in kept))


def is_partial(project, shot):
    """Whether its real beginning or end wasn't looked at, so its length isn't known."""
    record = detection_record(project, shot.source) or {}
    count = project.sources[shot.source].frame_count
    return any(shot.start == start > 0 or shot.end == end < count
               for start, end in record.get("ranges", ()))


def forget_detection(history, source_id):
    """After importing a list, nothing is known about how it was made."""
    settings = history.project.analysis_settings
    records = settings.get(_SETTING, {})
    if source_id in records:
        history.set_project("analysis_settings", {**settings, _SETTING: {
            key: record for key, record in records.items() if key != source_id}})
