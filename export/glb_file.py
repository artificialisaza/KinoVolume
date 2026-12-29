"""Writes a GLB file directly to disk, one picture at a time.

Nothing but the small geometry and the JSON part stays in memory, so hundreds
of full-size frames can go into one file.
Format: https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html
"""

import json
import os
import shutil
import struct

import numpy as np

from utils.language import tr

_MAX_BYTES = 2**32 - 1  # sizes are 32-bit in the GLB container
_FLOAT, _USHORT, _UINT = 5126, 5123, 5125
_VERTEX_BUFFER, _INDEX_BUFFER = 34962, 34963
_LINEAR, _LINEAR_MIPMAP_LINEAR, _CLAMP = 9729, 9987, 33071


class GlbFile:
    """Use as a context manager; *folder* holds the parts until :meth:`save`."""

    def __init__(self, folder):
        self._folder = folder
        self._body_path = os.path.join(folder, "body")
        self._body = open(self._body_path, "wb")
        self._size = 0
        self._views, self._accessors = [], []
        self._nodes, self._meshes, self._materials, self._images = [], [], [], []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._body.close()

    def _add(self, data, target=None):
        view = {"buffer": 0, "byteOffset": self._size, "byteLength": len(data)}
        if target:
            view["target"] = target
        padding = -len(data) % 4
        self._body.write(data)
        self._body.write(b"\0" * padding)
        self._size += len(data) + padding
        if self._size > _MAX_BYTES:
            raise ValueError(
                tr("The file would exceed the 4 GB limit of GLB. Export fewer planes, smaller "
                   "textures, or OBJ."))
        self._views.append(view)
        return len(self._views) - 1

    def _numbers(self, values, kind, component, shape, target, limits=False):
        values = np.asarray(values, kind)
        accessor = {"bufferView": self._add(values.tobytes(), target),
                    "componentType": component, "count": len(values), "type": shape}
        if limits:  # glTF wants them for positions
            accessor.update(min=values.min(0).tolist(), max=values.max(0).tolist())
        self._accessors.append(accessor)
        return len(self._accessors) - 1

    def add_shape(self, corners, coordinates, triangles, normals=None):
        """Add a surface that nodes can share; v is measured from the top."""
        many = len(corners) > 65535
        shape = {"attributes": {
            "POSITION": self._numbers(corners, "<f4", _FLOAT, "VEC3", _VERTEX_BUFFER, True)}}
        if normals is not None:
            shape["attributes"]["NORMAL"] = self._numbers(
                normals, "<f4", _FLOAT, "VEC3", _VERTEX_BUFFER)
        shape["attributes"]["TEXCOORD_0"] = self._numbers(
            coordinates, "<f4", _FLOAT, "VEC2", _VERTEX_BUFFER)
        shape["indices"] = self._numbers(
            np.ravel(triangles), "<u4" if many else "<u2", _UINT if many else _USHORT,
            "SCALAR", _INDEX_BUFFER)
        return shape

    def add_picture(self, name, png):
        """Add an encoded PNG and return the number of its texture."""
        self._images.append({"name": name, "mimeType": "image/png",
                             "bufferView": self._add(png)})
        return len(self._images) - 1

    def add_node(self, name, shape, material, **properties):
        """Put *shape* in the scene with *material* (a glTF material)."""
        self._materials.append(material)
        self._meshes.append({"name": name, "primitives": [
            {**shape, "material": len(self._materials) - 1}]})
        self._nodes.append({"name": name, "mesh": len(self._meshes) - 1, **properties})

    def save(self, output_path):
        """Assemble the file and put it at *output_path* in one move."""
        self._body.close()
        document = {
            "asset": {"version": "2.0", "generator": "KinoVolume"},
            "scene": 0,
            "scenes": [{"nodes": list(range(len(self._nodes)))}],
            "nodes": self._nodes, "meshes": self._meshes, "materials": self._materials,
            "textures": [{"source": i, "sampler": 0} for i in range(len(self._images))],
            "images": self._images,
            "samplers": [{"magFilter": _LINEAR, "minFilter": _LINEAR_MIPMAP_LINEAR,
                          "wrapS": _CLAMP, "wrapT": _CLAMP}],
            "accessors": self._accessors,
            "bufferViews": self._views,
            "buffers": [{"byteLength": self._size}],
        }
        text = json.dumps(document, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        total = 12 + 8 + len(text) + 8 + self._size
        if total > _MAX_BYTES:
            raise ValueError(tr("The file would exceed the 4 GB limit of GLB."))
        finished = os.path.join(self._folder, "scene.glb")
        with open(finished, "wb") as file, open(self._body_path, "rb") as source:
            file.write(struct.pack("<4sII", b"glTF", 2, total))
            file.write(struct.pack("<I4s", len(text), b"JSON") + text)
            file.write(struct.pack("<I4s", self._size, b"BIN\0"))
            shutil.copyfileobj(source, file, 1024 * 1024)
        os.remove(self._body_path)
        os.replace(finished, output_path)
        return output_path
