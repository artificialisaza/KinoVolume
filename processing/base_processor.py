import logging
import os
import tempfile

import numpy as np
from PySide6.QtCore import QThread, Signal

from utils import unsaved

logger = logging.getLogger(__name__)


class BaseProcessor(QThread):
    """Abstract base for all video processors.

    Subclasses implement run(), emit progress/finished/error, and call
    :meth:`cleanup` in a ``finally``.

    Thread safety
    -------------
    Each processor creates its own :class:`~models.video_source.VideoSource`
    clone on construction so it never shares a ``cv2.VideoCapture`` with the
    main UI thread.  The clone is closed when :meth:`run` finishes (via
    :meth:`cleanup`), even on errors or cancellation.
    """

    progress = Signal(int, int)   # (current_count, total_count)
    finished = Signal(dict)       # result dict with paths, dimensions, etc.
    error = Signal(str)           # error message
    cancelled = Signal()          # emitted when cancel completes

    #: Set if the output folder was made for this run: it goes again when the
    #: run is cancelled or fails before anything is in it.
    remove_empty_folder = False

    def __init__(self, project_state, output_dir, parent=None):
        super().__init__(parent)
        self._state = project_state
        self._output_dir = output_dir
        self._cancelled = False
        self._temporary = []
        self._folders = []
        # Create a thread-safe clone of the video source so the processor
        # thread never shares a cv2.VideoCapture with the main UI thread.
        self._video = None
        if project_state is not None and project_state.video_source is not None:
            self._video = project_state.video_source.clone()

    def cancel(self):
        self._cancelled = True

    def is_cancelled(self):
        return self._cancelled

    def make_folder(self, name):
        """Create a folder inside the output; an empty one is removed at the end."""
        path = os.path.join(self._output_dir, name)
        os.makedirs(path, exist_ok=True)
        self._folders.append(path)
        return path

    def temporary_array(self, shape):
        """A picture array kept on disk, for sizes that memory can't hold."""
        handle, path = tempfile.mkstemp(dir=self._output_dir, suffix=".dat")
        os.close(handle)
        self._temporary.append(path)
        return np.memmap(path, dtype=np.uint8, mode="w+", shape=shape)

    def cleanup(self):
        """Release what the run used (called automatically after run)."""
        if self._video is not None:
            self._video.close()
            self._video = None
        for path in self._temporary:
            try:
                os.remove(path)
            except OSError:
                logger.warning("Could not remove %s", path)
        self._temporary = []
        folders = self._folders + [self._output_dir] * bool(self.remove_empty_folder)
        if self.remove_empty_folder and os.path.isdir(self._output_dir) and os.listdir(
                self._output_dir) == [unsaved.MARK]:
            unsaved.keep(self._output_dir)  # nothing is there to decide about
        for folder in folders:
            try:
                os.rmdir(folder)  # only works if there is nothing in it
            except OSError:
                pass
        self._folders = []
