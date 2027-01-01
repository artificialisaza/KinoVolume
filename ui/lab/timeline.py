"""The film from left to right: an overview, shots, tracks, themes and curves.

Only what is visible is drawn, and at most one line per pixel, so that a film with
thousands of shots stays quick.
"""

import math
from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy

from lab.coding import is_hidden, theme_spans
from lab.measure import SERIES
from lab.sections import envelope, limits
from lab.sound import HEARD, MEASURES, picture, tone_of
from lab.sound import TONES as _SEMITONES
from lab.units import seconds
from lab.wording import number
from ui.lab import style
from ui.lab.canvas import veil
from ui.lab.film_view import _DRAG, FilmView, _far, zoom_time
from ui.lab.on_volume import WordTarget
from utils.language import tr

GUTTER = 108                    # for the names of the rows
TONES = "tones"                 # shown among the curves: the picture of the tones
_RULER, _OVERVIEW, _ROW, _THEME, _CURVE, _TONES = 20, 22, 24, 11, 44, 72
_GAP = 3
_EDGE = 6                       # from an edge of the box in the overview, to take it
_NARROW = 3                     # below this many pixels a section is only a line
_TICK_ROOM = 84                 # pixels per written time
_HERTZ = 4000, 1000, 250        # written beside the picture of the tones
_QUIET = -60.0                  # LUFS at the bottom of the curve of the loudness


@dataclass
class _Row:
    kind: str                   # ruler, overview, shots, track, themes, curve, tones
    name: str
    height: int
    top: int = 0
    id: str = ""                # of the track, or the name of the feature
    items: list = field(default_factory=list)
    starts: object = None
    ends: object = None


class Timeline(WordTarget, FilmView):
    view = "timeline"

    def __init__(self, session, tools, parent=None):
        super().__init__(session, tools, parent)
        self.setAccessibleName(tr("Timeline"))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.features = ["brightness", "change_brightness"]     # shown as curves
        self._rows = None
        self._curves = {}
        self.setAcceptDrops(True)
        self._overview = None       # how the overview is being dragged, see _take_overview
        session.window_changed.connect(self._on_window)
        session.features_changed.connect(self._forget)
        tools.hidden_changed.connect(self._forget)
        session.selection_changed.connect(self._on_selection)

    # -- rows -------------------------------------------------------------------------

    def _forget(self):
        self._rows, self._curves = None, {}
        super()._forget()
        self.updateGeometry()

    def show_curves(self, names):
        """Which features are shown as curves."""
        self.features = list(names)
        self._forget()

    def show_curve(self, name, shown):
        """Show or hide one of ``lab.sound.MEASURES`` or :data:`TONES`."""
        kept = [other for other in self.features if other != name]
        self.show_curves([*kept, name] if shown else kept)

    def show_sound(self):
        """What the film sounds like, if none of it is shown yet."""
        if not any(name == TONES or name in HEARD for name in self.features):
            self.show_curves([*self.features, TONES, "loudness", "pitch"])

    def _on_window(self):
        self._curves = {}
        self.update()

    def _on_selection(self):
        """A chosen region brings its curve."""
        if self._region_items() != getattr(self, "_regions", None):
            self._rows, self._curves = None, {}
            self.updateGeometry()
            self.update()

    def _region_items(self):
        return [item.id for item in self._chosen_here()
                if getattr(item, "kind", "") in ("box", "region_time")
                and not is_hidden(item, self.tools.hidden)]

    def rows(self):
        if self._rows is not None:
            return self._rows
        session = self.session
        project, source = session.project, session.source_id
        rows = [_Row("ruler", tr("Time"), _RULER), _Row("overview", tr("Whole Film"), _OVERVIEW)]
        shots = project.in_source("shots", source) if source else []
        rows.append(self._with_items(_Row("shots", tr("Shots  {value}",
                                                      value=len(shots) or ''), _ROW), shots))
        sections = {}
        for item in (project.in_source("annotations", source) if source else []):
            if not is_hidden(item, self.tools.hidden):
                sections.setdefault(item.track, []).append(item)
        for track in project.tracks.values():
            if track.kind != "shots" and track.id not in self.tools.hidden:
                rows.append(self._with_items(_Row("track", track.name, _ROW, id=track.id),
                                             sections.get(track.id, [])))
        spans = [span for span in theme_spans(project, source)
                 if span[0].id not in self.tools.hidden]
        if spans:
            order = list(dict.fromkeys(group.id for group in project.groups.values()
                                       if any(span[0].id == group.id for span in spans)))
            row = _Row("themes", tr("Groups"), max(_ROW, _THEME * len(order) + 4))
            row.items = [(group, start, end, order.index(group.id)) for group, start, end in spans]
            rows.append(row)
        seen = session.features()
        for name in self.features:
            if name == TONES:
                if session.sound() is not None:
                    rows.append(_Row("tones", tr("Tones"), _TONES, id=name))
            elif session.values_of(name) is not None and (name in HEARD or seen.done.any()):
                rows.append(_Row("curve", MEASURES[name].label, _CURVE, id=name))
        self._regions = self._region_items()
        for item_id in self._regions:
            rows.append(_Row("region", project.find(item_id).title, _CURVE, id=item_id))
        top = 0
        for row in rows:
            row.top = top
            top += row.height + _GAP
        self._rows = rows
        return rows

    @staticmethod
    def _with_items(row, items):
        row.items = items
        row.starts = np.array([item.start for item in items], int)
        row.ends = np.array([item.end for item in items], int)
        return row

    def sizeHint(self):
        rows = self.rows()
        return QSize(600, rows[-1].top + rows[-1].height + _GAP)

    def minimumSizeHint(self):
        return QSize(300, self.sizeHint().height())

    def row_at(self, y):
        return next((row for row in self.rows() if row.top <= y < row.top + row.height + _GAP),
                    None)

    # -- places -----------------------------------------------------------------------

    def _wide(self):
        return max(1, self.width() - GUTTER)

    def pixels_per_frame(self):
        start, end = self.session.window
        return self._wide() / (end - start)

    def to_film(self, place):
        return self.session.window[0] + (place.x() - GUTTER) / self.pixels_per_frame(), 0.0

    def to_screen(self, across, down):
        return QPointF(GUTTER + (across - self.session.window[0]) * self.pixels_per_frame(),
                       down or 0.0)

    def shown_area(self):
        rows = self.rows()
        return QRectF(GUTTER, rows[2].top, self._wide(), self.height() - rows[2].top)

    def _in_overview(self, place):
        row = self.row_at(place.y())
        return row is not None and row.kind == "overview"

    def item_at(self, place):
        row = self.row_at(place.y())
        if row is None or place.x() < GUTTER:
            return None
        frame = self.to_film(place)[0]
        if row.kind in ("shots", "track") and row.items:
            reach = 2 / self.pixels_per_frame()
            place = int(np.searchsorted(row.starts, frame, side="right")) - 1
            for index in (place, place + 1):
                if 0 <= index < len(row.items) and (
                        row.starts[index] - reach <= frame < row.ends[index] + reach):
                    return row.items[index]
        if row.kind == "region":
            return self.session.project.find(row.id)
        return None

    def _handles(self):
        """The edges of a section, only in its own row."""
        rows = self.rows()
        for item, name, at in super()._handles():
            row = self._row_of(item, rows)
            if at is not None and row is not None and at.x() >= GUTTER - 1:
                yield item, name, QPointF(at.x(), row.top + row.height / 2)

    def _handle_at(self, place):
        row = self.row_at(place.y())
        best, nearest = None, 7
        for item, name, at in self._handles():
            if row is not None and self._row_of(item, self.rows()) is row and abs(
                    at.x() - place.x()) < nearest:
                best, nearest = (item, name), abs(at.x() - place.x())
        return best or self._edge_of_section(row, place)

    def _edge_of_section(self, row, place):
        """An edge that can be taken though its section isn't chosen.

        Not of a shot, because its edge is a cut that isn't moved by accident.
        """
        item = self.item_at(place) if row is not None and row.kind == "track" else None
        if item is None:
            return None
        ends = {name: self.to_screen(frame, 0).x()
                for name, frame in (("start", item.start), ("end", item.end))}
        name = min(ends, key=lambda name: abs(ends[name] - place.x()))
        if ends["end"] - ends["start"] < 4 * _EDGE or abs(ends[name] - place.x()) >= _EDGE:
            return None
        return item, name

    def _edge_of_marks(self, place):
        row = self.row_at(place.y())
        if self.session.marks is None or row is None or row.kind != "ruler":
            return None
        away = {name: abs(self.to_screen(frame, 0).x() - place.x())
                for name, frame in zip(("start", "end"), self.session.marks)}
        name = min(away, key=away.get)
        return name if away[name] < _EDGE else None

    @staticmethod
    def _row_of(item, rows):
        track = getattr(item, "track", None)
        kind = "track" if track else "shots" if hasattr(item, "transition") else "ruler"
        return next((row for row in rows if row.kind == kind and (not track or row.id == track)),
                    None)

    # -- marking with the mouse -------------------------------------------------------

    def _press_select(self, event):
        """Dragging over the empty part of a track marks a stretch, and so does Shift in the
        ruler; there the ends of the marks can be taken too."""
        place, row = event.position(), self.row_at(event.position().y())
        edge = self._edge_of_marks(place)
        empty = (row is not None and row.kind in ("track", "ruler")
                 and self.item_at(place) is None and self._handle_at(place) is None)
        if edge is not None:
            start, end = self.session.marks
            self._drag = ("marks", None, "", "", None, end if edge == "start" else start)
            return
        if empty and (row.kind == "track") != bool(event.modifiers() & Qt.ShiftModifier):
            across, _ = self._position(event, with_cursor=False)
            self.session.select()
            self._move_cursor(event)
            self._drag = ("marks", None, "", "", None, round(across))
            return
        super()._press_select(event)

    def _move_drag(self, event):
        if self._drag[0] != "marks":
            super()._move_drag(event)
            return
        if _far(event.position(), self._pressed) < _DRAG and not self._dragging:
            return
        self._dragging = True
        across, _ = self._position(event, with_cursor=False)
        other, count = self._drag[5], self.session.source.frame_count
        start, end = sorted((min(max(round(across), 0), count), other))
        if end > start:
            self.session.set_marks((start, end))
            self.session.cursor.set(min(max(round(across), start), end - 1))

    # -- words that are dropped here --------------------------------------------------

    def stretch_under(self, word_id, place):
        session = self.session
        row = self.row_at(place.y())
        if session.source is None or row is None or place.x() < GUTTER:
            return None
        frame = min(max(math.floor(self.to_film(place)[0]), 0), session.source.frame_count - 1)
        shot = session.shot_at(frame) if row.kind == "shots" else None
        return session.stretch_for(word_id, session.source_id, frame,
                                   (shot.start, shot.end) if shot else None)

    def _draw_ghost(self, painter, rows):
        word_id, (_, start, end) = self.ghost
        project = self.session.project
        word, track = project.categories.get(word_id), project.track_of(word_id)
        row = next((row for row in rows if row.id == track.id), None) if word else None
        left, right = self.to_screen(start, 0).x(), self.to_screen(end, 0).x()
        area = self.shown_area()
        painter.fillRect(QRectF(left, area.top(), right - left, area.height()), style.MARKED)
        if row is None:
            return
        box = QRectF(left, row.top + 2, max(2.0, right - left), row.height - 4)
        painter.fillRect(box, style.color_of(word.color, 190))
        painter.setPen(QPen(style.TEXT, 1, Qt.DashLine))
        painter.drawRect(box)
        painter.setFont(style.small())
        painter.setPen(style.text_on(QColor(word.color or style.NO_COLOR)))
        painter.drawText(box.adjusted(5, 0, -3, 0), Qt.AlignVCenter, word.name)

    # -- the mouse --------------------------------------------------------------------

    def mousePressEvent(self, event):
        if self.session.source is None:
            return
        if event.button() == Qt.LeftButton and self._in_overview(event.position()):
            self._overview = self._take_overview(event)
            self._drag_overview(event)
            return
        row = self.row_at(event.position().y())
        if event.position().x() < GUTTER:
            if row is not None and row.kind == "track":
                self.session.track_id = row.id
                self.session.selection_changed.emit()
            return
        super().mousePressEvent(event)

    def _overview_edge(self, place):
        """The edge of the shown stretch under the pointer: "start", "end" or None."""
        if not self._in_overview(place) or place.x() < GUTTER - _EDGE:
            return None
        scale = self._wide() / self.session.source.frame_count
        away = {name: abs(GUTTER + frame * scale - place.x())
                for name, frame in zip(("start", "end"), self.session.window)}
        name = min(away, key=away.get)
        start, end = self.session.window
        if (end - start) * scale < 3 * _EDGE and away[name] < _EDGE \
                and start * scale < place.x() - GUTTER < end * scale:
            return None                 # a narrow box is there to be moved
        return name if away[name] < _EDGE else None

    def _take_overview(self, event):
        """"move", an edge, or the frame at which a new stretch begins (with Shift)."""
        if event.modifiers() & Qt.ShiftModifier:
            return self._overview_frame(event.position())
        return self._overview_edge(event.position()) or "move"

    def _overview_frame(self, place):
        count = self.session.source.frame_count
        return min(max(round((place.x() - GUTTER) / self._wide() * count), 0), count)

    def _drag_overview(self, event):
        count = self.session.source.frame_count
        frame = (event.position().x() - GUTTER) / self._wide() * count
        start, end = self.session.window
        here = self._overview_frame(event.position())
        if self._overview == "start":
            self.session.set_window(min(here, end - 8), end)
            return
        if self._overview == "end":
            self.session.set_window(start, max(here, start + 8))
            return
        if self._overview != "move":
            if abs(here - self._overview) > 8:
                self.session.set_window(*sorted((here, self._overview)))
            return
        self.session.cursor.set(math.floor(frame))
        if end - start < count:
            first = round(frame - (end - start) / 2)
            self.session.set_window(first, first + end - start)

    def mouseMoveEvent(self, event):
        if self._overview is not None:
            self._drag_overview(event)
            return
        super().mouseMoveEvent(event)
        if not event.buttons() and self.session.source is not None and (
                self._overview_edge(event.position()) or self._edge_of_marks(event.position())):
            self.setCursor(Qt.SizeHorCursor)

    def mouseReleaseEvent(self, event):
        if self._overview is not None:
            self._overview = None
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._in_overview(event.position()):
            self.session.set_window(0, self.session.source.frame_count)
        else:
            super().mouseDoubleClickEvent(event)

    def zoom(self, factor):
        zoom_time(self.session, factor)

    # -- drawing ----------------------------------------------------------------------

    def paintEvent(self, _event):
        with QPainter(self) as painter:         # ended even if drawing fails
            self._paint(painter)

    def _paint(self, painter):
        painter.fillRect(self.rect(), style.BACKGROUND)
        if self.session.source is None:
            return
        rows = self.rows()
        painter.save()
        painter.setClipRect(QRectF(GUTTER, 0, self._wide(), self.height()))
        for row in rows:
            area = QRectF(GUTTER, row.top, self._wide(), row.height)
            if row.kind != "ruler":
                painter.fillRect(area, style.PANEL)
            getattr(self, f"_draw_{row.kind}")(painter, row, area)
        if self.session.highlight:
            veil(painter, self, self.session, self.shown_area())
        self._draw_marks(painter, rows)
        self._draw_chosen(painter, rows)
        if self.ghost is not None:
            self._draw_ghost(painter, rows)
        self._draw_cursor(painter)
        painter.restore()
        self.draw_live(painter)
        self._draw_names(painter, rows)

    def _draw_names(self, painter, rows):
        painter.fillRect(QRectF(0, 0, GUTTER - 4, self.height()), style.BACKGROUND)
        for row in rows:
            active = row.kind == "track" and row.id == self.session.track_id
            painter.setFont(style.small(11, active))
            painter.setPen(style.TEXT if active else style.DIM)
            box = QRectF(8, row.top, GUTTER - 14, min(row.height, _ROW))
            text = painter.fontMetrics().elidedText(row.name, Qt.ElideRight, int(box.width()))
            painter.drawText(box, Qt.AlignVCenter | Qt.AlignLeft, text)
            if active:
                painter.fillRect(QRectF(0, row.top, 3, row.height), style.ACCENT)
            if row.kind == "tones":
                painter.setFont(style.digits(10))
                painter.setPen(style.DIM)
                for hertz in _HERTZ:
                    y = _height_of(hertz, QRectF(0, row.top, 0, row.height))
                    painter.drawText(QRectF(8, y - 6, GUTTER - 14, 12), Qt.AlignRight,
                                     f"{hertz} Hz")
            if row.kind in ("curve", "region") and row.id in self._curves:
                low, high = self._curves[row.id][1] or (None, None)
                if row.kind == "curve" and MEASURES[row.id].unit == "Hz" and high is not None:
                    low, high = 2 ** low, 2 ** high
                painter.setFont(style.digits(10))
                painter.setPen(style.DIM)
                painter.drawText(QRectF(8, row.top + 18, GUTTER - 14, 12), Qt.AlignRight,
                                 number(high, 3))
                painter.drawText(QRectF(8, row.top + 31, GUTTER - 14, 12), Qt.AlignRight,
                                 number(low, 3))

    def _draw_ruler(self, painter, _row, area):
        fps = self.session.source.fps
        start, end = self.session.window
        first, last = seconds(start, fps), seconds(end, fps)
        room = (last - first) * _TICK_ROOM / self._wide()
        painter.setFont(style.digits(10))
        for moment, text in style.ruler(first, last, room):
            x = self.to_screen(moment * float(fps), 0).x()
            painter.setPen(style.LINE)
            painter.drawLine(QPointF(x, area.top() + 12), QPointF(x, area.bottom()))
            painter.setPen(style.DIM)
            painter.drawText(QPointF(x + 3, area.top() + 13), text)

    def _draw_overview(self, painter, _row, area):
        count = self.session.source.frame_count
        scale = area.width() / count
        shots = self.rows()[2]
        painter.setPen(style.SHOT)
        painter.drawLines(_upright(np.unique((shots.starts * scale).astype(int)) + GUTTER,
                                   area.top() + 5, area.bottom() - 5))
        for group, start, end in theme_spans(self.session.project, self.session.source_id,
                                             self.session.highlight or None):
            if group.id in self.tools.hidden:
                continue
            painter.fillRect(QRectF(GUTTER + start * scale, area.bottom() - 4,
                                    max(1.0, (end - start) * scale), 4),
                             style.color_of(group.color))
        start, end = self.session.window
        box = QRectF(GUTTER + start * scale, area.top() + 0.5, max(4.0, (end - start) * scale) - 1,
                     area.height() - 1)
        painter.setPen(QPen(style.DIM, 1))
        painter.setBrush(style.MARKED)
        painter.drawRect(box)
        painter.setBrush(Qt.NoBrush)
        x = GUTTER + (self.session.cursor.frame + 0.5) * scale
        painter.setPen(style.ACCENT)
        painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))

    def _visible(self, row):
        """Indices of the sections to draw: one for each pixel at which some begin."""
        start, end = self.session.window
        first = int(np.searchsorted(row.ends, start, side="right"))
        last = int(np.searchsorted(row.starts, end))
        if first >= last:
            return np.empty(0, int)
        pixels = np.floor((row.starts[first:last] - start) * self.pixels_per_frame())
        return first + np.unique(pixels, return_index=True)[1]

    def _draw_shots(self, painter, row, area):
        if not row.items:
            painter.setFont(style.small())
            painter.setPen(style.DIM)
            painter.drawText(area.adjusted(6, 0, 0, 0), Qt.AlignVCenter,
                             tr("No shots yet: use Analyse, or C to cut here"))
            return
        shown = self._visible(row)
        scale, start = self.pixels_per_frame(), self.session.window[0]
        left = GUTTER + (row.starts[shown] - start) * scale
        right = GUTTER + (row.ends[shown] - start) * scale
        wide = right - left > _NARROW
        for index in np.flatnonzero(wide):
            painter.fillRect(QRectF(left[index] + 1, area.top() + 3, right[index] - left[index] - 1,
                                    area.height() - 6), style.SHOT)
        painter.setPen(style.DIM)
        painter.drawLines(_upright(left, area.top() + 2, area.bottom() - 2))
        painter.setFont(style.digits(10))
        painter.setPen(style.TEXT)
        for index in np.flatnonzero(right - left > 34):
            shot = row.items[shown[index]]
            painter.drawText(QRectF(left[index] + 5, area.top(), right[index] - left[index] - 6,
                                    area.height()), Qt.AlignVCenter,
                             f"{shown[index] + 1}" + (" ?" if _unsure(shot) else ""))

    def _draw_track(self, painter, row, area):
        project = self.session.project
        scale, start = self.pixels_per_frame(), self.session.window[0]
        painter.setFont(style.small())
        for index in self._visible(row):
            item = row.items[index]
            word = project.categories.get(item.category)
            color = style.color_of(word.color if word else "")
            left = GUTTER + (item.start - start) * scale
            box = QRectF(left, area.top() + 2, max(1.0, (item.end - item.start) * scale - 1),
                         area.height() - 4)
            found = item.origin == "auto"
            painter.fillRect(box, QColor(color.red(), color.green(), color.blue(), 90) if found
                             else color)
            if found:                           # an outline: nobody has confirmed it yet
                painter.setPen(QPen(color, 1))
                painter.drawRect(box.adjusted(0.5, 0.5, -0.5, -0.5))
            if box.width() > 22:
                painter.setPen(style.TEXT if found else style.text_on(color))
                text = " ".join(filter(None, (word.name if word else "", item.label)))
                shown = box.intersected(area).adjusted(5, 0, -3, 0)
                painter.drawText(shown, Qt.AlignVCenter, painter.fontMetrics().elidedText(
                    text, Qt.ElideRight, int(shown.width())))

    def _draw_themes(self, painter, row, area):
        painter.setFont(style.small(10, True))
        for group, start, end, level in row.items:
            left, right = self.to_screen(start, 0).x(), self.to_screen(end, 0).x()
            if right < area.left() or left > area.right():
                continue
            top = area.top() + 2 + level * _THEME
            painter.fillRect(QRectF(left, top, max(1.5, right - left), _THEME - 1),
                             style.color_of(group.color))
        for level, group in {level: group for group, _, _, level in row.items}.items():
            painter.setPen(style.TEXT)
            painter.drawText(QPointF(area.left() + 2, area.top() + (level + 1) * _THEME),
                             group.code)

    def _draw_curve(self, painter, row, area):
        if row.id not in self._curves:
            values, span = self.session.values_of(row.id), None
            if MEASURES[row.id].unit == "Hz":           # an octave is the same step everywhere
                values = np.log2(values)
            elif row.id == "loudness":                  # or all is at the top because of silence
                values = np.maximum(values, _QUIET)
                span = _QUIET, float(np.nanmax(values, initial=_QUIET + 1))
            self._curves[row.id] = self._envelope(values, 0, span or limits(values), area)
        self._draw_envelope(painter, self._curves[row.id], area)

    def _draw_tones(self, painter, row, area):
        """The strength of each semitone, high ones at the top."""
        if row.id not in self._curves:
            shown = picture(self.session.sound().tones, *self.session.window, int(area.width()))
            grey = np.ascontiguousarray((shown * 235).astype(np.uint8))
            rows, columns = grey.shape
            self._curves[row.id] = QImage(grey.data, columns, rows, columns,
                                          QImage.Format_Grayscale8).copy()
        painter.save()
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(area, self._curves[row.id])
        painter.restore()

    def _draw_region(self, painter, row, area):
        """The brightness of a region in each frame."""
        item = self.session.project.find(row.id)
        curve = self.session.curve_of(item) if item is not None else None
        if curve is None:
            painter.setPen(style.DIM)
            painter.setFont(style.small())
            why = ("" if item is None else tr("Couldn't be measured")
                   if self.session.could_not_measure(item)
                   else tr("The film isn't on this computer")
                   if self.session.file_of(item.source) is None else tr("Measuring…"))
            painter.drawText(area.adjusted(6, 0, 0, 0), Qt.AlignVCenter, why)
            return
        if row.id not in self._curves:
            frames, rows = curve
            values = rows[:, SERIES.index("brightness")]
            first = int(frames[0])
            self._curves[row.id] = self._envelope(values, first, limits(values), area)
        self._draw_envelope(painter, self._curves[row.id], area)

    def _envelope(self, values, first, span, area):
        start, end = self.session.window
        columns = max(1, min(int(area.width()), 2 * (end - start)))
        before = max(0, first - start)
        values = np.asarray(values, float)
        part = values[max(0, start - first):max(0, end - first)]
        whole = np.full(end - start, np.nan)
        whole[before:before + len(part)] = part[:max(0, end - start - before)]
        return envelope(whole, 0, end - start, columns), span

    @staticmethod
    def _draw_envelope(painter, curve, area):
        (low, high), span = curve
        if span is None:
            return
        least, most = span
        scale = (area.height() - 6) / ((most - least) or 1)
        width = area.width() / len(low)
        known = ~np.isnan(low)
        x = area.left() + (np.arange(len(low)) + 0.5) * width
        top = area.bottom() - 3 - (high - least) * scale
        bottom = area.bottom() - 3 - (low - least) * scale
        painter.setPen(QPen(style.TEXT, 1))
        if width <= 1.01:
            painter.drawLines([QLineF(a, b, a, c + 0.6) for a, b, c in
                               zip(x[known], top[known], bottom[known])])
        edges = np.flatnonzero(np.diff(np.concatenate(([0], known.astype(int), [0]))))
        for first, last in zip(edges[::2], edges[1::2]):
            painter.drawPolyline(QPolygonF([QPointF(a, b) for a, b in
                                            zip(x[first:last], top[first:last])]))

    def _draw_marks(self, painter, rows):
        if self.session.marks:
            left, right = (self.to_screen(frame, 0).x() for frame in self.session.marks)
            area = self.shown_area()
            painter.fillRect(QRectF(left, 0, right - left, 3), style.TEXT)
            for x, way in ((left, 1), (right, -1)):         # ends that can be dragged
                painter.setPen(Qt.NoPen)
                painter.setBrush(style.TEXT)
                painter.drawPolygon(QPolygonF([QPointF(x, 0), QPointF(x + 7 * way, 0),
                                               QPointF(x, 12)]))
            painter.setBrush(Qt.NoBrush)
            painter.fillRect(QRectF(left, area.top(), right - left, area.height()), style.MARKED)

    def _draw_chosen(self, painter, rows):
        painter.setBrush(Qt.NoBrush)
        for item in self._chosen_here():
            row = self._row_of(item, rows)
            if row is None:
                continue
            left, right = self.to_screen(item.start, 0).x(), self.to_screen(item.end, 0).x()
            painter.setPen(QPen(style.TEXT, 2))
            painter.drawRect(QRectF(left, row.top + 1, max(2.0, right - left), row.height - 2))
            if row.kind == "ruler":
                area = self.shown_area()
                painter.fillRect(QRectF(left, area.top(), max(1.0, right - left), area.height()),
                                 style.MARKED)

    def _draw_cursor(self, painter):
        x = self.to_screen(self.session.cursor.frame + 0.5, 0).x()
        painter.setPen(QPen(style.ACCENT, 1.4))
        painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))



def _unsure(shot):
    """A cut that was found automatically and is worth a look."""
    return shot.origin == "auto" and shot.confidence < 0.5


def _upright(places, top, bottom):
    return [QLineF(x, top, x, bottom) for x in places]


def _height_of(hertz, area):
    """Where a tone is in the picture of the tones."""
    return area.bottom() - (float(tone_of(hertz)) + 0.5) / _SEMITONES * area.height()
