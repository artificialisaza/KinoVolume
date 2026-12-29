"""Which frames a Fill volume shows, and where each one stands.

The 3D preview and the exported file are both built from :func:`build_layout`,
so they can't disagree.  No Qt or VTK here.
"""

import os
from dataclasses import dataclass

from export import time_shape
from export.time_shape import TimeShape

# Depth at spacing 1x, as a share of the picture's longest side.
_DEPTH_SHARE = 0.4
_DEFAULT_STEP = 10

_FRAME_EXTENSIONS = {".png": "png", ".tiff": "tiff", ".tif": "tiff"}


@dataclass(frozen=True)
class FillLayout:
    """Planes from front (z = 0, the first frame) to back (z = depth).

    That is how they stand while time is a straight line.  *shape* bends the line;
    :meth:`placed` says where the planes stand then.
    """

    frame_indices: tuple  # positions in the sorted list of frame files
    z: tuple              # one value per plane, in picture pixels
    width: float
    height: float
    depth: float
    picture_flipped: bool = False  # the "Invert time" button in Fill
    shape: TimeShape = TimeShape()

    def placed(self, z=None):
        """The planes as a :class:`~export.time_shape.Placed`, or others at *z*."""
        return time_shape.placed(self.shape, self.width, self.height, self.depth,
                                 self.z if z is None else z)

    @property
    def box(self):
        """Width, height and depth of the whole volume."""
        return time_shape.bounds(self.shape, self.width, self.height, self.depth)

    @property
    def length(self):
        """How long the line of time is; the depth if it is straight."""
        return time_shape.length(self.shape, self.width, self.height, self.depth)


def list_frames(frames_dir, expected=None):
    """Sorted frame files.  *expected* ignores leftovers of a longer run.

    If PNG and TIFF runs share the folder, the most recent run is used.
    """
    runs = {}
    if os.path.isdir(frames_dir):
        for name in sorted(os.listdir(frames_dir)):
            kind = _FRAME_EXTENSIONS.get(os.path.splitext(name)[1].lower())
            if kind and name.startswith("frame_"):
                runs.setdefault(kind, []).append(os.path.join(frames_dir, name))
    if not runs:
        return []
    paths = max(runs.values(), key=lambda run: os.path.getmtime(run[0]))
    return paths[:expected] if expected else paths


def select_frames(n_total, count):
    """*count* positions spread evenly over *n_total*, with both ends."""
    if n_total < 1:
        return ()
    count = min(max(1, int(count)), n_total)
    if count == 1:
        return (0,)
    gaps = count - 1
    return tuple((2 * i * (n_total - 1) + gaps) // (2 * gaps) for i in range(count))


def count_from_step(n_total, step):
    """How many planes "every *step* frames" means."""
    step = max(1, int(step))
    if step > 1 and n_total // step < 2:
        step = max(1, n_total // 10)  # the step is too large for this clip
    return max(1, len(range(0, n_total, step)))


def build_layout(width, height, n_total, count, depth_factor=1.0,
                 picture_flipped=False, shape=TimeShape()):
    """Place *count* of *n_total* frames.  A plane's depth follows its time."""
    depth = _DEPTH_SHARE * max(width, height, 1.0) * depth_factor
    indices = select_frames(n_total, count)
    last = max(1, n_total - 1)
    return FillLayout(
        frame_indices=indices,
        z=tuple(depth * index / last for index in indices),
        width=float(width), height=float(height), depth=float(depth),
        picture_flipped=bool(picture_flipped), shape=shape,
    )


def default_count(n_total):
    """How many planes a new volume starts with: about every tenth frame."""
    return count_from_step(n_total, _DEFAULT_STEP)


def length_factor(n_total, count, spacing, keep_length=True):
    """The depth factor behind the count and spacing sliders.

    With *keep_length*, *spacing* scales the whole volume and the count only
    changes how densely it is filled.  Without it, *spacing* scales the gap
    between two planes, so more planes make a longer volume.  Both agree at
    the default count.
    """
    if keep_length:
        return spacing
    return spacing * _gaps_ratio(n_total, count)


def convert_spacing(n_total, count, spacing, keep_length):
    """*spacing* restated after switching to *keep_length*, for the same picture."""
    ratio = _gaps_ratio(n_total, count)
    return spacing * ratio if keep_length else spacing / ratio


def _gaps_ratio(n_total, count):
    shown = min(max(2, count), max(2, n_total))
    return (shown - 1) / max(1, default_count(n_total) - 1)


def layout_from_settings(dimensions, n_frames, count, spacing, keep_length=True,
                         picture_flipped=False, shape=TimeShape()):
    """The layout for the sliders.  A *count* of 0 means the default."""
    count = count or default_count(n_frames)
    return build_layout(
        float(dimensions["width"]), float(dimensions["height"]), n_frames, count,
        length_factor(n_frames, count, spacing, keep_length), picture_flipped, shape)
