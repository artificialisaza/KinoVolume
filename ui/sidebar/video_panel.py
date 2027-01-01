"""The film that is open, and the ways to another."""

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QMenu, QMessageBox, QToolButton

from config import SUPPORTED_VIDEO_FORMATS
from models.video_source import VideoSource
from ui import icons
from ui.widgets.section import Section
from ui.widgets.short_label import ShortLabel
from utils.language import tr


class VideoPanel(Section):
    """The name of the film, its facts in one line, and a button for another one."""

    video_loaded = Signal(object)
    preview_loaded = Signal(str)  # folder path

    def __init__(self, parent=None):
        super().__init__(tr("Film"), parent=parent)
        self.body.setSpacing(3)
        self.open_button = QToolButton()
        self.open_button.setObjectName("viewTool")
        self.open_button.setText(tr("Open Film…"))
        self.open_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        icons.put(self.open_button, "folder", 15)
        self.open_button.clicked.connect(self.ask_open)
        self.add_to_head(self.open_button)

        # Filled by ui/session_desk.py
        self.more_button = QToolButton()
        self.more_button.setObjectName("viewTool")
        icons.put(self.more_button, "more", 15)
        self.more_button.setToolTip(tr("Open a result or a session, or go back to a recent film"))
        self.more_button.setAccessibleName(tr("More to open"))
        self.more_button.setPopupMode(QToolButton.InstantPopup)
        self.more_menu = QMenu(self)
        self.more_button.setMenu(self.more_menu)
        self.add_to_head(self.more_button)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.file_label = ShortLabel(tr("No film is open"), cut=Qt.ElideMiddle)
        self.file_label.setObjectName("filmName")
        row.addWidget(self.file_label, 1)
        self.body.addLayout(row)
        self.info_label = QLabel(tr("Open one, or drop it on the window."))
        self.info_label.setObjectName("infoLabel")
        self.info_label.setWordWrap(True)
        self.body.addWidget(self.info_label)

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
        self.file_label.setText(os.path.basename(vs.file_path))
        self.file_label.setToolTip(vs.file_path)
        minutes, seconds = divmod(vs.duration_seconds, 60)
        self.info_label.setText(
            tr("{width} × {height}  ·  {fps:.4g} fps  ·  {minutes}:{seconds:02d} min  ·  "
               "{frame_count} frames", width=vs.width, height=vs.height, fps=vs.fps,
               minutes=int(minutes), seconds=int(seconds), frame_count=vs.frame_count))
        self.info_label.setToolTip(
            tr("Frames: {frame_count}\n"
               "FPS: {fps:.2f}\n"
               "Size: {width} × {height}\n"
               "Duration: {minutes:02d}:{seconds:05.2f}", frame_count=vs.frame_count, fps=vs.fps,
               width=vs.width, height=vs.height, minutes=int(minutes), seconds=seconds)
        )

    def ask_result(self):
        folder = QFileDialog.getExistingDirectory(
            self, tr("Select a previously generated output folder")
        )
        if folder:
            self.preview_loaded.emit(folder)
