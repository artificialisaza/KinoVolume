"""The settings of the cylinder: a circle on the picture."""

import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSlider

from ui.sidebar.panel import Panel, Rows, number_box
from ui.sidebar.quiet import quiet
from ui.widgets.choice import Choice
from utils.language import tr


class CylinderControls(Panel):
    """Sidebar controls for Cylinder visualization mode."""

    def __init__(self, project_state, parent=None):
        super().__init__(project_state, parent)
        self._updating = False
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        rows = Rows()
        self.section(tr("Circle"), about="cylinder").body.addLayout(rows)
        self.cx_spin = number_box(
            0, 99, tr("The middle of the circle, from the left"))
        self.cy_spin = number_box(0, 99, tr("The middle of the circle, from the top"))
        rows.add(tr("Centre X, Y:"), self.cx_spin, self.cy_spin,
                 tip=tr("Or drag the circle on the film"))
        self.radius_slider = QSlider(Qt.Horizontal)
        self.radius_slider.setToolTip(tr("Larger takes a wider tube out of the film"))
        self.radius_spin = number_box(0, 99, tr("From the middle of the circle to its edge"))
        rows.add(tr("Radius:"), self.radius_slider, self.radius_spin)
        self.preview_quality_combo = Choice(
            ["High", "Medium", "Low", "Ultra", "Full", "No preview"])
        self.preview_quality_combo.setToolTip(
            tr("How fine the pictures on the volume are when you turn it. Lower is faster.\n"
               "“No preview” doesn't open the 3D View by itself.\n"
               "It counts for every volume, and changes no file.")
        )
        rows.add(tr("3D quality:"), self.preview_quality_combo)

    def _connect_signals(self):
        self.cx_spin.valueChanged.connect(self._on_setting_changed)
        self.cy_spin.valueChanged.connect(self._on_setting_changed)
        self.radius_spin.valueChanged.connect(self._on_radius_spin_changed)
        self.radius_slider.valueChanged.connect(self._on_radius_slider_changed)
        self.preview_quality_combo.name_changed.connect(self._on_preview_quality_changed)
        self._state.video_changed.connect(self._on_video_changed)
        self._state.settings_changed.connect(self._update_output_label)

    def _on_video_changed(self):
        vs = self._state.video_source
        if vs is None:
            return
        self._updating = True
        max_radius = min(vs.width, vs.height) // 2
        self.cx_spin.setRange(0, vs.width - 1)
        self.cx_spin.setValue(vs.width // 2)
        self.cy_spin.setRange(0, vs.height - 1)
        self.cy_spin.setValue(vs.height // 2)
        self.radius_spin.setRange(2, max_radius)
        self.radius_spin.setValue(max_radius // 2)
        self.radius_slider.setRange(2, max_radius)
        self.radius_slider.setValue(max_radius // 2)
        self._updating = False
        self._sync_to_state()
        self._update_output_label()

    def _on_setting_changed(self):
        if self._updating:
            return
        self._sync_to_state()
        self._update_output_label()
        self.settings_changed.emit()

    def _on_radius_spin_changed(self, value):
        if self._updating:
            return
        self._updating = True
        self.radius_slider.setValue(value)
        self._updating = False
        self._sync_to_state()
        self._update_output_label()
        self.settings_changed.emit()

    def _on_radius_slider_changed(self, value):
        if self._updating:
            return
        self._updating = True
        self.radius_spin.setValue(value)
        self._updating = False
        self._sync_to_state()
        self._update_output_label()
        self.settings_changed.emit()

    def _on_preview_quality_changed(self, text):
        self._state.cylinder_preview_quality = text
        if text != "No preview":
            self._state.preview_quality = text

    def show_preview_quality(self, quality):
        """Follow a quality chosen in the 3D view, unless previews are off."""
        if self.preview_quality_combo.currentText() != "No preview":
            self.preview_quality_combo.setCurrentText(quality)

    def show_settings(self):
        """Show what the state says, without announcing a change."""
        s = self._state
        with quiet(self.cx_spin, self.cy_spin, self.radius_spin, self.radius_slider,
                   self.preview_quality_combo):
            self.cx_spin.setValue(s.cylinder_center_x)
            self.cy_spin.setValue(s.cylinder_center_y)
            self.radius_spin.setValue(s.cylinder_radius)
            self.radius_slider.setValue(s.cylinder_radius)
            self.preview_quality_combo.setCurrentText(s.cylinder_preview_quality)
        self._update_output_label()

    def _sync_to_state(self):
        self._state.cylinder_center_x = self.cx_spin.value()
        self._state.cylinder_center_y = self.cy_spin.value()
        self._state.cylinder_radius = self.radius_spin.value()

    def _update_output_label(self):
        vs = self._state.video_source
        if vs is None:
            self.tell()
            return

        radius = self.radius_spin.value()
        circumference = max(int(2 * math.pi * radius), 6)
        initial = self._state.initial_frame
        last = self._state.last_frame
        sampling = self._state.sampling_rate
        num_frames = max(1, (last - initial) // sampling + 1)

        self.tell(
            tr("A tube of {diameter} px across, {num_frames} frames long", diameter=radius * 2,
               num_frames=num_frames),
            tr("Radius: {radius} px\n"
               "Circumference: {circumference} px\n"
               "Surface: {num_frames} × {circumference}\n"
               "Caps: {value} × {value}\n"
               "({num_frames} frames sampled)", radius=radius, circumference=circumference,
               num_frames=num_frames, value=radius * 2))

    def set_center_from_drag(self, cx, cy):
        """Called by FrameViewer when circle center is dragged."""
        self._updating = True
        self.cx_spin.setValue(cx)
        self.cy_spin.setValue(cy)
        self._sync_to_state()
        self._update_output_label()
        self._updating = False

    def set_radius_from_drag(self, radius):
        """Called by FrameViewer when circle edge is dragged."""
        self._updating = True
        self.radius_spin.setValue(radius)
        self.radius_slider.setValue(radius)
        self._sync_to_state()
        self._update_output_label()
        self._updating = False
