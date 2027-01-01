"""Sections of any films as volumes: one camera, one scale, one playback.

They are side by side or one at a time, with the same marks as in the view of one film.
"""

import time
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSlider, QToolButton, QVBoxLayout,
    QWidget)

from lab import compare
from lab.units import clock, seconds
from lab.wording import with_unit
from ui.lab import style
from ui.lab.boxes import VIEWS, Block, BoxCamera, Pictures, draw_lines, place_under
from ui.lab.canvas import image_of
from ui.lab.choices import (
    CHOSEN, FILMS, MARKED, SHOTS, FilmsButton, fill, groups_at, kinds, sections_of)
from ui.lab.figure_dialog import FigureDialog, Volume
from ui.lab.film_view import Tools
from ui.lab.marks_list import MarksButton
from ui.lab.on_volume import Marker, MarkingButton, WordTarget
from ui.lab.section_loader import FINE, SectionLoader
from ui.lab.volume_drawing import Scene, VolumeDrawing
from ui.lab.volume_view import Hand, ghost_of, target_at
from ui.preview.navigation import NavigationSettings
from ui.widgets.choice import Choice
from utils.language import tr

MOST = 12                       # volumes that are loaded at once
_CELL = 230, 205
_TITLE = 34
_TICK_MS = 33
_FIT = "Fit"
_LEAST_FOR_NAMES = 200          # pixels of a cell; names in smaller ones are only clutter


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


class SectionsCanvas(WordTarget, QWidget):
    opened = Signal(object)
    renewed = Signal()

    def __init__(self, session, loader, tools=None, parent=None):
        super().__init__(parent)
        self.session, self.loader = session, loader
        self.tools = tools or Tools(self)
        self.takes = lambda source_id: True     # whether a film takes part
        self.single = False             # one at a time, the one with the number ``at``
        self.at = 0
        self.on_key = None
        self.key = CHOSEN               # what is shown, see ui.lab.choices
        self.equal = "scale"
        self.played = 0.0               # seconds since the beginning of each section
        self.sections, self._sizes = [], []
        self._all = []                  # also those of films that are left out
        self._pictures = {}
        self._drawn = {}                # what each cell shows, by its number
        self._area = None               # the scroll area around it
        self.camera = _SharedCamera(self)
        self.camera.changed.connect(self.update)
        self.hand = _Hand(self, self.camera, NavigationSettings(), self)
        self.hand.clicked.connect(self._on_click)
        self.hand.picked.connect(self._on_double_click)
        self.hand.grabber = Marker(self, self.tools)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName(tr("Sections side by side"))
        loader.changed.connect(self.update)
        for signal in (session.changed, session.replaced, session.films_changed):
            signal.connect(self.renew)
        session.selection_changed.connect(self._on_selection)
        for signal in (session.film_changed, session.highlight_changed, session.cursor.moved,
                       self.tools.hidden_changed):
            signal.connect(self.update)
        session.marks_changed.connect(self._on_marks)

    def show_key(self, key):
        self.key, self._all = key, []
        self.renew()

    def _on_marks(self):
        if self.key == MARKED and self.isVisible():
            self.renew()
        self.update()

    def _on_selection(self):
        if self.key == CHOSEN and self.isVisible() and not self._busy_here():
            self.renew()
        self.update()

    def _busy_here(self):
        """Clicking a section chooses it; the others must not vanish because of that."""
        chosen = set(self.session.selection)
        return bool(chosen) and chosen <= {section.item for section in self._all}

    def renew(self):
        project = self.session.project
        if self.key == CHOSEN and self._busy_here():    # they may have been moved
            self._all = [type(section)(item.source, item.start, item.end, item.id)
                         for section in self._all
                         if (item := project.find(section.item)) is not None]
        else:
            self._all = sections_of(self.session, self.key)
        self.sections = [section for section in self._all if self.takes(section.source)]
        self.at = min(self.at, max(0, len(self.sections) - 1))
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

    def shown(self):
        """The numbers of the sections that have a cell."""
        if self.single:
            return [self.at] if self.sections else []
        return list(range(len(self.sections)))

    def _columns(self):
        return max(1, min(self.width() // _CELL[0], max(1, len(self.shown()))))

    def _lay_out(self):
        rows = -(-len(self.shown()) // self._columns())
        self.setMinimumHeight(0 if self.single else rows * _CELL[1])

    def cell(self, index):
        if self.single:
            return QRectF(self.rect())
        columns = self._columns()
        rows = max(1, -(-len(self.sections) // columns))
        wide, high = self.width() / columns, max(_CELL[1], self.height() / rows)
        return QRectF(index % columns * wide, index // columns * high, wide, high)

    def show_single(self, on, index=None):
        """One section fills the page, or all are side by side."""
        self.single = on
        self.go_to_section(self.current() or 0 if index is None else index)
        self._lay_out()
        self.renewed.emit()

    def go_to_section(self, index):
        if self.sections:
            self.at = min(max(index, 0), len(self.sections) - 1)
            self.camera.shift = 0.0, 0.0
            self.renewed.emit()
            self.update()

    def _index_at(self, place):
        return next((index for index in self.shown()
                     if self.cell(index).contains(place)), None)

    def _visible(self):
        """The part of the canvas that is on the screen."""
        if self._area is None:
            return QRectF(self.rect())
        top = self._area.verticalScrollBar().value()
        return QRectF(0, top, self.width(), self._area.viewport().height())

    # -- the mouse and keys ---------------------------------------------------------------

    def volume_at(self, place):
        index = self._index_at(place)
        drawing = self._drawn.get(index)
        if drawing is None or not drawing.planes:
            return None
        return self.sections[index].source, drawing.block, drawing.planes

    def stretch_under(self, word_id, place):
        """A word goes on the marks if it is let go there, else on the whole section."""
        index = self._index_at(place)
        if index is None:
            return None
        section, found = self.sections[index], self.volume_at(place)
        spot = place_under(found[1], found[2], place) if found else None
        return self.session.stretch_for(
            word_id, section.source, spot[0] if spot else -1,
            (section.start, section.end))

    def _on_click(self, place, several):
        index = self._index_at(place)
        if index is None:
            return
        section, drawing = self.sections[index], self._drawn.get(index)
        item = target_at(drawing.targets, place) if drawing is not None else None
        item = item or section.item
        if item:
            rest = [entry for entry in self.session.selection if entry != item]
            self.session.select(*(rest if several else ()), item)
        elif not several:
            self.session.select()
        if not several:
            self.at = index
            self.session.show_film(section.source)
            found = self.volume_at(place)
            spot = place_under(found[1], found[2], place) if found else None
            self.session.go_to(*(spot or (self.front(section),)))

    def _on_double_click(self, x, y):
        index = self._index_at(QPointF(x, y))
        if index is not None:
            self.opened.emit(self.sections[index])

    def current(self):
        """The number of the section that is in hand, or None."""
        if self.single:
            return self.at if self.sections else None
        chosen = next((index for index, section in enumerate(self.sections)
                       if section.item and section.item in self.session.selection), None)
        if chosen is None and self.at < len(self.sections) \
                and self.sections[self.at].source == self.session.source_id:
            return self.at if not self.sections[self.at].item else None
        return chosen

    def step(self, by):
        """Choose the section that is so many places further."""
        if not self.sections:
            return
        current = self.current()
        index = 0 if current is None else min(max(current + by, 0), len(self.sections) - 1)
        section = self.sections[index]
        self.at = index
        self.session.select(*([section.item] if section.item else []))
        self.session.show_film(section.source)
        self.session.go_to(self.front(section))
        self.go_to_section(index)
        if self._area is not None and not self.single:
            middle = self.cell(index).center()
            self._area.ensureVisible(int(middle.x()), int(middle.y()), 0, _CELL[1] // 2)

    def keyPressEvent(self, event):
        steps = {Qt.Key_Right: 1, Qt.Key_Left: -1, Qt.Key_Down: self._columns(),
                 Qt.Key_Up: -self._columns()}
        current = self.current()
        if event.key() in steps and self.sections:
            self.step(steps[event.key()])
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and current is not None:
            self.opened.emit(self.sections[current])
        elif self.on_key is None or not self.on_key(event):
            super().keyPressEvent(event)

    # -- drawing --------------------------------------------------------------------------

    def front(self, section):
        """The frame that a section shows at the front, for the shared playback."""
        fps = self.session.project.sources[section.source].fps
        return min(section.start + int(self.played * fps), section.end - 1)

    def _rows(self):
        """About how many rows of brackets there are, the same for all to keep one scale."""
        project, tools = self.session.project, self.tools
        sources = {section.source for section in self.sections}
        rows = 0
        if "sections" in tools.shows:
            rows += len({item.track for item in project.annotations.values()
                         if item.source in sources and item.track not in tools.hidden})
        if "groups" in tools.shows:
            rows += len([group for group in project.groups if group not in tools.hidden])
        return min(rows, 6)

    def block(self, index):
        cell, section = self.cell(index), self.sections[index]
        source = self.session.project.sources[section.source]
        # One scale for all, so that what is longer looks longer
        most = max(float(np.linalg.norm(size)) for size in self._sizes)
        rows = self._rows()
        room = min(cell.width() - 16, cell.height() - _TITLE - 8) / (1 + 0.07 * rows)
        middle = (cell.center().x() + self.camera.shift[0],
                  cell.center().y() + _TITLE / 2 + self.camera.shift[1] - 0.02 * rows * room)
        return Block(self.camera, middle, room / most * self.camera.zoom, self._sizes[index],
                     (source.width, source.height), (section.start, section.end))

    def scene(self, index):
        """The volume with its marks, as the view of one film and the saved figures have it."""
        section, session, tools = self.sections[index], self.session, self.tools
        source = session.project.sources[section.source]
        active = section.source == session.source_id
        shows = tools.shows if self.cell(index).width() >= _LEAST_FOR_NAMES \
            else tools.shows - {"names"}
        ghost = self.ghost if self.ghost and self.ghost[1][0] == section.source else None
        return Scene(
            session.project, section.source, (section.start, section.end),
            (self.front(section), source.width // 2, source.height // 2), True,
            self._sizes[index][2], session.cut_frames(section.source),
            frozenset(session.highlight), session.selection, (), tools.hidden, shows,
            frozenset(session.selection) if tools.only else None,
            marks=session.marks if active else None, ghost=ghost_of(session.project, ghost),
            cursor=session.cursor.frame if active else None,
            reach=max(float(np.linalg.norm(size)) for size in self._sizes))

    def volumes(self):
        """All sections whose film is there, as the dialog that saves them wants them."""
        result = []
        for index, section in enumerate(self.sections):
            path, source = self.session.file_of(section.source), \
                self.session.project.sources[section.source]
            if path is None:
                continue
            pictures = self.pictures(index)
            result.append((index, Volume(
                replace(self.scene(index), shows=self.tools.shows), path, pictures.volume if pictures else None,
                f"{self.name_of(section)}  {clock(section.start, source.fps)}  "
                f"{with_unit(self._seconds(section), 's')}")))
        return result

    def _place(self, section):
        source = self.session.project.sources[section.source]
        path = self.session.file_of(section.source)
        return None if path is None else (path, (source.width, source.height),
                                          (section.start, section.end),
                                          *(FINE if self.single else ()))

    def pictures(self, index):
        """The planes of a section as far as they were read, or None."""
        place = self._place(self.sections[index])
        volume = self.loader.volume(place) if place is not None else None
        if volume is None or not volume.done.any():
            return None
        pictures = self._pictures.get(place)
        if pictures is None or pictures.volume is not volume:
            pictures = self._pictures[place] = Pictures(volume, image_of)
        if not volume.done.all():
            pictures.forget()
        while len(self._pictures) > 2 * MOST:
            self._pictures.pop(next(iter(self._pictures)))
        return pictures

    def paintEvent(self, _event):
        seen = self._visible()
        cells = [index for index in self.shown() if self.cell(index).intersects(seen)]
        self.loader.want([place for index in cells[:MOST]
                          if (place := self._place(self.sections[index])) is not None])
        self._drawn = {}
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), style.BACKGROUND)
            if not self.sections:
                painter.setPen(style.DIM)
                painter.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, _EMPTY.get(
                    self.key, tr("Choose shots, sections or a group to see them side by side")))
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
        pictures = self.pictures(index) if loaded else None
        drawing = self._drawn[index] = VolumeDrawing(self.scene(index), block, cell)
        drawing.draw(painter, pictures, not self.camera.held)
        for group in groups[:1]:
            draw_lines(painter, block, block.edges(self.front(section)),
                       style.color_of(group.color), 1.8, dark=False)
        self._draw_title(painter, cell, section, source, groups,
                         pictures.volume if pictures else None, self._place(section))
        if index == self.current() and not self.single:
            painter.setPen(QPen(style.TEXT, 1.5))
            painter.drawRect(cell.adjusted(2, 2, -2, -2))
        elif section.item and section.item in self.session.selection and not self.single:
            painter.setPen(QPen(style.DIM, 1.5))
            painter.drawRect(cell.adjusted(2, 2, -2, -2))

    def name_of(self, section):
        """What a section is called: its film, and its label or word."""
        project = self.session.project
        item = project.find(section.item) if section.item else None
        word = project.categories.get(getattr(item, "category", ""))
        return " · ".join(filter(None, (project.sources[section.source].title,
                                        word.name if word else "", item.label if item else "")))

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
        name = self.name_of(section)
        painter.setFont(style.small(11, active))
        painter.setPen(style.TEXT if active else style.DIM)
        room = box.right() - x
        painter.drawText(QRectF(x + 2, box.y(), room, 15), Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(name, Qt.ElideRight, int(room - 2)))
        painter.setFont(style.digits(11))
        painter.setPen(style.DIM)
        text = f"{clock(section.start, source.fps)}  {with_unit(self._seconds(section), 's')}"
        if place is None:
            text += tr("  film not found")
        elif volume is None or not volume.done.any():
            text += tr("  reading…")
        painter.drawText(box.translated(0, 15), Qt.AlignVCenter, text)
        if active:
            painter.fillRect(QRectF(cell.x() + 1, cell.y() + 5, 2, 28), style.ACCENT)


class _CellSize:
    """A cell in place of the whole canvas, for the dialog."""

    def __init__(self, canvas):
        self.camera, self._cell = canvas.camera, canvas.cell(canvas.shown()[0])

    def width(self):
        return round(self._cell.width())

    def height(self):
        return round(self._cell.height())


_EMPTY = {
    MARKED: tr("Mark a stretch with I and O, or by dragging, to see it as a volume"),
    FILMS: tr("Choose at least one film above"), SHOTS: tr("No shots in the films chosen above")}


class SectionsView(QWidget):
    opened = Signal(object)
    figure_wanted = Signal()

    def __init__(self, session, tools=None, parent=None):
        super().__init__(parent)
        self.session = session
        self.loader = SectionLoader(self)
        self.canvas = SectionsCanvas(session, self.loader, tools)
        tools = self.canvas.tools
        self.films = FilmsButton(session)
        self.canvas.takes = self.films.takes
        self.films.changed.connect(self.canvas.renew)
        self.canvas.opened.connect(self.opened)
        self.what = QComboBox()
        self.what.setAccessibleName(tr("Sections to show"))
        self.what.setMinimumWidth(120)          # the lists give way first in a narrow window
        self.what.activated.connect(lambda _: self.canvas.show_key(self.what.currentData()))
        self.equal = QComboBox()
        self.equal.setAccessibleName(tr("Scale of the volumes"))
        self.equal.addItem(tr("Equal seconds"), "scale")
        self.equal.addItem(tr("Equal length"), "size")
        self.equal.setToolTip(tr("Equal seconds: one second is as deep in all of them.\n"
                                 "Equal length: all are as deep as the longest"))
        self.equal.activated.connect(lambda _: self._on_equal())
        self.equal.setMinimumWidth(100)
        self.view = Choice(["View…", _FIT, *VIEWS])
        self.view.setAccessibleName(tr("Look from"))
        self.view.setMinimumWidth(80)
        self.view.activated.connect(self._on_view)
        self.single = QToolButton()
        self.single.setText(tr("One at a time"))
        self.single.setCheckable(True)
        self.single.setToolTip(tr("On: one section fills the page, and ◀ ▶ go to the next.\n"
                                  "Off: all are side by side in one scale"))
        self.single.toggled.connect(lambda on: self.canvas.show_single(on))
        self.back, self.next = QToolButton(), QToolButton()
        for button, text, tip, by in ((self.back, "◀", tr("The section before (left arrow)"), -1),
                                      (self.next, "▶", tr("The next section (right arrow)"), 1)):
            button.setText(text)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, by=by: self.canvas.step(by))
        self.count = QLabel()
        self.count.setFont(style.digits(11))
        self.marks = MarksButton(session, tools, lambda: list(dict.fromkeys(
            section.source for section in self.canvas.sections)))
        self.marking = MarkingButton(tools)
        self.save = QToolButton()
        self.save.setText(tr("Save…"))
        self.save.setToolTip(tr("Save one volume, or all on one sheet, as a picture or a video"))
        self.save.clicked.connect(lambda: self.figure_wanted.emit())
        self.play = QPushButton(tr("Play all"))
        self.play.setCheckable(True)
        self.play.setToolTip(tr("Let all sections run together, each from its beginning"))
        self.play.toggled.connect(self._on_play)
        self.place = QSlider(Qt.Horizontal)
        self.place.setRange(0, 1000)
        self.place.setAccessibleName(tr("Time in the sections"))
        self.place.valueChanged.connect(self._on_slider)
        self.time = QLabel("0.0 s")
        self.time.setFont(style.digits(11))
        self.time.setMinimumWidth(60)
        above, below = QHBoxLayout(), QHBoxLayout()
        for bar, widgets in (
                (above, (QLabel(tr("Show")), self.what, self.films, self.single, self.back,
                         self.count, self.next)),
                (below, (self.play, self.place, self.time, self.view, self.equal, self.marks,
                         self.marking, self.save))):
            bar.setContentsMargins(8, 4, 8, 4)
            bar.setSpacing(6)
            for widget in widgets:
                bar.addWidget(widget, 1 if widget is self.place else 0)
        above.addStretch(1)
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
        column.addLayout(above)
        column.addWidget(self.area, 1)
        column.addLayout(below)
        self._timer = QTimer(self, interval=_TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._then = 0.0
        self._moving = False
        for signal in (session.changed, session.replaced):
            signal.connect(self._fill)
        for signal in (self.canvas.renewed, session.selection_changed):
            signal.connect(self._show_count)
        self.canvas.renewed.connect(self._show_time)
        self._fill()
        self._show_count()

    def _show_count(self):
        current, count = self.canvas.current(), len(self.canvas.sections)
        self.count.setText(f"{'–' if current is None else current + 1} / {count}")
        for button in (self.back, self.next):
            button.setEnabled(count > 1)

    def _fill(self):
        fill(self.what, kinds(self.session))
        if self.what.currentData() != self.canvas.key:
            self.canvas.show_key(self.what.currentData())

    def show_key(self, key):
        """Look at a group, what is chosen or the films.  The id of a film: only its shots."""
        if key in self.session.project.sources:
            self.films.only(key)
            key = SHOTS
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
        name, camera = self.view.itemText(index), self.canvas.camera
        if name == _FIT:
            camera.look_from(replace(camera.look(), zoom=1.0, shift=(0.0, 0.0)))
        elif index:
            camera.view(name)
        self.view.setCurrentIndex(0)

    def figure_dialog(self, parent):
        """The dialog that saves what is shown, or None if there is nothing."""
        canvas = self.canvas
        found = canvas.volumes()
        if not found:
            return None
        current = canvas.current() or 0
        at = next((place for place, (index, _) in enumerate(found) if index == current), 0)
        return FigureDialog(self.session, _CellSize(canvas), parent=parent,
                            volumes=[volume for _, volume in found], at=at,
                            together=not canvas.single)

    # -- playing together -----------------------------------------------------------------

    def _on_play(self, on):
        if on:
            if self.canvas.played >= self.canvas.longest():
                self._go_to(0.0)
            self._then = time.monotonic()
            self._timer.start()
        else:
            self._timer.stop()
        self.play.setText(tr("Pause") if on else tr("Play all"))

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
                "yaw": camera.yaw, "pitch": camera.pitch, "single": self.canvas.single,
                "without": sorted(self.films.without)}

    def restore(self, state):
        without = state.get("without")
        self.films.leave_out(entry for entry in (without if isinstance(without, list) else ())
                             if entry in self.session.project.sources)
        self.equal.setCurrentIndex(max(0, self.equal.findData(state.get("equal"))))
        self._on_equal()
        self.show_key(state.get("what") or FILMS)
        self.single.setChecked(bool(state.get("single", False)))
        for name in ("yaw", "pitch"):
            setattr(self.canvas.camera, name, float(state.get(
                name, getattr(self.canvas.camera, name))))

    def close_reader(self):
        self._timer.stop()
        return self.loader.close()
