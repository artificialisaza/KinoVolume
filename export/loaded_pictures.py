"""The pictures of one result, each read from disk once.  No Qt here."""

import threading

import numpy as np
from PIL import Image


class LoadedPictures:
    """Shared by the previews and the exports of a result, from any thread.

    The arrays are the same objects for everyone, so they can't be written to.
    A new result gets a new set; the old one goes when nobody uses it any more.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._pictures = {}

    def read(self, path):
        """The picture at *path* as an array."""
        with self._lock:  # a second reader waits instead of reading it again
            if path not in self._pictures:
                with Image.open(path) as image:
                    picture = np.array(image)
                picture.flags.writeable = False
                self._pictures[path] = picture
            return self._pictures[path]

    def read_rgb(self, path):
        """The same picture, always with exactly three channels."""
        picture = self.read(path)
        if picture.ndim == 3 and picture.shape[2] == 3:
            return picture
        return np.array(Image.fromarray(picture).convert("RGB"))

    def read_faces(self, result):
        """The faces of a cuboid or cylinder by name."""
        return {name: self.read(path) for name, path in result["face_paths"].items()}
