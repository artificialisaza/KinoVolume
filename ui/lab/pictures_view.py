"""One picture for each section: a still, an average, what changed or where it moved.

They can be sorted by any measure and chosen many at a time, to give them words.
"""

import math
import os
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QLabel, QScrollArea, QSlider, QToolTip, QVBoxLayout, QWidget)

from lab import coding, pictures
from lab.model import Shot
from lab.units import clock, seconds
from ui import icons
from ui.lab import style
from ui.lab.canvas import image_of
from ui.lab.choices import (
    CHOSEN, FILMS, MARKED, SHOTS, FilmsButton, fill, kinds, sections_of)
from ui.lab.on_volume import WordTarget, word_in
from ui.lab.parts import ControlRow, label, tool_button
from ui.lab.picture_files import Part
from ui.lab.picture_loader import PictureLoader, Wanted
from ui.lab.pictures_dialog import PicturesDialog
from ui.widgets.info_button import InfoButton
from utils.language import tr

ONE_SCALE, OWN_SCALE = "one", "own"
SIZES = 110, 640                # of a cell, for the slider
_SIZE = 210
_GAP, _EDGE = 10, 8
_WORDS = 34                     # pixels for the two lines under a picture
_LOADED = 320, 640, 1280        # widths that are made; the next larger one is shown
_AHEAD = 1.0                    # screens below the visible part that are made too
_EMPTY = {
    MARKED: tr("Mark a stretch with I and O to see its picture"),
    CHOSEN: tr("Choose shots or sections to see their pictures"),
    FILMS: tr("Choose at least one film above"), SHOTS: tr("No shots in the films chosen above")}


@dataclass(frozen=True)
class Cell:
    """A section with all that is written about it."""

    section: object
    name: str               # of the shot, or its word or label
    word: str               # to sort by: the word or label only
    value: str = ""         # of the measure they are sorted by
    colors: tuple = ()      # (colour, short text) of groups and words that apply here


class PicturesCanvas(WordTarget, QWidget):
    opened = Signal(object)
    renewed = Signal()

    def __init__(self, session, loader, parent=None):
        super().__init__(parent)
        self.session, self.loader = session, loader
        self.takes = lambda source_id: True     # whether a film takes part
        self.key, self.kind = SHOTS, pictures.MIDDLE
        self.measure, self.falling = pictures.TIME, False
        self.scale, self.size = ONE_SCALE, _SIZE
        self.at = 0                     # the cell that the keys start from
        self.on_key = None
        self.cells = []
        self._sections = []             # in the order of time
        self._all = []                  # also those of films that are left out
        self._aspect = 0.75             # height / width of the tallest film
        self._cuts = {}                 # film -> the first frames of its shots
        self._places = {}               # number of a cell on screen -> Wanted, or None
        self._strongest = {}            # (kind, section) -> its strongest movement
        self._images = {}               # (Wanted, end of its scale) -> QImage
        self._anchor = None             # where a range that is chosen with Shift began
        self._area = None               # the scroll area around it
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName(tr("Pictures of the sections"))
        loader.changed.connect(self._on_made)
        for signal in (session.changed, session.replaced, session.films_changed):
            signal.connect(self.renew)
        session.features_changed.connect(self._on_features)
        session.selection_changed.connect(self._on_selection)
        session.film_changed.connect(self.update)
        session.marks_changed.connect(self._on_marks)

    # -- what is shown --------------------------------------------------------------------

    def show_key(self, key):
        self.key, self._all = key, []
        self.at, self._anchor = 0, None
        self.renew()

    def show_kind(self, kind):
        self.kind = kind
        self._images.clear()
        self.renewed.emit()
        self.update()

    def sort_by(self, measure, falling=False):
        self.measure, self.falling = measure, falling
        self.renew()

    def set_size(self, size):
        """Larger or smaller cells; the section in hand, or the first one, stays in sight."""
        seen = self._visible()
        cells = self._between(seen.top() + 1, seen.bottom())
        chosen = set(self.session.selection)
        kept = next((index for index in cells if self.cells[index].section.item in chosen),
                    next(iter(cells), None))
        self.size = size
        self._lay_out()
        if kept is not None and self._area is not None:
            self.resize(self.width(), max(self.minimumHeight(), int(seen.height())))
            self._show(kept)
        self.update()

    def _on_marks(self):
        if self.key == MARKED and self.isVisible():
            self.renew()

    def _on_features(self):
        if self.measure not in (pictures.TIME, pictures.LENGTH, pictures.NAME):
            self.renew()

    def _on_selection(self):
        if self.key == CHOSEN and self.isVisible() and not self._busy_here():
            self.renew()
        self.update()

    def _busy_here(self):
        """Clicking a section chooses it; the others must not vanish because of that."""
        chosen = set(self.session.selection)
        return bool(chosen) and chosen <= {section.item for section in self._all}

    def renew(self):
        if not self.isVisible():
            return
        project = self.session.project
        if self.key == CHOSEN and self._busy_here():
            self._all = [replace(section, start=item.start, end=item.end)
                         for section in self._all
                         if (item := project.find(section.item)) is not None]
        else:
            self._all = sections_of(self.session, self.key)
        self._sections = [section for section in self._all if self.takes(section.source)]
        at = self.cells[self.at].section if self.at < len(self.cells) else None
        cells = self._described(project)
        found = pictures.values(
            project, [cell.section.span for cell in cells], self.session.series(), self.measure,
            [cell.word for cell in cells])
        _, unit = pictures.measures(pictures.MEASURES)[self.measure]
        if self.measure not in (pictures.TIME, pictures.NAME):
            cells = [replace(cell, value=pictures.said(value, unit))
                     for cell, value in zip(cells, found, strict=True)]
        self.cells = [cells[place] for place in pictures.in_order(found, self.falling)]
        self.at = next((place for place, cell in enumerate(self.cells) if cell.section == at), 0)
        shown = {section.source for section in self._sections}
        self._cuts = {source: self.session.cut_frames(source) for source in shown}
        self._aspect = max((source.height / source.width for source in project.sources.values()
                            if source.id in shown and source.width), default=0.75)
        self._aspect = min(self._aspect, 1.5)
        self._lay_out()
        self.renewed.emit()
        self.update()

    def _described(self, project):
        """A :class:`Cell` for each section, in the order of time."""
        shown = dict.fromkeys(section.source for section in self._sections)
        numbers = {shot.id: number for source in shown
                   for number, shot in enumerate(project.in_source("shots", source), 1)}
        words = {source: _Words(project, source) for source in shown}
        grouped = defaultdict(list)     # an item or a stretch -> its groups
        for group in project.groups.values():
            for member in group.members:
                grouped[member.ref or (member.source, member.start, member.end)].append(group)
        cells = []
        for section in self._sections:
            item = project.find(section.item) if section.item else None
            source = project.sources[section.source]
            category = project.categories.get(getattr(item, "category", ""))
            label = item.label if item is not None else ""
            word = label or (category.name if category else "")
            own = [tr("Shot {numbers}",
                      numbers=numbers[item.id])] if isinstance(item, Shot) and item.id in numbers \
                else [category.name] if category else []
            film = os.path.splitext(source.title)[0] if source.title == source.name \
                else source.title
            name = [film] if len(shown) > 1 or self.key == FILMS else []
            name += own + [label] * bool(label)
            applies = [entry for entry in words[section.source].over(section)
                       if category is None or entry.id != category.id]
            marks = [(group.color, group.code)
                     for group in grouped.get(section.item or section.span, ())]
            marks += [(entry.color, entry.name)
                      for entry in [category] * bool(category) + applies]
            cells.append(Cell(section, " · ".join(name) or film,
                              word or (applies[0].name if applies else ""), "",
                              tuple(dict.fromkeys(marks))))
        return cells

    # -- where the cells are --------------------------------------------------------------

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay_out()

    def _size(self):
        """How wide a cell is at least: as set, but one always fits on the screen."""
        room = self._visible().height() - _WORDS - _GAP - 2 * _EDGE
        return min(self.size, max(SIZES[0], room / self._aspect))

    def _columns(self):
        return max(1, int((self.width() - 2 * _EDGE + _GAP) // (self._size() + _GAP)))

    def _step(self):
        """How far it is from one cell to the next, across and down."""
        columns = self._columns()
        size = self._size()
        across = (self.width() - 2 * _EDGE + _GAP) / columns if size == self.size \
            and len(self.cells) >= columns else size + _GAP
        return across, (across - _GAP) * self._aspect + _WORDS + _GAP

    def _lay_out(self):
        rows = -(-len(self.cells) // self._columns())
        self.setMinimumHeight(math.ceil(rows * self._step()[1]) + 2 * _EDGE)

    def cell(self, index):
        """The place of a picture with the words under it."""
        across, down = self._step()
        columns = self._columns()
        return QRectF(_EDGE + index % columns * across, _EDGE + index // columns * down,
                      across - _GAP, down - _GAP)

    def _index_at(self, place):
        across, down = self._step()
        column = int((place.x() - _EDGE) // across)
        index = int((place.y() - _EDGE) // down) * self._columns() + column
        inside = 0 <= column < self._columns() and 0 <= index < len(self.cells)
        return index if inside and self.cell(index).contains(place) else None

    def _visible(self):
        """The part of the canvas that is on the screen."""
        if self._area is None:
            return QRectF(self.rect())
        return QRectF(0, self._area.verticalScrollBar().value(), self.width(),
                      self._area.viewport().height())

    def _between(self, top, bottom):
        """The numbers of the cells that can be seen between two heights."""
        down, columns = self._step()[1], self._columns()
        first = max(0, int((top - _EDGE) // down)) * columns
        last = (int((bottom - _EDGE) // down) + 1) * columns
        return range(min(first, len(self.cells)), min(max(last, 0), len(self.cells)))

    def _show(self, index):
        if self._area is not None:
            box = self.cell(index)
            self._area.ensureVisible(int(box.center().x()), int(box.center().y()), 0,
                                     int(box.height() / 2) + _EDGE)

    # -- the pictures ---------------------------------------------------------------------

    def wanted(self, index, width=None):
        """What to make for a cell, or None if the film isn't found."""
        section = self.cells[index].section
        path = self.session.file_of(section.source)
        if path is None:
            return None
        if width is None:
            needed = self.cell(index).width() * self.devicePixelRatioF()
            width = next((entry for entry in _LOADED if entry >= needed), _LOADED[-1])
        cuts = self._cuts.get(section.source, ()) if self.kind in pictures.MAPS else ()
        cuts = cuts[bisect_right(cuts, section.start):bisect_left(cuts, section.end)]
        return Wanted(path, self.kind, section.start, section.end,
                      float(self.session.project.sources[section.source].fps), cuts, width)

    def _found(self, place):
        """``(tried, picture)``; while it is made, one of another size if there is one."""
        tried, made = self.loader.made(place)
        if made is None:
            others = (self.loader.made(replace(place, width=width))[1] for width in _LOADED)
            made = next((other for other in others if other is not None), None)
        return tried, made

    def _on_made(self):
        """Remember how much moves, for the common scale."""
        if self.kind in pictures.MAPS:
            for index, place in self._places.items():
                made = self.loader.made(place)[1] if place is not None else None
                if made is not None and index < len(self.cells):
                    self._strongest[self.kind, self.cells[index].section] = made.strongest()
        self.update()

    def scale_end(self):
        """The end of the common scale: of the strongest of all that was seen of these."""
        found = (self._strongest.get((self.kind, cell.section)) for cell in self.cells)
        return pictures.scale_end([value for value in found if value is not None])

    def _image(self, place, made, top):
        key = place, made.picture.shape, top
        if key not in self._images:
            while len(self._images) > 200:
                self._images.pop(next(iter(self._images)))
            self._images[key] = image_of(made.painted(top))
        return self._images[key]

    def parts(self):
        """``(all that can be saved, the places of the chosen ones among them)``."""
        project, series = self.session.project, self.session.series()
        spans = [cell.section.span for cell in self.cells]
        columns = {measure: pictures.values(project, spans, series, measure)
                   for measure in pictures.measures(self.known())
                   if measure not in (pictures.TIME, pictures.NAME, pictures.LENGTH)}
        parts, chosen = [], []
        for index, cell in enumerate(self.cells):
            wanted = self.wanted(index, _LOADED[0])
            if wanted is None:
                continue
            if cell.section.item and cell.section.item in self.session.selection:
                chosen.append(len(parts))
            source = project.sources[cell.section.source]
            length = pictures.said(
                seconds(cell.section.end - cell.section.start, source.fps), "s")
            parts.append(Part(
                wanted, source.title, cell.name, (source.width, source.height),
                tuple(text for _, text in cell.colors),
                " · ".join(filter(None, (self._short(columns, index), length,
                                         _moment(cell.section.start, source.fps)))),
                tuple((measure, found[index]) for measure, found in columns.items())))
        return parts, chosen

    def _short(self, columns, index):
        """The value of the measure that the pictures are sorted by."""
        if self.measure not in columns:
            return ""
        return pictures.said(columns[self.measure][index],
                             pictures.measures(pictures.MEASURES)[self.measure][1], short=True)

    # -- the mouse and keys ---------------------------------------------------------------

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        self.setFocus()
        index, held = self._index_at(event.position()), event.modifiers()
        if index is None:
            if not held:
                self.session.select()
        elif held & Qt.ShiftModifier:
            self._choose_to(index)
        elif held & Qt.ControlModifier:
            self._toggle(index)
        else:
            self.take(index)

    def mouseDoubleClickEvent(self, event):
        index = self._index_at(event.position())
        if index is not None and event.button() == Qt.LeftButton:
            self.opened.emit(self.cells[index].section)

    def take(self, index):
        """Choose one section and go to its film."""
        section = self.cells[index].section
        self.at = self._anchor = index
        self.session.show_film(section.source)
        if section.item:
            self.session.select(section.item)
        else:
            self.session.select()
            if self.key != FILMS:
                self.session.set_marks((section.start, section.end))
        self.session.go_to(section.start)
        self.update()

    def _toggle(self, index):
        self.at = self._anchor = index
        item = self.cells[index].section.item
        chosen = list(self.session.selection)
        if item in chosen:
            chosen.remove(item)
        elif item:
            chosen.append(item)
        self.session.select(*chosen)

    def _choose_to(self, index):
        """All from where the choice began to here, in the order that is shown."""
        anchor = self.at if self._anchor is None else self._anchor
        first, last = sorted((min(anchor, len(self.cells) - 1), index))
        self._anchor, self.at = anchor, index
        self.session.select(*(cell.section.item for cell in self.cells[first:last + 1]
                              if cell.section.item))

    def choose_all(self):
        self.session.select(*(cell.section.item for cell in self.cells if cell.section.item))

    def keyPressEvent(self, event):
        steps = {Qt.Key_Right: 1, Qt.Key_Left: -1, Qt.Key_Down: self._columns(),
                 Qt.Key_Up: -self._columns()}
        if event.matches(QKeySequence.SelectAll):
            self.choose_all()
        elif event.key() in steps and self.cells and not event.modifiers() & Qt.ControlModifier:
            index = self.at + steps[event.key()]
            if 0 <= index < len(self.cells):
                if event.modifiers() & Qt.ShiftModifier:
                    self._choose_to(index)
                else:
                    self.take(index)
                self._show(index)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.at < len(self.cells):
            self.opened.emit(self.cells[self.at].section)
        elif self.on_key is None or not self.on_key(event):
            super().keyPressEvent(event)

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            index = self._index_at(QPointF(event.pos()))
            if index is None:
                QToolTip.hideText()
            else:
                QToolTip.showText(event.globalPos(), "\n".join(self.about(index)), self)
            return True
        return super().event(event)

    def about(self, index):
        """All that is known of a section, a line for each measure."""
        cell = self.cells[index]
        project, span = self.session.project, cell.section.span
        fps = project.sources[span[0]].fps
        lines = [cell.name, tr("{clock} to {clock2}, frames {span} to {value}",
                               clock=clock(span[1], fps), clock2=clock(span[2], fps), span=span[1],
                               value=span[2] - 1)]
        lines += [text for _, text in cell.colors]
        series = self.session.series()
        for measure, (title, unit) in pictures.measures(self.known()).items():
            if measure in (pictures.TIME, pictures.NAME):
                continue
            value, = pictures.values(project, [span], series, measure)
            if value is not None:
                lines.append(f"{title}: {pictures.said(value, unit)}")
        return lines

    def known(self):
        """The names of the values that were calculated for a film that is shown."""
        shown = {section.source for section in self._sections}
        return {name for source, values in self.session.series().items() if source in shown
                for name in values}

    # -- words ----------------------------------------------------------------------------

    def stretch_under(self, word_id, place):
        """A word goes on the whole section, whatever else is marked."""
        index = self._index_at(place)
        return None if index is None else self.cells[index].section.span

    def dropEvent(self, event):
        """On one of several chosen sections: on all of them."""
        word, index = word_in(event), self._index_at(event.position())
        section = self.cells[index].section if word and index is not None else None
        if section is None or section.item not in self.session.selection \
                or len(self.session.selection) < 2:
            super().dropEvent(event)
            return
        self.ghost = None
        self.session.attempt(coding.code_spans, self.session.history,
                             self.session.project.track_of(word).id,
                             self.session.selected_spans(), word)
        event.acceptProposedAction()
        self.update()

    # -- drawing --------------------------------------------------------------------------

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), style.BACKGROUND)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        seen = self._visible()
        if not self.cells:
            painter.setPen(style.DIM)
            painter.drawText(seen, Qt.AlignCenter | Qt.TextWordWrap,
                             _EMPTY.get(self.key, tr("There are no sections here")))
            painter.end()
            self._places = {}
            self.loader.want([])
            return
        now = self._between(seen.top(), seen.bottom())
        later = self._between(seen.bottom(), seen.bottom() + _AHEAD * seen.height())
        places = self._places = {index: self.wanted(index)
                                 for index in dict.fromkeys((*now, *later))}
        self.loader.want([place for place in places.values() if place is not None])
        top = self.scale_end() if self.has_scale() else None
        chosen = frozenset(self.session.selection)
        for index in now:
            self._draw(painter, index, places[index], top, chosen)
        painter.end()

    def has_scale(self):
        return self.kind in pictures.MAPS and self.scale == ONE_SCALE

    def _draw(self, painter, index, place, top, chosen):
        cell, box = self.cells[index], self.cell(index)
        frame = QRectF(box.x(), box.y(), box.width(), box.height() - _WORDS)
        tried, made = self._found(place) if place is not None else (True, None)
        painter.fillRect(frame, style.PANEL)
        own = ""
        if made is not None:
            if made.heat is not None and top is None:
                top = pictures.scale_end([made.strongest()])
                own = tr("to {percent}", percent=pictures.percent(top))
            image = self._image(place, made, top)
            factor = min(frame.width() / image.width(), frame.height() / image.height())
            wide, high = image.width() * factor, image.height() * factor
            painter.drawImage(QRectF(frame.center().x() - wide / 2,
                                     frame.center().y() - high / 2, wide, high), image)
        else:
            painter.setPen(style.DIM)
            painter.setFont(style.small(11))
            painter.drawText(frame, Qt.AlignCenter, tr("Film not found") if place is None else
                             tr("Can't be read") if tried else "…")
        self._draw_colors(painter, frame, cell)
        self._draw_words(painter, box, cell, own)
        ghost = self.ghost and self.ghost[1] == cell.section.span
        is_chosen = cell.section.item in chosen if cell.section.item else \
            index == self.at and self.key != FILMS and not chosen
        if is_chosen or ghost:
            painter.setPen(QPen(style.ACCENT, 3))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(frame.adjusted(-1, -1, 1, 1))

    def _draw_colors(self, painter, frame, cell):
        """Groups and words as small signs in the picture, as many as there is room for."""
        x, y = frame.x() + 4, frame.y() + 4
        painter.setFont(style.small(10, True))
        for color, text in cell.colors:
            room = frame.right() - 4 - x
            if room < 14:
                break
            metrics = painter.fontMetrics()
            text = metrics.elidedText(text, Qt.ElideRight, int(min(room, 110) - 8))
            wide = max(14.0, metrics.horizontalAdvance(text) + 8)
            painter.fillRect(QRectF(x, y, wide, 15), style.color_of(color))
            painter.setPen(style.text_on(style.color_of(color)))
            painter.drawText(QRectF(x, y, wide, 15), Qt.AlignCenter, text)
            x += wide + 3

    def _draw_words(self, painter, box, cell, own):
        source = self.session.project.sources[cell.section.source]
        active = cell.section.source == self.session.source_id
        line = QRectF(box.x(), box.bottom() - _WORDS + 3, box.width(), 15)
        painter.setFont(style.small(11, bool(cell.value)))
        painter.setPen(style.TEXT)
        value = own or cell.value
        wide = painter.fontMetrics().horizontalAdvance(value) + 6 if value else 0
        painter.drawText(line, Qt.AlignVCenter | Qt.AlignRight, value)
        painter.setFont(style.small(11))
        painter.setPen(style.TEXT if active else style.DIM)
        painter.drawText(line, Qt.AlignVCenter, painter.fontMetrics().elidedText(
            cell.name, Qt.ElideMiddle, int(line.width() - wide)))
        painter.setFont(style.digits(10))
        painter.setPen(style.DIM)
        length = seconds(cell.section.end - cell.section.start, source.fps)
        text = f"{_moment(cell.section.start, source.fps)}  {pictures.said(length, 's')}"
        painter.drawText(line.translated(0, 14), Qt.AlignVCenter, painter.fontMetrics(
        ).elidedText(text, Qt.ElideRight, int(line.width())))


def _moment(frame, fps):
    """The clock without parts of a second."""
    return clock(frame, fps).partition(".")[0]


class _Words:
    """Finds the words that apply to at least half of a stretch of a film."""

    def __init__(self, project, source_id):
        items = [item for item in project.in_source("annotations", source_id) if item.category]
        self._words = [project.categories[item.category] for item in items]
        self._starts = np.array([item.start for item in items], np.int64)
        self._ends = np.array([item.end for item in items], np.int64)

    def over(self, section):
        shared = np.minimum(self._ends, section.end) - np.maximum(self._starts, section.start)
        found = (self._words[place] for place in
                 np.flatnonzero(2 * shared >= section.end - section.start))
        return list({word.id: word for word in found}.values())


class ScaleBar(QWidget):
    """The colours of movement with the numbers at both ends."""

    def __init__(self, canvas):
        super().__init__()
        self._canvas = canvas
        self.setFixedSize(230, 20)
        self.setAccessibleName(tr("Scale of movement"))
        self.setToolTip(tr("How much a place changes in a twelfth of a second on average, in "
                           "percent of the way from black to white"))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setFont(style.digits(10))
        painter.setPen(style.DIM)
        end = pictures.shared_end(self._canvas.scale_end())
        painter.drawText(self.rect(), Qt.AlignVCenter, "0")
        painter.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignRight, end)
        box = QRectF(12, 5, self.width() - 18 - painter.fontMetrics().horizontalAdvance(end), 10)
        colors = QLinearGradient(box.topLeft(), box.topRight())
        for place, color in enumerate(pictures.scale_colors(16)):
            colors.setColorAt(place / 15, QColor(*map(int, color)))
        painter.fillRect(box, colors)
        painter.end()


class PicturesView(QWidget):
    opened = Signal(object)
    save_wanted = Signal()
    method_wanted = Signal(str)

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.loader = PictureLoader(self)
        self.canvas = PicturesCanvas(session, self.loader)
        self.canvas.opened.connect(self.opened)
        self.films = FilmsButton(session)
        self.canvas.takes = self.films.takes
        self.films.changed.connect(self.canvas.renew)
        self.what = QComboBox()
        self.what.setAccessibleName(tr("Sections to show"))
        self.what.setMinimumWidth(150)
        self.what.activated.connect(lambda _: self.canvas.show_key(self.what.currentData()))
        self.kind = QComboBox()
        self.kind.setAccessibleName(tr("Kind of picture"))
        for name, kind in pictures.KINDS.items():
            self.kind.addItem(kind.title, name)
            self.kind.setItemData(self.kind.count() - 1, kind.about, Qt.ToolTipRole)
        self.kind.currentIndexChanged.connect(lambda _: self._on_kind())
        self.explain = tool_button(
            tr("About this picture"), "", tr("How this picture is made, and when it misleads"),
            lambda: self.method_wanted.emit(
                self.canvas.kind if self.canvas.kind not in pictures.STILLS else "stills"))
        self.sort = QComboBox()
        self.sort.setAccessibleName(tr("Sort by"))
        self.sort.setMinimumWidth(150)
        self.sort.activated.connect(lambda _: self._on_sort())
        self.falling = tool_button(tr("First to Last"), "up", checks=True)
        self.falling.toggled.connect(lambda _: self._on_sort())
        self.size = QSlider(Qt.Horizontal)
        self.size.setRange(*SIZES)
        self.size.setValue(_SIZE)
        self.size.setFixedWidth(110)
        self.size.setAccessibleName(tr("Size of the pictures"))
        self.size.setToolTip(tr("Size of the pictures"))
        self.size.valueChanged.connect(self.canvas.set_size)
        self.scale = QComboBox()
        self.scale.setAccessibleName(tr("Colours of movement"))
        self.scale.addItem(tr("One scale"), ONE_SCALE)
        self.scale.addItem(tr("Each its own"), OWN_SCALE)
        self.scale.setToolTip(
            tr("One scale: a colour means the same in all pictures.\n"
               "Each its own: also a quiet section uses all colours; its end is under the picture"))
        self.scale.currentIndexChanged.connect(lambda _: self._on_kind())
        self.bar = ScaleBar(self.canvas)
        self.loader.changed.connect(self.bar.update)
        self.count = QLabel()
        self.count.setFont(style.digits(11))
        self.save = tool_button(tr("Save Pictures…"), "camera",
                                tr("Save these pictures on one sheet, or each as a file"),
                                lambda: self.save_wanted.emit())
        above, below = ControlRow(), ControlRow(below=True)
        above.put(label(tr("Pictures of")), self.what, self.films, label(tr("as")), self.kind,
                  InfoButton("picture_kinds"), self.explain)
        above.add_stretch()
        above.put(self.count, InfoButton("pictures"))
        below.put(label(tr("Sort by")), self.sort, self.falling, self.scale, self.bar)
        below.add_stretch()
        below.put(label(tr("Size")), self.size, self.save)
        self.area = QScrollArea()
        self.area.setWidget(self.canvas)
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Always there: a bar that comes and goes changes the width, and with it the height
        self.area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.area.setFocusPolicy(Qt.NoFocus)
        self.area.verticalScrollBar().valueChanged.connect(lambda _: self.canvas.update())
        self.canvas._area = self.area
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(above)
        column.addWidget(self.area, 1)
        column.addWidget(below)
        for signal in (session.changed, session.replaced):
            signal.connect(self._fill)
        session.features_changed.connect(self._fill_measures)
        for signal in (self.canvas.renewed, session.selection_changed):
            signal.connect(self._show_count)
        self._fill()
        self._on_kind()
        self._on_sort()

    def _fill(self):
        fill(self.what, kinds(self.session), self._first())
        if self.what.currentData() != self.canvas.key:
            self.canvas.show_key(self.what.currentData())
        self._fill_measures()

    def _first(self):
        """The shots, if there are any."""
        return next((place for place, (_, key) in enumerate(kinds(self.session))
                     if key == SHOTS), 0)

    def _fill_measures(self):
        if not self.isVisible() and self.sort.count():
            return
        known = {name for values in self.session.series().values() for name in values}
        fill(self.sort, [(title, name) for name, (title, _) in
                         pictures.measures(known).items()])
        if self.sort.currentData() != self.canvas.measure:
            self._on_sort()

    def _on_kind(self):
        moving = self.kind.currentData() in pictures.MAPS
        self.canvas.scale = self.scale.currentData()
        self.scale.setVisible(moving)
        self.bar.setVisible(moving and self.canvas.scale == ONE_SCALE)
        self.kind.setToolTip(pictures.KINDS[self.kind.currentData()].about)
        self.canvas.show_kind(self.kind.currentData())

    def _on_sort(self):
        falling = self.falling.isChecked()
        if self.sort.currentData() in (None, pictures.TIME):
            words = tr("Last to First") if falling else tr("First to Last")
        else:
            words = tr("Largest first") if falling else tr("Smallest first")
        self.falling.setText(words)
        self.falling.setAccessibleName(self.falling.text())
        icons.put(self.falling, "down" if falling else "up", 15)
        self.falling.setToolTip(tr("{order}. Click to turn it round", order=words))
        self.canvas.sort_by(self.sort.currentData() or pictures.TIME, falling)

    def _show_count(self):
        chosen = {cell.section.item for cell in self.canvas.cells if cell.section.item} \
            & set(self.session.selection)
        text = tr("{cells} pictures", cells=len(self.canvas.cells)) if len(self.canvas.cells) != 1 \
            else tr("1 picture")
        self.count.setText(tr("{chosen} chosen of {words}", chosen=len(chosen),
                              words=text) if chosen else text)

    def show_key(self, key):
        """Look at a group, a word or the films.  The id of a film: only its shots."""
        if key in self.session.project.sources:
            self.films.only(key)
            key = SHOTS
        place = self.what.findData(key)
        if place >= 0:
            self.what.setCurrentIndex(place)
            self.canvas.show_key(key)

    def dialog(self, parent):
        """The one that saves what is shown, or None if there is nothing to save."""
        parts, chosen = self.canvas.parts()
        if not parts:
            return None
        kind = pictures.KINDS[self.canvas.kind]
        sections = self.what.currentText().strip()
        note = kind.title
        if self.canvas.measure != pictures.TIME:
            unit = pictures.measures(pictures.MEASURES)[self.canvas.measure][1]
            unit = f" ({unit})" if unit and self.canvas.measure != pictures.LENGTH else ""
            note += tr(". Sorted by: {lower}{unit}, {value} first",
                       lower=self.sort.currentText().lower(), unit=unit,
                       value=tr('the largest') if self.canvas.falling else tr('the smallest'))
        films = list(dict.fromkeys(part.film for part in parts))
        title = f"{films[0]}: {sections[0].lower()}{sections[1:]}" if len(films) == 1 \
            else sections
        return PicturesDialog(self.session, parts, chosen, title, note,
                              self.canvas.scale == OWN_SCALE, 0, parent)

    def showEvent(self, event):
        super().showEvent(event)
        self._fill_measures()
        self.canvas.renew()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.loader.want([])

    def state(self):
        return {"what": self.what.currentData(), "kind": self.kind.currentData(),
                "sort": self.sort.currentData(), "falling": self.falling.isChecked(),
                "size": self.size.value(), "scale": self.scale.currentData(),
                "without": sorted(self.films.without)}

    def restore(self, state):
        without = state.get("without")
        self.films.leave_out(entry for entry in (without if isinstance(without, list) else ())
                             if entry in self.session.project.sources)
        for box, name in ((self.kind, "kind"), (self.scale, "scale"), (self.sort, "sort")):
            box.setCurrentIndex(max(0, box.findData(state.get(name))))
        self.falling.setChecked(bool(state.get("falling", False)))
        self._on_sort()
        self.size.setValue(int(state.get("size", _SIZE)))
        if state.get("what"):
            self.show_key(state["what"])

    def close_reader(self):
        return self.loader.close()
