"""The settings of the slice: one line of the picture, or two that cross."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QSlider, QWidget

from ui.sidebar.panel import Panel, Rows, note, number_box
from ui.sidebar.quiet import quiet
from ui.widgets.allow import allow
from ui.widgets.choice import Choice
from utils.language import tr


class SliceControls(Panel):
    """Sidebar controls for Slice (Slit-Scan) mode."""

    slit_position_changed = Signal(int)
    ortho_position_changed = Signal(int)
    orthogonal_toggled = Signal(bool)

    def __init__(self, project_state, parent=None):
        super().__init__(project_state, parent)
        self._updating = False
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        body = self.section(tr("Slit"), about="slice").body
        rows = Rows()
        body.addLayout(rows)
        self.orientation_combo = Choice(["Vertical", "Horizontal"])
        self.orientation_combo.setToolTip(
            tr("Vertical: an upright line, and time runs from left to right.\n"
               "Horizontal: a lying line, and time runs from top to bottom.")
        )
        rows.add(tr("Orientation:"), self.orientation_combo)
        self.position_slider = QSlider(Qt.Horizontal)
        self.position_slider.setRange(0, 1920)
        self.position_slider.setToolTip(
            tr("Where the line lies in the film. You can also drag it there."))
        self.position_spin = number_box(
            0, 1920, tr("Where the line begins, from the left or from the top"))
        rows.add(tr("Position:"), self.position_slider, self.position_spin)
        self.width_spin = number_box(
            1, 99999, tr("How much of each frame is taken. 1 is smooth; more shows small pieces "
                         "of pictures, side by side."))
        rows.add(tr("Width:"), self.width_spin)

        self.reverse_check = QCheckBox(tr("Reverse time"))
        self.reverse_check.setToolTip(
            tr("Begin with the last frame. When the camera turns to the left, this makes a "
               "panorama that isn't mirrored.")
        )
        body.addWidget(self.reverse_check)
        self.orthogonal_check = QCheckBox(tr("Orthogonal (two crossing slices)"))
        self.orthogonal_check.setToolTip(
            tr("One upright slice and one lying slice, which cross in 3D")
        )
        body.addWidget(self.orthogonal_check)

        # The second slit, seen while there are two
        self._ortho_container = QWidget()
        rows = Rows()
        rows.setContentsMargins(20, 0, 0, 0)
        self._ortho_container.setLayout(rows)
        self.ortho_slider = QSlider(Qt.Horizontal)
        self.ortho_slider.setRange(0, 1080)
        self.ortho_slider.setToolTip(tr("Where the second line lies in the film"))
        self.ortho_spin = number_box(0, 1080, tr("Where the second line begins"))
        rows.add(tr("Position:"), self.ortho_slider, self.ortho_spin)
        self.ortho_width_spin = number_box(
            1, 99999,
            tr("How much the second line takes of each frame"))
        rows.add(tr("Width:"), self.ortho_width_spin)
        rows.wide(note(
            tr("Choose the whole frames to show in the 3D view, after generating.")))
        self._ortho_container.setVisible(False)
        body.addWidget(self._ortho_container)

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
            self.tell()
            return

        slit_w = self.width_spin.value()
        initial = self._state.initial_frame
        last = self._state.last_frame
        sampling = self._state.sampling_rate
        num_frames = max(1, (last - initial) // sampling + 1)

        if self._state.orthogonal_enabled:
            self.tell(
                tr("Two pictures that cross, from {num_frames} frames", num_frames=num_frames),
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

        self.tell(
            tr("A picture of {width} × {height} px from {num_frames} frames", width=out_w,
               height=out_h, num_frames=num_frames),
            tr("Output: {out_w} × {out_h} px\n"
               "({num_frames} frames sampled)", out_w=out_w, out_h=out_h, num_frames=num_frames))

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
            self._allow_orientation(not s.orthogonal_enabled)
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

    def _allow_orientation(self, can):
        allow(self.orientation_combo, can, tr("Crossed slices have both directions"))

    def _on_orthogonal_toggled(self, checked):
        self._state.orthogonal_enabled = checked
        self._ortho_container.setVisible(checked)
        self._allow_orientation(not checked)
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
