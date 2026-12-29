"""Saves the volume on screen and its camera moves as scenes for Blender.

First the view goes through the whole move, without drawing, to see where everything is
at each moment.  Then a thread writes the pictures and lets Blender build the scene.
Has the same signals and attributes as :class:`ui.preview.render_video.VideoJob`.
"""

import logging
import os
import shutil
import threading
import time

import numpy as np
import pyvista as pv
from PySide6.QtCore import QObject, QTimer, Signal

from export import blender_scene
from export.blender_scene import BlenderError, Moment, Plane, Scene
from models.video_source import VideoSource
from ui.preview.fill_volume import budget_limit
from ui.preview.render_video import file_name
from utils.language import tr

BLENDER = "Blender scene"

_BUDGET = 2 * 1024 ** 3    # bytes of all pictures of a volume once Blender has opened them
_SLICE = 0.03              # seconds of looking before the window may react
_BUILDING = 0.1            # Blender's part of the work, for the progress bar


class _Stopped(Exception):
    pass


class BlenderJob(QObject):
    """One scene for each film, one after the other."""

    progressed = Signal()
    finished = Signal()

    def __init__(self, view, director, films, settings, folder, clock=time.perf_counter):
        super().__init__(view)
        self._view, self._director, self._clock = view, director, clock
        self._settings, self._folder = settings, folder
        self._films = [(film, film.times(settings.fps)) for film in films]
        pictures = len(view.surfaces()) if view.spacing() is None else len(view.fill_view()[2])
        travels = view.scan.film_plane() is not None
        # What there is to do for each film: looking, pictures and Blender
        self._work = [len(times) * (2 if travels else 1) + pictures for _, times in self._films]
        self.total = sum(self._size(i) for i in range(len(self._films)))
        self.done = 0
        self.missing = 0
        self.saved = []          # a .blend file each, or a folder if Blender didn't make it
        self.pictures = []
        self.last = None
        self.error = ""
        self.by_hand = ""        # why the scenes still have to be built in Blender
        self.stage = ""          # what is being done
        self.cancelled = False
        self.running = False
        self._film = -1
        self._moments = []
        self._thread = None
        self._stop = threading.Event()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._step)

    # --- progress -----------------------------------------------------------------

    def film_name(self):
        return self._films[max(0, self._film)][0].name

    def film_number(self):
        """``(which film, how many)``."""
        return max(0, self._film) + 1, len(self._films)

    def seconds_left(self):
        return None  # looking, writing and building take too different times

    def seconds_each(self):
        return None

    def _size(self, film):
        return self._work[film] + round(_BUILDING * self._work[film]) + 1

    def _advance_to(self, done):
        """*done* steps of the present film; the ones before count whole."""
        before = sum(self._size(i) for i in range(self._film))
        self.done = before + min(done, self._size(self._film))
        self.progressed.emit()

    # --- running --------------------------------------------------------------------

    def start(self):
        self.running = True
        self._active = self._director.active
        self._timer.start(0)

    def cancel(self):
        """Stop; the scene that isn't complete is removed."""
        if self.running:
            self.cancelled = True
            self._end()

    def run(self):
        """Do it all at once, without a window."""
        self.start()
        while self.running:
            self._step()
            time.sleep(0.001)

    def _step(self):
        try:
            self._advance()
        except (BlenderError, ValueError) as error:
            self.error = str(error)
            self._end()
        except MemoryError:
            self.error = tr("There isn't enough memory for this scene")
            self._end()
        except Exception as error:
            logging.getLogger(__name__).exception("Saving a scene for Blender failed")
            self.error = tr("The scene can't be saved: {error}", error=error)
            self._end()

    def _advance(self):
        if self._thread is not None:
            self._watch()
            return
        times = self._films[self._film][1] if self._film >= 0 else []
        if len(self._moments) == len(times):
            if self._film >= 0:
                self._write()
            else:
                self._next_film()
            return
        end = self._clock() + _SLICE
        while len(self._moments) < len(times) and self._clock() < end:
            self._director.show(times[len(self._moments)], draw=False)
            self._moments.append(self._look(times[len(self._moments)]))
        self.stage = tr("Following the move, {moments} of {times}", moments=len(self._moments),
                        times=len(times))
        self._advance_to(len(self._moments))

    def _next_film(self):
        if self._film + 1 == len(self._films):
            self._end()
            return
        self._film += 1
        self._moments = []
        self._director.begin(self._films[self._film][0])

    # --- looking ----------------------------------------------------------------------

    def _look(self, t):
        """What the view shows now."""
        view, scan = self._view, self._view.scan
        pose = self._films[self._film][0].evaluate(t).pose
        pose = self._director.pose_in_view() if pose is None else self._director.pose_here(pose)
        if view.spacing() is None:
            return Moment(pose, view.dims(), tuple(
                actor.GetProperty().GetOpacity() for _, actor in view.surfaces()),
                film=scan.film_plane(), cuts=self._cuts())
        x, _ = scan.arrangement()
        return Moment(pose, view.dims(), tuple(view.shown_opacities()),
                      placed=scan.places(lifted=False), pulled=np.array(x, float),
                      whole=scan.whole_plane(), cut=scan.cut_planes(), least=view.least(),
                      cuts=self._cuts())

    def _cuts(self):
        clipping = self._view.clipping
        return tuple(clipping.cuts(self._view.dims())) if clipping.on else ()

    def _scene(self, name):
        view, settings = self._view, self._settings
        color = settings.background
        if color is None and not view.is_transparent():
            color = view.plotter.background_color
        stack = view.spacing() is not None
        scene = Scene(
            name, settings.fps, settings.size, color and pv.Color(color).float_rgb,
            [], self._moments, stack=stack)
        if stack:
            scene.planes, scene.largest = _fill_planes(view)
            scene.show, scene.frame_paths = view.visible_parts(), list(view.fill_view()[0])
            scene.own_order = view.blend() != "Standard" and not view.scan.sorts_planes()
        else:
            scene.planes = [_surface(name, actor) for name, actor in view.surfaces()
                            if actor.texture is not None]
        if not scene.planes:
            raise BlenderError(tr("This volume has no pictures yet. Generate it first"))
        return scene

    # --- writing ----------------------------------------------------------------------

    def _write(self):
        os.makedirs(self._folder, exist_ok=True)
        name = _free_name(self._folder, file_name(self._films[self._film][0].name))
        scene, read = self._scene(name), None
        if scene.moments[0].film is not None:
            path, part = self._view.scan.film()
            scene.film_alpha = part.round
            read = _FilmReader(path, part)
        self._work[self._film] = len(scene.moments) + blender_scene.count_steps(scene)
        self.total = sum(self._size(i) for i in range(len(self._films)))
        self._now = os.path.join(self._folder, name)
        self._written, self._result = 0, None
        self._thread = threading.Thread(
            target=self._work_on, args=(self._now, scene, read), name="blender", daemon=True)
        self._thread.start()

    def _work_on(self, folder, scene, read):
        """Runs in the thread.  ``_result`` is a path, a reason or an exception."""
        def progress(done):
            self._written = done
            if self._stop.is_set():
                raise _Stopped

        try:
            try:
                blender_scene.write_parts(folder, scene, read, progress)
            finally:
                if read is not None:
                    read.close()
            self._written = blender_scene.count_steps(scene)
            blender = blender_scene.find_blender()
            if blender is None:
                self._result = tr("Blender wasn't found on this computer")
                return
            self._result = blender_scene.build(folder, scene, blender, self._stop.is_set)
        except BlenderError as error:
            self._result = (tr("Blender couldn't build it: {error}", error=error)
                            if os.path.isfile(os.path.join(folder, "scene.json")) else error)
        except Exception as error:
            self._result = error

    def _watch(self):
        self._timer.setInterval(20)
        steps = self._work[self._film] - len(self._moments)
        if self._thread.is_alive():
            stage = (tr("Writing pictures, {written} of {steps}", written=self._written,
                        steps=steps) if self._written < steps
                     else tr("Blender is building the scene"))
            if stage != self.stage:
                self.stage = stage
                self._advance_to(len(self._moments) + self._written)
            return
        self._thread.join()
        self._thread = None
        self._timer.setInterval(0)
        if isinstance(self._result, OSError):
            raise BlenderError(tr("The scene can't be saved: {result}",
                                  result=self._result)) from self._result
        if isinstance(self._result, Exception):
            raise self._result
        folder, self._now = self._now, None
        if os.path.isabs(self._result):
            self.saved.append(self._result)
        else:
            self.saved.append(folder)
            self.by_hand = self._result
        self._advance_to(self._size(self._film))
        self._next_film()

    def _end(self):
        if not self.running:
            return
        self.running = False
        self._timer.stop()
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None
        if getattr(self, "_now", None):
            shutil.rmtree(self._now, ignore_errors=True)
        if not self._active:
            self._director.release()
        self.finished.emit()


def _free_name(folder, name):
    """Several moves with the same name are saved within a second."""
    number, free = 1, name
    while os.path.exists(os.path.join(folder, free)):
        number += 1
        free = f"{name}_{number}"
    return free


class _FilmReader:
    """Frames of the film for the thread, each cut like the volume."""

    def __init__(self, path, part, largest=4096):
        self._source, self._part, self._largest = VideoSource(path), part, largest

    def __call__(self, frame):
        picture = self._source.get_frame(frame)
        return None if picture is None else self._part.cut(picture, self._largest)

    def close(self):
        self._source.close()


def _fill_planes(view):
    """``(planes, longest side of a picture)`` of a Fill volume."""
    paths, layout, _ = view.fill_view()
    left, right = (1, 0) if layout.picture_flipped else (0, 1)
    width, height = layout.width, layout.height
    corners = np.array([[0, 0, 0], [width, 0, 0], [width, height, 0], [0, height, 0]], float)
    places = np.array([[left, 0], [right, 0], [right, 1], [left, 1]], float)
    frames = view.scan.plane_frames() or [None] * len(layout.z)
    planes = [
        Plane(tr("Frame {value}",
                 value=index + 1 if frame is None else frame), corners + (0, 0, z), places,
              [[0, 1, 2, 3]], paths[index], index, frame)
        for index, z, frame in zip(layout.frame_indices, layout.z, frames)]
    limits = [limit for limit in (
        view.picture_side(), budget_limit(width, height, len(planes), _BUDGET)) if limit]
    return planes, int(min(limits, default=0))


def _surface(name, actor):
    """A surface of the view with the picture that it carries."""
    mesh = pv.wrap(actor.GetMapper().GetInput())
    faces, flat, i = [], np.asarray(mesh.faces), 0
    while i < len(flat):
        faces.append(flat[i + 1:i + 1 + flat[i]].tolist())
        i += 1 + flat[i]
    frame = name.split()[1] if name.startswith("Frame ") else ""
    return Plane(name, np.array(mesh.points, float) + actor.GetPosition(),
                 np.array(mesh.active_texture_coordinates, float), faces,
                 actor.texture.to_array(), film_frame=int(frame) if frame.isdigit() else None)
