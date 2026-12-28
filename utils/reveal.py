"""Show a file in the Finder, or its folder on other systems."""

import os
import subprocess
import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

BUTTON_TEXT = "Reveal in Finder" if sys.platform == "darwin" else "Open folder"


def reveal(path):
    if sys.platform == "darwin" and os.path.exists(path):
        subprocess.Popen(["open", "-R", path])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
