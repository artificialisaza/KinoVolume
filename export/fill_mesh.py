"""Writes a Fill volume as GLB or OBJ, exactly as the 3D preview shows it.

The preview looks from -Z and most other programs from +Z.  The object is
therefore turned 180 degrees about Y, which is a turn and not a mirror:
``x_out = width - x`` and ``z_out = depth - z``.  The first frame stays nearest.

The GLB is written directly.  Frames are copied in as the PNG files they
already are, one at a time, so nothing is re-encoded or kept in memory, and
every glTF field that matters for cut-outs is explicit.
Format: https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html
"""

import io
import json
import os
import re
import shutil
import struct
import tempfile

import numpy as np
from PIL import Image

SMOOTH_EDGES = "Smooth edges"
HARD_EDGES = "Hard edges"
_ALPHA_CUTOFF = 0.5

_MAX_GLB_BYTES = 2**32 - 1  # sizes are 32-bit in the GLB container
_FLOAT, _USHORT = 5126, 5123
_VERTEX_BUFFER, _INDEX_BUFFER = 34962, 34963
_LINEAR, _LINEAR_MIPMAP_LINEAR, _CLAMP = 9729, 9987, 33071


def export_fill(output_path, frame_paths, layout, edges=SMOOTH_EDGES,
                max_texture=0, opacities=None, source_start=None, source_step=1):
    """Write *layout* to *output_path* (``.glb`` or ``.obj``).

    frame_paths: every frame file, in order; the layout picks from them.
    max_texture: longest texture side in pixels; 0 keeps the original.
    opacities:   one value per plane, 0..1; ``None`` means solid.
    source_start, source_step: film frame of the first layer and the skip, so
        that planes are named after the film's own frame numbers.
    Returns the path written.  An existing file is replaced only on success.
    """
    if not layout.frame_indices:
        raise ValueError("There are no frame images to export.")
    planes = []
    for order, index in enumerate(layout.frame_indices):
        film_frame = None if source_start is None else source_start + index * source_step
        name = f"layer_{index:06d}" if film_frame is None else f"frame_{film_frame:06d}"
        planes.append({
            "name": name,
            "path": frame_paths[index],
            "layer": index,
            "film_frame": film_frame,
            "z": layout.depth - layout.z[order],
            "opacity": 1.0 if opacities is None else float(opacities[order]),
        })
    is_obj = output_path.lower().endswith(".obj")
    write = _write_obj if is_obj else _write_glb
    folder = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".kinovolume_", dir=folder) as partial:
        return write(partial, output_path, planes, layout, edges, max_texture)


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
    return 1.0 / max(layout.width, layout.height, layout.depth, 1e-9)


def _texture_u(layout):
    """Texture u at the viewer's left and right edge of a plane."""
    return (0.0, 1.0) if layout.picture_flipped else (1.0, 0.0)


def _png_texture(path, max_texture):
    """Return ``(png bytes, has alpha)``, untouched whenever possible."""
    with Image.open(path) as image:
        has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
        fits = not max_texture or max(image.size) <= max_texture
        if image.format == "PNG" and image.mode in ("RGB", "RGBA") and fits:
            with open(path, "rb") as file:
                return file.read(), has_alpha
        picture = image.convert("RGBA" if has_alpha else "RGB")
    if not fits:
        picture.thumbnail((max_texture, max_texture), Image.LANCZOS)
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue(), has_alpha


# --- GLB ---------------------------------------------------------------------

class _Buffer:
    """The binary part of a GLB, streamed to disk."""

    def __init__(self, file):
        self._file = file
        self.size = 0
        self.views = []

    def add(self, data, target=None):
        view = {"buffer": 0, "byteOffset": self.size, "byteLength": len(data)}
        if target:
            view["target"] = target
        padding = -len(data) % 4
        self._file.write(data)
        self._file.write(b"\0" * padding)
        self.size += len(data) + padding
        if self.size > _MAX_GLB_BYTES:
            raise ValueError(
                "The file would exceed the 4 GB limit of GLB. "
                "Export fewer planes, smaller textures, or OBJ.")
        self.views.append(view)
        return len(self.views) - 1


def _write_glb(partial, output_path, planes, layout, edges, max_texture):
    scale = _scale(layout)
    width, height = layout.width * scale, layout.height * scale
    left, right = _texture_u(layout)
    # One quad, shared by all planes; each node only moves it along z.
    positions = np.array([[0, 0, 0], [width, 0, 0], [width, height, 0],
                          [0, height, 0]], "<f4")
    normals = np.array([[0, 0, 1]] * 4, "<f4")
    # glTF measures v from the top of the picture.
    coordinates = np.array([[left, 1], [right, 1], [right, 0], [left, 0]], "<f4")
    indices = np.array([0, 1, 2, 0, 2, 3], "<u2")

    body_path = os.path.join(partial, "body")
    with open(body_path, "wb") as file:
        body = _Buffer(file)
        for data, target in ((positions, _VERTEX_BUFFER), (normals, _VERTEX_BUFFER),
                             (coordinates, _VERTEX_BUFFER), (indices, _INDEX_BUFFER)):
            body.add(data.tobytes(), target)
        images, materials, meshes, nodes = [], [], [], []
        for i, plane in enumerate(planes):
            png, has_alpha = _png_texture(plane["path"], max_texture)
            images.append({"name": plane["name"], "mimeType": "image/png",
                           "bufferView": body.add(png)})
            materials.append(_gltf_material(plane, i, has_alpha, edges))
            meshes.append({"name": plane["name"], "primitives": [{
                "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                "indices": 3, "material": i}]})
            extras = {"layer": plane["layer"]}
            if plane["film_frame"] is not None:
                extras["film_frame"] = plane["film_frame"]
            nodes.append({"name": plane["name"], "mesh": i, "extras": extras,
                          "translation": [0.0, 0.0, plane["z"] * scale]})

    document = {
        "asset": {"version": "2.0", "generator": "KinoVolume"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes, "meshes": meshes, "materials": materials,
        "textures": [{"source": i, "sampler": 0} for i in range(len(images))],
        "images": images,
        "samplers": [{"magFilter": _LINEAR, "minFilter": _LINEAR_MIPMAP_LINEAR,
                      "wrapS": _CLAMP, "wrapT": _CLAMP}],
        "accessors": [
            {"bufferView": 0, "componentType": _FLOAT, "count": 4, "type": "VEC3",
             "min": positions.min(0).tolist(), "max": positions.max(0).tolist()},
            {"bufferView": 1, "componentType": _FLOAT, "count": 4, "type": "VEC3"},
            {"bufferView": 2, "componentType": _FLOAT, "count": 4, "type": "VEC2"},
            {"bufferView": 3, "componentType": _USHORT, "count": 6, "type": "SCALAR"},
        ],
        "bufferViews": body.views,
        "buffers": [{"byteLength": body.size}],
    }
    text = json.dumps(document, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    total = 12 + 8 + len(text) + 8 + body.size
    if total > _MAX_GLB_BYTES:
        raise ValueError("The file would exceed the 4 GB limit of GLB.")
    finished = os.path.join(partial, "scene.glb")
    with open(finished, "wb") as file, open(body_path, "rb") as source:
        file.write(struct.pack("<4sII", b"glTF", 2, total))
        file.write(struct.pack("<I4s", len(text), b"JSON") + text)
        file.write(struct.pack("<I4s", body.size, b"BIN\0"))
        shutil.copyfileobj(source, file, 1024 * 1024)
    os.replace(finished, output_path)
    return output_path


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

def _write_obj(partial, output_path, planes, layout, edges, max_texture):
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
    written = set()
    for i, plane in enumerate(planes):
        png, has_alpha = _png_texture(plane["path"], max_texture)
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

        z = plane["z"] * scale
        a = 4 * i + 1
        shape += [
            f"o {plane['name']}", f"v 0 0 {z:.6f}", f"v {width:.6f} 0 {z:.6f}",
            f"v {width:.6f} {height:.6f} {z:.6f}", f"v 0 {height:.6f} {z:.6f}",
            f"usemtl {plane['name']}",
            f"f {a}/1/1 {a+1}/2/1 {a+2}/3/1 {a+3}/4/1",
            # OBJ can't say "visible from both sides", so the back is written too.
            f"f {a}/1/2 {a+3}/4/2 {a+2}/3/2 {a+1}/2/2", "",
        ]
    for extension, lines in (("mtl", materials), ("obj", shape)):
        with open(os.path.join(partial, f"{name}.{extension}"), "w") as file:
            file.write("\n".join(lines))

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
