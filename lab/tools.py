"""What the drawing tools do, without any interface.

A view shows two of the three directions of a film: x and y in the picture and time t.
Places are written as ``(across, down)`` in the units of the film: frames and source
pixels.  Whole numbers name a frame or pixel; the edges of sections and regions lie
between them, at the beginning of the pixel or frame with that number.
"""

from dataclasses import dataclass

from lab import LabError
from lab import measure
from lab.model import Annotation, Measurement, Shot
from utils.language import tr

#: view -> its directions, across and down
VIEWS = {"frame": ("x", "y"), "side": ("t", "y"), "top": ("t", "x"), "timeline": ("t", None)}
SNAP_PIXELS = 6


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    key: str
    views: tuple
    points: int                 # how many it needs
    help: str
    kind: str = ""              # of the measurement it makes
    use: str = ""               # what it is for, in a few words
    steps: tuple = ()           # what it waits for: before the first point, after it, …


_OTHER_CORNER = tr("Drag to the opposite corner, or click there")
TOOLS = {tool.name: tool for tool in (
    Tool("select", tr("Select"), "V", tuple(VIEWS), 1,
         tr("Click to move the crosshair or choose something; drag what is chosen to change it"),
         use=tr("choose things and change them"),
         steps=(tr("Click to move the crosshair or choose something; drag what is chosen to "
                   "change it"),)),
    Tool("time_span", tr("Time span"), "T", ("side", "top", "timeline"), 2,
         tr("Drag over a stretch of time"), "time_span", tr("how long something lasts"),
         (tr("Click where it begins, in a slice or in the timeline"),
          tr("Drag to where it ends, or click there"))),
    Tool("point", tr("Point"), "P", ("frame", "side", "top"), 1,
         tr("Click to read the colour at a point (average of 3 × 3 pixels)"), "point",
         tr("the colour at a place"), (tr("Click a point in the picture or in a slice"),)),
    Tool("line", tr("Line"), "L", ("frame",), 2,
         tr("Drag in the picture: length and direction. Shift: level, upright or 45°"), "line",
         tr("length and direction"),
         (tr("Click the first point in the picture"),
          tr("Drag to the other end, or click there. Shift: level, upright or 45°"))),
    Tool("angle", tr("Angle"), "A", ("frame",), 3,
         tr("Three points in the picture; the second is the corner"), "angle",
         tr("between two directions"),
         (tr("Click the first point in the picture"), tr("Click the corner"),
          tr("Click the last point"))),
    Tool("region", tr("Region"), "R", ("frame",), 2,
         tr("Drag a rectangle: brightness, contrast and colour. Shift: a square"), "region",
         tr("light and colour of a part"),
         (tr("Click one corner in the picture"), _OTHER_CORNER)),
    Tool("motion_slope", tr("Motion slope"), "S", ("side", "top"), 2,
         tr("Drag along a moving edge in a slice. This is speed in the picture, not in the "
            "world: that also depends on the distance and on the camera"), "motion_slope",
         tr("how fast something moves"),
         (tr("Click on a moving edge in one of the slices"),
          tr("Drag along the edge, or click farther on it"))),
    Tool("box", tr("Box"), "B", ("frame", "side", "top"), 2,
         tr("Drag a region: it is measured in every frame of the marked time, or of the shot. "
            "In a slice, drag its time and extent"), "box", tr("a part through time"),
         (tr("Click one corner, in the picture or in a slice"), _OTHER_CORNER)),
)}
#: How they stand in a menu: to choose, for time, on the picture, in picture and time
TOOL_GROUPS = (("", ("select",)), (tr("Time"), ("time_span",)),
               (tr("On the picture"), ("point", "line", "angle", "region")),
               (tr("In picture and time"), ("motion_slope", "box")))


def tool_for_key(key):
    return next((tool for tool in TOOLS.values() if tool.key == key.upper()), None)


@dataclass(frozen=True)
class Place:
    """Where the crosshair is, in which film."""

    frame: int
    x: int
    y: int
    size: tuple                 # of the picture
    frame_count: int
    span: tuple = (0, 1)        # the time for a box drawn in the picture


# -- from a drag to a geometry --------------------------------------------------------


def cell(value, count):
    """The frame or pixel with a position, inside 0 to *count* - 1."""
    return min(max(int(value // 1), 0), count - 1)


def constrain(tool_name, first, second):
    """What Shift does to the second point."""
    across, down = second[0] - first[0], second[1] - first[1]
    if tool_name in ("line", "angle"):
        if abs(across) > 2.414 * abs(down):         # nearer to level than to 45 degrees
            return second[0], first[1]
        if abs(down) > 2.414 * abs(across):
            return first[0], second[1]
    if tool_name in ("line", "angle", "region"):
        longest = max(abs(across), abs(down))
        return (first[0] + (longest if across >= 0 else -longest),
                first[1] + (longest if down >= 0 else -longest))
    return second[0], first[1]                      # in a slice: the same place in time


def geometry(tool, view, points, place):
    """The geometry of a measurement for places in a view, or None if it has no extent.

    *points* are positions, not rounded.
    """
    if view not in tool.views:
        raise LabError(tr("{title} doesn't work in this view", title=tool.title))
    width, height = place.size
    if tool.name == "time_span":
        start, end = _stretch(points, place.frame_count)
        return {"start": start, "end": end} if end > start else None
    if tool.name == "point":
        across, down = points[0]
        if view == "frame":
            return {"frame": place.frame, "x": cell(across, width), "y": cell(down, height)}
        frame = cell(across, place.frame_count)
        if view == "side":
            return {"frame": frame, "x": place.x, "y": cell(down, height)}
        return {"frame": frame, "x": cell(down, width), "y": place.y}
    if tool.name in ("line", "angle"):
        cells = [[cell(across, width), cell(down, height)] for across, down in points]
        if any(first == second for first, second in zip(cells, cells[1:])) or len(
                cells) < tool.points:
            return None
        return {"frame": place.frame, "points": cells}
    if tool.name == "region":
        shape = _rectangle(points, width, height)
        return shape and {"frame": place.frame, **shape}
    if tool.name == "motion_slope":
        axis = VIEWS[view][1]
        cells = sorted([cell(across, place.frame_count),
                        cell(down, width if axis == "x" else height)] for across, down in points)
        if cells[0][0] == cells[-1][0]:
            return None
        return {"axis": axis, "at": place.y if axis == "x" else place.x, "points": cells}
    if tool.name == "box":
        if view == "frame":
            shape = _rectangle(points, width, height)
            return shape and {"start": place.span[0], "end": place.span[1], **shape}
        start, end = _stretch(points, place.frame_count)
        extent = height if view == "side" else width
        low, high = _edges([down for _, down in points], extent)
        if end <= start or high <= low:
            return None
        if view == "side":
            return {"start": start, "end": end, "x": 0, "y": low, "width": width,
                    "height": high - low}
        return {"start": start, "end": end, "x": low, "y": 0, "width": high - low,
                "height": height}
    raise LabError(tr("{title} makes no measurement", title=tool.title))


def _edges(places, extent):
    """The nearest edges between pixels, in order."""
    return sorted(min(max(round(place), 0), extent) for place in places)


def _stretch(points, count):
    return tuple(_edges([across for across, _ in points[:2]], count))


def _rectangle(points, width, height):
    left, right = _edges([across for across, _ in points[:2]], width)
    top, bottom = _edges([down for _, down in points[:2]], height)
    if right <= left or bottom <= top:
        return None
    return {"x": left, "y": top, "width": right - left, "height": bottom - top}


# -- the value of a geometry ----------------------------------------------------------


def needs(kind):
    """What a measurement is made of: "" for its geometry, "picture" or "pictures"."""
    return {"point": "picture", "region": "picture",
            "box": "pictures", "region_time": "pictures"}.get(kind, "")


def value_of(kind, shape, source, picture=None):
    """The :class:`lab.measure.Result` of a geometry.

    Its ``step`` says how many frames lay between the columns that a time was read from.
    """
    size, step = (source.width, source.height), shape.get("step", 1)
    if kind == "time_span":
        return measure.time_span(shape["start"], shape["end"], source.fps, source.frame_count,
                                 (step, step))
    if kind == "line":
        return measure.line(*shape["points"], size, source.pixel_aspect)
    if kind == "angle":
        return measure.angle(*shape["points"], source.pixel_aspect)
    if kind == "motion_slope":
        return measure.motion_slope(*shape["points"], shape["axis"], size, source.fps, step)
    if kind == "count":
        return measure.rate(shape["count"], shape["start"], shape["end"], source.fps)
    if picture is None:
        raise LabError(tr("The frame can't be read, so nothing can be measured"))
    if kind == "point":
        return measure.point(picture, shape["x"], shape["y"])
    if kind == "region":
        return measure.region(picture, shape["x"], shape["y"], shape["width"], shape["height"])
    raise LabError(tr("“{kind}” is measured through time", kind=kind))


# -- showing and changing what is there -----------------------------------------------


@dataclass(frozen=True)
class Shape:
    """Something to draw: *points* are positions, so the middle of a pixel is at .5.

    *form* is "line", "rect" (two corners), "band" (from one time to another) or "point".
    *here* says that it lies at the crosshair; otherwise it is drawn faintly.
    """

    form: str
    points: tuple
    here: bool = True


def shapes(item, view, place):
    """How an item looks in a view, or None if it can't be seen in it."""
    middle = 0.5
    if isinstance(item, (Annotation, Shot)) or item.kind in ("time_span", "count"):
        if view == "frame":
            return None
        return Shape("band", ((item.start, 0), (item.end, 0)))
    shape, kind = item.geometry, item.kind
    over_time = item.start <= place.frame < item.end
    if kind == "motion_slope":
        axis_view = "top" if shape["axis"] == "x" else "side"
        if view in ("timeline",):
            return Shape("band", ((item.start, 0), (item.end, 0)))
        if view == "frame":
            (x0, y0), (x1, y1) = item.corners()
            return Shape("line", ((x0 + middle, y0 + middle), (x1 + middle, y1 + middle)),
                         over_time)
        if view != axis_view:
            return None
        points = tuple((frame + middle, at + middle) for frame, at in shape["points"])
        return Shape("line", points, shape["at"] == (place.y if axis_view == "top" else place.x))
    if view == "timeline":
        return Shape("band", ((item.start, 0), (item.end, 0)))
    if view == "frame":
        if "width" in shape:
            left, top = shape["x"], shape["y"]
            return Shape("rect", ((left, top), (left + shape["width"], top + shape["height"])),
                         over_time)
        points = tuple((x + middle, y + middle) for x, y in item.corners())
        return Shape("point" if kind == "point" else "line", points, over_time)
    down = VIEWS[view][1]
    other, at = ("x", place.x) if down == "y" else ("y", place.y)
    if "width" in shape:
        low, extent = shape[down], shape["height" if down == "y" else "width"]
        across, wide = shape[other], shape["width" if other == "x" else "height"]
        return Shape("rect", ((item.start, low), (item.end, low + extent)),
                     across <= at < across + wide)
    if kind == "point":
        return Shape("point", ((item.start + middle, shape[down] + middle),), shape[other] == at)
    return None                                     # a line in the picture has no depth


def handles(item, view, place):
    """Where an item can be taken in a view: name -> position."""
    shape = shapes(item, view, place)
    if shape is None:
        return {}
    if shape.form == "band":
        return {"start": (item.start, None), "end": (item.end, None)}
    if shape.form == "rect":
        (left, top), (right, bottom) = shape.points
        return {f"{down}{across}": (x, y) for down, y in (("n", top), ("s", bottom))
                for across, x in (("w", left), ("e", right))}
    if isinstance(item, Measurement) and item.kind == "motion_slope" and view == "frame":
        return {}
    return {f"p{index}": point for index, point in enumerate(shape.points)}


def moved_handle(item, name, view, position, place):
    """The geometry after a handle was dragged to a position; for sections (start, end).

    The dragged edge stays on its side: a rectangle never turns inside out.
    """
    across, down = position
    if name in ("start", "end"):
        edge = min(max(round(across), 0), place.frame_count)
        start, end = item.start, item.end
        span = ((min(edge, end - 1), end) if name == "start" else (start, max(edge, start + 1)))
        return _with_span(item, span)
    shape = dict(item.geometry)
    width, height = place.size
    if name[0] == "p":
        index = int(name[1:])
        if item.kind == "point":
            return _moved_point(shape, view, position, place)
        points = [list(point) for point in shape["points"]]
        if item.kind == "motion_slope":
            extent = width if shape["axis"] == "x" else height
            new = [cell(across, place.frame_count), cell(down, extent)]
        else:
            new = [cell(across, width), cell(down, height)]
        others = [point for place_, point in enumerate(points) if place_ != index]
        same = (any(point[0] == new[0] for point in others) if item.kind == "motion_slope"
                else new in others)
        if same:
            return shape
        points[index] = new
        return {**shape, "points": points}
    return _resized(item, shape, name, view, across, down, place)


def _with_span(item, span):
    if isinstance(item, (Annotation, Shot)):
        return span
    return {**item.geometry, "start": span[0], "end": span[1]}


def _moved_point(shape, view, position, place):
    across, down = position
    width, height = place.size
    if view == "frame":
        return {**shape, "x": cell(across, width), "y": cell(down, height)}
    name, extent = VIEWS[view][1], height if VIEWS[view][1] == "y" else width
    return {**shape, "frame": cell(across, place.frame_count), name: cell(down, extent)}


def _resized(item, shape, name, view, across, down, place):
    width, height = place.size
    directions = VIEWS[view]
    for direction, value, last in ((directions[0], across, name[1] == "e"),
                                   (directions[1], down, name[0] == "s")):
        if direction == "t":
            if "start" not in shape:
                continue
            edge = min(max(round(value), 0), place.frame_count)
            if last:
                shape["end"] = max(edge, shape["start"] + 1)
            else:
                shape["start"] = min(edge, shape["end"] - 1)
            continue
        length, extent = ("width", width) if direction == "x" else ("height", height)
        edge = min(max(round(value), 0), extent)
        if last:
            shape[length] = max(1, edge - shape[direction])
        else:
            end = shape[direction] + shape[length]
            shape[direction] = min(edge, end - 1)
            shape[length] = end - shape[direction]
    return shape


def shifted(item, view, across, down, place):
    """An item moved as a whole, as far as the film and the picture allow.

    For sections that is their ``(start, end)``.
    """
    directions = VIEWS[view]
    frames = across if directions[0] == "t" else 0
    x = across if directions[0] == "x" else down if directions[1] == "x" else 0
    y = down if directions[1] == "y" else 0
    frames = min(max(frames, -item.start), place.frame_count - item.end)
    if isinstance(item, (Annotation, Shot)):
        return item.start + frames, item.end + frames
    shape = dict(item.geometry)
    corners = item.corners()
    if corners:
        extra = 0 if "width" in shape else 1        # the last pixel, or the edge after it
        xs, ys = [corner[0] for corner in corners], [corner[1] for corner in corners]
        x = min(max(x, -min(xs)), place.size[0] - extra - max(xs))
        y = min(max(y, -min(ys)), place.size[1] - extra - max(ys))
    for name in ("start", "end", "frame"):
        if name in shape:
            shape[name] += frames
    if item.kind == "motion_slope":
        along, across_it = (x, y) if shape["axis"] == "x" else (y, x)
        shape["points"] = [[frame + frames, at + along] for frame, at in shape["points"]]
        shape["at"] += across_it
    elif "points" in shape:
        shape["points"] = [[px + x, py + y] for px, py in shape["points"]]
    elif "x" in shape:
        shape["x"] += x
        shape["y"] += y
    return shape


# -- snapping -------------------------------------------------------------------------


def snap(position, targets, pixels_per_frame, reach=SNAP_PIXELS):
    """The nearest of *targets* within *reach* pixels: ``(position, target or None)``.

    Targets are whole frames in any order.
    """
    near = min(targets, key=lambda target: abs(target - position), default=None)
    if near is not None and abs(near - position) * pixels_per_frame <= reach:
        return near, near
    return position, None
