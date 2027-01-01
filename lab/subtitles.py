"""Subtitles as sections of a text track: SubRip (.srt) and WebVTT (.vtt).

Reading and importing are two steps, so that the user can look at the lines first, move them
and correct their speed.
"""

import html
import os
import re
from dataclasses import dataclass
from fractions import Fraction

from lab import LabError
from lab.units import clock, frame_at, frame_rate
from utils.language import counted, tr

ENDINGS = (".srt", ".vtt")
#: Speeds that films are shown at.  A list for 25 on a film with 23.976 runs away from it.
RATES = tuple(frame_rate(rate) for rate in (23.976, 24, 25, 29.97, 30))

_TIME = r"(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:[,.](\d+))?"
_ARROW = re.compile(rf"\s*{_TIME}\s*-->\s*{_TIME}(?:\s|$)")
_VOICE = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]+)>")
_MARKUP = re.compile(r"<[^<>]*>|\{\\[^}]*\}")
_OTHER_BLOCKS = ("NOTE", "STYLE", "REGION")
_TOLD = 5                       # moments that are named in a sentence about problems


@dataclass(frozen=True)
class Line:
    """What is said, with its time in seconds."""

    start: Fraction
    end: Fraction
    text: str


def read(path):
    """The :class:`Line` list of a file, in the order of time."""
    text = _text_of(path)
    lines = []
    for block in re.split(r"\n[ \t]*\n", text):
        rows = block.strip("\n").split("\n")
        at = next((index for index, row in enumerate(rows) if _ARROW.match(row)), None)
        if at is None or rows[0].split(" ")[0] in _OTHER_BLOCKS:
            continue
        times = _ARROW.match(rows[at]).groups()
        # Some programs leave out the empty line between two of them
        for index in range(at + 1, len(rows)):
            following = _ARROW.match(rows[index])
            if following:
                upto = index - 1 if rows[index - 1].strip().isdigit() else index
                _add(lines, times, rows[at + 1:upto])
                at, times = index, following.groups()
        _add(lines, times, rows[at + 1:])
    if not lines:
        raise LabError(tr("{name} has no subtitles that can be read",
                          name=os.path.basename(path)))
    return sorted(lines, key=lambda line: (line.start, line.end))


def _text_of(path):
    try:
        with open(path, "rb") as file:
            data = file.read()
    except OSError as error:
        raise LabError(tr("{name} can't be opened: {reason}", name=os.path.basename(path),
                          reason=error.strerror)) from None
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:          # what most programs on Windows wrote for decades
            text = data.decode("cp1252", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _add(lines, times, rows):
    text = " ".join(_VOICE.sub(r"\1: ", row).strip() for row in rows)
    text = " ".join(html.unescape(_MARKUP.sub("", text)).split())
    start, end = _seconds(times[:4]), _seconds(times[4:])
    if text and end > start:
        lines.append(Line(start, end, text))


def _seconds(parts):
    hours, minutes, whole, part = parts
    return (3600 * int(hours or 0) + 60 * int(minutes) + int(whole)
            + (Fraction(int(part), 10 ** len(part)) if part else 0))


def sections(lines, source, shift=0, made_for=None):
    """``([(start, end, text)], problems)`` in frames of a film.

    *shift* is in seconds, later if it is positive.  *made_for* is the speed of the film for
    which the lines were made, if it isn't the one of *source*: the times are then stretched.
    A track has one text at every moment, so a line ends where the next one begins.
    """
    fps, count = source.fps, source.frame_count
    factor = frame_rate(made_for) / fps if made_for else 1
    result, overlaps, outside = [], [], 0
    for line in lines:
        start, end = (_frame(time * factor + Fraction(shift), fps) for time in
                      (line.start, line.end))
        end = max(end, start + 1)
        if end <= 0 or start >= count:
            outside += 1
            continue
        start, end = max(start, 0), min(end, count)
        if result and start < result[-1][1]:
            before = result[-1]
            overlaps.append(start)
            if start <= before[0]:              # both begin together
                result[-1] = (before[0], max(before[1], end), f"{before[2]} / {line.text}")
                continue
            result[-1] = (before[0], start, before[2])
        result.append((start, end, line.text))
    problems = []
    if overlaps:
        places = ", ".join(clock(frame, fps)[:-4] for frame in overlaps[:_TOLD])
        problems.append(counted(
            len(overlaps),
            "1 line begins before the one ahead has ended, at {places}. The first one was "
            "shortened, or they became one",
            "{n} lines begin before the one ahead has ended: {places}{more}. The first one was "
            "shortened, or they became one", places=places,
            more="…" if len(overlaps) > _TOLD else ""))
    if outside:
        problems.append(counted(
            outside, "1 line is outside the film and was left out",
            "{n} lines are outside the film and were left out. Are they for another version of "
            "it?"))
    return result, problems


def _frame(time, fps):
    return frame_at(time, fps) if time >= 0 else -frame_at(-time, fps)
