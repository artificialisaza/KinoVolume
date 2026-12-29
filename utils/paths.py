"""Where the files are that come with the program."""

import os
import sys


def resource_path(*parts):
    """A file or folder of ``resources``, also in the packaged app."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "resources", *parts)
