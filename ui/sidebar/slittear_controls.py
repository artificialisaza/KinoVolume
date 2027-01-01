"""The settings of the slit-tear: lines that are drawn on the film."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QPushButton

from ui.sidebar.panel import Panel, Rows, note, number_box
from ui.sidebar.quiet import quiet
from ui.widgets.drawing_canvas import DrawingCanvas
from utils.language import counted, tr


class SlitTearControls(Panel):
    """Sidebar panel for the Slit-tear (free-drawing) mode."""

    clear_requested = Signal()
    undo_requested = Signal()

    def __init__(self, project_state, parent=None):
        super().__init__(project_state, parent)
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        body = self.section(tr("Lines"), about="slit_tear").body
        body.addWidget(note(tr("Click and drag on the frame to draw lines.")))

        self.line_list = QListWidget()
        self.line_list.setMaximumHeight(140)
        self.line_list.setToolTip(tr("Each drawn line and its pixel count"))
        body.addWidget(self.line_list)

        row = QHBoxLayout()
        self.undo_btn = QPushButton(tr("Undo"))
        self.undo_btn.setToolTip(tr("Remove the last drawn line (Ctrl+Z)"))
        self.clear_btn = QPushButton(tr("Clear All"))
        self.clear_btn.setToolTip(tr("Remove all drawn lines"))
        for button in (self.undo_btn, self.clear_btn):
            button.setObjectName("secondaryButton")
            row.addWidget(button)
        body.addLayout(row)

        rows = Rows()
        self.width_spin = number_box(
            1, 10, tr("Pixel band width around the drawn path.\n"
                      "1 = exactly the drawn pixels.\n"
                      "Higher values capture a wider perpendicular band."))
        rows.add(tr("Line Width:"), self.width_spin)
        body.addLayout(rows)
        self._show_lines(0)

    def _show_lines(self, count):
        """Nothing to list or to take away before the first line."""
        for widget in (self.line_list, self.undo_btn, self.clear_btn):
            widget.setVisible(count > 0)

    def _connect_signals(self):
        self.width_spin.valueChanged.connect(self._on_width_changed)
        self.undo_btn.clicked.connect(self._on_undo)
        self.clear_btn.clicked.connect(self._on_clear)
        self._state.settings_changed.connect(self._update_output_label)

    def _on_width_changed(self, value):
        self._state.slittear_line_width = value
        self.settings_changed.emit()
        self._update_output_label()

    def show_settings(self):
        """Show the width that the state says; the lines come from the canvas."""
        with quiet(self.width_spin):
            self.width_spin.setValue(self._state.slittear_line_width)
        self._update_output_label()

    def _on_undo(self):
        self.undo_requested.emit()

    def _on_clear(self):
        self.clear_requested.emit()

    # ── called externally when lines change ───────────────────────

    def update_line_list(self, drawing_canvas):
        """Refresh the line list from the DrawingCanvas model."""
        self.line_list.clear()
        rasterized = drawing_canvas.rasterize_all()
        for i, pixels in enumerate(rasterized):
            color = drawing_canvas.get_color(i)
            item = QListWidgetItem(
                tr("Line {value}: {pixels} px", value=i + 1, pixels=len(pixels)))
            item.setForeground(color)
            self.line_list.addItem(item)

        self._show_lines(len(rasterized))

        # Sync lines to project state for the processor
        self._state.slittear_lines = drawing_canvas.lines
        self._update_output_label()

    def _update_output_label(self):
        vs = self._state.video_source
        lines = getattr(self._state, "slittear_lines", [])
        if not vs or not lines:
            self.tell(tr("Draw a line on the picture first.") if vs else "")
            return

        total_pixels = 0
        for line in lines:
            total_pixels += len(DrawingCanvas.rasterize_polyline(line))

        width = getattr(self._state, "slittear_line_width", 1)
        if width > 1:
            total_pixels *= width

        separators = max(0, len(lines) - 1)
        height = total_pixels + separators

        initial = self._state.initial_frame
        last = self._state.last_frame
        sampling = self._state.sampling_rate
        num_frames = max(1, (last - initial) // sampling + 1)

        self.tell(
            tr("A picture of {width} × {height} px from {num_frames} frames", width=num_frames,
               height=height, num_frames=num_frames),
            counted(len(lines), "Output: {width} × {height} px\n(1 line, {pixels} sampled pixels)",
                    "Output: {width} × {height} px\n({n} lines, {pixels} sampled pixels)",
                    width=num_frames, height=height, pixels=total_pixels))
