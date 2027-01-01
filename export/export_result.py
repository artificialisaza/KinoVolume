"""Writes the files that belong to a generated result.  No Qt here.

Everything takes plain data and runs in any thread.  ``progress(done, total)``
is called between steps; an exception raised in it (see :class:`Cancelled`)
stops the export.  Files are written in a hidden folder first and moved into
place at the end, so a stopped export leaves the existing files as they were.
"""

import logging
import os
import tempfile
from dataclasses import asdict

from config import APP_NAME
from export.fill_mesh import SMOOTH_EDGES, export_fill
from export.fill_scene import layout_from_settings, list_frames
from export.loaded_pictures import LoadedPictures
from export.mesh_exporter import MeshExporter
from export.orthogonal_view import export_orthogonal, save_frames
from models.result import result_kind, result_views
from utils.language import tr

logger = logging.getLogger(__name__)

_NAMES = {
    "cuboid_void": "cuboid", "cuboid_fill": "cuboid_fill", "cylinder": "cylinder",
    "orthogonal": "orthogonal", "slittear": "slittear",
    "slitscan_planar": "slitscan_planar",
}


class Cancelled(Exception):
    """Raised by a progress function to stop an export."""


def _no_progress(done, total):
    pass


def has_mesh(result):
    """Whether a 3D file belongs to *result*."""
    return result_kind(result) in _NAMES


def export_result(result, extension, pictures=None, progress=_no_progress, **options):
    """Write the ``glb``, ``obj`` or ``pdf`` of *result* into its folder.

    Returns the path, or None if this kind of result has no such file.
    options: those of :func:`export_pdf`, or fill_count, fill_spacing and
        fill_lock_length for a Fill volume.
    """
    pictures = pictures or LoadedPictures()
    if extension == "pdf":
        return export_pdf(result, pictures, progress, **options)
    if not has_mesh(result):
        return None
    path = os.path.join(result["output_dir"], f"{_NAMES[result_kind(result)]}.{extension}")
    kind = result_kind(result)
    if kind == "cuboid_fill":
        paths = list_frames(result["frames_dir"], result["dimensions"]["depth"])
        layout = layout_from_settings(
            result["dimensions"], len(paths), options.get("fill_count", 0),
            options.get("fill_spacing", 1.0), options.get("fill_lock_length", True))
        return save_fill(result, path, paths, layout, progress=progress)
    if kind == "orthogonal":
        return _write_orthogonal(result, path, result.get("display_frames") or {},
                                 pictures, progress)
    write = {"cuboid_void": _write_faces, "cylinder": _write_faces,
             "slittear": _write_slittear, "slitscan_planar": _write_planar}[kind]
    with _moved_into_place(path) as partial:
        write(result, partial, pictures, progress)
        progress(1, 1)  # the last chance to cancel
    return path


class _moved_into_place:
    """Gives a path in a hidden folder and moves what was written on success."""

    def __init__(self, path):
        self._folder, self._name = os.path.split(path)

    def __enter__(self):
        self._partial = tempfile.TemporaryDirectory(prefix=".kinovolume_", dir=self._folder)
        return os.path.join(self._partial.name, self._name)

    def __exit__(self, error, *_):
        try:
            if error is None:
                # The main file last: once it's there, its textures are too
                for name in sorted(os.listdir(self._partial.name),
                                   key=lambda name: name == self._name):
                    os.replace(os.path.join(self._partial.name, name),
                               os.path.join(self._folder, name))
        finally:
            self._partial.cleanup()


def _read_all(result, pictures, progress):
    faces = {}
    count = len(result["face_paths"])
    for done, (name, path) in enumerate(result["face_paths"].items()):
        progress(done, 2 * count)  # reading is about half of the work
        faces[name] = pictures.read(path)
    progress(count, 2 * count)
    return faces


def _write_faces(result, path, pictures, progress):
    faces = _read_all(result, pictures, progress)
    exporter, dimensions = MeshExporter(), result["dimensions"]
    is_obj = path.endswith(".obj")
    if result_kind(result) == "cylinder":
        write = exporter.export_cylinder_obj if is_obj else exporter.export_cylinder_gltf
        write(faces, dimensions, path)
    elif is_obj:
        exporter.export_obj(faces, dimensions, path, face_paths=result["face_paths"])
    else:
        exporter.export_gltf(faces, dimensions, path)


def _write_slittear(result, path, pictures, progress):
    exporter = MeshExporter()
    write = exporter.export_slittear_obj if path.endswith(".obj") else exporter.export_slittear_gltf
    picture = pictures.read_rgb(result["image_path"])
    progress(1, 2)
    write(picture, result.get("rasterized_lines", []), result.get("line_pixel_counts", []),
          result.get("frames_processed", 1), result.get("frame_width", 1920),
          result.get("frame_height", 1080), path)


def _write_planar(result, path, pictures, progress):
    exporter = MeshExporter()
    write = (exporter.export_slitscan_planar_obj if path.endswith(".obj")
             else exporter.export_slitscan_planar_gltf)
    picture = pictures.read_rgb(result["image_path"])
    progress(1, 2)
    write(picture, result.get("scan_direction", "L→R"), result.get("mask_type", "Vertical"),
          result.get("frame_width", 1920), result.get("frame_height", 1080),
          result.get("frames_processed", 1), path,
          **{side: result.get(side, 0)
             for side in ("mask_left", "mask_right", "mask_top", "mask_bottom")})


def _write_orthogonal(result, path, files, pictures, progress):
    with _moved_into_place(path) as partial:
        export_orthogonal(partial, result, files, read=pictures.read_rgb,
                          target=os.path.dirname(path), progress=progress)
        progress(1, 1)
    return path


def save_orthogonal(result, path, frames, video_path, pictures=None, progress=_no_progress):
    """Save the shown *frames* and a 3D file with them; returns their files."""
    from utils.export_metadata import record_display_frames, record_mesh_export

    # Reading the frames and writing them into the file: about half each
    files = save_frames(result, frames, video_path,
                        lambda done, total: progress(done, 2 * total))
    _write_orthogonal(result, path, files, pictures or LoadedPictures(),
                      lambda done, total: progress(total + done, 2 * total))
    _note(result["output_dir"], lambda folder: (
        record_display_frames(folder, frames, files),
        record_mesh_export(folder, {"file": os.path.basename(path),
                                    "frames": sorted(frames)})))
    return files


def save_fill(result, path, paths, layout, edges=None, max_texture=0,
              opacities=None, progress=_no_progress, show=None):
    """Write a Fill file and note in the metadata how it was made."""
    from utils.export_metadata import record_mesh_export

    edges = edges or SMOOTH_EDGES
    start, step = result.get("source_start"), result.get("source_step", 1)
    export_fill(path, paths, layout, edges=edges, max_texture=max_texture,
                opacities=opacities, source_start=start, source_step=step,
                progress=progress, show=show)
    _note(result["output_dir"], lambda folder: record_mesh_export(folder, {
        "file": os.path.basename(path), "planes": len(layout.frame_indices),
        "layers": list(layout.frame_indices),
        "source_start": start, "source_step": step,
        "depth_to_longest_side": layout.depth / max(layout.width, layout.height, 1),
        "picture_flipped": layout.picture_flipped, "edges": edges,
        "max_texture": max_texture,
        "opacity": sorted(set(opacities)) if opacities else [1.0],
        **({"visible_parts": show.to_json()} if show is not None and show.on else {}),
        **({} if layout.shape.is_straight else {"time_shape": layout.shape.to_json()}),
    }))
    return path


def save_print(result, path, paths, layout, how, show=None, colors=False,
               progress=_no_progress):
    """Write a Fill as one solid body for a 3D printer; returns the body."""
    from export import print_file, print_solid
    from utils.export_metadata import record_mesh_export

    # Finding the surface is most of the work; the file is written at the end.
    body = print_solid.make(print_solid.Outlines(paths, show), layout, how, progress, colors)
    print_file.save(body, path, title=os.path.splitext(os.path.basename(path))[0],
                    program=APP_NAME)
    _note(result["output_dir"], lambda folder: record_mesh_export(folder, {
        "file": os.path.basename(path), "for": tr("3D printing"), "colours": bool(colors),
        **asdict(how),
        "size_mm": [round(float(side), 1) for side in body.size],
        "volume_cm3": round(body.volume, 1), "pieces": body.pieces,
        "pieces_left_out": body.left_out, "picture_flipped": layout.picture_flipped,
        **({"visible_parts": show.to_json()} if show is not None and show.on else {}),
        **({} if layout.shape.is_straight else {"time_shape": layout.shape.to_json()}),
    }))
    return body


def _note(folder, record):
    """Write to the metadata of *folder*, if it has any."""
    from utils.export_metadata import METADATA_FILENAME

    if not os.path.exists(os.path.join(folder, METADATA_FILENAME)):
        return
    try:
        record(folder)
    except (OSError, ValueError):
        # The 3D file itself is complete; only the note is missing.
        logger.exception("Could not note the 3D export in the metadata")


def export_pdf(result, pictures=None, progress=_no_progress, paper_size="A4",
               scale_mode="fit"):
    """Write the printable unfold under a free name; None if there is none."""
    from export import unfold_exporter

    if "pdf" not in result_views(result):
        return None
    if result_kind(result) == "cuboid_void":
        write, name = unfold_exporter.export_cuboid_pdf, "cuboid_unfold.pdf"
    else:
        write, name = unfold_exporter.export_cylinder_pdf, "cylinder_unfold.pdf"
    faces = _read_all(result, pictures or LoadedPictures(), progress)
    path = _free_path(os.path.join(result["output_dir"], name))
    with _moved_into_place(path) as partial:
        write(faces, result["dimensions"], partial, paper_size=paper_size,
              video_name=result.get("video_name", ""),
              frame_range=result.get("frame_range", ""), scale_mode=scale_mode)
        progress(1, 1)
    return path


def _free_path(path):
    """Return *path* if it doesn't exist, otherwise with _1, _2, … added."""
    base, extension = os.path.splitext(path)
    number = 0
    while os.path.exists(path):
        number += 1
        path = f"{base}_{number}{extension}"
    return path
