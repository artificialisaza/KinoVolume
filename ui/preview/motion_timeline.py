"""Moves of the 3D view as data: keyframes, and what is between them.

No Qt and no VTK here.  The same moment always gives the same :class:`State`, so
a rendered video can be repeated exactly.
"""

import bisect
import json
import math
import os
from dataclasses import asdict, dataclass, field, fields, replace

import numpy as np

from ui.preview import camera_math as cm
from ui.preview.scan_model import MODES, ScanLook
from utils import settings
from utils.language import tr

FLOW = "Flow"
#: name -> what it does on the way to the next keyframe
EASINGS = {
    "Smooth": tr("Starts and stops gently"),
    "Linear": tr("The same speed all the way"),
    "Slow start": tr("Starts gently and arrives at full speed"),
    "Slow end": tr("Leaves at full speed and arrives gently"),
    FLOW: tr("Goes through the keyframes without stopping at them"),
    "Hold": tr("Stays, then jumps to the next keyframe"),
}
_CURVES = {
    "Smooth": cm.ease,
    "Linear": cm.linear,
    "Slow start": lambda t: t * t,
    "Slow end": lambda t: t * (2 - t),
    "Hold": lambda t: 0.0,
}
#: channels besides the pose -> whether equal steps are equal factors
_NUMBERS = {"scan": False, "spacing": True, "opacity": False, "least": False,
            "bend": False}

_FORMAT, _VERSION = "kinovolume-moves", 1


@dataclass(frozen=True)
class State:
    """What the 3D view shows at one moment.  None leaves a thing as it is.

    *scan* is a part of the volume, 0 for the first frame and 1 for the last, so
    a move fits films of any length.  *least* is the strength that parts of a
    frame need to be visible, see ``processing.visible_parts``; *bend* is how much
    the line of time is bent, see ``export.time_shape``.
    """

    pose: cm.CameraPose | None = None
    scan: float | None = None
    spacing: float | None = None
    opacity: float | None = None
    least: float | None = None
    bend: float | None = None


@dataclass(frozen=True)
class Keyframe:
    t: float
    pose: cm.CameraPose | None = None
    scan: float | None = None
    spacing: float | None = None
    opacity: float | None = None
    easing: str = "Smooth"
    least: float | None = None
    bend: float | None = None

    def state(self):
        return State(self.pose, self.scan, self.spacing, self.opacity, self.least,
                     self.bend)


@dataclass(frozen=True)
class Move:
    """Some keyframes in order of time.  Every change makes another move.

    The poses are meant for a volume of the size *dims*.  *look* holds the parts
    of a scan's look that the move needs, by their names in ``ScanLook``.
    """

    name: str = tr("New move")
    length: float = 10.0
    loop: bool = False      # the end is the start again
    keyframes: tuple = ()
    look: dict = field(default_factory=dict)
    dims: tuple | None = None

    # --- changing ----------------------------------------------------------------

    def with_keyframe(self, keyframe):
        """One more keyframe; another one at the same time is replaced."""
        t = self._time(keyframe.t)
        others = [k for k in self.keyframes if abs(k.t - t) > 1e-6]
        return self._with(others + [replace(keyframe, t=t)])

    def without(self, index):
        return self._with(k for i, k in enumerate(self.keyframes) if i != index)

    def moved(self, index, t):
        """The keyframe at another time, but never onto another one."""
        t = self._time(t)
        others = [k for i, k in enumerate(self.keyframes) if i != index]
        if any(abs(k.t - t) < 0.005 for k in others):
            return self
        return self._with(others + [replace(self.keyframes[index], t=t)])

    def eased(self, index, easing):
        return self._with(replace(k, easing=easing) if i == index else k
                          for i, k in enumerate(self.keyframes))

    def stretched(self, length):
        """The same move, faster or slower."""
        length = max(0.1, float(length))
        factor = length / self.length
        return replace(self, length=length, keyframes=tuple(
            replace(k, t=min(k.t * factor, length)) for k in self.keyframes))

    def _time(self, t):
        return min(max(0.0, round(float(t), 3)), self.length)

    def _with(self, keyframes):
        return replace(self, keyframes=tuple(sorted(keyframes, key=lambda k: k.t)))

    def fitted_to(self, dims):
        """The same move around a volume of another size."""
        if self.dims is None or tuple(self.dims) == tuple(dims):
            return replace(self, dims=tuple(map(float, dims)))
        return replace(self, dims=tuple(map(float, dims)), keyframes=tuple(
            k if k.pose is None else replace(k, pose=cm.fitted(k.pose, self.dims, dims))
            for k in self.keyframes))

    # --- playing -----------------------------------------------------------------

    def uses(self, channel):
        return any(getattr(k, channel) is not None for k in self.keyframes)

    def times(self, fps):
        """The moment of each video frame.

        A loop leaves out its end, which is the start again; any other move
        shows its last keyframe exactly.
        """
        count = max(1, round(self.length * fps))
        if self.loop:
            return [i * self.length / count for i in range(count)]
        return [i * self.length / max(1, count - 1) for i in range(count)]

    def evaluate(self, t):
        """Everything at the moment *t*, in seconds."""
        if self.loop:
            t = t % self.length
        return State(self._pose_at(t),
                     *(self._number_at(name, t, even) for name, even in _NUMBERS.items()))

    def _stops(self, channel):
        """``(times, values, easings)`` of the keyframes that say something."""
        said = [k for k in self.keyframes if getattr(k, channel) is not None]
        if self.loop and len(said) > 1 and said[-1].t >= self.length:
            said.pop()  # the end is the first keyframe again
        return ([k.t for k in said], [getattr(k, channel) for k in said],
                [k.easing for k in said])

    def _segment(self, times, t):
        """``(index of the keyframe before, share of the way to the next)``.

        The index -1 of a loop is the last keyframe, one round ago.
        """
        if len(times) == 1 or not self.loop and t <= times[0]:
            return 0, 0.0
        before = bisect.bisect_right(times, t) - 1
        if before == len(times) - 1 or before < 0:
            if not self.loop:
                return before, 0.0
            start = times[-1] - (self.length if before < 0 else 0)
            before, end = len(times) - 1, start + times[0] + self.length - times[-1]
        else:
            start, end = times[before], times[before + 1]
        return before, (t - start) / (end - start)

    def _number_at(self, name, t, even):
        times, values, easings = self._stops(name)
        if not times:
            return None
        before, share = self._segment(times, t)
        if share <= 0:
            return values[before]
        after = (before + 1) % len(times)
        if even:
            values = [math.log(v) for v in values]
        if easings[before] == FLOW:
            value = self._flow(times, np.array(values)[:, None], easings, before, share)[0]
        else:
            a, b = values[before], values[after]
            value = a + (b - a) * _CURVES[easings[before]](share)
        return math.exp(value) if even else float(value)

    def _pose_at(self, t):
        times, poses, easings = self._stops("pose")
        if not times:
            return None
        before, share = self._segment(times, t)
        a, b = poses[before], poses[(before + 1) % len(poses)]
        if easings[before] != FLOW:
            return cm.interpolate(a, b, share, _CURVES[easings[before]])
        if share <= 0:
            return a
        # All poses as numbers that can be followed without a jump
        rows = []
        for pose in poses:
            row = [*cm.angles(pose), math.log(pose.parallel_scale), *pose.focal,
                   pose.view_angle]
            if rows:
                row[:3] = [last + cm.shortest(now - last)
                           for last, now in zip(rows[-1], row[:3])]
            rows.append(row)
        turns = [last + cm.shortest(now - last) - now
                 for last, now in zip(rows[-1][:3], rows[0][:3])]
        yaw, pitch, roll, size, *focal, angle = self._flow(
            times, np.array(rows), easings, before, share, np.array(turns + [0.0] * 5))
        distance = math.exp(size) / math.tan(math.radians(angle) / 2)
        return cm.from_angles(focal, distance, yaw, pitch, roll, angle,
                              (b if share > 0.5 else a).parallel)

    def _flow(self, times, rows, easings, index, share, around=0.0):
        """Between two keyframes on a smooth curve through all of them.

        *around* is what a loop adds to the values with each round: full turns.
        """
        count = len(times)

        def stop(i):
            rounds, i = divmod(i, count)
            return times[i] + rounds * self.length, rows[i] + rounds * np.asarray(around)

        def slope(i):
            """Speed at a keyframe; none where the move stops or turns back."""
            if not self.loop and i in (0, count - 1):
                return np.zeros(rows.shape[1])
            if easings[(i - 1) % count] != FLOW or easings[i % count] != FLOW:
                return np.zeros(rows.shape[1])
            (t0, v0), (t1, v1), (t2, v2) = stop(i - 1), stop(i), stop(i + 1)
            left, right = (v1 - v0) / (t1 - t0), (v2 - v1) / (t2 - t1)
            total = left + right
            # The harmonic mean never overshoots a keyframe
            return np.where(left * right > 0, 2 * left * right / np.where(
                np.abs(total) < 1e-12, 1.0, total), 0.0)

        (t0, v0), (t1, v1) = stop(index), stop(index + 1)
        x, seconds = share, t1 - t0
        return ((1 + 2 * x) * (1 - x) ** 2 * v0 + x * (1 - x) ** 2 * seconds * slope(index)
                + x * x * (3 - 2 * x) * v1 + x * x * (x - 1) * seconds * slope(index + 1))


# --- files -----------------------------------------------------------------------------

def to_json(move):
    data = asdict(move)
    for keyframe in data["keyframes"]:
        for name in [n for n, value in keyframe.items() if value is None]:
            del keyframe[name]
    return data


def from_json(data):
    """Raises ValueError for anything that isn't a move."""
    try:
        keyframes = []
        for item in data["keyframes"]:
            pose = item.get("pose")
            if pose is not None:
                numbers = {name: tuple(map(float, pose[name]))
                           for name in ("position", "focal", "up")}
                if any(len(value) != 3 for value in numbers.values()):
                    raise ValueError(tr("A point needs three numbers"))
                pose = cm.CameraPose(**numbers, view_angle=float(pose["view_angle"]),
                                     parallel=bool(pose["parallel"]))
                pose.axes()  # fails when there is no direction
            if item["easing"] not in EASINGS:
                raise ValueError(tr("Unknown easing {item!r}", item=item['easing']))
            keyframes.append(Keyframe(float(item["t"]), pose, easing=item["easing"], **{
                name: float(item[name]) for name in _NUMBERS if item.get(name) is not None}))
        dims = data["dims"]
        move = Move(str(data["name"]), float(data["length"]), bool(data["loop"]), (),
                    _known_look(data["look"]), None if dims is None else tuple(map(float, dims)))
        if not move.length > 0:
            raise ValueError(tr("A move needs a length"))
        return move._with(keyframes)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(tr("Not a move: {error!r}", error=error)) from error


def _known_look(look):
    """The parts of a look that this version has; others came from a newer one."""
    names = {f.name for f in fields(ScanLook)}
    look = {name: value for name, value in look.items() if name in names}
    if look.get("mode", "Whole") not in MODES:
        raise ValueError(tr("Unknown look {look!r}", look=look['mode']))
    return look


class MoveShelf:
    """The moves saved by name, in a file beside the settings."""

    def __init__(self, path=None):
        self._path = path or os.path.join(
            os.path.dirname(settings.SETTINGS_FILE), ".kinovolume_moves.json")
        self._readable = True
        self._moves = self._load()

    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
            if data["format"] != _FORMAT or data["version"] > _VERSION:
                raise ValueError(tr("Written by a newer Kinovolume"))
            return {move.name: move for move in map(from_json, data["moves"])}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError):
            self._readable = False
            return {}

    def names(self):
        return sorted(self._moves, key=str.casefold)

    def get(self, name):
        return self._moves.get(name)

    def save(self, move):
        """Keep the move under its name.  Raises OSError."""
        self._write({**self._moves, move.name: move})

    def delete(self, name):
        self._write({n: move for n, move in self._moves.items() if n != name})

    def _write(self, moves):
        if not self._readable:  # keep what we couldn't read
            os.replace(self._path, self._path + ".unreadable")
            self._readable = True
        partial = self._path + ".partial"
        with open(partial, "w", encoding="utf-8") as f:
            json.dump({"format": _FORMAT, "version": _VERSION,
                       "moves": [to_json(move) for move in moves.values()]}, f, indent=1)
        os.replace(partial, self._path)
        self._moves = moves
