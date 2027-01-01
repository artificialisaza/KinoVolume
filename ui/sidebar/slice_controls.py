from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt

from ui.sidebar.quiet import quiet
from ui.widgets.choice import Choice
from utils.language import tr


class SliceControls(QGroupBox):
    """Sidebar controls for Slice (Slit-Scan) mode."""

    settings_changed = Signal()
    slit_position_changed = Signal(int)
    ortho_position_changed = Signal(int)
    orthogonal_toggled = Signal(bool)

    def __init__(self, project_state, parent=None):
        super().__init__(tr("Slice Parameters"), parent)
        self._state = project_state
        self._updating = False
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Orientation
        orient_row = QHBoxLayout()
        orient_row.addWidget(QLabel(tr("Orientation:")))
        self.orientation_combo = Choice(["Vertical", "Horizontal"])
        self.orientation_combo.setToolTip(
            tr("Vertical: slit runs top-to-bottom, output grows left-to-right.\n"
               "Horizontal: slit runs left-to-right, output grows top-to-bottom.")
        )
        orient_row.addWidget(self.orientation_combo)
        layout.addLayout(orient_row)

        # Slit width
        width_row = QHBoxLayout()
        width_row.addWidget(QLabel(tr("Slit Width:")))
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 99999)
        self.width_spin.setValue(1)
        self.width_spin.setSuffix(" px")
        self.width_spin.setToolTip(
            tr("Width of the strip extracted from each frame (in pixels).\n"
               "1 = single pixel column/row. Wider values capture more per frame.")
        )
        width_row.addWidget(self.width_spin)
        layout.addLayout(width_row)

        # Slit position
        layout.addWidget(QLabel(tr("Slit Position:")))
        self.position_slider = QSlider(Qt.Horizontal)
        self.position_slider.setRange(0, 1920)
        self.position_slider.setToolTip(tr("Drag to move the slit across the frame"))
        layout.addWidget(self.position_slider)

        pos_row = QHBoxLayout()
        self.position_spin = QSpinBox()
        self.position_spin.setRange(0, 1920)
        self.position_spin.setSuffix(" px")
        self.position_spin.setToolTip(tr("Pixel position of the slit's left edge (or top edge)"))
        pos_row.addWidget(self.position_spin)
        pos_row.addStretch()
        layout.addLayout(pos_row)

        # Output size info
        self.output_label = QLabel(tr("Output: —"))
        self.output_label.setObjectName("infoLabel")
        self.output_label.setWordWrap(True)
        layout.addWidget(self.output_label)

        # Reverse time checkbox
        self.reverse_check = QCheckBox(tr("Reverse time"))
        self.reverse_check.setToolTip(
            tr("Sample frames in reverse order.\n"
               "Useful for extracting panoramas when the video pans left.")
        )
        layout.addWidget(self.reverse_check)

        # Orthogonal mode
        self.orthogonal_check = QCheckBox(tr("Orthogonal (two crossing slices)"))
        self.orthogonal_check.setToolTip(
            tr("Generate two perpendicular slices that form a cross shape in 3D")
        )
        layout.addWidget(self.orthogonal_check)

        # Orthogonal controls container (hidden until checkbox is checked)
        self._ortho_container = QWidget()
        ortho_layout = QVBoxLayout(self._ortho_container)
        ortho_layout.setContentsMargins(0, 0, 0, 0)

        # Second slit position (perpendicular) — same format as main
        ortho_layout.addWidget(QLabel(tr("Perpendicular Slit Position:")))
        self.ortho_slider = QSlider(Qt.Horizontal)
        self.ortho_slider.setRange(0, 1080)
        self.ortho_slider.setToolTip(tr("Drag to move the perpendicular slit"))
        ortho_layout.addWidget(self.ortho_slider)

        ortho_pos_row = QHBoxLayout()
        self.ortho_spin = QSpinBox()
        self.ortho_spin.setRange(0, 1080)
        self.ortho_spin.setSuffix(" px")
        self.ortho_spin.setToolTip(tr("Pixel position of the perpendicular slit"))
        ortho_pos_row.addWidget(self.ortho_spin)
        ortho_pos_row.addStretch()
        ortho_layout.addLayout(ortho_pos_row)

        ortho_width_row = QHBoxLayout()
        ortho_width_row.addWidget(QLabel(tr("Perpendicular Slit Width:")))
        self.ortho_width_spin = QSpinBox()
        self.ortho_width_spin.setRange(1, 99999)
        self.ortho_width_spin.setSuffix(" px")
        self.ortho_width_spin.setToolTip(
            tr("Height of the strip that the perpendicular slit takes from each frame"))
        ortho_width_row.addWidget(self.ortho_width_spin)
        ortho_layout.addLayout(ortho_width_row)

        frames_note = QLabel(tr("Choose the whole frames to show in the 3D view, after "
                                "generating."))
        frames_note.setObjectName("infoLabel")
        frames_note.setWordWrap(True)
        ortho_layout.addWidget(frames_note)

        self._ortho_container.setVisible(False)
        layout.addWidget(self._ortho_container)

        layout.addStretch()

    def _connect_signals(self):
        self.orientation_combo.name_changed.connect(self._on_setting_changed)
        self.width_spin.valueChanged.connect(self._on_setting_changed)
        self.position_slider.valueChanged.connect(self._on_position_slider_changed)
        self.position_spin.valueChanged.connect(self._on_position_spin_changed)
        self.reverse_check.stateChanged.connect(self._on_setting_changed)
        self._state.video_changed.connect(self._on_video_changed)
        self._state.settings_changed.connect(self._update_output_label)
        # Orthogonal
        self.orthogonal_check.toggled.connect(self._on_orthogonal_toggled)
        self.ortho_slider.valueChanged.connect(self._on_ortho_slider_changed)
        self.ortho_spin.valueChanged.connect(self._on_ortho_spin_changed)
        self.ortho_width_spin.valueChanged.connect(self._on_setting_changed)

    def _on_video_changed(self):
        vs = self._state.video_source
        if vs is None:
            return
        self._update_position_limits()
        center = self.position_slider.maximum() // 2
        self.position_slider.setValue(center)
        self.position_spin.setValue(center)
        # Orthogonal slit defaults to center of perpendicular axis
        ortho_center = self.ortho_slider.maximum() // 2
        self.ortho_slider.setValue(ortho_center)
        self.ortho_spin.setValue(ortho_center)
        self._state.ortho_position = ortho_center
        self._update_output_label()

    def _update_position_limits(self):
        """Keep both slits inside the frame."""
        vs = self._state.video_source
        if vs is None:
            return
        # The first slit of an orthogonal pair is always vertical
        vertical = (self._state.orthogonal_enabled
                    or self.orientation_combo.currentText() == "Vertical")
        last = max(0, (vs.width if vertical else vs.height) - self.width_spin.value())
        self.position_slider.setRange(0, last)
        self.position_spin.setRange(0, last)
        last = max(0, vs.height - self.ortho_width_spin.value())
        self.ortho_slider.setRange(0, last)
        self.ortho_spin.setRange(0, last)

    def _on_position_slider_changed(self, value):
        if self._updating:
            return
        self._updating = True
        self.position_spin.setValue(value)
        self._state.slit_position = value
        self.slit_position_changed.emit(value)
        self.settings_changed.emit()
        self._updating = False

    def _on_position_spin_changed(self, value):
        if self._updating:
            return
        self._updating = True
        self.position_slider.setValue(value)
        self._state.slit_position = value
        self.slit_position_changed.emit(value)
        self.settings_changed.emit()
        self._updating = False

    def _on_setting_changed(self):
        self._state.slit_width = self.width_spin.value()
        self._state.slit_orientation = self.orientation_combo.currentText()
        self._state.slice_reverse_time = self.reverse_check.isChecked()
        self._state.ortho_width = self.ortho_width_spin.value()
        self._update_position_limits()
        self._update_output_label()
        self.settings_changed.emit()

    def _update_output_label(self):
        vs = self._state.video_source
        if vs is None:
            self.output_label.setText(tr("Output: —"))
            return

        slit_w = self.width_spin.value()
        initial = self._state.initial_frame
        last = self._state.last_frame
        sampling = self._state.sampling_rate
        num_frames = max(1, (last - initial) // sampling + 1)

        if self._state.orthogonal_enabled:
            self.output_label.setText(
                tr("Output: {value} × {height} px and\n"
                   "{width} × {value2} px\n"
                   "({num_frames} frames sampled)", value=num_frames * slit_w, height=vs.height,
                   width=vs.width, value2=num_frames * self.ortho_width_spin.value(),
                   num_frames=num_frames))
            return
        if self.orientation_combo.currentText() == "Vertical":
            out_w = num_frames * slit_w
            out_h = vs.height
        else:
            out_w = vs.width
            out_h = num_frames * slit_w

        self.output_label.setText(
            tr("Output: {out_w} × {out_h} px\n"
               "({num_frames} frames sampled)", out_w=out_w, out_h=out_h, num_frames=num_frames)
        )

    def set_position_from_drag(self, pos: int):
        """Called by FrameViewer when the slit is dragged."""
        self._updating = True
        self.position_slider.setValue(pos)
        self.position_spin.setValue(pos)
        self._state.slit_position = pos
        self._updating = False

    def set_ortho_position_from_drag(self, pos: int):
        """Called by FrameViewer when the orthogonal slit is dragged."""
        self._updating = True
        self.ortho_slider.setValue(pos)
        self.ortho_spin.setValue(pos)
        self._state.ortho_position = pos
        self._updating = False

    def show_settings(self):
        """Show what the state says, without announcing a change."""
        s = self._state
        with quiet(self.orientation_combo, self.width_spin, self.position_slider,
                   self.position_spin, self.reverse_check, self.orthogonal_check,
                   self.ortho_slider, self.ortho_spin, self.ortho_width_spin):
            self.orientation_combo.setCurrentText(s.slit_orientation)
            self.orientation_combo.setEnabled(not s.orthogonal_enabled)
            self.width_spin.setValue(s.slit_width)
            self.ortho_width_spin.setValue(s.ortho_width)
            self.reverse_check.setChecked(s.slice_reverse_time)
            self.orthogonal_check.setChecked(s.orthogonal_enabled)
            self._ortho_container.setVisible(s.orthogonal_enabled)
            self._update_position_limits()
            for widget in (self.position_slider, self.position_spin):
                widget.setValue(s.slit_position)
            for widget in (self.ortho_slider, self.ortho_spin):
                widget.setValue(s.ortho_position)
        self._update_output_label()

    # --- Orthogonal handlers ---

    def _on_orthogonal_toggled(self, checked):
        self._state.orthogonal_enabled = checked
        self._ortho_container.setVisible(checked)
        self.orientation_combo.setEnabled(not checked)  # the pair has both
        self._update_position_limits()
        self._update_output_label()
        self.orthogonal_toggled.emit(checked)
        self.settings_changed.emit()

    def _on_ortho_slider_changed(self, value):
        if self._updating:
            return
        self._updating = True
        self.ortho_spin.setValue(value)
        self._state.ortho_position = value
        self.ortho_position_changed.emit(value)
        self.settings_changed.emit()
        self._updating = False

    def _on_ortho_spin_changed(self, value):
        if self._updating:
            return
        self._updating = True
        self.ortho_slider.setValue(value)
        self._state.ortho_position = value
        self.ortho_position_changed.emit(value)
        self.settings_changed.emit()
        self._updating = False
