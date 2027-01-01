from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ui.widgets.frame_spin_box import FrameSpinBox
from ui.widgets.range_slider import RangeSlider
from ui.widgets.short_label import ShortLabel
from ui.widgets.transport_bar import TransportBar
from utils.language import counted, tr

NOTE_MS = 5000  # how long an explanation stays on screen


def timecode(frame, fps):
    """``HH:MM:SS:FF``, in the form that the number boxes accept."""
    if fps <= 0:
        return ""
    second = int(frame / fps + 1e-9)
    rest = max(0, frame - round(second * fps))
    if rest >= max(1, round(fps)):
        second, rest = second + 1, 0
    return f"{second // 3600:02d}:{second // 60 % 60:02d}:{second % 60:02d}:{rest:02d}"


class FrameScrubber(QWidget):
    """Timeline with playhead, In and Out marks, playback buttons and boxes.

    The playhead is always the frame on screen.  Looking around never changes
    the marks; moving a mark also shows its frame, and takes the playhead along.
    """

    frame_requested = Signal(int)
    range_changed = Signal(int, int)
    sampling_changed = Signal(int)
    shot_selected = Signal(int, int)  # (start, end) from double-click on a shot

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frame_count = 0
        self._fps = 30.0
        self._syncing = False  # guard against recursive updates
        self._committed = (0, 0)  # last (start, end) announced
        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.setInterval(NOTE_MS)
        self._note_timer.timeout.connect(lambda: self.show_note(""))

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 6)
        layout.setSpacing(4)

        # --- Range slider row ---
        self.slider = RangeSlider()
        self.slider.range_changed.connect(self._on_slider_range_changed)
        self.slider.handle_dragged.connect(self.go_to)
        self.slider.playhead_moved.connect(self.go_to)
        self.slider.shot_selected.connect(self._on_shot_selected)
        layout.addWidget(self.slider)

        # --- Playback row ---
        self.transport = TransportBar()
        layout.addWidget(self.transport)

        # --- Info row ---
        info_row = QHBoxLayout()
        info_row.setSpacing(8)

        # How much of the film that is.  A note takes its place for some seconds
        self.range_label = ShortLabel()
        self.range_label.setObjectName("infoLabel")
        info_row.addWidget(self.range_label, 1)

        # Explains a corrected entry.  Takes only the free space, so a long
        # text never widens the window.
        self.note_label = QLabel("")
        self.note_label.setStyleSheet("color: #d4a017;")
        self.note_label.setVisible(False)
        self.note_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        info_row.addWidget(self.note_label, 1)

        # Initial frame
        start_label = QLabel(tr("Start:"))
        start_label.setToolTip(tr("First frame to include in generation"))
        info_row.addWidget(start_label)
        self.initial_spin = FrameSpinBox()
        self.initial_spin.setFixedWidth(100)
        self.initial_spin.setAccessibleName(tr("First frame"))
        self.initial_spin.setToolTip(
            tr("First frame to include in generation.\n"
               "Type a frame number, or a time as HH:MM:SS or HH:MM:SS:FF.")
        )
        # valueChanged covers the arrow buttons, which don't "finish" an edit
        self.initial_spin.valueChanged.connect(
            lambda _: self._on_spin_finished("initial")
        )
        self.initial_spin.editingFinished.connect(
            lambda: self._on_spin_finished("initial")
        )
        info_row.addWidget(self.initial_spin)

        # Last frame
        end_label = QLabel(tr("End:"))
        end_label.setToolTip(tr("Last frame to include in generation"))
        info_row.addWidget(end_label)
        self.last_spin = FrameSpinBox()
        self.last_spin.setFixedWidth(100)
        self.last_spin.setAccessibleName(tr("Last frame"))
        self.last_spin.setToolTip(
            tr("Last frame to include in generation.\n"
               "Type a frame number, or a time as HH:MM:SS or HH:MM:SS:FF.")
        )
        # valueChanged covers the arrow buttons, which don't "finish" an edit
        self.last_spin.valueChanged.connect(
            lambda _: self._on_spin_finished("last")
        )
        self.last_spin.editingFinished.connect(
            lambda: self._on_spin_finished("last")
        )
        info_row.addWidget(self.last_spin)

        # Sampling rate
        skip_label = QLabel(tr("Skip:"))
        skip_label.setToolTip(
            tr("Process every Nth frame. 1 = all frames, 2 = every other frame, 10 = every 10th "
               "frame.\n"
               "Higher values reduce processing time and memory usage.")
        )
        info_row.addWidget(skip_label)
        self.sampling_spin = QSpinBox()
        self.sampling_spin.setRange(1, 1000)
        self.sampling_spin.setValue(1)
        self.sampling_spin.setFixedWidth(80)
        self.sampling_spin.setAccessibleName(tr("Skip:").rstrip(":"))
        self.sampling_spin.setToolTip(
            tr("Process every Nth frame. 1 = all frames, 2 = every other frame, 10 = every 10th "
               "frame.\n"
               "Higher values reduce processing time and memory usage.")
        )
        self.sampling_spin.valueChanged.connect(
            lambda v: self.sampling_changed.emit(v)
        )
        self.sampling_spin.valueChanged.connect(lambda _: self._tell_range())
        info_row.addWidget(self.sampling_spin)

        layout.addLayout(info_row)

    def configure(self, frame_count: int, fps: float):
        """Set up scrubber for a new video."""
        self._frame_count = frame_count
        self._fps = fps if fps > 0 else 30.0

        max_frame = max(0, frame_count - 1)

        self.show_note("")
        self.slider.set_range(0, max_frame)
        self.slider.set_markers([])  # clear previous cut markers
        self._syncing = True
        for spin in (self.initial_spin, self.last_spin):
            spin.set_limits(max_frame, self._fps)
        self._syncing = False
        self._committed = None  # a new video always announces its range
        self._set_range(0, max_frame)

        self.go_to(0)

    def _set_range(self, start, end):
        """Put one range in the slider and both boxes, then announce it once."""
        self._syncing = True
        self.slider.set_values(start, end)
        start, end = self.slider.low(), self.slider.high()
        self.initial_spin.setValue(start)
        self.last_spin.setValue(end)
        self._syncing = False
        self._tell_range()
        if (start, end) != self._committed:
            self._committed = (start, end)
            self.range_changed.emit(start, end)
            return True
        return False

    def _tell_range(self):
        """In words: how many frames are used, and how long that is."""
        if not self._frame_count:
            self.range_label.setText("")
            return
        length = self.slider.high() - self.slider.low() + 1
        skip = self.sampling_spin.value()
        used = len(range(0, length, skip))
        words = [counted(used, "{n} frame is used", "{n} frames are used")]
        if skip > 1:
            words.append(tr("one of every {skip}", skip=skip))
        words.append(tr("{seconds:.1f} s of {whole:.1f} s", seconds=length / self._fps,
                        whole=self._frame_count / self._fps))
        self.range_label.setText("  ·  ".join(words))

    def show_range(self, start, end, skip=1):
        """Show marks that come from a file or from undo; the picture stays."""
        self._set_range(start, end)
        self.sampling_spin.setValue(skip)

    def commit_pending_edits(self):
        """Accept text that was typed but not confirmed with Enter.

        On macOS clicking a button doesn't take the focus from a text box, so
        Generate would otherwise run with the previous numbers.
        """
        for spin in (self.initial_spin, self.last_spin):
            spin.interpretText()
        self._on_spin_finished("initial")
        self._on_spin_finished("last")

    def show_note(self, text):
        """Explain something in the bottom row for a few seconds."""
        self.note_label.setText(text)
        self.note_label.setToolTip(text)
        self.note_label.setVisible(bool(text))
        self.range_label.setVisible(not text)
        if text:
            self._note_timer.start()

    # --- slider → spinboxes ---

    def _on_slider_range_changed(self, low, high):
        """Called when either slider handle moves."""
        if self._syncing:
            return
        self._set_range(low, high)

    # --- spinboxes → slider ---

    def _on_spin_finished(self, source="initial"):
        """Called when a spinbox value is confirmed (Enter or focus lost)."""
        if self._syncing:
            return
        spin = self.initial_spin if source == "initial" else self.last_spin
        start, end = self.initial_spin.value(), self.last_spin.value()
        last_frame = spin.maximum()

        note = ""
        if spin.take_overflow():
            note = tr("Last frame is {last_frame}", last_frame=last_frame)
        # Start must stay before End: move the mark that wasn't edited, or the
        # edited one if the other has no room.
        if start >= end and last_frame > 0:
            if source == "initial":
                start = min(start, last_frame - 1)
                end = start + 1
            else:
                end = max(end, 1)
                start = end - 1
            note = note or tr("Start must be before End")
        if note:
            self.show_note(note)

        if self._set_range(start, end):
            # Show the frame that the user just edited
            self.go_to(start if source == "initial" else end)

    # --- playhead ---

    def playhead(self):
        return self.slider.playhead()

    def go_to(self, frame):
        """Move the playhead and ask for its frame."""
        self.show_position(frame)
        self.frame_requested.emit(self.playhead())

    def show_position(self, frame):
        """Move the playhead to the frame that is already on screen."""
        self.slider.set_playhead(frame)
        frame = self.playhead()
        said = {"frame": frame, "max": max(0, self._frame_count - 1),
                "timecode": timecode(frame, self._fps)}
        self.transport.readout.setText(tr("Frame {frame} / {max}    {timecode}", **said),
                                       "{frame} / {max}    {timecode}".format(**said))

    def mark_in(self):
        """Put In at the playhead.  Out moves to the end if it's in the way."""
        frame, last = self.playhead(), self.slider.high()
        if frame >= last:
            last = max(0, self._frame_count - 1)
            self.show_note(tr("Out moved to the last frame"))
        self._set_range(frame, last)

    def mark_out(self):
        """Put Out at the playhead.  In moves to the start if it's in the way."""
        first, frame = self.slider.low(), self.playhead()
        if frame <= first:
            first = 0
            self.show_note(tr("In moved to the first frame"))
        self._set_range(first, frame)

    def set_cut_markers(self, markers):
        """Display cut detection markers on the range slider."""
        self.slider.set_markers(markers)

    def clear_cut_markers(self):
        """Remove all cut markers from the range slider."""
        self.slider.set_markers([])

    def _on_shot_selected(self, start, end):
        """When user double-clicks a shot segment, set range to that shot."""
        self._set_range(start, end)
        self.shot_selected.emit(start, end)
        # Show the first frame of the selected shot
        self.go_to(start)
