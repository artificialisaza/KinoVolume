"""Asks how to save the fill volume that is on screen."""

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout,
)

from export.fill_mesh import HARD_EDGES, SMOOTH_EDGES, estimate_bytes
from export.fill_scene import build_layout
from ui.widgets.choice import Choice
from utils.language import tr

_TEXTURES = [(tr("Original"), 0), (tr("2048 px"), 2048), (tr("1024 px"), 1024)]


class FillExportDialog(QDialog):
    """Planes, texture size, edges and format, with an estimated file size."""

    def __init__(self, paths, layout, opacities, mesh_format, parent=None, show=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Export this view"))
        self._paths = paths
        self._layout = layout
        self._opacities = opacities
        self._parts = show is not None and show.on

        self._planes = QComboBox()
        self._planes.addItem(tr("As shown ({frame_indices})",
                                frame_indices=len(layout.frame_indices)), False)
        if len(paths) > len(layout.frame_indices):
            self._planes.addItem(tr("All frames ({paths})", paths=len(paths)), True)
        self._texture = QComboBox()
        for label, size in _TEXTURES:
            self._texture.addItem(label, size)
        self._edges = Choice([SMOOTH_EDGES, HARD_EDGES])
        self._edges.setToolTip(
            tr("For cut-outs and for frames of which only some parts are visible.\n"
               "Smooth: soft edges, but some programs layer the planes in the wrong order.\n"
               "Hard: crisp edges that look the same in every program."))
        self._format = QComboBox()
        self._format.addItem(tr("glTF/GLB (one file)"), "glb")
        self._format.addItem(tr("OBJ (with a texture folder)"), "obj")
        self._format.setCurrentIndex(1 if "OBJ" in mesh_format else 0)
        self._size = QLabel()

        form = QFormLayout()
        form.addRow(tr("Planes:"), self._planes)
        form.addRow(tr("Textures:"), self._texture)
        form.addRow(tr("Cut-out edges:"), self._edges)
        form.addRow(tr("Format:"), self._format)
        form.addRow(tr("Size:"), self._size)
        note = QLabel(
            tr("Keeps the spacing, orientation and opacity on screen. Preview quality, background "
               "and camera aren't included.")
            + (tr(" Of each frame only this is written: {lower}.", lower=show.choice.text.lower())
               if self._parts else ""))
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column = QVBoxLayout(self)
        column.addLayout(form)
        column.addWidget(note)
        column.addWidget(buttons)

        for combo in (self._planes, self._texture):
            combo.currentIndexChanged.connect(self._update_size)
        self._update_size()

    def layout_to_export(self):
        shown = self._layout
        if not self._planes.currentData():
            return shown
        everything = build_layout(shown.width, shown.height, len(self._paths),
                                  len(self._paths), 1.0, shown.picture_flipped)
        # Same depth, more planes.
        share = shown.depth / everything.depth
        return build_layout(shown.width, shown.height, len(self._paths),
                            len(self._paths), share, shown.picture_flipped)

    def opacities(self):
        """One value per exported plane, or ``None`` when all are solid."""
        shown = self._opacities
        if min(shown, default=1.0) >= 1.0:
            return None
        count = len(self.layout_to_export().frame_indices)
        if count == len(shown):
            return list(shown)
        last_shown, last = max(1, len(shown) - 1), max(1, count - 1)
        # Blend styles change evenly from front to back, so the values between
        # two shown planes lie between theirs.
        values = []
        for i in range(count):
            place = i * last_shown / last
            low = min(int(place), len(shown) - 1)
            high = min(low + 1, len(shown) - 1)
            values.append(shown[low] + (shown[high] - shown[low]) * (place - low))
        return values

    def max_texture(self):
        return self._texture.currentData()

    def edges(self):
        return self._edges.currentText()

    def extension(self):
        return self._format.currentData()

    def _update_size(self):
        size = estimate_bytes(self._paths, self.layout_to_export(), self.max_texture())
        self._size.setText(
            (tr("less than ") if self._parts else tr("about "))
            + (f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{max(size / 1e6, 0.1):.1f} MB"))
