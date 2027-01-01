"""Turns the visible parts of a Fill volume into one solid body that can be printed.

Each frame gives an outline: what is cut out, or what "Show" leaves.  The outlines are
stacked in time and the space between two of them is filled, so that a walk becomes one
curved body and not a row of cards.  The body stands as the volume stands on screen: time
goes away from the viewer, the picture is upright.  If time is bent, the body is made on
a straight line first and its surface is bent then.  No Qt here.

Inside, all lengths are cells of a grid ``[time][height][width]`` with the height counted
upwards, and the field holds how deep each cell lies inside the body (negative outside).
"""

import math
from dataclasses import dataclass, replace

import cv2
import numpy as np
from PIL import Image

from export.time_shape import STAIRS, TWIST
from processing.visible_parts import Show, Strengths, cut_out
from utils.language import tr

NOTHING, FLOOR, SUPPORTS = "nothing", "floor", "supports"
_FAR = 40                   # cells; outlines farther apart than this don't grow together
_MOST_CELLS = 70e6          # more would need several gigabytes
_FLOOR, _FEET = 2.5, 1.6    # mm: how thick the floor is, how thick a support (its radius)
_EVERY = 25                 # mm between the supports of a long piece
GREY = 200, 200, 200        # of what isn't part of the film
_FILM_GREY = 128, 128, 128  # of what is, where no frame nearby shows anything
_LAYERS_AROUND = 2          # in which a colour is looked for


class NothingSolid(ValueError):
    """There is nothing to print, with the reason for the user."""


@dataclass(frozen=True)
class Print:
    """How the body is made.  All in millimetres."""

    size: float = 120.0         # the longest side of the volume
    detail: float = 0.6         # the side of a cell
    smooth: float = 0.8         # how far unevenness is evened out
    thicker: float = 0.4        # added all around, so that thin parts don't break
    smallest: float = 5.0       # loose pieces shorter than this are left out
    stand: str = SUPPORTS


@dataclass(frozen=True)
class Body:
    """A closed surface in millimetres; the height is the third number."""

    points: np.ndarray          # (n, 3), float
    triangles: np.ndarray       # (m, 3), counted from 0, outwards
    pieces: int                 # that don't touch each other
    left_out: int               # small pieces that were removed
    colors: np.ndarray | None = None    # (n, 3) bytes

    @property
    def size(self):
        """Width, length in time and height."""
        return tuple(np.ptp(self.points, axis=0)) if len(self.points) else (0.0, 0.0, 0.0)

    @property
    def volume(self):
        """In cubic centimetres, filled."""
        a, b, c = (self.points[self.triangles[:, place]] for place in range(3))
        return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6000)


class Outlines:
    """The visible part of each frame as a small picture, 0 to 255, kept for the next time."""

    def __init__(self, paths, show=None):
        self.paths = list(paths)
        self.show = show if show is not None and show.on else None
        self._strengths = Strengths(self.paths) if self.show else None
        self._size, self._kept = None, {}

    def full(self, index):
        """The frame as RGBA in its own size."""
        with Image.open(self.paths[index]) as image:
            picture = np.array(image.convert("RGBA"))
        if self.show is None:
            return picture
        return cut_out(picture, self._strengths.of(index, self.show, picture), self.show)

    def at(self, index, size):
        """The visible part in this size, (width, height)."""
        if size != self._size:
            self._size, self._kept = size, {}
        if index not in self._kept:
            self._kept[index] = cv2.resize(
                self.full(index)[..., 3], size, interpolation=cv2.INTER_AREA)
        return self._kept[index]


def has_outlines(paths):
    """Whether the frames were cut out: whether anything of some of them is see-through."""
    for index in {0, len(paths) // 2, len(paths) - 1} if paths else ():
        with Image.open(paths[index]) as image:
            if image.mode == "RGBA" and image.getextrema()[3][0] < 128:
                return True
    return False


def suggested(paths, show):
    """What to begin with: what is on screen, or what moves if that is a full block."""
    return show if (show is not None and show.on) or has_outlines(paths) else Show.of("moves")


def can_stand(shape):
    """Whether a floor can follow the line of time, which it can't if the line climbs."""
    return shape.is_straight or not (shape.upwards or shape.kind in (TWIST, STAIRS))


def fitting(layout, how):
    """*how* with cells large enough for the memory."""
    cells = 1.0
    for side in (layout.width, layout.height, layout.length):
        cells *= side * _scale(layout, how) / how.detail + 2 * _margin(how)
    if cells <= _MOST_CELLS:
        return how
    return replace(how, detail=how.detail * (cells / _MOST_CELLS) ** (1 / 3) * 1.02)


def _scale(layout, how):
    """Millimetres for each pixel of the film."""
    return how.size / max(*layout.box, 1e-9)


def _margin(how):
    """Empty cells around the picture: the body may grow into them, and must close there."""
    return math.ceil((how.thicker + 2 * how.smooth) / how.detail) + 2


def make(outlines, layout, how, progress=lambda done, total: None, colors=False):
    """The :class:`Body` of a volume.  Raises :class:`NothingSolid`.

    An exception that is raised in *progress* stops the work.
    """
    if not outlines.paths or not layout.frame_indices:
        raise NothingSolid(tr("There are no frames."))
    if not can_stand(layout.shape):
        how = replace(how, stand=NOTHING)
    how = fitting(layout, how)
    scale, margin = _scale(layout, how), _margin(how)
    field = _field(outlines, layout, how, scale, progress)
    if field.max() <= 0:
        raise NothingSolid(tr("Nothing is left. Choose something else, or show more of it."))
    _fill_hollows(field)
    left_out = _drop_small(field, how.smallest / how.detail)
    if field.max() <= 0:
        raise NothingSolid(tr("Only small loose pieces are left. Choose a smaller “Smallest "
                              "piece”, or show more."))
    film = field.copy() if colors and how.stand != NOTHING else None
    lift = 0
    if how.stand != NOTHING:
        field, lift = _on_floor(field, how)
        _keep_inside(field, layout, margin)
    points, triangles = _surface(field)
    pieces = len(_pieces(field)[1])
    body_colors = None
    if colors:
        body_colors = _colors(points, triangles, outlines, layout, how, scale,
                              field if film is None else film, lift, progress)
    points = _bent(points, layout, how.detail / scale, margin, lift)
    # These are (width, height up, time away from the viewer).  On the plate of a printer
    # the height is the third number: a turn, not a mirror.
    turned = np.column_stack((points[:, 0], -points[:, 2], points[:, 1])) * how.detail
    return Body(np.float32(turned - turned.min(axis=0)), triangles, pieces, left_out,
                body_colors)


# --- the field ---------------------------------------------------------------------------

def _field(outlines, layout, how, scale, progress):
    margin, cell = _margin(how), how.detail / scale     # cell: film pixels
    wide, high, deep = (max(1, round(side / cell))
                        for side in (layout.width, layout.height, layout.length))
    field = np.full((deep + 2 * margin, high + 2 * margin, wide + 2 * margin), -float(_FAR),
                    np.float32)
    last, depths = len(outlines.paths) - 1, {}
    for layer in range(deep):
        progress(layer, deep)
        place = (layer + 0.5) / deep * last
        below = int(place)
        near = below, min(below + 1, last)
        for index in near:
            if index not in depths:
                depths[index] = _depth(outlines.at(index, (wide, high)), margin)
        for index in [index for index in depths if index < below]:
            del depths[index]
        share = place - below
        field[margin + layer] = (1 - share) * depths[near[0]] + share * depths[near[1]]
    if field[margin:-margin, margin:-margin, margin:-margin].min() > 0:
        raise NothingSolid(
            tr("Everything is visible, so this would be a plain block. Cut out the frames, or "
               "choose what becomes solid."))
    for away in range(margin):          # flat ends, which can grow like the other sides
        np.minimum(field[margin], -0.5 - away, out=field[margin - 1 - away])
        np.minimum(field[-margin - 1], -0.5 - away, out=field[deep + margin + away])
    for layer in range(deep):
        deepest = min(layer, deep - 1 - layer) + 0.5
        if deepest < _FAR:
            np.minimum(field[margin + layer], deepest, out=field[margin + layer])
    if layout.picture_flipped:      # as on screen: the columns run the other way
        field = field[:, :, ::-1].copy()
    if how.smooth > 0:
        _soften(field, how.smooth / how.detail)
    field += how.thicker / how.detail
    for side in (field[0], field[-1], field[:, 0], field[:, -1], field[:, :, 0],
                 field[:, :, -1]):
        np.minimum(side, -0.5, out=side)        # it must be closed
    _keep_inside(field, layout, margin)
    return field


def _keep_inside(field, layout, margin):
    """Bent time has room for the pictures and no more: beyond, frames would meet."""
    shape = layout.shape
    if shape.is_straight or shape.kind == TWIST:
        return
    if shape.upwards:
        field = field.swapaxes(1, 2)
    np.minimum(field[:, :, :margin + 1], -0.5, out=field[:, :, :margin + 1])
    np.minimum(field[:, :, -margin - 1:], -0.5, out=field[:, :, -margin - 1:])


def _depth(outline, margin):
    """How far inside each cell is, in cells, with the height upwards."""
    inside = np.zeros((outline.shape[0] + 2 * margin, outline.shape[1] + 2 * margin), np.uint8)
    inside[margin:-margin, margin:-margin] = outline[::-1] > 127
    if not inside.any():
        return np.full(inside.shape, -float(_FAR), np.float32)
    depth = cv2.distanceTransform(inside, cv2.DIST_L2, 5) - cv2.distanceTransform(
        1 - inside, cv2.DIST_L2, 5)
    depth -= 0.5 * np.sign(depth)               # the border runs between two cells
    return np.clip(depth, -_FAR, _FAR)


def _soften(field, sigma):
    """A Gaussian blur in all three directions, in place."""
    size = 2 * math.ceil(2.5 * sigma) + 1
    for layer in field:
        cv2.GaussianBlur(layer, (size, size), sigma, dst=layer, borderType=cv2.BORDER_REPLICATE)
    kernel = cv2.getGaussianKernel(size, sigma, cv2.CV_32F)
    for row in range(field.shape[1]):           # time runs down in these
        side = field[:, row]
        side[:] = cv2.filter2D(side, -1, kernel, borderType=cv2.BORDER_REPLICATE)


def _pieces(field):
    """``(labels, sizes)``: which piece each cell is in, from 1 for the largest; 0 outside."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkImagingMorphological import vtkImageConnectivityFilter

    finder = vtkImageConnectivityFilter()
    finder.SetInputData(_image(np.uint8(field > 0)))
    finder.SetScalarRange(1, 1)
    finder.SetExtractionModeToAllRegions()
    finder.SetLabelModeToSizeRank()
    finder.SetLabelScalarTypeToInt()
    finder.Update()
    sizes = finder.GetExtractedRegionSizes()
    labels = vtk_to_numpy(finder.GetOutput().GetPointData().GetScalars()).reshape(field.shape)
    return labels.copy(), [sizes.GetValue(place) for place in range(sizes.GetNumberOfTuples())]


def _image(cells):
    from vtkmodules.util.numpy_support import numpy_to_vtk
    from vtkmodules.vtkCommonDataModel import vtkImageData

    image = vtkImageData()
    image.SetDimensions(*cells.shape[::-1])
    image.GetPointData().SetScalars(numpy_to_vtk(cells.ravel(), deep=True))
    return image


def _fill_hollows(field):
    """Rooms inside the body that nobody can see would only trap powder or resin."""
    labels, sizes = _pieces(-field)
    if len(sizes) > 1:
        field[(labels > 0) & (labels != labels[0, 0, 0])] = 0.5


def _drop_small(field, least):
    """Remove pieces whose longest side is under *least* cells, and say how many."""
    labels, sizes = _pieces(field)
    if len(sizes) < 2:
        return 0
    low, high = _boxes(labels, len(sizes))
    small = (high - low + 1).max(axis=1) < least
    small[0] = False                            # the largest stays
    field[np.concatenate(([False], small))[labels]] = -0.5
    return int(small.sum())


def _boxes(labels, count):
    """The first and last cell of each piece in each direction, as two (count, 3) tables."""
    low, high = np.full((count, 3), 1 << 30), np.full((count, 3), -1)
    for layer, cells in enumerate(labels):
        rows, columns = np.nonzero(cells)
        if not len(rows):
            continue
        names = cells[rows, columns] - 1
        for axis, places in enumerate((np.full(len(rows), layer), rows, columns)):
            np.minimum.at(low[:, axis], names, places)
            np.maximum.at(high[:, axis], names, places)
    return low, high


def _on_floor(field, how):
    """The field with a floor below and, if wanted, supports under all that hangs.

    Returns it and by how many cells everything went up.
    """
    solid = field > 0
    lowest = int(np.nonzero(solid.any(axis=(0, 2)))[0][0])
    thick = max(2, round(_FLOOR / how.detail))
    # The lowest part goes a little into the floor, so that it holds.
    lift = max(0, thick + 2 - lowest)
    if lift:
        field = np.concatenate(
            [np.full((field.shape[0], lift, field.shape[2]), -float(_FAR), np.float32), field],
            axis=1)
    top = lowest + lift + max(1, round(0.5 / how.detail))
    bottom = top - thick
    margin = _margin(how) - 1
    rows = np.arange(field.shape[1], dtype=np.float32)
    inside = np.minimum(top - rows, rows - bottom)[None, :, None]
    layers, columns = (np.minimum(place, place[::-1]) - margin for place in (
        np.arange(field.shape[0], dtype=np.float32), np.arange(field.shape[2],
                                                               dtype=np.float32)))
    plate = np.minimum(np.minimum(layers[:, None, None], columns[None, None, :]), inside) + 0.5
    if how.stand == SUPPORTS:
        _support(field, top, how)
    np.maximum(field, plate, out=field)
    return field, lift


def _support(field, top, how):
    """Round columns from the floor to the lowest places of each piece."""
    labels, sizes = _pieces(field)
    every = max(4, round(_EVERY / how.detail))
    radius = max(1.2, _FEET / how.detail)
    reach = math.ceil(radius) + 2
    for begin in range(0, field.shape[0], every):
        part = labels[begin:begin + every]
        lowest = {}
        for row in range(part.shape[1]):        # from the floor upwards
            names = np.unique(part[:, row])
            for name in names[names > 0]:
                if name not in lowest:
                    lowest[int(name)] = row
        for name, row in lowest.items():
            if row <= top:                      # it stands by itself
                continue
            layers, columns = np.nonzero(part[:, row] == name)
            layer, column = (int(np.median(place)) for place in (layers, columns))
            nearest = np.argmin((layers - layer) ** 2 + (columns - column) ** 2)
            layer, column = begin + int(layers[nearest]), int(columns[nearest])
            # Deep enough into the piece to hold.
            end = min(field.shape[1] - 2, row + math.ceil(radius))
            behind, before = max(1, layer - reach), min(field.shape[0] - 1, layer + reach + 1)
            left, right = max(1, column - reach), min(field.shape[2] - 1, column + reach + 1)
            z, x = np.ogrid[behind:before, left:right]
            column_field = np.float32(radius - np.hypot(z - layer, x - column))
            room = field[behind:before, top - 1:end, left:right]
            np.maximum(room, column_field[:, None, :], out=room)


# --- the surface -------------------------------------------------------------------------

def _surface(field):
    """``(points, triangles)`` of the border of the body, in cells, outwards."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D

    field = np.where(np.abs(field) < 1e-3, np.float32(1e-3), field)     # no empty triangles
    finder = vtkFlyingEdges3D()
    finder.SetInputData(_image(field))
    finder.SetValue(0, 0.0)
    finder.ComputeNormalsOff()
    finder.ComputeGradientsOff()
    finder.ComputeScalarsOff()
    finder.Update()
    mesh = finder.GetOutput()
    points = vtk_to_numpy(mesh.GetPoints().GetData()).astype(np.float64)
    triangles = vtk_to_numpy(mesh.GetPolys().GetConnectivityArray()).reshape(-1, 3)
    triangles = triangles.astype(np.int64)
    a, b, c = (points[triangles[:, place]] for place in range(3))
    if np.einsum("ij,ij->", a, np.cross(b, c)) < 0:
        triangles = triangles[:, ::-1]
    return points, triangles.copy()


def _bent(points, layout, cell, margin, lift):
    """Points of the grid where they are in the volume, in cells."""
    if layout.shape.is_straight:
        return points
    x, y, z = ((points - (0, lift, 0) - margin + 0.5) * cell).T
    layers = max(1, round(layout.length / cell))
    z = z / (layers * cell)                 # part of the time; a little more at both ends
    placed = layout.placed(z * layout.depth)
    beyond = (z - np.clip(z, 0, 1)) * layout.length
    return (placed.at(x - layout.width / 2, y - layout.height / 2)
            + placed.turns[:, :, 2] * beyond[:, None]) / cell


def _colors(points, triangles, outlines, layout, how, scale, film, lift, progress):
    """The colour of the film at each point, from the nearest visible place of its frame.

    *film* is the field without floor and supports, which stay grey.
    """
    margin, cell = _margin(how), how.detail / scale
    # The border was grown and evened out, so the frame of a point may show nothing there.
    inner = points - normals(points, triangles) * (1 + (how.thicker + how.smooth) / how.detail)
    deep = film.shape[0] - 2 * margin
    layers = np.clip(np.rint(inner[:, 2] - margin), 0, deep - 1).astype(int)
    columns = (inner[:, 0] - margin + 0.5) * cell / layout.width
    if layout.picture_flipped:
        columns = 1 - columns
    rows = 1 - (inner[:, 1] - lift - margin + 0.5) * cell / layout.height
    # Each point lies between two cells, one of which is inside.
    ours = np.zeros(len(points), bool)
    for side in (np.floor(points), np.ceil(points)):
        at = side.astype(int) - (0, lift, 0)
        x, y, z = (np.clip(at[:, axis], 0, film.shape[2 - axis] - 1) for axis in range(3))
        ours |= film[z, y, x] > -0.02
    ours = np.flatnonzero(ours)
    colors = np.full((len(points), 3), GREY, np.uint8)
    if not len(ours):
        return colors
    order = ours[np.argsort(layers[ours], kind="stable")]
    layers = layers[order]
    colors[order] = _FILM_GREY
    x, y, away = columns[order], rows[order], np.full(len(order), np.inf, np.float32)
    last = len(outlines.paths) - 1
    for layer in range(deep):
        progress(layer, deep)
        # The body is blended in time, so a neighbour may show what this frame doesn't.
        begin, end = np.searchsorted(layers, (layer - _LAYERS_AROUND, layer + _LAYERS_AROUND + 1))
        if begin == end:
            continue
        found = _nearest_colors(outlines.full(round((layer + 0.5) / deep * last)))
        if found is None:
            continue
        picture, distance, places = found
        high, wide = distance.shape
        at = (np.clip(y[begin:end] * high, 0, high - 1).astype(int),
              np.clip(x[begin:end] * wide, 0, wide - 1).astype(int))
        far = distance[at] + 2 * cell * np.abs(layers[begin:end] - layer)
        better = far < away[begin:end]
        away[begin:end][better] = far[better]
        colors[order[begin:end][better]] = picture[places[at][better]]
    return colors


def _nearest_colors(picture):
    """``(colours, distance, places)``: the nearest visible colour of each place.

    None if nothing is visible.
    """
    visible = np.uint8(picture[..., 3] > 127)
    if not visible.any():
        return None
    # At its border the colour is mixed with what lay behind.
    inner = cv2.erode(visible, np.ones((3, 3), np.uint8), iterations=2)
    inner = inner if inner.any() else visible
    distance, labels = cv2.distanceTransformWithLabels(
        1 - inner, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    of_label = np.zeros(int(labels.max()) + 1, np.int64)
    of_label[labels[inner > 0]] = np.flatnonzero(inner)
    return picture[..., :3].reshape(-1, 3), distance, of_label[labels]


def normals(points, triangles):
    """The direction outwards at each point."""
    corners = points[triangles]
    faces = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    result = np.column_stack([sum(
        np.bincount(triangles[:, corner], faces[:, axis], len(points))
        for corner in range(3)) for axis in range(3)])
    return result / np.maximum(np.linalg.norm(result, axis=1, keepdims=True), 1e-12)
