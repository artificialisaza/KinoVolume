"""Describe a film in the metadata, find its file again and compare the two."""

import os

from models.video_source import VideoSource
from utils.language import tr


def describe_video(video, include_path=True):
    """What ``metadata.json`` keeps about a film.

    The full path can contain the user's name, so it's optional.
    """
    if video is None or not video.file_path:
        return {"filename": ""}
    info = {
        "filename": os.path.basename(video.file_path),
        "fps": float(video.fps),
        "frame_count": int(video.frame_count),
        "width": int(video.width),
        "height": int(video.height),
        "resolution": {"width": int(video.width), "height": int(video.height)},
    }
    try:
        info["size_bytes"] = os.path.getsize(video.file_path)
    except OSError:
        pass
    if include_path:
        info["path"] = os.path.abspath(video.file_path)
    return info


def differences(info, path):
    """How the film at *path* differs from the described one.

    Returns ``(serious, other)``, two lists of sentences.  A film with a serious
    difference has other frames under the same numbers.  Raises ``ValueError``
    if it can't be opened.
    """
    with VideoSource(path) as video:
        found = describe_video(video)
    serious, other = [], []
    if info.get("frame_count") not in (None, found["frame_count"]):
        serious.append(tr("it has {found} frames instead of {info}", found=found['frame_count'],
                          info=info['frame_count']))
    if info.get("width") and (info["width"], info["height"]) != (
            found["width"], found["height"]):
        serious.append(tr("it measures {found} × {found2} instead of {info} × {info2}",
                          found=found['width'], found2=found['height'], info=info['width'],
                          info2=info['height']))
    if info.get("fps") and abs(info["fps"] - found["fps"]) > 0.01:
        other.append(tr("it runs at {found:.6g} fps instead of {info:.6g}", found=found['fps'],
                        info=info['fps']))
    if info.get("size_bytes") not in (None, found.get("size_bytes")):
        other.append(tr("the file has another size"))
    return serious, other


def find_video(info, folder):
    """Look at the known path, then beside the results.

    Returns ``(path, note)``.  The path is None if nothing suitable was found;
    the note says why, or what is different about the film that was found.
    """
    name = info.get("filename") or ""
    places = [info.get("path")]
    if name:
        folder = os.path.abspath(folder)
        places += [os.path.join(folder, name), os.path.join(os.path.dirname(folder), name)]
    note = tr("{value} wasn't found", value=name or tr('The video'))
    for path in places:
        if not path or not os.path.isfile(path):
            continue
        try:
            serious, other = differences(info, path)
        except ValueError:
            note = tr("{name} can't be opened", name=name)
            continue
        if not serious:
            return path, f"{name}: {', '.join(other)}" if other else ""
        note = tr("{name} was found but is a different film: {join}", name=name,
                  join=', '.join(serious))
    return None, note
