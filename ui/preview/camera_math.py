"""Where the 3D camera stands and how it moves.  No Qt and no VTK here.

The volume has x across, y up and z in time.  The first frame is seen from -Z,
so +X is on the viewer's left.  Angles are degrees:

    yaw    0 looks at the first frame, 90 from the viewer's right, 180 at the last
    pitch  90 looks straight down, -90 straight up
    roll   0 keeps the horizon level

The lens never changes while moving: "zoom" always means distance.
"""

from dataclasses import dataclass, replace

import numpy as np

VIEW_ANGLE = 30.0

#: name -> (yaw, pitch)
VIEWS = {
    "front": (0.0, 0.0), "back": (180.0, 0.0),
    "left": (-90.0, 0.0), "right": (90.0, 0.0),
    "top": (0.0, 90.0), "bottom": (0.0, -90.0),
}
# Views along the pictures of a filled volume, and which way to turn (yaw, pitch) to see
# a little of the front
_EDGE_ON = {"left": (1, 0), "right": (-1, 0), "top": (0, -1), "bottom": (0, 1)}
_MOST_TURNED = 5.0       # degrees
_MOST_TURNED_BENT = 12.0  # where time is bent, the pictures stand farther apart outside
HOME = (0.7, 0.5, -1.2)  # three-quarter view, times the volume's diagonal
_MARGIN = 1.08           # room around a volume that is made to fit


@dataclass(frozen=True)
class CameraPose:
    position: tuple
    focal: tuple
    up: tuple
    view_angle: float = VIEW_ANGLE
    parallel: bool = False

    @property
    def distance(self):
        return float(np.linalg.norm(np.subtract(self.position, self.focal)))

    @property
    def parallel_scale(self):
        """Half the visible height at the focal point; the same in both projections."""
        return self.distance * np.tan(np.radians(self.view_angle) / 2)

    def axes(self):
        """Unit vectors to the right, up and towards the viewer."""
        back = _unit(np.subtract(self.position, self.focal))
        right = _unit(np.cross(self.up, back))
        return right, np.cross(back, right), back


def _unit(vector):
    length = np.linalg.norm(vector)
    if length < 1e-12:
        raise ValueError("A camera needs a direction")
    return np.asarray(vector, float) / length


def _pose(like, focal, right_up_back, distance):
    _, up, back = right_up_back
    return replace(like, position=tuple(map(float, focal + back * distance)),
                   focal=tuple(map(float, focal)), up=tuple(map(float, up)))


# --- angles ------------------------------------------------------------------

def from_angles(focal, distance, yaw, pitch, roll=0.0, view_angle=VIEW_ANGLE, parallel=False):
    """A pose at these angles around *focal*."""
    y, p, r = np.radians([yaw, pitch, roll])
    back = np.array([-np.sin(y) * np.cos(p), np.sin(p), -np.cos(y) * np.cos(p)])
    level = np.array([np.sin(y) * np.sin(p), np.cos(p), np.cos(y) * np.sin(p)])
    up = np.cos(r) * level + np.sin(r) * np.cross(level, back)
    return _pose(CameraPose((0, 0, 1), (0, 0, 0), (0, 1, 0), view_angle, parallel),
                 np.asarray(focal, float), (None, up, back), distance)


def angles(pose):
    """The (yaw, pitch, roll) of *pose*, also when it looks straight up or down."""
    _, up, back = pose.axes()
    pitch = np.degrees(np.arcsin(np.clip(back[1], -1, 1)))
    if abs(back[1]) < 1 - 1e-9:
        yaw = np.degrees(np.arctan2(-back[0], -back[2]))
    else:  # the direction is lost; take it from what is up
        ahead = up * np.sign(back[1])
        yaw = np.degrees(np.arctan2(ahead[0], ahead[2]))
    level = np.array(from_angles((0, 0, 0), 1, yaw, pitch).up)
    roll = np.degrees(np.arctan2(up @ np.cross(level, back), up @ level))
    return float(yaw), float(pitch), float(roll)


def shortest(degrees):
    """The same turn, between -180 and 180."""
    return (degrees + 180.0) % 360.0 - 180.0


# --- moves -------------------------------------------------------------------

def _rotation(axis, degrees):
    x, y, z = _unit(axis)
    c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + s * cross + (1 - c) * cross @ cross


def turn(pose, axis, degrees):
    """Carry the camera around *axis* through the focal point."""
    matrix = _rotation(axis, degrees)
    axes = [matrix @ part for part in pose.axes()]
    return _pose(pose, np.asarray(pose.focal), axes, pose.distance)


def orbit(pose, yaw, pitch):
    """Go around the focal point; positive goes to the right and up."""
    _, up, _ = pose.axes()
    # Over the top the picture is upside down, and "right" is the other way
    pose = turn(pose, (0, 1, 0), yaw if up[1] >= -1e-9 else -yaw)
    return turn(pose, -pose.axes()[0], pitch)


def roll(pose, degrees):
    """Tilt the picture around its centre."""
    return turn(pose, pose.axes()[2], degrees)


def dolly(pose, factor, toward=None):
    """Go *factor* times closer.  *toward* stays at the same place on screen."""
    centre = np.asarray(pose.focal if toward is None else toward, float)
    return replace(
        pose,
        position=tuple(map(float, centre + np.subtract(pose.position, centre) / factor)),
        focal=tuple(map(float, centre + np.subtract(pose.focal, centre) / factor)))


def pan(pose, dx, dy, viewport):
    """Move the picture *dx* pixels to the right and *dy* pixels down."""
    right, up, _ = pose.axes()
    size = 2 * pose.parallel_scale / max(1, viewport[1])
    return move_focal(pose, np.asarray(pose.focal) + (dy * up - dx * right) * size)


def widen(pose, factor):
    """See *factor* times as much from the same place, through another lens."""
    if factor == 1:
        return pose
    half = np.tan(np.radians(pose.view_angle) / 2) * factor
    return replace(pose, view_angle=float(np.degrees(2 * np.arctan(half))))


def move_focal(pose, focal):
    """Look at *focal* from the same side and distance."""
    shift = np.subtract(focal, pose.focal)
    return replace(pose, position=tuple(map(float, pose.position + shift)),
                   focal=tuple(map(float, focal)))


def point_under(pose, x, y, viewport):
    """The point below pixel (x, y), as deep as the focal point."""
    right, up, _ = pose.axes()
    width, height = viewport
    size = 2 * pose.parallel_scale / max(1, height)
    return np.asarray(pose.focal) + (
        (x - width / 2) * right + (height / 2 - y) * up) * size


def project(pose, points, viewport):
    """Pixel of each point, and how far it is in front of the camera.

    Points with a distance of 0 or less can't be seen; their pixels mean nothing.
    """
    right, up, back = pose.axes()
    width, height = viewport
    offset = np.atleast_2d(np.asarray(points, float)) - np.asarray(pose.focal)
    away = pose.distance - offset @ back
    scale = np.full(len(offset), pose.distance) if pose.parallel else np.where(
        np.abs(away) < 1e-9, 1e-9, away)
    pixels = height / 2 / np.tan(np.radians(pose.view_angle) / 2) / scale
    return np.column_stack([width / 2 + offset @ right * pixels,
                            height / 2 - offset @ up * pixels]), away


def ray(pose, x, y, viewport):
    """A start and direction of the line of sight through pixel (x, y)."""
    under = point_under(pose, x, y, viewport)
    if pose.parallel:
        back = pose.axes()[2]
        return under + back * pose.distance, -back
    start = np.asarray(pose.position)
    return start, under - start


def straighten(pose):
    """The nearest view along an axis, level, from the same distance."""
    yaw, pitch, _ = angles(pose)
    return from_angles(pose.focal, pose.distance, 90 * round(yaw / 90), 90 * round(pitch / 90),
                       view_angle=pose.view_angle, parallel=pose.parallel)


def home(dims, aspect=None):
    """The three-quarter view that every volume starts with.

    With the *aspect* of the window it is never nearer than what shows the whole box.
    """
    centre = np.asarray(dims, float) / 2
    away = np.linalg.norm(dims) * np.asarray(HOME)

    def seen_from(offset):
        pose = CameraPose(tuple(map(float, centre + offset)), tuple(map(float, centre)),
                          (0.0, 1.0, 0.0))
        return replace(pose, up=tuple(map(float, pose.axes()[1])))
    pose = seen_from(away)
    if aspect:
        farther = fit(dims, pose, aspect).distance / pose.distance
        if farther > 1:
            return seen_from(farther * away)
    return pose


def fit(dims, like, aspect, beside=()):
    """The direction of *like*, at the distance that just shows the whole box.

    *beside*: points of something next to the box that has to be in sight too.
    """
    right, up, back = like.axes()
    centre = np.asarray(dims, float) / 2
    corners = np.array(np.meshgrid(*[(-d / 2, d / 2) for d in dims])).reshape(3, -1).T
    if len(beside):
        corners = np.vstack([corners, np.asarray(beside, float) - centre])
        middle = (corners.min(axis=0) + corners.max(axis=0)) / 2
        centre, corners = centre + middle, corners - middle
    # How far off the axis each corner is, counted in half screen heights
    off = np.maximum(np.abs(corners @ up), np.abs(corners @ right) / max(aspect, 1e-6)) * _MARGIN
    distance = off / np.tan(np.radians(like.view_angle) / 2)
    if not like.parallel:
        distance = distance + corners @ back
    return _pose(like, centre, (right, up, back), max(float(distance.max()), 1e-6))


def fitted(pose, dims, new_dims):
    """*pose* around a volume of *dims*, moved so that it does the same for *new_dims*."""
    factor = np.linalg.norm(new_dims) / np.linalg.norm(dims)
    middle, new_middle = np.divide(dims, 2), np.divide(new_dims, 2)

    def there(point):
        return tuple(map(float, new_middle + np.subtract(point, middle) * factor))
    return replace(pose, position=there(pose.position), focal=there(pose.focal))


@dataclass(frozen=True)
class Pictures:
    """The flat pictures of a filled volume, which can't be seen from their edges."""

    gap: float              # from one to the next
    width: float
    height: float
    bent: str = ""          # "sideways" or "upwards", if they turn while time goes on

    def turn(self, name, parallel):
        """Degrees to turn away from a view, so that each shows its half beside the next.

        One behind another they are only lost without perspective; around a bend always,
        but only for a viewer above or below it.
        """
        beside = name in ("left", "right")
        if self.gap <= 0 or not (self.bent == ("upwards" if beside else "sideways")
                                 or parallel and not self.bent):
            return 0.0
        gap, most = ((2 * self.gap, _MOST_TURNED_BENT) if self.bent
                     else (self.gap, _MOST_TURNED))
        return min(float(np.degrees(np.arctan2(
            2 * gap, self.width if beside else self.height))), most)


def view(name, dims, like, aspect, pictures=None):
    """One of :data:`VIEWS`, fitting the box, in the projection of *like*.

    The :class:`Pictures` of a filled volume turn it a few degrees where they would all be
    seen edge-on, so not at all.
    """
    yaw, pitch = VIEWS[name]
    if pictures is not None and name in _EDGE_ON:
        turn = pictures.turn(name, like.parallel)
        turn_yaw, turn_pitch = _EDGE_ON[name]
        yaw, pitch = yaw + turn_yaw * turn, pitch + turn_pitch * turn
    return fit(dims, from_angles((0, 0, 0), 1, yaw, pitch, view_angle=like.view_angle,
                                 parallel=like.parallel), aspect)


# --- between two poses -------------------------------------------------------

def ease(t):
    """Start and stop gently."""
    return t * t * (3 - 2 * t)


def linear(t):
    return t


def _between(a, b, t, axes):
    """Size of the picture in equal steps, and the focal point along with it.

    Tying the two together keeps the point still that a zoom goes towards.  The
    size counts, not the distance: when the lens changes too, what is at the
    focal point then changes evenly, or not at all.
    """
    near, far = a.parallel_scale, b.parallel_scale
    size = near * (far / near) ** t
    share = (size - near) / (far - near) if abs(far / near - 1) > 1e-6 else t
    focal = np.asarray(a.focal) + np.subtract(b.focal, a.focal) * share
    angle = a.view_angle + (b.view_angle - a.view_angle) * t
    like = replace(b if t > 0.5 else a, view_angle=angle)
    return _pose(like, focal, axes, size / np.tan(np.radians(angle) / 2))


def interpolate(a, b, t, easing=ease):
    """From *a* (t=0) to *b* (t=1) with a level horizon, like a crane."""
    if t <= 0:
        return a
    if t >= 1:
        return b
    t = easing(t)
    first, last = angles(a), angles(b)
    # Beyond straight up or down the same direction has other angles; those that are nearer
    # go over the top instead of turning round on the spot
    over = last[0] + 180, 180 - last[1], last[2] + 180
    last = min((last, over), key=lambda goal: sum(
        abs(shortest(l - f)) for f, l in zip(first, goal)))
    now = [f + shortest(l - f) * t for f, l in zip(first, last)]
    return _between(a, b, t, from_angles((0, 0, 0), 1, *now).axes())


def approach(a, b, t):
    """Part of the way from *a* to *b* by the shortest turn, whatever is up."""
    if t <= 0:
        return a
    if t >= 1:
        return b
    start, goal = np.column_stack(a.axes()), np.column_stack(b.axes())
    matrix = goal @ start.T
    angle = np.arccos(np.clip((np.trace(matrix) - 1) / 2, -1, 1))
    if angle > 1e-9:
        axis = np.array([matrix[2, 1] - matrix[1, 2], matrix[0, 2] - matrix[2, 0],
                         matrix[1, 0] - matrix[0, 1]])
        if np.linalg.norm(axis) < 1e-6:  # half a turn: any column shows its axis
            column = (matrix + np.eye(3))[:, np.argmax(np.diag(matrix))]
            axis = column
        start = _rotation(axis, np.degrees(angle) * t) @ start
    return _between(a, b, t, start.T)


def is_close(a, b, tolerance=1e-4):
    """Whether nobody could see a difference between two poses."""
    size = max(b.distance, 1e-9)
    return (a.parallel == b.parallel
            and np.linalg.norm(np.subtract(a.position, b.position)) < tolerance * size
            and np.linalg.norm(np.subtract(a.focal, b.focal)) < tolerance * size
            and np.linalg.norm(np.subtract(_unit(a.up), _unit(b.up))) < tolerance)
