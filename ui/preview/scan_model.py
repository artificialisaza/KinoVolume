"""How a scan travels through a volume and what it shows.  No Qt or VTK here.

A volume has *n* planes; a position runs from 0 to n - 1 and may lie between two
planes.  Everything is worked out from the position alone, and the position from
the time alone, so the same moment always looks the same.

:func:`scan_opacities` is the only place that knows the looks.  Add new ones there.
"""

import math
from dataclasses import dataclass

import numpy as np

from utils.language import tr

HIDDEN = 0.002  # planes below this needn't be drawn

#: name -> what it does
MODES = {
    "Whole": tr("Every frame as usual"),
    "Single": tr("Only the moving frame"),
    "Spotlight": tr("The moving frame, with all others equally faint"),
    "Falloff": tr("Frames fade with their distance from the moving one"),
    "Build": tr("Frames up to the moving one; the volume grows"),
    "Peel": tr("Frames from the moving one on; the outside comes off"),
    "Trail": tr("The moving frame with the last few frames fading behind it"),
}

#: frames between the viewer and the moving frame, where a mode has them
POLICIES = {
    "faint": tr("Faint"),
    "hide": tr("Hidden"),
    "cut": tr("Cut in half"),
}
DEFAULT_POLICY = {"Spotlight": "hide", "Falloff": "faint", "Trail": "faint"}

ONCE, LOOP, BOUNCE = "Once", "Loop", "Back and forth"
REPEATS = (ONCE, LOOP, BOUNCE)


# --- time ----------------------------------------------------------------------

@dataclass(frozen=True)
class Journey:
    """Moving through a volume at *speed* planes per second."""

    n: int
    speed: float = 10.0
    repeat: str = BOUNCE
    backwards: bool = False

    @property
    def length(self):
        return max(0, self.n - 1)

    @property
    def seconds(self):
        """How long it takes to cross the volume once."""
        return self.length / self.speed

    @property
    def period(self):
        """After this time everything repeats; infinite if it doesn't."""
        return {ONCE: math.inf, LOOP: self.seconds, BOUNCE: 2 * self.seconds}[self.repeat]

    def position(self, seconds):
        """Where it is after *seconds*."""
        if not self.length:
            return 0.0
        way = max(0.0, seconds) * self.speed
        if self.repeat == LOOP:
            way %= self.length
        elif self.repeat == BOUNCE:
            way %= 2 * self.length
            way = min(way, 2 * self.length - way)
        else:
            way = min(way, self.length)
        return float(self.length - way if self.backwards else way)

    def time_of(self, position):
        """The first moment at which it is at *position*."""
        position = min(max(position, 0.0), self.length)
        return (self.length - position if self.backwards else position) / self.speed

    def is_over(self, seconds):
        return self.repeat == ONCE and seconds >= self.seconds


# --- opacity --------------------------------------------------------------------

def _soft(x):
    """1 at 0, 0 from 1 on, without corners."""
    x = np.clip(x, 0.0, 1.0)
    return 1 - x * x * (3 - 2 * x)


def moving_frame(n, position):
    """Opacity of the moving frame, spread over the two planes next to it.

    One of the two is always solid, so nothing shines through halfway.
    """
    return np.clip(2 - 2 * np.abs(np.arange(n) - position), 0.0, 1.0)


def _together(ghost, weights):
    """Opacities that together cover *ghost*, however many planes there are.

    Fifty planes of 10% would hide 99.5% of what is behind them.
    """
    return 1 - (1 - ghost) ** (weights / max(1.0, weights.sum()))


def scan_opacities(n, position, mode, ghost=0.3, radius=10.0, front_policy=None,
                   first_in_front=True):
    """Opacity of each plane, for a volume whose own opacity is 1.

    *ghost* is what a whole group of faint planes covers, 0 to 1: one group on
    each side of the moving frame.  *radius* counts planes.  *front_policy* is
    one of ``POLICIES``; ``"cut"`` planes are solid, but only one half of them
    should be drawn (:func:`is_cut`).  *first_in_front* says that the viewer is
    on the side of the first plane.
    """
    if n < 1:
        return np.zeros(0)
    index = np.arange(n, dtype=float)
    ahead = index - position
    if mode == "Whole":
        return np.ones(n)
    if mode == "Build":
        return np.clip(1 - ahead, 0.0, 1.0)
    if mode == "Peel":
        return np.clip(1 + ahead, 0.0, 1.0)
    main = moving_frame(n, position)
    if mode == "Single":
        return main

    # How much each plane belongs to the group before or after the moving frame
    before, after = np.clip(-ahead, 0.0, 1.0), np.clip(ahead, 0.0, 1.0)
    distance = np.abs(ahead) / max(radius, 1e-6)
    if mode == "Falloff":
        before, after = before * _soft(distance), after * _soft(distance)
    elif mode == "Trail":
        before, after = before * _soft(distance), after * 0
    elif mode != "Spotlight":
        raise ValueError(f"Unknown scan mode {mode!r}")

    policy = front_policy or DEFAULT_POLICY[mode]
    near, far = (before, after) if first_in_front else (after, before)
    near = {"faint": lambda: _together(ghost, near), "hide": lambda: near * 0,
            "cut": lambda: is_cut(n, position, first_in_front) * (near > 0)}[policy]()
    return np.maximum(main, np.maximum(near, _together(ghost, far)))


def nearest_plane(position):
    """The plane that is the moving frame at this position."""
    return int(position + 0.5)


def is_cut(n, position, first_in_front=True):
    """Planes in front of the moving frame that the "cut" policy halves."""
    middle = nearest_plane(position)
    index = np.arange(n)
    return index < middle if first_in_front else index > middle


# --- more looks -----------------------------------------------------------------

def fan(z, position, amount):
    """Spread planes apart near the moving one; both ends stay where they are.

    Works like a fisheye lens on the depth *z*.  With *amount* 0 it returns *z*.
    """
    z = np.asarray(z, float)
    if amount <= 0 or len(z) < 3:
        return z
    here = np.interp(position, np.arange(len(z)), z)
    result = z.copy()
    for side, end in ((z < here, z[0]), (z > here, z[-1])):
        reach = abs(end - here)
        if reach > 0:
            x = np.abs(z[side] - here) / reach
            x = (1 + 8 * amount) * x / (8 * amount * x + 1)
            result[side] = here + np.sign(end - here) * reach * x
    return result


def lift(n, position, amount):
    """How far each plane is pulled out sideways, in picture widths."""
    return 1.05 * amount * _soft(np.abs(np.arange(n) - position))


def pulse(n, position, amount):
    """A soft wave through the opacities; follows the position."""
    if n < 2:
        return np.ones(n)
    phase = (np.arange(n) - position) / (n - 1)
    return 1 - 0.9 * amount * np.sin(np.pi * phase) ** 2


@dataclass
class ScanLook:
    """Everything that can be chosen about how a scan looks."""

    mode: str = "Spotlight"
    front: str = None      # one of POLICIES; None for the mode's own choice
    ghost: float = 0.3
    radius: float = 10.0
    fan: float = 0.0
    lift: float = 0.0
    pulse: float = 0.0
    outline: bool = True
    number: bool = True
    surfaces: float = 0.15  # opacity of a volume without frames inside
    whole: bool = True      # the moving frame shows everything, whatever is visible of others

    def policy(self):
        return self.front or DEFAULT_POLICY.get(self.mode)

    def is_plain(self):
        """Whether the planes look and stand as they do without a scan."""
        return self.mode == "Whole" and not (self.fan or self.lift or self.pulse)
