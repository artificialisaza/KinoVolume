"""The settings of the slit-scan: how the line travels, and over which part of the picture."""

from PySide6.QtWidgets import QCheckBox

from ui.sidebar.panel import Borders, Panel, Rows, number_box
from ui.sidebar.quiet import quiet
from ui.widgets.choice import Choice
from utils.language import tr


class SlitscanControls(Panel):
    """Sidebar panel for Slit-scan (spatial-temporal scan) mode."""

    def __init__(self, project_state, parent=None):
        super().__init__(project_state, parent)
        self._updating = False
        self._build_ui()
        self._connect_signals()
        self._on_mask_type_changed()

    def _build_ui(self):
        rows = Rows()
        self.section(tr("Scan"), about="slit_scan").body.addLayout(rows)
        self.mask_type_combo = Choice(["Vertical", "Horizontal"])
        self.mask_type_combo.setToolTip(
            tr("Vertical: scan lines travel left-to-right (or right-to-left) over time.\n"
               "Horizontal: scan lines travel top-to-bottom (or bottom-to-top) over time.")
        )
        rows.add(tr("Orientation:"), self.mask_type_combo)
        self.scan_dir_combo = Choice()
        self.scan_dir_combo.setToolTip(
            tr("L→R: scan starts at left edge, moves right over time.\n"
               "R→L: scan starts at right edge, moves left over time.\n"
               "T→B: scan starts at top edge, moves down over time.\n"
               "B→T: scan starts at bottom edge, moves up over time.")
        )
        rows.add(tr("Direction:"), self.scan_dir_combo)
        self.sampling_combo = Choice(["Planar cut (3D)", "All frames", "Fit to frame size"])
        self.sampling_combo.setToolTip(
            tr("Planar cut (3D): diagonal plane cut through the video cube.\n"
               "  The slit sweeps edge-to-edge — visualisable as a 3D plane.\n"
               "All frames: slit sweeps across the mask — each frame = one output column/row.\n"
               "Fit to frame size: like 'All frames' but caps output to available pixels.")
        )
        rows.add(tr("Sampling:"), self.sampling_combo)
        self.width_spin = number_box(
            1, 99999,
            tr("Width of the strip extracted from each frame.\n"
               "1 = single pixel column/row. Wider values capture more per frame.\n"
               "Only used in 'All frames' or 'Fit to frame size' sampling modes."))
        self._width_row = rows.add(tr("Width:"), self.width_spin)
        self.reverse_check = rows.wide(QCheckBox(tr("Reverse time")))
        self.reverse_check.setToolTip(tr("Sample frames in reverse chronological order."))

        # Recipes and the overlay of old results know a place for the plane; nobody sets it here
        self.plane_pos_spin = number_box(0, 99999)
        self.plane_pos_spin.setParent(self)
        self.plane_pos_spin.hide()

        area = self.section(tr("Area"), about="area")
        borders = Borders(
            (tr("Pixels to crop from the left edge"), tr("Pixels to crop from the right edge"),
             tr("Pixels to crop from the top edge"), tr("Pixels to crop from the bottom edge")),
            most=(1920, 1080))
        self.left_spin, self.right_spin, self.top_spin, self.bottom_spin = borders.spins
        area.body.addLayout(borders)

    def _connect_signals(self):
        self.mask_type_combo.name_changed.connect(self._on_mask_type_changed)
        self.sampling_combo.name_changed.connect(self._on_sampling_changed)
        self.scan_dir_combo.name_changed.connect(self._on_setting_changed)
        self.width_spin.valueChanged.connect(self._on_setting_changed)
        self.plane_pos_spin.valueChanged.connect(self._on_setting_changed)
        self.left_spin.valueChanged.connect(self._on_setting_changed)
        self.right_spin.valueChanged.connect(self._on_setting_changed)
        self.top_spin.valueChanged.connect(self._on_setting_changed)
        self.bottom_spin.valueChanged.connect(self._on_setting_changed)
        self.reverse_check.stateChanged.connect(self._on_setting_changed)
        self._state.video_changed.connect(self._on_video_changed)
        self._state.settings_changed.connect(self._update_info)

    def _on_mask_type_changed(self):
        mask_type = self.mask_type_combo.currentText()

        self._offer_directions(mask_type)

        # Update sampling combo
        self.sampling_combo.blockSignals(True)
        current_sampling = self.sampling_combo.currentText()
        self.sampling_combo.clear()
        self.sampling_combo.addItems(["Planar cut (3D)", "All frames", "Fit to frame size"])
        # Restore previous selection if valid
        idx = self.sampling_combo.findText(current_sampling)
        if idx >= 0:
            self.sampling_combo.setCurrentIndex(idx)
        else:
            self.sampling_combo.setCurrentIndex(0)  # Default to Planar cut
        self.sampling_combo.blockSignals(False)

        # Show/hide controls based on mask type and sampling mode
        self._update_control_visibility()
        self._on_setting_changed()

    def _offer_directions(self, mask_type):
        """The two directions that a slit of this type can travel."""
        with quiet(self.scan_dir_combo):
            self.scan_dir_combo.clear()
            self.scan_dir_combo.addItems(
                ["L→R", "R→L"] if mask_type == "Vertical" else ["T→B", "B→T"])

    def show_settings(self):
        """Show what the state says, without announcing a change."""
        s = self._state
        vs = s.video_source
        with quiet(self.mask_type_combo, self.sampling_combo, self.scan_dir_combo,
                   self.width_spin, self.plane_pos_spin, self.left_spin, self.right_spin,
                   self.top_spin, self.bottom_spin, self.reverse_check):
            self.mask_type_combo.setCurrentText(s.slitscan_mask_type)
            self._offer_directions(s.slitscan_mask_type)
            self.scan_dir_combo.setCurrentText(s.slitscan_scan_direction)
            self.sampling_combo.setCurrentText(s.slitscan_sampling_mode)
            self.width_spin.setValue(s.slitscan_slit_width)
            if vs is not None:
                self.plane_pos_spin.setRange(
                    0, (vs.width if s.slitscan_mask_type == "Vertical" else vs.height) - 1)
            self.plane_pos_spin.setValue(s.slitscan_plane_position)
            self.left_spin.setValue(s.slitscan_border_left)
            self.right_spin.setValue(s.slitscan_border_right)
            self.top_spin.setValue(s.slitscan_border_top)
            self.bottom_spin.setValue(s.slitscan_border_bottom)
            self.reverse_check.setChecked(s.slitscan_reverse_time)
        self._update_control_visibility()
        self._update_info()

    def _on_sampling_changed(self):
        """Handle sampling mode change - update visibility and settings."""
        self._update_control_visibility()
        self._on_setting_changed()

    def _update_control_visibility(self):
        """Show/hide controls based on current mask type and sampling mode."""
        sampling = self.sampling_combo.currentText()
        is_planar = sampling == "Planar cut (3D)"

        # Slit width: only visible for All frames / Fit to frame size
        for widget in self._width_row:
            widget.setVisible(not is_planar)

    def _on_video_changed(self):
        vs = self._state.video_source
        if vs is None:
            return
        self._updating = True
        self.left_spin.setRange(0, vs.width - 1)
        self.left_spin.setValue(0)
        self.right_spin.setRange(0, vs.width - 1)
        self.right_spin.setValue(0)
        self.top_spin.setRange(0, vs.height - 1)
        self.top_spin.setValue(0)
        self.bottom_spin.setRange(0, vs.height - 1)
        self.bottom_spin.setValue(0)
        # Set plane position defaults based on mask type
        mask_type = self.mask_type_combo.currentText()
        if mask_type == "Vertical":
            self.plane_pos_spin.setRange(0, vs.width - 1)
            self.plane_pos_spin.setValue(vs.width // 2)
        else:
            self.plane_pos_spin.setRange(0, vs.height - 1)
            self.plane_pos_spin.setValue(vs.height // 2)
        self._updating = False
        self._sync_to_state()
        self._update_info()

    def _on_setting_changed(self):
        if self._updating:
            return
        # Update plane_pos_spin range when mask type changes
        vs = self._state.video_source
        if vs is not None:
            mask_type = self.mask_type_combo.currentText()
            if mask_type == "Vertical":
                self.plane_pos_spin.setRange(0, vs.width - 1)
            elif mask_type == "Horizontal":
                self.plane_pos_spin.setRange(0, vs.height - 1)
        self._sync_to_state()
        self._update_info()
        self.settings_changed.emit()

    def _sync_to_state(self):
        s = self._state
        s.slitscan_mask_type = self.mask_type_combo.currentText()
        s.slitscan_slit_width = self.width_spin.value()
        s.slitscan_border_left = self.left_spin.value()
        s.slitscan_border_right = self.right_spin.value()
        s.slitscan_border_top = self.top_spin.value()
        s.slitscan_border_bottom = self.bottom_spin.value()
        s.slitscan_sampling_mode = self.sampling_combo.currentText()
        s.slitscan_scan_direction = self.scan_dir_combo.currentText()
        s.slitscan_reverse_time = self.reverse_check.isChecked()
        s.slitscan_plane_position = self.plane_pos_spin.value()

    def _update_info(self):
        vs = self._state.video_source
        if vs is None:
            self.tell()
            return

        mask_type = self.mask_type_combo.currentText()
        slit_w = self.width_spin.value()
        initial = self._state.initial_frame
        last = self._state.last_frame
        sampling = self._state.sampling_rate
        num_frames = max(1, (last - initial) // sampling + 1)

        l = self.left_spin.value()
        r = self.right_spin.value()
        t = self.top_spin.value()
        b = self.bottom_spin.value()
        mask_w = max(1, vs.width - l - r)
        mask_h = max(1, vs.height - t - b)

        sampling_mode = self.sampling_combo.currentText()

        if sampling_mode == "Planar cut (3D)":
            # Planar cut: diagonal sweep from edge to edge
            if mask_type == "Vertical":
                out_w, out_h = num_frames * slit_w, mask_h
            else:
                out_w, out_h = mask_w, num_frames * slit_w
            self.tell(
                self._picture(out_w, out_h, num_frames, num_frames),
                tr("Diagonal plane ({scan_dir})\n"
                   "Mask: {mask_w}×{mask_h} px\n"
                   "Frames: {num_frames}\n"
                   "Output: {out_w} × {out_h} px", scan_dir=tr(self.scan_dir_combo.currentText()),
                   mask_w=mask_w, mask_h=mask_h, num_frames=num_frames, out_w=out_w,
                   out_h=out_h))
            return

        # All frames / Fit to frame size
        if mask_type == "Vertical":
            max_scan = mask_w // max(1, slit_w)
        else:
            max_scan = mask_h // max(1, slit_w)

        if sampling_mode == "Fit to frame size":
            used = min(num_frames, max_scan)
        else:
            used = num_frames

        if mask_type == "Vertical":
            out_w = used * slit_w
            out_h = mask_h
        else:
            out_w = mask_w
            out_h = used * slit_w

        frames_note = tr("Video frames: {num_frames}", num_frames=num_frames)
        if used < num_frames:
            frames_note += tr(" (only {used} will be used)", used=used)
        self.tell(
            self._picture(out_w, out_h, used, num_frames),
            tr("Mask: {mask_w}×{mask_h} px\n"
               "{frames_note}\n"
               "Output: {out_w} × {out_h} px", mask_w=mask_w, mask_h=mask_h,
               frames_note=frames_note, out_w=out_w, out_h=out_h))

    @staticmethod
    def _picture(width, height, used, num_frames):
        if used < num_frames:
            return tr("A picture of {width} × {height} px, {used} of {num_frames} frames",
                      width=width, height=height, used=used, num_frames=num_frames)
        return tr("A picture of {width} × {height} px from {num_frames} frames", width=width,
                  height=height, num_frames=num_frames)

    def set_borders_from_drag(self, left, right, top, bottom):
        """Called by FrameViewer when mask borders are dragged."""
        self._updating = True
        self.left_spin.setValue(left)
        self.right_spin.setValue(right)
        self.top_spin.setValue(top)
        self.bottom_spin.setValue(bottom)
        self._sync_to_state()
        self._update_info()
        self._updating = False

    def set_plane_position_from_drag(self, pos):
        """Called when the slit position is dragged in Mask Selection view."""
        self._updating = True
        self.plane_pos_spin.setValue(pos)
        self._sync_to_state()
        self._update_info()
        self._updating = False
