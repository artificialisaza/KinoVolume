"""Sections of any films side by side as volumes: one camera, one scale, one playback."""

import time

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

from lab import compare
from lab.units import clock, seconds
from lab.wording import with_unit
from ui.lab import style
from ui.lab.boxes import VIEWS, Block, BoxCamera, Pictures, draw_lines, draw_solid
from ui.lab.canvas import image_of
from ui.lab.choices import CHOSEN, FILMS, choices, fill, groups_at, sections_of
from ui.lab.section_loader import SectionLoader
from ui.lab.volume_view import Hand
from ui.preview.navigation import NavigationSettings

MOST = 12                       # volumes that are loaded at once
_CELL = 230, 205
_TITLE = 34
_TICK_MS = 33


class _SharedCamera(BoxCamera):
    """Zooms every block around its own middle."""

    def zoom_by(self, factor, _pointer, viewport):
        super().zoom_by(factor, None, viewport)


class _Hand(Hand):
    """Scrolling goes through the sections; with ⌘ or Ctrl it zooms."""

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and not event.modifiers() & Qt.ControlModifier:
            return False
        return super().eventFilter(watched, event)


class SectionsCanvas(QWidget):
    opened = Signal(object)
    renewed = Signal()

    def __init__(self, session, loader, parent=None):
        super().__init__(parent)
        self.session, self.loader = session, loader
        self.on_key = None
        self.key = CHOSEN               # what is shown, see ui.lab.choices
        self.equal = "scale"
        self.played = 0.0               # seconds since the beginning of each section
        self.sections, self._sizes = [], []
        self._pictures = {}
        self._area = None               # the scroll area around it
        self.camera = _SharedCamera(self)
        self.camera.changed.connect(self.update)
        self.hand = _Hand(self, self.camera, NavigationSettings(), self)
        self.hand.clicked.connect(self._on_click)
        self.hand.picked.connect(self._on_double_click)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName("Sections side by side")
        loader.changed.connect(self.update)
        for signal in (session.changed, session.replaced, session.films_changed):
            signal.connect(self.renew)
        session.selection_changed.connect(self._on_selection)
        for signal in (session.film_changed, session.highlight_changed):
            signal.connect(self.update)

    def show_key(self, key):
        self.key = key
        self.renew()

    def _on_selection(self):
        if self.key == CHOSEN and self.isVisible() and not self._busy_here():
            self.renew()
        self.update()

    def _busy_here(self):
        """Clicking a section chooses it; the others must not vanish because of that."""
        chosen = set(self.session.selection)
        return bool(chosen) and chosen <= {section.item for section in self.sections}

    def renew(self):
        project = self.session.project
        kept = self.key == CHOSEN and self._busy_here()
        if not kept:
            self.sections = sections_of(self.session, self.key)
        else:                           # they may have been moved
            self.sections = [type(section)(item.source, item.start, item.end, item.id)
                             for section in self.sections
                             if (item := project.find(section.item)) is not None]
        self._sizes = compare.box_sizes(project, [entry.span for entry in self.sections],
                                        self.equal)
        self._lay_out()
        self.renewed.emit()
        self.update()

    def longest(self):
        """Seconds of the longest section."""
        return max((self._seconds(section) for section in self.sections), default=0.0)

    def _seconds(self, section):
        return seconds(section.end - section.start,
                       self.session.project.sources[section.source].fps)

    # -- where the cells are --------------------------------------------------------------

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay_out()

    def _columns(self):
        return max(1, min(self.width() // _CELL[0], max(1, len(self.sections))))

    def _lay_out(self):
        rows = -(-len(self.sections) // self._columns())
        self.setMinimumHeight(rows * _CELL[1])

    def cell(self, index):
        columns = self._columns()
        rows = max(1, -(-len(self.sections) // columns))
        wide, high = self.width() / columns, max(_CELL[1], self.height() / rows)
        return QRectF(index % columns * wide, index // columns * high, wide, high)

    def _index_at(self, place):
        return next((index for index in range(len(self.sections))
                     if self.cell(index).contains(place)), None)

    def _visible(self):
        """The part of the canvas that is on the screen."""
        if self._area is None:
            return QRectF(self.rect())
        top = self._area.verticalScrollBar().value()
        return QRectF(0, top, self.width(), self._area.viewport().height())

    # -- the mouse and keys ---------------------------------------------------------------

    def _on_click(self, place, several):
        index = self._index_at(place)
        if index is None:
            return
        section = self.sections[index]
        if section.item:
            rest = [entry for entry in self.session.selection if entry != section.item]
            self.session.select(*(rest if several else ()), section.item)
        if not several:
            self.session.show_film(section.source)
            frame = self.front(section)
            self.session.go_to(frame)

    def _on_double_click(self, x, y):
        index = self._index_at(QPointF(x, y))
        if index is not None:
            self.opened.emit(self.sections[index])

    def _current(self):
        return next((index for index, section in enumerate(self.sections)
                     if section.item and section.item in self.session.selection), None)

    def keyPressEvent(self, event):
        steps = {Qt.Key_Right: 1, Qt.Key_Left: -1, Qt.Key_Down: self._columns(),
                 Qt.Key_Up: -self._columns()}
        current = self._current()
        if event.key() in steps and self.sections:
            place = 0 if current is None else current + steps[event.key()]
            place = min(max(place, 0), len(self.sections) - 1)
            self._on_click(self.cell(place).center(), False)
            if self._area is not None:
                middle = self.cell(place).center()
                self._area.ensureVisible(int(middle.x()), int(middle.y()), 0, _CELL[1] // 2)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and current is not None:
            self.opened.emit(self.sections[current])
        elif self.on_key is None or not self.on_key(event):
            super().keyPressEvent(event)

    # -- drawing --------------------------------------------------------------------------

    def front(self, section):
        """The frame that a section shows at the front, for the shared playback."""
        fps = self.session.project.sources[section.source].fps
        return min(section.start + int(self.played * fps), section.end - 1)

    def block(self, index):
        cell, section = self.cell(index), self.sections[index]
        source = self.session.project.sources[section.source]
        # One scale for all, so that what is longer looks longer
        most = max(float(np.linalg.norm(size)) for size in self._sizes)
        room = min(cell.width() - 16, cell.height() - _TITLE - 8)
        middle = (cell.center().x() + self.camera.shift[0],
                  cell.center().y() + _TITLE / 2 + self.camera.shift[1])
        return Block(self.camera, middle, room / most * self.camera.zoom, self._sizes[index],
                     (source.width, source.height), (section.start, section.end))

    def _place(self, section):
        source = self.session.project.sources[section.source]
        path = self.session.file_of(section.source)
        return None if path is None else (path, (source.width, source.height),
                                          (section.start, section.end))

    def paintEvent(self, _event):
        seen = self._visible()
        cells = [index for index in range(len(self.sections))
                 if self.cell(index).intersects(seen)]
        self.loader.want([place for index in cells[:MOST]
                          if (place := self._place(self.sections[index])) is not None])
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), style.BACKGROUND)
            if not self.sections:
                painter.setPen(style.DIM)
                painter.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap,
                                 "Choose shots, sections or a group to see them side by side")
            painter.setRenderHint(QPainter.Antialiasing)
            for place, index in enumerate(cells):
                painter.save()
                painter.setClipRect(self.cell(index))
                self._draw(painter, index, place < MOST)
                painter.restore()

    def _draw(self, painter, index, loaded):
        section, cell, project = self.sections[index], self.cell(index), self.session.project
        source, block = project.sources[section.source], self.block(index)
        groups = groups_at(project, section)
        if self.session.highlight:
            groups = [group for group in groups if group.id in self.session.highlight] or groups
        place = self._place(section)
        volume = self.loader.volume(place) if place is not None and loaded else None
        if volume is not None and volume.done.any():
            pictures = self._pictures.get(place)
            if pictures is None or pictures.volume is not volume:
                pictures = self._pictures[place] = Pictures(volume, image_of)
            if not volume.done.all():
                pictures.forget()
            draw_solid(painter, block, pictures, self.front(section), not self.camera.held)
        for ring, group in enumerate(groups[:1]):
            draw_lines(painter, block, block.edges(self.front(section)),
                       style.color_of(group.color), 1.8, dark=False)
        if not groups:
            draw_lines(painter, block, block.edges(self.front(section)), style.DIM, dark=False)
        self._draw_title(painter, cell, section, source, groups, volume, place)
        if section.item and section.item in self.session.selection:
            painter.setPen(QPen(style.TEXT, 1.5))
            painter.drawRect(cell.adjusted(2, 2, -2, -2))
        while len(self._pictures) > 2 * MOST:
            self._pictures.pop(next(iter(self._pictures)))

    def _draw_title(self, painter, cell, section, source, groups, volume, place):
        active = section.source == self.session.source_id
        box = QRectF(cell.x() + 6, cell.y() + 5, cell.width() - 12, 15)
        x = box.x()
        painter.setFont(style.small(10, True))
        for group in groups:            # every group that it is in, never a mixed colour
            color = style.color_of(group.color)
            wide = max(15, painter.fontMetrics().horizontalAdvance(group.code) + 6)
            painter.fillRect(QRectF(x, box.y(), wide, 14), color)
            painter.setPen(style.text_on(color))
            painter.drawText(QRectF(x, box.y(), wide, 14), Qt.AlignCenter, group.code)
            x += wide + 3
        item = self.session.project.find(section.item) if section.item else None
        name = " · ".join(filter(None, (source.title, item.label if item else "")))
        painter.setFont(style.small(11, active))
        painter.setPen(style.TEXT if active else style.DIM)
        room = box.right() - x
        painter.drawText(QRectF(x + 2, box.y(), room, 15), Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(name, Qt.ElideRight, int(room - 2)))
        painter.setFont(style.digits(11))
        painter.setPen(style.DIM)
        text = f"{clock(section.start, source.fps)}  {with_unit(self._seconds(section), 's')}"
        if place is None:
            text += "  film not found"
        elif volume is None or not volume.done.any():
            text += "  reading…"
        painter.drawText(box.translated(0, 15), Qt.AlignVCenter, text)
        if active:
            painter.fillRect(QRectF(cell.x() + 1, cell.y() + 5, 2, 28), style.ACCENT)


class SectionsView(QWidget):
    opened = Signal(object)

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.loader = SectionLoader(self)
        self.canvas = SectionsCanvas(session, self.loader)
        self.canvas.opened.connect(self.opened)
        self.what = QComboBox()
        self.what.setAccessibleName("Sections to show")
        self.what.setMinimumWidth(170)
        self.what.activated.connect(lambda _: self.canvas.show_key(self.what.currentData()))
        self.equal = QComboBox()
        self.equal.setAccessibleName("Scale of the volumes")
        self.equal.addItem("Equal seconds", "scale")
        self.equal.addItem("Equal length", "size")
        self.equal.setToolTip("Equal seconds: one second is as deep in all of them.\n"
                              "Equal length: all are as deep as the longest")
        self.equal.activated.connect(lambda _: self._on_equal())
        self.view = QComboBox()
        self.view.addItems(["View…", *VIEWS])
        self.view.setAccessibleName("Look from")
        self.view.activated.connect(self._on_view)
        self.play = QPushButton("Play all")
        self.play.setCheckable(True)
        self.play.setToolTip("Let all sections run together, each from its beginning")
        self.play.toggled.connect(self._on_play)
        self.place = QSlider(Qt.Horizontal)
        self.place.setRange(0, 1000)
        self.place.setAccessibleName("Time in the sections")
        self.place.valueChanged.connect(self._on_slider)
        self.time = QLabel("0.0 s")
        self.time.setFont(style.digits(11))
        self.time.setMinimumWidth(60)
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 4, 8, 4)
        for widget in (QLabel("Show"), self.what, self.equal, self.view, self.play, self.place,
                       self.time):
            bar.addWidget(widget, 1 if widget is self.place else 0)
        self.area = QScrollArea()
        self.area.setWidget(self.canvas)
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setFocusPolicy(Qt.NoFocus)
        self.area.verticalScrollBar().valueChanged.connect(lambda _: self.canvas.update())
        self.canvas._area = self.area
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(bar)
        column.addWidget(self.area, 1)
        self._timer = QTimer(self, interval=_TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._then = 0.0
        self._moving = False
        for signal in (session.changed, session.replaced):
            signal.connect(self._fill)
        self.canvas.renewed.connect(self._show_time)
        self._fill()

    def _fill(self):
        fill(self.what, choices(self.session, with_films=True))
        if self.what.currentData() != self.canvas.key:
            self.canvas.show_key(self.what.currentData())

    def show_key(self, key):
        """Look at a group, what is chosen or the films."""
        place = self.what.findData(key)
        if place >= 0:
            self.what.setCurrentIndex(place)
            self.canvas.show_key(key)

    def showEvent(self, event):
        super().showEvent(event)
        self.canvas.renew()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.play.setChecked(False)
        self.loader.want([])

    def _on_equal(self):
        self.canvas.equal = self.equal.currentData()
        self.canvas.renew()

    def _on_view(self, index):
        if index:
            self.canvas.camera.view(self.view.itemText(index))
        self.view.setCurrentIndex(0)

    # -- playing together -----------------------------------------------------------------

    def _on_play(self, on):
        if on:
            if self.canvas.played >= self.canvas.longest():
                self._go_to(0.0)
            self._then = time.monotonic()
            self._timer.start()
        else:
            self._timer.stop()
        self.play.setText("Pause" if on else "Play all")

    def _tick(self):
        now = time.monotonic()
        self._go_to(self.canvas.played + now - self._then)
        self._then = now
        if self.canvas.played >= self.canvas.longest():
            self.play.setChecked(False)

    def _go_to(self, position):
        self.canvas.played = min(max(position, 0.0), self.canvas.longest())
        self._show_time()
        self.canvas.update()

    def _show_time(self):
        longest = self.canvas.longest()
        self.canvas.played = min(self.canvas.played, longest)
        self._moving = True
        self.place.setValue(round(1000 * self.canvas.played / longest) if longest else 0)
        self._moving = False
        self.time.setText(f"{self.canvas.played:.1f} s")

    def _on_slider(self, value):
        if not self._moving:
            self._go_to(self.canvas.longest() * value / 1000)

    def state(self):
        camera = self.canvas.camera
        return {"what": self.what.currentData(), "equal": self.equal.currentData(),
                "yaw": camera.yaw, "pitch": camera.pitch}

    def restore(self, state):
        self.equal.setCurrentIndex(max(0, self.equal.findData(state.get("equal"))))
        self._on_equal()
        self.show_key(state.get("what") or FILMS)
        for name in ("yaw", "pitch"):
            setattr(self.canvas.camera, name, float(state.get(
                name, getattr(self.canvas.camera, name))))

    def close_reader(self):
        self._timer.stop()
        return self.loader.close()
