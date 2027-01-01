"""What the views of the Lab have in common: the tools, choosing, changing and snapping.

A view only says where a place of the film is on the screen.  What a drag means and what
it measures is decided in :mod:`lab.tools`.
"""

import math
from itertools import count

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPen
from PySide6.QtWidgets import QWidget

from lab import LabError
from lab.coding import is_hidden
from lab.model import Annotation, Measurement, Shot
from lab.tools import (
    TOOLS, VIEWS, constrain, geometry, handles, moved_handle, needs, shapes, shifted, snap,
    value_of)
from lab.wording import short
from lab.units import seconds
from ui.lab import style
from ui.lab.volume_drawing import EVERYTHING
from utils.language import tr

_REACH = 7                  # pixels from which something can be taken
_DRAG = 4                   # pixels after which a press is a drag
_drags = count()


class Tools(QObject):
    """Which tool is in hand, and whether places snap.  Shared by all views."""

    changed = Signal()
    stepped = Signal()                  # a point was given, or what was begun is over
    hidden_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current = TOOLS["select"]
        self.given = 0                  # how many points of a measurement there are already
        self.snapping = True
        self.hidden = frozenset()       # ids of tracks, words, groups, measurements
        self.shows = EVERYTHING         # kinds of marks in the volumes
        self.only = False               # volumes show only what is chosen
        self.marking = False            # dragging on a volume marks a stretch

    def take(self, name):
        if TOOLS[name] is not self.current:
            self.current, self.given = TOOLS[name], 0
            self.changed.emit()
            self.stepped.emit()

    def waits_for(self):
        """What the tool in hand needs next, in words."""
        steps = self.current.steps
        return steps[min(self.given, len(steps) - 1)]

    def step(self, given):
        """A view got a point, or ends with 0."""
        if given != self.given:
            self.given = given
            self.stepped.emit()

    def set_snapping(self, on):
        self.snapping = on
        self.changed.emit()

    def set_marking(self, on):
        if bool(on) != self.marking:
            self.marking = bool(on)
            self.changed.emit()

    def hide(self, ids):
        self.show(self.shows, ids, self.only)

    def show(self, shows, hidden, only=False):
        """Say which marks are drawn."""
        wanted = frozenset(shows), frozenset(hidden), bool(only)
        if wanted != (self.shows, self.hidden, self.only):
            self.shows, self.hidden, self.only = wanted
            self.hidden_changed.emit()


class FilmView(QWidget):
    """Base of the picture, the two slices and the timeline.

    A subclass sets :attr:`view` (see :data:`lab.tools.VIEWS`) and provides
    :meth:`to_film` and :meth:`to_screen`.
    """

    view = ""
    activated = Signal(str)             # double click on an item: its id

    def __init__(self, session, tools, parent=None):
        super().__init__(parent)
        self.session, self.tools = session, tools
        self.on_key = None              # the workspace answers keys
        self._points, self._snaps = [], []
        self._here = self._pointer = None   # position in the film, and on the screen
        self._hint = None               # frame that the pointer snapped to
        self._pressed = None
        self._drag = None               # what is being dragged, see _press_select
        self._dragging = False          # whether it has moved
        self._items = None
        self._edges = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        tools.changed.connect(self._on_tool)
        session.changed.connect(self._forget)
        session.film_changed.connect(self._forget)
        session.replaced.connect(self._forget)
        for signal in (session.cursor.moved, session.selection_changed, session.marks_changed,
                       session.highlight_changed):
            signal.connect(self.update)

    # -- for subclasses ---------------------------------------------------------------

    def to_film(self, place):
        raise NotImplementedError

    def to_screen(self, across, down):
        raise NotImplementedError

    def pixels_per_frame(self):
        """0 in a view without time."""
        return 0.0

    def step(self):
        """How many frames lie between two columns of the picture that is shown."""
        return 1

    def shown_area(self):
        return QRectF(self.rect())

    # -- what is there ----------------------------------------------------------------

    def _forget(self):
        self._items = self._edges = None
        self._drag = None if self._drag and not self.session.project.find(
            self._drag[1]) else self._drag
        self.update()

    def items(self):
        """The items of this film that can be seen in this view."""
        if self._items is None:
            self._items = [item for item in self.session.project.in_source(
                "measurements", self.session.source_id)
                if not is_hidden(item, self.tools.hidden)]
        return self._items

    def _chosen_here(self):
        """Chosen items of this film, also sections and shots."""
        return [item for item in self.session.selected()
                if getattr(item, "source", None) == self.session.source_id]

    def item_at(self, place):
        """The item under the pointer, or None."""
        where = self.session.place()
        chosen = set(self.session.selection)
        best, nearest = None, _REACH
        for item in self.items():
            shape = shapes(item, self.view, where)
            if shape is None or shape.form == "band":
                continue
            if not shape.here and item.id not in chosen:
                continue
            distance = self._distance(shape, place, item.id in chosen)
            if distance < nearest or (distance <= nearest and item.id in chosen):
                best, nearest = item, distance
        return best

    def _distance(self, shape, place, inside_counts):
        points = [self.to_screen(*point) for point in shape.points]
        if shape.form == "point":
            return math.hypot(place.x() - points[0].x(), place.y() - points[0].y())
        if shape.form == "rect":
            box = QRectF(*points).normalized()
            if inside_counts and box.contains(place):
                return 0.0
            corners = [box.topLeft(), box.topRight(), box.bottomRight(), box.bottomLeft()]
            points = [*corners, corners[0]]
        return min(_to_line(place, first, second) for first, second in zip(points, points[1:]))

    def _handles(self):
        """``(item, name, place on screen)`` for what is chosen."""
        where = self.session.place()
        for item in self._chosen_here():
            if is_hidden(item, self.tools.hidden):
                continue
            for name, (across, down) in handles(item, self.view, where).items():
                yield item, name, self.to_screen(across, down)

    def _handle_at(self, place):
        best, nearest = None, _REACH
        for item, name, at in self._handles():
            if at is None:
                continue
            down = 0 if name in ("start", "end") else place.y() - at.y()
            distance = math.hypot(place.x() - at.x(), down)
            if distance < nearest:
                best, nearest = (item, name), distance
        return best

    # -- snapping ---------------------------------------------------------------------

    def _targets(self):
        """Frames that a time can snap to, in order."""
        if self._edges is None:
            project, source = self.session.project, self.session.source_id
            edges = {0, self.session.source.frame_count if self.session.source else 0}
            for name in ("shots", "annotations"):
                for item in getattr(project, name).values():
                    if item.source == source:
                        edges.update((item.start, item.end))
            self._edges = np.array(sorted(edges))
        return self._edges

    def _snapped(self, across, event, with_cursor=True):
        """A position in time, and the frame it snapped to or None."""
        scale = self.pixels_per_frame()
        if VIEWS[self.view][0] != "t" or not self.tools.snapping or not scale or (
                event.modifiers() & Qt.AltModifier):
            return across, None
        edges = self._targets()
        place = np.searchsorted(edges, across)
        near = [int(edge) for edge in edges[max(0, place - 1):place + 1]]
        near += self.session.marks or ()
        if with_cursor:
            near.append(self.session.cursor.frame)
        return snap(across, near, scale)

    def _position(self, event, with_cursor=True):
        across, down = self.to_film(event.position())
        across, self._hint = self._snapped(across, event, with_cursor)
        return across, down

    def _rough(self, snaps):
        """The number of frames that a time on the screen can be off, 1 if it is exact."""
        if VIEWS[self.view][0] != "t" or all(snap is not None for snap in snaps):
            return 1
        scale = self.pixels_per_frame()
        return max(self.step(), math.ceil(1 / scale) if scale else 1)

    # -- the mouse --------------------------------------------------------------------

    def tool(self):
        """The tool in hand, or Select if that one can do nothing in this view."""
        current = self.tools.current
        return current if self.view in current.views else TOOLS["select"]

    def _on_tool(self):
        self.cancel()
        self.setCursor(Qt.ArrowCursor if self.tool().name == "select" else Qt.CrossCursor)

    def cancel(self):
        """Forget what was begun.  Returns whether there was something."""
        begun = bool(self._points) or self._drag is not None
        if self._points:
            self.tools.step(0)
        self._points, self._snaps, self._drag, self._dragging = [], [], None, False
        self._hint = self._pressed = None
        self.update()
        return begun

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or self.session.source is None:
            return
        if self.tool() is not self.tools.current:
            names = {"frame": tr("the picture"), "side": tr("the side slice"),
                     "top": tr("the top slice"),
                     "timeline": tr("the timeline")}
            views = tr(" or ").join(names[name] for name in self.tools.current.views)
            self.session.message.emit(tr("{title} works in {views}", title=self.tools.current.title,
                                         views=views))
        self._pressed = event.position()
        if self.tool().name == "select":
            self._press_select(event)
            return
        place = self._constrained(self._position(event), event)
        self._add_point(place)

    def _press_select(self, event):
        found = self._handle_at(event.position())
        if found is not None:
            item, name = found
            if item.id not in self.session.selection:
                self.session.select(item.id)
            self._drag = ("handle", item.id, name, tr("drag {next}", next=next(_drags)), item, None)
            return
        item = self.item_at(event.position())
        chosen = self.session.selection
        several = event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier)
        if item is not None and several:
            self.session.select(*(entry for entry in chosen if entry != item.id),
                                *(() if item.id in chosen else (item.id,)))
            return
        if item is not None and item.id in chosen and not isinstance(item, Shot):
            self._drag = ("move", item.id, "", tr("drag {next}", next=next(_drags)), item,
                          self.to_film(event.position()))
            return
        if item is not None:
            self.session.select(item.id)
        elif not several:
            self.session.select()
        self._drag = ("cursor", None, "", "", None, None)
        self._move_cursor(event)

    def _move_cursor(self, event):
        across, down = self._position(event, with_cursor=False)
        across, down = math.floor(across), math.floor(down)
        first, second = VIEWS[self.view]
        name = {"t": "frame", "x": "x", "y": "y"}
        values = {name[first]: across}
        if second:
            values[name[second]] = down
        self.session.cursor.set(**values)

    def mouseMoveEvent(self, event):
        if self.session.source is None:
            return
        self._pointer = event.position()
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self._move_drag(event)
            return
        if self.tool().name == "select":
            self._hint = None
            near = self._handle_at(event.position())
            self.setCursor(Qt.SizeAllCursor if near and near[1] not in ("start", "end")
                           else Qt.SizeHorCursor if near else Qt.ArrowCursor)
            self.hovered(event.position())
            return
        self._here = self._constrained(self._position(event), event)
        self.update()

    def hovered(self, place):
        """The pointer moved with nothing in hand."""

    def _move_drag(self, event):
        kind, item_id, name, key, item, start = self._drag
        if kind == "cursor":
            self._move_cursor(event)
            return
        if _far(event.position(), self._pressed) < _DRAG and not self._dragging:
            return
        self._dragging = True
        where = self.session.place()
        if kind == "handle":
            place = self._position(event)
            if event.modifiers() & Qt.ShiftModifier and getattr(item, "kind", "") == "line":
                other = item.geometry["points"][1 - int(name[1:])]
                place = constrain("line", (other[0] + 0.5, other[1] + 0.5), place)
            new = moved_handle(item, name, self.view, place, where)
            snaps = [self._hint]
        else:
            across, down = self.to_film(event.position())
            new = shifted(item, self.view, round(across - start[0]), round(down - start[1]),
                          where)
            snaps = [None]
        if isinstance(item, Measurement):
            self.session.reshape(item_id, self._with_step(new, snaps), key)
        else:
            self.session.move_span(item_id, *new, key=key)

    def _with_step(self, shape, snaps):
        """Note how exact a time is; a picture has no time to be wrong about."""
        if VIEWS[self.view][0] != "t" or "frame" in shape:
            return shape
        shape = {name: value for name, value in shape.items() if name != "step"}
        step = self._rough(snaps)
        return {**shape, "step": step} if step > 1 else shape

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        drag, moved = self._drag, self._dragging
        self._drag, self._dragging, self._hint = None, False, None
        if drag is not None and drag[0] == "move" and not moved:
            self._move_cursor(event)            # only a click on what was chosen already
            self._hint = None
        elif self._points and _far(event.position(), self._pressed) >= _DRAG:
            self._add_point(self._constrained(self._position(event), event))
        self.update()

    def mouseDoubleClickEvent(self, event):
        item = self.item_at(event.position()) if self.tool().name == "select" else None
        if item is not None:
            self.activated.emit(item.id)
        else:
            self.mousePressEvent(event)

    def leaveEvent(self, event):
        self._pointer = self._here = self._hint = None
        self.update()

    def _constrained(self, place, event):
        if self._points and event.modifiers() & Qt.ShiftModifier:
            return constrain(self.tool().name, self._points[-1], place)
        return place

    def _add_point(self, place):
        self._points.append(place)
        self._snaps.append(self._hint)
        self._here = place
        tool = self.tool()
        if len(self._points) < tool.points:
            self.tools.step(len(self._points))
            self.update()
            return
        points, snaps = self._points, self._snaps
        self._points, self._snaps, self._hint = [], [], None
        self.tools.step(0)
        shape = geometry(tool, self.view, points, self.session.place())
        if shape is not None:
            self.session.measure(tool.kind, self._with_step(shape, snaps))
        self.update()

    def wheelEvent(self, event):
        if VIEWS[self.view][0] == "t" and self.session.source is not None:
            if turn_time(self.session, event, self.to_film(event.position())[0],
                         self.pixels_per_frame()):
                event.accept()
                return
        event.ignore()

    def keyPressEvent(self, event):
        if self.on_key is None or not self.on_key(event):
            super().keyPressEvent(event)

    # -- drawing ----------------------------------------------------------------------

    def live(self):
        """What is being drawn: ``(measurement or None, words)``."""
        tool, here = self.tool(), self._here
        if tool.name == "select" or here is None:
            return None, ()
        points, snaps = [*self._points, here], [*self._snaps, self._hint]
        if tool.points == 2 and len(points) < 2 or tool.name == "angle" and len(points) < 3:
            if len(points) == 2:                # one side of an angle
                shape = geometry(TOOLS["line"], self.view, points, self.session.place())
                return (Measurement(source=self.session.source_id, kind="line",
                                    geometry=shape) if shape else None), ()
            return None, ()
        place, source = self.session.place(), self.session.source
        shape = geometry(tool, self.view, points, place)
        if shape is None:
            return None, ()
        shape = self._with_step(shape, snaps)
        item = Measurement(source=self.session.source_id, kind=tool.kind, geometry=shape)
        return item, self._words(item, source)

    def _words(self, item, source):
        shape = item.geometry
        if needs(item.kind) == "pictures":
            return (f"{seconds(item.end - item.start, source.fps):.2f} s",
                    tr("{shape} × {shape2} px", shape=shape['width'], shape2=shape['height']))
        shown = self.session.shown
        picture = (shown[2] if shown and shown[:2] == (source.id, item.start) else None)
        try:
            return tuple(short(item.kind, value_of(item.kind, shape, source, picture)).split(
                " · "))
        except LabError:
            return ()

    def draw_items(self, painter):
        """Measurements, what is chosen, and what is being drawn."""
        where = self.session.place()
        chosen = set(self.session.selection)
        for item in self.items():
            shape = shapes(item, self.view, where)
            if shape is None or shape.form == "band" and item.id not in chosen:
                continue
            if shape.here or item.id in chosen:
                self.draw_shape(painter, shape, item.id in chosen)
        for item in self._chosen_here():
            if isinstance(item, (Annotation, Shot)):
                shape = shapes(item, self.view, where)
                if shape is not None:
                    self.draw_shape(painter, shape, True)
        for _, name, at in self._handles():
            if at is not None and name not in ("start", "end"):
                painter.setPen(QPen(style.OUTLINE, 1))
                painter.setBrush(style.TEXT)
                painter.drawRect(QRectF(at.x() - 3, at.y() - 3, 6, 6))
        painter.setBrush(Qt.NoBrush)

    def draw_shape(self, painter, shape, chosen=False):
        color = style.ACCENT if chosen else style.TEXT
        kind = Qt.SolidLine if shape.here else Qt.DashLine
        points = [self.to_screen(*point) for point in shape.points]
        if shape.form == "band":
            area = self.shown_area()
            left, right = points[0].x(), points[1].x()
            painter.fillRect(QRectF(left, area.top(), right - left, area.height()), style.MARKED)
            for x in (left, right):
                style.draw_twice(painter, lambda x=x: painter.drawLine(
                    QPointF(x, area.top()), QPointF(x, area.bottom())), color, style=kind)
        elif shape.form == "rect":
            style.draw_twice(painter, lambda: painter.drawRect(QRectF(*points)), color, style=kind)
        elif shape.form == "point":
            x, y = points[0].x(), points[0].y()

            def cross():
                painter.drawLine(QPointF(x - 6, y), QPointF(x + 6, y))
                painter.drawLine(QPointF(x, y - 6), QPointF(x, y + 6))
                painter.drawEllipse(points[0], 4, 4)
            style.draw_twice(painter, cross, color)
        else:
            style.draw_twice(painter, lambda: painter.drawPolyline(points), color, style=kind)

    def draw_live(self, painter):
        item, words = self.live()
        if item is not None:
            shape = shapes(item, self.view, self.session.place())
            if shape is not None:
                self.draw_shape(painter, shape, True)
        if self._hint is not None:
            x = self.to_screen(self._hint, 0).x()
            painter.setPen(QPen(style.TEXT, 1, Qt.DotLine))
            area = self.shown_area()
            painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            words = (*words, tr("snapped to frame {hint}", hint=self._hint))
        if words and self._pointer is not None:
            style.draw_note(painter, self._pointer, words, QRectF(self.rect()))


def turn_time(session, event, frame, pixels_per_frame):
    """Scrolling moves through time, with ⌘ or Ctrl it zooms at the pointer."""
    delta = event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta() / 2
    start, end = session.window
    if event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
        zoom_time(session, 0.99 ** delta.y(), frame)
        return True
    along = delta.x() if abs(delta.x()) > abs(delta.y()) else (
        delta.y() if event.modifiers() & Qt.ShiftModifier else 0)
    if not along or not pixels_per_frame:
        return False
    move = round(-along / pixels_per_frame) or (-1 if along > 0 else 1)
    session.set_window(start + move, end + move)
    return True


def zoom_time(session, factor, frame=None):
    """Show *factor* times as much time; *frame* stays where it is."""
    start, end = session.window
    frame = session.cursor.frame if frame is None else frame
    if not start <= frame <= end:
        frame = (start + end) / 2
    length = max(8, (end - start) * factor)
    first = frame - (frame - start) * length / (end - start)
    session.set_window(round(first), round(first) + round(length))


def _far(first, second):
    return math.hypot(first.x() - second.x(), first.y() - second.y()) if second else 0.0


def _to_line(place, first, second):
    """The distance of a place from the line between two others."""
    across, down = second.x() - first.x(), second.y() - first.y()
    length = across * across + down * down
    along = 0.0 if not length else ((place.x() - first.x()) * across
                                    + (place.y() - first.y()) * down) / length
    along = min(max(along, 0.0), 1.0)
    return math.hypot(place.x() - first.x() - along * across,
                      place.y() - first.y() - along * down)
