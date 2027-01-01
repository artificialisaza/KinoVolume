"""All settings as one plain dictionary, for undo, presets, sessions and many films.

A recipe looks like this::

    {"version": 1, "mode": "Slice", "size": [640, 480],
     "range": {"start": 0, "end": 900, "skip": 1}, "settings": {"slit_width": 2, ...}}

The names of the settings are those in :class:`~models.project_state.ProjectState`.  They are
part of saved files, so renaming one needs a new ``VERSION`` and a translation in :func:`clean`.
"""

from dataclasses import dataclass

from utils.language import tr

VERSION = 1
SMALLEST = 10  # px that borders leave of the frame


@dataclass(frozen=True)
class Field:
    """One setting: what it may be, and what a person calls it."""

    # "x", "y", "place" (of a slit), "radius", "area", (least, most), a tuple of words, "flag", ...
    kind: object
    label: str


_FLAG = "flag"
_SLIT = tr("Slit position")
_BORDERS = tr("Mask borders")
_CENTRE = tr("Centre")

FIELDS = {
    "Cuboid": {
        "cuboid_border_left": Field("x", _BORDERS),
        "cuboid_border_right": Field("x", _BORDERS),
        "cuboid_border_top": Field("y", _BORDERS),
        "cuboid_border_bottom": Field("y", _BORDERS),
        "cuboid_fill_mode": Field(("Void", "Fill"), tr("Kind")),
        "cuboid_preview_enabled": Field(_FLAG, tr("3D preview")),
        "fill_count": Field((0, 1_000_000), tr("Planes")),
        "fill_spacing": Field((0.1, 20.0), tr("Spacing")),
        "fill_lock_length": Field(_FLAG, tr("Keep length")),
        "extraction_mode": Field(("none", "chroma", "edge_detect", "ai_segment"), tr("Extraction")),
        "chroma_color": Field("colour", tr("Chroma colour")),
        "chroma_tolerance": Field((0.0, 1.0), tr("Chroma tolerance")),
        "chroma_fade": Field((0.0, 1.0), tr("Chroma fade")),
        "edge_canny_low": Field((1, 255), tr("Edge detection")),
        "edge_canny_high": Field((1, 255), tr("Edge detection")),
        "edge_dilate": Field((0, 10), tr("Edge detection")),
        "edge_min_area": Field("area", tr("Edge detection")),
        "ai_model": Field(("u2netp", "u2net"), tr("AI model")),
        "ai_confidence": Field((0.01, 0.99), tr("AI confidence")),
        "extraction_prompt_point": Field("point", tr("Selected object")),
        "extraction_invert": Field(_FLAG, tr("Invert mask")),
    },
    "Cylinder": {
        "cylinder_center_x": Field("x", _CENTRE),
        "cylinder_center_y": Field("y", _CENTRE),
        "cylinder_radius": Field("radius", tr("Radius")),
        "cylinder_preview_quality": Field(
            ("High", "Medium", "Low", "Ultra", "Full", "No preview"), tr("3D preview")),
    },
    "Rings": {
        "rings_center_x": Field("x", _CENTRE),
        "rings_center_y": Field("y", _CENTRE),
        "rings_sampling_mode": Field(
            ("All frames (scaled)", "Equal-area", "Fit to frame size"), tr("Sampling")),
        "rings_max_output": Field((256, 32768), tr("Largest picture")),
        "rings_reverse_time": Field(_FLAG, tr("Reverse time")),
    },
    "Slice": {
        "slit_orientation": Field(("Vertical", "Horizontal"), tr("Orientation")),
        "orthogonal_enabled": Field(_FLAG, tr("Orthogonal slices")),
        "slit_width": Field((1, 99999), tr("Slit width")),
        "slit_position": Field("place", _SLIT),
        "slice_reverse_time": Field(_FLAG, tr("Reverse time")),
        "ortho_width": Field((1, 99999), tr("Slit width")),
        "ortho_position": Field("place", _SLIT),
    },
    "Slit-scan": {
        "slitscan_mask_type": Field(("Vertical", "Horizontal"), tr("Mask type")),
        "slitscan_sampling_mode": Field(
            ("Planar cut (3D)", "All frames", "Fit to frame size"), tr("Sampling")),
        "slitscan_scan_direction": Field(("L→R", "R→L", "T→B", "B→T"), tr("Scan direction")),
        "slitscan_slit_width": Field((1, 99999), tr("Slit width")),
        "slitscan_border_left": Field("x", _BORDERS),
        "slitscan_border_right": Field("x", _BORDERS),
        "slitscan_border_top": Field("y", _BORDERS),
        "slitscan_border_bottom": Field("y", _BORDERS),
        "slitscan_reverse_time": Field(_FLAG, tr("Reverse time")),
        "slitscan_plane_position": Field("plane", _SLIT),
    },
    "Slit-tear": {
        "slittear_lines": Field("lines", tr("Drawn lines")),
        "slittear_line_width": Field((1, 10), tr("Line width")),
    },
}
# For every mode
_FORMATS = {
    "image_format": Field(("png", "tiff"), tr("Image format")),
    "mesh_format": Field(("glTF/GLB", "OBJ (Wavefront)"), tr("3D format")),
}
_FIELD = {name: field for fields in (*FIELDS.values(), _FORMATS)
          for name, field in fields.items()}

# Names in the metadata.json of results made before recipes: old name to new
_OLD_NAMES = {
    "Cuboid": {"border_left": "cuboid_border_left", "border_right": "cuboid_border_right",
               "border_top": "cuboid_border_top", "border_bottom": "cuboid_border_bottom",
               "fill_mode": "cuboid_fill_mode", "preview_enabled": "cuboid_preview_enabled",
               "extraction_mode": "extraction_mode", "fill_count": "fill_count",
               "fill_spacing": "fill_spacing", "fill_lock_length": "fill_lock_length"},
    "Cylinder": {"center_x": "cylinder_center_x", "center_y": "cylinder_center_y",
                 "radius": "cylinder_radius", "preview_quality": "cylinder_preview_quality"},
    "Rings": {"center_x": "rings_center_x", "center_y": "rings_center_y",
              "sampling_mode": "rings_sampling_mode", "max_output": "rings_max_output",
              "reverse_time": "rings_reverse_time"},
    "Slice": {"slit_position": "slit_position", "slit_width": "slit_width",
              "slit_orientation": "slit_orientation", "orthogonal_enabled": "orthogonal_enabled",
              "ortho_position": "ortho_position", "ortho_width": "ortho_width",
              "reverse_time": "slice_reverse_time"},
    "Slit-scan": {"mask_type": "slitscan_mask_type", "slit_width": "slitscan_slit_width",
                  "border_left": "slitscan_border_left", "border_right": "slitscan_border_right",
                  "border_top": "slitscan_border_top", "border_bottom": "slitscan_border_bottom",
                  "sampling_mode": "slitscan_sampling_mode",
                  "scan_direction": "slitscan_scan_direction",
                  "reverse_time": "slitscan_reverse_time",
                  "plane_position": "slitscan_plane_position"},
    "Slit-tear": {"lines": "slittear_lines", "line_width": "slittear_line_width"},
}


def take(state):
    """The settings of *state* as they are now, for every mode."""
    film = state.video_source
    return {
        "version": VERSION,
        "mode": state.current_mode,
        "size": [int(film.width), int(film.height)] if film is not None else None,
        "range": {"start": int(state.initial_frame), "end": int(state.last_frame),
                  "skip": int(state.sampling_rate)},
        "settings": {name: _plain(getattr(state, name)) for name in _FIELD},
    }


def only(recipe, mode):
    """The part about one mode, without the marked stretch: what a preset is."""
    names = FIELDS[mode]
    return {
        "version": VERSION, "mode": mode, "size": recipe.get("size"),
        "skip": recipe.get("range", {}).get("skip", recipe.get("skip", 1)),
        "settings": {name: value for name, value in recipe.get("settings", {}).items()
                     if name in names},
    }


def from_metadata(meta):
    """The recipe of a finished result, also of one made before there were recipes."""
    if isinstance(meta.get("recipe"), dict):
        return meta["recipe"]
    snapshot = meta.get("state_snapshot") or {}
    mode = meta.get("mode") or snapshot.get("mode")
    names = _OLD_NAMES.get(mode)
    if names is None:
        return None
    film = meta.get("source_video") or {}
    size = [film.get("width"), film.get("height")]
    return {
        "version": VERSION, "mode": mode, "size": size if all(size) else None,
        "range": dict(meta.get("sampling") or {}),
        "settings": {names[old]: value for old, value in
                     (snapshot.get("mode_settings") or {}).items() if old in names},
    }


def clean(recipe):
    """A copy with only what can be used: known names and values of the right kind.

    Raises ValueError if *recipe* isn't one, or comes from a newer version of the app.
    """
    if not isinstance(recipe, dict) or not isinstance(recipe.get("settings"), dict):
        raise ValueError(tr("These aren't settings of KinoVolume."))
    if not isinstance(recipe.get("version"), int) or recipe["version"] > VERSION:
        raise ValueError(tr("These settings come from a newer version of KinoVolume."))
    found = {}
    for name, value in recipe["settings"].items():
        field = _FIELD.get(name) if isinstance(name, str) else None
        value = _allowed(field.kind, value) if field is not None else None
        if value is not None or (name == "extraction_prompt_point"
                                 and recipe["settings"][name] is None):
            found[name] = value
    size = recipe.get("size")
    result = {"version": VERSION, "settings": found,
              "mode": recipe.get("mode") if recipe.get("mode") in FIELDS else None,
              "size": [int(side) for side in size] if _is_size(size) else None}
    marks = recipe.get("range")
    if isinstance(marks, dict) and all(_is_whole(marks.get(key)) for key in ("start", "end")):
        skip = marks.get("skip")
        result["range"] = {"start": int(marks["start"]), "end": int(marks["end"]),
                           "skip": max(1, int(skip)) if _is_whole(skip) else 1}
    elif _is_whole(recipe.get("skip")):
        result["skip"] = max(1, int(recipe["skip"]))
    return result


def fit(recipe, width, height, frame_count=None):
    """A clean recipe for a film of this size.  Places keep their part of the frame.

    Widths of slits stay as they are: they say how many columns a frame gives.
    """
    recipe = clean(recipe)
    old_width, old_height = recipe["size"] or (width, height)
    across, down = width / old_width, height / old_height
    round_part = min(width, height) / min(old_width, old_height)
    settings = recipe["settings"]
    pair = settings.get("orthogonal_enabled", False)  # its first slit is always vertical
    factors = {
        "x": across, "y": down, "radius": round_part, "area": across * down,
        "plane": across if settings.get("slitscan_mask_type", "Vertical") == "Vertical" else down,
    }
    for name, value in settings.items():
        kind = _FIELD[name].kind
        if isinstance(kind, str) and kind in factors:
            settings[name] = round(value * factors[kind])
        elif kind == "point" and value is not None:
            settings[name] = (_inside(value[0] * across, width), _inside(value[1] * down, height))
        elif kind == "lines":
            settings[name] = [[(_inside(x * across, width), _inside(y * down, height))
                               for x, y in line] for line in value]
    upright = pair or settings.get("slit_orientation", "Vertical") == "Vertical"
    for name, slit, factor in (("slit_position", "slit_width", across if upright else down),
                               ("ortho_position", "ortho_width", down)):
        if name in settings:  # the middle of the slit keeps its place
            half = settings.get(slit, 1) / 2
            settings[name] = max(0, int((settings[name] + half) * factor - half + 1e-6))
    _keep_inside(settings, width, height)
    recipe["size"] = [width, height]
    marks = recipe.get("range")
    if marks is not None and frame_count:
        last = max(0, frame_count - 1)
        start = min(max(0, marks["start"]), max(0, last - 1))
        marks["start"], marks["end"] = start, min(max(start + 1, marks["end"]), last)
    return recipe


def put(recipe, state):
    """Give *state* the settings.  The marked stretch and the mode are for the caller."""
    for name, value in recipe["settings"].items():
        setattr(state, name, value)
    state.chroma_enabled = state.extraction_mode == "chroma"


def changes(old, new):
    """What a person would say has changed from one recipe to the other."""
    names = [name for name in _FIELD
             if old["settings"].get(name) != new["settings"].get(name)]
    said = list(dict.fromkeys(_FIELD[name].label for name in names))
    before, after = old.get("range"), new.get("range")
    if before != after and before and after:
        if (before["start"], before["end"]) != (after["start"], after["end"]):
            said.append(tr("Marks"))
        if before["skip"] != after["skip"]:
            said.append(tr("Skip"))
    if old.get("mode") != new.get("mode"):
        said.append(tr("Kind"))
    return list(dict.fromkeys(said))


# --- values ---------------------------------------------------------------------------------

def _plain(value):
    """Lists instead of tuples, as they come back from a file."""
    if isinstance(value, (list, tuple)):
        return [_plain(part) for part in value]
    return value


def _is_whole(value):
    return _is_number(value) and value == int(value)


def _is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and abs(value) < 1e12)  # neither infinite nor "not a number"


def _is_size(size):
    return (isinstance(size, (list, tuple)) and len(size) == 2
            and all(_is_number(side) and side >= 1 for side in size))


def _is_point(value):
    return (isinstance(value, (list, tuple)) and len(value) == 2
            and all(_is_number(part) for part in value))


def _allowed(kind, value):
    """*value* as the app uses it, or None if it can't be that."""
    if kind == _FLAG:
        return value if isinstance(value, bool) else None
    if kind == "colour":
        fine = (isinstance(value, (list, tuple)) and len(value) == 3
                and all(_is_number(part) and 0 <= part <= 255 for part in value))
        return tuple(int(part) for part in value) if fine else None
    if kind == "point":
        return (int(value[0]), int(value[1])) if _is_point(value) else None
    if kind == "lines":
        if not isinstance(value, (list, tuple)):
            return None
        return [[(int(x), int(y)) for x, y in line] for line in value
                if isinstance(line, (list, tuple)) and len(line) >= 2
                and all(_is_point(point) for point in line)]
    if isinstance(kind, tuple) and isinstance(kind[0], str):
        return value if value in kind else None
    if not _is_number(value):
        return None
    if isinstance(kind, tuple):
        value = min(max(value, kind[0]), kind[1])
        return float(value) if isinstance(kind[0], float) else int(value)
    return max(0, int(round(value)))


def _inside(value, size):
    return min(max(0, int(round(value))), size - 1)


def _keep_inside(settings, width, height):
    """No place outside the frame, and borders that leave something of it."""
    for prefix in ("cuboid", "slitscan"):
        for first, second, size in (("left", "right", width), ("top", "bottom", height)):
            first, second = f"{prefix}_border_{first}", f"{prefix}_border_{second}"
            most = max(0, size - SMALLEST)
            if first in settings:
                settings[first] = min(settings[first], most)
            if second in settings:
                settings[second] = min(settings[second], most - settings.get(first, 0))
    for name in ("cylinder_center_x", "rings_center_x"):
        if name in settings:
            settings[name] = _inside(settings[name], width)
    for name in ("cylinder_center_y", "rings_center_y"):
        if name in settings:
            settings[name] = _inside(settings[name], height)
    if "cylinder_radius" in settings:
        settings["cylinder_radius"] = min(
            max(2, settings["cylinder_radius"]), max(2, min(width, height) // 2))
    vertical = (settings.get("orthogonal_enabled", False)
                or settings.get("slit_orientation", "Vertical") == "Vertical")
    for position, slit, side in (("slit_position", "slit_width", width if vertical else height),
                                 ("ortho_position", "ortho_width", height)):
        if slit in settings:
            settings[slit] = min(settings[slit], side)
        if position in settings:
            settings[position] = min(settings[position], side - settings.get(slit, 1))
    if "slitscan_plane_position" in settings:
        upright = settings.get("slitscan_mask_type", "Vertical") == "Vertical"
        settings["slitscan_plane_position"] = _inside(
            settings["slitscan_plane_position"], width if upright else height)
    # The two directions belong to the type of mask
    if settings.get("slitscan_mask_type") and settings.get("slitscan_scan_direction"):
        fitting = (("L→R", "R→L") if settings["slitscan_mask_type"] == "Vertical"
                   else ("T→B", "B→T"))
        if settings["slitscan_scan_direction"] not in fitting:
            settings["slitscan_scan_direction"] = fitting[0]
