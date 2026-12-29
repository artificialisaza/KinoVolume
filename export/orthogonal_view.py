"""Save an orthogonal volume with the frames that are shown in it.  No Qt here."""

import os
from collections.abc import Mapping

import numpy as np
from PIL import Image

from export.mesh_exporter import MeshExporter
from models.time_map import TimeMap
from models.video_source import VideoSource
from utils.language import tr

FRAMES_FOLDER = "display_frames"


class _Pictures(Mapping):
    """Frame pictures read from their files one at a time."""

    def __init__(self, files):
        self._files = files

    def __getitem__(self, frame):
        return _read(self._files[frame])

    def __iter__(self):
        return iter(self._files)

    def __len__(self):
        return len(self._files)


def _read(path):
    with Image.open(path) as image:
        return np.array(image.convert("RGB"))


def save_frames(result, frames, video_path, progress=lambda done, total: None):
    """Make sure that every one of *frames* is on disk, at full size.

    Returns their files.  Other files in the folder are left alone.
    """
    extension = os.path.splitext(result["vertical_path"])[1] or ".png"
    folder = os.path.join(result["output_dir"], FRAMES_FOLDER)
    known = {int(frame): path for frame, path in (result.get("display_frames") or {}).items()}
    files = {}
    video = None
    try:
        for done, frame in enumerate(sorted(frames)):
            progress(done, len(frames))
            if os.path.exists(known.get(frame, "")):
                files[frame] = known[frame]
                continue
            if video is None:
                if video_path is None:
                    raise ValueError(tr("Frame {frame} isn't saved and the video wasn't found",
                                        frame=frame))
                video = VideoSource(video_path)
            picture = video.get_frame(frame)
            if picture is None:
                raise ValueError(tr("Frame {frame} of the video can't be read", frame=frame))
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, f"frame_{frame:06d}{extension}")
            partial = os.path.join(folder, f".partial{extension}")
            options = {"compression": "tiff_lzw"} if extension.startswith(".tif") else {}
            Image.fromarray(picture).save(partial, **options)
            os.replace(partial, path)
            files[frame] = path
    finally:
        if video is not None:
            video.close()
    return files


def export_orthogonal(path, result, files, read=_read, target=None,
                      progress=lambda done, total: None):
    """Write a .glb or .obj with the two slices and the frames in *files*.

    read:   how to load the two slices, so that they can come from memory
    target: folder that the .obj ends up in, if that isn't the one of *path*
    """
    folder = target or os.path.dirname(path)
    args = (read(result["vertical_path"]), read(result["horizontal_path"]),
            result["slit_position"], result["ortho_position"],
            result["frame_width"], result["frame_height"], result["frames_processed"], path)
    options = {"time_map": TimeMap.from_result(result), "progress": progress}
    if not path.lower().endswith(".obj"):
        MeshExporter().export_orthogonal_gltf(*args, display_frames=files, **options)
        return
    # Few programs read TIFF pictures of an .obj; those are written again as PNG
    names = {frame: os.path.relpath(file, folder).replace(os.sep, "/")
             for frame, file in files.items()
             if file.lower().endswith(".png")
             and os.path.dirname(os.path.dirname(file)) == folder}
    MeshExporter().export_orthogonal_obj(
        *args, display_frames=_Pictures(files), frame_files=names, **options)
