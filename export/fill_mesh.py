"""Writes a Fill volume as GLB or OBJ, exactly as the 3D preview shows it.

The preview looks from -Z and most other programs from +Z.  The object is
therefore turned 180 degrees about Y, which is a turn and not a mirror:
``x_out = width - x`` and ``z_out = depth - z``.  The first frame stays nearest.

Where time is bent, the whole object is turned like that too.

The GLB is written directly.  Frames are copied in as the PNG files they
already are, one at a time, so nothing is re-encoded or kept in memory, and
every glTF field that matters for cut-outs is explicit.
Format: https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html
"""

import io
import os
import re
import tempfile

import cv2
import numpy as np
from PIL import Image

from export import time_shape
from export.glb_file import GlbFile
from processing.visible_parts import Strengths, cut_out
from utils.language import tr

SMOOTH_EDGES = "Smooth edges"
HARD_EDGES = "Hard edges"
_ALPHA_CUTOFF = 0.5


def export_fill(output_path, frame_paths, layout, edges=SMOOTH_EDGES,
                max_texture=0, opacities=None, source_start=None, source_step=1,
                progress=lambda done, total: None, show=None):
    """Write *layout* to *output_path* (``.glb`` or ``.obj``).

    frame_paths: every frame file, in order; the layout picks from them.
    max_texture: longest texture side in pixels; 0 keeps the original.
    opacities:   one value per plane, 0..1; ``None`` means solid.
    source_start, source_step: film frame of the first layer and the skip, so
        that planes are named after the film's own frame numbers.
    progress:    called with (planes done, planes); an exception raised in it
        stops the export and leaves nothing behind.
    show:        a ``processing.visible_parts.Show``; the rest of each frame is
        written as see-through.
    Returns the path written.  An existing file is replaced only on success.
    """
    if not layout.frame_indices:
        raise ValueError(tr("There are no frame images to export."))
    places = _places(layout)
    strengths = Strengths(frame_paths) if show is not None and show.on else None
    planes = []
    for order, index in enumerate(layout.frame_indices):
        film_frame = None if source_start is None else source_start + index * source_step
        name = f"layer_{index:06d}" if film_frame is None else f"frame_{film_frame:06d}"
        planes.append({
            "name": name,
            "path": frame_paths[index],
            "layer": index,
            "film_frame": film_frame,
            "corner": places[order][0],
            "turn": places[order][1],
            "opacity": 1.0 if opacities is None else float(opacities[order]),
            "parts": strengths and (strengths, show),
        })
    is_obj = output_path.lower().endswith(".obj")
    write = _write_obj if is_obj else _write_glb
    folder = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".kinovolume_", dir=folder) as partial:
        return write(partial, output_path, planes, layout, edges, max_texture, progress)


def estimate_bytes(frame_paths, layout, max_texture=0):
    """Rough size of the exported file."""
    total = 0
    longest = max(layout.width, layout.height, 1)
    share = min(1.0, max_texture / longest) ** 2 if max_texture else 1.0
    for index in layout.frame_indices:
        total += os.path.getsize(frame_paths[index]) * share
    return int(total)


# --- shared ------------------------------------------------------------------

def _scale(layout):
    """Longest side becomes 1, to stay inside other programs' view range."""
    return 1.0 / max(*layout.box, 1e-9)


def _places(layout):
    """``(lower left corner, turn)`` of each plane; no turn if time is a straight line."""
    if layout.shape.is_straight:
        return [((0.0, 0.0, layout.depth - z), None) for z in layout.z]
    half_turn = np.diag([-1.0, 1.0, -1.0])
    placed, (width, _height, depth) = layout.placed(), layout.box
    turns = half_turn @ placed.turns @ half_turn
    corners = (placed.centres @ half_turn + (width, 0.0, depth)
               - turns[:, :, 0] * layout.width / 2 - turns[:, :, 1] * layout.height / 2)
    return list(zip(corners.tolist(), turns))


def _texture_u(layout):
    """Texture u at the viewer's left and right edge of a plane."""
    return (0.0, 1.0) if layout.picture_flipped else (1.0, 0.0)


def _png_texture(plane, max_texture):
    """Return ``(png bytes, has alpha)``, untouched whenever possible."""
    path = plane["path"]
    with Image.open(path) as image:
        has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
        fits = not max_texture or max(image.size) <= max_texture
        if (image.format == "PNG" and image.mode in ("RGB", "RGBA") and fits
                and not plane["parts"]):
            with open(path, "rb") as file:
                return file.read(), has_alpha
        picture = image.convert("RGBA" if has_alpha else "RGB")
    if plane["parts"]:
        picture, has_alpha = _visible_parts(np.array(picture), plane), True
    if not fits:
        picture.thumbnail((max_texture, max_texture), Image.LANCZOS)
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue(), has_alpha


def _visible_parts(picture, plane):
    """The picture with the rest of the frame see-through and empty.

    The colours go on a little beyond the visible parts, so that other programs
    don't draw a dark line around them; farther away they would only take space.
    """
    strengths, show = plane["parts"]
    cut = cut_out(picture, strengths.of(plane["layer"], show, picture), show)
    margin = 2 * max(2, round(max(cut.shape) / 200)) + 1
    near = cv2.dilate(cut[..., 3], np.ones((margin, margin), np.uint8))
    cut[near == 0] = 0
    return Image.fromarray(cut, "RGBA")


# --- GLB ---------------------------------------------------------------------

def _write_glb(partial, output_path, planes, layout, edges, max_texture, progress):
    scale = _scale(layout)
    width, height = layout.width * scale, layout.height * scale
    left, right = _texture_u(layout)
    with GlbFile(partial) as glb:
        # One quad, shared by all planes; each node only puts it into its place.
        quad = glb.add_shape(
            [[0, 0, 0], [width, 0, 0], [width, height, 0], [0, height, 0]],
            # glTF measures v from the top of the picture.
            [[left, 1], [right, 1], [right, 0], [left, 0]],
            [0, 1, 2, 0, 2, 3], normals=[[0, 0, 1]] * 4)
        for i, plane in enumerate(planes):
            progress(i, len(planes))
            png, has_alpha = _png_texture(plane, max_texture)
            picture = glb.add_picture(plane["name"], png)
            extras = {"layer": plane["layer"]}
            if plane["film_frame"] is not None:
                extras["film_frame"] = plane["film_frame"]
            place = {"translation": [value * scale for value in plane["corner"]]}
            if plane["turn"] is not None:
                w, x, y, z = map(float, time_shape.quaternion(plane["turn"]))
                place["rotation"] = [x, y, z, w]
            glb.add_node(plane["name"], quad, _gltf_material(plane, picture, has_alpha, edges),
                         **place, extras=extras)
        progress(len(planes), len(planes))
        return glb.save(output_path)


def _gltf_material(plane, texture, has_alpha, edges):
    material = {
        "name": plane["name"],
        "doubleSided": True,
        "pbrMetallicRoughness": {
            "baseColorTexture": {"index": texture},
            "metallicFactor": 0.0, "roughnessFactor": 1.0,
        },
    }
    opacity = plane["opacity"]
    if opacity < 1.0:
        material["pbrMetallicRoughness"]["baseColorFactor"] = [1.0, 1.0, 1.0, opacity]
        material["alphaMode"] = "BLEND"
    elif not has_alpha:
        material["alphaMode"] = "OPAQUE"
    elif edges == HARD_EDGES:
        material["alphaMode"] = "MASK"
        material["alphaCutoff"] = _ALPHA_CUTOFF
    else:
        material["alphaMode"] = "BLEND"
    return material


# --- OBJ ---------------------------------------------------------------------

def _line(name, numbers):
    # Without "-0", which not every program reads
    return " ".join([name, *(f"{round(float(number), 6) + 0.0:.6f}" for number in numbers)])


def _write_obj(partial, output_path, planes, layout, edges, max_texture, progress):
    folder, filename = os.path.split(os.path.abspath(output_path))
    # Many programs can't read spaces or accents in the names inside OBJ files.
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(filename)[0]) or "fill"
    textures = f"{name}_textures"
    os.mkdir(os.path.join(partial, textures))

    scale = _scale(layout)
    width, height = layout.width * scale, layout.height * scale
    left, right = _texture_u(layout)
    materials = []
    shape = [f"mtllib {name}.mtl", "", f"vt {left:g} 0", f"vt {right:g} 0",
             f"vt {right:g} 1", f"vt {left:g} 1", "vn 0 0 1", "vn 0 0 -1", ""]
    quad = np.array([[0, 0, 0], [width, 0, 0], [width, height, 0], [0, height, 0]])
    written = set()
    for i, plane in enumerate(planes):
        progress(i, len(planes))
        png, has_alpha = _png_texture(plane, max_texture)
        picture = f"{textures}/{plane['name']}.png"
        with open(os.path.join(partial, picture), "wb") as file:
            file.write(png)
        written.add(os.path.basename(picture))
        materials += [f"newmtl {plane['name']}", "Ka 1 1 1", "Kd 1 1 1", "Ks 0 0 0",
                      f"d {plane['opacity']:g}", "illum 1", f"map_Kd {picture}"]
        if has_alpha:
            # A separate grey picture: reading alpha from the colour file isn't
            # reliable across programs.
            mask = f"{textures}/{plane['name']}_alpha.png"
            alpha = Image.open(io.BytesIO(png)).getchannel("A")
            if edges == HARD_EDGES:
                alpha = alpha.point(lambda value: 255 * (value >= 255 * _ALPHA_CUTOFF))
            alpha.save(os.path.join(partial, mask))
            written.add(os.path.basename(mask))
            materials.append(f"map_d {mask}")
        materials.append("")

        a, front = 4 * i + 1, 1
        shape.append(f"o {plane['name']}")
        corners = quad
        if plane["turn"] is not None:
            corners = quad @ plane["turn"].T
            facing, front = plane["turn"][:, 2], 2 * i + 3
            shape += [_line("vn", facing), _line("vn", -facing)]
        shape += [
            *(_line("v", corner) for corner in corners + np.multiply(plane["corner"], scale)),
            f"usemtl {plane['name']}",
            f"f {a}/1/{front} {a+1}/2/{front} {a+2}/3/{front} {a+3}/4/{front}",
            # OBJ can't say "visible from both sides", so the back is written too.
            f"f {a}/1/{front+1} {a+3}/4/{front+1} {a+2}/3/{front+1} {a+1}/2/{front+1}", "",
        ]
    for extension, lines in (("mtl", materials), ("obj", shape)):
        with open(os.path.join(partial, f"{name}.{extension}"), "w") as file:
            file.write("\n".join(lines))
    progress(len(planes), len(planes))

    target = os.path.join(folder, textures)
    os.makedirs(target, exist_ok=True)
    for texture in written:
        os.replace(os.path.join(partial, textures, texture), os.path.join(target, texture))
    # Textures of an earlier, larger export under the same name.
    for texture in os.listdir(target):
        if (texture not in written
                and re.fullmatch(r"(frame|layer)_\d{6}(_alpha)?\.png", texture)):
            os.remove(os.path.join(target, texture))
    os.replace(os.path.join(partial, f"{name}.mtl"), os.path.join(folder, f"{name}.mtl"))
    os.replace(os.path.join(partial, f"{name}.obj"), output_path)
    return output_path
