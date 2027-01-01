"""A timeline under the 3D view for choosing whole frames of an orthogonal volume.

:class:`FrameTrack` is the line with the markers, :class:`FrameStrip` adds the
boxes and buttons.  Neither knows about pictures or 3D; they only keep a list.
"""

import math

from PySide6.QtCore import QEvent, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QSpinBox,
    QVBoxLayout, QWidget,
)

from models.time_map import TimeMap
from ui.preview.frame_planes import MAX_SHOWN
from ui.preview.frame_scrubber import timecode
from ui.widgets.allow import allow
from ui.widgets.frame_spin_box import FrameSpinBox
from ui.widgets.wrap_row import WrapRow, named
from utils.language import counted, tr

MAX_DISTRIBUTED = 60


class FrameTrack(QWidget):
    """Markers on a line.  At most one is selected, and one may be moving."""

    #: The list, the moving frame or the selection changed.
    changed = Signal()
    #: Something was refused; the text says why.
    refused = Signal(str)

    MARGIN = 10
    GRAB = 7
    _KEYS = (Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_Left, Qt.Key_Right, Qt.Key_Escape)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._map = TimeMap()
        self._frames = []       # chosen, without the one being dragged
        self._selected = None
        self._moving = None     # being dragged, or the Follow frame
        self._dragging = False
        self._follow = False
        self._allowed = None    # only these can be shown; None for all
        self.setFixedHeight(28)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(tr("Frames shown in the volume"))
        self.setToolTip(
            tr("Click to add a frame, drag a marker to move it,\n"
               "Delete to remove it, arrow keys to move it one frame."))

    # --- state ---

    def set_time_map(self, time_map):
        self._map = time_map
        self._frames, self._selected, self._moving = [], None, None
        self._dragging = self._follow = False
        self._allowed = None
        self.update()

    def time_map(self):
        return self._map

    def set_allowed(self, frames):
        """Limit the choice to these frames; ``None`` lifts the limit."""
        self._allowed = None if frames is None else sorted(frames)

    def frames(self):
        """The chosen frames, without the one that is being moved."""
        return list(self._frames)

    def moving(self):
        """The frame that is dragged or follows the mouse, or None."""
        return self._moving

    def is_dragging(self):
        return self._dragging

    def selected(self):
        return self._moving if self._moving is not None else self._selected

    def set_frames(self, frames):
        """Replace the list.  Reports the change."""
        frames = sorted({self._snap(f) for f in frames} - {None})
        too_many = len(frames) > MAX_SHOWN
        self._frames = frames[:MAX_SHOWN]
        if self._selected not in self._frames:
            self._selected = None
        self.update()
        self.changed.emit()
        if too_many:
            self.refused.emit(tr("At most {max_shown} frames can be shown", max_shown=MAX_SHOWN))

    def set_follow(self, on):
        """One extra frame moves with the mouse and isn't kept."""
        self._follow = on
        start = self._selected if self._selected is not None else self._map.spread(1)[0]
        self._moving = self._snap(start) if on else None
        self.changed.emit()
        self.update()

    def move_selected(self, frame):
        """Put the selected frame somewhere else."""
        frame = self._snap(frame)
        if frame is None:
            return
        if self._moving is not None:
            self._moving = frame
        elif self._selected is not None:
            self._frames = sorted(set(self._frames) - {self._selected} | {frame})
            self._selected = frame
        else:
            return
        self.changed.emit()
        self.update()

    def remove_selected(self):
        if self._selected is None or self._moving is not None:
            return
        self._frames.remove(self._selected)
        self._selected = None
        self.changed.emit()
        self.update()

    def _snap(self, frame):
        frame = self._map.clamp(frame)
        if self._allowed is None:
            return frame
        return min(self._allowed, key=lambda f: abs(f - frame), default=None)

    # --- place on screen ---

    def _x_of(self, frame):
        span = self._map.last - self._map.start
        part = (frame - self._map.start) / span if span else 0.5
        return self.MARGIN + part * (self.width() - 2 * self.MARGIN)

    def _frame_at(self, x):
        usable = max(1, self.width() - 2 * self.MARGIN)
        part = min(max((x - self.MARGIN) / usable, 0.0), 1.0)
        return self._snap(round(
            self._map.start + part * (self._map.last - self._map.start)))

    def _marker_at(self, x):
        near = [f for f in self._frames if abs(self._x_of(f) - x) <= self.GRAB]
        return min(near, key=lambda f: abs(self._x_of(f) - x), default=None)

    # --- mouse and keys ---

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        x = event.position().x()
        if self._follow:
            self._dragging = True
            self._move_to(x)
            return
        marker = self._marker_at(x)
        if marker is None:
            marker = self._frame_at(x)
            if marker is None:
                return
            if marker not in self._frames and len(self._frames) >= MAX_SHOWN:
                self.refused.emit(tr("At most {max_shown} frames can be shown",
                                     max_shown=MAX_SHOWN))
                return
        self._selected = marker
        self._frames = [f for f in self._frames if f != marker]
        self._moving = marker
        self._offset = x - self._x_of(marker)
        self._dragging = True
        self.changed.emit()
        self.update()

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._move_to(event.position().x() - (0 if self._follow else self._offset))

    def _move_to(self, x):
        frame = self._frame_at(x)
        if frame is not None and frame != self._moving:
            self._moving = frame
            self.changed.emit()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self._dragging:
            return
        self._dragging = False
        if not self._follow:
            self._selected, self._moving = self._moving, None
            self._frames = sorted(set(self._frames) | {self._selected})
        self.changed.emit()
        self.update()

    def mouseDoubleClickEvent(self, event):
        """Keep the frame that follows the mouse."""
        if not self._follow or self._moving is None:
            return self.mousePressEvent(event)
        if self._moving not in self._frames and len(self._frames) >= MAX_SHOWN:
            self.refused.emit(tr("At most {max_shown} frames can be shown", max_shown=MAX_SHOWN))
            return
        self._frames = sorted(set(self._frames) | {self._moving})
        self._selected = self._moving
        self.changed.emit()
        self.update()

    def event(self, event):
        # The window's own shortcuts must not take these while a marker is held
        if event.type() == QEvent.ShortcutOverride and event.key() in self._KEYS:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        key, here = event.key(), self.selected()
        step = 10 if event.modifiers() & Qt.ShiftModifier else 1
        if self._dragging:
            return
        if key in (Qt.Key_Delete, Qt.Key_Backspace):
            self.remove_selected()
        elif key == Qt.Key_Escape:
            self._selected = None
            self.changed.emit()
            self.update()
        elif key in (Qt.Key_Left, Qt.Key_Right) and here is not None:
            direction = 1 if key == Qt.Key_Right else -1
            if self._allowed is None:
                self.move_selected(here + direction * step)
            else:
                place = self._allowed.index(here) + direction
                self.move_selected(self._allowed[min(max(place, 0), len(self._allowed) - 1)])
        else:
            super().keyPressEvent(event)

    # --- painting ---

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        middle = 18
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#3a3a3a"))
        painter.drawRoundedRect(
            self.MARGIN, middle - 3, max(0, self.width() - 2 * self.MARGIN), 6, 2, 2)
        if self._allowed is not None:
            painter.setPen(QPen(QColor("#888888"), 1))
            for frame in self._allowed:
                x = self._x_of(frame)
                painter.drawLine(QPointF(x, middle + 4), QPointF(x, middle + 8))
        for frame in self._frames:
            self._paint_marker(painter, frame, frame == self._selected, False)
        if self._moving is not None:
            self._paint_marker(painter, self._moving, True, self._follow)
        painter.end()

    def _paint_marker(self, painter, frame, active, hollow):
        x = self._x_of(frame)
        color = QColor("#ffffff" if active else "#d05050")
        painter.setPen(QPen(color, 1.5))
        painter.drawLine(QPointF(x, 12), QPointF(x, 22))
        painter.setBrush(Qt.NoBrush if hollow else color)
        painter.drawPolygon(QPolygonF([
            QPointF(x - 5, 3), QPointF(x + 5, 3), QPointF(x + 5, 8),
            QPointF(x, 13), QPointF(x - 5, 8)]))


class FrameStrip(QWidget):
    """The track with its boxes.  :attr:`track` holds the list."""

    changed = Signal()
    locate_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fps = 25.0
        self._updating = False
        self._reason = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 6)
        layout.setSpacing(4)

        self.track = FrameTrack()
        layout.addWidget(self.track)

        row = WrapRow()
        layout.addLayout(row)
        self.frame_box = FrameSpinBox()
        self.frame_box.setFixedWidth(84)
        self.frame_box.setToolTip(tr("The selected frame; a time such as 0:01:30 works too"))
        self.frame_box.setAccessibleName(tr("Selected frame"))
        row.addWidget(named(tr("Frame:"), self.frame_box))
        self.remove_button = QPushButton(tr("Remove"))
        self.remove_button.setObjectName("rowButton")
        self.remove_button.setToolTip(tr("Remove the selected frame (Delete)"))
        row.addWidget(self.remove_button)

        self.count_slider = QSlider(Qt.Horizontal)
        self.count_slider.setRange(0, MAX_DISTRIBUTED)
        self.count_slider.setToolTip(tr("Replace the frames by this many, evenly spread"))
        self.count_slider.setAccessibleName(tr("Number of evenly spread frames"))
        spread = named(tr("Distribute:"), self.count_slider)
        row.addWidget(spread, 1)

        self.every_box = QSpinBox()
        self.every_box.setRange(1, 1)
        self.every_box.setFixedWidth(76)
        self.every_box.setAccessibleName(tr("Frames between two shown frames"))
        row.addWidget(named(tr("Every"), self.every_box))
        self.every_button = QPushButton(tr("Place"))
        self.every_button.setObjectName("rowButton")
        self.every_button.setToolTip(tr("Replace the frames by every N-th frame of the film"))
        row.addWidget(self.every_button)

        self.cuts_button = QPushButton(tr("At Cuts"))
        self.cuts_button.setObjectName("rowButton")
        self.cuts_button.setAccessibleName(tr("Place a frame at every cut"))
        row.addWidget(self.cuts_button)

        self.follow_check = QCheckBox(tr("Follow"))
        self.follow_check.setToolTip(
            tr("Drag along the line to look through the film with one frame.\n"
               "Double-click to keep the frame where it is."))
        row.addWidget(self.follow_check)

        notes = QHBoxLayout()
        self.readout = QLabel()
        self.readout.setObjectName("infoLabel")
        notes.addWidget(self.readout)
        self.note = QLabel()
        self.note.setObjectName("infoLabel")
        self.note.setWordWrap(True)
        notes.addWidget(self.note, 1)
        self.locate_button = QPushButton(tr("Locate Video…"))
        self.locate_button.setObjectName("rowButton")
        self.locate_button.setVisible(False)
        notes.addWidget(self.locate_button)
        layout.addLayout(notes)

        self.track.changed.connect(self._on_track_changed)
        self.track.refused.connect(self.show_note)
        self.frame_box.valueChanged.connect(self._on_frame_typed)
        self.remove_button.clicked.connect(self.track.remove_selected)
        self.count_slider.valueChanged.connect(self._on_distribute)
        self.every_button.clicked.connect(self._on_every)
        self.cuts_button.clicked.connect(self._on_cuts)
        self.follow_check.toggled.connect(self.track.set_follow)
        self.locate_button.clicked.connect(self.locate_clicked)

    def start(self, time_map, fps):
        """Begin an empty list for another volume."""
        self._fps = fps or 25.0
        self._updating = True
        self.track.set_time_map(time_map)
        self.frame_box.set_limits(time_map.last, self._fps)
        self.frame_box.setMinimum(time_map.start)
        span = time_map.last - time_map.start + 1
        self.every_box.setRange(math.ceil(span / MAX_SHOWN), span)
        self.every_box.setValue(max(1, span // 10))
        self.count_slider.setValue(0)
        self.follow_check.setChecked(False)
        self._updating = False
        self.set_available(None)
        self.set_cuts(None)

    def set_available(self, frames, reason=""):
        """Offer only these frames, say why, and offer to find the video."""
        self.track.set_allowed(frames)
        self._reason = reason
        self.note.setText(reason)
        self.locate_button.setVisible(frames is not None)

    def set_cuts(self, cuts):
        """The :class:`~ui.preview.known_cuts.KnownCuts` of the film, or None."""
        span = self.track.time_map()
        self._cuts = [] if cuts is None else [
            frame for frame in cuts.frames if span.start <= frame <= span.last]
        self.cuts_button.setEnabled(bool(self._cuts))
        self.cuts_button.setToolTip(
            tr("Replace the frames by the first frame of every shot") if self._cuts else
            tr("There is no cut in this part of the film") if cuts is not None else
            tr("The cuts of this film aren't known yet: find its shots in the Lab"))

    def show_note(self, text):
        self.note.setText(text)

    def _on_track_changed(self):
        track = self.track
        here = track.selected()
        self._updating = True
        if here is not None:
            self.frame_box.setValue(here)
        allow(self.frame_box, here is not None, tr("Click a frame on the strip first"))
        allow(self.remove_button, here is not None and track.moving() is None,
              tr("Click a frame on the strip first"))
        if not self.count_slider.isSliderDown():
            self.count_slider.setValue(min(len(track.frames()), MAX_DISTRIBUTED))
        self._updating = False
        count = len(track.frames()) + (track.moving() is not None)
        text = counted(count, "1 frame", "{n} frames")
        if here is not None:
            text += f"  ·  {here}  {timecode(here, self._fps)}"
        self.readout.setText(text)
        self.note.setText(self._reason)
        self.changed.emit()

    def _on_frame_typed(self, frame):
        if not self._updating:
            self.track.move_selected(frame)

    def _on_distribute(self, count):
        if not self._updating:
            self.track.set_frames(self.track.time_map().spread(count))

    def _on_every(self):
        self.track.set_frames(self.track.time_map().every(self.every_box.value()))

    def _on_cuts(self):
        frames = sorted({self.track.time_map().start, *self._cuts})
        count = len(frames)
        if count > MAX_SHOWN:       # spread over the film, not just its beginning
            frames = [frames[i * (count - 1) // (MAX_SHOWN - 1)] for i in range(MAX_SHOWN)]
        self.track.set_frames(frames)
        if count > MAX_SHOWN:
            self.show_note(tr("{max_shown} of {count} shots: more frames can't be shown",
                              max_shown=MAX_SHOWN, count=count))
