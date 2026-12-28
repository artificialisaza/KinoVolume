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

    def apply(self, actors, dims):
        """Cut exactly *actors*; calling it again changes nothing."""
        cuts = self.cuts(dims) if self.on and dims is not None else []
        for plane, (origin, normal) in zip(self._planes, cuts):
            plane.SetOrigin(origin)
            plane.SetNormal(normal)
        for actor in actors:
            if not isinstance(actor, vtkActor):
                continue  # labels stay whole
            mapper = actor.GetMapper()
            planes = mapper.GetClippingPlanes()
            if (planes.GetNumberOfItems() if planes else 0) != len(cuts):
                mapper.RemoveAllClippingPlanes()
                for plane in self._planes[:len(cuts)]:
                    mapper.AddClippingPlane(plane)
