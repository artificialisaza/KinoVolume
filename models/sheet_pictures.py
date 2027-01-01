"""Which pictures of a result can stand on a comparison sheet, and how long they last."""

import os
from dataclasses import dataclass

from models import recipe
from models.result import result_kind, result_mode, result_views
from utils.language import language, tr

#: Which way time runs in a picture file
ACROSS, DOWN = "across", "down"

_VOID = (("top", tr("Top side"), DOWN), ("bottom", tr("Bottom side"), DOWN),
         ("left", tr("Left side"), ACROSS), ("right", tr("Right side"), ACROSS),
         ("front", tr("First frame"), None), ("back", tr("Last frame"), None))
_CYLINDER = (("surface", tr("Surface"), DOWN), ("cap_front", tr("First frame"), None),
             ("cap_back", tr("Last frame"), None))


@dataclass(frozen=True)
class Picture:
    """*time* is ``ACROSS``, ``DOWN`` or None for a picture without time along a side."""

    key: str
    name: str
    path: str
    time: str | None = None


@dataclass(frozen=True)
class Lasting:
    """The stretch of film behind a result.  Without a frame rate, *seconds* are None."""

    start: int
    end: int
    skip: int
    fps: float
    backwards: bool

    @property
    def frames(self):
        return self.end - self.start + 1

    @property
    def seconds(self):
        return self.frames / self.fps if self.fps > 0 else None


def pictures_of(result, made=None):
    """All pictures of *result* that exist; *made* is its recipe, which says how a slit lies."""
    kind = result_kind(result)
    if kind is None:
        return []
    faces = result.get("face_paths") or {}
    if kind == "cuboid_void":
        found = [Picture(key, name, faces.get(key), time) for key, name, time in _VOID]
    elif kind == "cylinder":
        found = [Picture(key, name, faces.get(key), time) for key, name, time in _CYLINDER]
    elif kind == "orthogonal":
        found = [Picture("vertical", tr("Standing slit"), result.get("vertical_path"), ACROSS),
                 Picture("horizontal", tr("Lying slit"), result.get("horizontal_path"), DOWN)]
    elif kind == "cuboid_fill":
        found = _frames(result["frames_dir"])
    else:
        found = [Picture("picture", tr("Picture"), result.get("image_path"),
                         _time_of(result, made or {}))]
    return [picture for picture in found if picture.path and os.path.isfile(picture.path)]


def _frames(folder):
    """The first, the middle and the last picture of a filled volume."""
    try:
        names = sorted(name for name in os.listdir(folder)
                       if name.lower().endswith((".png", ".tif", ".tiff")))
    except OSError:
        return []
    if not names:
        return []
    return [Picture(key, text, os.path.join(folder, names[place])) for key, text, place in (
        ("front", tr("First frame"), 0), ("middle", tr("Middle frame"), len(names) // 2),
        ("back", tr("Last frame"), -1))]


def _time_of(result, made):
    mode = result_mode(result)
    if mode == "Slit-tear":
        return ACROSS
    if mode == "Slit-scan":
        return {"Vertical": ACROSS, "Horizontal": DOWN}.get(result.get("mask_type"))
    if mode == "Slice":
        lying = made.get("settings", {}).get("slit_orientation") == "Horizontal"
        return DOWN if lying else ACROSS
    return None  # Rings


def lasting_of(result, made=None):
    """The stretch behind *result*, or None if it doesn't say so."""
    marks = result.get("sampling") or (made or {}).get("range")
    if not marks:
        return None
    start, end, skip = marks["start"], marks["end"], max(1, marks.get("skip", 1))
    made_frames = result.get("frames_processed")
    if made_frames and result.get("sampling_mode") != "Fit to frame size":
        # A damaged film can end before its header says so
        end = min(end, start + made_frames * skip - 1)
    fps = (result.get("source_video") or {}).get("fps") or 0.0
    return Lasting(start, end, skip, fps, bool(marks.get("reversed")))


def recipe_of(folder):
    """The settings a result was made with, or None."""
    from utils.export_metadata import load_export_metadata
    try:
        return recipe.from_metadata(load_export_metadata(folder))
    except (OSError, ValueError):
        return None


def has_3d(result):
    return "3d" in result_views(result)


def details_of(picture, lasting, with_name=False):
    """The small line about a picture: which part of the film, how sampled, which side."""
    parts = []
    if lasting is not None:
        if lasting.fps > 0:
            parts.append(f"{clock(lasting.start / lasting.fps)}–"
                         f"{clock((lasting.end + 1) / lasting.fps)}")
        else:
            parts.append(tr("frames {start}–{end}", start=lasting.start, end=lasting.end))
        parts.append(tr("every {ordinal} frame", ordinal=ordinal(lasting.skip)) if lasting.skip > 1
                     else tr("every frame"))
    if with_name:
        parts.append(picture.name.lower())
    if lasting is not None and lasting.backwards and picture.time:
        parts.append("backwards")
    return " · ".join(parts)


def clock(seconds):
    """1:02:03, or 0:04.2 for a moment inside a second."""
    tenths = round(10 * seconds)
    minutes, tenths = divmod(tenths, 600)
    hours, minutes = divmod(minutes, 60)
    rest = f"{tenths // 10:02d}" + (f".{tenths % 10}" if tenths % 10 else "")
    return f"{hours}:{minutes:02d}:{rest}" if hours else f"{minutes}:{rest}"


def ordinal(number):
    """"2nd"; other languages than English say "of each 2"."""
    if language() != "en":
        return str(number)
    ending = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(
        number % 10, "th")
    return f"{number}{ending}"
