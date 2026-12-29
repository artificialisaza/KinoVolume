"""Shot lists from other programs: CSV tables and EDL files.

Reading and importing are two steps, so that the user can look at the shots first.
"""

import os
import re
from dataclasses import dataclass
from fractions import Fraction

from lab import LabError
from lab.model import TRANSITIONS, Shot
from lab.shots import forget_detection
from lab.tables import read_csv
from lab.units import frame_at, frame_rate, parse_timecode
from utils.language import tr

UNITS = ("frames", "seconds", "tenths", "timecode")

# How columns are called in the tables of this and other programs; the best first
_START = (("start_frame", "frames"), ("start frame", "frames"), ("start_s", "seconds"),
          ("start time (seconds)", "seconds"), ("start_timecode", "timecode"),
          ("start timecode", "timecode"), ("start", None), ("begin", None), ("in", None))
_END = (("end_frame", "frames"), ("end frame", "frames"), ("end_s", "seconds"),
        ("end time (seconds)", "seconds"), ("end_timecode", "timecode"),
        ("end timecode", "timecode"), ("end", None), ("stop", None), ("out", None))
_LENGTH = (("duration_s", "seconds"), ("length (seconds)", "seconds"),
           ("length (frames)", "frames"), ("shot length", None), ("duration", None),
           ("length", None), ("sl", None))


@dataclass(frozen=True)
class Columns:
    """What the columns of a table mean.

    Give *start*, with or without *end*, or only *length*.  *first* is the value that
    stands for the first frame of the film: 1 if frames are counted from 1, or a
    timecode such as 01:00:00:00.
    """

    start: str = ""
    end: str = ""
    length: str = ""
    unit: str = "seconds"
    end_included: bool = False          # the last frame of a shot, not the next one's first
    first: str = ""


@dataclass(frozen=True)
class ShotList:
    """What would be imported.  *problems* are for the user to read."""

    shots: tuple                        # Shot
    problems: tuple = ()


def guess_columns(table):
    """A first proposal, from the names of the columns and the first values."""
    names = {name.strip().lower(): name for name in table.columns}
    start, end, length = (_first(names, choices) for choices in (_START, _END, _LENGTH))
    if start and end and start[1] != end[1]:
        same = [(names[name], unit) for name, unit in _END if name in names and unit == start[1]]
        end = same[0] if same else end
    chosen = start or length
    if chosen is None:
        return Columns()
    unit = chosen[1] or _guess_unit(table.column(chosen[0]))
    return Columns(start[0] if start else "", end[0] if start and end else "",
                   "" if start else length[0], unit)


def _first(names, choices):
    return next(((names[name], unit) for name, unit in choices if name in names), None)


def _guess_unit(values):
    values = [value for value in values if value]
    if any(value.count(":") == 3 or ";" in value for value in values):
        return "timecode"
    if values and all(re.fullmatch(r"\d+", value.strip()) for value in values):
        return "frames"
    return "seconds"


def read_table(path, source, columns=None):
    """The shots in a CSV or TSV file."""
    table = read_csv(path)
    return shots_in(table, source, columns or guess_columns(table))


def shots_in(table, source, columns):
    """The shots in a table, for the film *source*."""
    if columns.unit not in UNITS:
        raise LabError(tr("“{unit}” isn't a unit of time", unit=columns.unit))
    for name in (columns.start, columns.end, columns.length):
        if name and name not in table.columns:
            raise LabError(tr("The table has no column “{name}”", name=name))
    if not columns.start and not columns.length:
        raise LabError(tr("Choose the column with the start of each shot, or with its length"))
    records, problems = table.records(), []
    read = _by_start if columns.start else _by_length
    spans = read(records, columns, source, problems)
    return _shot_list(spans, records, source, problems)


def _by_start(records, columns, source, problems):
    first = _frame(columns.first, columns.unit, source.fps) if columns.first else 0
    spans = []
    for number, record in enumerate(records):
        try:
            start = _frame(record[columns.start], columns.unit, source.fps) - first
            end = None
            if columns.end and record[columns.end]:
                end = (_frame(record[columns.end], columns.unit, source.fps) - first
                       + columns.end_included)
        except LabError as error:
            problems.append(tr("Row {value}: {error}", value=number + 2, error=error))
            continue
        spans.append([start, end, number])
    spans.sort(key=lambda span: span[0])
    for span, following in zip(spans, [*spans[1:], [source.frame_count]]):
        if span[1] is None:             # up to the next one
            span[1] = following[0]
    return spans


def _by_length(records, columns, source, problems):
    """One after another; from the sum each time, so that rounding doesn't add up."""
    spans, time, frame = [], Fraction(0), 0
    for number, record in enumerate(records):
        try:
            time += _amount(record[columns.length], columns.unit, source.fps)
        except LabError as error:
            problems.append(tr("Row {value}: {error}", value=number + 2, error=error))
            break                       # everything after it would be in the wrong place
        end = round(time)
        spans.append([frame, end, number])
        frame = end
    return spans


def _frame(text, unit, fps):
    """The frame that a cell names."""
    text = (text or "").strip()
    if unit == "timecode":
        return parse_timecode(text, fps)
    if unit == "frames":
        return round(_number(text))
    time = _time(text)
    return frame_at(time / 10 if unit == "tenths" else time, fps)


def _amount(text, unit, fps):
    """A length in frames, not rounded."""
    text = (text or "").strip()
    if unit == "timecode":
        return Fraction(parse_timecode(text, fps))
    number = _number(text) if unit == "frames" else _time(text) * frame_rate(fps)
    amount = number / 10 if unit == "tenths" else number
    if amount <= 0:
        raise LabError(tr("“{words}” isn't the length of a shot", words=text))
    return amount


def _number(text):
    if re.fullmatch(r"-?\d+,\d+", text):    # with a comma, as in Spanish or German
        text = text.replace(",", ".")
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise LabError(tr("“{words}” isn't a number",
                          words=text) if text else tr("the time is missing")) from None


def _time(text):
    """Seconds, or a time such as 1:02:03.5."""
    total = Fraction(0)
    for part in text.split(":"):
        total = 60 * total + _number(part)
    return total


def _shot_list(spans, records, source, problems, word=tr("Row"), first=2):
    shots, last = [], 0
    for start, end, number in spans:
        row = f"{word} {number + first}"
        if start < last:
            problems.append(tr("{row}: it begins before the shot before it has ended", row=row))
            start = last
        if start < 0 or start >= source.frame_count:
            problems.append(tr("{row}: it lies outside the film", row=row))
            continue
        if end > source.frame_count:
            # Files are often a frame or two shorter than a list says
            if end - source.frame_count > 2:
                problems.append(tr("{row}: it goes on after the end of the film", row=row))
            end = source.frame_count
        if end <= start:
            problems.append(tr("{row}: it has no length", row=row))
            continue
        record = records[number]
        transition = record.get("transition") or "cut"
        shots.append(Shot(
            source=source.id, start=start, end=end, label=record.get("label") or "",
            note=record.get("note") or "", tags=_tags(record.get("tags")),
            transition=transition if transition in TRANSITIONS else "cut"))
        last = end
    return ShotList(tuple(shots), tuple(problems))


def _tags(text):
    if isinstance(text, tuple):
        return text
    return tuple(tag.strip() for tag in (text or "").split(";") if tag.strip())


# -- EDL ----------------------------------------------------------------------------

_EVENT = re.compile(
    r"^\s*(\d+)\s+(\S+)\s+(\S+)\s+(C|D|W\d*|K\S*)\s*(\d+)?\s+"
    + r"\s+".join([r"(\d+:\d+:\d+[:;.]\d+)"] * 4))


def read_edl(path, source, first=None):
    """The shots of a CMX 3600 list, by their place in the finished film.

    *first* is the timecode of the film's first frame.  Without it, that is where the
    list begins.
    """
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as file:
            lines = file.read().splitlines()
    except OSError as error:
        raise LabError(tr("The list can't be opened: {value}",
                          value=error.strerror or error)) from None
    events, problems = [], []
    for number, line in enumerate(lines, 1):
        event = _EVENT.match(line)
        if event and "V" in event[3].upper():
            try:
                start, end = (parse_timecode(event[place], source.fps) for place in (8, 9))
            except LabError as error:
                problems.append(tr("Line {number}: {error}", number=number, error=error))
                continue
            if end > start:             # the outgoing half of a dissolve has no length
                events.append({"start": start, "end": end, "tags": _edl_tags(event[4]),
                               "black": event[2].upper() == "BL"})
        elif events and re.match(r"^\s*\*\s*FROM CLIP NAME:", line):
            events[-1]["label"] = line.split(":", 1)[1].strip()
    if not events:
        raise LabError(tr("{basename} has no cuts that can be read",
                          basename=os.path.basename(path)))
    events.sort(key=lambda event: event["start"])
    offset = events[0]["start"] if first is None else parse_timecode(first, source.fps)
    spans = [[event["start"] - offset, event["end"] - offset, number]
             for number, event in enumerate(events) if not event["black"]]
    return _shot_list(spans, events, source, problems, tr("Shot"), 1)


def _edl_tags(kind):
    return {"D": ("dissolve",), "W": ("wipe",)}.get(kind[0], ())


# -- into the project ---------------------------------------------------------------


def import_shots(history, source_id, shots):
    """Put a list in the place of all shots that a film has.  One step to undo."""
    if not shots:
        raise LabError(tr("The list has no shots"))
    with history.group(tr("Import shots")):
        history.delete(*(shot.id for shot in history.project.in_source("shots", source_id)))
        forget_detection(history, source_id)
        history.add(*shots)
