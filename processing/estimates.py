"""How much memory and disk a volume needs, before it is made."""

import math
import os
import shutil

from processing.cuboid_fill_processor import estimate_disk_bytes

_PART = 0.8  # of the free disk that one volume may take


def frames_of(state):
    return max(1, (state.last_frame - state.initial_frame) // state.sampling_rate + 1)


def _area(state):
    """Width and height of what the borders leave."""
    video = state.video_source
    return (video.width - state.cuboid_border_left - state.cuboid_border_right,
            video.height - state.cuboid_border_top - state.cuboid_border_bottom)


def memory_mb(state):
    """Roughly what the run holds in memory; 0 for modes that keep their pictures on disk."""
    video = state.video_source
    if state.current_mode == "Cuboid":
        width, height = _area(state)
        per_frame = (2 * width + 2 * height) * 3
    elif state.current_mode == "Slice":
        side = video.height if state.slit_orientation == "Vertical" else video.width
        per_frame = side * state.slit_width * 3
    else:
        return 0
    return frames_of(state) * per_frame / (1024 * 1024)


def fill_bytes(state):
    """About what a filled volume takes on the disk; film compresses to about 60 %."""
    width, height = _area(state)
    channels = 4 if state.extraction_mode != "none" or state.chroma_enabled else 3
    return int(max(0, width) * max(0, height) * channels * 0.6) * frames_of(state)


def lacks_room(state, folder, measuring=lambda: None):
    """``(needed, free)`` in bytes if a filled volume may not fit on the disk, or None.

    Only a volume that could be too large is measured, by reading some frames; *measuring* is
    called before that.
    """
    if state.current_mode != "Cuboid" or state.cuboid_fill_mode != "Fill":
        return None
    free = free_bytes(folder)
    width, height = _area(state)
    if width < 2 or height < 2 or width * height * 4 * frames_of(state) < _PART * free:
        return None  # fits even without any compression; or fails by itself
    measuring()
    needed = estimate_disk_bytes(state, state.video_source.get_frame)
    return None if needed <= _PART * free else (needed, free)


def free_bytes(folder):
    """The room on the disk of *folder*, which doesn't have to exist yet."""
    while not os.path.isdir(folder) and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    return shutil.disk_usage(folder).free


def rough_bytes(job):
    """About what the pictures of a job take on the disk, without looking at the film."""
    film, settings = job.film, job.recipe["settings"]
    if job.mode == "Cuboid":
        width = film.width - settings.get("cuboid_border_left", 0) - settings.get(
            "cuboid_border_right", 0)
        height = film.height - settings.get("cuboid_border_top", 0) - settings.get(
            "cuboid_border_bottom", 0)
        per_frame = (width * height if settings.get("cuboid_fill_mode") == "Fill"
                     else 2 * (width + height))
    elif job.mode == "Cylinder":
        per_frame = 2 * math.pi * settings.get("cylinder_radius", 0)
    elif job.mode == "Slice":
        per_frame = film.height if settings.get(
            "slit_orientation", "Vertical") == "Vertical" else film.width
        per_frame *= settings.get("slit_width", 1)
        if settings.get("orthogonal_enabled"):
            per_frame += film.width * settings.get("ortho_width", 1)
    elif job.mode == "Slit-scan":
        per_frame = max(film.width, film.height) * settings.get("slitscan_slit_width", 1)
    else:
        return 5_000_000  # one picture whose size has a limit
    return 1.8 * per_frame * job.frames()  # three colours, packed to about 60 %
