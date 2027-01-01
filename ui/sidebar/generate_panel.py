from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QLabel,
    QVBoxLayout,
)

from config import MEMORY_WARN_THRESHOLD_MB
from processing import estimates
from utils.language import tr


class GeneratePanel(QGroupBox):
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
        self._update_availability()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Estimate warning (shown when fill mode for large outputs)
        self.estimate_label = QLabel("")
        self.estimate_label.setObjectName("estimateLabel")
        self.estimate_label.setWordWrap(True)
        self.estimate_label.setStyleSheet(
            "color: #d4a017; font-size: 11px; background: transparent;"
        )
        self.estimate_label.setVisible(False)
        layout.addWidget(self.estimate_label)

        self.generate_btn = QPushButton(tr("Generate"))
        self.generate_btn.setObjectName("generateButton")
        self.generate_btn.setToolTip(tr("Start processing the video with current settings"))
        layout.addWidget(self.generate_btn)

        self.queue_btn = QPushButton(tr("Add to Queue"))
        self.queue_btn.setToolTip(
            tr("Make this volume in the background. You can go on working meanwhile, change the\n"
               "settings and add more: they are made one after another"))
        self.many_btn = QPushButton(tr("Many Films…"))
        self.many_btn.setToolTip(tr("Make the same volume of several films, or of parts of them"))
        row = QHBoxLayout()
        row.addWidget(self.queue_btn)
        row.addWidget(self.many_btn)
        layout.addLayout(row)

        self.cancel_btn = QPushButton(tr("Cancel"))
        self.cancel_btn.setObjectName("cancelButton")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setToolTip(tr("Stop the current generation"))
        layout.addWidget(self.cancel_btn)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel(tr("Ready"))
        self.status_label.setObjectName("infoLabel")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.generate_btn.clicked.connect(self._on_generate)
        self.cancel_btn.clicked.connect(self._on_cancel)
        self._state.settings_changed.connect(self.update_estimate)
        self._state.video_changed.connect(self.update_estimate)
        self._state.video_changed.connect(self._update_availability)
        self._state.mode_changed.connect(lambda _: self.update_estimate())

    def _update_availability(self):
        """A volume needs time: one frame isn't enough to generate from."""
        vs = self._state.video_source
        too_short = vs is not None and vs.frame_count < 2
        self.generate_btn.setEnabled(not too_short)
        self.queue_btn.setEnabled(vs is not None and not too_short)
        self.status_label.setText(
            tr("This video has only one frame. Generating needs at least two.")
            if too_short else tr("Ready")
        )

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
            self.status_label.setText(tr("Checking the disk space…"))
            self.status_label.repaint()

        before = self.status_label.text()
        lacking = estimates.lacks_room(self._state, folder, measuring)
        self.status_label.setText(before)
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
        self.status_label.setText(tr("Processing…"))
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
            self.status_label.setText(tr("Cancelling…"))
            self.cancel_btn.setEnabled(False)

    def _on_cancelled(self):
        self._reset_ui()
        self.status_label.setText(tr("Cancelled."))
        self.generation_cancelled.emit()

    def _on_progress(self, current, total):
        pct = int(100 * current / total) if total > 0 else 0
        self.progress_bar.setValue(pct)
        self.status_label.setText(tr("Frame {current} / {total}…", current=current, total=total))

    def _on_finished(self, result):
        self._reset_ui()
        if result:
            self.status_label.setText(
                tr("Done — {get} frames processed.", get=result.get('frames_processed', '?'))
            )
        self.generation_finished.emit(result)

    def _on_error(self, message):
        self._reset_ui()
        self.status_label.setText(tr("Error: {message}", message=message))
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
        """Compute and display disk space / performance estimate."""
        s = self._state
        vs = s.video_source
        if vs is None:
            self.estimate_label.setVisible(False)
            return

        # Only show for cuboid fill mode
        if s.current_mode != "Cuboid" or getattr(s, "cuboid_fill_mode", "Void") != "Fill":
            self.estimate_label.setVisible(False)
            return

        num_frames = max(1, (s.last_frame - s.initial_frame) // s.sampling_rate + 1)
        mask_w = vs.width - s.cuboid_border_left - s.cuboid_border_right
        mask_h = vs.height - s.cuboid_border_top - s.cuboid_border_bottom
        if mask_w < 2 or mask_h < 2:
            self.estimate_label.setVisible(False)
            return

        # Estimate bytes per frame: PNG is ~60% of raw for typical video frames
        extraction_mode = getattr(s, "extraction_mode", "none")
        chroma_on = getattr(s, "chroma_enabled", False)
        if chroma_on and extraction_mode == "none":
            extraction_mode = "chroma"
        channels = 4 if extraction_mode != "none" else 3
        raw_bytes = mask_w * mask_h * channels
        # PNG compression ratio ~0.5–0.7 for photographic content
        png_bytes = int(raw_bytes * 0.6)
        total_bytes = png_bytes * num_frames

        # Format size
        if total_bytes > 1024**3:
            size_str = f"{total_bytes / 1024**3:.1f} GB"
        else:
            size_str = f"{total_bytes / 1024**2:.0f} MB"

        warn_icon = "\u26a0"  # ⚠
        self.estimate_label.setText(
            tr("{warn_icon} Fill mode: {num_frames} frames × {mask_w}×{mask_h} px\n"
               "Estimated disk usage: {size_str}", warn_icon=warn_icon, num_frames=num_frames,
               mask_w=mask_w, mask_h=mask_h, size_str=size_str)
        )
        self.estimate_label.setVisible(True)
