"""Puts the 3D view into the state of a moment, takes pictures, and undoes it all.

Rendering, playing a move and recording go through here.  Nothing else changes
the view on behalf of a film.
"""

import cv2
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkUnsignedCharArray

from export import backdrop
from ui.preview import camera_math as cm
from utils.language import tr

SSAA = 4                  # times larger is what VTK draws with SSAA
_SMOOTH_PIXELS = 9_000_000  # up to here a picture without SSAA is drawn twice as large
_NORMAL_SIDE = 1080       # lines and numbers have their usual size at this height


class SceneDirector:
    """Borrows a :class:`~ui.preview.preview_3d.Preview3D` for a while."""

    def __init__(self, view):
        self._view = view
        self._before = None    # how the view was; None when nothing is borrowed
        self._film = None
        self._window = None    # size and mode of the window before large pictures
        self.aspect = None     # width by height of the video frame shown in the view
        self._shown = None     # the pose that was placed last

    @property
    def active(self):
        return self._before is not None

    # --- the scene -------------------------------------------------------------------

    def begin(self, film):
        """Borrow the view for *film*, which may be another one than before.

        A film has ``evaluate(t)``, ``uses(channel)``, ``look`` and ``dims``.  Its
        poses are those of the video: they say what its frame shows.
        """
        view, scan = self._view, self._view.scan
        again = self._before is not None
        if not again:
            self._shown = None
            self._before = {
                "pose": view.camera.goal(), "spinning": view.camera.is_spinning(),
                "spacing": view.spacing(), "opacity": view.opacity(),
                "least": view.least(), "bend": view.bend(), "dims": view.dims(),
                "scan": scan.on, "position": scan.player.position,
                "look": dict(vars(scan.look)), "repeat": scan.player.repeat,
            }
        view.set_spinning(False)
        view.camera.finish()
        scan.player.pause()
        self._film, before = film, self._before

        def change():
            if again:  # what the last film changed and this one doesn't mention
                self._put_back(before)
                view.camera.jump(before["pose"], draw=False)
            look = {"front": None} if film.look else {}  # its own choice for its mode
            scan.update_look(**{**before["look"], **look, **film.look})
            view.set_scanning(before["scan"] or film.uses("scan"))
        self.quietly(change)

    def follow(self, film):
        """*film* is the borrowed one after a change."""
        now = self._film if self.active else None
        if now is None or (now.look, now.uses("scan")) != (film.look, film.uses("scan")):
            self.begin(film)
        self._film = film

    def show(self, t, draw=True):
        """Put the scene into the state of the moment *t*."""
        view, state = self._view, self._film.evaluate(t)

        def change():
            if state.spacing is not None and view.spacing() is not None:
                view.set_spacing(state.spacing)
            if state.bend is not None:
                view.set_bend(state.bend)
            if state.opacity is not None:
                view.set_opacity(state.opacity)
            if state.least is not None:
                view.set_least(state.least)
            if state.scan is not None:
                view.scan.go_to_part(state.scan)
            if state.pose is not None:
                pose = self.pose_here(state.pose)
                if self._window is None:
                    pose = cm.widen(pose, self._around_frame())
                view.camera.jump(pose, draw=False)
                self._shown = view.camera.goal()
            view.update_planes()
        self.quietly(change)
        if draw:
            view.plotter.render()

    def pose_here(self, pose):
        """A pose of the film around the volume as it is now.

        With the spacing or a bend the middle of the volume moves, and the camera with it.
        """
        dims = self._film.dims
        if dims is None:
            return pose
        shift = (np.array(self._view.dims()) - dims) / 2
        return cm.move_focal(pose, np.add(pose.focal, shift))

    def pose_in_view(self, dims=None):
        """The pose of the video that shows what the frame in the view contains.

        *dims* is the size of the volume that the film was made for.
        """
        pose = cm.widen(self._view.camera.goal(), 1 / self._around_frame())
        if dims is not None:
            shift = (np.array(dims) - self._view.dims()) / 2
            pose = cm.move_focal(pose, np.add(pose.focal, shift))
        return pose

    def _around_frame(self):
        """How much higher the view is than the video frame inside it."""
        if self.aspect is None:
            return 1.0
        return max(1.0, self.aspect / self._view.aspect())

    def camera_was_moved(self):
        """Whether somebody else moved the camera since the last :meth:`show`."""
        return (not self.active or self._shown is None
                or not cm.is_close(self._view.camera.goal(), self._shown))

    def is_ready(self):
        """Whether every picture that belongs in the scene is there."""
        view = self._view
        return (not view.fill_is_loading() and view.scan.is_ready()
                and view.sound.is_ready())

    def release(self, pose=True):
        """Put everything back; the camera only with *pose*.

        Without it the camera stays where it is, around the volume as it was.
        """
        if self._before is None:
            return
        view, scan, before = self._view, self._view.scan, self._before
        self._before = self._film = None
        self.end_pictures()
        now = view.camera.goal()

        def change():
            dims = view.dims()
            self._put_back(before)
            scan.update_look(**before["look"])
            view.set_scanning(before["scan"])
            if pose:
                view.camera.jump(before["pose"], draw=False)
            else:
                view.camera.jump(cm.move_focal(now, now.focal + np.subtract(
                    view.dims(), dims) / 2), draw=False)
            view.update_planes()
        self.quietly(change)
        if before["spinning"]:
            view.set_spinning(True)
        view.plotter.render()

    def shape_changed(self):
        """The user bent the borrowed volume, which is how it will be given back."""
        if self._before is not None:
            before = self._before
            dims = self._view.dims_with(spacing=before["spacing"])
            before.update(bend=self._view.bend(), dims=dims,
                          pose=cm.fitted(before["pose"], before["dims"], dims))
            self._shown = None

    def _put_back(self, before):
        if before["spacing"] is not None:
            self._view.set_spacing(before["spacing"])
        if before["bend"] is not None:
            self._view.set_bend(before["bend"])
        self._view.set_opacity(before["opacity"])
        if before["least"] is not None:
            self._view.set_least(before["least"])
        player = self._view.scan.player
        player.go_to(min(before["position"], player.n - 1))

    def quietly(self, change):
        """Do many things and draw once, afterwards."""
        plotter = self._view.plotter
        before, plotter.suppress_rendering = plotter.suppress_rendering, True
        try:
            change()
        finally:
            plotter.suppress_rendering = before

    # --- pictures ---------------------------------------------------------------------

    def largest_side(self):
        """The largest picture that the graphics card can draw smoothly."""
        return self._view.texture_limit() // SSAA

    def start_pictures(self, background=None, clear=False):
        """Get ready to :meth:`take`.  *background* None is the present one."""
        plotter, window = self._view.plotter, self._view.plotter.render_window
        self._window = (window.GetSize(), window.GetUseOffScreenBuffers(),
                        window.GetAlphaBitPlanes(),
                        self._view.scan.show_handle(False), plotter.suppress_rendering)
        plotter.suppress_rendering = True  # nobody but take() draws in this size
        self._clear = clear
        if clear:
            window.SetAlphaBitPlanes(1)
            backdrop.paint(plotter, backdrop.CLEAR)
        elif background is not None:
            backdrop.paint(plotter, background)

    def take(self, size):
        """The scene as an array of *size*: RGB, or RGBA without a background."""
        width, height = size
        if max(size) > self.largest_side():
            raise ValueError(tr("{width} x {height} is too large for this graphics card",
                                width=width, height=height))
        view, window = self._view, self._view.plotter.render_window
        # Seen through many planes there is no SSAA; draw larger here instead
        factor = 2 if view.is_peeling() and 4 * width * height <= _SMOOTH_PIXELS else 1
        view.scan.marks.set_scale(factor * min(size) / _NORMAL_SIDE)
        window.SetUseOffScreenBuffers(True)
        # Each time: resizing the program's window changes it behind our back
        window.SetSize(width * factor, height * factor)
        view.plotter.renderer.ResetCameraClippingRange()
        window.Render()
        picture = read_window(window, alpha=self._clear)
        if factor > 1:
            picture = cv2.resize(picture, size, interpolation=cv2.INTER_AREA)
        return without_black(picture) if self._clear else picture

    def end_pictures(self):
        if self._window is None:
            return
        window, plotter = self._view.plotter.render_window, self._view.plotter
        size, offscreen, alpha, handle, suppressed = self._window
        self._window = None
        window.SetAlphaBitPlanes(alpha)
        window.SetUseOffScreenBuffers(offscreen)
        window.SetSize(size)
        backdrop.paint(plotter, self._view.background())
        self._view.scan.marks.set_scale(1.0)
        self._view.scan.show_handle(handle)
        plotter.suppress_rendering = suppressed


def read_window(window, alpha=False):
    """What *window* has drawn last, the first row on top."""
    width, height = window.GetSize()
    data = vtkUnsignedCharArray()
    # Four channels even if three are wanted: the graphics card keeps four, and
    # leaving one out takes it several times as long as reading them all.
    window.GetRGBACharPixelData(0, 0, width - 1, height - 1, 0, data, 0)
    picture = vtk_to_numpy(data).reshape(height, width, 4)[::-1]
    return picture.copy() if alpha else cv2.cvtColor(picture, cv2.COLOR_RGBA2RGB)


def without_black(picture):
    """Undo the black that see-through parts were drawn on.

    A white edge of half opacity arrives as grey; over a light background it
    would look dirty.  PNG and ProRes want its own colour.
    """
    alpha = picture[..., 3:].astype(np.float32)
    colors = picture[..., :3] * (255.0 / np.maximum(alpha, 1.0))
    result = picture.copy()
    result[..., :3] = np.minimum(np.rint(colors), 255)
    return result
