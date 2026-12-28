"""The shown stretch of film as a block: planes at the crosshair, or solid from now on.

Sections are brackets under the block, regions with a time are tubes, points are pins.
"""

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QSizePolicy, QSlider, QVBoxLayout, QWidget)

from lab.coding import theme_spans
from lab.model import Shot
from lab.units import seconds
from ui.lab import style
from ui.lab.boxes import (
    VIEWS, Block, BoxCamera, Pictures, draw_crossing, draw_lines, draw_solid, place_under)
from ui.lab.canvas import image_of
from ui.preview.navigation import Navigation, NavigationSettings

_REACH = 8
_DRAG = 4
_LEVEL = 0.1                    # between two rows of brackets, as a share of the height
_TICK = 0.03
_MOST_NAMES = 60
_MOST_CUTS = 400


class Hand(Navigation):
    """The mouse of the main 3D view, and also a plain click."""

    clicked = Signal(QPointF, bool)     # place, and whether to add to what is chosen

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QEvent.KeyPress, QEvent.KeyRelease):
            return False                # there is no VTK here to be kept from them
        if kind == QEvent.MouseButtonPress:
            self._from = event.position() if event.button() == Qt.LeftButton else None
        elif kind == QEvent.MouseButtonRelease and getattr(self, "_from", None) is not None:
            moved = event.position() - self._from
            if abs(moved.x()) + abs(moved.y()) < _DRAG:
                self.clicked.emit(event.position(), bool(
                    event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)))
            self._from = None
        return super().eventFilter(watched, event)


class VolumeCanvas(QWidget):
    activated = Signal(str)

    def __init__(self, session, tools, service, parent=None):
        super().__init__(parent)
        self.session, self.tools, self._service = session, tools, service
        self.on_key = None
        self.camera = BoxCamera(self)
        self.solid = False
        self.names = True
        self.depth = 2.0                # in heights of the picture
        self._pictures = None
        self._planes = []
        self._targets = []              # (item id, points on the screen) that can be taken
        self.setMinimumSize(120, 80)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName("3D volume")
        self.hand = Hand(self, self.camera, NavigationSettings(), self)
        self.hand.clicked.connect(self._on_click)
        self.hand.picked.connect(self._on_double_click)
        self.camera.changed.connect(self.update)
        for signal in (session.changed, session.film_changed, session.replaced,
                       session.cursor.moved, session.selection_changed, session.marks_changed,
                       session.highlight_changed, session.window_changed,
                       tools.hidden_changed):
            signal.connect(self.update)
        service.changed.connect(self._look_again)

    def _look_again(self):
        self._pictures = None
        self.update()

    def set_solid(self, on):
        self.solid = on
        self.update()

    def set_names(self, on):
        self.names = on
        self.update()

    def set_depth(self, percent):
        self.depth = percent / 100
        self.update()

    def keyPressEvent(self, event):
        if self.on_key is None or not self.on_key(event):
            super().keyPressEvent(event)

    # -- the mouse --------------------------------------------------------------------

    def item_at(self, place):
        best, nearest = None, _REACH
        here = np.array([place.x(), place.y()])
        for item_id, points in self._targets:
            distance = _to_lines(here, points)
            if distance < nearest:
                best, nearest = item_id, distance
        return best

    def _on_click(self, place, several):
        item, chosen = self.item_at(place), self.session.selection
        if item is not None:
            rest = tuple(entry for entry in chosen if entry != item) if several else ()
            self.session.select(*rest, *(() if several and item in chosen else (item,)))
            return
        found = place_under(self.block(), self._planes, place) if self._planes else None
        if found is not None:
            self.session.go_to(*found)

    def _on_double_click(self, x, y):
        item = self.item_at(QPointF(x, y))
        if item is not None:
            self.activated.emit(item)

    # -- drawing ----------------------------------------------------------------------

    def block(self):
        source = self.session.source
        picture = source.width, source.height
        wide = source.width * float(source.pixel_aspect) / source.height
        size = wide, 1.0, self.depth
        scale = 0.92 * min(self.width(), self.height() * 1.15) / np.linalg.norm(size)
        middle = (self.width() / 2 + self.camera.shift[0],
                  self.height() / 2 + self.camera.shift[1])
        return Block(self.camera, middle, scale * self.camera.zoom, size, picture,
                     self.session.window)

    def paintEvent(self, _event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), style.BACKGROUND)
            if self.session.source is not None:
                painter.setRenderHint(QPainter.Antialiasing)
                self._paint(painter)
            self._draw_name(painter)

    def _paint(self, painter):
        block, volume = self.block(), self._service.volume
        self._planes, self._targets = [], []
        cursor, session = self.session.cursor, self.session
        start, end = session.window
        frame = min(max(cursor.frame, start), end - 1)
        draw_lines(painter, block, block.edges(), style.DIM, dark=False)
        if volume is not None:
            if self._pictures is None or self._pictures.volume is not volume:
                self._pictures = Pictures(volume, image_of)
            smooth = not self.camera.held
            if self.solid:
                self._planes = draw_solid(painter, block, self._pictures, frame, smooth)
                first = frame
            else:
                self._planes = draw_crossing(painter, block, self._pictures, frame, cursor.x,
                                             cursor.y, smooth)
                first = start
            if session.highlight:
                self._veil(painter, block, first, frame)
        self._draw_cuts(painter, block)
        names = [*self._draw_sections(painter, block), *self._draw_measurements(painter, block)]
        self._draw_front(painter, block, frame)
        if self.names:
            self._draw_names(painter, names)

    def _veil(self, painter, block, first, frame):
        """Darken what isn't in the themes that are shown alone."""
        here, gaps = first, []
        spans = [(start, end) for _, start, end in theme_spans(
            self.session.project, self.session.source_id, self.session.highlight)]
        for start, end in [*spans, (block.span[1], block.span[1])]:
            if start > here:
                gaps.append((here, min(start, block.span[1])))
            here = max(here, end)
        for axis, at, part in self._planes:
            if axis == "t":
                if any(start <= frame < end for start, end in gaps):
                    block.fill_plane(painter, axis, at, part, style.VEIL)
                continue
            for start, end in gaps:
                piece = part.intersected(QRectF(start, 0, end - start, part.bottom()))
                if not piece.isEmpty():
                    block.fill_plane(painter, axis, at, piece, style.VEIL)

    def _draw_front(self, painter, block, frame):
        """The frame that is shown, as a thin outline in the volume."""
        width, height = block.picture
        corners = [(frame, 0, 0), (frame, width, 0), (frame, width, height), (frame, 0, height)]
        draw_lines(painter, block, [pair for index in range(4) for pair in
                                    (corners[index], corners[(index + 1) % 4])],
                   style.ACCENT, 1.2, dark=False)

    def _side(self, block):
        """The column at whose edge the brackets hang: the one nearer to the viewer."""
        return block.picture[0] if not block.is_away("x") else 0

    def _draw_cuts(self, painter, block):
        start, end = block.span
        cuts = [frame for frame in self.session.cut_frames() if start < frame < end]
        if not cuts or len(cuts) > _MOST_CUTS:
            return
        width, height = block.picture
        side, down = self._side(block), height * 0.02
        draw_lines(painter, block, [place for cut in cuts for place in
                                    ((cut, side, height), (cut, side, height + down))],
                   style.TEXT, 1.0, dark=False)

    def _draw_sections(self, painter, block):
        """Brackets below the block, a row for each track and each theme."""
        session, project = self.session, self.session.project
        height, side = block.picture[1], self._side(block)
        chosen, names, level = set(session.selection), [], 1
        by_track = {}
        for item in project.in_source("annotations", session.source_id):
            by_track.setdefault(item.track, []).append(item)
        for track in project.tracks.values():
            if track.id in self.tools.hidden or not by_track.get(track.id):
                continue
            entries = []
            for item in by_track[track.id]:
                word = project.categories.get(item.category)
                text = " ".join(filter(None, (word.name if word else "", item.label)))
                entries.append((item.id, item.start, item.end, word.color if word else "", text))
            names += self._brackets(painter, block, side, height * (1 + _LEVEL * level), entries,
                                    chosen)
            level += 1
        rows = {}
        for group, start, end in theme_spans(project, session.source_id,
                                             session.highlight or None):
            rows.setdefault(group.id, []).append(("", start, end, group.color, group.code))
        for entries in rows.values():
            names += self._brackets(painter, block, side, height * (1 + _LEVEL * level), entries,
                                    chosen)
            level += 1
        spans = [(item.id, item.start, item.end, "", item.title)
                 for item in project.in_source("measurements", session.source_id)
                 if item.kind in ("time_span", "count")]
        spans += [(item.id, item.start, item.end, "", item.label) for item in session.selected()
                  if isinstance(item, Shot) and item.source == session.source_id]
        names += self._brackets(painter, block, side, height * (1 + _LEVEL * level), spans, chosen)
        return names

    def _brackets(self, painter, block, side, down, entries, chosen):
        low, high = block.span
        seen = [(item_id, max(start, low), min(end, high), color, text)
                for item_id, start, end, color, text in entries if start < high and end > low]
        if not seen:
            return []
        tick = block.picture[1] * _TICK
        points = block.places([place for _, start, end, _, _ in seen for place in
                               ((start, side, down - tick), (start, side, down),
                                (end, side, down), (end, side, down - tick))]).reshape(-1, 4, 2)
        by_color, names, before = {}, [], None
        for (item_id, _, _, color, text), corners in zip(seen, points):
            pixel = tuple(corners[1:3].round().ravel())
            if pixel == before:
                continue                # shorter than a pixel, there is one already
            before = pixel
            here = item_id in chosen
            by_color.setdefault((color, here), []).append(corners)
            if item_id:
                self._targets.append((item_id, corners))
            if text:
                middle = (corners[1] + corners[2]) / 2
                names.append((here, float(np.linalg.norm(corners[2] - corners[1])), middle, text,
                              style.color_of(color) if color else style.TEXT))
        for (color, here), group in by_color.items():
            lines = [QPointF(*corner) for corners in group for index in range(3)
                     for corner in corners[index:index + 2]]
            painter.setPen(QPen(style.color_of(color) if color else style.TEXT,
                                4.5 if here else 2.5, Qt.SolidLine, Qt.FlatCap))
            painter.drawLines(lines)
        return names

    def _draw_measurements(self, painter, block):
        session, names = self.session, []
        chosen = set(session.selection)
        low, high = block.span
        for item in session.project.in_source("measurements", session.source_id):
            if item.kind in ("time_span", "count") or item.end <= low or item.start >= high:
                continue
            here = item.id in chosen
            lines, at = self._lines_of(item, block)
            points = block.places(lines)
            self._targets.append((item.id, points.reshape(-1, 2)))
            draw_lines(painter, block, lines, style.ACCENT if here else style.TEXT,
                       1.8 if here else 1.1)
            place = block.places([at])[0]
            if item.kind == "point":
                painter.setPen(QPen(style.OUTLINE, 1))
                painter.setBrush(style.ACCENT if here else style.TEXT)
                painter.drawEllipse(QPointF(*points[0]), 3.5, 3.5)
                painter.setBrush(Qt.NoBrush)
            names.append((here, 30.0, place, item.title, style.TEXT))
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

    def _draw_names(self, painter, names):
        """What is chosen first, then the longest; a name that has no room is left out."""
        painter.setFont(style.small())
        metrics, taken = painter.fontMetrics(), []
        for here, _, place, text, color in sorted(
                names, key=lambda entry: (not entry[0], -entry[1]))[:4 * _MOST_NAMES]:
            text = metrics.elidedText(text, Qt.ElideRight, 150)
            box = QRectF(place[0] - metrics.horizontalAdvance(text) / 2 - 4, place[1] + 3,
                         metrics.horizontalAdvance(text) + 8, metrics.height() + 1)
            if not self.rect().contains(box.toRect()) or any(box.intersects(old)
                                                             for old in taken):
                continue
            taken.append(box)
            painter.fillRect(box, style.NAME)
            painter.setPen(style.TEXT if here else color)
            painter.drawText(box, Qt.AlignCenter, text)
            if len(taken) == _MOST_NAMES:
                break

    def _draw_name(self, painter):
        source = self.session.source
        title = "3D VOLUME"
        if source is not None:
            start, end = self.session.window
            title += f"  {seconds(end - start, source.fps):.1f} s deep"
        painter.setFont(style.small(11, True))
        width = painter.fontMetrics().horizontalAdvance(title) + 12
        painter.fillRect(QRectF(0, 0, width, 18), style.PANEL)
        painter.setPen(style.TEXT if self.hasFocus() else style.DIM)
        painter.drawText(QRectF(6, 0, width, 18), Qt.AlignVCenter, title)


def _to_lines(place, points):
    """The distance of a place from the nearest of some lines through *points*."""
    if len(points) == 1:
        return float(np.linalg.norm(points[0] - place))
    first, along = points[:-1], np.diff(points, axis=0)
    long = (along ** 2).sum(axis=1)
    share = np.clip(((place - first) * along).sum(axis=1) / np.where(long, long, 1), 0, 1)
    return float(np.linalg.norm(first + along * share[:, None] - place, axis=1).min())


class VolumeView(QWidget):
    """The canvas and its few settings."""

    def __init__(self, session, tools, service, parent=None):
        super().__init__(parent)
        self.canvas = VolumeCanvas(session, tools, service)
        self.view = QComboBox()
        self.view.addItems(["View…", *VIEWS])
        self.view.setAccessibleName("Look from")
        self.view.setToolTip("Look at the volume from a fixed side")
        self.view.activated.connect(self._on_view)
        self.solid = QCheckBox("Solid")
        self.solid.setToolTip("Show the film as a block that begins at the current frame.\n"
                              "Off: three planes that cross at the crosshair")
        self.solid.toggled.connect(self.canvas.set_solid)
        self.names = QCheckBox("Names")
        self.names.setChecked(True)
        self.names.setToolTip("Write names beside sections and measurements")
        self.names.toggled.connect(self.canvas.set_names)
        self.depth = QSlider(Qt.Horizontal)
        self.depth.setRange(30, 800)
        self.depth.setValue(200)
        self.depth.setFixedWidth(90)
        self.depth.setAccessibleName("Depth")
        self.depth.setToolTip("How deep the volume is drawn. This changes no measurement")
        self.depth.valueChanged.connect(self.canvas.set_depth)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 2, 6, 2)
        bar.setSpacing(8)
        for widget in (self.view, self.solid, self.names, QLabel("Depth"), self.depth):
            bar.addWidget(widget)
        bar.addStretch(1)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.canvas, 1)
        column.addLayout(bar)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def _on_view(self, index):
        if index:
            self.canvas.camera.view(self.view.itemText(index))
        self.view.setCurrentIndex(0)

    def state(self):
        camera = self.canvas.camera
        return {"solid": self.solid.isChecked(), "names": self.names.isChecked(),
                "depth": self.depth.value(), "yaw": camera.yaw, "pitch": camera.pitch,
                "zoom": camera.zoom}

    def restore(self, state):
        self.solid.setChecked(bool(state.get("solid", False)))
        self.names.setChecked(bool(state.get("names", True)))
        self.depth.setValue(int(state.get("depth", 200)))
        camera = self.canvas.camera
        for name in ("yaw", "pitch", "zoom"):
            setattr(camera, name, float(state.get(name, getattr(camera, name))))
        camera.changed.emit()
