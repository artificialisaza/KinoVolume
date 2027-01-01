"""The list of fonts that matplotlib makes before it can draw its first letter.

It looks at every font of the computer, which takes up to a quarter of a minute.  It keeps the
list, but the packaged app gives it another folder at every start, so there it would be made
again each time.
"""

import os
import sys
import threading
from pathlib import Path

FOLDER = "~/.cache/kinovolume/charts"


def keep_the_list():
    """In the packaged app, before matplotlib is imported: one folder for all starts."""
    if not getattr(sys, "frozen", False):
        return
    folder = Path(FOLDER).expanduser()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return                          # then the list is made at every start
    os.environ["MPLCONFIGDIR"] = str(folder)


_reader = None


def are_listed():
    """Whether a chart can be drawn at once."""
    if _reader is not None:
        return not _reader.is_alive()   # also after a failure, which drawing then reports
    if "matplotlib.font_manager" in sys.modules:
        return True
    import matplotlib
    return any(Path(matplotlib.get_cachedir()).glob("fontlist-*.json"))


def read():
    """Make the list in the background, once."""
    global _reader
    if _reader is None:
        _reader = threading.Thread(target=_read, name="fonts", daemon=True)
        _reader.start()


def _read():
    import matplotlib.font_manager      # noqa: F401  (making the list is what importing does)
