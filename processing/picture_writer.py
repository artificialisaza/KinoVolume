"""Saves many pictures at once, without letting them pile up in memory."""

import os
import threading
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

#: Measured on 1080p film: 2-4% larger files than Pillow's own level 6, in two
#: thirds of the time.  Level 1 is a little faster still, but 55-60% larger.
PNG_LEVEL = 3
THREADS = max(1, min(4, (os.cpu_count() or 2) - 1))  # one for the interface


def save_picture(picture, path):
    """Save an array; PNG and TIFF are both lossless."""
    if path.lower().endswith((".tif", ".tiff")):
        options = {"compression": "tiff_lzw"}
    else:
        options = {"compress_level": PNG_LEVEL}
    Image.fromarray(picture).save(path, **options)


class PictureWriter:
    """Use as a context manager; leaving it waits for the last picture.

    An error while saving is raised by the next :meth:`save` or at the end.
    """

    def __init__(self, threads=THREADS):
        self._pool = ThreadPoolExecutor(threads, thread_name_prefix="picture")
        self._room = threading.Semaphore(threads * 2)
        self._error = None

    def __enter__(self):
        return self

    def __exit__(self, error, *_):
        self._pool.shutdown(wait=True)
        if error is None:
            self._raise_error()

    def save(self, picture, path):
        """Queue *picture*, which mustn't change any more; waits if many are queued."""
        self._room.acquire()
        try:
            self._raise_error()
            self._pool.submit(self._write, picture, path)
        except BaseException:
            self._room.release()
            raise

    def _write(self, picture, path):
        try:
            if self._error is None:
                save_picture(picture, path)
        except Exception as error:
            self._error = error
        finally:
            self._room.release()

    def _raise_error(self):
        if self._error is not None:
            raise self._error
