"""All films under each other as strips, with the sections of the groups in colour."""

import numpy as np
from PySide6.QtCore import QEvent, QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QScrollArea, QToolTip, QVBoxLayout, QWidget)

from lab.sections import envelope
from lab.units import clock, seconds
from lab.wording import with_unit
from ui.lab import style
from ui.lab.choices import Section

_NAMES = 150                    # pixels for the titles
_EDGE = 12
_GREY = 16                      # height of the brightness
_LANE = 13                      # height of a line of sections
_BETWEEN = 14
_REACH = 3
_TICK_ROOM = 90                 # pixels between two times
_MOST_CUTS = 1500


class StripsCanvas(QWidget):
    """Keys: arrows go from section to section and film to film, Return opens."""

    opened = Signal(object)             # a Section; one without length is a film

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.on_key = None
        self.in_percent = False
        self.at = None                  # the section that the keys are on
        self._lanes = {}
        self._strips = {}               # source id -> its grey picture
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName("Films as strips")
        for signal in (session.changed, session.replaced, session.highlight_changed,
                       session.films_changed):
            signal.connect(self.renew)
        for signal in (session.film_changed, session.selection_changed, session.cursor.moved):
            signal.connect(self.update)
        session.features_changed.connect(self._forget)
        self.renew()

    def _forget(self):
        self._strips = {}
        self.update()

    def renew(self):
        """Give each group a line of its own in the films that have it."""
        project, shown = self.session.project, self.session.highlight
        self._lanes = {source_id: [] for source_id in project.sources}
        for group in project.groups.values():
            if shown and group.id not in shown:
                continue
            here = {}
            for member in group.members:
                here.setdefault(member.source, []).append(
                    Section(member.source, *project.span_of(member), member.ref))
            for source_id, sections in here.items():
                self._lanes[source_id].append((group, sorted(
                    sections, key=lambda section: section.span)))
        if self.at is not None and self.at not in self._order():
            self.at = None
        self.setMinimumHeight(int(sum(self._height(entry) for entry in self._lanes)) + 26)
        self.update()

    def _order(self):
        """Every section once, film by film and by time."""
        return [section for lanes in self._lanes.values() for section in sorted(
            dict.fromkeys(entry for _, sections in lanes for entry in sections),
            key=lambda entry: entry.span)]

    def _height(self, source_id):
        return _GREY + _LANE * max(1, len(self._lanes[source_id])) + _BETWEEN

    def _scale(self, source):
        """Pixels per frame of a film."""
        wide = max(40, self.width() - _NAMES - _EDGE)
        if self.in_percent:
            return wide / source.frame_count
        return wide / self._longest() / float(source.fps)

    def _longest(self):
        return max((seconds(source.frame_count, source.fps)
                    for source in self.session.project.sources.values()), default=1.0)

    def _rows(self):
        y = 6.0
        for source in self.session.project.sources.values():
            yield source, y
            y += self._height(source.id)

    def _areas(self):
        """``(place, group, section)`` for each coloured line."""
        for source, y in self._rows():
            scale = self._scale(source)
            for lane, (group, sections) in enumerate(self._lanes[source.id]):
                for section in sections:
                    yield QRectF(_NAMES + section.start * scale, y + _GREY + 1 + lane * _LANE,
                                 max(2.0, (section.end - section.start) * scale),
                                 _LANE - 2), group, section

    def place_of(self, section):
        """The middle of a section on the screen."""
        return next(area.center() for area, _, other in self._areas() if other == section)

    # -- the mouse and keys -------------------------------------------------------------

    def _under(self, place):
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
            self.opened.emit(found[2])
            return
        source = self._film_under(event.position())
        if source is not None:
            self.session.show_film(source.id)
            if event.position().x() >= _NAMES:
                self.session.go_to(int((event.position().x() - _NAMES) / self._scale(source)))

    def mouseDoubleClickEvent(self, event):
        source = self._film_under(event.position())
        if source is not None and self._under(event.position()) is None:
            self.opened.emit(Section(source.id, 0, 0))

    def mouseMoveEvent(self, event):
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
        return (f"{group.code}  {group.name}{label}\n{source.title}, "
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
            for area, group, section in self._areas():
                if not area.intersects(QRectF(event.rect())):
                    continue
                color = style.color_of(group.color)
                painter.fillRect(area, color)
                if area.width() > 14:
                    painter.setFont(style.small(10, True))
                    painter.setPen(style.text_on(color))
                    painter.drawText(area, Qt.AlignCenter, group.code)
                if section == self.at or section.item in chosen:
                    painter.setPen(QPen(style.TEXT, 1.4))
                    painter.drawRect(area.adjusted(-1.5, -1.5, 1.5, 1.5))
            self._draw_scale(painter)

    def _draw_film(self, painter, source, y):
        active = source.id == self.session.source_id
        scale = self._scale(source)
        strip = QRectF(_NAMES, y, source.frame_count * scale, _GREY)
        painter.setFont(style.small(12, active))
        painter.setPen(style.TEXT if active else style.DIM)
        title = painter.fontMetrics().elidedText(source.title, Qt.ElideRight, _NAMES - 18)
        painter.drawText(QRectF(10, y, _NAMES - 16, _GREY), Qt.AlignVCenter, title)
        painter.setFont(style.small(10))
        painter.setPen(style.DIM)
        painter.drawText(QRectF(10, y + _GREY - 1, _NAMES - 16, 14), Qt.AlignVCenter,
                         clock(source.frame_count, source.fps))
        if active:
            painter.fillRect(QRectF(3, y, 3, _GREY + 12), style.ACCENT)
        painter.fillRect(strip, style.PANEL)
        grey = self._grey(source, max(1, int(strip.width())))
        if grey is not None:
            painter.drawImage(strip, grey)
        cuts = [shot.start for shot in self.session.project.in_source("shots", source.id)
                if shot.start]
        if 0 < len(cuts) < min(_MOST_CUTS, strip.width() / 3):
            painter.setPen(QPen(style.ACCENT, 1))
            painter.drawLines([QLineF(_NAMES + cut * scale, y + _GREY - 4, _NAMES + cut * scale,
                                      y + _GREY) for cut in cuts])
        painter.setPen(QPen(style.LINE, 1))
        painter.drawRect(strip)
        if active:
            here = _NAMES + (self.session.cursor.frame + 0.5) * scale
            painter.setPen(QPen(style.TEXT, 1))
            painter.drawLine(QLineF(here, y - 2, here, y + self._height(source.id) - _BETWEEN + 2))

    def _grey(self, source, columns):
        """The brightness of the film from left to right, if it was analysed."""
        columns = min(columns, 2000)
        known = self._strips.get(source.id)
        if known is None or known[0] != columns:
            values = self.session.series().get(source.id, {}).get("brightness")
            image = None
            if values is not None:
                low, high = envelope(values, 0, source.frame_count, columns)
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
            painter.drawText(self.rect(), Qt.AlignCenter, "Add films to see them under each other")
            return
        wide = self.width() - _NAMES - _EDGE
        y = sum(self._height(entry) for entry in self._lanes) + 4.0
        painter.setPen(style.DIM)
        painter.setFont(style.small(10))
        longest = self._longest()
        ticks = ([(part, f"{part} %") for part in range(0, 101, 25)] if self.in_percent else
                 list(style.ruler(0, longest, longest * _TICK_ROOM / wide)))
        for moment, text in ticks:
            x = _NAMES + wide * moment / (100 if self.in_percent else longest)
            painter.drawLine(QLineF(x, y - 3, x, y))
            box = QRectF(x - 40, y, 80, 14)
            box.moveRight(min(box.right(), self.width() - 2.0))
            painter.drawText(box, Qt.AlignCenter, text)


class StripsView(QWidget):
    opened = Signal(object)

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.canvas = StripsCanvas(session)
        self.canvas.opened.connect(self.opened)
        self.scale = QComboBox()
        self.scale.addItems(["Seconds", "% of film"])
        self.scale.setAccessibleName("Scale of the strips")
        self.scale.currentIndexChanged.connect(self._on_scale)
        words = QLabel("A tick in the groups panel shows only that group. Click a section to "
                       "open it")
        words.setIndent(8)
        words.setStyleSheet("color: #999999")
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 4, 8, 4)
        bar.addWidget(QLabel("Length in"))
        bar.addWidget(self.scale)
        bar.addWidget(words)
        bar.addStretch(1)
        area = QScrollArea()
        area.setWidget(self.canvas)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setFocusPolicy(Qt.NoFocus)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(bar)
        column.addWidget(area, 1)

    def _on_scale(self, index):
        self.canvas.in_percent = index == 1
        self.canvas.update()

