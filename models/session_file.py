"""A session as a file: which film, which settings, which results.  A list, not a copy."""

import json
import os
import time

from config import APP_VERSION
from utils import settings
from utils.find_video import describe_video
from utils.language import tr

SUFFIX = ".kinovolume"
_FORMAT = 1
VIEWS = ("frame", "2d", "3d", "lab")


def describe(state):
    """The part about the film; None without one."""
    film = state.video_source
    return describe_video(film) if film is not None else None


def write(path, document):
    """Save *document* and add where everything is, seen from the file.  Raises OSError."""
    folder = os.path.dirname(os.path.abspath(path))
    document = {
        "kinovolume_session": _FORMAT, "app_version": APP_VERSION,
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        **document,
        "film": _placed(document.get("film"), folder),
        "lab": _placed(document.get("lab"), folder),
        "results": [_placed(entry, folder) for entry in document.get("results", [])],
    }
    partial = path + ".partial"
    with open(partial, "w", encoding="utf-8") as file:
        json.dump(document, file, indent=2, ensure_ascii=False)
    os.replace(partial, path)


def read(path):
    """The document in *path*, with paths that exist here where that is possible.

    Raises ValueError with a sentence for the user.
    """
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
    except OSError as error:
        raise ValueError(tr("The file can't be read: {strerror}.",
                            strerror=error.strerror)) from error
    except ValueError as error:
        raise ValueError(tr("This isn't a session of KinoVolume, or it is damaged.")) from error
    number = document.get("kinovolume_session") if isinstance(document, dict) else None
    if not isinstance(number, int):
        raise ValueError(tr("This isn't a session of KinoVolume."))
    if number > _FORMAT:
        raise ValueError(tr("This session was saved by a newer version of KinoVolume."))
    folder = os.path.dirname(os.path.abspath(path))
    film, lab = _entry(document.get("film")), _entry(document.get("lab"))
    results, session = document.get("results"), document.get("session")
    return {
        "film": _found(film, folder), "lab": _found(lab, folder),
        "results": [_found(entry, folder) for entry in
                    (results if isinstance(results, list) else []) if _entry(entry)],
        "recipe": document.get("recipe"),
        "frame": document.get("frame") if isinstance(document.get("frame"), int) else 0,
        "view": document.get("view") if document.get("view") in VIEWS else "frame",
        "open": document.get("open") if isinstance(document.get("open"), str) else None,
        "session": session if isinstance(session, str) and os.path.isfile(session) else None,
    }


def _entry(value):
    return value if isinstance(value, dict) else None


def _placed(entry, folder):
    """*entry* with its path as seen from *folder*, if both are on one disk."""
    if not entry or not entry.get("path"):
        return entry
    try:
        return {**entry, "relative": os.path.relpath(entry["path"], folder)}
    except ValueError:
        return entry


def _found(entry, folder):
    """*entry* with the path that exists: the one it had, or the same place beside the file."""
    if entry is None:
        return None
    path, relative = entry.get("path"), entry.get("relative")
    if isinstance(path, str) and os.path.exists(path):
        return {**entry, "path": path}
    if isinstance(relative, str):
        moved = os.path.normpath(os.path.join(folder, relative))
        if os.path.exists(moved):
            return {**entry, "path": moved}
    return {**entry, "path": path if isinstance(path, str) else ""}


def last_path():
    """Where the state of the last time is kept when it has no file of its own."""
    return os.path.join(os.path.dirname(settings.SETTINGS_FILE), ".kinovolume_last")
