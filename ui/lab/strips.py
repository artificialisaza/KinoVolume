"""All films under each other as strips, with what they have in common in colour.

A topic (group, word or label, see ``lab.topics``) has the same colour in every film, bands
connect it from film to film, and the table below counts it.
"""

import numpy as np
from PySide6.QtCore import QEvent, QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QMenu, QScrollArea, QSplitter,
    QTableWidget, QTableWidgetItem, QToolButton, QToolTip, QVBoxLayout, QWidget)

from lab import topics
from lab.sections import envelope
from lab.units import clock, seconds
from lab.wording import number, with_unit
from ui.lab import style
from ui.lab.choices import Section, fill
from ui.lab.on_volume import WordTarget
from ui.lab.side_panel import swatch
from ui.widgets.short_label import ShortLabel
from utils.language import tr

_NAMES = 150                    # pixels for the titles
_EDGE = 12
_GREY = 16                      # height of the brightness, and how much it may grow
_GREY_MORE = 16
_LANE = 13                      # height of a line of sections, and how much it may grow
_LANE_MORE = 9
_BETWEEN = 14
_FOR_BANDS = 34                 # the same with bands from film to film, which may grow
_BANDS_MORE = 120
_MOST_BANDS = 400
_NO_BANDS = "none"
_DRAG = 4
_REACH = 3
_LEAST_SEEN = 0.5               # seconds that are at least on the screen
_TICK_ROOM = 90                 # pixels between two times
_MOST_CUTS = 1500


class StripsCanvas(WordTarget, QWidget):
    """Keys: arrows go from section to section and film to film, Return opens."""

    opened = Signal(object)             # a Section; one without length is a film
    focused = Signal()                  # another topic is looked at
    renewed = Signal()
    moved = Signal()                    # another part of the time is on the screen

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.on_key = None
        self.in_percent = False
        self.at = None                  # the section that the keys are on
        self.key = topics.NAMES         # what the lines are, see lab.topics
        self.how = topics.IN_ORDER      # what the bands connect
        self.topics = []
        self.focus = ""                 # id of the topic that is looked at alone
        self.zoom = 1.0                 # 1: the longest film fills the width
        self.left = 0.0                 # pixels that are beyond the left edge
        self.lined_up = False           # films begin with the topic, not with themselves
        self._from = None               # frame where a drag along a film began
        self._lanes = {}
        self._grey_high, self._lane, self._more = _GREY, _LANE, 0.0     # see _fill_height
        self._strips = {}               # source id -> its grey picture
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName(tr("Films as strips"))
        for signal in (session.changed, session.replaced, session.highlight_changed,
                       session.films_changed):
            signal.connect(self.renew)
        self.setAcceptDrops(True)
        for signal in (session.film_changed, session.selection_changed, session.cursor.moved,
                       session.marks_changed):
            signal.connect(self.update)
        session.features_changed.connect(self._forget)
        self.renew()

    def _forget(self):
        self._strips = {}
        self.update()

    def show_key(self, key):
        self.key = key
        self.renew()

    def connect_by(self, how):
        """Connect sections by ``IN_ORDER``, ``EVERY`` or not at all."""
        self.how = how
        self.renew()

    def look_at(self, topic_id):
        """Bring a topic into focus; "" lets all be equal again."""
        if topic_id != self.focus:
            self.focus = topic_id
            if self.lined_up:
                self._settle()
            self.update()
            self.focused.emit()

    def renew(self):
        """Give each topic a line of its own in the films that have it."""
        project = self.session.project
        self.topics = topics.topics(project, self.key, self.session.highlight)
        self._lanes = {source_id: [] for source_id in project.sources}
        for topic in self.topics:
            for source_id in topic.sources():
                self._lanes[source_id].append((topic, [
                    Section(*entry) for entry in topic.in_source(source_id)]))
        if self.focus and all(topic.id != self.focus for topic in self.topics):
            self.look_at("")
        if self.at is not None and self.at not in self._order():
            self.at = None
        self._fill_height()
        self.update()
        self.renewed.emit()

    def _between(self):
        connected = self.how != _NO_BANDS and any(
            len(topic.sources()) > 1 for topic in self.topics)
        return _FOR_BANDS + self._more if connected else _BETWEEN

    def _fill_height(self):
        """Few films use the whole page: first the lines grow, then the room for the bands."""
        self._grey_high, self._lane, self._more = _GREY, _LANE, 0.0
        least = int(sum(self._height(entry) for entry in self._lanes)) + 26
        self.setMinimumHeight(least)
        films, spare = len(self._lanes), self.height() - least
        if not films or spare <= 0:
            return
        lines = sum(max(1, len(lanes)) for lanes in self._lanes.values())
        self._lane += min(_LANE_MORE, int(spare * 0.5 / lines))
        self._grey_high += min(_GREY_MORE, int(spare * 0.2 / films))
        spare = self.height() - 26 - sum(self._height(entry) for entry in self._lanes)
        self._more = float(min(_BANDS_MORE, max(0, int(spare / films))))

    def _order(self):
        """Every section once, film by film and by time."""
        return [section for lanes in self._lanes.values() for section in sorted(
            dict.fromkeys(entry for _, sections in lanes for entry in sections),
            key=lambda entry: entry.span)]

    def _height(self, source_id):
        return self._grey_high + self._lane * max(1, len(self._lanes[source_id])) + self._between()

    # -- from frames to the screen ------------------------------------------------------

    def _unit(self, source):
        """What a frame counts on the scale: seconds, or parts of its film."""
        return 1 / source.frame_count if self.in_percent else 1 / float(source.fps)

    def _shift(self, source):
        """The frame of a film that stands at zero."""
        if not self.lined_up:
            return 0
        return min((section.start for topic, sections in self._lanes[source.id]
                    for section in sections if not self.focus or topic.id == self.focus),
                   default=0)

    def _extent(self):
        """The least and the most of all films on the common scale."""
        ends = [((0 - self._shift(source)) * self._unit(source),
                 (source.frame_count - self._shift(source)) * self._unit(source))
                for source in self.session.project.sources.values()]
        return (min(low for low, _ in ends), max(high for _, high in ends)) if ends else (0, 1)

    def _wide(self):
        return max(40, self.width() - _NAMES - _EDGE)

    def _per_unit(self):
        low, high = self._extent()
        return self._wide() * self.zoom / (high - low)

    def _scale(self, source):
        """Pixels per frame of a film."""
        return self._per_unit() * self._unit(source)

    def _origin(self, source):
        """Where the first frame of a film is."""
        return _NAMES - self.left - self._extent()[0] * self._per_unit() \
            - self._shift(source) * self._scale(source)

    def zoom_by(self, factor, x=None):
        """Closer or further; what is at *x* stays there."""
        low, high = self._extent()
        most = max(1.0, (high - low) / (0.002 if self.in_percent else _LEAST_SEEN))
        before, x = self.zoom, _NAMES + self._wide() / 2 if x is None else max(x, _NAMES)
        self.zoom = min(max(self.zoom * factor, 1.0), most)
        self.left = (self.left + x - _NAMES) * self.zoom / before - (x - _NAMES)
        self._settle()

    def move_by(self, pixels):
        self.left += pixels
        self._settle()

    def show_all(self):
        self.zoom, self.left = 1.0, 0.0
        self._settle()

    def show_topic(self):
        """So near that all sections of the topic in focus just fit."""
        places = [area for area, topic, _ in self._areas()
                  if not self.focus or topic.id == self.focus]
        if places:
            first = min(area.left() for area in places)
            last = max(area.right() for area in places)
            left = first - _NAMES + self.left
            factor = self._wide() * 0.9 / max(1.0, last - first)
            before = self.zoom
            self.zoom_by(factor, _NAMES)
            self.left = (left + (last - first) / 2) * self.zoom / before - self._wide() / 2
            self._settle()

    def line_up(self, on):
        self.lined_up = on
        self.show_all()

    def _settle(self):
        self.left = min(max(self.left, 0.0), self._wide() * (self.zoom - 1))
        self._strips = {}
        self.update()
        self.moved.emit()

    def wheelEvent(self, event):
        """⌘ or Ctrl zooms; sideways goes through the time; else the page scrolls."""
        turn = event.angleDelta()
        if event.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.0015 ** turn.y(), event.position().x())
        elif abs(turn.x()) > abs(turn.y()) or event.modifiers() & Qt.ShiftModifier:
            self.move_by(-(turn.x() or turn.y()) / 2)
        else:
            event.ignore()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fill_height()
        self._settle()

    def _rows(self):
        y = 6.0
        for source in self.session.project.sources.values():
            yield source, y
            y += self._height(source.id)

    def _areas(self):
        """``(place, group, section)`` for each coloured line."""
        for source, y in self._rows():
            scale, begin = self._scale(source), self._origin(source)
            for lane, (group, sections) in enumerate(self._lanes[source.id]):
                for section in sections:
                    yield QRectF(begin + section.start * scale,
                                 y + self._grey_high + 1 + lane * self._lane,
                                 max(2.0, (section.end - section.start) * scale),
                                 self._lane - 2), group, section

    def place_of(self, section):
        """The middle of a section on the screen."""
        return next(area.center() for area, _, other in self._areas() if other == section)

    def _frame_at(self, source, place):
        frame = int((place.x() - self._origin(source)) / self._scale(source))
        return min(max(frame, 0), source.frame_count - 1)

    # -- the mouse and keys -------------------------------------------------------------

    def stretch_under(self, word_id, place):
        """A word goes on the marks, on the section that is there, or on the shot."""
        source = self._film_under(place)
        if source is None or place.x() < _NAMES:
            return None
        frame, found = self._frame_at(source, place), self._under(place)
        if found is not None:
            return self.session.stretch_for(word_id, source.id, frame,
                                            (found[2].start, found[2].end))
        shot = next((shot for shot in self.session.project.in_source("shots", source.id)
                     if shot.start <= frame < shot.end), None)
        return self.session.stretch_for(word_id, source.id, frame,
                                        (shot.start, shot.end) if shot else None)

    def _under(self, place):
        if place.x() < _NAMES - _REACH:
            return None
        found = [(area, group, section) for area, group, section in self._areas()
                 if area.adjusted(-_REACH, -1, _REACH, 1).contains(place)]
        return min(found, key=lambda entry: entry[0].width()) if found else None

    def _film_under(self, place):
        return next((source for source, y in self._rows()
                     if y <= place.y() < y + self._height(source.id)), None)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.setFocus()
        found = self._under(event.position())
        if found is not None:
            self.at = found[2]
            self.look_at(found[1].id)
            if self.at.item:
                self.session.show_film(self.at.source)
                self.session.select(self.at.item)
                self.session.go_to(self.at.start)
            self.update()
            return
        self.look_at("")
        source = self._film_under(event.position())
        if source is not None:
            self.session.show_film(source.id)
            if event.position().x() >= _NAMES:
                frame = self._frame_at(source, event.position())
                self.session.go_to(frame)
                self._from = event.position().x(), frame

    def mouseReleaseEvent(self, _event):
        self._from = None

    def mouseDoubleClickEvent(self, event):
        found = self._under(event.position())
        if found is not None:
            self.opened.emit(found[2])
            return
        source = self._film_under(event.position())
        if source is not None:
            self.opened.emit(Section(source.id, 0, 0))

    def mouseMoveEvent(self, event):
        if self._from is not None and self.session.source is not None:
            begin, first = self._from
            if abs(event.position().x() - begin) >= _DRAG or self.session.marks:
                last = self._frame_at(self.session.source, event.position())
                self.session.set_marks((min(first, last), max(first, last) + 1))
            return
        self.setCursor(Qt.PointingHandCursor if self._under(event.position())
                       else Qt.ArrowCursor)

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            found = self._under(QPointF(event.pos()))
            text = self.words_of(*found[1:]) if found else ""
            QToolTip.showText(event.globalPos(), text, self)
            return True
        return super().event(event)

    def words_of(self, group, section):
        source = self.session.project.sources[section.source]
        item = self.session.project.find(section.item) if section.item else None
        label = f"\n{item.label}" if item is not None and item.label else ""
        name = f"{group.code}  {group.name}" if group.code != group.name else group.name
        if label.strip() == group.name:
            label = ""
        return (f"{name}{label}\n{source.title}, "
                f"{clock(section.start, source.fps)}, "
                f"{with_unit(seconds(section.end - section.start, source.fps), 's')}")

    def keyPressEvent(self, event):
        order = self._order()
        steps = {Qt.Key_Right: 1, Qt.Key_Left: -1}
        if event.key() in steps and order:
            place = order.index(self.at) + steps[event.key()] if self.at in order else 0
            self.at = order[min(max(place, 0), len(order) - 1)]
            self.update()
        elif event.key() in (Qt.Key_Up, Qt.Key_Down):
            films = list(self.session.project.sources)
            if films:
                place = films.index(self.session.source_id) + (
                    1 if event.key() == Qt.Key_Down else -1)
                self.session.show_film(films[min(max(place, 0), len(films) - 1)])
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.session.source is not None:
            self.opened.emit(self.at or Section(self.session.source_id, 0, 0))
        elif self.on_key is None or not self.on_key(event):
            super().keyPressEvent(event)

    # -- drawing ------------------------------------------------------------------------

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), style.BACKGROUND)
            chosen = set(self.session.selection)
            for source, y in self._rows():
                if y + self._height(source.id) >= event.rect().top() and y <= event.rect().bottom():
                    self._draw_film(painter, source, y)
            painter.setClipRect(QRectF(_NAMES - 2, 0, self.width() - _NAMES + 2, self.height()))
            self._draw_bands(painter)
            for area, topic, section in self._areas():
                if not area.intersects(QRectF(event.rect())):
                    continue
                color = style.color_of(topic.color)
                aside = bool(self.focus) and topic.id != self.focus
                painter.fillRect(area, style.color_of(topic.color, 60 if aside else 255))
                painter.setFont(style.small(10 if self._lane < 18 else 12, True))
                wide = painter.fontMetrics().horizontalAdvance(topic.code)
                if area.width() > 14 and not aside:
                    painter.setPen(style.text_on(color))
                    text = topic.code if wide <= area.width() - 4 else painter.fontMetrics(
                        ).elidedText(topic.code, Qt.ElideRight, int(area.width()) - 4)
                    if len(text) > 1:       # more than the three dots
                        painter.drawText(area, Qt.AlignCenter, text)
                if section == self.at or section.item in chosen:
                    painter.setPen(QPen(style.TEXT, 1.4))
                    painter.drawRect(area.adjusted(-1.5, -1.5, 1.5, 1.5))
            self._draw_ghost(painter)
            painter.setClipping(False)
            self._draw_scale(painter)

    def bands(self):
        """``(topic, area above, area below)`` for each connection."""
        if self.how == _NO_BANDS:
            return []
        places = {(topic.id, section): area for area, topic, section in self._areas()}
        shown = [topic for topic in self.topics if not self.focus or topic.id == self.focus]
        return [(topic, places[topic.id, Section(*first)], places[topic.id, Section(*second)])
                for topic in shown for first, second in topics.links(topic, self.how)
                ][:_MOST_BANDS]

    def _draw_bands(self, painter):
        bands = self.bands()
        strong = bool(self.focus) or len(bands) < 12
        painter.setRenderHint(QPainter.Antialiasing)
        for topic, above, below in bands:
            path, middle = QPainterPath(), (above.bottom() + below.top()) / 2
            path.moveTo(above.bottomLeft())
            path.cubicTo(QPointF(above.left(), middle), QPointF(below.left(), middle),
                         below.topLeft())
            path.lineTo(below.topRight())
            path.cubicTo(QPointF(below.right(), middle), QPointF(above.right(), middle),
                         above.bottomRight())
            path.closeSubpath()
            painter.fillPath(path, style.color_of(topic.color, 105 if strong else 50))
            painter.setPen(QPen(style.color_of(topic.color, 220 if strong else 110), 1))
            painter.drawPath(path)
        painter.setRenderHint(QPainter.Antialiasing, False)

    def _draw_ghost(self, painter):
        """Where the word would go that is dragged over the films."""
        if self.ghost is None:
            return
        word_id, (source_id, start, end) = self.ghost
        source, y = next(row for row in self._rows() if row[0].id == source_id)
        scale = self._scale(source)
        box = QRectF(self._origin(source) + start * scale, y, max(2.0, (end - start) * scale),
                     self._grey_high + self._lane - 1)
        word = self.session.project.categories[word_id]
        painter.fillRect(box, style.color_of(word.color, 150))
        painter.setPen(QPen(style.TEXT, 1, Qt.DashLine))
        painter.drawRect(box)

    def _draw_film(self, painter, source, y):
        active = source.id == self.session.source_id
        scale, begin = self._scale(source), self._origin(source)
        whole = QRectF(begin, y, source.frame_count * scale, self._grey_high)
        strip = whole.intersected(QRectF(_NAMES, y, self.width() - _NAMES, self._grey_high))
        painter.setFont(style.small(12, active))
        painter.setPen(style.TEXT if active else style.DIM)
        title = painter.fontMetrics().elidedText(source.title, Qt.ElideRight, _NAMES - 18)
        painter.drawText(QRectF(10, y, _NAMES - 16, self._grey_high), Qt.AlignVCenter, title)
        painter.setFont(style.small(10))
        painter.setPen(style.DIM)
        painter.drawText(QRectF(10, y + self._grey_high - 1, _NAMES - 16, 14), Qt.AlignVCenter,
                         clock(source.frame_count, source.fps))
        if active:
            painter.fillRect(QRectF(3, y, 3, self._grey_high + 12), style.ACCENT)
        painter.setClipRect(QRectF(_NAMES - 1, 0, self.width() - _NAMES + 1, self.height()),
                            Qt.IntersectClip)
        painter.fillRect(strip, style.PANEL)
        first = int((strip.left() - begin) / scale)
        last = min(source.frame_count, first + int(strip.width() / scale) + 1)
        grey = self._grey(source, max(1, int(strip.width())), (first, last)
                          ) if strip.width() > 0 and first < last else None
        if grey is not None:
            painter.drawImage(strip, grey)
        cuts = [shot.start for shot in self.session.project.in_source("shots", source.id)
                if shot.start]
        if 0 < len(cuts) < min(_MOST_CUTS, whole.width() / 3):
            painter.setPen(QPen(style.ACCENT, 1))
            low = y + self._grey_high
            painter.drawLines([QLineF(begin + cut * scale, low - 4, begin + cut * scale, low)
                               for cut in cuts])
        painter.setPen(QPen(style.LINE, 1))
        painter.drawRect(whole)
        if active and self.session.marks:
            start, end = self.session.marks
            painter.fillRect(QRectF(begin + start * scale, y, max(1.0, (end - start) * scale),
                                    self._height(source.id) - self._between()), style.MARKED)
        if active:
            here = begin + (self.session.cursor.frame + 0.5) * scale
            painter.setPen(QPen(style.TEXT, 1))
            painter.drawLine(QLineF(
                here, y - 2, here, y + self._height(source.id) - self._between() + 2))
        painter.setClipping(False)

    def _grey(self, source, columns, span):
        """The brightness of the film from left to right, if it was analysed."""
        columns = min(columns, 2000)
        known = self._strips.get(source.id)
        if known is None or known[0] != columns:
            values = self.session.series().get(source.id, {}).get("brightness")
            image = None
            if values is not None:
                low, high = envelope(values, *span, columns)
                there = ~np.isnan(low)
                row = np.zeros((1, columns, 4), np.uint8)
                row[0, there, :3] = np.clip((low + high)[there] * 127.5, 0, 255)[:, None]
                row[0, there, 3] = 255
                image = QImage(row.tobytes(), columns, 1, 4 * columns,
                               QImage.Format_RGBA8888).copy()
            known = self._strips[source.id] = columns, image
        return known[1]

    def _draw_scale(self, painter):
        if not self.session.project.sources:
            painter.setPen(style.DIM)
            painter.drawText(self.rect(), Qt.AlignCenter,
                             tr("Add films to see them under each other"))
            return
        y = sum(self._height(entry) for entry in self._lanes) + 4.0
        painter.setPen(style.DIM)
        painter.setFont(style.small(10))
        each, zero = self._per_unit(), _NAMES - self.left - self._extent()[0] * self._per_unit()
        first, last = (_NAMES - zero) / each, (self.width() - _EDGE - zero) / each
        ticks = (((part / 1000, f"{part / 10:g} %") for part in _parts(first, last)
                  ) if self.in_percent else style.ruler(first, last, _TICK_ROOM / each))
        for moment, text in ticks:
            x = zero + moment * each
            painter.drawLine(QLineF(x, y - 3, x, y))
            box = QRectF(x - 40, y, 80, 14)
            box.moveRight(min(box.right(), self.width() - 2.0))
            painter.drawText(box, Qt.AlignCenter, text)
        if self.lined_up:
            painter.setPen(QPen(style.DIM, 1, Qt.DashLine))
            painter.drawLine(QLineF(zero, 0, zero, y))


def _parts(first, last):
    """Thousandths of a film for the scale in per cent."""
    step = next(step for step in (1, 5, 10, 50, 100, 250, 1000)
                if (last - first) * 1000 / step <= 8 or step == 1000)
    begin = -(-round(first * 1000) // step) * step
    return range(begin, round(last * 1000) + 1, step)


MEASURES = {
    "count": (tr("How often"), tr("How many sections of this film have it"),
              lambda entry: number(entry.count)),
    "time": (tr("Time together"), tr("Seconds with it. What overlaps is counted once"),
             lambda entry: with_unit(entry.time, "s")),
    "share": (tr("Share of the film"), tr("Its time through the length of the film"),
              lambda entry: f"{100 * entry.share:.1f} %"),
    "mean": (tr("Mean length"), tr("How long one section with it is"),
             lambda entry: "–" if entry.mean is None else with_unit(entry.mean, "s")),
}


class TopicsTable(QTableWidget):
    """A row for each topic, a column for each film.  A row brings its topic into focus."""

    def __init__(self, session, canvas, parent=None):
        super().__init__(parent)
        self.session, self.canvas, self.measure = session, canvas, "count"
        self._quiet = False
        self.setAccessibleName(tr("Topics in each film"))
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(22)
        self.setMinimumHeight(90)
        self.itemSelectionChanged.connect(self._on_row)
        canvas.renewed.connect(self.renew)
        canvas.focused.connect(self._show_focus)
        self.renew()

    def show_measure(self, name):
        self.measure = name
        self.renew()

    def renew(self):
        self._quiet = True
        project = self.session.project
        films, found = list(project.sources.values()), self.canvas.topics
        self.setColumnCount(1 + len(films))
        self.setHorizontalHeaderLabels([tr("Topic"), *(source.title for source in films)])
        self.setRowCount(len(found))
        _, about, words = MEASURES[self.measure]
        for row, topic in enumerate(found):
            name = QTableWidgetItem(swatch(topic.color), topic.name)
            name.setToolTip(tr("{name}: choose the row to see only this topic", name=topic.name))
            self.setItem(row, 0, name)
            for column, source in enumerate(films, 1):
                totals = topics.totals(project, topic, source.id)
                entry = QTableWidgetItem(words(totals) if totals.count else "–")
                entry.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                entry.setToolTip(tr("{name} in {title}", name=topic.name,
                                    title=source.title) + f"\n{about}")
                self.setItem(row, column, entry)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        self._quiet = False
        self._show_focus()

    def _on_row(self):
        if not self._quiet:
            rows = self.selectionModel().selectedRows()
            self.canvas.look_at(self.canvas.topics[rows[0].row()].id if rows else "")

    def _show_focus(self):
        row = next((row for row, topic in enumerate(self.canvas.topics)
                    if topic.id == self.canvas.focus), None)
        self._quiet = True
        if row is None:
            self.clearSelection()
        else:
            self.selectRow(row)
        self._quiet = False


class StripsView(QWidget):
    opened = Signal(object)
    chart_wanted = Signal(str, object)  # the kind of chart, and its options

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.canvas = StripsCanvas(session)
        self.canvas.opened.connect(self.opened)
        self.what = self._box((), tr("Topics to show"),
                              tr("What the coloured lines are. By name: groups, words and labels "
                                 "that are written alike are one topic"))
        self.what.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.how = self._box(((tr("In order"), topics.IN_ORDER), (tr("Every one"), topics.EVERY),
                              (tr("Not"), _NO_BANDS)), tr("Connect the films"),
                             tr("In order: the first section with the first in the next film, "
                                "the second with the second.\n"
                                "Every one: each with all in the next film"))
        self.scale = self._box(((tr("Seconds"), False), (tr("% of film"), True)),
                               tr("Scale of the strips"),
                               tr("Seconds: a second is equally long in all films.\n"
                                  "% of film: all films are equally long"))
        self.measure = self._box([(entry[0], name) for name, entry in MEASURES.items()],
                                 tr("Measure in the table"),
                                 tr("What the numbers in the table are"))
        for box in (self.what, self.how, self.scale):
            box.setMinimumWidth(90)             # the lists give way first in a narrow window
        self.table = TopicsTable(session, self.canvas)
        self.what.activated.connect(lambda _: self.canvas.show_key(self.what.currentData()))
        self.how.currentIndexChanged.connect(
            lambda _: self.canvas.connect_by(self.how.currentData()))
        self.scale.currentIndexChanged.connect(self._on_scale)
        self.measure.currentIndexChanged.connect(
            lambda _: self.table.show_measure(self.measure.currentData()))
        self.all = QToolButton()
        self.all.setText(tr("All topics"))
        self.all.setToolTip(tr("End the focus on one topic"))
        self.all.clicked.connect(lambda: self.canvas.look_at(""))
        self.chart = QToolButton()
        self.chart.setText(tr("Make a chart…"))
        self.chart.setToolTip(tr("Draw what is on this page as a chart, to style and save"))
        self.chart.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.chart)
        for text, kind in ((tr("The films with their connections"), "connected"),
                           (tr("The numbers of the table as bars"), "amounts"),
                           (tr("Lengths of the sections, film beside film"), "values")):
            menu.addAction(text, lambda kind=kind: self.make_chart(kind))
        self.chart.setMenu(menu)
        self.canvas.focused.connect(self._show_state)
        self.canvas.renewed.connect(self._show_state)
        bar, below = QHBoxLayout(), QHBoxLayout()
        bar.setContentsMargins(8, 4, 8, 4)
        below.setContentsMargins(8, 4, 8, 4)
        for line in (bar, below):
            line.setSpacing(6)
        self.lined = QToolButton()
        self.lined.setText(tr("Line up"))
        self.lined.setCheckable(True)
        self.lined.setToolTip(tr("Every film begins, on the common scale, with its first section "
                                 "of the topic in focus.\n"
                                 "Without a focus: with its first section"))
        self.lined.toggled.connect(self.canvas.line_up)
        self.near, self.whole = QToolButton(), QToolButton()
        self.near.setText(tr("Zoom to it"))
        self.near.setToolTip(tr("So near that the sections of the topic fill the width.\n"
                                "⌘ and scrolling zooms, scrolling sideways moves"))
        self.near.clicked.connect(self.canvas.show_topic)
        self.whole.setText(tr("Whole films", sense="zoom out"))
        self.whole.setToolTip(tr("Zoom out again"))
        self.whole.clicked.connect(self.canvas.show_all)
        self.canvas.moved.connect(self._show_state)
        for widget in (QLabel(tr("Show")), self.what, QLabel(tr("Connect")), self.how, self.scale,
                       self.lined, self.near, self.whole):
            bar.addWidget(widget)
        bar.addStretch(1)
        self.words = ShortLabel()
        self.words.setStyleSheet("color: #999999")
        for widget in (QLabel(tr("Table")), self.measure, self.chart, self.all):
            below.addWidget(widget)
        below.addWidget(self.words, 1)
        area = QScrollArea()
        area.setWidget(self.canvas)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setFocusPolicy(Qt.NoFocus)
        numbers = QWidget()
        inside = QVBoxLayout(numbers)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.setSpacing(0)
        inside.addLayout(below)
        inside.addWidget(self.table, 1)
        self.parts = QSplitter(Qt.Vertical)
        self.parts.addWidget(area)
        self.parts.addWidget(numbers)
        self.parts.setStretchFactor(0, 1)
        self.parts.setSizes([420, 190])
        self.parts.setChildrenCollapsible(False)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(bar)
        column.addWidget(self.parts, 1)
        for signal in (session.changed, session.replaced):
            signal.connect(self._fill)
        self._fill()
        self._show_state()

    @staticmethod
    def _box(entries, name, about):
        box = QComboBox()
        box.setAccessibleName(name)
        box.setToolTip(about)
        for title, value in entries:
            box.addItem(title, value)
        return box

    def _fill(self):
        project = self.session.project
        used = {item.track for item in project.annotations.values() if item.category}
        fill(self.what, [(tr("All, by name"), topics.NAMES),
                         (tr("Groups"), topics.GROUPS),
                         *((tr("Track: {name}", name=track.name), track.id)
                           for track in project.tracks.values() if track.id in used),
                         (tr("Labels only"), topics.LABELS)])
        if self.what.currentData() != self.canvas.key:
            self.canvas.show_key(self.what.currentData())

    def _show_state(self):
        canvas = self.canvas
        self.all.setEnabled(bool(canvas.focus))
        self.near.setEnabled(bool(canvas.topics))
        self.whole.setEnabled(canvas.zoom > 1)
        self.chart.setEnabled(bool(canvas.topics))
        topic = next((entry for entry in canvas.topics if entry.id == canvas.focus), None)
        common = sum(len(entry.sources()) > 1 for entry in canvas.topics)
        self.words.setText(
            tr("“{name}” is in {len} of {sources} films", name=topic.name, len=len(topic.sources()),
               sources=len(self.session.project.sources)) if topic is not None else
            tr("Give sections words, labels or a group to compare them here") if not canvas.topics
            else tr("{common} of {topics} topics are in more than one film. Click one to see it "
                    "alone, double-click to open it", common=common, topics=len(canvas.topics)))
        self.words.setToolTip(self.words.text())

    def make_chart(self, kind):
        """What is seen here; of one topic if it is in focus."""
        canvas = self.canvas
        values = {"of": canvas.key, "without": [topic.id for topic in canvas.topics
                                                if canvas.focus and topic.id != canvas.focus]}
        if kind == "connected":
            values |= {"how": "none" if self.how.currentData() == _NO_BANDS
                       else self.how.currentData(),
                       "scale": "percent" if canvas.in_percent else "time",
                       "near": canvas.zoom > 1}
        elif kind == "amounts":
            values["measure"] = self.measure.currentData()
        self.chart_wanted.emit(kind, values)

    def _on_scale(self, _index):
        self.canvas.in_percent = self.scale.currentData()
        self.canvas.show_all()

    def state(self):
        return {"what": self.what.currentData(), "how": self.how.currentData(),
                "percent": self.canvas.in_percent, "measure": self.measure.currentData()}

    def restore(self, state):
        for box, name in ((self.what, "what"), (self.how, "how"), (self.scale, "percent"),
                          (self.measure, "measure")):
            place = box.findData(state.get(name))
            if place >= 0:
                box.setCurrentIndex(place)
        self.canvas.show_key(self.what.currentData())
