"""Recognise a film, and find its file again on this computer.

A project keeps a fingerprint of each film.  Where the file is stays in the app's own
settings, so that a project can be shared.
"""

import hashlib
import os
from dataclasses import dataclass
from fractions import Fraction

import cv2

from lab import LabError
from lab.model import SourceRef, now
from lab.units import frame_rate
from models.video_source import VideoSource
from utils import settings
from utils.find_video import describe_video, differences
from utils.language import tr

_SAMPLE = 1 << 20               # bytes at the start, in the middle and at the end
_SETTING = "lab_films"          # fingerprint -> path
_CHECKED_FRAMES = 120           # in a row, at each of _CHECKED_PLACES
_CHECKED_PLACES = 3
_TOLERANCE = 0.25               # of a frame: rounded time stamps aren't uneven ones


def fingerprint(path):
    """SHA-256 of the size and three samples: quick, also for a film of 50 GB."""
    size = os.path.getsize(path)
    digest = hashlib.sha256(str(size).encode())
    with open(path, "rb") as file:
        for place in (0, max(0, (size - _SAMPLE) // 2), max(0, size - _SAMPLE)):
            file.seek(place)
            digest.update(file.read(_SAMPLE))
    return digest.hexdigest()


def describe_film(path):
    """A new :class:`SourceRef` for the film at *path*, which is remembered."""
    try:
        with VideoSource(path) as video:
            source = SourceRef(
                name=os.path.basename(path), fingerprint=fingerprint(path),
                size_bytes=os.path.getsize(path), fps=frame_rate(video.fps),
                frame_count=video.frame_count, width=video.width, height=video.height,
                pixel_aspect=_pixel_aspect(path), variable_rate=has_variable_rate(path))
    except (OSError, ValueError) as error:
        raise LabError(tr("{basename} can't be used: {error}", basename=os.path.basename(path),
                          error=error)) from None
    remember(source, path)
    return source


def _pixel_aspect(path):
    video = cv2.VideoCapture(path)
    width, height = (video.get(name) for name in (cv2.CAP_PROP_SAR_NUM, cv2.CAP_PROP_SAR_DEN))
    video.release()
    return Fraction(int(width), int(height)) if width > 0 and height > 0 else Fraction(1)


def has_variable_rate(path):
    """Whether frames don't follow each other evenly, so that frame / fps isn't true time.

    Reads some frames in a row at a few places.  Jumping can't show it: the video
    library works out where to jump from the average speed.
    """
    video = cv2.VideoCapture(path)
    try:
        fps, count = video.get(cv2.CAP_PROP_FPS), int(video.get(cv2.CAP_PROP_FRAME_COUNT))
        if fps <= 0:
            return True
        length = 1000.0 / fps
        for place in range(_CHECKED_PLACES):
            first = max(0, (count - _CHECKED_FRAMES) * place // (_CHECKED_PLACES - 1))
            if place:
                video.set(cv2.CAP_PROP_POS_FRAMES, first)
            began = None
            for index in range(min(_CHECKED_FRAMES, count - first)):
                if not video.grab():
                    break
                time = video.get(cv2.CAP_PROP_POS_MSEC)
                began = time if began is None else began
                if abs(time - began - index * length) > _TOLERANCE * length + 1.0:
                    return True
        return False
    finally:
        video.release()


@dataclass(frozen=True)
class Comparison:
    """How a file differs from a film.  With *serious* ones, frames don't correspond."""

    same_file: bool
    serious: tuple = ()
    other: tuple = ()

    @property
    def needs_consent(self):
        return not self.same_file

    def text(self):
        reasons = self.serious + self.other or (tr("the content of the file is different"),)
        return tr("This is another file: ") + "; ".join(reasons) + "."


def compare(source, path):
    """Whether *path* is the film *source*.  Raises :class:`LabError` if it can't be read."""
    try:
        if source.fingerprint and fingerprint(path) == source.fingerprint:
            return Comparison(True)
        serious, other = differences(_as_info(source), path)
    except (OSError, ValueError) as error:
        raise LabError(tr("{basename} can't be used: {error}", basename=os.path.basename(path),
                          error=error)) from None
    return Comparison(False, tuple(serious), tuple(other))


def _as_info(source):
    return {"frame_count": source.frame_count, "width": source.width, "height": source.height,
            "fps": float(source.fps), "size_bytes": source.size_bytes or None}


def accept_other_file(history, source_id, path, comparison):
    """Use another file for a film because the user said so; the project notes it."""
    source = history.project.sources[source_id]
    found = describe_film(path)
    history.change(
        source_id, text=tr("Use another file"),
        name=found.name, fingerprint=found.fingerprint, size_bytes=found.size_bytes,
        fps=found.fps, frame_count=found.frame_count, width=found.width, height=found.height,
        pixel_aspect=found.pixel_aspect, variable_rate=found.variable_rate,
        accepted=source.accepted + ({
            "when": now(), "instead_of": source.name, "was": source.fingerprint,
            "differences": list(comparison.serious + comparison.other)},))


def remember(source, path):
    """Note on this computer where a film is."""
    places = settings.load_setting(_SETTING, {})
    places = places if isinstance(places, dict) else {}
    settings.save_setting(_SETTING, {**places, source.fingerprint: os.path.abspath(path)})


def find_film(source, folders=()):
    """The path of a film: where it was last, or under its name in *folders*.

    Only the very same file counts; None if it isn't there.
    """
    places = settings.load_setting(_SETTING, {})
    known = places.get(source.fingerprint) if isinstance(places, dict) else None
    for path in [known, *(os.path.join(folder, source.name) for folder in folders)]:
        if path and os.path.isfile(path) and compare(source, path).same_file:
            if path != known:
                remember(source, path)
            return path
    return None


def matches_video(source, video):
    """A quick look whether an open film can be *source*, without reading the file."""
    info = describe_video(video, include_path=False)
    return (info.get("frame_count"), info.get("width"), info.get("height"),
            info.get("size_bytes")) == (source.frame_count, source.width, source.height,
                                        source.size_bytes)
