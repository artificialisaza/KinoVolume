"""What will be made, and the buttons that make it."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QToolButton, QVBoxLayout,
    QWidget,
)

from config import MEMORY_WARN_THRESHOLD_MB
from processing import estimates
from ui import icons
from ui.widgets.short_label import ShortLabel
from utils.language import counted, tr

#: Bytes from which a volume is so large that it is said in another colour
_LARGE = 1_000_000_000


class GeneratePanel(QWidget):
    """Generate button, progress bar, and cancel control."""

    generation_started = Signal()
    generation_finished = Signal(dict)
    generation_cancelled = Signal()
    generation_failed = Signal()

    def __init__(self, project_state, parent=None):
        super().__init__(parent)
        self.setObjectName("generatePanel")
        self._state = project_state
        self._processor = None
        self._build_ui()
        self._on_film()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # What these settings make, as the panel above says it
        self.result_label = ShortLabel()
        self.result_label.setObjectName("resultLine")
        layout.addWidget(self.result_label)

        self.estimate_label = QLabel()
        self.estimate_label.setObjectName("warningLabel")
        self.estimate_label.setWordWrap(True)
        self.estimate_label.setVisible(False)
        layout.addWidget(self.estimate_label)

        self.generate_btn = QPushButton(tr("Generate"))
        self.generate_btn.setObjectName("generateButton")
        self._tip = tr("Start processing the video with current settings")
        layout.addWidget(self.generate_btn)

        self.queue_btn = QToolButton()
        self.queue_btn.setText(tr("Add to Queue"))
        self._queue_tip = (
            tr("Make this volume in the background. You can go on working meanwhile, change the\n"
               "settings and add more: they are made one after another"))
        self.many_btn = QToolButton()
        self.many_btn.setText(tr("Many Films…"))
        self.many_btn.setToolTip(tr("Make the same volume of several films, or of parts of them"))
        row = QHBoxLayout()
        row.setSpacing(4)
        for button, picture in ((self.queue_btn, "queue"), (self.many_btn, "films")):
            button.setObjectName("viewTool")
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            icons.put(button, picture, 15)
            row.addWidget(button)
        row.insertStretch(1)
        layout.addLayout(row)

        self.cancel_btn = QPushButton(tr("Cancel"))
        self.cancel_btn.setObjectName("cancelButton")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setToolTip(tr("Stop the current generation"))
        layout.addWidget(self.cancel_btn)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel()
        self.status_label.setObjectName("infoLabel")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.generate_btn.clicked.connect(self._on_generate)
        self.cancel_btn.clicked.connect(self._on_cancel)
        self._state.settings_changed.connect(self.update_estimate)
        self._state.video_changed.connect(self.update_estimate)
        self._state.video_changed.connect(self._on_film)
        self._state.settings_changed.connect(self.refresh)
        self._state.mode_changed.connect(lambda _: self.update_estimate())
        self._state.mode_changed.connect(lambda _: self.refresh())

    def _too_short(self):
        """A volume needs time: one frame isn't enough to generate from."""
        vs = self._state.video_source
        return (tr("This video has only one frame. Generating needs at least two.")
                if vs is not None and vs.frame_count < 2 else "")

    def _on_film(self):
        self.refresh()
        self._say(self._too_short())

    def refresh(self):
        """Grey while there is nothing to make, with the reason in the tip."""
        s = self._state
        if s.video_source is None:
            reason = tr("Open a film first.")
        elif s.current_mode == "Slit-tear" and not s.slittear_lines:
            reason = tr("Draw a line on the picture first.")
        else:
            reason = self._too_short()
        for button, tip in ((self.generate_btn, self._tip), (self.queue_btn, self._queue_tip)):
            button.setEnabled(not reason)
            button.setToolTip(reason or tip)

    def _say(self, text):
        """What goes on, or went on; without that there is no empty line."""
        self.status_label.setText(text)
        self.status_label.setVisible(bool(text))

    def show_result(self, line, details=""):
        """What the settings make: in one line, and all the numbers behind it."""
        self.result_label.setText(line)
        self.result_label.setToolTip(details)
        self.result_label.setVisible(bool(line))

    def validate(self):
        """Check prerequisites before generation. Returns True if OK."""
        s = self._state
        if s.video_source is None:
            QMessageBox.critical(self, tr("Error"), tr("Please load a video first."))
            return False
        if not s.output_dir:
            QMessageBox.critical(self, tr("Error"), tr("Please select an output directory."))
            return False
        if s.initial_frame >= s.last_frame:
            QMessageBox.critical(
                self, tr("Error"), tr("Initial frame must be before last frame.")
            )
            return False
        return True

    def warn_memory(self):
        """Show warning if estimated memory is high. Returns False to abort."""
        estimated_mb = estimates.memory_mb(self._state)
        if estimated_mb > MEMORY_WARN_THRESHOLD_MB:
            reply = QMessageBox.warning(
                self,
                tr("High Memory Usage"),
                tr("Estimated memory: {megabytes:.0f} MB.\n\n"
                   "Consider increasing the skip value. Continue?", megabytes=estimated_mb),
                QMessageBox.Yes | QMessageBox.No,
            )
            return reply == QMessageBox.Yes
        return True

    def warn_disk_space(self, folder):
        """Ask before a Fill volume that may not fit on the disk of *folder*.

        Returns False to abort.
        """
        def measuring():
            self._say(tr("Checking the disk space…"))
            self.status_label.repaint()

        before = self.status_label.text()
        lacking = estimates.lacks_room(self._state, folder, measuring)
        self._say(before)
        if lacking is None:
            return True
        needed, free = lacking
        reply = QMessageBox.warning(
            self, tr("Little Disk Space"),
            tr("The {frames} pictures of this volume need about {needed:.1f} GB, and "
               "{free:.1f} GB are free.\n\n"
               "A higher skip value or a smaller area needs less. Continue anyway?",
               frames=estimates.frames_of(self._state), needed=needed / 1e9, free=free / 1e9),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return reply == QMessageBox.Yes

    def start_with_processor(self, processor):
        """Attach a processor, connect signals, and start it."""
        self._processor = processor
        processor.progress.connect(self._on_progress)
        processor.finished.connect(self._on_finished)
        processor.error.connect(self._on_error)
        processor.cancelled.connect(self._on_cancelled)

        self.generate_btn.setVisible(False)
        self.queue_btn.setVisible(False)
        self.many_btn.setVisible(False)
        self.cancel_btn.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self._say(tr("Processing…"))
        self.generation_started.emit()

        processor.start()

    def _on_generate(self):
        # MainWindow handles the actual pipeline orchestration
        # This just validates and emits
        pass

    def stop_and_wait(self, timeout_ms=10000):
        """Stop a running generation before the app closes.

        Qt aborts the whole process if a thread is destroyed while it runs.
        """
        processor = self._processor
        if processor is not None and processor.isRunning():
            processor.cancel()
            processor.wait(timeout_ms)

    def _on_cancel(self):
        if self._processor and self._processor.isRunning():
            self._processor.cancel()
            self._say(tr("Cancelling…"))
            self.cancel_btn.setEnabled(False)

    def _on_cancelled(self):
        self._reset_ui()
        self._say(tr("Cancelled."))
        self.generation_cancelled.emit()

    def _on_progress(self, current, total):
        pct = int(100 * current / total) if total > 0 else 0
        self.progress_bar.setValue(pct)
        self._say(tr("Frame {current} / {total}…", current=current, total=total))

    def _on_finished(self, result):
        self._reset_ui()
        if result:
            count = result.get("frames_processed")
            self._say(counted(count, "Made from {n} frame.", "Made from {n} frames.")
                      if isinstance(count, int) else tr("It is made."))
        self.generation_finished.emit(result)

    def _on_error(self, message):
        self._reset_ui()
        self._say(tr("Error: {message}", message=message))
        # Before the dialog, which waits for the user
        self.generation_failed.emit()
        QMessageBox.critical(self, tr("Generation Error"), message)

    def _reset_ui(self):
        processor, self._processor = self._processor, None
        if processor is not None:
            processor.wait()  # it only has to close its decoder and files
            processor.deleteLater()
        self.generate_btn.setVisible(True)
        self.queue_btn.setVisible(True)
        self.many_btn.setVisible(True)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(True)
        self.progress_bar.setVisible(False)

    def update_estimate(self):
        """Say so before a filled volume that takes much room."""
        s = self._state
        filled = (s.video_source is not None and s.current_mode == "Cuboid"
                  and s.cuboid_fill_mode == "Fill")
        size = estimates.fill_bytes(s) if filled else 0
        self.estimate_label.setVisible(size > _LARGE)
        if size > _LARGE:
            self.estimate_label.setText(
                tr("That is about {size:.1f} GB on your disk. A higher skip value, a shorter "
                   "part or a smaller area needs less.", size=size / 1e9))
