"""How a volume is put on paper to fold it."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from ui.sidebar.panel import Rows, note
from ui.widgets.choice import Choice
from utils import preferences
from utils.language import tr


class PaperDialog(QDialog):
    """The size of the paper, and how the volume fits on it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Paper Model"))
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(note(tr(
            "All sides on one page, with flaps to glue. Print it without scaling, cut along the "
            "lines and fold.")))
        rows = Rows()
        self.paper_combo = Choice(["A4", "A3", "Letter", "Legal", "Tabloid"])
        self.paper_combo.setCurrentText(preferences.get("paper"))
        self.paper_combo.setToolTip(tr("Paper size for the printable unfold PDF"))
        rows.add(tr("Paper:"), self.paper_combo)
        self.scale_combo = Choice(["Fit", "Stretch"])
        self.scale_combo.setToolTip(
            tr("Fit: uniform scale, proportions preserved.\n"
               "Stretch: temporal dimension fills the page."))
        rows.add(tr("Scale:"), self.scale_combo)
        layout.addLayout(rows)
        buttons = QDialogButtonBox()
        buttons.addButton(tr("Save PDF"), QDialogButtonBox.AcceptRole)
        buttons.addButton(QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen(self):
        """As ``export_result`` wants it."""
        return {"paper_size": self.paper_combo.currentText(),
                "scale_mode": self.scale_combo.currentText().lower()}
