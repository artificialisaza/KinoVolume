"""What a finished result *is*, independent of what the sidebar shows now.

A result dict is produced by a processor or rebuilt from a saved folder.  The
preview, the exports and the buttons must all depend on the mode that made it:
the user is free to select another mode while an older result is open.
"""

import os

from utils.language import tr

RESULT_MODE_KEY = "result_mode"

PLANAR_CUT = "Planar cut (3D)"

# Which views each kind of result offers.
_VIEWS = {
    "cuboid_void": frozenset({"2d", "3d", "pdf"}),
    "cuboid_fill": frozenset({"3d"}),
    "cylinder": frozenset({"2d", "3d", "pdf"}),
    "orthogonal": frozenset({"2d", "3d"}),
    "slittear": frozenset({"2d", "3d"}),
    "slitscan_planar": frozenset({"2d", "3d"}),
    "image": frozenset({"2d"}),
}

# As the kinds are called in "What to Make"; the others are called like their mode
KIND_NAMES = {"cuboid_void": tr("Cuboid Void"), "cuboid_fill": tr("Cuboid Fill"),
              "orthogonal": tr("Slices, crossed")}


def tag_result(result, mode):
    """Return a copy of *result* that remembers which mode produced it."""
    return {**result, RESULT_MODE_KEY: mode}


def sampling_of(state, mode):
    """Which frames of the film a new result was made from; ``end`` is the last one."""
    reverse = {"Slice": "slice", "Rings": "rings", "Slit-scan": "slitscan"}.get(mode)
    return {"start": int(state.initial_frame), "end": int(state.last_frame),
            "skip": max(1, int(state.sampling_rate)),
            "reversed": bool(reverse and getattr(state, f"{reverse}_reverse_time", False))}


def result_kind(result):
    """Classify a result by its contents; ``None`` if there is nothing to show."""
    if not result:
        return None
    if result.get("orthogonal"):
        return "orthogonal"
    if result.get("fill_mode") and result.get("frames_dir"):
        return "cuboid_fill"
    faces = result.get("face_paths") or {}
    if "surface" in faces:
        return "cylinder"
    if "front" in faces:
        return "cuboid_void"
    if not result.get("image_path"):
        return None
    if result.get("rasterized_lines"):
        return "slittear"
    if result.get("sampling_mode") == PLANAR_CUT:
        return "slitscan_planar"
    return "image"


def result_mode(result):
    """The mode that made *result*: its tag, or the best guess without one."""
    if not result:
        return None
    if result.get(RESULT_MODE_KEY):
        return result[RESULT_MODE_KEY]
    by_kind = {
        "orthogonal": "Slice",
        "cuboid_fill": "Cuboid",
        "cuboid_void": "Cuboid",
        "cylinder": "Cylinder",
        "slittear": "Slit-tear",
        "slitscan_planar": "Slit-scan",
    }
    kind = result_kind(result)
    if kind == "image" and result.get("sampling_mode"):
        return "Slit-scan"
    return by_kind.get(kind)


def result_views(result):
    """The views a result supports: any of ``"2d"``, ``"3d"`` and ``"pdf"``."""
    return _VIEWS.get(result_kind(result), frozenset())


def picture_of(result):
    """The path of one picture that shows what *result* looks like, or None."""
    kind = result_kind(result)
    if kind == "cuboid_fill":
        folder = result["frames_dir"]
        try:
            names = sorted(name for name in os.listdir(folder)
                           if name.lower().endswith((".png", ".tif", ".tiff")))
        except OSError:
            return None
        return os.path.join(folder, names[0]) if names else None
    faces = result.get("face_paths") or {} if result else {}
    return {None: None, "cuboid_void": faces.get("front"), "cylinder": faces.get("surface"),
            "orthogonal": (result or {}).get("vertical_path"),
            }.get(kind, (result or {}).get("image_path"))


def scene_id(result):
    """Identify the scene, so view settings survive a redraw but not a new result."""
    source = result.get("output_dir") or result.get("image_path") or id(result)
    return result_kind(result), source
