"""Where pictures and videos of the views go, and how they are called."""

import os
import re
from datetime import datetime

from utils import preferences

FOLDER = "Captures"


def default_output():
    """The output folder of someone who never chose one."""
    return os.path.join(os.path.expanduser("~"), "Desktop", "KinoVolume")


def captures_dir(output_dir):
    """One folder for all modes, beside the results and never inside one.

    Or the folder that was chosen in the settings, as long as it is there: a disk can be away.
    """
    own = preferences.get("captures_folder")
    if own and os.path.isdir(own):
        return own
    return os.path.join(output_dir or default_output(), FOLDER)


def captures_name():
    """What the folder of :func:`captures_dir` is called, for messages."""
    return os.path.basename(captures_dir("")) or FOLDER


def capture_name(result):
    """The film and the mode of *result*, to begin the names of its captures with."""
    from models.result import result_mode

    film = (result or {}).get("video_name") or ""
    mode = (result_mode(result) or "").lower()
    return "_".join(part for part in (film, mode) if part)


def clean_name(name):
    """*name* without anything that a disk refuses in the name of a file."""
    return " ".join(re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", name or "").split()).strip(" .")


def capture_path(folder, name, what, extension):
    """A free path such as ``Captures/film_cuboid_3d_20260102_101500.png``.

    Makes the folder if needed.
    """
    os.makedirs(folder, exist_ok=True)
    name = clean_name(name)[:80].strip()
    stem = "_".join(part for part in (
        name, what, datetime.now().strftime("%Y%m%d_%H%M%S")) if part)
    path, number = os.path.join(folder, f"{stem}.{extension}"), 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{stem}_{number}.{extension}")
        number += 1
    return path
