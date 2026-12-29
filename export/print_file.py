"""Writes a :class:`~export.print_solid.Body` as STL or 3MF, in millimetres.

STL is the oldest format and knows only the shape.  3MF also says that the numbers are
millimetres, and can hold colours (3MF core specification 1.3, materials extension 1.2):
https://github.com/3MFConsortium/spec_core
"""

import os
import struct
import zipfile
from xml.sax.saxutils import escape

import numpy as np

_CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
_MATERIAL = "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"
_START = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
_RELATIONS = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>"""
_LINKS = f"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="{_RELATIONS}">
<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="{_START}"/>
</Relationships>"""
_AT_ONCE = 20000
_COLOR_STEP = 8             # of 256: a file with millions of colours opens nowhere


def save(body, path, title="", program=""):
    """Write *body* to *path* (``.stl`` or ``.3mf``); an existing file is replaced at the end."""
    write = _write_3mf if path.lower().endswith(".3mf") else _write_stl
    partial = f"{path}.partial"
    try:
        write(body, partial, title, program)
        os.replace(partial, path)
    finally:
        if os.path.exists(partial):
            os.remove(partial)
    return path


def bytes_of(triangles, points, extension):
    """About how large the file will be."""
    return 84 + 50 * triangles if extension == "stl" else 12 * triangles + 10 * points


def _write_stl(body, path, title, program):
    corners = body.points[body.triangles].astype("<f4")
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-20)
    rows = np.zeros(len(corners), np.dtype(
        [("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("more", "<u2")]))
    rows["normal"], rows["corners"] = normals, corners
    # A header that begins with "solid" would be taken for the other kind of STL.
    header = f"{program} {title} (mm)".strip().encode("ascii", "replace")[:80]
    with open(path, "wb") as file:
        file.write(header.ljust(80) + struct.pack("<I", len(rows)))
        rows.tofile(file)


def _write_3mf(body, path, title, program):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
        archive.writestr("[Content_Types].xml", _TYPES)
        archive.writestr("_rels/.rels", _LINKS)
        with archive.open("3D/3dmodel.model", "w", force_zip64=True) as file:
            for text in _model(body, title, program):
                file.write(text.encode("utf-8"))


def _model(body, title, program):
    colored = body.colors is not None
    yield ('<?xml version="1.0" encoding="UTF-8"?>\n'
           f'<model unit="millimeter" xml:lang="en-US" xmlns="{_CORE}"'
           + (f' xmlns:m="{_MATERIAL}"' if colored else "") + ">\n"
           f'<metadata name="Title">{escape(title)}</metadata>\n'
           f'<metadata name="Application">{escape(program)}</metadata>\n<resources>\n')
    if colored:
        coarse = np.minimum(np.uint16(body.colors) // _COLOR_STEP * _COLOR_STEP
                            + _COLOR_STEP // 2, 255).astype(np.int64)
        codes, which = np.unique(coarse @ (65536, 256, 1), return_inverse=True)
        yield '<m:colorgroup id="2">\n'
        yield "".join(f'<m:color color="#{code:06X}"/>\n' for code in codes)
        yield "</m:colorgroup>\n"
    yield ('<object id="1" type="model"' + (' pid="2" pindex="0"' if colored else "")
           + ">\n<mesh>\n<vertices>\n")
    yield from _rows('<vertex x="%.3f" y="%.3f" z="%.3f"/>\n', body.points)
    yield "</vertices>\n<triangles>\n"
    if colored:
        yield from _rows(
            '<triangle v1="%d" v2="%d" v3="%d" pid="2" p1="%d" p2="%d" p3="%d"/>\n',
            np.hstack((body.triangles, which.reshape(-1)[body.triangles])))
    else:
        yield from _rows('<triangle v1="%d" v2="%d" v3="%d"/>\n', body.triangles)
    yield ('</triangles>\n</mesh>\n</object>\n</resources>\n<build>\n<item objectid="1"/>\n'
           "</build>\n</model>\n")


def _rows(form, table):
    for begin in range(0, len(table), _AT_ONCE):
        part = table[begin:begin + _AT_ONCE]
        yield (form * len(part)) % tuple(part.ravel().tolist())
