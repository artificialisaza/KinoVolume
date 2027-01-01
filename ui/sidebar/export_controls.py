import os
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.sidebar.quiet import quiet
from ui.widgets.choice import Choice
from utils import preferences
from utils.captures import default_output
from utils.language import tr
from utils.settings import load_last_output_dir, save_last_output_dir


class ExportControls(QGroupBox):
    """Sidebar controls for export format and output directory."""

    export_pdf_clicked = Signal()
    settings_changed = Signal()

    def __init__(self, project_state, parent=None):
        super().__init__(tr("Export"), parent)
        self._state = project_state
        # Load last output dir
        last_dir = load_last_output_dir()
        if last_dir:
            self._state.output_dir = last_dir
        self._state.image_format = preferences.get("image_format")
        self._state.mesh_format = preferences.get("mesh_format")
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Image format
        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel(tr("Image Format:")))
        self.format_combo = QComboBox()
        self.format_combo.addItems(["PNG", "TIFF"])
        self.format_combo.setToolTip(
            tr("PNG: fast, compact, widely supported.\n"
               "TIFF (LZW): archival quality, larger files.")
        )
        fmt_row.addWidget(self.format_combo)
        layout.addLayout(fmt_row)

        # 3D mesh format
        self.mesh_row = QWidget()
        mesh_row = QHBoxLayout(self.mesh_row)
        mesh_row.setContentsMargins(0, 0, 0, 0)
        mesh_row.addWidget(QLabel(tr("3D Format:")))
        self.mesh_combo = QComboBox()
        self.mesh_combo.addItems(["glTF/GLB", "OBJ (Wavefront)"])
        self.mesh_combo.setToolTip(
            tr("glTF/GLB: modern, single-file with embedded textures.\n"
               "OBJ: widely supported, separate texture files.")
        )
        mesh_row.addWidget(self.mesh_combo)
        layout.addWidget(self.mesh_row)

        # Output directory
        layout.addWidget(QLabel(tr("Output Directory:")))
        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit()
        self.dir_edit.setReadOnly(True)
        self.dir_edit.setPlaceholderText(tr("Select a directory…"))
        self.dir_edit.setToolTip(tr("Where generated files will be saved"))
        dir_row.addWidget(self.dir_edit)
        self.browse_btn = QPushButton(tr("Browse…"))
        self.browse_btn.setToolTip(tr("Choose output directory"))
        dir_row.addWidget(self.browse_btn)
        layout.addLayout(dir_row)

        # Auto-name subfolder
        self.auto_subfolder_check = QCheckBox(tr("Auto-name subfolder"))
        self.auto_subfolder_check.setChecked(True)
        self.auto_subfolder_check.setToolTip(
            tr("Creates a subfolder named {video}_{mode}_{timestamp}\n"
               "to keep each export run separate.")
        )
        layout.addWidget(self.auto_subfolder_check)

        self.subfolder_label = QLabel("")
        self.subfolder_label.setObjectName("infoLabel")
        self.subfolder_label.setWordWrap(True)
        layout.addWidget(self.subfolder_label)

        # What happens with results nobody saved
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Unsaved results:")))
        self.keep_combo = QComboBox()
        for text, value in ((tr("Ask when I close"), "close"), (tr("Ask before the next one"),
                                                                "next"),
                            (tr("Save every one"), "keep")):
            self.keep_combo.addItem(text, value)
        self.keep_combo.setCurrentIndex(
            self.keep_combo.findData(preferences.get("unsaved_results")))
        self.keep_combo.setToolTip(
            tr("Results are kept until you decide. Those you don't want go to the Trash.\n"
               "Without “Auto-name subfolder” every result is saved at once."))
        row.addWidget(self.keep_combo)
        layout.addLayout(row)

        # Printable unfold (PDF) section
        self.pdf_row = QWidget()
        pdf_layout = QVBoxLayout(self.pdf_row)
        pdf_layout.setContentsMargins(0, 0, 0, 0)
        pdf_layout.setSpacing(4)

        # Row 1: Label + Paper size
        row1 = QHBoxLayout()
        row1.setSpacing(6)
        row1.addWidget(QLabel(tr("Printable box unfold:")))
        row1.addStretch()
        row1.addWidget(QLabel(tr("Paper:")))
        self.paper_combo = Choice(["A4", "A3", "Letter", "Legal", "Tabloid"])
        self.paper_combo.setCurrentText(preferences.get("paper"))
        self.paper_combo.setToolTip(tr("Paper size for the printable unfold PDF"))
        self.paper_combo.setMinimumWidth(70)
        row1.addWidget(self.paper_combo)
        pdf_layout.addLayout(row1)

        # Row 2: Scale + Export button
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(QLabel(tr("Scale:")))
        self.scale_combo = Choice(["Fit", "Stretch"])
        self.scale_combo.setToolTip(
            tr("Fit: uniform scale, proportions preserved.\n"
               "Stretch: temporal dimension fills the page.")
        )
        self.scale_combo.setMinimumWidth(65)
        row2.addWidget(self.scale_combo)
        row2.addStretch()
        self.pdf_btn = QPushButton(tr("Export PDF"))
        self.pdf_btn.setToolTip(tr("Export a printable cut-and-fold paper model"))
        self.pdf_btn.setEnabled(False)
        row2.addWidget(self.pdf_btn)
        pdf_layout.addLayout(row2)

        self.pdf_row.setVisible(False)  # shown only for Cuboid / Cylinder
        layout.addWidget(self.pdf_row)

        self.video_path_check = QCheckBox(tr("Include video location in metadata"))
        self.video_path_check.setToolTip(
            tr("Lets KinoVolume find the video when you open these results again.\n"
               "The location can contain your user name; turn this off before\n"
               "sharing the folder with others."))
        self.video_path_check.setChecked(preferences.get("include_video_path"))
        self._state.include_video_path = self.video_path_check.isChecked()
        layout.addWidget(self.video_path_check)

        # Set default output directory
        if not self._state.output_dir:
            self._state.output_dir = default_output()
        self.dir_edit.setText(self._state.output_dir)
        self.show_settings()

    def _connect_signals(self):
        self.format_combo.currentTextChanged.connect(self._on_format_changed)
        self.mesh_combo.currentTextChanged.connect(self._on_mesh_changed)
        self.browse_btn.clicked.connect(self._browse_dir)
        self.auto_subfolder_check.toggled.connect(self._update_subfolder_label)
        self.auto_subfolder_check.toggled.connect(self.keep_combo.setEnabled)
        self.keep_combo.currentIndexChanged.connect(
            lambda _: preferences.put("unsaved_results", self.keep_combo.currentData()))
        self.pdf_btn.clicked.connect(self.export_pdf_clicked.emit)
        self.video_path_check.toggled.connect(self._on_video_path_toggled)

    def _on_video_path_toggled(self, on):
        self._state.include_video_path = on
        preferences.put("include_video_path", on)

    def _on_format_changed(self, text):
        self._state.image_format = text.lower()
        self.settings_changed.emit()

    def _on_mesh_changed(self, text):
        self._state.mesh_format = text
        self.settings_changed.emit()

    def _browse_dir(self):
        chosen = QFileDialog.getExistingDirectory(
            self, tr("Select Output Directory"), self._state.output_dir)
        if chosen:
            self.set_output_dir(chosen)

    def set_output_dir(self, folder):
        """Every result goes there from now on."""
        self._state.output_dir = folder
        self.dir_edit.setText(folder)
        self._update_subfolder_label()
        self.settings_changed.emit()
        save_last_output_dir(folder)

    def follow(self, name):
        """A preference of the app was changed elsewhere: show it here, where it counts."""
        value = preferences.get(name)
        if name == "image_format":
            self.format_combo.setCurrentText(value.upper())
        elif name == "mesh_format":
            self.mesh_combo.setCurrentText(value)
        elif name == "paper":
            self.paper_combo.setCurrentText(value)
        elif name == "unsaved_results":
            self.keep_combo.setCurrentIndex(self.keep_combo.findData(value))
        elif name == "include_video_path":
            self.video_path_check.setChecked(value)

    def _update_subfolder_label(self):
        if not self.auto_subfolder_check.isChecked() or not self._state.output_dir:
            self.subfolder_label.setText("")
            return
        name = self._build_subfolder_name()
        self.subfolder_label.setText(f"→ {name}/")

    def _build_subfolder_name(self):
        vs = self._state.video_source
        video_name = "video"
        if vs:
            video_name = os.path.splitext(os.path.basename(vs.file_path))[0]
        mode = self._state.current_mode.lower()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{video_name}_{mode}_{stamp}"

    def show_settings(self):
        """Show the formats that the state says, without announcing a change."""
        with quiet(self.format_combo, self.mesh_combo):
            self.format_combo.setCurrentText(self._state.image_format.upper())
            self.mesh_combo.setCurrentText(self._state.mesh_format)

    def set_mode(self, mode):
        """Show/hide 3D format and PDF unfold based on mode."""
        self.mesh_row.setVisible(
            mode in ("Cuboid", "Cylinder", "Slit-scan", "Slit-tear")
            or (mode == "Slice" and self._state.orthogonal_enabled))
        self.pdf_row.setVisible(mode in ("Cuboid", "Cylinder"))
        # Disable PDF button when switching modes (no result yet)
        self.pdf_btn.setEnabled(False)

    def set_pdf_enabled(self, enabled):
        """Enable or disable the PDF export button."""
        self.pdf_btn.setEnabled(enabled)

    def asks_what_to_keep(self):
        """Whether a new result stays unsaved until the user decides."""
        return self.auto_subfolder_check.isChecked() and self.keep_combo.currentData() != "keep"

    def asks_before_each(self):
        return self.asks_what_to_keep() and self.keep_combo.currentData() == "next"

    def get_output_dir(self):
        """The folder for the next result, a new one inside the output folder if enabled."""
        base = self._state.output_dir
        if not base:
            base = default_output()
            self._state.output_dir = base
            self.dir_edit.setText(base)
        if self.auto_subfolder_check.isChecked():
            return os.path.join(base, self._build_subfolder_name())
        return base
