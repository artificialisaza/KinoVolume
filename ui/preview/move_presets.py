"""Ready-made moves.  Each one only sets keyframes, so it can be changed later.

No Qt and no VTK here.  :data:`PRESETS` is the whole list; add new moves there.
"""

from dataclasses import dataclass, replace
from typing import Callable

import numpy as np

from ui.preview import camera_math as cm
from ui.preview.motion_timeline import FLOW, Keyframe, Move
from utils.language import tr


@dataclass(frozen=True)
class Scene:
    """What a move has to know about the volume on screen."""

    dims: tuple
    pose: cm.CameraPose
    aspect: float               # width by height of the video
    can_scan: bool = False
    spacing: float | None = None  # None unless the volume is a stack of frames
    least: float | None = None    # None unless only some parts of the frames are visible

    @property
    def is_fill(self):
        return self.spacing is not None

    def around(self, yaw=None, pitch=None, dims=None, view_angle=None):
        """The whole volume, from the present direction unless told otherwise."""
        now_yaw, now_pitch, _ = cm.angles(self.pose)
        like = cm.from_angles(
            (0, 0, 0), 1, now_yaw if yaw is None else yaw,
            now_pitch if pitch is None else pitch,
            view_angle=view_angle or self.pose.view_angle, parallel=self.pose.parallel)
        return cm.fit(dims or self.dims, like, self.aspect)

    def around_any(self, yaws, pitch=None):
        """Poses that all show the whole volume, from the same distance."""
        poses = [self.around(yaw, pitch) for yaw in yaws]
        far = max(pose.distance for pose in poses)
        return [cm.dolly(pose, pose.distance / far) for pose in poses]


def _yaw(scene):
    return cm.angles(scene.pose)[0]


def _all_round(scene):
    """Four poses for one full turn; the narrowest side decides the distance."""
    first = _yaw(scene)
    every = scene.around_any([first + 15 * i for i in range(24)])
    return every[::6]


def _turntable(scene):
    # 90 degrees at a time: from 0 straight to 360 there would be nothing to turn
    return Move(length=12, loop=True, keyframes=tuple(
        Keyframe(3.0 * i, pose, easing="Linear")
        for i, pose in enumerate(_all_round(scene))))


def _scan_through(scene):
    return Move(length=8, keyframes=(
        Keyframe(0, scene.pose, 0.0, easing="Linear"), Keyframe(8, scene.pose, 1.0)))


def _orbit_with_scan(scene):
    scan = (0.0, 0.5, 1.0, 0.5)
    return Move(length=16, loop=True, keyframes=tuple(
        Keyframe(4.0 * i, pose, scan[i], easing="Linear")
        for i, pose in enumerate(_all_round(scene))))


def _fly_through(scene):
    start = scene.around(0, 0)
    depth = scene.dims[2]
    # To just before the last frame, always looking the same way
    way = 0.97 * depth - start.position[2]
    return Move(length=12, keyframes=(
        Keyframe(0, start), Keyframe(12, cm.move_focal(
            start, np.add(start.focal, (0, 0, way))))))


def _rise(scene):
    # Halfway up the volume looks larger than from either end
    top = scene.around(0, 90)
    return Move(length=8, keyframes=(
        Keyframe(0, scene.around(0, 0), easing=FLOW),
        Keyframe(3.5, scene.around(0, 45), easing=FLOW), Keyframe(7, top), Keyframe(8, top)))


def _accordion(scene):
    def at(t, spacing):
        width, height, depth = scene.dims
        dims = width, height, depth * spacing / scene.spacing
        # Seen around the middle of the volume as it is now
        pose = cm.move_focal(scene.around(dims=dims), np.divide(scene.dims, 2))
        return Keyframe(t, pose, spacing=spacing)
    return Move(length=10, loop=True, keyframes=(at(0, 0.1), at(5, 5.0)))


def _build(scene):
    return Move(length=10, look={"mode": "Build"}, keyframes=(
        Keyframe(0, scene.pose, 0.0, easing="Linear"), Keyframe(9, scene.pose, 1.0),
        Keyframe(10, scene.pose, 1.0)))


def _peel(scene):
    return Move(length=10, look={"mode": "Peel"}, keyframes=(
        Keyframe(0, scene.pose, 0.0, easing="Linear"), Keyframe(9, scene.pose, 1.0),
        Keyframe(10, scene.pose, 1.0)))


def _dissolve(scene):
    return Move(length=10, loop=True, keyframes=(
        Keyframe(0, scene.pose, least=0.0), Keyframe(0.5, scene.pose, least=0.0),
        Keyframe(4.5, scene.pose, least=scene.least),
        Keyframe(6, scene.pose, least=scene.least)))


def _dolly_zoom(scene):
    near = replace(scene.around(view_angle=65), parallel=False)
    # The same size at the focal point through a much longer lens
    far = cm.dolly(replace(near, view_angle=6.0), 1)
    far = cm.dolly(far, far.parallel_scale / near.parallel_scale)
    return Move(length=8, keyframes=(Keyframe(0, near), Keyframe(8, far)))


def _face_to_volume(scene):
    yaw, pitch, _ = cm.angles(cm.home(scene.dims))
    front, home = scene.around(0, 0), scene.around(yaw, pitch)
    return Move(length=8, keyframes=(
        Keyframe(0, front), Keyframe(1.5, front), Keyframe(7, home), Keyframe(8, home)))


def _swing(scene):
    first = _yaw(scene)
    pitch = cm.angles(scene.pose)[1]
    poses = scene.around_any([first, first + 12, first - 12], pitch)
    return Move(length=8, loop=True, keyframes=tuple(
        Keyframe(2.0 * i, pose, easing=FLOW)
        for i, pose in enumerate((poses[0], poses[1], poses[0], poses[2]))))


@dataclass(frozen=True)
class Preset:
    use: str          # what it's good for
    make: Callable
    needs: str = ""   # "scan", "fill" or "parts"

    def missing(self, scene):
        """Why this scene can't show the move, or nothing."""
        if self.needs == "scan" and not scene.can_scan:
            return tr("This result has no frames to scan through")
        if self.needs == "fill" and not scene.is_fill:
            return tr("Needs a Fill volume, which is made of separate frames")
        if self.needs == "parts" and scene.least is None:
            return (tr("Needs a Fill volume with something else than “Everything” chosen in the "
                       "list “Show”"))
        return ""


PRESETS = {
    "Turntable": Preset(tr("One turn that repeats without a seam"), _turntable),
    "Scan through": Preset(tr("Shows the inside from front to back"), _scan_through, "scan"),
    "Orbit with scan": Preset(
        tr("A slow turn while a frame goes through the volume and back"), _orbit_with_scan, "scan"),
    "Fly through time": Preset(tr("Goes into the film, from the first frame to the last"),
                               _fly_through),
    "Rise": Preset(tr("From the picture in front to the pattern of time on top"), _rise),
    "Accordion": Preset(tr("From a solid block to separate frames and back"), _accordion, "fill"),
    "Build up": Preset(tr("Shows how the volume is made, frame by frame"), _build, "fill"),
    "Peel": Preset(tr("Takes frames off to uncover a later moment"), _peel, "fill"),
    "Dissolve": Preset(tr("Whole frames melt down to the parts chosen in “Show” and come back"),
                       _dissolve, "parts"),
    "Dolly zoom": Preset(tr("Flattens the perspective while the size stays the same"),
                         _dolly_zoom),
    "Face to volume": Preset(tr("Starts on the flat picture and turns to show its depth"),
                             _face_to_volume),
    "Swing": Preset(tr("A little movement from side to side for a still picture"), _swing),
}


def make(name, scene):
    """The move of :data:`PRESETS` for this scene."""
    preset = PRESETS[name]
    missing = preset.missing(scene)
    if missing:
        raise ValueError(missing)
    return replace(preset.make(scene), name=tr(name), dims=tuple(map(float, scene.dims)))
