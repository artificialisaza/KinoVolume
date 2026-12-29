"""The measurements, as plain functions.  ``plans/LAB_DESIGN.md`` has the reasons.

Each returns a :class:`Result`.  Its method says which formula was used; changing a
formula means raising the number after the slash.

Pictures are RGB, 8 bit.  Places are source pixels from the top left corner; a
region from x = 0 with a width of 10 covers columns 0 to 9.  Uncertainties are the
most that a reading can be off, not a statistical error.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from lab import LabError
from lab.units import frame_rate, percent, seconds, span_uncertainty
from utils.language import tr

LUMA = np.array([0.2126, 0.7152, 0.0722])     # ITU-R BT.709
READING = 0.5                                  # pixels: a point lies within its pixel


@dataclass(frozen=True)
class Result:
    """A value with its unit and how far it can be off.  None: not known."""

    value: float | None
    unit: str
    uncertainty: float | None
    method: str
    more: dict = field(default_factory=dict)   # name -> [value, unit, uncertainty]

    def fields(self):
        """What a :class:`lab.model.Measurement` keeps of it."""
        return {"value": self.value, "unit": self.unit, "uncertainty": self.uncertainty,
                "method": self.method, "more": self.more}


def brightness_of(pictures):
    """Brightness of each pixel, from 0 for black to 1 for white (BT.709 luma)."""
    return np.asarray(pictures)[..., :3] @ LUMA / 255.0


# -- time ---------------------------------------------------------------------------


def time_span(start, end, fps, frame_count, steps=(1, 1)):
    """How long a section is.  *steps*: how far apart the layers were it was read from."""
    if end <= start:
        raise LabError(tr("A section ends after its start"))
    frames, off = end - start, span_uncertainty(*steps)
    return Result(seconds(frames, fps), "s", seconds(off, fps), "time_span/1", {
        "frames": [frames, "frames", off],
        "share": [percent(frames, frame_count), "% of film", percent(off, frame_count)]})


def rate(count, start, end, fps):
    """How often something happens: events per minute."""
    minutes = time_span(start, end, fps, end).value / 60
    return Result(count / minutes, "per min", None, "count/1", {"count": [count, "", 0]})


def merged(spans):
    """The same time without overlaps: sorted spans that don't touch."""
    result = []
    for start, end in sorted(spans):
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return [tuple(span) for span in result]


def covered(spans):
    """Frames in any of the spans, each counted once."""
    return sum(end - start for start, end in merged(spans))


def common(spans, others):
    """The parts that lie in both lists."""
    first, second, result = merged(spans), merged(others), []
    i = j = 0
    while i < len(first) and j < len(second):
        start = max(first[i][0], second[j][0])
        end = min(first[i][1], second[j][1])
        if start < end:
            result.append((start, end))
        if first[i][1] < second[j][1]:
            i += 1
        else:
            j += 1
    return result


def coverage(spans, fps, frame_count):
    """Screen time of a category; overlapping sections count once."""
    frames = covered(spans)
    return Result(seconds(frames, fps), "s", None, "coverage/1", {
        "frames": [frames, "frames", None],
        "share": [percent(frames, frame_count), "% of film", None],
        "sections": [len(spans), "", 0]})


def overlap(spans, others, fps):
    """How much two sets of sections have in common, and what share of each that is."""
    both, first, second = covered(common(spans, others)), covered(spans), covered(others)
    either = first + second - both
    return Result(seconds(both, fps), "s", None, "overlap/1", {
        "of_first": [percent(both, first) if first else None, "%", None],
        "of_second": [percent(both, second) if second else None, "%", None],
        "of_either": [percent(both, either) if either else None, "%", None]})


# -- space --------------------------------------------------------------------------


def line(first, second, size, pixel_aspect=1):
    """Distance and direction in the picture.

    The angle goes counter-clockwise from the right, -180 to 180 degrees.  Pixels that
    aren't square are given their displayed width; lengths are then in units of the
    picture's height in pixels.
    """
    across = (second[0] - first[0]) * float(pixel_aspect)
    up = first[1] - second[1]
    length = math.hypot(across, up)
    if length == 0:
        raise LabError(tr("A line needs two different points"))
    width = size[0] * float(pixel_aspect)
    off = 2 * READING * math.hypot(float(pixel_aspect), 1)
    return Result(length, "px", off, "line/1", {
        "share_of_width": [percent(length, width), "% of width", percent(off, width)],
        "angle": [math.degrees(math.atan2(up, across)), "°", _turn(off, length)]})


def _turn(off, length):
    """The most that a line can turn when its ends are off by *off* together."""
    return math.degrees(math.asin(min(1.0, off / length)))


def angle(first, corner, second, pixel_aspect=1):
    """The angle between two lines that meet at *corner*, 0 to 180 degrees."""
    arms = []
    off = 0.0
    for point in (first, second):
        arm = (point[0] - corner[0]) * float(pixel_aspect), corner[1] - point[1]
        length = math.hypot(*arm)
        if length == 0:
            raise LabError(tr("An angle needs three different points"))
        arms.append(arm)
        off += _turn(2 * READING * math.hypot(float(pixel_aspect), 1), length)
    (ax, ay), (bx, by) = arms
    value = math.degrees(math.atan2(abs(ax * by - ay * bx), ax * bx + ay * by))
    return Result(value, "°", min(off, 180.0), "angle/1")


def motion_slope(first, second, axis, size, fps, step=1):
    """Speed in the picture, from two points (frame, place) on a moving edge.

    *axis* is "x" in the top slice and "y" in the side slice.  Only movement along that
    axis is measured.  It isn't a speed in the world: that also depends on the
    distance and on whether the camera moves.
    """
    if second[0] < first[0]:
        first, second = second, first
    frames, distance = second[0] - first[0], second[1] - first[1]
    if frames == 0:
        raise LabError(tr("Speed needs two different moments"))
    extent = size[0] if axis == "x" else size[1]
    per_frame = distance / frames
    # Each point lies somewhere within its cell of the slice: a pixel by a layer.
    # Both ends together can be off by one of each.
    off = ((abs(distance) + 2 * READING) / (frames - step) - abs(per_frame)
           if frames > step else None)
    each_second = float(frame_rate(fps))
    speed = per_frame * each_second
    of = "width" if axis == "x" else "height"
    fast_off = None if off is None else off * each_second
    return Result(speed, "px/s", fast_off, "motion_slope/1", {
        f"share_of_{of}": [percent(speed, extent), f"% of {of}/s",
                           None if off is None else percent(fast_off, extent)],
        "per_frame": [per_frame, "px/frame", off]})


def direction(slope):
    """In words, for the axis of a motion slope."""
    per_frame = slope.more["per_frame"][0]
    if per_frame == 0:
        return tr("still")
    if "share_of_width" in slope.more:
        return tr("to the right") if per_frame > 0 else tr("to the left")
    return tr("down") if per_frame > 0 else tr("up")


# -- light and colour ---------------------------------------------------------------


def point(picture, x, y):
    """The colour at a point: the mean of the 3 x 3 pixels around it."""
    height, width = picture.shape[:2]
    column, row = min(int(x), width - 1), min(int(y), height - 1)
    if not (0 <= column and 0 <= row):
        raise LabError(tr("The point is outside the picture"))
    part = picture[max(0, row - 1):row + 2, max(0, column - 1):column + 2, :3]
    return _light("point/1", part)


def region(picture, x, y, width, height):
    """Area, brightness, contrast and colour of a rectangle."""
    return _light("region/1", _cut(picture, x, y, width, height), area=picture.shape)


def _cut(picture, x, y, width, height):
    left, top = round(x), round(y)
    right, bottom = round(x + width), round(y + height)
    if left < 0 or top < 0 or right > picture.shape[1] or bottom > picture.shape[0]:
        raise LabError(tr("The region goes beyond the picture"))
    if right <= left or bottom <= top:
        raise LabError(tr("The region has no area"))
    return picture[top:bottom, left:right, :3]


def _light(method, part, area=None):
    light = brightness_of(part)
    red, green, blue = (float(value) for value in part.reshape(-1, 3).mean(axis=0))
    more = {"contrast": [float(light.std()), "", None],
            "red": [red, "", None], "green": [green, "", None], "blue": [blue, "", None]}
    if area is not None:
        more["area"] = [part.shape[0] * part.shape[1], "px²", None]
        more["share_of_picture"] = [
            percent(part.shape[0] * part.shape[1], area[0] * area[1]), "% of picture", None]
    return Result(float(light.mean()), "brightness", None, method, more)


SERIES = ("brightness", "contrast", "red", "green", "blue", "activity")


def region_through_time(pictures, x, y, width, height):
    """The same region in each picture: a row per picture, columns as in SERIES.

    *pictures* gives (frame, picture).  Activity is the mean change of brightness from
    the picture before; the first has none, which is NaN, not 0.  Returns
    ``(frames, rows)``.
    """
    frames, rows, before = [], [], None
    for frame, picture in pictures:
        part = _cut(picture, x, y, width, height)
        light = brightness_of(part)
        change = math.nan if before is None else float(np.abs(light - before).mean())
        frames.append(frame)
        rows.append([float(light.mean()), float(light.std()),
                     *(float(v) for v in part.reshape(-1, 3).mean(axis=0)), change])
        before = light
    if not frames:
        raise LabError(tr("There are no pictures to measure"))
    return np.array(frames, dtype=np.int64), np.array(rows)


def summary(frames, rows, method="region_time/1"):
    """The averages of :func:`region_through_time`, for a region or a box over time."""
    values = {}
    for name, column in zip(SERIES, rows.T):
        known = column[~np.isnan(column)]
        values[name] = float(known.mean()) if len(known) else None
    light = rows[:, 0]
    more = {name: [value, "", None] for name, value in values.items() if name != "brightness"}
    more |= {"darkest": [float(light.min()), "", None], "brightest": [float(light.max()), "", None],
             "pictures": [len(frames), "", 0]}
    return Result(values["brightness"], "brightness", None, method, more)
