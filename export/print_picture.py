"""Draws a :class:`~export.print_solid.Body` as a lit picture, without a graphics card.

Points are painted from back to front as small squares.  That is enough for a preview that
can be turned, and it works in any thread and on any computer.
"""

import numpy as np

from export.print_solid import normals

_LIGHT = np.array((-0.45, -0.75, 0.75)) / np.linalg.norm((-0.45, -0.75, 0.75))
_FILL = np.array((0.8, -0.3, 0.1)) / np.linalg.norm((0.8, -0.3, 0.1))
_CLAY = 226, 221, 212


class Picture:
    """A body, ready to be drawn from any side."""

    def __init__(self, body):
        corners = body.points[body.triangles].astype(np.float32)
        faces = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        outwards = normals(body.points, body.triangles)
        middle = (body.points.max(axis=0) + body.points.min(axis=0)) / 2
        # The middles of the triangles as well: twice as many points, no holes.
        self._points = np.float32(np.vstack((body.points, corners.mean(axis=1))) - middle)
        self._normals = np.float32(np.vstack((outwards, outwards[body.triangles].mean(axis=1))))
        colors = np.full((len(body.points), 3), _CLAY) if body.colors is None else body.colors
        self._colors = np.float32(np.vstack((colors, colors[body.triangles[:, 0]])))
        self._ambient = 0.24 if body.colors is None else 0.55   # colours must stay visible
        self._cell = float(np.sqrt(np.median(np.linalg.norm(faces, axis=1)))) or 1.0
        self.radius = float(np.linalg.norm(np.ptp(body.points, axis=0)) / 2) or 1.0

    def draw(self, wide, high, turn=30.0, tilt=20.0, back=(30, 30, 30), zoom=1.0):
        """RGB bytes.  *turn* goes around the height, *tilt* looks down; both in degrees.

        At 0 the viewer stands before the first frame.
        """
        a, b = np.radians(turn), np.radians(tilt)
        right = -np.array((np.cos(a), np.sin(a), 0))
        away = np.array((np.sin(a) * np.cos(b), -np.cos(a) * np.cos(b), -np.sin(b)))
        up = np.cross(right, away)
        scale = zoom * min(wide, high) * 0.48 / self.radius
        side = max(1, int(np.ceil(self._cell * scale)) + 1)
        x = np.int32(wide / 2 + self._points @ np.float32(right) * scale - side / 2)
        y = np.int32(high / 2 - self._points @ np.float32(up) * scale - side / 2)
        seen = np.flatnonzero((x > -side) & (x < wide) & (y > -side) & (y < high)
                              & (self._normals @ np.float32(away) < 0.35))
        depth = self._points[seen] @ np.float32(away)
        order = np.argsort(-depth, kind="stable")
        seen, depth = seen[order], depth[order]
        # The lamps go along with the viewer.
        frame = np.array((right, away, up))
        light = np.clip(self._normals[seen] @ np.float32(_LIGHT @ frame), 0, 1)
        fill = np.clip(self._normals[seen] @ np.float32(_FILL @ frame), 0, 1)
        far = np.clip(0.5 + depth / (2.4 * self.radius), 0, 1)
        shade = (self._ambient + 0.72 * light + 0.16 * fill) * (1.06 - 0.3 * far)
        shown = np.uint8(np.clip(self._colors[seen] * shade[:, None], 0, 255))
        picture = np.empty(((high + 2 * side) * (wide + 2 * side), 3), np.uint8)
        picture[:] = back
        place = (y[seen] + side) * (wide + 2 * side) + x[seen] + side
        nearest = np.full(len(picture), -1, np.int32)
        numbers = np.arange(len(seen), dtype=np.int32)
        for row in range(side):
            for column in range(side):
                # Later ones are nearer.
                at = place + row * (wide + 2 * side) + column
                part = np.full(len(picture), -1, np.int32)
                part[at] = numbers
                np.maximum(nearest, part, out=nearest)
        hit = nearest >= 0
        picture[hit] = shown[nearest[hit]]
        picture = picture.reshape(high + 2 * side, wide + 2 * side, 3)
        return picture[side:-side, side:-side].copy()


def side_of(right, back):
    """*turn* and *tilt* that show a body as a camera sees the volume on screen.

    *right* and *back* are the camera's directions, back from what it looks at to itself.
    """
    # On screen y is up and z is time; on the plate z is up and time runs along -y.
    turn = np.degrees(np.arctan2(right[2], -right[0]))
    return float(turn), float(np.degrees(np.arcsin(np.clip(back[1], -1, 1))))
