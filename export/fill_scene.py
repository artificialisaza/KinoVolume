"""Which frames a Fill volume shows, and where each one stands.

The 3D preview and the exported file are both built from :func:`build_layout`,
so they can't disagree.  No Qt or VTK here.
"""

import os
from dataclasses import dataclass

# Depth at spacing 1x, as a share of the picture's longest side.
_DEPTH_SHARE = 0.4

_FRAME_EXTENSIONS = {".png": "png", ".tiff": "tiff", ".tif": "tiff"}


@dataclass(frozen=True)
class FillLayout:
    """Planes from front (z = 0, the first frame) to back (z = depth)."""

    frame_indices: tuple  # positions in the sorted list of frame files
    z: tuple              # one value per plane, in picture pixels
    width: float
    height: float
    depth: float
    picture_flipped: bool = False  # the "Invert time" button in Fill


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
                 picture_flipped=False):
    """Place *count* of *n_total* frames.  A plane's depth follows its time."""
    depth = _DEPTH_SHARE * max(width, height, 1.0) * depth_factor
    indices = select_frames(n_total, count)
    last = max(1, n_total - 1)
    return FillLayout(
        frame_indices=indices,
        z=tuple(depth * index / last for index in indices),
        width=float(width), height=float(height), depth=float(depth),
        picture_flipped=bool(picture_flipped),
    )


def spacing_factor(label):
    """``"3×"`` → 3.0"""
    try:
        return float(str(label).rstrip("×"))
    except ValueError:
        return 1.0


def layout_from_settings(dimensions, n_frames, density_mode, step, spacing,
                         picture_flipped=False):
    """The layout for the density and spacing menus."""
    step = step if density_mode == "Every N frames" else 1
    return build_layout(
        float(dimensions["width"]), float(dimensions["height"]), n_frames,
        count_from_step(n_frames, step), spacing_factor(spacing), picture_flipped)
