"""What a scan adds to the 3D view: outline, number, handle and a film frame.

Nothing else may change these actors.  They come and go with the scan.
"""

import numpy as np
import pyvista as pv
from vtkmodules.vtkCommonTransforms import vtkTransform
from vtkmodules.vtkRenderingCore import vtkBillboardTextActor3D

_COLOR = "#e07050"
_HELD = "#ffffff"
_LINES = {"outline": 2.5, "rail": 1.5, "beside": 2.5}  # width in pixels
_FONT = 18
RAIL = 1.04   # the handle runs along the volume, this far out in picture widths
_USUAL = 1.05  # the rail changes to another corner if it is so much longer there


class ScanMarks:
    def __init__(self, plotter):
        self._plotter = plotter
        self._actors = {}
        self._number = None
        self._picture = None   # of the film frame
        self._supersampling = 1
        self._scale = 1.0      # of lines and text; larger for large pictures

    @property
    def active(self):
        return bool(self._actors)

    def start(self, width, height, along):
        """Add everything for pictures of this size.

        *along* are places all along the line of time, an
        :class:`~export.time_shape.Placed`; only its ends if the line is straight.
        """
        self.clear()
        corners = np.array([[0, 0, 0], [width, 0, 0], [width, height, 0], [0, height, 0]],
                           np.float32)
        self._size = width, height
        self._handle, rail = _rail(along, width, height)
        self._add("outline", pv.PolyData(corners, lines=np.array([5, 0, 1, 2, 3, 0])))
        self._add("rail", pv.PolyData(rail, lines=np.array([len(rail), *range(len(rail))])),
                  opacity=0.6)
        self._add("handle", pv.Sphere(
            radius=0.022 * max(width, height), center=(0.0, 0.0, 0.0),
            theta_resolution=24, phi_resolution=24))
        self._mesh = pv.PolyData(corners, np.array([4, 0, 1, 2, 3]))
        # Mirrored, because the camera looks from the side where +x is left
        self._mesh.active_texture_coordinates = np.array(
            [[1, 0], [0, 0], [0, 1], [1, 1]], np.float32)
        number = self._number = vtkBillboardTextActor3D()
        number.GetTextProperty().SetFontSize(_FONT)
        number.GetTextProperty().SetColor(pv.Color(_HELD).float_rgb)
        number.GetTextProperty().SetBackgroundColor(0, 0, 0)
        number.GetTextProperty().SetBackgroundOpacity(0.5)
        number.SetDisplayOffset(4, 6)
        number.UseBoundsOff()
        self._plotter.renderer.AddViewProp(number)

    def add_beside(self, line):
        """Another line that goes along with the frame, between two points of its plane."""
        if "beside" in self._actors:
            self._plotter.remove_actor(self._actors.pop("beside"), reset_camera=False,
                                       render=False)
        if line is not None:
            self._add("beside", pv.Line(*[(*point, 0.0) for point in line]))
            self._apply_sizes()

    def _add(self, name, mesh, **look):
        self._actors[name] = self._plotter.add_mesh(
            mesh, color=_COLOR, lighting=False, name=f"scan_{name}", reset_camera=False,
            render=False, **look)

    def clear(self):
        for actor in self._actors.values():
            self._plotter.remove_actor(actor, reset_camera=False, render=False)
        if self._number is not None:
            self._plotter.renderer.RemoveViewProp(self._number)
        self._actors, self._number, self._picture = {}, None, None

    def place(self, frame, moving, text):
        """The frame stands at *frame*, the handle beside *moving*; each is a ``Placed``."""
        transform = vtkTransform()
        transform.SetMatrix(frame.matrices(*self._size)[0].ravel())
        for name in ("outline", "film"):
            if name in self._actors:
                self._actors[name].SetPosition(transform.GetPosition())
                self._actors[name].SetOrientation(transform.GetOrientation())
        self._actors["handle"].SetPosition(self.handle_point(moving))
        if "beside" in self._actors:
            transform.SetMatrix(moving.matrices(*self._size)[0].ravel())
            self._actors["beside"].SetPosition(transform.GetPosition())
            self._actors["beside"].SetOrientation(transform.GetOrientation())
        # On the other side than the handle, which may be up or down
        width, height = self._size
        corner = frame.at(width / 2, -height / 2 if self._handle[1] > 0 else height / 2)
        self._number.SetPosition(corner[0])
        self._number.SetInput(text)

    def show(self, outline, number, handle):
        self._actors["outline"].SetVisibility(outline)
        if "beside" in self._actors:
            self._actors["beside"].SetVisibility(outline)
        self._number.SetVisibility(number)
        for name in ("rail", "handle"):
            self._actors[name].SetVisibility(handle)

    def set_supersampling(self, factor):
        """The picture is drawn this much larger first, which thins lines."""
        self._supersampling = factor
        self._apply_sizes()

    def set_scale(self, scale):
        """Draw lines and text larger, for a picture with more pixels."""
        if scale != self._scale:
            self._scale = scale
            self._apply_sizes()

    def _apply_sizes(self):
        for name, width in _LINES.items():
            if name in self._actors:
                self._actors[name].GetProperty().SetLineWidth(
                    width * self._supersampling * self._scale)
        if self._number is not None:
            self._number.GetTextProperty().SetFontSize(max(1, round(_FONT * self._scale)))
            self._number.SetDisplayOffset(round(4 * self._scale), round(6 * self._scale))

    def hold(self, held):
        """Light up what the mouse has, or would have."""
        color = pv.Color(_HELD if held else _COLOR).float_rgb
        for name in ("outline", "handle"):
            self._actors[name].GetProperty().SetColor(color)

    def handle_point(self, moving):
        """Where the handle is for a frame at *moving*, a ``Placed``."""
        return moving.at(*self._handle)[0]

    def show_picture(self, picture):
        """Put this film frame on the travelling plane."""
        if picture is self._picture:
            return
        self._picture = picture
        texture = pv.numpy_to_texture(picture)
        if "film" in self._actors:
            self._actors["film"].texture = texture
        else:
            self._actors["film"] = self._plotter.add_mesh(
                self._mesh, texture=texture, smooth_shading=False, copy_mesh=False,
                name="scan_film", reset_camera=False, render=False)

    def film_actor(self):
        return self._actors.get("film")


def _rail(along, width, height):
    """``(place beside the middle of a frame, points)`` of the line for the handle.

    Beside the lower edge, on the viewer's left, unless a bend leaves too little room there.
    """
    across = (RAIL - 0.5) * width
    places = [(x, y) for y in (-height / 2, height / 2) for x in (across, -across)]
    lines = [along.at(*place) for place in places]
    lengths = [np.linalg.norm(np.diff(line, axis=0), axis=1).sum() for line in lines]
    best = 0 if lengths[0] * _USUAL >= max(lengths) else int(np.argmax(lengths))
    return places[best], lines[best]
