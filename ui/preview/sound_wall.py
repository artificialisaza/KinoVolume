"""The sound of the film as a surface beside the volume, along the same line of time."""

from dataclasses import dataclass

import numpy as np
import pyvista as pv

from ui.preview import sound_picture
from ui.preview.sound_picture import TONES
from ui.preview.texture_tiles import grid_mesh

GROUND_LEFT, GROUND_RIGHT = "On the ground, left", "On the ground, right"
UPRIGHT_LEFT, UPRIGHT_RIGHT = "Upright, left", "Upright, right"
BELOW, ABOVE = "Below", "Above"
#: As the viewer of the first frame sees it, for whom +x is on the left
PLACES = (GROUND_LEFT, GROUND_RIGHT, UPRIGHT_LEFT, UPRIGHT_RIGHT, BELOW, ABOVE)

_GAP = 0.06          # between volume and sound, as part of the picture's height
_PARTS = 400         # pieces of a surface along a bent line


@dataclass(frozen=True)
class SoundLook:
    """How the sound is shown; nothing of it changes the volume except *fade*."""

    kind: str = TONES
    place: str = GROUND_LEFT
    size: float = 0.6        # of the surface, 1 is the height of a picture
    fade: float = 0.0        # how much quiet moments of a filled volume disappear


def edges(place, width, height, size):
    """The two ends of the surface in a picture: ``(low tones, high tones)``."""
    gap, reach = _GAP * height, size * height
    middle, half = width / 2, reach / 2
    return {
        GROUND_LEFT: ((width + gap, 0.0), (width + gap + reach, 0.0)),
        GROUND_RIGHT: ((-gap, 0.0), (-gap - reach, 0.0)),
        UPRIGHT_LEFT: ((width + gap, 0.0), (width + gap, reach)),
        UPRIGHT_RIGHT: ((-gap, 0.0), (-gap, reach)),
        BELOW: ((middle + half, -gap), (middle - half, -gap)),
        ABOVE: ((middle + half, height + gap), (middle - half, height + gap)),
    }[place]


class SoundWall:
    """The actor.  Nothing here draws the scene."""

    def __init__(self, plotter):
        self._plotter = plotter
        self._actor = None
        self._outward = None     # the way from the volume to the surface
        self._face = None        # where along it the surface begins; None for a bent line
        self._middle = None

    @property
    def shown(self):
        return self._actor is not None

    def actors(self):
        return [self._actor] if self._actor is not None else []

    def corners(self):
        """Of the box around it, for a camera that has to see it all; empty without one."""
        if self._actor is None:
            return ()
        bounds = np.reshape(self._actor.GetBounds(), (3, 2))
        return np.array(np.meshgrid(*bounds)).reshape(3, -1).T

    def clear(self):
        if self._actor is not None:
            self._plotter.remove_actor(self._actor, reset_camera=False, render=False)
        self._actor = None

    def show(self, sound, moments, look, size, placed, straight, on_light):
        """*size* is that of a picture, ``placed(z)`` says where frames stand."""
        self.clear()
        low, high = edges(look.place, *size, look.size)
        along = np.linspace(0, 1, 2 if straight else _PARTS)
        places = placed(moments.start + along * (moments.end - moments.start))
        ends = [places.at(x - size[0] / 2, y - size[1] / 2) for x, y in (low, high)]

        def position(u, v):
            column = np.rint(np.asarray(u) * (len(along) - 1)).astype(int)
            v = np.asarray(v)[..., None]
            return (1 - v) * ends[0][column] + v * ends[1][column]

        points, quads, u, v = grid_mesh(position, along, (0.0, 1.0))
        mesh = pv.PolyData(points, quads)
        mesh.active_texture_coordinates = np.column_stack([u, v]).astype(np.float32)
        image = sound_picture.picture(sound, moments, look.kind, on_light)
        texture = pv.numpy_to_texture(image)
        texture.MipmapOn()  # fine lines would sparkle from far away
        texture.InterpolateOn()
        self._actor = self._plotter.add_mesh(
            mesh, texture=texture, smooth_shading=False, lighting=False,
            name="sound", reset_camera=False, render=False)
        self._outward = np.array({GROUND_LEFT: (1, 0, 0), UPRIGHT_LEFT: (1, 0, 0),
                                  GROUND_RIGHT: (-1, 0, 0), UPRIGHT_RIGHT: (-1, 0, 0),
                                  BELOW: (0, -1, 0), ABOVE: (0, 1, 0)}[look.place], float)
        self._face = float(self._outward @ (*low, 0.0)) if straight else None
        self._middle = points.mean(axis=0)

    def arrange(self, pose, middle):
        """Draw before the planes of the volume or after them, whichever is behind.

        *middle* is that of the volume.  Right for a straight one, close for a bent one.
        """
        if self._actor is None:
            return
        back = pose.axes()[2]
        if self._face is None:
            nearer = np.subtract(self._middle, middle) @ back > 0
        elif pose.parallel:
            nearer = self._outward @ back > 0
        else:
            nearer = self._outward @ np.asarray(pose.position) > self._face
        props = self._plotter.renderer.GetViewProps()
        props.RemoveItem(self._actor)
        if nearer:
            props.AddItem(self._actor)
        else:
            props.InsertItem(-1, self._actor)

