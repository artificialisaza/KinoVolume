"""Records what the user does in the 3D view, as it happens.

The clock decides how many pictures the video gets.  When drawing is too slow for
one, the last picture is repeated, so the video always lasts as long as the
recording did.
"""

import time

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from ui.preview.scene_director import read_window
from ui.preview.video_recorder import RecorderError, VideoRecorder, even
from ui.widgets.view_panels import ViewPanel
from utils.captures import captures_name
from utils.language import tr
from utils.reveal import BUTTON_TEXT, reveal

FPS = 30
_LARGEST = 4096     # an H.264 video can't be wider on many computers
_POLL_MS = 50       # while the end is being written


class LiveRecorder(QObject):
    """One recording after another of a 3D view."""

    changed = Signal()     # started, stopped or saved
    ticked = Signal()      # another moment

    def __init__(self, view, clock=time.perf_counter):
        super().__init__(view)
        self._view, self._clock = view, clock
        self._recorder = None
        self.running = False
        self.path = None       # of the last video that was saved
        self.error = ""
        self.repeated = 0      # pictures that were too late
        self._count = 0        # pictures in the video so far
        self._picture = None
        self._drawn = True     # something new is on screen
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self.tick)
        self._waiting = QTimer(self)
        self._waiting.setInterval(_POLL_MS)
        self._waiting.timeout.connect(self._check_saved)
        self._escape = QShortcut(QKeySequence(Qt.Key_Escape), view)
        self._escape.setEnabled(False)
        self._escape.activated.connect(self.stop)
        view.installEventFilter(self)

    def is_saving(self):
        return self._recorder is not None and not self.running

    def seconds(self):
        """The length of the running recording."""
        return self._clock() - self._began if self.running else self._count / FPS

    def start(self, path):
        if self._recorder is not None:
            return
        window = self._view.plotter.render_window
        size = window.GetSize()
        scale = min(1.0, _LARGEST / max(size))
        self._size = even(side * scale for side in size)
        self.path, self.error = None, ""
        self.repeated = self._count = 0
        try:
            self._recorder = VideoRecorder(path, self._size, FPS)
        except RecorderError as error:
            self.error = str(error)
            self.changed.emit()
            return
        self._handle = self._view.scan.show_handle(False)  # a tool, not part of the picture
        self._view.plotter.render()
        self._observer = self._view.plotter.renderer.AddObserver(
            "EndEvent", lambda *_: setattr(self, "_drawn", True))
        self._drawn = True
        self.running = True
        self._escape.setEnabled(True)
        self._began = self._clock()
        self._timer.start(max(1, 1000 // FPS // 3))  # often, so that no moment is missed
        self.tick()
        self.changed.emit()

    def tick(self):
        """Take a picture if it's time for one."""
        if not self.running:
            return
        due = int(self.seconds() * FPS + 1e-6) + 1 - self._count
        if due > 0 and not self._recorder.is_full():
            try:
                self._add(due)
            except RecorderError:
                self.stop()
                return
            self.repeated += due - 1
        self.ticked.emit()

    def _add(self, times):
        if self._drawn:
            self._drawn = False
            picture = read_window(self._view.plotter.render_window)
            if picture.shape[1::-1] != self._size:
                picture = fit_into(picture, self._size)
            self._picture = picture
        self._recorder.add(self._picture, times)
        self._count += times

    def stop(self):
        """End the recording and save it."""
        if not self.running:
            return
        missing = round(self.seconds() * FPS) - self._count
        self.running = False
        self._timer.stop()
        self._escape.setEnabled(False)
        self._view.plotter.renderer.RemoveObserver(self._observer)
        self._view.scan.show_handle(self._handle)
        self._view.plotter.render()
        try:
            if missing > 0 and self._picture is not None:
                self._recorder.add(self._picture, missing)
                self._count += missing
                self.repeated += max(0, missing - 1)
        except RecorderError:
            pass  # told below
        self._recorder.end()
        self._waiting.start()
        self.changed.emit()

    def _check_saved(self):
        if self._recorder.is_over():
            self.finish()

    def finish(self):
        """Stop, and wait until the file is there."""
        self.stop()
        if self._recorder is None:
            return
        self._waiting.stop()
        recorder, self._recorder = self._recorder, None
        self._picture = None
        try:
            self.path = recorder.finish()
        except RecorderError as error:
            self.error = str(error)
        self.changed.emit()

    def eventFilter(self, _watched, event):
        if event.type() == QEvent.Hide:
            self.stop()  # nothing more to see
        return False


def fit_into(picture, size):
    """The whole *picture* in the middle of another size, with bars beside it."""
    width, height = size
    scale = min(width / picture.shape[1], height / picture.shape[0])
    small = (max(1, round(picture.shape[1] * scale)), max(1, round(picture.shape[0] * scale)))
    method = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    result = np.zeros((height, width, picture.shape[2]), np.uint8)
    x, y = (width - small[0]) // 2, (height - small[1]) // 2
    result[y:y + small[1], x:x + small[0]] = cv2.resize(picture, small, interpolation=method)
    return result


class RecordPanel(ViewPanel):
    """Time, stop button, and afterwards where the video is."""

    def __init__(self, recorder):
        super().__init__(tr("Record"), "record")
        self._recorder = recorder
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.grid.wide(self.text)
        buttons = QHBoxLayout()
        self.stop_button = QPushButton(tr("Stop (Esc)"))
        self.stop_button.setObjectName("rowButton")
        self.stop_button.setFocusPolicy(Qt.TabFocus)
        self.stop_button.clicked.connect(recorder.stop)
        buttons.addWidget(self.stop_button)
        self.reveal_button = QPushButton(BUTTON_TEXT)
        self.reveal_button.setObjectName("rowButton")
        self.reveal_button.setFocusPolicy(Qt.TabFocus)
        self.reveal_button.clicked.connect(lambda: reveal(recorder.path))
        buttons.addWidget(self.reveal_button)
        buttons.addStretch()
        self.grid.wide(buttons)
        recorder.changed.connect(self.refresh)
        recorder.ticked.connect(self._show_time)
        self.refresh()

    def refresh(self):
        recorder = self._recorder
        self.stop_button.setVisible(recorder.running)
        self.reveal_button.setVisible(recorder.path is not None)
        if recorder.running:
            self._show_time()
        elif recorder.is_saving():
            self.text.setText(tr("Saving…"))
        elif recorder.error:
            self.text.setText(recorder.error)
        elif recorder.path is not None:
            text = tr("Saved {seconds:.1f} s in {place}.", seconds=recorder.seconds(),
                      place=captures_name())
            if recorder.repeated:
                if recorder.repeated == 1:
                    text += tr(" Drawing was too slow for 1 picture, which repeats the one before. "
                               "“Render Video…” never misses any.")
                else:
                    text += tr(" Drawing was too slow for {repeated} pictures, which repeat the "
                               "one before. “Render Video…” never misses any.",
                               repeated=recorder.repeated)
            self.text.setText(text)

    def _show_time(self):
        seconds = self._recorder.seconds()
        text = (f"<span style='color:#ff5050'>●</span> "
                f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}")
        if text != self.text.text():
            self.text.setText(text)
