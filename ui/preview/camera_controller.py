"""Moves the 3D camera smoothly.  Every camera change goes through here.

It has a goal and lets the camera approach it, so that the steps of a wheel
become one movement.  Everything is worked out from elapsed time: a heavy scene
shows fewer steps of the same movement.  The timer stops when nothing moves.
"""

import math
import time
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer, Signal

from ui.preview import camera_math as cm

SMOOTHING = 0.09      # seconds to cover about two thirds of the way
MOVE_SECONDS = 0.6    # from one named view to another
_TICK_MS = 16
_LONGEST_STEP = 0.25  # after a pause of the interface, don't jump
_LIMITS = 0.05, 20.0  # distance, in diagonals of the volume

SPIN_AXES = {
    "Vertical": (0.0, 1.0, 0.0),
    "Horizontal": (1.0, 0.0, 0.0),
    "Time": (0.0, 0.0, 1.0),
    "Tilted": (math.sin(math.radians(23.5)), math.cos(math.radians(23.5)), 0.0),
}


class CameraController(QObject):
    """Decides where the camera is.

    *read* returns the pose of the real camera, *place* sets it, *draw* renders.
    """

    spinning_changed = Signal(bool)

    def __init__(self, read, place, draw, parent=None, clock=time.perf_counter):
        super().__init__(parent)
        self._read, self._place, self._draw, self._clock = read, place, draw, clock
        self._pose = None     # on screen while moving; at rest the camera knows
        self._goal = None
        self._move = None     # (start, end, begin time, seconds)
        self._dims = (1.0, 1.0, 1.0)
        self._last = None
        self._held = False    # the mouse button is down
        self.spin_speed = 20.0  # degrees per second; negative turns the other way
        self.spin_axis = "Vertical"
        self.swing = 0.0      # degrees to each side; 0 keeps turning
        self._spinning = False
        self._phase = 0.0     # of the swing, in radians
        self._offset = 0.0    # degrees from the middle of the swing
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self.tick)

    # --- state ---------------------------------------------------------------

    def set_dims(self, dims):
        """The size of the volume, for the views and the limits."""
        self._dims = tuple(max(float(d), 1e-6) for d in dims)

    def pose(self):
        """Where the camera is now."""
        return self._pose or self._read()

    def goal(self):
        """Where it will come to rest."""
        if self._move is not None:
            return self._move[1]
        return self._goal or self.pose()

    def is_moving(self):
        return self._timer.isActive()

    def jump(self, pose, draw=True):
        """Be at *pose* at once."""
        self._move = self._goal = self._pose = None
        self._place(pose)
        if draw:
            self._draw()
        if self._spinning:
            self._wake()
        else:
            self._timer.stop()

    def shift(self, vector):
        """The volume's centre moved: go along, without drawing."""
        def moved(pose):
            return pose and cm.move_focal(pose, np.add(pose.focal, vector))
        now = self.pose()
        if self._move is not None:
            self._move = (moved(self._move[0]), moved(self._move[1]), *self._move[2:])
        self._goal, self._pose = moved(self._goal), moved(self._pose)
        self._place(moved(now))

    def finish(self):
        """Skip to the end of the current movement."""
        if self._move is not None or self._goal is not None:
            self.jump(self.goal())

    # --- moves by hand -------------------------------------------------------

    def orbit(self, yaw, pitch):
        self._nudge(lambda pose: cm.orbit(pose, yaw, pitch))

    def pan(self, dx, dy, viewport):
        self._nudge(lambda pose: cm.pan(pose, dx, dy, viewport))

    def roll(self, degrees):
        self._nudge(lambda pose: cm.roll(pose, degrees))

    def zoom_by(self, factor, pointer=None, viewport=None):
        """Go closer (above 1) or away, towards the pixel *pointer* if given."""
        def change(pose):
            diagonal = math.hypot(*self._dims)
            low, high = (limit * diagonal for limit in _LIMITS)
            wanted = min(high, max(low, pose.distance / factor))
            toward = None if pointer is None else cm.point_under(pose, *pointer, viewport)
            return cm.dolly(pose, pose.distance / wanted, toward)
        self._nudge(change)

    def _nudge(self, change):
        """Change the goal.  A move to a named view ends where it is now."""
        if self._move is not None:
            self._move, self._goal = None, self.pose()
        self._goal = change(self.goal())
        self._wake()

    def hold(self, held):
        """The user holds the volume: it doesn't spin until released."""
        self._held = held
        if not held and self._spinning:
            self._wake()

    # --- moves to a place ----------------------------------------------------

    def move_to(self, pose, seconds=MOVE_SECONDS):
        """Travel to *pose* with a level horizon."""
        start = self.pose()
        self._goal = None
        if seconds <= 0 or cm.is_close(start, pose):
            self.jump(pose)
            return
        self._move = (start, pose, self._clock(), seconds)
        self._wake()

    def view(self, name, aspect, pictures=None, beside=()):
        """Go to a view of :data:`camera_math.VIEWS`, or ``home`` or ``fit``.

        *pictures*: see :func:`camera_math.view`; *beside*: see :func:`camera_math.fit`.
        """
        now = self.goal()
        if name == "home":
            self.move_to(cm.home(self._dims, aspect))
        elif name == "fit":
            self.move_to(cm.fit(self._dims, now, aspect, beside))
        else:
            self.move_to(cm.view(name, self._dims, now, aspect, pictures))

    def straighten(self):
        self.move_to(cm.straighten(self.goal()))

    def centre_on(self, point):
        self.move_to(cm.move_focal(self.goal(), point))

    def set_parallel(self, parallel):
        """Change the projection; what is at the focal point keeps its size."""
        self.jump(replace(self.goal(), parallel=parallel))

    # --- spinning ------------------------------------------------------------

    def is_spinning(self):
        return self._spinning

    def set_spinning(self, spinning):
        if spinning == self._spinning:
            return
        self._spinning = spinning
        self._phase = self._offset = 0.0
        if spinning:
            self._wake()
        self.spinning_changed.emit(spinning)

    def set_spin(self, speed, axis, swing=0.0):
        """Change the spin, also while it runs."""
        if bool(swing) != bool(self.swing) or axis != self.spin_axis:
            self._phase = self._offset = 0.0
        self.spin_speed, self.spin_axis, self.swing = speed, axis, swing
        if self._spinning:
            self._wake()

    def turn_seconds(self):
        """How long one full turn, or one swing there and back, takes."""
        if not self.spin_speed:
            return math.inf
        return (4 * self.swing or 360.0) / abs(self.spin_speed)

    def spun(self, pose, seconds):
        """*pose* after the volume has spun for *seconds* as it is set now."""
        degrees = self.spin_speed * seconds
        if self.swing:
            degrees = self.swing * math.sin(math.radians(90 * degrees / self.swing))
        return cm.turn(pose, SPIN_AXES[self.spin_axis], -degrees)

    def _spin_step(self, seconds):
        """Degrees to turn during the next *seconds*."""
        if not self.swing:
            return self.spin_speed * seconds
        self._phase += math.radians(90 * self.spin_speed / self.swing) * seconds
        before, self._offset = self._offset, self.swing * math.sin(self._phase)
        return self._offset - before

    # --- time ----------------------------------------------------------------

    def _wake(self):
        if not self._timer.isActive():
            self._last = self._clock()
            self._timer.start()

    def tick(self):
        """One step, for the time that has really passed."""
        now = self._clock()
        seconds, self._last = min(_LONGEST_STEP, now - self._last), now
        pose = self.pose()

        if self._move is not None:
            start, end, began, length = self._move
            pose = cm.interpolate(start, end, (now - began) / length)
            if pose is end:
                self._move = None
        elif self._goal is not None:
            pose = cm.approach(pose, self._goal, 1 - math.exp(-seconds / SMOOTHING))
            if cm.is_close(pose, self._goal):
                pose, self._goal = self._goal, None

        turning = (self._spinning and bool(self.spin_speed) and not self._held
                   and self._move is None)
        if turning:
            # Seen from the camera, it's the volume that turns: hence the minus
            axis, degrees = SPIN_AXES[self.spin_axis], -self._spin_step(seconds)
            pose = cm.turn(pose, axis, degrees)
            if self._goal is not None:
                self._goal = cm.turn(self._goal, axis, degrees)

        self._pose = pose
        self._place(pose)
        self._draw()
        if self._move is None and self._goal is None and not turning:
            self._timer.stop()
            self._pose = None

    def stop(self):
        """Stop everything where it is."""
        self._timer.stop()
        self._move = self._goal = self._pose = None
        self.set_spinning(False)
