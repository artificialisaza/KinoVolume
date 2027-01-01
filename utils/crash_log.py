"""A local log of crashes and uncaught errors.

Nothing is sent anywhere.  The log holds the time, the versions in use and
where in the code the error happened.  File paths inside error *messages* are
removed, because they usually name the user's video.
"""

import faulthandler
import os
import platform
import re
import sys
import threading
import traceback
from datetime import datetime
from importlib import metadata

from config import APP_NAME, APP_VERSION

LOG_NAME = "crash.log"
MAX_BYTES = 1_000_000
_PACKAGES = ("PySide6", "vtk", "pyvista", "pyvistaqt", "opencv-python", "numpy")

# A path starts the message or follows a space, quote, bracket or "=".
# Names may contain spaces, so everything up to the end of the line goes.
_PATH = re.compile(r"(?:(?<=^)|(?<=[\s'\"(\[=:]))(?:~|[A-Za-z]:)?[\\/][^\s/\\].*", re.MULTILINE)

_file = None  # must stay open: faulthandler writes to it after a hard crash


def log_dir() -> str:
    """Folder that holds the log, following each platform's convention."""
    override = os.environ.get("KINOVOLUME_LOG_DIR")
    if override:
        return override
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Logs", APP_NAME)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        return os.path.join(base, APP_NAME, "Logs")
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(home, ".local", "state")
    return os.path.join(base, APP_NAME)


def redact(message: str) -> str:
    """Remove file paths from an error message."""
    return _PATH.sub("<path>", message)


def install() -> str | None:
    """Start logging.  Returns the log path, or None if it can't be written.

    Logging must never stop the app from starting, so a read-only disk only
    means there is no log.
    """
    global _file
    if _file is not None:
        return _file.name
    path = os.path.join(log_dir(), LOG_NAME)
    try:
        os.makedirs(log_dir(), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
            os.replace(path, path + ".1")
        _file = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        return None

    _file.write(_session_header())
    faulthandler.enable(file=_file, all_threads=True)

    previous_hook, previous_thread_hook = sys.excepthook, threading.excepthook

    def on_exception(kind, value, trace):
        _write(kind, value, trace)
        previous_hook(kind, value, trace)

    def on_thread_exception(args):
        name = args.thread.name if args.thread else "unknown"
        _write(args.exc_type, args.exc_value, args.exc_traceback, thread=name)
        previous_thread_hook(args)

    sys.excepthook = on_exception
    threading.excepthook = on_thread_exception
    return path


def _session_header() -> str:
    versions = []
    for package in _PACKAGES:
        try:
            versions.append(f"{package} {metadata.version(package)}")
        except metadata.PackageNotFoundError:
            continue
    return (
        f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} {APP_NAME} {APP_VERSION}, "
        f"{platform.platform()}, Python {platform.python_version()}, "
        f"{', '.join(versions)}\n"
    )


def _write(kind, value, trace, thread="main"):
    if kind is None or issubclass(kind, KeyboardInterrupt):
        return
    try:
        home = os.path.expanduser("~")
        where = "".join(traceback.format_tb(trace)).replace(home, "~")
        _file.write(
            f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S} uncaught error, thread {thread}\n"
            f"{where}{kind.__name__}: {redact(str(value))}\n"
        )
    except Exception:
        pass  # an error handler must not raise
