from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ui.widgets.frame_spin_box import FrameSpinBox
from ui.widgets.range_slider import RangeSlider

NOTE_MS = 5000  # how long an explanation stays on screen


class FrameScrubber(QWidget):
    """Navigation slider with frame range and sampling controls.

    The range slider has two handles that set the initial and last frame
    for generation.  Dragging either handle also displays that frame in
    the preview.
    """

    frame_requested = Signal(int)
    range_changed = Signal(int, int)
    sampling_changed = Signal(int)
    prev_cut_requested = Signal()
    next_cut_requested = Signal()
    shot_selected = Signal(int, int)  # (start, end) from double-click on a shot

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frame_count = 0
        self._fps = 30.0
        self._syncing = False  # guard against recursive updates
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(200)
        self._debounce_timer.timeout.connect(self._emit_frame_requested)
        self._pending_frame = 0
        self._committed = (0, 0)  # last (start, end) announced
        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.setInterval(NOTE_MS)
        self._note_timer.timeout.connect(lambda: self._show_note(""))

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 6)
        layout.setSpacing(4)

        # --- Range slider row ---
        self.slider = RangeSlider()
        self.slider.range_changed.connect(self._on_slider_range_changed)
        self.slider.handle_dragged.connect(self._on_handle_dragged)
        self.slider.shot_selected.connect(self._on_shot_selected)
        layout.addWidget(self.slider)

        # --- Info row ---
        info_row = QHBoxLayout()
        info_row.setSpacing(8)

        self.frame_label = QLabel("Frame 0 / 0")
        self.frame_label.setMinimumWidth(140)
        info_row.addWidget(self.frame_label)

        self.timecode_label = QLabel("00:00.00")
        info_row.addWidget(self.timecode_label)

        # Explains a corrected entry.  Takes only the free space, so a long
        # text never widens the window.
        self.note_label = QLabel("")
        self.note_label.setStyleSheet("color: #d4a017;")
        self.note_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.note_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        info_row.addWidget(self.note_label, 1)

        # Initial frame
        start_label = QLabel("Start:")
        start_label.setToolTip("First frame to include in generation")
        info_row.addWidget(start_label)
        self.initial_spin = FrameSpinBox()
        self.initial_spin.setFixedWidth(100)
        self.initial_spin.setToolTip(
            "First frame to include in generation.\n"
            "Type a frame number, or a time as HH:MM:SS or HH:MM:SS:FF."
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
        end_label = QLabel("End:")
        end_label.setToolTip("Last frame to include in generation")
        info_row.addWidget(end_label)
        self.last_spin = FrameSpinBox()
        self.last_spin.setFixedWidth(100)
        self.last_spin.setToolTip(
            "Last frame to include in generation.\n"
            "Type a frame number, or a time as HH:MM:SS or HH:MM:SS:FF."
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
        skip_label = QLabel("Skip:")
        skip_label.setToolTip(
            "Process every Nth frame. 1 = all frames, "
            "2 = every other frame, 10 = every 10th frame.\n"
            "Higher values reduce processing time and memory usage."
        )
        info_row.addWidget(skip_label)
        self.sampling_spin = QSpinBox()
        self.sampling_spin.setRange(1, 1000)
        self.sampling_spin.setValue(1)
        self.sampling_spin.setFixedWidth(80)
        self.sampling_spin.setToolTip(
            "Process every Nth frame. 1 = all frames, "
            "2 = every other frame, 10 = every 10th frame.\n"
            "Higher values reduce processing time and memory usage."
        )
        self.sampling_spin.valueChanged.connect(
            lambda v: self.sampling_changed.emit(v)
        )
        info_row.addWidget(self.sampling_spin)

        # Prev / Next Cut buttons

        # Cut detection buttons (hidden for now)
        self.prev_cut_btn = QPushButton("◀ Prev Cut")
        self.prev_cut_btn.setToolTip(
            "Search backward from the current frame for the nearest scene cut."
        )
        self.prev_cut_btn.setFixedWidth(80)
        self.prev_cut_btn.clicked.connect(self.prev_cut_requested)
        self.prev_cut_btn.setVisible(False)
        info_row.addWidget(self.prev_cut_btn)

        self.next_cut_btn = QPushButton("Next Cut ▶")
        self.next_cut_btn.setToolTip(
            "Search forward from the current frame for the nearest scene cut."
        )
        self.next_cut_btn.setFixedWidth(80)
        self.next_cut_btn.clicked.connect(self.next_cut_requested)
        self.next_cut_btn.setVisible(False)
        info_row.addWidget(self.next_cut_btn)

        layout.addLayout(info_row)

    def configure(self, frame_count: int, fps: float):
        """Set up scrubber for a new video."""
        self._frame_count = frame_count
        self._fps = fps if fps > 0 else 30.0

        max_frame = max(0, frame_count - 1)

        # A frame still waiting to be shown belongs to the previous video
        self._debounce_timer.stop()
        self._show_note("")
        self.slider.set_range(0, max_frame)
        self.slider.set_markers([])  # clear previous cut markers
        self._syncing = True
        for spin in (self.initial_spin, self.last_spin):
            spin.set_limits(max_frame, self._fps)
        self._syncing = False
        self._committed = None  # a new video always announces its range
        self._set_range(0, max_frame)

        self._update_labels(0)
        self.frame_requested.emit(0)

    def _set_range(self, start, end):
        """Put one range in the slider and both boxes, then announce it once."""
        self._syncing = True
        self.slider.set_values(start, end)
        start, end = self.slider.low(), self.slider.high()
        self.initial_spin.setValue(start)
        self.last_spin.setValue(end)
        self._syncing = False
        if (start, end) != self._committed:
            self._committed = (start, end)
            self.range_changed.emit(start, end)
            return True
        return False

    def commit_pending_edits(self):
        """Accept text that was typed but not confirmed with Enter.

        On macOS clicking a button doesn't take the focus from a text box, so
        Generate would otherwise run with the previous numbers.
        """
        for spin in (self.initial_spin, self.last_spin):
            spin.interpretText()
        self._on_spin_finished("initial")
        self._on_spin_finished("last")

    def _show_note(self, text):
        self.note_label.setText(text)
        self.note_label.setToolTip(text)
        if text:
            self._note_timer.start()

    # --- slider → spinboxes ---

    def _on_slider_range_changed(self, low, high):
        """Called when either slider handle moves."""
        if self._syncing:
            return
        self._set_range(low, high)

    def _on_handle_dragged(self, value):
        """Show the frame under the handle being dragged."""
        self._show_soon(value)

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
            note = f"Last frame is {last_frame}"
        # Start must stay before End: move the mark that wasn't edited, or the
        # edited one if the other has no room.
        if start >= end and last_frame > 0:
            if source == "initial":
                start = min(start, last_frame - 1)
                end = start + 1
            else:
                end = max(end, 1)
                start = end - 1
            note = note or "Start must be before End"
        if note:
            self._show_note(note)

        if self._set_range(start, end):
            # Show the frame that the user just edited
            self._show_soon(start if source == "initial" else end)

    def _show_soon(self, frame):
        self._update_labels(frame)
        self._pending_frame = frame
        self._debounce_timer.start()

    def _emit_frame_requested(self):
        self.frame_requested.emit(self._pending_frame)

    def _update_labels(self, frame_index):
        self.frame_label.setText(
            f"Frame {frame_index} / {max(0, self._frame_count - 1)}"
        )
        if self._fps > 0:
            total_seconds = frame_index / self._fps
            minutes = int(total_seconds) // 60
            secs = total_seconds % 60
            self.timecode_label.setText(f"{minutes:02d}:{secs:05.2f}")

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
        self._show_soon(start)
