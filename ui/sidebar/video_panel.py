import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from config import SUPPORTED_VIDEO_FORMATS
from models.video_source import VideoSource
from utils.language import tr


class VideoPanel(QGroupBox):
    """Sidebar panel for loading video files and displaying metadata."""

    video_loaded = Signal(object)
    preview_loaded = Signal(str)  # folder path

    def __init__(self, parent=None):
        super().__init__(tr("Video"), parent)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        self.open_button = QPushButton(tr("Open Film…"))
        self.open_button.clicked.connect(self.ask_open)
        layout.addWidget(self.open_button)

        # Load preview (optional)
        self.load_preview_btn = QPushButton(tr("Open Result Folder…"))
        self.load_preview_btn.setToolTip(
            tr("Load a previously generated output folder\n"
               "(requires metadata.json) to restore 2D/3D previews.")
        )
        self.load_preview_btn.setObjectName("secondaryButton")
        self.load_preview_btn.clicked.connect(self.ask_result)
        layout.addWidget(self.load_preview_btn)

        # Info labels
        self.file_label = QLabel(tr("No file loaded"))
        self.file_label.setWordWrap(True)
        self.file_label.setObjectName("infoLabel")
        layout.addWidget(self.file_label)

        self.info_label = QLabel("")
        self.info_label.setObjectName("infoLabel")
        layout.addWidget(self.info_label)

    def ask_open(self):
        extensions = " ".join(f"*{ext}" for ext in SUPPORTED_VIDEO_FORMATS)
        file_filter = tr("Video Files ({extensions});;All Files (*)", extensions=extensions)
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Open a film"), "", file_filter
        )
        if path:
            self.open_path(path)

    def open_path(self, path):
        """Open the film in *path*.  Returns whether that worked."""
        try:
            video_source = VideoSource(path)
        except ValueError as e:
            QMessageBox.critical(self, tr("Film not opened"), str(e))
            return False

        self._display_metadata(video_source)
        self.video_loaded.emit(video_source)
        return True

    def _display_metadata(self, vs: VideoSource):
        filename = os.path.basename(vs.file_path)
        self.file_label.setText(filename)

        minutes = int(vs.duration_seconds) // 60
        seconds = vs.duration_seconds % 60
        self.info_label.setText(
            tr("Frames: {frame_count}\n"
               "FPS: {fps:.2f}\n"
               "Size: {width} × {height}\n"
               "Duration: {minutes:02d}:{seconds:05.2f}", frame_count=vs.frame_count, fps=vs.fps,
               width=vs.width, height=vs.height, minutes=minutes, seconds=seconds)
        )

    def ask_result(self):
        folder = QFileDialog.getExistingDirectory(
            self, tr("Select a previously generated output folder")
        )
        if folder:
            self.preview_loaded.emit(folder)
