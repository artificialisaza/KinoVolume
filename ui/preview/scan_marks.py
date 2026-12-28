"""What a scan adds to the 3D view: outline, number, handle and a film frame.

Nothing else may change these actors.  They come and go with the scan.
"""

import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkBillboardTextActor3D

_COLOR = "#e07050"
_HELD = "#ffffff"
_LINES = {"outline": 2.5, "rail": 1.5}  # width in pixels
_FONT = 18
RAIL = 1.04   # the handle runs along the volume, this far out in picture widths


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

    def start(self, dims):
        """Add everything for a volume of this size, still at depth 0."""
        self.clear()
        width, height, depth = map(float, dims)
        corners = np.array([[0, 0, 0], [width, 0, 0], [width, height, 0], [0, height, 0]],
                           np.float32)
        self._corner = width, height
        self._rail = width * RAIL
        self._add("outline", pv.PolyData(corners, lines=np.array([5, 0, 1, 2, 3, 0])))
        self._add("rail", pv.PolyData(np.array([[self._rail, 0, 0], [self._rail, 0, depth]]),
                                      lines=np.array([2, 0, 1])), opacity=0.6)
        self._add("handle", pv.Sphere(
            radius=0.022 * max(width, height), center=(self._rail, 0.0, 0.0),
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

    def place(self, x, z, handle_z, text):
        """The frame stands at (*x*, *z*), the handle at *handle_z*."""
        self._actors["outline"].SetPosition(x, 0.0, z)
        self._actors["handle"].SetPosition(0.0, 0.0, handle_z)
        if "film" in self._actors:
            self._actors["film"].SetPosition(x, 0.0, z)
        self._number.SetPosition(x + self._corner[0], self._corner[1], z)
        self._number.SetInput(text)

    def show(self, outline, number, handle):
        self._actors["outline"].SetVisibility(outline)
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

    def handle_point(self, z):
        return np.array([self._rail, 0.0, z])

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
