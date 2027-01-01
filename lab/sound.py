"""What a film sounds like: how loud, how high, and a picture of its tones, for every frame.

Each frame of the film gets the values of the sound around its middle, so that sound and
picture share one time.  Loudness follows ITU-R BS.1770: channels are weighted like the ear
hears them and their powers are added, over 0.4 seconds.  The pitch is the length of the wave
that repeats best.  The picture of the tones has one row per semitone.

No Qt here: ``processing.sound_reader`` reads the file and hands over the samples.
"""

import hashlib
import json
import os
import zipfile
from dataclasses import asdict, dataclass

import numpy as np

from lab.features import FEATURES, Feature, FeatureCache
from utils.language import tr

RATE = 24000                    # samples per second that everything here works with
SILENCE = -70.0                 # LUFS; nothing is quieter (the standard's absolute gate)
TONES = 84                      # semitones, from C2 to B8
LOWEST = 440 * 2 ** (-33 / 12)  # Hz, C2
QUIETEST = -90.0                # dB of a full wave that is 0 in the picture of the tones

_LOUD = round(0.4 * RATE)       # samples for the loudness of one moment
_WINDOW = 4096                  # for the tones: 0.17 s, or low ones run together
_WAVES = 1536                   # for the pitch: two waves of the lowest one
_PITCHES = 60.0, 4000.0         # Hz
_CLEAR = 0.75                   # how well a wave has to repeat itself, 1 is perfectly
_FAINT = -50.0                  # LUFS; below it, a pitch is only that of the hiss
_SETTLE = RATE // 2             # samples before a block, so that filters have settled
_BLOCK = 256                    # frames that are calculated together

#: What the Lab knows about the sound; the same kind of thing as ``FEATURES``
HEARD = {
    "loudness": Feature(
        tr("Loudness"), "LUFS", tr("How loud it is, as broadcasters measure it: 0 is as loud as "
                                   "a file can be, −70 is silence.")),
    "pitch": Feature(
        tr("Pitch"), "Hz", tr("How high the clearest tone is. Blank in silence and noise, and "
                              "where many tones sound together.")),
    "sound_brightness": Feature(
        tr("Brightness of the sound"), "Hz", tr("Where the middle of its tones lies: low sounds "
                                                "dull, high sounds sharp or hissing.")),
}
#: Everything that has a value for each frame, seen or heard
MEASURES = FEATURES | HEARD


@dataclass(frozen=True)
class SoundSettings:
    """What the numbers depend on, apart from the film.  Raise *version* with a formula."""

    rate: int = RATE
    tones: int = TONES
    version: int = 1

    def key(self):
        text = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:8]


class Sound:
    """The sound of a film.

    *values* has one number per frame for each of :data:`HEARD`, *tones* one row per frame
    with the strength of each semitone: 0 is :data:`QUIETEST` or less, 255 is a full wave.
    """

    def __init__(self, frame_count):
        self.frame_count = frame_count
        self.values = {name: np.full(frame_count, np.nan, np.float32) for name in HEARD}
        self.tones = np.zeros((frame_count, TONES), np.uint8)

    def is_silent(self):
        """Whether nothing can be heard in the whole film."""
        return not np.nanmax(self.values["loudness"], initial=SILENCE) > SILENCE


# -- calculating --------------------------------------------------------------------


class Listener:
    """Takes the samples of a film from its beginning, a piece at a time."""

    def __init__(self, frame_count, fps, channels):
        self.sound = Sound(frame_count)
        self._weights = _weights_of(channels)
        self._step = RATE / float(fps)
        self._next = 0                      # the frame that comes next
        self._first = -_SETTLE              # number of the first sample that is kept
        self._kept = [np.zeros((_SETTLE, channels), np.float32)]
        self._end = 0

    def hear(self, samples):
        """The next *samples*, ``(n, channels)``, from -1 to 1."""
        self._kept.append(np.asarray(samples, np.float32))
        self._end += len(samples)
        while (self._next < self.sound.frame_count
               and self._middle(min(self._next + _BLOCK, self.sound.frame_count) - 1)
               + _LOUD <= self._end):
            self._block()

    def finish(self):
        """The :class:`Sound`.  Where the file has no more sound, there is silence."""
        while self._next < self.sound.frame_count:
            last = min(self._next + _BLOCK, self.sound.frame_count) - 1
            lacking = max(0, self._middle(last) + _LOUD - self._end)
            self._kept.append(np.zeros((lacking, len(self._weights)), np.float32))
            self._end += lacking
            self._block()
        return self.sound

    def _middle(self, frame):
        """The sample in the middle of a frame's time."""
        return round((frame + 0.5) * self._step)

    def _block(self):
        first = self._next
        last = min(first + _BLOCK, self.sound.frame_count)
        samples = np.concatenate(self._kept)
        middles = np.array([self._middle(frame) for frame in range(first, last)]) - self._first
        until = middles[-1] + _LOUD
        values, tones = heard_at(samples[:until], middles, self._weights)
        for name, found in values.items():
            self.sound.values[name][first:last] = found
        self.sound.tones[first:last] = tones
        self._next = last
        cut = max(0, self._middle(last) - self._first - _LOUD - _SETTLE)
        self._kept = [samples[cut:].copy()]
        self._first += cut


def heard_at(samples, middles, weights):
    """``(name -> values, tones)`` around some *middles* of ``(n, channels)`` samples."""
    loudness = _loudness(samples, middles, weights)
    mixed = samples[:, weights > 0].mean(axis=1)
    pieces = _pieces(mixed, middles, _WINDOW) * _HANN
    power = np.square(np.abs(np.fft.rfft(pieces, axis=1)), dtype=np.float32)
    power *= (2 / _HANN.sum()) ** 2
    bright = power @ _FREQUENCIES / np.maximum(power.sum(axis=1), 1e-20)
    pitch = _pitch(_pieces(mixed, middles, _WAVES))
    bright[loudness <= SILENCE] = np.nan
    pitch[loudness < _FAINT] = np.nan
    decibels = 10 * np.log10(np.maximum(power @ _SEMITONES.T, 1e-20))
    tones = np.clip(np.rint(255 * (1 - decibels / QUIETEST)), 0, 255).astype(np.uint8)
    return {"loudness": loudness, "pitch": pitch, "sound_brightness": bright}, tones


def _pieces(samples, middles, length):
    """*length* samples around each of the middles, one row each."""
    starts = np.asarray(middles) - length // 2
    padded = np.concatenate([np.zeros(length, samples.dtype), samples,
                             np.zeros(length, samples.dtype)])
    return np.lib.stride_tricks.sliding_window_view(padded, length)[starts + length]


def _weights_of(channels):
    """How much each channel counts for the loudness: more from behind, not the deep one."""
    if channels >= 6:
        return np.array([1, 1, 1, 0] + [1.41] * (channels - 4), np.float32)
    return np.array([1, 1, 1, 1.41, 1.41][:channels], np.float32)


def _loudness(samples, middles, weights):
    """Momentary loudness in LUFS (ITU-R BS.1770-5, without gates)."""
    size = 2 ** int(np.ceil(np.log2(len(samples) + _SETTLE)))
    turns = np.exp(-2j * np.pi * np.arange(size // 2 + 1) / size)
    curve = _shelf(turns) * _without_deep(turns)
    heard = np.fft.irfft(np.fft.rfft(samples, size, axis=0) * curve[:, None], size, axis=0)
    power = np.concatenate([[0], np.cumsum(np.square(heard[:len(samples)]) @ weights)])
    starts = np.clip(np.asarray(middles) - _LOUD // 2, 0, len(samples))
    ends = np.clip(starts + _LOUD, 0, len(samples))
    mean = np.maximum(power[ends] - power[starts], 0) / _LOUD
    return np.maximum(-0.691 + 10 * np.log10(np.maximum(mean, 1e-20)), SILENCE).astype(np.float32)


def _shelf(z):
    """The head's effect: high tones count more.  *z* is one sample of delay."""
    k = np.tan(np.pi * 1681.974450955533 / RATE)
    q, high = 0.7071752369554196, 10 ** (3.999843853973347 / 20)
    middle = high ** 0.4996667741545416
    top = (high + middle * k / q + k * k, 2 * (k * k - high), high - middle * k / q + k * k)
    return _of(z, top, (1 + k / q + k * k, 2 * (k * k - 1), 1 - k / q + k * k))


def _without_deep(z):
    """The second filter of the standard: rumble doesn't count."""
    k, q = np.tan(np.pi * 38.13547087602444 / RATE), 0.5003270373238773
    whole = 1 + k / q + k * k
    return _of(z, (1, -2, 1), (1, 2 * (k * k - 1) / whole, (1 - k / q + k * k) / whole))


def _of(z, top, bottom):
    return (top[0] + top[1] * z + top[2] * z * z) / (bottom[0] + bottom[1] * z + bottom[2] * z * z)


def _pitch(pieces):
    """The fundamental of each piece in Hz, NaN without a clear one.

    McLeod's method: how well a piece fits itself after each delay, from -1 to 1.  The
    pitch is the first delay that fits nearly as well as the best one.
    """
    count, length = pieces.shape
    shortest, longest = int(RATE / _PITCHES[1]), int(np.ceil(RATE / _PITCHES[0]))
    pieces = pieces - pieces.mean(axis=1, keepdims=True)
    spectrum = np.fft.rfft(pieces, 2 * length, axis=1)
    same = np.fft.irfft(np.square(np.abs(spectrum)), axis=1)[:, :longest + 2]
    energy = np.zeros((count, pieces.shape[1] + 1))
    np.cumsum(np.square(pieces, dtype=float), axis=1, out=energy[:, 1:])
    delays = np.arange(longest + 2)
    whole = energy[:, length - delays] + energy[:, -1:] - energy[:, delays]
    fits = 2 * same / np.maximum(whole, 1e-12)
    inside = fits[:, 1:-1]
    peak = (inside >= fits[:, :-2]) & (inside > fits[:, 2:]) & (delays[1:-1] >= shortest)
    peak &= np.cumsum(inside < 0, axis=1) > 0           # the one at no delay isn't a wave
    heights = np.where(peak, inside, -1.0)
    best = heights.max(axis=1)
    found = np.argmax(heights >= 0.9 * best[:, None], axis=1) + 1
    rows = np.arange(count)
    left, top, right = (fits[rows, found + side].astype(float) for side in (-1, 0, 1))
    bend = left - 2 * top + right
    delay = found + np.where(np.abs(bend) > 1e-12, 0.5 * (left - right) / np.where(
        np.abs(bend) > 1e-12, bend, 1), 0)
    return np.where(best >= _CLEAR, RATE / delay, np.nan).astype(np.float32)


def _semitones():
    """For each tone, how much of each frequency belongs to it.

    A wave of exactly this tone gets the same strength in every row, however many of the
    frequencies it spreads over.
    """
    width = RATE / _WINDOW
    middles = LOWEST * 2 ** (np.arange(TONES) / 12)
    reach = np.maximum(middles * (2 ** (1 / 12) - 1), width)[:, None]
    away = (_FREQUENCIES - middles[:, None]) / width
    belongs = np.clip(1 - np.abs(away) * width / reach, 0, 1)
    near = np.where(np.isclose(np.abs(away), 1), 1 + 1e-6, away)
    spread = np.square(np.sinc(near) / (1 - near * near))       # of a wave in a Hann window
    return (belongs / (belongs * spread).sum(axis=1, keepdims=True)).astype(np.float32)


_HANN = np.hanning(_WINDOW + 1)[:-1].astype(np.float32)
_FREQUENCIES = (np.arange(_WINDOW // 2 + 1) * RATE / _WINDOW).astype(np.float32)
_SEMITONES = _semitones()


# -- showing the tones ----------------------------------------------------------------


REACH = 50.0                    # decibels in the picture of the tones


def picture(tones, start, end, columns, reach=REACH):
    """Frames *start* to *end* as a picture from 0 to 1: high tones at the top, time across.

    1 is the strongest that the film has, 0 is *reach* decibels less, so that the hiss of an
    old print stays dark and a quiet film can still be seen.
    """
    columns = max(1, min(columns, end - start))
    top = np.percentile(tones, 99.9) if tones.size else 0
    edges = np.linspace(start, end, columns + 1).astype(int)
    sums = np.add.reduceat(tones[start:end].astype(np.float32), edges[:-1] - start, axis=0)
    mean = sums / np.diff(edges)[:, None]
    steps = 255 * reach / -QUIETEST
    return np.clip((mean - max(top, steps) + steps) / steps, 0, 1).T[::-1]


# -- names of tones -----------------------------------------------------------------

_NOTES = ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")


def tone_of(frequency):
    """The row of a frequency in the picture of the tones, with fractions."""
    return 12 * np.log2(np.asarray(frequency, float) / LOWEST)


def note(frequency):
    """The nearest note, such as "A4" for 440 Hz."""
    row = round(float(tone_of(frequency)))
    return f"{_NOTES[row % 12]}{2 + row // 12}"


# -- on disk ------------------------------------------------------------------------


class SoundCache(FeatureCache):
    """Files with sounds, beside those with the features and found the same way."""

    @staticmethod
    def file_name(source, settings=SoundSettings()):
        return f"{source.fingerprint[:16]}-sound-{settings.key()}.npz"

    def load(self, source):
        """The :class:`Sound` of a film, or None if nobody has listened to it."""
        for folder in self.folders:
            found = self._read(os.path.join(folder, self.file_name(source)), source)
            if found is not None:
                return found
        return None

    def save(self, source, sound):
        self._write(self.file_name(source), about=json.dumps(asdict(SoundSettings())),
                    fingerprint=source.fingerprint, tones=sound.tones, **sound.values)

    @staticmethod
    def _read(path, source):
        try:
            with np.load(path) as file:
                if str(file["fingerprint"]) != source.fingerprint:
                    return None
                sound = Sound(source.frame_count)
                sound.values = {name: file[name] for name in HEARD}
                sound.tones = file["tones"]
        except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
            return None         # not there, or damaged
        right = sound.tones.shape == (source.frame_count, TONES) and all(
            len(values) == source.frame_count for values in sound.values.values())
        return sound if right else None
