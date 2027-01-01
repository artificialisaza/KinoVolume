from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)

from config import RINGS_MAX_OUTPUT_DIAMETER
from ui.sidebar.quiet import quiet
from ui.widgets.choice import Choice
from utils.language import tr


class RingsControls(QGroupBox):
    """Sidebar controls for Rings (Dendrochronology) mode."""

    settings_changed = Signal()

    def __init__(self, project_state, parent=None):
        super().__init__(tr("Rings Parameters"), parent)
        self._state = project_state
        self._updating = False
        self._build_ui()
        self._connect_signals()
        # Sync initial visibility to the default combo selection
        self._on_sampling_changed()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Center X
        cx_row = QHBoxLayout()
        cx_row.addWidget(QLabel(tr("Center X:")))
        self.cx_spin = QSpinBox()
        self.cx_spin.setSuffix(" px")
        self.cx_spin.setToolTip(tr("Horizontal center of the ring pattern on the video frame"))
        cx_row.addWidget(self.cx_spin)
        layout.addLayout(cx_row)

        # Center Y
        cy_row = QHBoxLayout()
        cy_row.addWidget(QLabel(tr("Center Y:")))
        self.cy_spin = QSpinBox()
        self.cy_spin.setSuffix(" px")
        self.cy_spin.setToolTip(tr("Vertical center of the ring pattern on the video frame"))
        cy_row.addWidget(self.cy_spin)
        layout.addLayout(cy_row)

        # Sampling mode
        samp_row = QHBoxLayout()
        samp_row.addWidget(QLabel(tr("Sampling:")))
        self.sampling_combo = Choice([
            "Fit to frame size",
            "All frames (scaled)",
            "Equal-area",
        ])
        self.sampling_combo.setToolTip(
            tr("Fit to frame size: skip frames so rings fit within the max radius.\n"
               "All frames (scaled): each frame = 1 ring, equal width.\n"
               "Equal-area: each frame = 1 ring with equal area (inner rings wider, outer rings "
               "thinner).")
        )
        samp_row.addWidget(self.sampling_combo)
        layout.addLayout(samp_row)
        # Default to "All frames (scaled)"
        self.sampling_combo.setCurrentIndex(1)

        # Max output resolution (visible only in "All frames" mode)
        res_row = QHBoxLayout()
        res_row.addWidget(QLabel(tr("Max Resolution:")))
        self.max_res_spin = QSpinBox()
        self.max_res_spin.setRange(256, 32768)
        self.max_res_spin.setValue(RINGS_MAX_OUTPUT_DIAMETER)
        self.max_res_spin.setSingleStep(512)
        self.max_res_spin.setSuffix(" px")
        self.max_res_spin.setToolTip(
            tr("Maximum diameter of the output image in pixels.\n"
               "Frames beyond this limit are skipped.\n"
               "Higher values = larger file, more detail.")
        )
        res_row.addWidget(self.max_res_spin)
        layout.addLayout(res_row)
        self._res_row_widgets = [res_row.itemAt(i).widget()
                                  for i in range(res_row.count())
                                  if res_row.itemAt(i).widget()]

        # Reverse time checkbox
        self.reverse_check = QCheckBox(tr("Reverse time"))
        self.reverse_check.setToolTip(
            tr("Sample the last video frame first (center of the ring)\n"
               "and the first frame last (outermost ring).")
        )
        layout.addWidget(self.reverse_check)

        # Info labels
        self.info_label = QLabel(tr("Output: —"))
        self.info_label.setObjectName("infoLabel")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        layout.addStretch()

    def _connect_signals(self):
        self.cx_spin.valueChanged.connect(self._on_setting_changed)
        self.cy_spin.valueChanged.connect(self._on_setting_changed)
        self.sampling_combo.currentIndexChanged.connect(self._on_sampling_changed)
        self.max_res_spin.valueChanged.connect(self._on_setting_changed)
        self.reverse_check.stateChanged.connect(self._on_setting_changed)
        self._state.video_changed.connect(self._on_video_changed)
        self._state.settings_changed.connect(self._update_info)

    def _on_sampling_changed(self):
        """Show/hide max resolution spinbox based on sampling mode."""
        self._update_control_visibility()
        self._on_setting_changed()

    def _update_control_visibility(self):
        mode = self.sampling_combo.currentText()
        show_res = mode in ("All frames (scaled)", "Equal-area")
        for w in self._res_row_widgets:
            w.setVisible(show_res)
        self.max_res_spin.setVisible(show_res)

    def show_settings(self):
        """Show what the state says, without announcing a change."""
        s = self._state
        with quiet(self.cx_spin, self.cy_spin, self.sampling_combo, self.max_res_spin,
                   self.reverse_check):
            self.cx_spin.setValue(s.rings_center_x)
            self.cy_spin.setValue(s.rings_center_y)
            self.sampling_combo.setCurrentText(s.rings_sampling_mode)
            self.max_res_spin.setValue(s.rings_max_output)
            self.reverse_check.setChecked(s.rings_reverse_time)
        self._update_control_visibility()
        self._update_info()

    def _on_video_changed(self):
        vs = self._state.video_source
        if vs is None:
            return
        self._updating = True
        self.cx_spin.setRange(0, vs.width - 1)
        self.cx_spin.setValue(vs.width // 2)
        self.cy_spin.setRange(0, vs.height - 1)
        self.cy_spin.setValue(vs.height // 2)
        self._updating = False
        self._sync_to_state()
        self._update_info()

    def _on_setting_changed(self):
        if self._updating:
            return
        self._sync_to_state()
        self._update_info()
        self.settings_changed.emit()

    def _sync_to_state(self):
        self._state.rings_center_x = self.cx_spin.value()
        self._state.rings_center_y = self.cy_spin.value()
        self._state.rings_sampling_mode = self.sampling_combo.currentText()
        self._state.rings_max_output = self.max_res_spin.value()
        self._state.rings_reverse_time = self.reverse_check.isChecked()

    def _update_info(self):
        vs = self._state.video_source
        if vs is None:
            self.info_label.setText(tr("Output: —"))
            return

        cx = self.cx_spin.value()
        cy = self.cy_spin.value()
        max_radius = min(cx, cy, vs.width - cx, vs.height - cy)
        max_radius = max(1, max_radius)

        initial = self._state.initial_frame
        last = self._state.last_frame
        sampling = self._state.sampling_rate
        num_frames = max(1, (last - initial) // sampling + 1)

        sampling_mode = self.sampling_combo.currentText()

        if sampling_mode == "Fit to frame size":
            # Skip frames so total rings <= max_radius
            if num_frames > max_radius:
                effective_rings = max_radius
            else:
                effective_rings = num_frames
            diameter = effective_rings * 2
            used = effective_rings
            frames_note = tr("Video frames: {num_frames}", num_frames=num_frames)
            if used < num_frames:
                frames_note += tr(" (only {used} will be used)", used=used)
            self.info_label.setText(
                tr("Max radius: {max_radius} px\n"
                   "{frames_note}\n"
                   "Output: {diameter} × {diameter} px", max_radius=max_radius,
                   frames_note=frames_note, diameter=diameter)
            )
        else:
            # "All frames (scaled)" and "Equal-area"
            diameter = num_frames * 2
            max_diam = self.max_res_spin.value()
            used = num_frames
            if diameter > max_diam:
                used = max_diam // 2
                diameter = max_diam
            # RGBA output (4 bytes per pixel)
            mode_note = ""
            if sampling_mode == "Equal-area":
                mode_note = tr("\nProjection: equal-area (inner rings wider)")
            frames_note = tr("Video frames: {num_frames}", num_frames=num_frames)
            if used < num_frames:
                frames_note += tr(" (only {used} will be used)", used=used)
            self.info_label.setText(
                tr("Max radius: {max_radius} px\n"
                   "{frames_note}\n"
                   "Output: {diameter} × {diameter} px{mode_note}", max_radius=max_radius,
                   frames_note=frames_note, diameter=diameter, mode_note=mode_note)
            )

    def set_center_from_drag(self, cx, cy):
        """Called by FrameViewer when the ring center is dragged."""
        self._updating = True
        self.cx_spin.setValue(cx)
        self.cy_spin.setValue(cy)
        self._sync_to_state()
        self._update_info()
        self._updating = False
