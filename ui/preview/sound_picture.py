"""Pictures of a film's sound that lie along the time of a volume.

Each column is a moment, each picture has colours and how solid they are, so that silence
is see-through.  No Qt or VTK here.
"""

import cv2
import numpy as np

from lab.sound import QUIETEST, REACH, SILENCE

TONES, LOUDNESS = "Tones", "Loudness"
KINDS = (TONES, LOUDNESS)

_COLUMNS = 2048
_ROWS = 336                    # of a picture; the tones themselves are fewer
_DULL, _SHARP = 250.0, 4000.0  # Hz, the ends of the colours of the loudness
_WARM_TO_COOL = np.array([[222, 74, 44], [236, 190, 84], [70, 150, 232]], float)
_UNKNOWN = 150.0               # grey, where the sound has no brightness
_ON_LIGHT = 0.72               # the same colours, darker, for a light background
_TENTH = 40.0                  # decibels less are a tenth of the height
_NEARLY = 1e-6                 # of a frame


class Moments:
    """Which frames of the film each column of a picture stands for."""

    def __init__(self, places, frames, most=_COLUMNS):
        """The film is at *frames*, rising or falling, at these rising *places* along time.

        Frame 7 lasts from 7.0 to 8.0 here, so 7.5 is its middle.
        """
        places, frames = np.asarray(places, float), np.asarray(frames, float)
        self.start, self.end = float(places[0]), float(places[-1])
        count = int(min(most, max(2, round(abs(frames[-1] - frames[0])))))
        edges = np.interp(np.linspace(self.start, self.end, count + 1), places, frames)
        low, high = np.minimum(edges[:-1], edges[1:]), np.maximum(edges[:-1], edges[1:])
        self._first = np.floor(low + _NEARLY).astype(int)
        self._last = np.maximum(np.ceil(high - _NEARLY).astype(int), self._first + 1)

    def mean(self, values):
        """The average of a value for each frame, one for each column; blanks don't count."""
        values = np.asarray(values)
        first = np.clip(self._first, 0, len(values) - 1)
        last = np.clip(self._last, first + 1, len(values))
        low, high = first.min(), last.max()
        part = values[low:high].astype(float)
        known = np.isfinite(part)
        sums, counts = (np.concatenate([np.zeros((1, *part.shape[1:])), np.cumsum(added, axis=0)])
                        for added in (np.where(known, part, 0.0), known))
        found = sums[last - low] - sums[first - low]
        with np.errstate(invalid="ignore", divide="ignore"):
            return found / (counts[last - low] - counts[first - low])


def picture(sound, moments, kind=TONES, on_light=False):
    """``(rows, columns, 4)`` bytes, the first row on top: high tones, or the edge of the wave."""
    draw = _tones if kind == TONES else _loudness
    return np.ascontiguousarray(draw(sound, moments, on_light))


def _tones(sound, moments, on_light):
    """One line for each semitone, bright and solid where it is strong."""
    steps = 255 * REACH / -QUIETEST
    top = max(float(np.percentile(sound.tones, 99.9)), steps)
    strength = np.clip((moments.mean(sound.tones) - top + steps) / steps, 0, 1).T[::-1]
    strength = cv2.resize(strength.astype(np.float32), (strength.shape[1], _ROWS),
                          interpolation=cv2.INTER_LINEAR)
    colours = np.uint8(np.rint(255 * (1 - 0.8 * strength if on_light else 0.15 + 0.85 * strength)))
    result = np.empty((*strength.shape, 4), np.uint8)
    result[..., :3] = cv2.applyColorMap(colours, cv2.COLORMAP_MAGMA)[..., ::-1]
    result[..., 3] = np.rint(255 * np.clip(1.5 * strength - 0.1, 0, 1))
    return result


def _loudness(sound, moments, on_light):
    """A wave as high as it is loud: warm where the tones are low, cool where they are high."""
    loud = moments.mean(sound.values["loudness"])
    height = 10 ** ((loud - loudest(sound)) / _TENTH)
    height = np.where(loud > SILENCE, np.minimum(height, 1.0), 0.0) * (_ROWS / 2 - 1)
    away = np.abs(np.arange(_ROWS) - (_ROWS - 1) / 2)[:, None]
    solid = np.clip(height + 0.5 - away, 0, 1)
    solid[_ROWS // 2 - 1:_ROWS // 2 + 1] = np.maximum(solid[_ROWS // 2 - 1:_ROWS // 2 + 1], 0.45)
    with np.errstate(invalid="ignore", divide="ignore"):
        cool = np.log(moments.mean(sound.values["sound_brightness"]) / _DULL) / np.log(
            _SHARP / _DULL)
    known = np.isfinite(cool)
    colours = np.column_stack([np.where(known, np.interp(np.nan_to_num(cool), [0, 0.5, 1], ends),
                                        _UNKNOWN) for ends in _WARM_TO_COOL.T])
    result = np.empty((_ROWS, len(colours), 4), np.uint8)
    result[..., :3] = np.rint(colours * (_ON_LIGHT if on_light else 1.0))
    result[..., 3] = np.rint(255 * solid)
    return result


def loudest(sound):
    """How loud the film gets, without its few loudest moments."""
    return max(float(np.nanpercentile(sound.values["loudness"], 99)), SILENCE + 1)


def levels(sound, frames, reach=20.0):
    """How loud these *frames* are: 1 at the loudest of the film, 0 at *reach* decibels less."""
    loud = sound.values["loudness"]
    at = np.clip(np.asarray(frames, int), 0, len(loud) - 1)
    return np.clip(1 + (loud[at] - loudest(sound)) / reach, 0, 1)
