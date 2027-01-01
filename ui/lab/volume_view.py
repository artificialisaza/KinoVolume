"""The shown stretch of film as a block: planes at the crosshair, or solid from now on.

Sections are brackets under the block, regions with a time are tubes, points are pins;
``volume_drawing`` draws them.
"""

from dataclasses import replace

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QSizePolicy, QSlider, QToolButton, QVBoxLayout,
    QWidget)

from lab.units import seconds
from ui.lab import style
from ui.lab.boxes import VIEWS, BoxCamera, Pictures, clamp_zoom, place_under
from ui.lab.canvas import image_of
from ui.lab.marks_list import MarksButton
from ui.lab.on_volume import Marker, MarkingButton, WordTarget
from ui.lab.volume_drawing import EVERYTHING, Scene, VolumeDrawing, measured
from ui.preview.navigation import Navigation, NavigationSettings
from ui.widgets.choice import Choice
from utils.language import tr

_REACH = 8
_DRAG = 4
_FIT = "Fit"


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


class VolumeCanvas(WordTarget, QWidget):
    activated = Signal(str)

    def __init__(self, session, tools, service, parent=None):
        super().__init__(parent)
        self.session, self.tools, self._service = session, tools, service
        self.on_key = None
        self.camera = BoxCamera(self)
        self.solid = False
        self.depth = 2.0                # in heights of the picture
        self._pictures = None
        self._planes = []
        self._targets = []              # (item id, points on the screen) that can be taken
        self.setMinimumSize(120, 80)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName(tr("3D volume"))
        self.hand = Hand(self, self.camera, NavigationSettings(), self)
        self.hand.clicked.connect(self._on_click)
        self.hand.picked.connect(self._on_double_click)
        self.hand.grabber = Marker(self, tools)
        self.setAcceptDrops(True)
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

    def set_depth(self, percent):
        self.depth = percent / 100
        self.update()

    def keyPressEvent(self, event):
        if self.on_key is None or not self.on_key(event):
            super().keyPressEvent(event)

    # -- the mouse --------------------------------------------------------------------

    def volume_at(self, _place):
        return (self.session.source_id, self.block(), self._planes) if self._planes else None

    def stretch_under(self, word_id, place):
        found = place_under(self.block(), self._planes, place) if self._planes else None
        if found is None:
            return None
        shot = self.session.shot_at(found[0])
        return self.session.stretch_for(word_id, self.session.source_id, found[0],
                                        (shot.start, shot.end) if shot else None)

    def item_at(self, place):
        return target_at(self._targets, place)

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

    def scene(self):
        """What is shown now."""
        session, cursor = self.session, self.session.cursor
        start, end = session.window
        return Scene(
            session.project, session.source_id, (start, end),
            (min(max(cursor.frame, start), end - 1), cursor.x, cursor.y), self.solid, self.depth,
            session.cut_frames(), frozenset(session.highlight), session.selection,
            session.selection, self.tools.hidden, self.tools.shows,
            frozenset(session.selection) if self.tools.only else None,
            marks=session.marks, ghost=ghost_of(session.project, self.ghost))

    def block(self):
        return self.scene().block(self.camera, self.width(), self.height())

    def fit(self):
        """Come as near as everything that is drawn allows, from the side one looks from."""
        room, look = QRectF(self.rect()).adjusted(12, 22, -12, -12), self.camera.look()
        if self.session.source is None or room.width() < 20 or room.height() < 20:
            return
        look = replace(look, zoom=1.0, shift=(0.0, 0.0))
        for _ in range(4):              # names keep their size, so once isn't enough
            box = measured(self.scene(), self.scene().block(
                look, self.width(), self.height())).box
            zoom = clamp_zoom(look.zoom * min(room.width() / max(1, box.width()),
                                              room.height() / max(1, box.height())))
            grow = zoom / look.zoom
            half = self.width() / 2, self.height() / 2
            look = replace(look, zoom=zoom, shift=tuple(
                to - grow * (at - middle - old) - middle for to, at, middle, old in zip(
                    (room.center().x(), room.center().y()), (box.center().x(), box.center().y()),
                    half, look.shift)))
        self.camera.look_from(look)

    def paintEvent(self, _event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), style.BACKGROUND)
            if self.session.source is not None:
                painter.setRenderHint(QPainter.Antialiasing)
                self._paint(painter)
            self._draw_name(painter)

    def _paint(self, painter):
        volume = self._service.volume
        if volume is None:
            self._pictures = None
        elif self._pictures is None or self._pictures.volume is not volume:
            self._pictures = Pictures(volume, image_of)
        drawing = VolumeDrawing(self.scene(), self.block(), self.rect())
        drawing.draw(painter, self._pictures, not self.camera.held)
        self._planes, self._targets = drawing.planes, drawing.targets

    def _draw_name(self, painter):
        source = self.session.source
        title = tr("3D VOLUME")
        if source is not None:
            start, end = self.session.window
            title += tr("  {seconds:.1f} s deep", seconds=seconds(end - start, source.fps))
        painter.setFont(style.small(11, True))
        width = painter.fontMetrics().horizontalAdvance(title) + 12
        painter.fillRect(QRectF(0, 0, width, 18), style.PANEL)
        painter.setPen(style.TEXT if self.hasFocus() else style.DIM)
        painter.drawText(QRectF(6, 0, width, 18), Qt.AlignVCenter, title)


def target_at(targets, place):
    """The id of the item whose lines are nearest to a place on the screen, or None."""
    best, nearest = None, _REACH
    here = np.array([place.x(), place.y()])
    for item_id, points in targets:
        distance = _to_lines(here, points)
        if distance < nearest:
            best, nearest = item_id, distance
    return best


def ghost_of(project, ghost):
    """What is dragged over a volume, as its ``Scene`` wants it."""
    if ghost is None:
        return None
    word_id, (_, start, end) = ghost
    return project.categories[word_id].color, (start, end)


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

    figure_wanted = Signal()

    def __init__(self, session, tools, service, parent=None):
        super().__init__(parent)
        self.canvas = VolumeCanvas(session, tools, service)
        self.view = Choice(["View…", _FIT, *VIEWS])
        self.view.setAccessibleName(tr("Look from"))
        self.view.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.view.setMinimumContentsLength(4)
        self.view.setFixedWidth(46 + self.view.fontMetrics().horizontalAdvance(tr("View…")))
        self.view.view().setMinimumWidth(130)       # the list is wider than the closed box
        self.view.setToolTip(tr("Look at the volume from a fixed side.\n"
                                "Fit: as near as possible with everything in sight"))
        self.view.activated.connect(self._on_view)
        self.solid = QCheckBox(tr("Solid"))
        self.solid.setToolTip(tr("Show the film as a block that begins at the current frame.\n"
                                 "Off: three planes that cross at the crosshair"))
        self.solid.toggled.connect(self.canvas.set_solid)
        self.marks = MarksButton(session, tools)
        self.marking = MarkingButton(tools)
        self.depth = QSlider(Qt.Horizontal)
        self.depth.setRange(30, 800)
        self.depth.setValue(200)
        self.depth.setMinimumWidth(40)
        self.depth.setMaximumWidth(90)
        self.depth.setAccessibleName(tr("Depth"))
        self.depth.setToolTip(tr("How deep the volume is drawn. This changes no measurement"))
        self.depth.valueChanged.connect(self.canvas.set_depth)
        self.depth_name = QLabel(tr("Depth"))
        self._bar = bar = QHBoxLayout()
        bar.setContentsMargins(6, 2, 6, 2)
        bar.setSpacing(6)
        for widget in (self.view, self.solid, self.marks, self.marking, self.depth_name,
                       self.depth):
            bar.addWidget(widget)
        bar.addStretch(1)
        self.save = QToolButton()
        self.save.setText(tr("Save…"))
        self.save.setToolTip(tr("Save this view as a picture or a video"))
        self.save.clicked.connect(lambda: self.figure_wanted.emit())
        bar.addWidget(self.save)
        for button in (self.marks, self.marking, self.save):
            button.setStyleSheet("padding: 3px 6px")
        self.marks.setStyleSheet("padding: 3px 14px 3px 6px")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.canvas, 1)
        column.addLayout(bar)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def resizeEvent(self, event):
        """In a narrow panel the slider does without its name, which its tooltip has too, and
        then goes: better than buttons that can't be read."""
        super().resizeEvent(event)
        spare = self.width() - self.minimumSizeHint().width()
        self.depth.setVisible(spare >= self.depth.minimumWidth() + self._bar.spacing())
        self.depth_name.setVisible(spare >= self.depth.minimumWidth() + 2 * self._bar.spacing()
                                   + self.depth_name.sizeHint().width())

    def minimumSizeHint(self):
        """With all buttons, without the slider."""
        widgets = (self.view, self.solid, self.marks, self.marking, self.save)
        edges = self._bar.contentsMargins()
        return QSize(sum(max(widget.minimumWidth(), widget.minimumSizeHint().width())
                         for widget in widgets) + len(widgets) * self._bar.spacing()
                     + edges.left() + edges.right(), super().minimumSizeHint().height())

    def _on_view(self, index):
        name = self.view.itemText(index)
        if name == _FIT:
            self.canvas.fit()
        elif index:
            self.canvas.camera.view(name)
        self.view.setCurrentIndex(0)

    def state(self):
        camera = self.canvas.camera
        return {"solid": self.solid.isChecked(), "depth": self.depth.value(),
                "yaw": camera.yaw, "pitch": camera.pitch, "zoom": camera.zoom}

    def restore(self, state):
        self.solid.setChecked(bool(state.get("solid", False)))
        self.depth.setValue(int(state.get("depth", 200)))
        camera = self.canvas.camera
        for name in ("yaw", "pitch", "zoom"):
            setattr(camera, name, float(state.get(name, getattr(camera, name))))
        camera.changed.emit()
