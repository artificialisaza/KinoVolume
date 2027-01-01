"""Result folders that nobody decided to keep yet.

A result is written to its final place at once.  A small file in its folder says that it
wasn't saved; saving removes that file, so no path ever changes, and after a crash the next
start can tell which folders were still open.  Only marked folders can be thrown away.
"""

import json
import logging
import os

from PySide6.QtCore import QFile

logger = logging.getLogger(__name__)

MARK = ".not-saved"


def mark(folder):
    """Say that *folder* was made by the app for one result that isn't saved."""
    try:
        with open(os.path.join(folder, MARK), "w", encoding="utf-8") as file:
            json.dump({"process": os.getpid()}, file)
    except OSError:
        logger.warning("Could not mark %s", folder)  # then it simply counts as saved


def is_marked(folder):
    return bool(folder) and os.path.isfile(os.path.join(folder, MARK))


def keep(folder):
    """The user wants this result."""
    try:
        os.remove(os.path.join(folder, MARK))
    except FileNotFoundError:
        pass


def in_use(folder):
    """Whether another window of the app, still running, has this folder open."""
    try:
        with open(os.path.join(folder, MARK), encoding="utf-8") as file:
            process = int(json.load(file)["process"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return process != os.getpid() and _runs(process)


def left_behind(base):
    """Marked folders in *base* whose app is gone, the oldest first."""
    try:
        with os.scandir(base) as entries:
            folders = [entry.path for entry in entries
                       if entry.is_dir(follow_symlinks=False) and is_marked(entry.path)]
    except OSError:
        return []
    return sorted((folder for folder in folders if not in_use(folder)), key=os.path.getmtime)


def throw_away(folder):
    """Move a marked folder to the Trash.  Returns whether it is gone from its place."""
    if not is_marked(folder):
        return not os.path.exists(folder)
    if in_use(folder):
        return False
    moved = _to_trash(folder)
    if not moved:
        logger.warning("Could not move %s to the Trash", folder)
    return moved


def size_of(folder):
    """The bytes of all files in *folder*."""
    total = 0
    for place, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.lstat(os.path.join(place, name)).st_size
            except OSError:
                pass
    return total


def _to_trash(folder):
    return bool(QFile.moveToTrash(folder)[0])


def _runs(process):
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True  # it exists and belongs to someone else
    return True
