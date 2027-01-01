"""Cuts the 3D view open.  The graphics card does it; no geometry is copied."""

import numpy as np
from vtkmodules.vtkCommonDataModel import vtkPlane
from vtkmodules.vtkRenderingCore import vtkActor

#: name -> the way the cut moves: first frame to last, and as the viewer of the
#: first frame sees it from left to right and from top to bottom
AXES = {
    "Time": (0.0, 0.0, 1.0),
    "Width": (-1.0, 0.0, 0.0),
    "Height": (0.0, -1.0, 0.0),
    "Free": None,
}


class Clipping:
    """One cut, or two that leave a slab.  Changing it doesn't draw."""

    def __init__(self):
        self._planes = vtkPlane(), vtkPlane()
        self._halves = {}        # actor -> its cut, for those that a scan cuts in half
        self.reset()

    def reset(self):
        self.on = False
        self.axis = "Time"
        self.position = 0.5    # along the axis, 0 to 1
        self.flip = False      # keep what is before the cut
        self.slab = False
        self.thickness = 0.1   # of the slab, as part of the axis
        self.direction = (0.0, 0.0, 1.0)  # of "Free"

    def cuts(self, dims):
        """``(point, normal)`` of each cut; the side of the normal stays."""
        normal = np.array(AXES[self.axis] or self.direction, float)
        corners = np.array(np.meshgrid(*[(0.0, d) for d in dims])).reshape(3, -1).T
        reach = corners @ normal
        low, length = reach.min(), np.ptp(reach)

        def point(part):
            return tuple(normal * (low + part * length))

        if self.slab:
            half = self.thickness / 2
            return [(point(self.position - half), tuple(normal)),
                    (point(self.position + half), tuple(-normal))]
        return [(point(self.position), tuple(-normal if self.flip else normal))]

    def apply(self, actors, dims, halved=None, along_time=()):
        """Cut exactly *actors*; calling it again changes nothing.

        *halved* has a ``(point, normal)`` for actors that also lose one half,
        whether the volume is cut open or not.  Those *along_time* are beside the
        volume: only a cut between moments says anything about them.
        """
        halved = halved or {}
        cuts = self.cuts(dims) if self.on and dims is not None else []
        for plane, (origin, normal) in zip(self._planes, cuts):
            plane.SetOrigin(origin)
            plane.SetNormal(normal)
        self._halves = {actor: self._halves.get(actor) or vtkPlane() for actor in halved}
        for actor, (point, normal) in halved.items():
            self._halves[actor].SetOrigin(point)
            self._halves[actor].SetNormal(normal)
        plain = list(self._planes[:len(cuts)])
        beside = plain if self.axis == "Time" else []
        for actor in [*actors, *along_time]:
            if not isinstance(actor, vtkActor):
                continue  # labels stay whole
            wanted = plain + [self._halves[actor]] if actor in halved else plain
            if actor in along_time:
                wanted = beside
            mapper = actor.GetMapper()
            planes = mapper.GetClippingPlanes()
            now = [planes.GetItem(i) for i in range(planes.GetNumberOfItems())] if planes else []
            if now != wanted:
                mapper.RemoveAllClippingPlanes()
                for plane in wanted:
                    mapper.AddClippingPlane(plane)
