"""How a volume is looked at, as something to keep and to use for another one.

A look is a dictionary with one part for the camera, one for colours, and so on, as
it stands in a file.  A part that is missing leaves the view alone.  Places and
lengths are relative to the volume, so a look fits films of any size and length.
No Qt or VTK here; ``view`` is a :class:`~ui.preview.preview_3d.Preview3D`.
"""

import math
from dataclasses import fields

from export import time_shape
from export.time_shape import TimeShape
from processing.visible_parts import Show
from ui.preview import camera_math as cm
from ui.preview.clipping import AXES
from ui.preview.scan_model import MODES, POLICIES, REPEATS, ScanLook
from ui.preview.sound_picture import KINDS
from ui.preview.sound_wall import PLACES
from utils.language import tr

CAMERA, COLOURS, VISIBLE, PLANES, SHAPE, CUT, SCAN, SOUND = (
    "camera", "colours", "visible", "planes", "shape", "cut", "scan", "sound")

#: What a look can hold.  The first name is that of the file.
PARTS = {
    CAMERA: tr("Camera"),
    COLOURS: tr("Background, opacity, blend, wireframe, direction of time"),
    VISIBLE: tr("What stays visible"),
    PLANES: tr("Number of planes and spacing"),
    SHAPE: tr("Shape of time"),
    CUT: tr("Cut"),
    SCAN: tr("Scan"),
    SOUND: tr("Sound"),
}
#: These say something only about a filled volume
OF_FILL = (VISIBLE, PLANES, SHAPE)

CLEAR = "clear"
BLENDS = ("Standard", "Ghost (front)", "Ghost (far)", "Depth fade (front)", "Depth fade (far)",
          "X-ray (front)", "X-ray (far)")
_CUT = ("axis", "position", "flip", "slab", "thickness", "direction")

_AT_HOME = {"view": "home", "parallel": False}
_PLAIN = {"background": None, "opacity": 1.0, "frames": 1.0, "blend": "Standard",
          "wireframe": False, "inverted": False}
_BLACK = {**_PLAIN, "background": "#000000"}
_ALL_PLANES = {"count": 0, "spacing": 1.0, "keep_length": True}
_STRAIGHT = TimeShape().to_json()
_NO_CUT = {"on": False}
_NO_SCAN = {"on": False}

#: name -> look
BUILT_IN = {
    "As at the start": {
        CAMERA: _AT_HOME, COLOURS: _PLAIN, VISIBLE: Show().to_json(), SHAPE: _STRAIGHT,
        CUT: _NO_CUT, SCAN: _NO_SCAN, SOUND: {"on": False}},
    "On white paper": {
        CAMERA: {"view": "home", "parallel": True},
        COLOURS: {**_PLAIN, "background": "#ffffff"}, CUT: _NO_CUT, SCAN: _NO_SCAN},
    "Flat from the side": {
        CAMERA: {"view": "right", "parallel": True}, COLOURS: _PLAIN, CUT: _NO_CUT,
        SCAN: _NO_SCAN},
    "Opened in the middle": {
        CAMERA: _AT_HOME, COLOURS: _PLAIN, SCAN: _NO_SCAN,
        CUT: {"on": True, "axis": "Time", "position": 0.5, "flip": False, "slab": False}},
    "One frame, the others faint": {
        CAMERA: _AT_HOME, COLOURS: _PLAIN, CUT: _NO_CUT,
        SCAN: {"on": True, "mode": "Spotlight", "ghost": 0.35, "place": 0.5}},
    "Glass": {
        CAMERA: _AT_HOME, COLOURS: {**_BLACK, "opacity": 0.08}, VISIBLE: Show().to_json(),
        CUT: _NO_CUT, SCAN: _NO_SCAN},
    "Only what moves": {
        CAMERA: _AT_HOME, COLOURS: _BLACK, VISIBLE: Show.of("moves").to_json(), CUT: _NO_CUT,
        SCAN: _NO_SCAN},
    "Frames far apart": {
        CAMERA: _AT_HOME, COLOURS: _BLACK, VISIBLE: Show().to_json(),
        PLANES: {"count": 16, "spacing": 5.0, "keep_length": False}, CUT: _NO_CUT,
        SCAN: _NO_SCAN},
    "Rolled into a wheel": {
        CAMERA: {"view": "top", "parallel": False}, COLOURS: _BLACK,
        SHAPE: TimeShape(time_shape.ARC, 360.0).to_json(), CUT: _NO_CUT, SCAN: _NO_SCAN},
}
#: These need the frames inside a filled volume
NEED_FILL = ("Glass", "Only what moves", "Frames far apart",
             "Rolled into a wheel")


# --- from a file ----------------------------------------------------------------------

def _number(low, high):
    def read(value):
        value = float(value)
        if not math.isfinite(value):
            raise ValueError(value)
        return min(max(value, low), high)
    return read


def _one_of(names):
    def read(value):
        if value not in names:
            raise ValueError(value)
        return value
    return read


def _point(value):
    point = tuple(float(number) for number in value)
    if len(point) != 3 or not all(map(math.isfinite, point)):
        raise ValueError(value)
    return point


def _switch(value):
    if not isinstance(value, bool):
        raise ValueError(value)
    return value


def _background(value):
    if value in (None, CLEAR):
        return value
    if not isinstance(value, str) or len(value) != 7 or value[0] != "#":
        raise ValueError(value)
    int(value[1:], 16)
    return value


_READERS = {
    CAMERA: {"view": _one_of([*cm.VIEWS, "home"]), "parallel": _switch, "position": _point,
             "focal": _point, "up": _point, "view_angle": _number(1, 120), "dims": _point},
    COLOURS: {"background": _background, "opacity": _number(0.02, 1), "blend": _one_of(BLENDS),
              "frames": _number(0.05, 1), "wireframe": _switch, "inverted": _switch},
    PLANES: {"count": lambda value: max(0, int(value)), "spacing": _number(0.01, 1000),
             "keep_length": _switch},
    CUT: {"on": _switch, "axis": _one_of(AXES), "position": _number(0, 1), "flip": _switch,
          "slab": _switch, "thickness": _number(0, 1), "direction": _point},
    SCAN: {"on": _switch, "mode": _one_of(MODES), "front": _one_of([None, *POLICIES]),
           "ghost": _number(0, 1), "radius": _number(0, 1), "fan": _number(-100, 100),
           "lift": _number(-100, 100), "pulse": _number(0, 100), "outline": _switch,
           "number": _switch, "surfaces": _number(0, 1), "whole": _switch,
           "place": _number(0, 1), "seconds": _number(0.05, 3600), "repeat": _one_of(REPEATS)},
    SOUND: {"on": _switch, "kind": _one_of(KINDS), "place": _one_of(PLACES),
            "size": _number(0.1, 2), "fade": _number(0, 1)},
}


def clean(look):
    """What of *look* can be used; the rest comes from another version or is damaged.

    Raises ValueError if nothing can.
    """
    if not isinstance(look, dict):
        raise ValueError(tr("This isn't a look."))
    good = {}
    for part, readers in _READERS.items():
        values = look.get(part)
        if not isinstance(values, dict):
            continue
        read = {}
        for name, reader in readers.items():
            if name in values:
                try:
                    read[name] = reader(values[name])
                except (TypeError, ValueError, OverflowError):
                    pass
        if part == CAMERA and "view" not in read and not _is_pose(read):
            continue
        if read:
            good[part] = read
    for part, read in ((VISIBLE, Show.from_json), (SHAPE, time_shape.from_json)):
        if isinstance(look.get(part), dict):
            try:
                good[part] = read(look[part]).to_json()
            except ValueError:
                pass
    if not good:
        raise ValueError(tr("This look is empty or damaged."))
    return good


def _is_pose(camera):
    if not {"position", "focal", "up", "dims"} <= set(camera) or min(camera["dims"]) <= 0:
        return False
    try:
        pose = cm.CameraPose(camera["position"], camera["focal"], camera["up"])
        right, _, _ = pose.axes()
    except ValueError:
        return False
    return all(map(math.isfinite, right))


# --- from and to the view -------------------------------------------------------------

def take(view):
    """The look of what is on screen, with every part that it has."""
    pose, scan, cut = view.camera.goal(), view.scan, view.clipping
    planes = max(1, scan.player.n - 1)
    look = {
        CAMERA: {"position": pose.position, "focal": pose.focal, "up": pose.up,
                 "view_angle": pose.view_angle, "parallel": pose.parallel,
                 "dims": tuple(map(float, view.dims()))},
        COLOURS: {"background": view.background(), "opacity": view.opacity(),
                  "blend": view.blend(), "frames": view.frames_opacity(),
                  "wireframe": view.is_wireframe(), "inverted": view.is_inverted()},
        CUT: {"on": cut.on, **{name: getattr(cut, name) for name in _CUT}},
        SCAN: {"on": scan.on, **vars(scan.look), "radius": scan.look.radius / planes,
               "place": scan.part(), "seconds": scan.player.seconds,
               "repeat": scan.player.repeat},
        SOUND: {"on": view.sound.on, **vars(view.sound.look)},
    }
    if view.is_fill():
        count, spacing, keep_length = view.planes()
        look[VISIBLE] = view.visible_parts().to_json()
        look[SHAPE] = view.time_shape().to_json()
        look[PLANES] = {"count": count, "spacing": spacing, "keep_length": keep_length}
    return clean(look)


def put(view, look):
    """Show the volume on screen like this, without drawing."""
    colours = look.get(COLOURS, {})
    if "inverted" in colours:
        view.set_inverted(colours["inverted"])
    if view.is_fill():
        if PLANES in look:
            planes = {**_ALL_PLANES, **look[PLANES]}
            view.set_planes(planes["count"], planes["spacing"], planes["keep_length"])
        if SHAPE in look:
            view.set_time_shape(time_shape.from_json(look[SHAPE]))
        if VISIBLE in look:
            view.set_visible_parts(Show.from_json(look[VISIBLE]))
    for name, change in (("background", view.set_background), ("opacity", view.set_opacity),
                         ("blend", view.set_blend), ("frames", view.set_frames_opacity),
                         ("wireframe", view.set_wireframe)):
        if name in colours:
            change(colours[name])
    if CUT in look:
        cut = look[CUT]
        for name in _CUT:
            if name in cut:
                setattr(view.clipping, name, cut[name])
        view.set_clipping(cut.get("on", False))
    if SCAN in look:
        _put_scan(view, look[SCAN])
    if SOUND in look:
        sound = dict(look[SOUND])
        view.set_sounding(sound.pop("on", False))
        view.set_sound_look(**sound)
    if CAMERA in look:
        view.camera.jump(_pose(view, look[CAMERA]), draw=False)
    view.update_planes()


def _put_scan(view, wanted):
    scan, player = view.scan, view.scan.player
    names = {field.name for field in fields(ScanLook)}
    changes = {name: value for name, value in wanted.items() if name in names}
    planes = max(1, player.n - 1)
    if "radius" in changes:
        changes["radius"] = max(1.0, changes["radius"] * planes)
    scan.update_look(**changes)
    player.pause()
    if "seconds" in wanted:
        player.set_speed(planes / wanted["seconds"])
    if "repeat" in wanted:
        player.set_repeat(wanted["repeat"])
    view.set_scanning(wanted.get("on", False))
    if "place" in wanted:
        scan.go_to_part(wanted["place"])


def _pose(view, camera):
    dims, name = view.dims(), camera.get("view")
    if name is None:
        pose = cm.CameraPose(camera["position"], camera["focal"], camera["up"],
                             camera.get("view_angle", cm.VIEW_ANGLE),
                             camera.get("parallel", False))
        return cm.fitted(pose, camera["dims"], dims)
    like = cm.CameraPose((0, 0, 1), (0, 0, 0), (0, 1, 0), parallel=camera.get("parallel", False))
    if name == "home":
        return cm.replace(cm.home(dims), parallel=like.parallel)
    return cm.view(name, dims, like, view.aspect(), view.pictures())


def without(look, *parts):
    return {name: values for name, values in look.items() if name not in parts}
