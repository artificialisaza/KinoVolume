"""Opening KinoVolume once more, for choices that only count from the start."""

import os
import sys
from pathlib import Path

from PySide6.QtCore import QProcess

#: Said to the new one: go on with what was open here
GO_ON = "--go-on"
_ROOT = Path(__file__).resolve().parent.parent


def command(go_on):
    """``(program, arguments)`` that open the app again, as it was opened now."""
    said = [GO_ON] if go_on else []
    if not getattr(sys, "frozen", False):
        return sys.executable, [str(_ROOT / "main.py"), *said]
    program = Path(sys.executable)
    bundle = next((folder for folder in program.parents if folder.suffix == ".app"), None)
    if sys.platform == "darwin" and bundle is not None:
        # As from the Finder, so that it comes to the front with its own icon
        return "/usr/bin/open", ["-n", str(bundle), "--args", *said]
    return str(program), said


def start_again(go_on):
    """Open the app in a process of its own; this one is about to end."""
    os.environ.pop("KINOVOLUME_LANGUAGE", None)     # else the choice wouldn't count
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    program, arguments = command(go_on)
    return QProcess.startDetached(program, arguments, os.getcwd())[0]
