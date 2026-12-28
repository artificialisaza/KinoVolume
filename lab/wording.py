"""Numbers as people read them: rounded, with their unit and how far they can be off.

Only for showing.  Tables and files keep the full precision.
"""

import math

from lab.measure import Result, direction
from lab.units import clock, timecode

NOT_KNOWN = "—"
_NAMES = {
    "frames": "Length", "share": "Share", "angle": "Angle", "share_of_width": "Share of width",
    "share_of_height": "Share of height", "per_frame": "Per frame", "area": "Area",
    "share_of_picture": "Share", "of_first": "Of first", "pictures": "Frames measured"}
_KINDS = {
    "time_span": "Duration", "point": "Brightness", "line": "Length", "angle": "Angle",
    "region": "Brightness", "region_time": "Brightness", "box": "Brightness",
    "motion_slope": "Speed in the picture", "count": "Rate"}
_DIGITS = 4
_GAP = "\u202f"              # a narrow space, every three digits


def number(value, digits=_DIGITS):
    """*value* with about this many significant digits, never in powers of ten."""
    if value is None or isinstance(value, float) and math.isnan(value):
        return NOT_KNOWN
    if isinstance(value, int):
        return f"{value:,}".replace(",", _GAP).replace("-", "−")
    size = 0 if value == 0 else math.floor(math.log10(abs(value)))
    text = f"{value:,.{min(6, max(0, digits - 1 - size))}f}".replace(",", _GAP)
    return text.replace("-", "−")


def with_unit(value, unit="", uncertainty=None):
    """For example ``12.40 s ± 0.08 s``.  No ± if nothing is known about it."""
    text = f"{number(value)} {_unit(unit)}".rstrip()
    if uncertainty and value is not None:
        text += f" ± {number(uncertainty, 2)} {_unit(unit)}".rstrip()
    return text


def _unit(unit):
    return "" if unit == "brightness" else unit


def main_name(kind):
    """What the main value of a measurement is called."""
    return _KINDS.get(kind, kind.replace("_", " ").capitalize())


def lines(kind, result):
    """``(name, text)`` for each value of a :class:`~lab.measure.Result` or measurement."""
    if result.value is None and not result.more:
        return [(main_name(kind), NOT_KNOWN)]
    text = with_unit(result.value, result.unit, result.uncertainty)
    if kind == "motion_slope" and result.value is not None:
        text += f" {direction(Result(result.value, result.unit, None, '', result.more))}"
    found = [(main_name(kind), text)]
    for name, (value, unit, uncertainty) in result.more.items():
        found.append((_NAMES.get(name, name.replace("_", " ").capitalize()),
                      with_unit(value, unit, uncertainty)))
    return found


def short(kind, result):
    """One line for beside the pointer: the first few values."""
    return " · ".join(text for _, text in lines(kind, result)[:3])


def moment(frame, fps):
    """A place in a film: timecode, clock and frame."""
    return f"{timecode(frame, fps)}   {clock(frame, fps)}   frame {frame}"


def change(row):
    """``(difference, ratio)`` of a :class:`lab.compare.Row` as text."""
    difference = NOT_KNOWN if row.difference is None else (
        "+" if row.difference > 0 else "") + number(row.difference)
    return difference, NOT_KNOWN if row.ratio is None else f"× {number(row.ratio, 3)}"
