"""Frames to time, pixels to shares of the picture, and how exact a reading is.

Source frame numbers are the truth.  Everything else is calculated from them, with
exact fractions, because 23.976 fps is really 24000/1001: rounded, an hour would be
off by some frames.
"""

import re
from fractions import Fraction

from lab import LabError
from utils.language import tr

_NTSC = (24, 30, 48, 60, 120)   # these times 1000/1001 are common speeds
_DROP_FRAME = {30: 2, 60: 4}    # frame numbers left out per minute


def frame_rate(fps):
    """The exact speed behind a rounded one, such as 23.976."""
    if isinstance(fps, (tuple, list)):
        if len(fps) != 2:
            raise LabError(tr("{fps!r} isn't a frame rate", fps=fps))
        fps = _fraction(*fps)
    if isinstance(fps, Fraction):
        exact = fps
    else:
        number = float(fps)
        if not 0 < number < 1e6:
            raise LabError(tr("{fps} isn't a frame rate", fps=fps))
        for nominal in _NTSC:
            exact = Fraction(nominal * 1000, 1001)
            if abs(number - exact) < 0.005:
                return exact
        exact = Fraction(number).limit_denominator(1001)
    if exact <= 0:
        raise LabError(tr("{fps} isn't a frame rate", fps=fps))
    return exact


def _fraction(top, bottom):
    try:
        return Fraction(top, bottom)
    except (TypeError, ValueError, ZeroDivisionError):
        raise LabError(tr("{top}/{bottom} isn't a frame rate", top=top, bottom=bottom)) from None


def seconds(frames, fps):
    """The time that a number of frames takes, or at which a frame begins."""
    return float(frames / frame_rate(fps))


def frame_at(time, fps):
    """The frame on screen *time* seconds after the start."""
    # A time that was rounded for a table must find its own frame again
    return int(Fraction(time).limit_denominator(10**9) * frame_rate(fps) + Fraction(1, 1000))


def can_drop_frames(fps):
    """Whether drop-frame timecode exists for this speed: 29.97 and 59.94 only."""
    fps = frame_rate(fps)
    return fps.denominator == 1001 and round(fps) in _DROP_FRAME


def timecode(frame, fps, drop=False):
    """``HH:MM:SS:FF`` as editing software counts it.

    At 23.976 or 29.97 fps it runs a little slower than the clock.  With *drop*,
    some numbers are left out so that it keeps up; that is written with a ``;``.
    """
    fps = frame_rate(fps)
    count = max(1, round(fps))
    if drop:
        if not can_drop_frames(fps):
            raise LabError(tr("Drop-frame timecode exists only at 29.97 and 59.94 fps"))
        left_out = _DROP_FRAME[count]
        per_minute = 60 * count - left_out
        per_ten = 10 * per_minute + left_out  # every tenth minute is complete
        tens, rest = divmod(frame, per_ten)
        frame += 9 * left_out * tens
        if rest >= 60 * count:
            frame += left_out * (1 + (rest - 60 * count) // per_minute)
    whole, part = divmod(frame, count)
    return (f"{whole // 3600:02d}:{whole // 60 % 60:02d}:{whole % 60:02d}"
            f"{';' if drop else ':'}{part:02d}")


def parse_timecode(text, fps):
    """The frame of a timecode; one with ``;`` or ``.`` before the frames drops some."""
    match = re.fullmatch(r"\s*(\d+):([0-5]?\d):([0-5]?\d)([:;.])(\d+)\s*", str(text))
    if not match:
        raise LabError(tr("“{words}” isn't a timecode such as 00:01:30:12", words=text))
    hours, minutes, secs, part = (int(match[i]) for i in (1, 2, 3, 5))
    fps = frame_rate(fps)
    count = max(1, round(fps))
    if part >= count:
        raise LabError(tr("“{words}” has a frame number of {part}, but a second has {count}",
                          words=text, part=part, count=count))
    minutes += 60 * hours
    frame = (60 * minutes + secs) * count + part
    if match[4] != ":":
        if not can_drop_frames(fps):
            raise LabError(tr("Drop-frame timecode exists only at 29.97 and 59.94 fps"))
        left_out = _DROP_FRAME[count]
        if secs == 0 and part < left_out and minutes % 10:
            raise LabError(tr("“{words}” is left out in drop-frame timecode", words=text))
        frame -= left_out * (minutes - minutes // 10)
    return frame


def parse_time(text, fps):
    """The frame at a time that someone typed.

    ``62.5`` is seconds, ``1:02`` minutes and seconds, ``0:01:02.5`` has hours too, and
    ``00:01:02:12`` is a timecode.  A comma may stand for the point.
    """
    text = str(text).strip().replace(",", ".")
    if re.fullmatch(r"\d+:\d+:\d+[:;]\d+", text):
        return parse_timecode(text, fps)
    match = re.fullmatch(r"(?:(?:(\d+):)?(\d+):)?(\d+(?:\.\d*)?)\s*s?", text)
    if not match or (match[2] and float(match[3]) >= 60) or (match[1] and int(match[2]) >= 60):
        raise LabError(tr("“{words}” isn't a time such as 1:02, 0:01:02.5 or 62.5", words=text))
    whole = 3600 * int(match[1] or 0) + 60 * int(match[2] or 0) + Fraction(match[3].rstrip("."))
    return round(whole * frame_rate(fps))


def clock(frame, fps):
    """``H:MM:SS.mmm``: real time, as a player shows it."""
    thousandths = round(1000 * Fraction(frame) / frame_rate(fps))
    whole, part = divmod(thousandths, 1000)
    return f"{whole // 3600}:{whole // 60 % 60:02d}:{whole % 60:02d}.{part:03d}"


def percent(part, whole):
    """*part* as a percentage of the film's frames or the picture's pixels."""
    if whole <= 0:
        raise LabError(tr("A share of nothing can't be calculated"))
    return 100.0 * part / whole


def span_uncertainty(step_start=1, step_end=None):
    """By how many frames a duration can be wrong, at most.

    A boundary read from a volume that holds every k-th frame is known to within
    k frames; one checked on the film itself to within 1.  A duration has two.
    """
    step_end = step_start if step_end is None else step_end
    if min(step_start, step_end) < 1:
        raise LabError(tr("A step is at least one frame"))
    return step_start + step_end
