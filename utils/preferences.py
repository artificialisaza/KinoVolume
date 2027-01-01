"""What people choose once for the whole app, with what it is until they do.

Each one is kept under its name in the settings file.  A value that isn't one of those that make
sense counts as not chosen, so a damaged file or one of a later version does no harm.
``ui/preferences_window.py`` shows them and ``ui/preferences_desk.py`` carries them out.
"""

import os
from dataclasses import dataclass
from typing import Callable

from utils import language, settings

#: Names for ``at_start``
START_PAGE, GO_ON = "page", "go on"
#: Names for ``capture_size``, the pictures of the camera button in the 3D view
SCREEN, LARGE = "screen", "4k"

VIDEO_SIZES = ("1920x1080", "3840x2160", "1080x1080", "1080x1920")
VIDEO_RATES = (24, 25, 30, 60)
#: Megabytes of pictures that a filled volume may keep
FILL_MEMORY = (750, 1500, 3000, 6000, 12000)


@dataclass(frozen=True)
class Preference:
    """*usual* until somebody chooses; *fits* says whether a value makes sense."""

    usual: object
    fits: Callable

    def cleaned(self, value):
        return value if type(value) is type(self.usual) and self.fits(value) else self.usual


def _one_of(*values, usual=None):
    return Preference(values[0] if usual is None else usual, lambda value: value in values)


def _yes_or_no(usual):
    return Preference(usual, lambda value: True)


def _is_look(value):
    """Nothing, a look that comes with the app, or one of the user's."""
    return value == "" or value.startswith(("app:", "own:"))


PREFERENCES = {
    # General. "" for the language: that of the computer, if it was chosen
    language.SETTING: _one_of("en", "", *language.LANGUAGES),
    "at_start": _one_of(START_PAGE, GO_ON),
    # Saving
    "captures_folder": Preference("", lambda value: True),    # "": beside the results
    "unsaved_results": _one_of("close", "next", "keep"),
    "image_format": _one_of("png", "tiff"),
    "mesh_format": _one_of("glTF/GLB", "OBJ (Wavefront)"),
    "paper": _one_of("A4", "A3", "Letter", "Legal", "Tabloid"),
    "include_video_path": _yes_or_no(True),
    # 3D view
    "start_look": Preference("", _is_look),
    "same_look": _yes_or_no(False),
    "preview_quality": _one_of("High", "Low", "Medium", "Ultra", "Full"),
    "capture_size": _one_of(SCREEN, LARGE),
    "zoom_speed": Preference(1.0, lambda value: 0.1 <= value <= 4.0),
    "invert_zoom": _yes_or_no(False),
    "scroll_zooms": _yes_or_no(False),
    "fill_memory": _one_of(*FILL_MEMORY, usual=1500),
    # Video
    "video_size": _one_of(*VIDEO_SIZES),
    "video_rate": _one_of(*VIDEO_RATES, usual=25),
    "video_kind": _one_of("MP4 video", "PNG frames", "PNG frames, transparent background",
                          "ProRes 4444 video, transparent background"),
    # Lab
    "analyse_new_films": _yes_or_no(False),
}

#: What "as at the beginning" leaves alone: it would surprise more than it helps
KEPT = (language.SETTING, "captures_folder")


def get(name):
    """The chosen value, or the usual one."""
    preference = PREFERENCES[name]
    value = settings.load_setting(name, preference.usual)
    if type(preference.usual) is float and type(value) is int:
        value = float(value)
    return preference.cleaned(value)


def put(name, value):
    settings.save_setting(name, PREFERENCES[name].cleaned(value))


def reset():
    """Everything as at the beginning, but for :data:`KEPT`."""
    for name, preference in PREFERENCES.items():
        if name not in KEPT and get(name) != preference.usual:
            put(name, preference.usual)


def is_usual():
    return all(get(name) == preference.usual for name, preference in PREFERENCES.items()
               if name not in KEPT)


def memory_choices():
    """The amounts for ``fill_memory`` that leave this computer half of its memory."""
    try:
        there = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1e6
    except (AttributeError, OSError, ValueError):
        return FILL_MEMORY
    return tuple(amount for amount in FILL_MEMORY if amount <= max(1500, there / 2))
