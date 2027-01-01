"""One frame travelling through the volume in the 3D view.

Joins the player (when), the look (what), the marks and the planes.  The 3D view
asks it for opacities, order and cuts whenever it draws; :attr:`changed` says
that there is something new to draw.  Exports never see any of this.
"""

import numpy as np
from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication

from export import time_shape
from models.result import result_kind
from ui.preview import camera_math, scan_model
from ui.preview.captions import FilmPlace
from ui.preview.frame_scrubber import timecode
from ui.preview.playback import key_is_free
from ui.preview.scan_drag import AxisDrag, LineDrag, is_inside
from ui.preview.scan_film import FilmPart, ScanFilm
from ui.preview.scan_marks import ScanMarks
from ui.preview.scan_model import ScanLook, nearest_plane, scan_opacities
from ui.preview.scan_player import ScanPlayer
from utils.find_video import find_video
from utils.language import tr

_HANDLE_REACH = 16   # pixels around the handle that still grab it
_COVERS = 0.5        # planes more solid than this hide the frame behind them
_LINE = 400          # points of a bent line of time


class VolumeScan(QObject):
    """The scan of the volume on screen; off until :meth:`start`."""

    changed = Signal()       # draw the scene
    shown = Signal()         # another frame, or it started or stopped playing
    note_changed = Signal(str, bool)  # what is missing; offer to find the film

    def __init__(self, view, plotter, camera, fill):
        super().__init__(view)
        self._view, self._plotter, self._camera, self._fill = view, plotter, camera, fill
        self.on = False
        self.look = ScanLook()
        self.player = ScanPlayer(self)
        self.marks = ScanMarks(plotter)
        self._film = None        # made when first needed: it has a thread
        self._result = None
        self._part = None        # of the film; None for a Fill volume
        self._opened = None      # the part whose film is being read
        self._film_path = None
        self._film_frame = None  # the film frame on screen
        self._fps = 25.0
        self._unreadable = set()  # film frames
        self._handle = True      # whether the rail and its handle are drawn
        self._sound = None       # what is shown beside the volume
        self._forget_place()

        self.player.moved.connect(self._on_moved)
        self.player.playing_changed.connect(self._on_playing)
        self._keys = [self._key(view, *key) for key in (
            ("Space", self.player.toggle, False),
            ("Left", lambda: self.player.step(-1), True),
            ("Right", lambda: self.player.step(1), True),
            ("Shift+Left", lambda: self.player.step(-10), True),
            ("Shift+Right", lambda: self.player.step(10), True),
            ("Home", lambda: self.player.go_to(0), False),
            ("End", lambda: self.player.go_to(self.player.n - 1), False),
        )]
        QApplication.instance().focusChanged.connect(self._update_keys)
        self._update_keys()
        view.installEventFilter(self)

    def _forget_place(self):
        self._dims = None        # width and height of a frame, and the depth of a straight volume
        self._layout = None
        self._z = np.zeros(1)    # where each plane stands without a scan
        self._new_scene = True
        self._first_in_front = True
        self._drag = None
        self._lit = False

    @staticmethod
    def _key(view, key, action, repeat):
        shortcut = QShortcut(QKeySequence(key), view)
        shortcut.setAutoRepeat(repeat)
        shortcut.activated.connect(action)
        return shortcut

    def _update_keys(self, *_):
        focused = QApplication.focusWidget()
        for shortcut in self._keys:
            shortcut.setEnabled(self.on and key_is_free(shortcut.key()[0].key(), focused))

    def eventFilter(self, _watched, event):
        if event.type() == QEvent.Hide:
            self.player.pause()  # nobody sees it
        return False

    def close(self):
        """End everything.  Returns whether the decoder ended in time."""
        self.player.pause()
        QApplication.instance().focusChanged.disconnect(self._update_keys)
        self.on = False
        return self._film is None or self._film.close()

    # --- which volume --------------------------------------------------------------

    def set_result(self, result):
        """What is about to be drawn; None for something that isn't a result."""
        if result is self._result:
            return
        self.stop()
        self._forget_place()
        self._result = result
        self._part = FilmPart.of(result) if result else None
        self._opened = self._film_path = None
        self._unreadable.clear()
        if self._film is not None:
            self._film.open(self._part, None)
        self._fps = ((result or {}).get("source_video") or {}).get("fps") or 25.0

    def is_available(self):
        return self._part is not None or result_kind(self._result) == "cuboid_fill"

    def is_film(self):
        """The travelling frame comes from the film, not from the volume."""
        return self._part is not None

    def set_fill(self, layout):
        """The planes of a Fill volume, now and after every change of theirs."""
        self._layout, self._dims = layout, (layout.width, layout.height, layout.depth)
        self._z = np.asarray(layout.z, float)
        self._set_count(len(layout.z))

    def set_volume(self, dims, inverted):
        """A volume without frames of its own."""
        if self._part is None:
            return
        time_map = self._part.time_map
        self._layout, self._dims = None, dims
        ends = [time_map.position_of(f, dims[2]) for f in (time_map.start, time_map.last)]
        if inverted:
            ends = [dims[2] - z for z in ends]
        count = time_map.last - time_map.start + 1
        self._z = np.linspace(*ends, count)
        self._set_count(count)

    def _set_count(self, count):
        before = self.player.n
        if self.player.set_count(count) and not self._new_scene:
            self.look.radius *= (count - 1) / max(1, before - 1)
        if self._new_scene:
            self._new_scene = False
            self.player.position = 0.0
            self.look.radius = max(2.0, (count - 1) / 6)
        self.look.radius = min(max(self.look.radius, 1.0), max(1.0, count - 1.0))
        if self.on:
            self._start_marks()
            self._film_frame = None
            self._place()
            self.shown.emit()  # the panel's sliders count planes

    def show_beside(self, sound):
        """Follow the moment on the *sound* beside the volume too, a ``VolumeSound``."""
        self._sound = sound
        if self.on and self._dims is not None:
            self.marks.add_beside(sound.line(*self._dims[:2]))
            self._place()

    def _start_marks(self):
        ends = [0.0, self._dims[2]]
        self.marks.start(*self._dims[:2], self._placed(
            ends if self._is_straight() else np.linspace(*ends, _LINE)))
        if self._sound is not None:
            self.marks.add_beside(self._sound.line(*self._dims[:2]))

    # --- on and off ------------------------------------------------------------------

    def start(self):
        if self.on or not self.is_available() or self._dims is None:
            return
        self.on = True
        self._start_marks()
        self._film_frame = None
        if self._part is not None:
            self._open_film()
        self._update_keys()
        self._place()
        self.shown.emit()

    def stop(self):
        """Leave the volume as it was."""
        self.player.pause()
        if not self.on:
            return
        self.on = False
        self.marks.clear()
        if self._layout is not None:
            self._fill.rearrange()
        self._fill.set_whole(())
        self._drag = None
        self._update_keys()

    def _open_film(self):
        """Look for the film once for each result."""
        if self._opened is self._part:
            return
        self.use_film(*find_video(*self.source()))

    def use_film(self, path, note=""):
        """Read the travelling frame from this file."""
        if self._film is None:
            self._film = ScanFilm(self)
            self._film.arrived.connect(self._on_film)
            self._film.failed.connect(self._on_film_failed)
        self._opened, self._film_path = self._part, path
        self._unreadable.clear()
        self._film.open(self._part, path)
        if path is None:
            note = tr("{note}. The travelling frame needs it.", note=note)
        self.note_changed.emit(note, path is None)
        if self.on:
            self._on_moved()

    def source(self):
        """``(description of the film, folder of the result)``."""
        result = self._result or {}
        return result.get("source_video") or {}, result.get("output_dir") or ""

    # --- what the 3D view asks -----------------------------------------------------------

    def opacities(self, plain):
        """Opacity of each plane or surface; *plain* is without a scan."""
        if not self.on:
            return plain
        if self._part is not None:
            return [opacity * self.look.surfaces for opacity in plain]
        n, position, look = self.player.n, self.player.position, self.look
        if look.is_plain():
            return plain
        self._first_in_front = self._is_first_in_front()
        shown = scan_opacities(n, position, look.mode, look.ghost, look.radius,
                               look.policy(), self._first_in_front)
        shown = shown * scan_model.pulse(n, position, look.pulse) * plain
        if look.mode != "Whole":  # the moving frame is solid, whatever the slider says
            shown = np.maximum(shown, scan_model.moving_frame(n, position))
        return shown.tolist()

    def shows_parts(self):
        """Only some parts of the frames are visible."""
        return self._part is None and self._fill.show.on

    def halved(self):
        """The planes that are cut in half: actor -> ``(point, normal)`` of the cut."""
        cut = self.cut_planes()
        if cut is None:
            return {}
        # Opens the side that the three-quarter view looks at
        placed, frames = self.places(lifted=False), self._layout.frame_indices
        return {actor: (placed.centres[plane], -placed.turns[plane, :, 0])
                for plane in np.flatnonzero(cut)
                for actor in self._fill.actors_of([frames[plane]])}

    def cut_planes(self):
        """Which planes are cut in half, as an array of bools, or None."""
        if not self.on or self._part is not None or self.look.policy() != "cut":
            return None
        return scan_model.is_cut(self.player.n, self.player.position, self._first_in_front)

    def sorts_planes(self):
        """The planes must be drawn from far to near, whichever blend is chosen."""
        return self.on and self._part is None and not self.look.is_plain()

    def order(self):
        """For ``FillVolume.set_order``."""
        pose = self._camera.pose()
        if not self._is_straight():
            centres = self._placed(self._fanned() if self.on else self._z).centres
            order = time_shape.far_to_near(centres, pose.position, -pose.axes()[2],
                                           pose.parallel)
            return tuple(self._layout.frame_indices[plane] for plane in order)
        if pose.parallel:
            return "desc" if pose.axes()[2][2] < 0 else "asc"
        z = self._fanned() if self.on else self._z
        beyond = np.flatnonzero(z > pose.position[2])
        if not len(beyond):
            return "asc"
        return int(self._layout.frame_indices[beyond[0]]) if beyond[0] else "desc"

    def has_crossed(self):
        """The camera went to the other side of the moving frame."""
        return (self.sorts_planes() and self.look.policy() is not None
                and self._is_first_in_front() != self._first_in_front)

    def extra_actors(self):
        """Pictures to be cut open like the rest of the volume."""
        actor = self.marks.film_actor()
        return [actor] if actor is not None else []

    def _is_first_in_front(self):
        pose, moving = self._camera.pose(), self._placed([self._moving_z()])
        back = (pose.axes()[2] if pose.parallel
                else np.subtract(pose.position, moving.centres[0]))
        return bool(back @ moving.turns[0, :, 2] < 0)

    def show_handle(self, on):
        """Whether the rail and its handle are drawn.  Returns how it was."""
        before, self._handle = self._handle, on
        if self.on:
            self.marks.show(self.look.outline, self.look.number, on)
        return before

    # --- placing ---------------------------------------------------------------------------

    def _is_straight(self):
        return self._layout is None or self._layout.shape.is_straight

    def _placed(self, z):
        """Where frames at *z* of the straight volume stand, as a ``Placed``."""
        if self._layout is None:
            return time_shape.straight(*self._dims[:2], z)
        return self._layout.placed(z)

    def _fanned(self):
        return scan_model.fan(self._z, self.player.position, self.look.fan)

    def arrangement(self):
        """Where the planes of a Fill volume stand: ``(x, z)``, an array for each.

        That is on a straight line of time; :meth:`places` follows a bent one.
        """
        if not self.on:
            return np.zeros(len(self._z)), self._z
        lift = scan_model.lift(len(self._z), self.player.position, self.look.lift)
        return lift * self._dims[0], self._fanned()

    def places(self, lifted=True):
        """Where the planes of a Fill volume really stand, as a ``Placed``."""
        x, z = self.arrangement()
        return self._placed(z).lifted(x) if lifted else self._placed(z)

    def handle_at(self, z):
        """Where the handle is while a frame at *z* travels."""
        return self.marks.handle_point(self._placed([z]))

    def whole_plane(self):
        """The plane that shows everything although only parts are visible, or None."""
        if not self.on or not self.shows_parts() or not self.look.whole:
            return None
        return nearest_plane(self.player.position)

    def film_plane(self):
        """``(film frame, x, z)`` of the frame that travels in place of planes, or None.

        That is the wanted one, even if it isn't on screen yet.
        """
        if not self.on or self._film_path is None:
            return None
        place = nearest_plane(self.player.position)
        x = scan_model.lift(1, 0, self.look.lift)[0] * self._dims[0]
        return self._part.time_map.start + place, x, float(self._z[place])

    def film(self):
        """``(path, FilmPart)`` of the film that the travelling frame comes from."""
        return self._film_path, self._part

    def _moving_z(self):
        return float(np.interp(self.player.position, np.arange(len(self._z)), self._z))

    def _place(self):
        """Put planes, picture and marks where the scan is.  Doesn't draw."""
        look, position = self.look, self.player.position
        handle = self._moving_z()
        width = self._dims[0]
        if self._part is None:
            x, z = self.arrangement()
            if look.lift or look.fan:
                self._fill.rearrange(x, z)
            else:
                self._fill.rearrange()
            plane = nearest_plane(position)
            x, z = x[plane], z[plane]
            self._fill.set_whole([self._layout.frame_indices[plane]] if look.whole else ())
        else:
            self._choose_picture()
            if self._film_frame is None:
                z = handle
            else:
                z = self._z[self._film_frame - self._part.time_map.start]
            x = scan_model.lift(1, 0, look.lift)[0] * width
        self.marks.place(self._placed([z]).lifted([x]), self._placed([handle]), self.label())
        self.marks.show(look.outline, look.number, self._handle)

    def _choose_picture(self):
        """The wanted frame, or while playing or waiting the nearest one there is."""
        if self._film_path is None:
            return
        wanted = self.wanted_frame()
        picture = self._film.get(wanted)
        if picture is None:
            if not self.player.is_playing():
                self._film.request(wanted)
            wanted = self._film.nearest(wanted)
            if wanted is None:
                return
            picture = self._film.get(wanted)
        self._film_frame = wanted
        self.marks.show_picture(picture)

    def wanted_frame(self):
        """The film frame at the position, whether it can be shown yet or not."""
        place = nearest_plane(self.player.position)
        if self._part is not None:
            return self._part.time_map.start + place
        if not self._knows_frames():
            return None
        return self._source_frame(place)

    def plane_frames(self):
        """The film frame of each plane of a Fill volume; None if nobody knows."""
        if not self._knows_frames():
            return None
        return [int(self._source_frame(plane)) for plane in range(len(self._z))]

    def _knows_frames(self):
        return self._layout is not None and (self._result or {}).get("source_start") is not None

    def _source_frame(self, plane):
        """The film frame of a plane of a Fill volume."""
        result = self._result
        return (result["source_start"]
                + self._layout.frame_indices[plane] * result.get("source_step", 1))

    def label(self):
        """Names the frame that is seen."""
        frame = self.wanted_frame()
        if self._part is not None:
            if self._film_path is None:
                return tr("{frame}: no film", frame=frame)
            if self._film_frame is None:
                return tr("{frame}: loading", frame=frame)
            frame = self._film_frame
        if frame is None:
            return tr("Plane {value}", value=nearest_plane(self.player.position) + 1)
        return f"{frame}  {timecode(frame, self._fps)}"

    def film_place(self):
        """The source frame of the position, for captions; None if nobody knows."""
        if not self.on or self.wanted_frame() is None:
            return None
        if self._part is not None:
            first, last = self._part.time_map.start, self._part.time_map.last
        else:
            first, last = self._source_frame(0), self._source_frame(-1)
        return FilmPlace(int(self.wanted_frame()), int(first), int(last), self._fps)

    def part(self):
        """The position as a part of the volume, from 0 to 1."""
        return self.player.position / max(1, self.player.n - 1)

    def go_to_part(self, part):
        self.player.go_to(part * (self.player.n - 1))

    def is_ready(self):
        """Whether the exact frame is on screen, or can't ever be."""
        return (not self.on or self._film_path is None
                or self._film_frame == self.wanted_frame()
                or self.wanted_frame() in self._unreadable)

    def loading(self):
        """``(ready, wanted)`` film pictures for playing, or None when all are there."""
        if not self.on or self._film_path is None:
            return None
        ready, wanted = self._film.progress()
        return (ready, wanted) if ready < wanted else None

    # --- changes ---------------------------------------------------------------------------

    def update_look(self, **changes):
        for name, value in changes.items():
            setattr(self.look, name, value)
        if self.on:
            self._on_moved()

    def _on_moved(self):
        if self.on:
            self._place()
            self.shown.emit()
            self.changed.emit()

    def _on_playing(self):
        if self.on and not self.player.is_playing() and self._part is not None:
            self._on_moved()  # now the exact frame
        else:
            self.shown.emit()

    def _on_film(self, frame):
        if not self.on or self._opened is not self._part:
            return
        if not self.player.is_playing():
            wanted, now = self.wanted_frame(), self._film_frame
            if now is None or abs(frame - wanted) < abs(now - wanted):
                self._on_moved()
                return
        self.shown.emit()

    def _on_film_failed(self, frame):
        self._unreadable.add(frame)
        self.note_changed.emit(tr("Frame {frame} can't be read", frame=frame), False)

    # --- dragging; called by Navigation ---------------------------------------------------------

    def hover(self, x, y, viewport):
        """The mouse is here.  Returns the cursor to show, or None."""
        if not self.on:
            return None
        hit = self._grabbed_point(x, y, viewport) is not None
        self._light(hit)
        return Qt.OpenHandCursor if hit else None

    def grab(self, x, y, viewport):
        """Start dragging if there is something to take hold of."""
        point = self._grabbed_point(x, y, viewport) if self.on else None
        if point is None:
            return False
        self.player.pause()
        pose = self._camera.pose()
        if self._is_straight():
            self._drag = AxisDrag(pose, viewport, point, self._dims[2], x, y)
        else:
            self._drag = self._line_through(point, pose, viewport, x, y)
        self._light(True)
        return True

    def _line_through(self, point, pose, viewport, x, y):
        """A drag along the way that this point of the moving frame takes."""
        here, z = self._moving_z(), np.linspace(0, self._dims[2], _LINE)
        now = self._placed([here])
        across, up = (point - now.centres[0]) @ now.turns[0][:, :2]
        return LineDrag(pose, viewport, self._placed(z).at(across, up), z, here, x, y)

    def drag(self, x, y):
        if self._drag is not None:
            self.player.go_to(self._position_at(self._drag.z(x, y)))

    def release(self):
        self._drag = None

    def _light(self, on):
        if on != self._lit:
            self._lit = on
            self.marks.hold(on)
            self.changed.emit()

    def _position_at(self, z):
        planes = np.arange(len(self._z))
        if len(self._z) > 1 and self._z[0] > self._z[-1]:
            return float(np.interp(z, self._z[::-1], planes[::-1]))
        return float(np.interp(z, self._z, planes))

    def _grabbed_point(self, x, y, viewport):
        """The point of the volume that a press here would hold, or None."""
        pose = self._camera.pose()
        moving = self._placed([self._moving_z()])
        handle = self.handle_at(self._moving_z())
        pixels, away = camera_math.project(pose, handle, viewport)
        if away[0] > 0 and np.hypot(*(pixels[0] - (x, y))) <= _HANDLE_REACH:
            return handle
        if self._is_hidden():
            return None
        width, height = self._dims[:2]
        corners = moving.lifted(1.05 * self.look.lift * width).corners(width, height)[0]
        pixels, away = camera_math.project(pose, corners, viewport)
        if away.min() <= 0 or not is_inside(x, y, pixels):
            return None
        start, direction = camera_math.ray(pose, x, y, viewport)
        facing = moving.turns[0, :, 2]
        if abs(direction @ facing) < 1e-9:
            return None
        return start + direction * ((moving.centres[0] - start) @ facing) / (direction @ facing)

    def _is_hidden(self):
        """Solid planes stand between the viewer and the moving frame."""
        if self._part is not None or self.look.lift > 0.5 or self.shows_parts():
            return False
        opacities = np.array(self.opacities([1.0] * self.player.n))
        place = nearest_plane(self.player.position)
        front = opacities[:max(0, place - 1)] if self._first_in_front else opacities[place + 2:]
        return self.look.policy() != "cut" and bool((front > _COVERS).any())
