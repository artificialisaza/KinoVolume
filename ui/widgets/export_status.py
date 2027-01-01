"""The running export in the status bar, with its cancel button."""

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from utils.language import tr


class ExportStatus(QWidget):
    """Shown while the queue has work, for example "Exporting GLB 40%"."""

    def __init__(self, queue, parent=None, verb=tr("Exporting ")):
        super().__init__(parent)
        self._queue, self._verb = queue, verb
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        self.label = QLabel()
        self.cancel_btn = QPushButton(tr("Cancel"))
        self.cancel_btn.setObjectName("linkButton")     # low, or the whole line gets high
        self.cancel_btn.setToolTip(tr("Stop this; existing files stay as they are"))
        self.cancel_btn.clicked.connect(queue.cancel_current)
        layout.addWidget(self.label)
        layout.addWidget(self.cancel_btn)
        queue.changed.connect(self._refresh)
        self._refresh()

    def _refresh(self):
        job = self._queue.current
        self.setVisible(job is not None)
        if job is None:
            return
        text = f"{self._verb}{job.label} {self._queue.percent}%"
        if self._queue.waiting():
            text += tr(" ({waiting} more waiting)", waiting=self._queue.waiting())
        self.label.setText(text)
