"""The settings of the rings: where their middle is, and how they fill the picture."""

from PySide6.QtWidgets import QCheckBox

from config import RINGS_MAX_OUTPUT_DIAMETER
from ui.sidebar.panel import Panel, Rows, number_box
from ui.sidebar.quiet import quiet
from ui.widgets.choice import Choice
from utils.language import tr


class RingsControls(Panel):
    """Sidebar controls for Rings (Dendrochronology) mode."""

    def __init__(self, project_state, parent=None):
        super().__init__(project_state, parent)
        self._updating = False
        self._build_ui()
        self._connect_signals()
        # Sync initial visibility to the default combo selection
        self._on_sampling_changed()

    def _build_ui(self):
        rows = Rows()
        self.section(tr("Rings"), about="rings").body.addLayout(rows)
        self.cx_spin = number_box(
            0, 99, tr("Horizontal center of the ring pattern on the video frame"))
        self.cy_spin = number_box(
            0, 99, tr("Vertical center of the ring pattern on the video frame"))
        rows.add(tr("Center X, Y:"), self.cx_spin, self.cy_spin,
                 tip=tr("Or drag the middle on the film"))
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
        rows.add(tr("Sampling:"), self.sampling_combo)
        # Default to "All frames (scaled)"
        self.sampling_combo.setCurrentIndex(1)

        # Not for "Fit to frame size", which the frame limits already
        self.max_res_spin = number_box(
            256, 32768, tr("Maximum diameter of the output image in pixels.\n"
                           "Frames beyond this limit are skipped.\n"
                           "Higher values = larger file, more detail."))
        self.max_res_spin.setValue(RINGS_MAX_OUTPUT_DIAMETER)
        self.max_res_spin.setSingleStep(512)
        self._res_row_widgets = rows.add(tr("Largest size:"), self.max_res_spin)

        self.reverse_check = rows.wide(QCheckBox(tr("Reverse time")))
        self.reverse_check.setToolTip(
            tr("Sample the last video frame first (center of the ring)\n"
               "and the first frame last (outermost ring).")
        )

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
            self.tell()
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
            details = (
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
            details = (
                tr("Max radius: {max_radius} px\n"
                   "{frames_note}\n"
                   "Output: {diameter} × {diameter} px{mode_note}", max_radius=max_radius,
                   frames_note=frames_note, diameter=diameter, mode_note=mode_note)
            )
        if used < num_frames:
            line = tr("A picture of {size} × {size} px, {used} of {num_frames} frames",
                      size=diameter, used=used, num_frames=num_frames)
        else:
            line = tr("A picture of {size} × {size} px from {num_frames} frames", size=diameter,
                      num_frames=num_frames)
        self.tell(line, details)

    def set_center_from_drag(self, cx, cy):
        """Called by FrameViewer when the ring center is dragged."""
        self._updating = True
        self.cx_spin.setValue(cx)
        self.cy_spin.setValue(cy)
        self._sync_to_state()
        self._update_info()
        self._updating = False
