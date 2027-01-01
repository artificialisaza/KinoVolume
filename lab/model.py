"""What a Lab project holds.

Items are never changed in place: a change makes a new item with the same id, which
is what makes undo exact.  Go through :class:`lab.history.History` to change a
project.  Spans are half-open: they cover ``start`` up to but not including ``end``.
"""

import re
import uuid
from dataclasses import dataclass, field, fields, replace
from datetime import datetime, timezone
from fractions import Fraction
from types import MappingProxyType

from lab import LabError
from lab.units import frame_rate
from models.time_map import TimeMap
from utils.language import tr

TRACK_KINDS = ("category", "text", "shots")
TRANSITIONS = ("cut", "fade")
ORIGINS = ("auto", "manual")
MEMBER_TYPES = ("span", "shot", "annotation", "measurement")

# What the geometry of each kind of measurement must have
GEOMETRY = MappingProxyType({
    "time_span": ("start", "end"),
    "point": ("frame", "x", "y"),
    "line": ("frame", "points"),                 # two of [x, y]
    "angle": ("frame", "points"),                # three; the second is the corner
    "region": ("frame", "x", "y", "width", "height"),
    "region_time": ("start", "end", "x", "y", "width", "height"),
    "box": ("start", "end", "x", "y", "width", "height"),
    "motion_slope": ("axis", "at", "points"),    # axis x or y; two of [frame, place]
    "count": ("start", "end", "count"),
})
_POINTS = {"line": 2, "angle": 3, "motion_slope": 2}
_TITLES = {
    "time_span": tr("Time span"), "point": tr("Point"), "line": tr("Line"),
    "angle": tr("Angle"), "region": tr("Region"), "region_time": tr("Region with a time"),
    "box": tr("Box"), "motion_slope": tr("Motion slope"), "count": tr("Count")}


def new_id():
    return str(uuid.uuid4())


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _need(condition, text):
    if not condition:
        raise LabError(text)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def _is_frame(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _check_span(what, start, end):
    _need(_is_frame(start) and _is_frame(end), tr("{what}: frames are whole numbers", what=what))
    _need(start >= 0, tr("{what} starts before the film, at frame {start}", what=what, start=start))
    _need(end > start, tr("{what} ends at frame {end}, before it has begun at {start}", what=what,
                          end=end, start=start))


def _check_color(what, color):
    _need(not color or re.fullmatch(r"#[0-9a-fA-F]{6}", color),
          tr("{what}: “{color}” isn't a colour such as #e06040", what=what, color=color))


@dataclass(frozen=True, kw_only=True)
class Item:
    """The part that everything in a project shares.

    *extra* keeps what a file held that this version doesn't know.
    """

    id: str = field(default_factory=new_id)
    created: str = field(default_factory=now)
    modified: str = ""
    label: str = ""
    note: str = ""
    tags: tuple = ()
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        _need(isinstance(self.id, str) and self.id, tr("An entry has no id"))
        _need(not isinstance(self.tags, str), tr("Tags are a list of words"))
        self._set("tags", tuple(str(tag) for tag in self.tags))
        if not self.modified:
            self._set("modified", self.created)
        self.check()

    def _set(self, name, value):
        object.__setattr__(self, name, value)

    def check(self):
        """Complain about values that can't be right in any project."""

    @property
    def title(self):
        """What to call it."""
        return self.label

    def changed(self, **values):
        """The same item with other values."""
        return replace(self, **{"modified": now(), **values})


@dataclass(frozen=True, kw_only=True)
class SourceRef(Item):
    """A film.  Where its file is stays on this computer, see :mod:`lab.films`."""

    name: str = ""                     # of the file
    fingerprint: str = ""
    size_bytes: int = 0
    fps: Fraction = Fraction(25)
    frame_count: int = 0
    width: int = 0
    height: int = 0
    pixel_aspect: Fraction = Fraction(1)   # width of a pixel / its height
    variable_rate: bool = False        # times are approximate
    accepted: tuple = ()               # differences of another file used instead
    label: str = ""                    # the title of the film
    director: str = ""
    year: int | None = None
    archive: str = ""

    def check(self):
        self._set("fps", frame_rate(self.fps))
        self._set("pixel_aspect", frame_rate(self.pixel_aspect))
        self._set("accepted", tuple(self.accepted))
        _need(self.frame_count > 0, tr("{title}: the film has no frames", title=self.title))
        _need(self.width > 0 and self.height > 0, tr("{title}: the film has no picture size",
                                                     title=self.title))
        _need(self.year is None or _is_frame(self.year), tr("The year is a whole number"))

    @property
    def title(self):
        return self.label or self.name or tr("Film")


@dataclass(frozen=True, kw_only=True)
class VolumeRef(Item):
    """A generated result: which part of a film it holds."""

    source: str
    mode: str = ""
    start: int
    end: int
    skip: int = 1
    reversed: bool = False
    crop: tuple = (0, 0, 0, 0)         # x, y, width, height; no size: the whole picture
    result_folder: str = ""

    def check(self):
        _check_span(tr("The volume"), self.start, self.end)
        _need(_is_frame(self.skip) and self.skip >= 1, tr("The volume: skip is at least 1"))
        crop = tuple(self.crop)
        _need(len(crop) == 4 and all(_is_frame(value) and value >= 0 for value in crop),
              tr("The volume: the crop needs x, y, width and height"))
        self._set("crop", crop)

    @property
    def title(self):
        return self.label or self.mode or tr("Volume")

    def time_map(self):
        """Which frame each of its layers holds."""
        return TimeMap(self.start, self.skip, -(-(self.end - self.start) // self.skip),
                       self.reversed)


@dataclass(frozen=True, kw_only=True)
class Category(Item):
    """One word of a fixed list, with its colour and key."""

    name: str
    color: str = ""
    key: str = ""

    def check(self):
        _need(self.name.strip(), tr("A category needs a name"))
        _check_color(self.name, self.color)
        _need(len(self.key) <= 1, tr("{name}: a key is one character", name=self.name))

    @property
    def title(self):
        return self.name


@dataclass(frozen=True, kw_only=True)
class Track(Item):
    """One aspect that is followed through the films, such as shot scale."""

    name: str
    kind: str = "category"
    categories: tuple = ()             # ids

    def check(self):
        _need(self.name.strip(), tr("A track needs a name"))
        _need(self.kind in TRACK_KINDS, tr("{name}: “{kind}” isn't a kind of track", name=self.name,
                                           kind=self.kind))
        self._set("categories", tuple(self.categories))

    @property
    def title(self):
        return self.name


@dataclass(frozen=True, kw_only=True)
class Annotation(Item):
    """A labelled section of a film.

    *origin* is "auto" for one that a program found and nobody has confirmed.  *confidence*
    says how sure it was, 0 to 1; what a person made has 1.
    """

    source: str
    track: str
    category: str = ""
    start: int
    end: int
    origin: str = "manual"
    confidence: float = 1.0

    def check(self):
        what = f"“{self.label}”" if self.label else tr("The section")
        _check_span(what, self.start, self.end)
        _need(self.origin in ORIGINS, tr("{what}: “{origin}” isn't a way to find it", what=what,
                                         origin=self.origin))
        _need(_is_number(self.confidence) and 0 <= self.confidence <= 1,
              tr("{what}: the confidence is between 0 and 1", what=what))

    def changed(self, **values):
        """The same section with other values.

        Whoever says where it is or what it is has looked at it: then it is theirs.
        """
        if self.origin == "auto" and "origin" not in values and any(
                getattr(self, name) != values[name]
                for name in ("category", "label", "start", "end") if name in values):
            values = {**values, "origin": "manual", "confidence": 1.0}
        return super().changed(**values)


@dataclass(frozen=True, kw_only=True)
class Measurement(Item):
    """Something measured, with where.

    *value* is the main result; *more* has the others: name -> [value, unit,
    uncertainty].
    """

    source: str
    kind: str
    geometry: dict
    value: float | None = None
    unit: str = ""
    uncertainty: float | None = None
    method: str = ""
    more: dict = field(default_factory=dict)

    def check(self):
        _need(self.kind in GEOMETRY, tr("“{kind}” isn't a kind of measurement", kind=self.kind))
        what = self.title
        for name in GEOMETRY[self.kind]:
            _need(name in self.geometry, tr("{what}: the {name} is missing", what=what, name=name))
        shape = dict(self.geometry)
        if self.kind in _POINTS:
            points = shape["points"]
            _need(len(points) == _POINTS[self.kind]
                  and all(len(p) == 2 and all(map(_is_number, p)) for p in points),
                  tr("{what} needs {points} points", what=what, points=_POINTS[self.kind]))
            shape["points"] = [list(point) for point in points]
        for name in ("x", "y", "width", "height", "at"):
            _need(name not in shape or _is_number(shape[name]),
                  tr("{what}: {name} is a number", what=what, name=name))
        if self.kind == "motion_slope":
            _need(shape["axis"] in ("x", "y"), tr("{what}: the axis is x or y", what=what))
            (first, _), (second, _) = shape["points"]
            _need(_is_frame(first) and _is_frame(second),
                  tr("{what}: frames are whole numbers", what=what))
            _need(first != second, tr("{what} needs two different moments", what=what))
        if "width" in shape:
            _need(shape["width"] > 0 and shape["height"] > 0, tr("{what} has no area", what=what))
        if self.kind == "count":
            _need(_is_frame(shape["count"]) and shape["count"] >= 0,
                  tr("{what}: a count is a whole number", what=what))
        self._set("geometry", shape)
        _check_span(what, self.start, self.end)

    @property
    def title(self):
        return self.label or _TITLES.get(self.kind, self.kind)

    @property
    def start(self):
        shape = self.geometry
        if self.kind == "motion_slope":
            return min(point[0] for point in shape["points"])
        return shape["start"] if "start" in shape else shape["frame"]

    @property
    def end(self):
        shape = self.geometry
        if self.kind == "motion_slope":
            return max(point[0] for point in shape["points"]) + 1
        return shape["end"] if "end" in shape else shape["frame"] + 1

    def corners(self):
        """Points in the picture that it touches, as (x, y)."""
        shape = self.geometry
        if self.kind == "motion_slope":
            places = [point[1] for point in shape["points"]]
            return [(place, shape["at"]) if shape["axis"] == "x" else (shape["at"], place)
                    for place in places]
        if "points" in shape:
            return [tuple(point) for point in shape["points"]]
        if "width" in shape:
            return [(shape["x"], shape["y"]),
                    (shape["x"] + shape["width"], shape["y"] + shape["height"])]
        return [(shape["x"], shape["y"])] if "x" in shape else []


@dataclass(frozen=True, kw_only=True)
class Shot(Item):
    """From one cut to the next.  *transition* is how it begins.

    *origin* and *confidence* are those of the cut at its beginning, and *found_at* is
    where a detection saw that cut: None if none did.
    """

    source: str
    start: int
    end: int
    transition: str = "cut"
    origin: str = "manual"
    confidence: float = 1.0
    found_at: int | None = None

    def check(self):
        _need(self.found_at is None or _is_frame(self.found_at),
              tr("The shot: frames are whole numbers"))
        _check_span(tr("The shot"), self.start, self.end)
        _need(self.transition in TRANSITIONS, tr("“{transition}” isn't a transition",
                                                 transition=self.transition))
        _need(self.origin in ORIGINS, tr("“{origin}” isn't an origin of a shot",
                                         origin=self.origin))
        _need(_is_number(self.confidence) and 0 <= self.confidence <= 1,
              tr("The confidence of a shot is between 0 and 1"))


@dataclass(frozen=True)
class Member:
    """A section in a group: a span of its own, or an item it refers to."""

    type: str
    source: str
    ref: str = ""
    start: int = 0
    end: int = 1

    def __post_init__(self):
        _need(self.type in MEMBER_TYPES, tr("“{type}” can't be in a group", type=self.type))
        _need(self.type == "span" or self.ref, tr("A member of a group refers to nothing"))
        _check_span(tr("The section in the group"), self.start, self.end)


@dataclass(frozen=True, kw_only=True)
class Group(Item):
    """A theme: sections from any film that belong together."""

    name: str
    code: str = ""                     # a short sign beside the colour
    color: str = ""
    key: str = ""
    members: tuple = ()

    def check(self):
        _need(self.name.strip(), tr("A theme needs a name"))
        _need(len(self.code) <= 3, tr("{name}: a code has at most three characters",
                                      name=self.name))
        _need(len(self.key) <= 1, tr("{name}: a key is one character", name=self.name))
        _check_color(self.name, self.color)
        self._set("members", tuple(self.members))

    @property
    def title(self):
        return self.name


@dataclass(frozen=True, kw_only=True)
class Chart(Item):
    """How to draw a chart; the numbers come from the project."""

    spec: dict

    def check(self):
        _need(isinstance(self.spec, dict), tr("A chart needs a description"))

    @property
    def title(self):
        return self.label or str(self.spec.get("kind", tr("Chart")))


# In the order in which an item can refer to others
COLLECTIONS = MappingProxyType({
    "sources": SourceRef, "volumes": VolumeRef, "categories": Category, "tracks": Track,
    "annotations": Annotation, "measurements": Measurement, "shots": Shot,
    "groups": Group, "charts": Chart,
})
_NAME_OF = {kind: name for name, kind in COLLECTIONS.items()}


@dataclass
class LabProject:
    """Films and everything known about them.  Each collection is id -> item."""

    id: str = field(default_factory=new_id)
    title: str = ""
    researcher: str = ""
    created: str = field(default_factory=now)
    modified: str = ""
    sources: dict = field(default_factory=dict)
    volumes: dict = field(default_factory=dict)
    categories: dict = field(default_factory=dict)
    tracks: dict = field(default_factory=dict)
    annotations: dict = field(default_factory=dict)
    measurements: dict = field(default_factory=dict)
    shots: dict = field(default_factory=dict)
    groups: dict = field(default_factory=dict)
    charts: dict = field(default_factory=dict)
    analysis_settings: dict = field(default_factory=dict)
    view_state: dict = field(default_factory=dict)
    extra: dict = field(default_factory=dict)

    def collection(self, item):
        """The dictionary that *item* belongs in."""
        try:
            return getattr(self, _NAME_OF[type(item)])
        except KeyError:
            raise LabError(tr("A project can't hold a {name}", name=type(item).__name__)) from None

    def find(self, item_id):
        """The item with this id, or None."""
        for name in COLLECTIONS:
            item = getattr(self, name).get(item_id)
            if item is not None:
                return item
        return None

    def items(self):
        for name in COLLECTIONS:
            yield from getattr(self, name).values()

    def in_source(self, name, source_id):
        """The items of one collection in one film, by time."""
        items = [item for item in getattr(self, name).values() if item.source == source_id]
        return sorted(items, key=lambda item: (item.start, item.end))

    def span_of(self, member):
        """Where a member of a group is now: ``(start, end)``."""
        item = self.find(member.ref) if member.ref else None
        return (item.start, item.end) if item is not None else (member.start, member.end)

    def track_of(self, category_id):
        """The track that offers a category, or None."""
        return next((track for track in self.tracks.values()
                     if category_id in track.categories), None)

    def check(self, item):
        """Complain if *item* doesn't fit the rest of the project."""
        if isinstance(item, Track):
            for category in item.categories:
                _need(category in self.categories, tr("{name}: one of its categories is missing",
                                                      name=item.name))
                owner = self.track_of(category)
                _need(owner is None or owner.id == item.id,
                      tr("{name}: “{name2}” belongs to another track", name=item.name,
                         name2=self.categories[category].name))
        elif isinstance(item, Group):
            for member in item.members:
                self._check_member(item, member)
        elif isinstance(item, SourceRef):
            for name in ("volumes", "annotations", "measurements", "shots"):
                for other in getattr(self, name).values():
                    _need(other.source != item.id or other.end <= item.frame_count,
                          tr("{title}: some data lies after its last frame", title=item.title))
        if not hasattr(item, "source"):
            return
        what = item.title or (tr("The shot") if isinstance(item, Shot) else tr("The section"))
        source = self.sources.get(item.source)
        _need(source is not None, tr("{what}: its film isn't in the project", what=what))
        _need(item.end <= source.frame_count,
              tr("{what} goes to frame {end}, but {title} has {frame_count}", what=what,
                 end=item.end, title=source.title, frame_count=source.frame_count))
        if isinstance(item, Annotation):
            track = self.tracks.get(item.track)
            _need(track is not None, tr("{what}: its track isn't in the project", what=what))
            _need(not item.category or item.category in track.categories,
                  tr("{what}: its category doesn't belong to {name}", what=what, name=track.name))
        elif isinstance(item, Measurement):
            for x, y in item.corners():
                _need(0 <= x <= source.width and 0 <= y <= source.height,
                      tr("{what} is outside the picture, at ({x:g}, {y:g})", what=what, x=x, y=y))
        elif isinstance(item, VolumeRef):
            x, y, width, height = item.crop
            _need(x + width <= source.width and y + height <= source.height,
                  tr("{what}: the crop is larger than the picture", what=what))

    def _check_member(self, group, member):
        source = self.sources.get(member.source)
        _need(source is not None, tr("{name}: the film of a section isn't in the project",
                                     name=group.name))
        if member.type == "span":
            _need(member.end <= source.frame_count,
                  tr("{name}: a section goes past the end of {title}", name=group.name,
                     title=source.title))
        else:
            item = getattr(self, member.type + "s").get(member.ref)
            _need(item is not None, tr("{name}: one of its sections is missing", name=group.name))
            _need(item.source == member.source, tr("{name}: a section names another film",
                                                   name=group.name))

    def check_all(self):
        """Complain about the first thing that is wrong in the whole project."""
        seen = set()
        for item in self.items():
            _need(item.id not in seen, tr("Two entries have the same id, {id}", id=item.id))
            seen.add(item.id)
            self.check(item)


def known_fields(kind):
    """The names of a class's own fields, without *extra*."""
    return tuple(entry.name for entry in fields(kind) if entry.name != "extra")
