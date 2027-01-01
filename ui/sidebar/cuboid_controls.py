"""The settings of the cuboid: its surface ("Void"), or all its frames ("Fill")."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from processing import estimates
from processing.object_detector import is_onnxruntime_available, is_model_available
from ui.results_list import readable_size
from ui.sidebar.panel import Borders, Panel, Rows, note, number_box
from ui.sidebar.quiet import quiet
from ui.widgets.allow import allow
from ui.widgets.choice import Choice
from ui.widgets.fill_sliders import FillSliders
from utils.language import tr


# Minimum width/height of the mask in pixels.  Each border must leave at
# least this many pixels between itself and the opposite border so that
# the mask never collapses (or inverts) when dragging or typing values.
MIN_MASK_DIM = 10

# The ways to separate foreground from background, in the order of the box
_EXTRACTIONS = ("none", "chroma", "edge_detect", "ai_segment")
_BORDER_TIPS = (
    tr("How much is left out at the left"), tr("How much is left out at the right"),
    tr("How much is left out at the top"), tr("How much is left out at the bottom"),
)


class CuboidControls(Panel):
    """Sidebar controls for Cuboid mode (Void & Fill with extraction options)."""

    borders_changed = Signal()
    eyedropper_requested = Signal()
    preview_mask_requested = Signal()
    prompt_point_requested = Signal()
    download_model_requested = Signal(str)  # model_name

    def __init__(self, project_state, parent=None):
        super().__init__(project_state, parent)
        self._updating = False
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        area = self.section(tr("Area"), about="area")
        borders = Borders(_BORDER_TIPS, most=(99, 99))
        self.left_spin, self.right_spin, self.top_spin, self.bottom_spin = borders.spins
        area.body.addLayout(borders)

        # Only a filled cuboid has frames to cut something out of, and to choose from
        self.extraction_group = self.section(
            tr("Cut something out"), "cut_out", about="cut_out", opens=False)
        self._build_extraction(self.extraction_group.body)
        self.fill_3d_group = self.section(tr("Frames in 3D"), "fill_frames", opens=False)
        # Starting values; the same sliders beside the 3D view change them live
        self.fill_sliders = FillSliders()
        self.fill_3d_group.body.addWidget(self.fill_sliders)

        self.preview_check = QCheckBox(tr("Open in 3D when it is finished"))
        self.preview_check.setChecked(True)
        self.preview_check.setToolTip(
            tr("Without it a large volume doesn't slow you down; “3D View” shows it at any time."))
        row = QHBoxLayout()
        row.setContentsMargins(2, 6, 0, 6)
        row.addWidget(self.preview_check)
        self.column.addLayout(row)
        self._show_fill_parts(False)
        self._show_extraction_parts(0)

    def _build_extraction(self, body):
        rows = Rows()
        self.extraction_combo = Choice(["None", "Chroma Key", "Edge Detect", "AI Segment"])
        self.extraction_combo.setToolTip(
            tr("How the figure is told apart from what is behind it\n"
               "• None: every picture stays whole\n"
               "• Chroma Key: everything of one colour goes\n"
               "• Edge Detect: what has clear outlines stays (fast)\n"
               "• AI Segment: the main figure is found by itself (slow, best)")
        )
        rows.add(tr("Method:"), self.extraction_combo)
        body.addLayout(rows)

        # One of these for each method but the first
        self._method_parts = [
            self._build_chroma_panel(), self._build_edge_panel(), self._build_ai_panel()]
        for part in self._method_parts:
            body.addWidget(part)

        self.invert_check = QCheckBox(tr("Invert mask"))
        self.invert_check.setToolTip(tr("Keep what would be cut out, and cut out the rest"))
        body.addWidget(self.invert_check)

        self.prompt_btn = QPushButton(tr("Select Object"))
        self.prompt_btn.setToolTip(
            tr("Then click on something in the film: only that stays.\n"
               "Without a point, everything that was found stays.")
        )
        self.clear_prompt_btn = QPushButton(tr("Clear Point"))
        self.clear_prompt_btn.setToolTip(
            tr("Forget the point: everything that was found stays again"))
        self.clear_prompt_btn.setEnabled(False)
        self.preview_mask_btn = QPushButton(tr("Preview Mask"))
        self.preview_mask_btn.setToolTip(
            tr("Try it on the frame you see, before all the others")
        )
        for button in (self.prompt_btn, self.clear_prompt_btn, self.preview_mask_btn):
            button.setObjectName("secondaryButton")
        row = QHBoxLayout()
        row.addWidget(self.prompt_btn)
        row.addWidget(self.clear_prompt_btn)
        body.addLayout(row)
        body.addWidget(self.preview_mask_btn)

        # Hide invert/prompt/preview when extraction is None
        self._shared_controls = [
            self.invert_check, self.prompt_btn,
            self.preview_mask_btn, self.clear_prompt_btn,
        ]

    @staticmethod
    def _part():
        """A widget with rows for one method."""
        part, rows = QWidget(), Rows()
        part.setLayout(rows)
        return part, rows

    @staticmethod
    def _slider(least, most, value, tip, said):
        """A slider and the words beside it."""
        slider, label = QSlider(Qt.Horizontal), QLabel(said)
        slider.setRange(least, most)
        slider.setValue(value)
        slider.setToolTip(tip)
        label.setMinimumWidth(34)
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        return slider, label

    def _build_chroma_panel(self):
        widget, rows = self._part()
        self.chroma_swatch = QLabel()
        self.chroma_swatch.setFixedSize(24, 24)
        self.chroma_color_label = QLabel()
        self.chroma_color_label.setObjectName("infoLabel")
        self._show_chroma_color()
        self.chroma_pick_btn = QPushButton(tr("Pick"))
        self.chroma_pick_btn.setObjectName("secondaryButton")
        self.chroma_pick_btn.setToolTip(tr("Then click on the colour in the film"))
        rows.add(tr("Color:"), self.chroma_swatch, self.chroma_color_label, self.chroma_pick_btn)
        self.chroma_tolerance, self.chroma_tol_label = self._slider(
            0, 100, 10, tr("How far a colour may be from the chosen one and still go.\n"
                           "0 takes only that colour, 100 takes everything."), "10%")
        rows.add(tr("Tolerance:"), self.chroma_tolerance, self.chroma_tol_label)
        self.chroma_fade, self.chroma_fade_label = self._slider(
            0, 100, 5, tr("How softly the border ends. 0 is a hard edge."), "5%")
        rows.add(tr("Fade:"), self.chroma_fade, self.chroma_fade_label)
        return widget

    def _build_edge_panel(self):
        widget, rows = self._part()
        self.edge_canny_low, self.edge_low_label = self._slider(
            1, 255, 50, tr("How faint an outline may be where it goes on from a strong one.\n"
                           "Lower finds longer outlines, and more noise. (Canny, low threshold)"),
            "50")
        rows.add(tr("Faint outlines:"), self.edge_canny_low, self.edge_low_label)
        self.edge_canny_high, self.edge_high_label = self._slider(
            1, 255, 150, tr("How strong an outline must be to count by itself.\n"
                            "Higher finds fewer and clearer ones. (Canny, high threshold)"), "150")
        rows.add(tr("Strong outlines:"), self.edge_canny_high, self.edge_high_label)
        self.edge_dilate, self.edge_dilate_label = self._slider(
            0, 10, 2, tr("Joins outlines that are broken. Higher joins over larger gaps."), "2")
        rows.add(tr("Close gaps:"), self.edge_dilate, self.edge_dilate_label)
        self.edge_min_area = number_box(
            0, 100000, tr("Anything smaller is left out, such as grain and spots"), " px²")
        self.edge_min_area.setValue(500)
        rows.add(tr("Smallest area:"), self.edge_min_area)
        return widget

    def _build_ai_panel(self):
        widget, rows = self._part()
        self.ai_model_combo = Choice(["u2netp (fast, 5 MB)", "u2net (quality, 176 MB)"])
        self.ai_model_combo.setToolTip(
            tr("u2netp is small and fast, and enough most of the time.\n"
               "u2net is finer, but much larger and slower.")
        )
        rows.add(tr("Model:"), self.ai_model_combo)
        self.ai_download_btn = rows.wide(QPushButton(tr("Download Model")))
        self.ai_download_btn.setToolTip(
            tr("Fetch the chosen model from the internet, once (5 or 176 MB)"))
        self.ai_status_label = rows.wide(note())
        self.ai_confidence, self.ai_conf_label = self._slider(
            1, 99, 50, tr("How sure the program must be that a point belongs to the figure.\n"
                          "Lower keeps more of the picture."), "0.50")
        rows.add(tr("Confidence:"), self.ai_confidence, self.ai_conf_label)
        self._update_ai_status()
        return widget

    # --- Signal wiring ---

    def _connect_signals(self):
        for spin in (self.left_spin, self.right_spin, self.top_spin, self.bottom_spin):
            spin.valueChanged.connect(self._on_border_changed)

        self.fill_sliders.changed.connect(self._store_fill_settings)
        self.extraction_combo.currentIndexChanged.connect(self._on_extraction_changed)
        self.preview_check.toggled.connect(self._on_preview_toggled)

        # Chroma signals
        self.chroma_pick_btn.clicked.connect(self._on_chroma_pick)
        self.chroma_tolerance.valueChanged.connect(self._on_chroma_tol_changed)
        self.chroma_fade.valueChanged.connect(self._on_chroma_fade_changed)

        # Edge signals
        self.edge_canny_low.valueChanged.connect(
            lambda v: (self.edge_low_label.setText(str(v)), self._sync_extraction_to_state()))
        self.edge_canny_high.valueChanged.connect(
            lambda v: (self.edge_high_label.setText(str(v)), self._sync_extraction_to_state()))
        self.edge_dilate.valueChanged.connect(
            lambda v: (self.edge_dilate_label.setText(str(v)), self._sync_extraction_to_state()))
        self.edge_min_area.valueChanged.connect(lambda _: self._sync_extraction_to_state())

        # AI signals
        self.ai_model_combo.currentIndexChanged.connect(self._on_ai_model_changed)
        self.ai_confidence.valueChanged.connect(self._on_ai_confidence_changed)
        self.ai_download_btn.clicked.connect(self._on_download_model)

        # Shared extraction signals
        self.invert_check.toggled.connect(self._on_invert_changed)
        self.prompt_btn.clicked.connect(self._on_prompt_point_clicked)
        self.preview_mask_btn.clicked.connect(self._on_preview_mask_clicked)
        self.clear_prompt_btn.clicked.connect(self._on_clear_prompt)

        self._state.video_changed.connect(self._on_video_changed)
        self._state.settings_changed.connect(self._update_output_label)

    # --- Fill mode ---

    def set_fill(self, is_fill):
        """All pixels of every frame, or only the surface."""
        self._state.cuboid_fill_mode = "Fill" if is_fill else "Void"
        self._show_fill_parts(is_fill)
        if not is_fill:
            # Reset extraction to None when switching to Void
            self.extraction_combo.setCurrentIndex(0)
            self._state.extraction_mode = "none"
            self._state.chroma_enabled = False
        self._update_output_label()
        self.settings_changed.emit()

    def _show_fill_parts(self, is_fill):
        self.extraction_group.setVisible(is_fill)
        self.fill_3d_group.setVisible(is_fill)

    def show_settings(self):
        """Show what the state says, without announcing a change."""
        s = self._state
        vs = s.video_source
        borders = {self.left_spin: s.cuboid_border_left, self.right_spin: s.cuboid_border_right,
                   self.top_spin: s.cuboid_border_top, self.bottom_spin: s.cuboid_border_bottom}
        with quiet(*borders, self.extraction_combo, self.preview_check,
                   self.chroma_tolerance, self.chroma_fade, self.edge_canny_low,
                   self.edge_canny_high, self.edge_dilate, self.edge_min_area,
                   self.ai_model_combo, self.ai_confidence, self.invert_check):
            for spin, value in borders.items():
                if vs is not None:
                    side = vs.width if spin in (self.left_spin, self.right_spin) else vs.height
                    spin.setMaximum(max(0, side - MIN_MASK_DIM))
                spin.setValue(value)
            self._refresh_border_ranges()
            self.extraction_combo.setCurrentIndex(_EXTRACTIONS.index(s.extraction_mode))
            self.preview_check.setChecked(s.cuboid_preview_enabled)
            self.chroma_tolerance.setValue(round(s.chroma_tolerance * 100))
            self.chroma_fade.setValue(round(s.chroma_fade * 100))
            self.edge_canny_low.setValue(s.edge_canny_low)
            self.edge_canny_high.setValue(s.edge_canny_high)
            self.edge_dilate.setValue(s.edge_dilate)
            self.edge_min_area.setValue(s.edge_min_area)
            self.ai_model_combo.setCurrentIndex(int(s.ai_model == "u2net"))
            self.ai_confidence.setValue(round(s.ai_confidence * 100))
            self.invert_check.setChecked(s.extraction_invert)
        self.chroma_tol_label.setText(f"{self.chroma_tolerance.value()}%")
        self.chroma_fade_label.setText(f"{self.chroma_fade.value()}%")
        self.edge_low_label.setText(str(s.edge_canny_low))
        self.edge_high_label.setText(str(s.edge_canny_high))
        self.edge_dilate_label.setText(str(s.edge_dilate))
        self.ai_conf_label.setText(f"{s.ai_confidence:.2f}")
        self._show_chroma_color()
        self._show_fill_parts(s.cuboid_fill_mode == "Fill")
        self._show_extraction_parts(self.extraction_combo.currentIndex())
        self._show_point()
        self.fill_sliders.set_values(s.fill_count, s.fill_spacing, s.fill_lock_length)
        self._update_output_label()

    def show_fill_settings(self, count, spacing, keep_length):
        """Follow the sliders of the 3D view, or the settings of a loaded result."""
        self.fill_sliders.set_values(count, spacing, keep_length)
        self._store_fill_settings(count, spacing, keep_length)

    def _store_fill_settings(self, count, spacing, keep_length):
        self._state.fill_count = count
        self._state.fill_spacing = spacing
        self._state.fill_lock_length = keep_length
        self._tell_frames()

    # --- Extraction mode ---

    def _on_extraction_changed(self, index):
        mode = _EXTRACTIONS[index]
        self._state.extraction_mode = mode
        self._state.chroma_enabled = (mode == "chroma")

        # Clear point prompt when switching modes
        self._state.extraction_prompt_point = None
        self._show_point()
        self._show_extraction_parts(index)
        self.settings_changed.emit()

    def _show_extraction_parts(self, index):
        """Show/hide shared controls (invert, prompt, preview) for non-None modes."""
        for number, part in enumerate(self._method_parts, 1):
            part.setVisible(number == index)
        self.extraction_group.set_summary(tr(self.extraction_combo.itemText(index)))
        visible = index > 0
        for w in self._shared_controls:
            w.setVisible(visible)
        # Chroma doesn't use point prompt or preview mask (it has its own eyedropper)
        chroma_mode = index == 1
        self.prompt_btn.setVisible(not chroma_mode and visible)
        self.clear_prompt_btn.setVisible(not chroma_mode and visible)
        self.preview_mask_btn.setVisible(visible)

        if index == 3:
            self._update_ai_status()

    # --- Chroma Key ---

    def _on_chroma_pick(self):
        self.eyedropper_requested.emit()

    def _on_chroma_tol_changed(self, value):
        self.chroma_tol_label.setText(f"{value}%")
        self._state.chroma_tolerance = value / 100.0
        self.settings_changed.emit()

    def _on_chroma_fade_changed(self, value):
        self.chroma_fade_label.setText(f"{value}%")
        self._state.chroma_fade = value / 100.0
        self.settings_changed.emit()

    def set_chroma_color(self, r, g, b):
        """Called after eyedropper samples a pixel."""
        self._state.chroma_color = (r, g, b)
        self._show_chroma_color()
        self.settings_changed.emit()

    def _show_chroma_color(self):
        r, g, b = self._state.chroma_color
        hex_color = f"#{r:02x}{g:02x}{b:02x}"
        self.chroma_swatch.setStyleSheet(
            f"background-color: {hex_color}; border: 1px solid #3c3c3c; border-radius: 3px;"
        )
        self.chroma_color_label.setText(f"({r}, {g}, {b})")

    # --- Edge Detect ---

    def _sync_extraction_to_state(self):
        self._state.edge_canny_low = self.edge_canny_low.value()
        self._state.edge_canny_high = self.edge_canny_high.value()
        self._state.edge_dilate = self.edge_dilate.value()
        self._state.edge_min_area = self.edge_min_area.value()
        self.settings_changed.emit()

    # --- AI Segment ---

    def _on_ai_model_changed(self, index):
        model_name = "u2netp" if index == 0 else "u2net"
        self._state.ai_model = model_name
        self._update_ai_status()
        self.settings_changed.emit()

    def _on_ai_confidence_changed(self, value):
        conf = value / 100.0
        self.ai_conf_label.setText(f"{conf:.2f}")
        self._state.ai_confidence = conf
        self.settings_changed.emit()

    def _on_download_model(self):
        model_name = "u2netp" if self.ai_model_combo.currentIndex() == 0 else "u2net"
        self.download_model_requested.emit(model_name)

    def _update_ai_status(self):
        """Update the AI panel status label and download button visibility."""
        if not is_onnxruntime_available():
            self.ai_status_label.setText(
                tr("A part of the program that this needs is missing.\n"
                   "In a terminal: pip install onnxruntime")
            )
            self.ai_download_btn.setVisible(False)
            allow(self.ai_confidence, False, tr("Something is missing, see above"))
            return

        model_name = "u2netp" if self.ai_model_combo.currentIndex() == 0 else "u2net"
        if is_model_available(model_name):
            self.ai_status_label.setText(
                tr("The model is here ({model_name})", model_name=model_name))
            self.ai_download_btn.setVisible(False)
            allow(self.ai_confidence, True)
        else:
            self.ai_status_label.setText(tr("The model has to be fetched once."))
            self.ai_download_btn.setVisible(True)
            allow(self.ai_confidence, False, tr("The model has to be fetched once."))

    def set_ai_download_complete(self):
        """Called after model download finishes."""
        self._update_ai_status()

    # --- Shared extraction controls ---

    def _on_invert_changed(self, checked):
        self._state.extraction_invert = checked
        self.settings_changed.emit()

    def _on_prompt_point_clicked(self):
        self.prompt_point_requested.emit()

    def set_prompt_point(self, x, y):
        """Called after user clicks on the frame for point prompt."""
        self._state.extraction_prompt_point = (x, y)
        self._show_point()
        self.settings_changed.emit()

    def _on_clear_prompt(self):
        self._state.extraction_prompt_point = None
        self._show_point()
        self.settings_changed.emit()

    def _show_point(self):
        """The button says which object is selected."""
        point = self._state.extraction_prompt_point
        allow(self.clear_prompt_btn, point is not None, tr("No object is selected"))
        self.prompt_btn.setText(
            tr("Select Object") if point is None
            else tr("Point: ({point}, {point2})", point=point[0], point2=point[1]))

    def _on_preview_mask_clicked(self):
        self.preview_mask_requested.emit()

    # --- Borders, video change, etc. ---

    def _on_video_changed(self):
        vs = self._state.video_source
        if vs is None:
            return
        # Each border can go almost up to the opposite side of the frame:
        # its maximum is `dimension - opposite_border - MIN_MASK_DIM`.
        # That lets the user shrink the mask into a small window anywhere
        # in the frame (e.g. drag a tiny mask around past the centre line).
        for spin, dim in [
            (self.left_spin, vs.width),
            (self.right_spin, vs.width),
            (self.top_spin, vs.height),
            (self.bottom_spin, vs.height),
        ]:
            spin.blockSignals(True)
            spin.setRange(0, max(0, dim - MIN_MASK_DIM))
            spin.setValue(0)
            spin.blockSignals(False)
        self._sync_to_state()
        self._refresh_border_ranges()
        self._update_output_label()

    def _refresh_border_ranges(self):
        """Update each border spinbox's max so it can grow up to the
        opposite-side border (leaving ``MIN_MASK_DIM`` px of mask)."""
        vs = self._state.video_source
        if vs is None:
            return
        pairs = [
            (self.left_spin, self.right_spin, vs.width),
            (self.right_spin, self.left_spin, vs.width),
            (self.top_spin, self.bottom_spin, vs.height),
            (self.bottom_spin, self.top_spin, vs.height),
        ]
        for spin, opposite, dim in pairs:
            new_max = max(0, dim - opposite.value() - MIN_MASK_DIM)
            if spin.maximum() != new_max:
                spin.blockSignals(True)
                spin.setMaximum(new_max)
                spin.blockSignals(False)

    def _on_border_changed(self):
        if self._updating:
            return
        # Refresh ranges so each spinbox can be increased up to (frame
        # dimension - opposite_border - MIN_MASK_DIM) instead of being
        # capped at the centre of the frame.  This allows shrinking the
        # mask down to a small window anywhere in the frame.
        self._refresh_border_ranges()
        self._sync_to_state()
        self._update_output_label()
        self.borders_changed.emit()
        self.settings_changed.emit()

    def _on_preview_toggled(self, checked):
        self._state.cuboid_preview_enabled = checked

    def _sync_to_state(self):
        self._state.cuboid_border_left = self.left_spin.value()
        self._state.cuboid_border_right = self.right_spin.value()
        self._state.cuboid_border_top = self.top_spin.value()
        self._state.cuboid_border_bottom = self.bottom_spin.value()

    def _update_output_label(self):
        vs = self._state.video_source
        if vs is None:
            self.tell()
            return

        l, r = self.left_spin.value(), self.right_spin.value()
        t, b = self.top_spin.value(), self.bottom_spin.value()
        mask_w = vs.width - l - r
        mask_h = vs.height - t - b

        initial = self._state.initial_frame
        last = self._state.last_frame
        sampling = self._state.sampling_rate
        num_frames = max(1, (last - initial) // sampling + 1)
        self.fill_sliders.set_total(num_frames)
        self._tell_frames()

        sides = tr("Mask: {mask_w} × {mask_h} px\n"
                   "Front/Back: {mask_w} × {mask_h}\n"
                   "Left/Right: {num_frames} × {mask_h}\n"
                   "Top/Bottom: {mask_w} × {num_frames}\n"
                   "({num_frames} frames sampled)", mask_w=mask_w, mask_h=mask_h,
                   num_frames=num_frames)
        if self._state.cuboid_fill_mode == "Fill":
            self.tell(tr("{num_frames} pictures of {mask_w} × {mask_h} px, about {size}",
                         num_frames=num_frames, mask_w=mask_w, mask_h=mask_h,
                         size=readable_size(estimates.fill_bytes(self._state))), sides)
        else:
            self.tell(tr("A block of {mask_w} × {mask_h} px, {num_frames} frames long",
                         num_frames=num_frames, mask_w=mask_w, mask_h=mask_h), sides)

    def _tell_frames(self):
        """What the folded part is set to."""
        _, spacing, _ = self.fill_sliders.values()
        self.fill_3d_group.set_summary(
            tr("{count} frames, spacing {spacing:g}×", count=self.fill_sliders.shown_count(),
               spacing=spacing))

    def set_borders_from_drag(self, left, right, top, bottom):
        """Called by FrameViewer when mask edges are dragged."""
        self._updating = True
        # Temporarily widen each spinbox's range so the incoming dragged
        # values (which may exceed the previous opposite-border cap)
        # don't get clipped.  The proper opposite-border-aware ranges are
        # restored immediately afterwards.
        vs = self._state.video_source
        if vs is not None:
            for spin, dim in [
                (self.left_spin, vs.width),
                (self.right_spin, vs.width),
                (self.top_spin, vs.height),
                (self.bottom_spin, vs.height),
            ]:
                spin.setMaximum(max(0, dim - MIN_MASK_DIM))
        self.left_spin.setValue(left)
        self.right_spin.setValue(right)
        self.top_spin.setValue(top)
        self.bottom_spin.setValue(bottom)
        self._refresh_border_ranges()
        self._sync_to_state()
        self._update_output_label()
        self._updating = False
