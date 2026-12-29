"""Numbers as people read them: rounded, with their unit and how far they can be off.

Only for showing.  Tables and files keep the full precision.
"""

import math

from lab.measure import Result, direction
from lab.units import clock, timecode
from utils.language import tr

NOT_KNOWN = "—"
_NAMES = {
    "frames": tr("Length"), "share": tr("Share"), "angle": tr("Angle"),
    "share_of_width": tr("Share of width"),
    "share_of_height": tr("Share of height"), "per_frame": tr("Per frame"), "area": tr("Area"),
    "share_of_picture": tr("Share"), "of_first": tr("Of first"), "pictures": tr("Frames measured")}
_KINDS = {
    "time_span": tr("Duration"), "point": tr("Brightness"), "line": tr("Length"),
    "angle": tr("Angle"),
    "region": tr("Brightness"), "region_time": tr("Brightness"), "box": tr("Brightness"),
    "motion_slope": tr("Speed in the picture"), "count": tr("Rate")}
#: The units that have words; "s", "px" and "°" are the same everywhere
_UNITS = {
    "frames": tr("frames"), "per min": tr("per min"), "% of film": tr("% of film"),
    "% of width": tr("% of width"), "% of picture": tr("% of picture"),
    "% of width/s": tr("% of width/s"), "% of height/s": tr("% of height/s"),
    "px/frame": tr("px/frame"), "0 to 1": tr("0 to 1"), "0 to 100": tr("0 to 100"),
    "brightness": tr("brightness")}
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
    unit = "" if unit == "brightness" else unit_name(unit)
    text = f"{number(value)} {unit}".rstrip()
    if uncertainty and value is not None:
        text += f" ± {number(uncertainty, 2)} {unit}".rstrip()
    return text


def unit_name(unit):
    """A unit for people. Projects and tables keep the English one."""
    return _UNITS.get(unit, unit)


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
    return tr("{timecode}   {clock}   frame {frame}", timecode=timecode(frame, fps),
              clock=clock(frame, fps), frame=frame)


def change(row):
    """``(difference, ratio)`` of a :class:`lab.compare.Row` as text."""
    difference = NOT_KNOWN if row.difference is None else (
        "+" if row.difference > 0 else "") + number(row.difference)
    return difference, NOT_KNOWN if row.ratio is None else f"× {number(row.ratio, 3)}"
