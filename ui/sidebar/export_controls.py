"""The files of the next result: their formats, and where they go."""

import os
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QLineEdit, QPushButton

from ui.sidebar.panel import Rows, note
from ui.sidebar.quiet import quiet
from ui.widgets.section import Section
from utils import preferences
from utils.captures import default_output
from utils.language import tr
from utils.settings import load_last_output_dir, save_last_output_dir


class ExportControls(Section):
    """Sidebar controls for export format and output directory."""

    settings_changed = Signal()

    def __init__(self, project_state, parent=None):
        super().__init__(tr("Files"), "files", about="files", opens=False, parent=parent)
        self._state = project_state
        # Load last output dir
        last_dir = load_last_output_dir()
        if last_dir:
            self._state.output_dir = last_dir
        self._state.image_format = preferences.get("image_format")
        self._state.mesh_format = preferences.get("mesh_format")
        self._state.include_video_path = preferences.get("include_video_path")
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        rows = Rows()
        self.body.addLayout(rows)
        self.format_combo = QComboBox()
        self.format_combo.addItems(["PNG", "TIFF"])
        self.format_combo.setToolTip(
            tr("PNG: fast, compact, widely supported.\n"
               "TIFF (LZW): archival quality, larger files.")
        )
        rows.add(tr("Pictures:"), self.format_combo)
        self.mesh_combo = QComboBox()
        self.mesh_combo.addItems(["glTF/GLB", "OBJ (Wavefront)"])
        self.mesh_combo.setToolTip(
            tr("glTF/GLB: modern, single-file with embedded textures.\n"
               "OBJ: widely supported, separate texture files.")
        )
        self._mesh_row = rows.add(tr("3D file:"), self.mesh_combo)
        self.dir_edit = QLineEdit()
        self.dir_edit.setReadOnly(True)
        self.dir_edit.setPlaceholderText(tr("Select a directory…"))
        self.dir_edit.setToolTip(tr("Where generated files will be saved"))
        rows.add(tr("Folder:"), self.dir_edit)
        self.browse_btn = QPushButton("…")
        self.browse_btn.setObjectName("secondaryButton")
        self.browse_btn.setToolTip(tr("Choose output directory"))
        self.browse_btn.setAccessibleName(tr("Choose output directory"))
        rows.addWidget(self.browse_btn, rows.rowCount() - 1, 2)
        self.auto_subfolder_check = rows.wide(QCheckBox(tr("A new folder for every result")))
        self.auto_subfolder_check.setChecked(True)
        self.auto_subfolder_check.setToolTip(
            tr("Creates a subfolder named {video}_{mode}_{timestamp}\n"
               "to keep each export run separate.")
        )
        self.subfolder_label = rows.wide(note())

        # Set default output directory
        if not self._state.output_dir:
            self._state.output_dir = default_output()
        self.show_settings()
        self._show_folder()

    def _connect_signals(self):
        self.format_combo.currentTextChanged.connect(self._on_format_changed)
        self.mesh_combo.currentTextChanged.connect(self._on_mesh_changed)
        self.browse_btn.clicked.connect(self._browse_dir)
        self.auto_subfolder_check.toggled.connect(self._show_folder)

    def _show_folder(self):
        """Where the next result goes, here and in the line of the folded section."""
        folder = self._state.output_dir
        self.dir_edit.setText(folder)
        self._update_subfolder_label()
        kinds = [self.format_combo.currentText()]
        if not self.mesh_combo.isHidden():
            kinds.append("OBJ" if self.mesh_combo.currentText().startswith("OBJ") else "GLB")
        self.set_summary(" · ".join((*kinds, os.path.basename(folder.rstrip("/")) or folder)))

    def _on_format_changed(self, text):
        self._state.image_format = text.lower()
        self._show_folder()
        self.settings_changed.emit()

    def _on_mesh_changed(self, text):
        self._state.mesh_format = text
        self._show_folder()
        self.settings_changed.emit()

    def _browse_dir(self):
        chosen = QFileDialog.getExistingDirectory(
            self, tr("Select Output Directory"), self._state.output_dir)
        if chosen:
            self.set_output_dir(chosen)

    def set_output_dir(self, folder):
        """Every result goes there from now on."""
        self._state.output_dir = folder
        self._show_folder()
        self.settings_changed.emit()
        save_last_output_dir(folder)

    def follow(self, name):
        """A preference of the app was changed elsewhere: show it here, where it counts."""
        value = preferences.get(name)
        if name == "image_format":
            self.format_combo.setCurrentText(value.upper())
        elif name == "mesh_format":
            self.mesh_combo.setCurrentText(value)
        elif name == "include_video_path":
            self._state.include_video_path = value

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
        self._show_folder()

    def set_mode(self, mode):
        """A 3D file only where there is something to turn."""
        solid = (mode in ("Cuboid", "Cylinder", "Slit-scan", "Slit-tear")
                 or (mode == "Slice" and self._state.orthogonal_enabled))
        for widget in self._mesh_row:
            widget.setVisible(solid)
        self._show_folder()

    def asks_what_to_keep(self):
        """Whether a new result stays unsaved until the user decides."""
        return (self.auto_subfolder_check.isChecked()
                and preferences.get("unsaved_results") != "keep")

    def asks_before_each(self):
        return self.asks_what_to_keep() and preferences.get("unsaved_results") == "next"

    def get_output_dir(self):
        """The folder for the next result, a new one inside the output folder if enabled."""
        base = self._state.output_dir
        if not base:
            base = default_output()
            self._state.output_dir = base
            self._show_folder()
        if self.auto_subfolder_check.isChecked():
            return os.path.join(base, self._build_subfolder_name())
        return base
