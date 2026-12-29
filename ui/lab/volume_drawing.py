"""Draws a stretch of film with everything that is known about it, on any painter.

The view on the screen and the figures and videos that are saved use the same drawing.
It takes plain data, so that it can also work in the background.
"""

from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF, QTransform

from lab.coding import is_hidden, theme_spans
from lab.model import LabProject, Shot
from lab.units import seconds
from ui.lab import style
from ui.lab.boxes import Block, draw_crossing, draw_lines, draw_solid
from utils.language import tr

EVERYTHING = frozenset(("cuts", "sections", "groups", "measurements", "names"))
_LENGTHS = ("time_span", "count")       # measurements that are only a stretch of time
_LEVEL = 0.1                    # between two rows of brackets, as a share of the height
_ROOMY_LEVEL = 27               # the same in pixels, if names are written along the rows
_MOST_LEVEL = 0.2               # else the rows run away when time comes towards the viewer
_LOWEST = 1.2                   # heights that all rows together may take
_LEAST_LEVEL = 0.035
_TICK = 0.03
_MOST_NAMES = 60
_MOST_CUTS = 400
_BAR_STEPS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600)
_LONGEST_BAR = 0.4              # of the stretch that is shown
_SHORTEST_BAR = 24              # pixels; time that runs towards the viewer has no length


@dataclass(frozen=True)
class Inks:
    """The colours of what isn't the film and has no colour of its own."""

    ink: QColor
    dim: QColor
    label: QColor                       # behind names
    colored: bool = True                # write names in the colours of their words


SCREEN = Inks(style.TEXT, style.DIM, style.NAME)
PAPER = Inks(QColor("#1c1c1c"), QColor("#707070"), QColor(255, 255, 255, 215), False)


@dataclass(frozen=True)
class Scene:
    """What there is to see."""

    project: LabProject
    source_id: str
    span: tuple                         # frames
    place: tuple                        # frame, x, y
    solid: bool = False
    depth: float = 2.0                  # in heights of the picture
    cuts: tuple = ()
    highlight: frozenset = frozenset()
    selection: tuple = ()               # drawn thicker
    shots: tuple = ()                   # ids of the shots that get a bracket
    hidden: frozenset = frozenset()     # ids of tracks, words, groups and measurements
    shows: frozenset = EVERYTHING
    only: frozenset | None = None       # ids of the sections and measurements to draw
    bar: bool = False                   # a length with its number of seconds
    roomy: bool = False                 # rows far enough apart for names along them
    marks: tuple | None = None          # a marked stretch, tinted
    ghost: tuple | None = None          # (colour, (start, end)) of a word that is dragged here
    cursor: int | None = None           # a frame to outline besides the shown one
    reach: float | None = None          # the diagonal that fits, for one scale in many views

    @property
    def source(self):
        return self.project.sources[self.source_id]

    def takes(self, item):
        """Whether a section or a measurement is wanted, by itself and by its word."""
        return (self.only is None or item.id in self.only) and not is_hidden(item, self.hidden)

    def block(self, camera, width, height):
        """The block in a view of this size.  *camera*: a ``BoxCamera`` or ``Look``."""
        source = self.source
        wide = source.width * float(source.pixel_aspect) / source.height
        size = wide, 1.0, self.depth
        scale = 0.92 * min(width, height * 1.15) / (self.reach or np.linalg.norm(size))
        middle = width / 2 + camera.shift[0], height / 2 + camera.shift[1]
        return Block(camera, middle, scale * camera.zoom, size, (source.width, source.height),
                     self.span)


def _around(points):
    return QRectF(QPointF(*np.min(points, axis=0)), QPointF(*np.max(points, axis=0)))


def bar_seconds(scene):
    """A round number of seconds that the bar shows; None if the stretch is too short."""
    start, end = scene.span
    long = seconds(end - start, scene.source.fps)
    return next((step for step in reversed(_BAR_STEPS) if step <= long * _LONGEST_BAR), None)


def bar_text(length):
    if length >= 60:
        return tr("{value} min", value=length // 60)
    return f"{length:g} s"


def measured(scene, block):
    """A ``VolumeDrawing`` that knows how much room everything takes, without a picture."""
    image = QImage(1, 1, QImage.Format_ARGB32_Premultiplied)
    with QPainter(image) as painter:
        drawing = VolumeDrawing(scene, block, QRectF(-1e6, -1e6, 2e6, 2e6))
        drawing.draw(painter, None)
    return drawing


class VolumeDrawing:
    """Draws a scene once.  Afterwards it knows what is where."""

    def __init__(self, scene, block, area, inks=SCREEN):
        self.scene, self.block, self.area, self.inks = scene, block, QRectF(area), inks
        self.planes = []                # for ``boxes.place_under``
        self.targets = []               # (item id, points on the screen) that can be taken
        self.legend = []                # (colour, meaning) of what was drawn
        self.bar = None                 # both ends of the bar on the screen
        self.box = _around(block.places([place for line in block.edges() for place in line]))
        self.level = 1                  # rows of brackets so far, with one for the cuts
        self.rows = 0                   # rows that there will be

    def draw(self, painter, pictures, smooth=True):
        """*pictures* gives the planes, see ``boxes.Pictures``; None: only the lines."""
        scene, block = self.scene, self.block
        frame, x, y = scene.place
        draw_lines(painter, block, block.edges(), self.inks.dim, dark=False)
        if pictures is not None:
            if scene.solid:
                self.planes = draw_solid(painter, block, pictures, frame, smooth)
            else:
                self.planes = draw_crossing(painter, block, pictures, frame, x, y, smooth)
            if scene.highlight:
                self._veil(painter, frame if scene.solid else block.span[0])
            if scene.marks:
                self._tint(painter, scene.marks, style.MARKED)
            if scene.ghost:
                self._tint(painter, scene.ghost[1], style.color_of(scene.ghost[0], 150))
        if "cuts" in scene.shows:
            self._draw_cuts(painter)
        names = [*self._draw_sections(painter), *self._draw_measurements(painter)]
        self._draw_front(painter)
        self._taken = []
        if scene.bar:
            self._draw_bar(painter)
        if "names" in scene.shows:
            self._draw_names(painter, names)

    def _veil(self, painter, first):
        """Darken what isn't in the themes that are shown alone."""
        block, frame = self.block, self.scene.place[0]
        here, gaps = first, []
        spans = [(start, end) for _, start, end in theme_spans(
            self.scene.project, self.scene.source_id, self.scene.highlight)]
        for start, end in [*spans, (block.span[1], block.span[1])]:
            if start > here:
                gaps.append((here, min(start, block.span[1])))
            here = max(here, end)
        for axis, at, part in self.planes:
            if axis == "t":
                if any(start <= frame < end for start, end in gaps):
                    block.fill_plane(painter, axis, at, part, style.VEIL)
                continue
            for start, end in gaps:
                piece = part.intersected(QRectF(start, 0, end - start, part.bottom()))
                if not piece.isEmpty():
                    block.fill_plane(painter, axis, at, piece, style.VEIL)

    def _tint(self, painter, span, color):
        """Lay a colour over a stretch, and lines around its ends."""
        block = self.block
        start, end = max(span[0], block.span[0]), min(span[1], block.span[1])
        if start >= end:
            return
        for axis, at, part in self.planes:
            if axis == "t":
                if start <= self.scene.place[0] < end:
                    block.fill_plane(painter, axis, at, part, color)
                continue
            piece = part.intersected(QRectF(start, 0, end - start, part.bottom()))
            if not piece.isEmpty():
                block.fill_plane(painter, axis, at, piece, color)
        for frame in (start, end):
            self._outline(painter, frame, self.inks.ink)

    def _draw_front(self, painter):
        """The frame that is shown, as a thin outline in the volume."""
        cursor, (low, high) = self.scene.cursor, self.block.span
        if cursor is not None and low <= cursor < high:
            self._outline(painter, cursor, style.ACCENT)
        self._outline(painter, self.scene.place[0], style.ACCENT)

    def _outline(self, painter, frame, color):
        block = self.block
        width, height = block.picture
        corners = [(frame, 0, 0), (frame, width, 0), (frame, width, height), (frame, 0, height)]
        draw_lines(painter, block, [pair for index in range(4) for pair in
                                    (corners[index], corners[(index + 1) % 4])],
                   color, 1.2, dark=False)

    def side(self):
        """The column at whose edge the brackets hang: the one nearer to the viewer."""
        block = self.block
        return block.picture[0] if not block.is_away("x") else 0

    def _draw_cuts(self, painter):
        block = self.block
        start, end = block.span
        cuts = [frame for frame in self.scene.cuts if start < frame < end]
        if not cuts or len(cuts) > _MOST_CUTS:
            return
        width, height = block.picture
        side, down = self.side(), height * 0.02
        draw_lines(painter, block, [place for cut in cuts for place in
                                    ((cut, side, height), (cut, side, height + down))],
                   self.inks.ink, 1.0, dark=False)

    def _draw_sections(self, painter):
        """Brackets below the block, a row for each track and each theme."""
        rows = [row for entries in self._entries() for row in self._apart(entries)]
        self.rows = len(rows)
        return [name for row in rows for name in self._row(painter, row)]

    def _entries(self):
        """What belongs together: ``(id, start, end, colour, text, meaning)`` for each."""
        scene, project, shows = self.scene, self.scene.project, self.scene.shows
        by_track = {}
        for item in project.in_source("annotations", scene.source_id):
            if "sections" in shows and scene.takes(item):
                by_track.setdefault(item.track, []).append(item)
        for track in project.tracks.values():
            entries = []
            for item in by_track.get(track.id, ()):
                word = project.categories.get(item.category)
                text = " ".join(filter(None, (word.name if word else "", item.label)))
                entries.append((item.id, item.start, item.end, word.color if word else "", text,
                                word.name if word else ""))
            yield entries
        rows = {}
        if "groups" in shows:
            for group, start, end in theme_spans(project, scene.source_id,
                                                 scene.highlight or None):
                if group.id not in scene.hidden:
                    rows.setdefault(group.id, []).append(
                        ("", start, end, group.color, group.code, f"{group.code}  {group.name}"
                         if group.code != group.name else group.name))
        yield from rows.values()
        spans = [(item.id, item.start, item.end, "", self._name_of(item), "")
                 for item in project.in_source("measurements", scene.source_id)
                 if item.kind in _LENGTHS and "measurements" in shows and scene.takes(item)]
        chosen = [project.find(entry) for entry in scene.shots]
        yield spans + [(item.id, item.start, item.end, "", item.label, "") for item in chosen
                       if isinstance(item, Shot) and item.source == scene.source_id]

    def _name_of(self, item):
        """In a figure only what says something: a label, or how long a stretch is."""
        if item.label or not self.scene.roomy:
            return item.title
        if item.kind not in _LENGTHS:
            return ""
        return f"{seconds(item.end - item.start, self.scene.source.fps):.4g} s"

    def _apart(self, entries):
        """The entries in the shown stretch, in as few rows as nothing overlaps in."""
        low, high = self.block.span
        rows = []
        for entry in sorted((entry for entry in entries if entry[1] < high and entry[2] > low),
                            key=lambda entry: entry[1:3]):
            row = next((row for row in rows if row[-1][2] <= entry[1]), None)
            if row is None:
                rows.append([entry])
            else:
                row.append(entry)
        return rows

    def down(self, level=None):
        """How far down a row of brackets hangs, in pixels of the film."""
        level, high = self.level if level is None else level, self.block.picture[1]
        gap = _LEVEL
        if self.scene.roomy:
            line = np.subtract(*self.block.places([(1, 0, 0), (0, 0, 0)]))
            drop = np.subtract(*self.block.places([(0, 0, high), (0, 0, 0)]))
            long = float(np.linalg.norm(line))
            # What counts is how far a row is from the next one, not how far below it
            apart = abs(line[0] * drop[1] - line[1] * drop[0]) / long if long else 0
            gap = max(_LEVEL, min(_ROOMY_LEVEL / apart, _MOST_LEVEL)) if apart > 1 else _LEVEL
        if not self.scene.roomy and self.rows * gap > _LOWEST:
            gap = max(_LEAST_LEVEL, _LOWEST / self.rows)
        return high * (1 + gap * level)

    def _row(self, painter, entries):
        """One more row of brackets."""
        names = self._brackets(painter, self.side(), self.down(), entries)
        self.level += 1
        return names

    def _brackets(self, painter, side, down, entries):
        """Draw them and return the names that belong to them."""
        block, chosen = self.block, self.scene.selection
        low, high = block.span
        for *_, color, _, meaning in entries:
            if color and meaning and (color, meaning) not in self.legend:
                self.legend.append((color, meaning))
        seen = [(item_id, max(start, low), min(end, high), color, text)
                for item_id, start, end, color, text, _ in entries]
        tick = block.picture[1] * _TICK
        points = block.places([place for _, start, end, _, _ in seen for place in
                               ((start, side, down - tick), (start, side, down),
                                (end, side, down), (end, side, down - tick))]).reshape(-1, 4, 2)
        self.box = self.box.united(_around(points.reshape(-1, 2)))
        by_color, names, before = {}, [], None
        for (item_id, _, _, color, text), corners in zip(seen, points):
            pixel = tuple(corners[1:3].round().ravel())
            if pixel == before:
                continue                # shorter than a pixel, there is one already
            before = pixel
            here = item_id in chosen
            by_color.setdefault((color, here), []).append(corners)
            if item_id:
                self.targets.append((item_id, corners))
            if text:
                middle = (corners[1] + corners[2]) / 2
                names.append((here, float(np.linalg.norm(corners[2] - corners[1])), middle, text,
                              style.color_of(color) if color else self.inks.ink,
                              corners[2] - corners[1]))
        for (color, here), group in by_color.items():
            lines = [QPointF(*corner) for corners in group for index in range(3)
                     for corner in corners[index:index + 2]]
            painter.setPen(QPen(style.color_of(color) if color else self.inks.ink,
                                4.5 if here else 2.5, Qt.SolidLine, Qt.FlatCap))
            painter.drawLines(lines)
        return names

    def _draw_measurements(self, painter):
        scene, block, names = self.scene, self.block, []
        low, high = block.span
        for item in scene.project.in_source("measurements", scene.source_id):
            if (item.kind in _LENGTHS or item.end <= low or item.start >= high
                    or "measurements" not in scene.shows or not scene.takes(item)):
                continue
            here = item.id in scene.selection
            lines, at = self._lines_of(item, block)
            points = block.places(lines)
            self.box = self.box.united(_around(points))
            self.targets.append((item.id, points.reshape(-1, 2)))
            draw_lines(painter, block, lines, style.ACCENT if here else style.TEXT,
                       1.8 if here else 1.1)
            place = block.places([at])[0]
            if item.kind == "point":
                painter.setPen(QPen(style.OUTLINE, 1))
                painter.setBrush(style.ACCENT if here else style.TEXT)
                painter.drawEllipse(QPointF(*points[0]), 3.5, 3.5)
                painter.setBrush(Qt.NoBrush)
            name = self._name_of(item)
            if name:
                names.append((here, 30.0, place, name, self.inks.ink, None))
        return names

    @staticmethod
    def _lines_of(item, block):
        """Pairs of places to join, and where the name belongs."""
        shape = item.geometry
        low, high = block.span
        if "width" in shape:
            box = (shape["x"], shape["y"], shape["x"] + shape["width"],
                   shape["y"] + shape["height"])
            if "frame" in shape:
                lines = block.edges(shape["frame"], shape["frame"], box)
                lines = [line for line in lines if line[0] != line[1]][::2]
                start = shape["frame"]
            else:
                start = max(item.start, low)
                lines = block.edges(start, min(item.end, high), box)
            return [place for line in lines for place in line], (start, box[0], box[1])
        if item.kind == "point":
            place = (shape["frame"] + 0.5, shape["x"] + 0.5, shape["y"] + 0.5)
            top = (place[0], place[1], -block.picture[1] * 0.08)        # the head of the pin
            return [place, top], top
        if item.kind == "motion_slope":
            across = shape["axis"] == "x"
            places = [(frame + 0.5, at + 0.5, shape["at"] + 0.5) if across else
                      (frame + 0.5, shape["at"] + 0.5, at + 0.5) for frame, at in shape["points"]]
        else:
            places = [(shape["frame"] + 0.5, x + 0.5, y + 0.5) for x, y in shape["points"]]
        return [place for pair in zip(places, places[1:]) for place in pair], places[0]

    def _draw_bar(self, painter):
        """A round number of seconds beside the block.

        The projection is parallel, so the length holds everywhere along time.  The bar
        runs like the edges of the block that lie along time, outside of the lowest one.
        """
        block, length = self.block, bar_seconds(self.scene)
        if length is None:
            return
        start, end = block.span
        frames = length * float(self.scene.source.fps)
        along = np.subtract(*block.places([(start + frames, 0, 0), (start, 0, 0)]))
        long = float(np.linalg.norm(along))
        if long < _SHORTEST_BAR:
            return
        if along[0] < 0:
            along = -along
        away = np.array([-along[1], along[0]]) / long       # below, or left of a steep one
        width, height = block.picture
        rows = [(x, y) for x in (0, width) for y in (0, height)]
        if self.level > 1:
            rows.append((self.side(), self.down(self.level - 1)))
        edges = block.places([(frame, *row) for row in rows for frame in (start, end)])
        outermost = max(range(len(edges)), key=lambda index: float(edges[index] @ away))
        ends = edges[outermost // 2 * 2:][:2]
        first = min(ends, key=lambda place: float(place @ along))
        painter.setFont(style.small(12, True))
        metrics = painter.fontMetrics()
        named = "names" in self.scene.shows and self.level > 1
        first = first + away * (16 + (metrics.height() if named else 0))
        self.bar = first, first + along
        painter.setPen(QPen(self.inks.ink, 3, Qt.SolidLine, Qt.FlatCap))
        painter.drawLine(QPointF(*self.bar[0]), QPointF(*self.bar[1]))
        painter.setPen(QPen(self.inks.ink, 1, Qt.SolidLine, Qt.FlatCap))
        text = bar_text(length)
        middle = first + along / 2 + away * 6
        wide, high = metrics.horizontalAdvance(text) + 2, metrics.height()
        # As far from the bar as a box of this size has to be at this slope
        middle = middle + away * (abs(away[0]) * wide + abs(away[1]) * high) / 2
        box = QRectF(middle[0] - wide / 2, middle[1] - high / 2, wide, high)
        painter.drawText(box, Qt.AlignCenter, text)
        self._taken = [box.united(QRectF(QPointF(*np.minimum(*self.bar)),
                                         QPointF(*np.maximum(*self.bar))))
                       if abs(along[1]) < 0.3 * long else box]
        self.box = self.box.united(box).united(_around(self.bar))

    def _draw_names(self, painter, names):
        """What is chosen first, then the longest; a name that has no room is left out."""
        if self.scene.roomy:
            self._draw_names_along(painter, [name for name in names if name[5] is not None])
            names = [name for name in names if name[5] is None]
        painter.setFont(style.small())
        metrics, taken, count = painter.fontMetrics(), list(self._taken), 0
        for here, _, place, text, color, _ in sorted(
                names, key=lambda entry: (not entry[0], -entry[1]))[:4 * _MOST_NAMES]:
            text = metrics.elidedText(text, Qt.ElideRight, 150)
            box = QRectF(place[0] - metrics.horizontalAdvance(text) / 2 - 4, place[1] + 3,
                         metrics.horizontalAdvance(text) + 8, metrics.height() + 1)
            if not self.area.contains(box) or any(box.intersects(old) for old in taken):
                continue
            taken.append(box)
            self.box = self.box.united(box)
            painter.fillRect(box, self.inks.label)
            painter.setPen(color if self.inks.colored and not here else self.inks.ink)
            painter.drawText(box, Qt.AlignCenter, text)
            count += 1
            if count == _MOST_NAMES:
                break

    def _draw_names_along(self, painter, names):
        """Names below their brackets and in their direction, as in a technical drawing."""
        painter.setFont(style.small())
        metrics, taken, before = painter.fontMetrics(), [], painter.transform()
        for _, long, place, text, color, along in sorted(names, key=lambda entry: -entry[1]):
            if along[0] < 0:
                along = -along
            text = metrics.elidedText(text, Qt.ElideRight, max(150, int(long)))
            wide, high = metrics.horizontalAdvance(text) + 4, metrics.height()
            turned = QTransform()
            turned.translate(*place)
            if long > 1:
                turned.rotate(float(np.degrees(np.arctan2(along[1], along[0]))))
            box = QRectF(-wide / 2, 3, wide, high)
            shape = turned.map(QPolygonF(box))
            around = shape.boundingRect()
            if not self.area.contains(around) or any(
                    around.intersects(other) and shape.intersects(old) for old, other in taken):
                continue
            taken.append((shape, around))
            self.box = self.box.united(around)
            painter.setTransform(turned, True)
            painter.setPen(color if self.inks.colored else self.inks.ink)
            painter.drawText(box, Qt.AlignCenter, text)
            painter.setTransform(before)
            if len(taken) == _MOST_NAMES:
                break
