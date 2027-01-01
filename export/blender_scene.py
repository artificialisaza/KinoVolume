"""A volume with its camera move as a scene for Blender.  No Qt and no VTK here.

:func:`write_parts` makes a folder with the pictures, ``scene.json`` and a script that
builds the scene inside Blender.  :func:`build` lets Blender do that at once, if it is on
this computer, and leaves one ``.blend`` file.

The 3D view has x across (the viewer of the first frame sees it from right to left), y up
and z in time.  In Blender the first frame looks to the front (-Y), z is up, the middle of
the volume is the origin and its longest side is 1 m.
"""

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from export import backdrop
from export.time_shape import Placed, far_to_near, quaternion
from processing.visible_parts import Strengths, cut_out
from utils.language import tr
from utils.paths import resource_path

SCRIPT = "open_in_blender.py"
PICTURES = "pictures"
TRAVELLING = "travelling frame"
README = "Read me.txt"
_VERSION = 1
_SENSOR = 24.0            # mm, the height of the camera's film
_PATIENCE = 1800          # seconds for Blender to build the scene
_NEAR = 0.01


class BlenderError(Exception):
    """Says in plain words why there is no .blend file."""


@dataclass
class Plane:
    """A surface of the volume, in the coordinates of the 3D view."""

    name: str
    points: np.ndarray        # (n, 3)
    places: np.ndarray        # (n, 2) in the picture, from its lower left corner
    faces: list               # lists of numbers of points
    picture: object           # a path or an RGB(A) array
    layer: int | None = None  # of a filled volume: which of its frames
    film_frame: int | None = None


@dataclass
class Moment:
    """What the view shows in one picture of the video."""

    pose: object                    # a CameraPose around a volume of the size *dims*
    dims: tuple
    opacities: tuple                # one for each plane
    placed: Placed | None = None    # where the planes of a filled volume stand,
    pulled: object = None           # and how far each is pulled out along its width
    whole: int | None = None        # the plane that shows everything, whatever is visible
    cut: tuple | None = None        # which planes are cut in half
    least: float | None = None
    film: tuple | None = None       # (film frame, x, z) of the travelling frame
    cuts: tuple = ()                # (point, normal) of each clip plane

    def is_bent(self):
        """Whether the planes don't all look the same way."""
        return self.placed is not None and not np.allclose(self.placed.turns, np.eye(3))


@dataclass
class Scene:
    name: str
    fps: int
    size: tuple
    background: str | None          # as in export.backdrop, but None for no background
    planes: list
    moments: list
    stack: bool = False             # the planes are the frames of a filled volume
    show: object = None             # a processing.visible_parts.Show
    frame_paths: list = field(default_factory=list)   # all of a filled volume
    largest: int = 0                # longest side of a picture in pixels; 0 for any
    film_alpha: bool = False        # the pictures of the travelling frame are cut out
    own_order: bool = False         # the view didn't draw the planes from far to near


# --- numbers ---------------------------------------------------------------------------------

_AXES = np.array([[-1.0, 0, 0], [0, 0, 1.0], [0, 1.0, 0]])   # a turn, not a mirror


def _ground(name):
    """The background from 0 to 1, in red, green and blue."""
    if name is None:
        return {"background": None}
    top, bottom = ([part / 255 for part in backdrop.parts(color)]
                   for color in backdrop.colors(name))
    return {"background": bottom, **({} if top == bottom else {"background_top": top})}


def _place(points, dims, scale):
    """Points of the view in Blender, around the middle of a volume of this size."""
    return (np.asarray(points, float) - np.asarray(dims, float) / 2) @ _AXES.T * scale


def _rotation(pose):
    """The camera's turn as (w, x, y, z)."""
    return quaternion(np.column_stack([_AXES @ axis for axis in pose.axes()]))


def _steady(turns):
    """The same turns, each on the near side of the one before.

    A turn has two quaternions; without this Blender would spin the long way round.
    """
    for before, turn in zip(turns, turns[1:]):
        if before @ turn < 0:
            turn *= -1
    return turns


def channel(values):
    """The first value, and keys for Blender wherever something changes.

    Frames count from 1.  What stays the same for a while has only a key at both ends.
    """
    values = np.round(np.asarray(values, float), 6)
    flat = values.reshape(len(values), -1)
    changes = np.any(flat[1:] != flat[:-1], axis=1)
    needed = np.append(changes, False) | np.insert(changes, 0, False)
    keys = [[int(i) + 1, values[i].tolist()] for i in np.flatnonzero(needed)]
    return {"start": values[0].tolist(), "keys": keys}


def _mix(scene, parts):
    """How Blender puts see-through surfaces together.

    "sorted" is smooth, but Blender sorts by the depth of whole objects.  That is right
    for a stack of planes unless the camera is between them.  Anything else is
    "scattered": right from everywhere, with some grain where something is see-through.
    """
    if not scene.stack:
        return "scattered"
    if not parts and not any(_is_clear(moment.opacities) for moment in scene.moments):
        return "scattered"  # nothing to mix, and solid planes hide each other
    return "sorted" if all(map(_sorts_well, scene.moments)) else "scattered"


def _sorts_well(moment):
    """Whether Blender's order of the planes, from far to near, is the true one."""
    centres = moment.placed.lifted(moment.pulled).centres
    ahead = -np.asarray(moment.pose.axes()[2])
    if moment.is_bent():
        middles = moment.placed.centres     # KinoVolume doesn't look at what is pulled out
        true = far_to_near(middles, moment.pose.position, ahead, moment.pose.parallel)
        return bool(np.all(np.diff((centres @ ahead)[true]) <= 1e-6))
    x, z = centres[:, 0], centres[:, 2]
    away = z * ahead[2] if moment.pose.parallel else np.abs(z - moment.pose.position[2])
    if not moment.pose.parallel and z.min() < moment.pose.position[2] < z.max():
        return False
    order = np.argsort(-(x * ahead[0] + z * ahead[2]), kind="stable")
    return bool(np.all(np.diff(away[order]) <= 1e-6 * max(1.0, np.ptp(z))))


def _is_clear(opacities):
    """Whether some planes are neither solid nor hidden."""
    opacities = np.asarray(opacities)
    return bool(np.any((opacities > 0.002) & (opacities < 0.999)))


def _describe(scene, parts):
    """Everything but the pictures, as it goes into ``scene.json``."""
    moments, first = scene.moments, scene.moments[0]
    dims = np.array(first.dims, float)
    scale = 1.0 / max(dims.max(), 1e-9)
    bent = any(moment.is_bent() for moment in moments)
    # Planes that only move together: the volume as a whole is stretched, and each plane
    # keeps its part of the depth.  Otherwise each plane has its own way.
    together = not bent and not first.cuts
    depths = np.array([moment.dims[2] for moment in moments]) / max(dims[2], 1e-9)
    if not together:
        depths = np.ones(len(moments))

    turns = _steady([_rotation(moment.pose) for moment in moments])
    places = np.array([_place(m.pose.position, m.dims, scale) for m in moments])
    heights = np.array([2 * m.pose.parallel_scale * scale for m in moments])
    far = float(np.linalg.norm(places, axis=1).max()) + 2 * max(
        1.0, depths.max(), scale * max(max(moment.dims) for moment in moments))
    centres = [m.placed.lifted(m.pulled).centres for m in moments] if scene.stack else None
    planes = []
    for number, plane in enumerate(scene.planes):
        middle = (plane.points.min(axis=0) + plane.points.max(axis=0)) / 2
        if scene.stack and together:
            way = [_place(at[number] * (1, 1, dims[2] / max(m.dims[2], 1e-9)), dims, scale)
                   for at, m in zip(centres, moments)]
        elif scene.stack:
            way = [_place(at[number], m.dims, scale) for at, m in zip(centres, moments)]
        else:
            way = [_place(middle, dims, scale)] * len(moments)
        planes.append({
            "name": plane.name, "film": False, "alpha": True, "film_frame": plane.film_frame,
            "points": np.round((plane.points - middle) @ _AXES.T * scale, 6).tolist(),
            "places": np.round(plane.places, 6).tolist(), "faces": plane.faces,
            "repeat": bool(np.max(plane.places) > 1.0001),  # it goes round a tube
            "location": channel(way),
            "opacity": channel([m.opacities[number] for m in moments]),
            "whole": channel([float(m.whole == number) for m in moments]),
            "half": channel([float(m.cut is not None and m.cut[number]) for m in moments]),
        })
        if scene.stack:
            planes[-1]["pulled"] = channel([m.pulled[number] * scale for m in moments])
        if bent:
            planes[-1]["rotation"] = channel(_steady([
                quaternion(_AXES @ m.placed.turns[number] @ _AXES.T) for m in moments]))
    halves = any(m.cut is not None and any(m.cut) for m in moments)
    show = scene.show if parts else None
    return {
        "format": "kinovolume-blender", "version": _VERSION, "name": scene.name,
        "fps": int(scene.fps), "size": list(scene.size), "frames": len(moments),
        **_ground(scene.background),
        "mix": _mix(scene, parts),
        "volume": {"scale": channel([(1, depth, 1) for depth in depths])},
        "camera": {
            "flat": bool(first.pose.parallel), "location": channel(places),
            "rotation": channel(turns), "height": channel(heights),
            "lens": channel([_SENSOR / 2 / np.tan(np.radians(m.pose.view_angle) / 2)
                             for m in moments]),
            "clip": [_NEAR, round(far, 3)],
        },
        "parts": show and {
            "inverted": show.inverted, "soft": max(show.soft, 0.01),
            "least": channel([show.least if m.least is None else m.least for m in moments])},
        "cuts": [_side(moments, number, scale) for number in range(len(first.cuts))],
        "halves": halves,
        "planes": planes,
    }


def _side(moments, number, scale):
    """The side of a cut that stays: beyond a distance along a direction."""
    normal = _AXES @ np.asarray(moments[0].cuts[number][1], float)
    return [np.round(normal, 6).tolist(), channel(
        [normal @ _place(m.cuts[number][0], m.dims, scale) for m in moments])]


def _film_plane(scene):
    """The travelling frame of a volume that has no frames of its own."""
    moments, dims = scene.moments, np.array(scene.moments[0].dims, float)
    width, height, _ = dims
    scale = 1.0 / dims.max()
    corners = np.array([[0, 0], [width, 0], [width, height], [0, height]])
    points = np.column_stack([corners, np.zeros(4)]) - (width / 2, height / 2, 0)
    return {
        "name": "Travelling frame", "film": True, "alpha": scene.film_alpha, "repeat": False,
        "picture": f"{TRAVELLING}/0001{_film_ending(scene)}",
        "points": np.round(points @ _AXES.T * scale, 6).tolist(),
        "places": [[1, 0], [0, 0], [0, 1], [1, 1]], "faces": [[0, 1, 2, 3]],
        "location": channel([_place((width / 2 + m.film[1], height / 2, m.film[2]), dims, scale)
                             for m in moments]),
        "opacity": channel([1.0] * len(moments)), "whole": channel([1.0] * len(moments)),
        "half": channel([0.0] * len(moments)),
    }


def _film_ending(scene):
    return ".png" if scene.film_alpha else ".jpg"


# --- files ------------------------------------------------------------------------------------

def count_steps(scene):
    """How many steps *progress* will count, without Blender's."""
    travels = scene.moments[0].film is not None
    return len(scene.planes) + (len(scene.moments) if travels else 0)


def write_parts(folder, scene, read_film=None, progress=lambda done: None):
    """Fill the new *folder*.  *read_film* gives a frame of the film as an RGB array.

    ``progress(done)`` is called for each picture; an exception raised in it stops this.
    """
    os.makedirs(os.path.join(folder, PICTURES))
    parts = scene.show is not None and scene.show.on
    strengths = Strengths(scene.frame_paths) if parts else None
    # Frames that are cut out already need their own opacity, so theirs is final
    final = parts and _has_alpha(scene.planes[0].picture)
    data = _describe(scene, parts and not final)
    for done, (plane, described) in enumerate(zip(scene.planes, data["planes"])):
        progress(done)
        name = f"{PICTURES}/{done:04d}_{_file_name(plane.name)}.png"
        described["picture"] = name
        described["alpha"] = _write_picture(
            os.path.join(folder, name), plane, scene, strengths, final)
    if scene.moments[0].film is not None:
        data["planes"].append(_film_plane(scene))
        os.makedirs(os.path.join(folder, TRAVELLING))
        _write_film(folder, scene, read_film, lambda i: progress(len(scene.planes) + i))
    with open(os.path.join(folder, "scene.json"), "w", encoding="utf-8") as file:
        json.dump(data, file, separators=(",", ":"))
    shutil.copy(resource_path("blender", SCRIPT), os.path.join(folder, SCRIPT))
    _write_readme(folder, scene, data, built=False)


def _file_name(name):
    return re.sub(r"[^A-Za-z0-9]+", "_", name)[:40]


def _has_alpha(picture):
    if isinstance(picture, np.ndarray):
        return picture.ndim == 3 and picture.shape[2] == 4
    with Image.open(picture) as image:
        return image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info


def _write_picture(path, plane, scene, strengths, final):
    """Returns whether it has an alpha channel."""
    alpha = _has_alpha(plane.picture)
    if isinstance(plane.picture, np.ndarray):
        Image.fromarray(np.ascontiguousarray(plane.picture)).save(path, compress_level=1)
        return alpha
    with Image.open(plane.picture) as image:
        fits = not scene.largest or max(image.size) <= scene.largest
        if image.format == "PNG" and image.mode in ("RGB", "RGBA") and fits and not strengths:
            _link(plane.picture, path)
            return alpha
        picture = image.convert("RGBA" if alpha else "RGB")
    if not fits:
        picture.thumbnail((scene.largest, scene.largest), Image.LANCZOS)
    if strengths:
        pixels = np.array(picture)
        strength = strengths.of(plane.layer, scene.show, pixels)
        picture = Image.fromarray(cut_out(pixels, strength, scene.show) if final
                                  else np.dstack([pixels[..., :3], strength]))
        alpha = True
    picture.save(path, compress_level=1)
    return alpha


def _link(source, path):
    """The same file under another name; a copy where the disk can't do that."""
    try:
        os.link(source, path)
    except OSError:
        shutil.copyfile(source, path)


def _write_film(folder, scene, read_film, progress):
    """One picture for each moment; the same one again is the same file."""
    known = {}
    for i, moment in enumerate(scene.moments):
        progress(i)
        frame = moment.film[0]
        path = os.path.join(folder, TRAVELLING, f"{i + 1:04d}{_film_ending(scene)}")
        if frame in known:
            _link(known[frame], path)
            continue
        picture = read_film(frame)
        if picture is None:
            raise BlenderError(tr("Frame {frame} of the film can't be read", frame=frame))
        options = {"compress_level": 1} if scene.film_alpha else {"quality": 95, "subsampling": 0}
        Image.fromarray(picture).save(path, **options)
        known[frame] = path


_ABOUT = tr("{name}\n"
            "{line}\n"
            "A volume made with KinoVolume, as a scene for Blender: {frames} frames at {fps} per "
            "second.\n\n"
            "{opening}\n"
            "In the scene\n"
            '- "Camera" makes the move that you rendered or saw in KinoVolume, with one key for '
            "each frame.\n"
            '- "Volume" (the small cross in the middle) moves, turns and scales everything at '
            "once.\n"
            "- The pictures shine by themselves, as in KinoVolume, so they need no lamps. To "
            'light them\n  with lamps, open the node group "KinoVolume" of any picture and set '
            '"Lamps" to 1.\n'
            "{extra}\n"
            "Good to know\n"
            "- Where see-through pictures lie over one another, Blender mixes light and "
            "KinoVolume mixes\n  the colours of the screen, so those places are a little "
            "brighter here.\n"
            "{notes}- Lines, frame numbers, titles and fades aren't part of the scene.\n")

_BUILT = tr("Open \"{name}.blend\" with a double click, then press the space bar to see it move.\n")
_BY_HAND = tr("KinoVolume didn't find Blender on this computer, or Blender couldn't make the "
              "file. To make it:\n"
              "1. Install Blender from https://www.blender.org/download/ and open it.\n"
              '2. Click "Scripting" at the top, then "Open", and choose {script} in this '
              "folder.\n"
              '3. Click the triangle ("Run"). It takes some seconds.\n'
              "4. Save the file with File > Save As. Keep this folder: the pictures are in it.\n")


def _write_readme(folder, scene, data, built):
    extra = notes = ""
    if data["mix"] == "scattered" and (data["parts"] or any(
            _is_clear(moment.opacities) for moment in scene.moments)):
        notes += (tr("- See-through pictures have a little grain. More samples (Render "
                     "Properties > Sampling)\n  or the engine Cycles make it finer.\n"))
    if scene.own_order:
        notes += (tr("- The view used a Blend other than Standard. Blender always puts near "
                     "pictures over far\n  ones, so the scene looks different where they are "
                     "see-through.\n"))
    if data["parts"]:
        extra += (tr("- Only some parts of the frames are visible. \"Least strength\" in the same "
                     "node group\n  decides how many.\n"))
    if scene.moments[0].film is not None:
        extra += (tr('- The travelling frame reads its pictures from the folder "{travelling}", '
                     "which has to\n  stay beside the file.\n", travelling=TRAVELLING))
    if data["cuts"]:
        extra += tr("- The volume is cut open by the same node group; look for \"Cut\".\n")
    opening = (_BUILT if built else _BY_HAND).format(name=scene.name, script=SCRIPT)
    with open(os.path.join(folder, README), "w", encoding="utf-8") as file:
        file.write(_ABOUT.format(name=scene.name, line="=" * len(scene.name), opening=opening,
                                 frames=len(scene.moments), fps=scene.fps, extra=extra,
                                 notes=notes))


# --- Blender ------------------------------------------------------------------------------------

def find_blender():
    """The newest Blender on this computer, or None."""
    if sys.platform == "darwin":
        found = [path for place in ("/Applications", os.path.expanduser("~/Applications"))
                 for pattern in ("Blender*.app", "*/Blender*.app")
                 for path in glob.glob(os.path.join(place, pattern, "Contents/MacOS/Blender"))]
    elif sys.platform == "win32":
        found = [path for place in ("ProgramFiles", "ProgramFiles(x86)") if place in os.environ
                 for path in glob.glob(os.path.join(
                     os.environ[place], "Blender Foundation", "Blender*", "blender.exe"))]
    else:
        found = glob.glob("/snap/bin/blender")
    known = shutil.which("blender")
    return known or max(found, key=_version, default=None)


def _version(path):
    """Of a folder like "Blender 4.4"; what has no number is the usual, newest one."""
    number = re.search(r"Blender[ -]?(\d+)\.(\d+)", path)
    return (int(number[1]), int(number[2])) if number else (99, 0)


def build(folder, scene, blender, stopped=lambda: False, patience=_PATIENCE):
    """Let *blender* make ``<name>.blend`` in *folder* and remove what it doesn't need any more.

    ``stopped()`` is asked now and then; then nothing is changed.  Raises BlenderError, and
    leaves the parts, if Blender can't do it.
    """
    target = os.path.join(folder, f"{scene.name}.blend")
    clean = {name: value for name, value in os.environ.items()
             if name not in ("PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH")}
    log_path = os.path.join(folder, ".blender.log")
    try:
        with open(log_path, "wb") as log:
            process = subprocess.Popen(
                [blender, "--background", "--factory-startup", "--python-exit-code", "3",
                 "--python", os.path.join(folder, SCRIPT), "--", "--save", target],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=clean)
            end = time.monotonic() + patience
            while process.poll() is None:
                if stopped() or time.monotonic() > end:
                    process.kill()
                    process.wait()
                    if stopped():
                        return None
                    break
                time.sleep(0.05)
        if process.returncode or not os.path.isfile(target):
            raise BlenderError(_last_lines(log_path) or tr("Blender ended without a file"))
    except OSError as error:
        raise BlenderError(str(error)) from error
    finally:
        if os.path.exists(log_path):
            os.remove(log_path)
    with open(os.path.join(folder, "scene.json"), encoding="utf-8") as file:
        data = json.load(file)
    for name in (SCRIPT, "scene.json"):
        os.remove(os.path.join(folder, name))
    shutil.rmtree(os.path.join(folder, PICTURES))
    _write_readme(folder, scene, data, built=True)
    return target


def _last_lines(path):
    with open(path, encoding="utf-8", errors="replace") as file:
        lines = [line.strip() for line in file if line.strip()]
    return " ".join(line for line in lines[-6:] if "Error" in line)[:300]
