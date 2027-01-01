"""Playing, stepping and marking in the Mask Selection view.

Joins the frame decoder, the timeline, the picture and the keyboard, so that
``MainWindow`` only has to say which video is open.
"""

import logging

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox,
    QLineEdit, QMenu, QPlainTextEdit, QTextEdit,
)

from models.frame_service import FORWARD, REVERSE, FrameService
from ui.preview.known_cuts import CutLoader
from ui.widgets.film_sound import FilmSound
from ui.widgets.focus_ring import came_by_key
from ui.widgets.transport_bar import SPEEDS
from utils.language import tr

logger = logging.getLogger(__name__)

# Widgets that use letters, digits, arrows or Space themselves
TYPING_WIDGETS = (QAbstractSpinBox, QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QMenu)

# Widgets that use only the arrows, Home and End
_ARROW_WIDGETS = (QAbstractSlider, QAbstractItemView)
_ARROW_KEYS = (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End)


def key_is_free(key, focused):
    """Whether the widget with the focus leaves *key* to the view."""
    if isinstance(focused, TYPING_WIDGETS):
        return False
    if isinstance(focused, QAbstractButton) and came_by_key(focused) and (
            key == Qt.Key_Space or key in _ARROW_KEYS and focused.group() is not None):
        return False                    # Space presses it, arrows go to the next of its group
    return key not in _ARROW_KEYS or not isinstance(focused, _ARROW_WIDGETS)


class _CutSearch(QThread):
    """Looks for the nearest cut without holding up the picture."""

    found = Signal(object, object)  # this search, frame index or None

    def __init__(self, path, start, direction, parent):
        super().__init__(parent)
        self._task = (path, start, direction)

    def run(self):
        from processing.scene_detector import find_next_cut
        path, start, direction = self._task
        cut = find_next_cut(path, start, direction, should_stop=self.isInterruptionRequested)
        if not self.isInterruptionRequested():
            self.found.emit(self, cut)


class Playback(QObject):
    """Controls one :class:`FrameViewer` and one :class:`FrameScrubber`."""

    frame_shown = Signal(int)

    def __init__(self, window, viewer, scrubber):
        super().__init__(window)
        self._viewer = viewer
        self._scrubber = scrubber
        self._bar = scrubber.transport
        self._path = None
        self._last = 0
        self._direction = 0
        self._cut_search = None
        self._cuts = None           # KnownCuts, if the film was analysed
        self._cut_loader = CutLoader(self)
        self._cut_loader.loaded.connect(self.set_cuts)
        self._closed = False

        self.service = FrameService(self)
        self.sound = FilmSound(self._bar, "mask", self)
        self.sound.silent.connect(scrubber.show_note)
        self.service.frame_ready.connect(self._show)
        self.service.stopped.connect(self._on_stopped)
        self.service.failed.connect(self._on_failed)

        scrubber.frame_requested.connect(self._look_at)
        scrubber.range_changed.connect(self._on_range_changed)
        viewer.interaction_started.connect(self.pause)
        self._bar.pressed.connect(self._on_button)
        self._bar.speed_changed.connect(lambda _: self._restart())
        self._bar.loop_changed.connect(lambda _: self._restart())
        self._actions = {
            "go_in": lambda: self._scrubber.go_to(self._scrubber.slider.low()),
            "go_out": lambda: self._scrubber.go_to(self._scrubber.slider.high()),
            "previous": lambda: self.step(-1),
            "next": lambda: self.step(1),
            "play": self.toggle,
            "reverse": lambda: self.pause() if self._direction < 0 else self.play(REVERSE),
            "mark_in": self._scrubber.mark_in,
            "mark_out": self._scrubber.mark_out,
            "previous_cut": lambda: self._find_cut(-1),
            "next_cut": lambda: self._find_cut(1),
        }
        self._shortcuts = [self._shortcut(window, *item) for item in (
            ("Space", self.toggle, False),
            ("Left", self._actions["previous"], True),
            ("Right", self._actions["next"], True),
            ("Shift+Left", lambda: self.step(-10), True),
            ("Shift+Right", lambda: self.step(10), True),
            ("I", self._scrubber.mark_in, False),
            ("O", self._scrubber.mark_out, False),
            ("Shift+I", self._actions["go_in"], False),
            ("Shift+O", self._actions["go_out"], False),
            ("J", lambda: self.shuttle(REVERSE), False),
            ("K", self.pause, False),
            ("L", lambda: self.shuttle(FORWARD), False),
            ("Home", lambda: self._scrubber.go_to(0), False),
            ("End", lambda: self._scrubber.go_to(self._last), False),
        )]
        QApplication.instance().focusChanged.connect(self.update_shortcuts)
        for signal in (scrubber.slider.playhead_moved, scrubber.slider.handle_dragged):
            signal.connect(lambda _: viewer.setFocus(Qt.MouseFocusReason))
        self._active = False
        self.update_shortcuts()

    @staticmethod
    def _shortcut(window, key, action, repeat):
        shortcut = QShortcut(QKeySequence(key), window)
        shortcut.setAutoRepeat(repeat)
        shortcut.activated.connect(action)
        return shortcut

    # --- which video, which view ---

    def open(self, path, frame_count, fps):
        """Call before the scrubber is configured for the new video."""
        self._stop_cut_search()
        self._set_direction(0)
        self._path = path
        self._last = max(0, frame_count - 1)
        self._cuts = None
        self.service.set_video(path)
        self.sound.set_film(path, fps)
        self._cut_loader.load(path)

    def set_active(self, active):
        """Whether the Mask Selection view is on screen."""
        self._active = active
        if not active:
            self.pause()
        self.update_shortcuts()

    def update_shortcuts(self, *_):
        """Leave the keys to boxes and menus while one of them has the focus."""
        focused = QApplication.focusWidget()
        usable = self._active and self._path is not None and self._scrubber.isEnabled()
        for shortcut in self._shortcuts:
            shortcut.setEnabled(usable and key_is_free(shortcut.key()[0].key(), focused))

    def close(self):
        """End both threads.  Returns whether they ended in time."""
        if not self._closed:
            self._closed = True
            QApplication.instance().focusChanged.disconnect(self.update_shortcuts)
        self._stop_cut_search()
        self._cut_loader.load(None)
        self._active = False
        self.sound.close()
        return self.service.close()

    # --- moving ---

    def is_playing(self):
        return self._direction != 0

    def toggle(self):
        if self._direction:
            self.pause()
        else:
            self.play(FORWARD)

    def play(self, direction):
        """Play the whole video, or In to Out while Loop is on."""
        if self._path is None or self._last == 0:
            return
        low, high = 0, self._last
        loop = self._bar.loop()
        if loop:
            low, high = self._scrubber.slider.low(), self._scrubber.slider.high()
        position = self._scrubber.playhead()
        first, end = (low, high) if direction == FORWARD else (high, low)
        if not low <= position <= high or position == end:
            position = first
        self._set_direction(direction)
        self.service.play(position, low, high, direction, self._bar.speed(), loop)
        self.sound.play(position, self._bar.speed(), direction == FORWARD)

    def shuttle(self, direction):
        """J and L: play this way, faster each time."""
        if self._direction == direction:
            faster = min(SPEEDS.index(self._bar.speed()) + 1, len(SPEEDS) - 1)
            self._bar.set_speed(SPEEDS[faster])  # restarts playback if it changed
        else:
            if self._bar.speed() > 1:
                self._bar.speed_box.setCurrentIndex(SPEEDS.index(1.0))
            self.play(direction)

    def pause(self):
        self.service.pause()
        self._set_direction(0)

    def step(self, frames):
        self.pause()
        self._scrubber.go_to(self._scrubber.playhead() + frames)

    def _restart(self):
        if self._direction:
            self.play(self._direction)

    def _on_range_changed(self, *_):
        if self._bar.loop():
            self._restart()

    def _look_at(self, index):
        self._set_direction(0)
        self.service.request(index)

    def _show(self, index, picture):
        self._viewer.set_frame(picture)
        if self._direction:  # while dragging, the playhead is ahead already
            self._scrubber.show_position(index)
            self.sound.follow(index)
        self.frame_shown.emit(index)

    def _on_failed(self, index):
        logger.warning("Frame %d can't be decoded", index)
        self._scrubber.show_note(tr("Frame {index} can't be read", index=index))

    def _on_stopped(self, reason):
        self._set_direction(0)
        if reason == "error":
            self._scrubber.show_note(tr("This part of the video can't be played"))

    def _set_direction(self, direction):
        self._direction = direction
        self._bar.set_playing(direction)
        if not direction:
            self.sound.pause()

    def _on_button(self, name):
        # Clicking a button doesn't take the focus from a number box on macOS.
        if not came_by_key(QApplication.focusWidget()):
            self._viewer.setFocus(Qt.MouseFocusReason)
        self._actions[name]()

    # --- cuts ---

    def set_cuts(self, cuts):
        """Show these :class:`~ui.preview.known_cuts.KnownCuts`; None if there are none."""
        if cuts is None and self._cuts is None:
            return      # nothing new; a search that began meanwhile goes on
        self._stop_cut_search()
        self._cuts = cuts
        self._scrubber.set_cut_markers(cuts.frames if cuts is not None else [])

    def correct_cuts(self, cuts):
        """Show cuts that a person corrected; what is still being read doesn't count."""
        self._cut_loader.load(None)
        self.set_cuts(cuts)

    def reload_cuts(self):
        """The open film was analysed: look again."""
        self._cut_loader.load(self._path)

    def _find_cut(self, direction):
        if self._path is None:
            return
        self._stop_cut_search()
        self.pause()
        start = self._scrubber.playhead()
        if direction < 0:
            start -= 1  # standing on a cut, look for the one before
        if self._cuts is not None:
            cut, start = self._cuts.nearest(start, direction)
            if start is None:
                self._go_to_cut(cut)
                return
        self._scrubber.show_note(tr("Looking for a cut…"))
        search = _CutSearch(self._path, start, direction, self)
        search.found.connect(self._on_cut_found)
        search.finished.connect(search.deleteLater)
        self._cut_search = search
        search.start()

    def _on_cut_found(self, search, cut):
        if search is not self._cut_search:
            return
        self._cut_search = None
        self._go_to_cut(cut)

    def _go_to_cut(self, cut):
        if cut is None:
            self._scrubber.show_note(tr("No cut found"))
            return
        self._scrubber.show_note("")
        markers = set(self._scrubber.slider.markers()) | {cut}
        self._scrubber.set_cut_markers(sorted(markers))
        self._scrubber.go_to(cut)

    def _stop_cut_search(self):
        search, self._cut_search = self._cut_search, None
        if search is not None:
            search.requestInterruption()
            search.wait(2000)
