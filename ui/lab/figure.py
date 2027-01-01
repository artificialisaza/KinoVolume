"""Pictures and videos of the 3D view of the Lab, for a text, a slide or a screen.

They show what the view shows, drawn again in the size that is asked for: letters and
lines stay sharp, and the planes come from the film itself instead of the small pictures
that the view on the screen uses.  Everything here can run in the background.
"""

import math
import os
from dataclasses import dataclass, replace

import cv2
import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPolygonF

from config import APP_NAME, APP_VERSION
from lab import LabError
from lab.sections import Window, read_sides
from lab.units import clock, seconds
from models.video_source import VideoSource
from ui.lab import style
from ui.lab.boxes import VIEWS, Look
from ui.lab.canvas import image_of
from ui.lab.volume_drawing import PAPER, SCREEN, Inks, Scene, VolumeDrawing, measured
from ui.preview.video_recorder import (
    MP4, PRORES, VideoRecorder, even, free_name, is_transparent)
from utils.language import tr

_MOST_LAYERS = 4000
_MARGIN = 20                    # around what is drawn, in pixels of the screen
_MOST_LOOKS = 60                # to find out how much room a move needs
_LEGEND_ROW = 20
_LEGEND_MARGIN = _MARGIN
_TITLE_SIZE = 18
_TITLE_ROOM = 40
_DOTS_PER_INCH = 96             # at which a figure is as large as the view on the screen
_CAPTION = 24                   # room for the line above each volume of a sheet
_GAP = 8                        # between them
_MOST_PIXELS = 16000            # of a side of a sheet
_SWING = 30.0                   # degrees to each side

STILL, TURN, SWING = "Stays where it is", "Turns once around", "Swings to both sides"
#: name -> what the reader sees
CAMERA_MOVES = {STILL: tr("Stays where it is"), TURN: tr("Turns once around"),
                SWING: tr("Swings to both sides"),
                **{f"Goes to “{name}”": tr("Goes to “{name}”", name=tr(name))
                   for name in VIEWS}}


@dataclass(frozen=True)
class Ground:
    """What is behind the block, and the ink that can be read on it."""

    inks: Inks
    color: QColor | None                # None: transparent


GROUNDS = {
    "White": Ground(PAPER, QColor("#ffffff")),
    "Dark, as on the screen": Ground(SCREEN, style.BACKGROUND),
    "Transparent, for light paper": Ground(PAPER, None),
    "Transparent, for dark slides": Ground(SCREEN, None),
}


@dataclass(frozen=True)
class View:
    """What is drawn, from where, and on what.

    *size* is that of the view on the screen, *sheet* the part around it that is drawn.
    """

    scene: Scene
    look: Look
    size: tuple
    ground: Ground
    legend: bool = False
    sheet: QRectF | None = None
    whole: bool = True                  # also what is beyond the edge of the panel
    shape: float | None = None          # width through height of the sheet
    title: str = ""

    def block(self):
        return self.scene.block(self.look, *self.size)

    def settled(self):
        """The view with a block that isn't cut: from the same side, but not from so near."""
        if not self.whole or QRectF(0, 0, *self.size).contains(_outline_of(self.block())):
            return self
        return replace(self, look=replace(self.look, zoom=1.0, shift=(0.0, 0.0)))

    def outline(self):
        """What would be drawn, without drawing it: a ``VolumeDrawing``."""
        return measured(self.scene, self.block())

    def legend_entries(self):
        """``(colour, meaning)`` of everything in the picture that has a colour."""
        return self.outline().legend if self.legend else []

    def needed(self):
        """The part of the sheet that has something on it, with a margin.

        Unless the *whole* is wanted, the edge of the view stays the edge where the block
        goes on beyond it, because one looks from close up.
        """
        drawing = self.outline()
        block, box = _outline_of(drawing.block), drawing.box.adjusted(
            -_MARGIN, -_MARGIN, _MARGIN, _MARGIN)
        view = QRectF(0, 0, *self.size)
        if self.whole:
            return box
        if block.left() < view.left():
            box.setLeft(view.left())
        if block.top() < view.top():
            box.setTop(view.top())
        if block.right() > view.right():
            box.setRight(view.right())
        if block.bottom() > view.bottom():
            box.setBottom(view.bottom())
        return box if box.isValid() else view


def _outline_of(block):
    return QRectF(QPolygonF([block.place(*place) for line in block.edges()
                             for place in line]).boundingRect())


# -- the planes, from the film --------------------------------------------------------------

class SharpPictures:
    """Gives the planes like ``boxes.Pictures``, but from the film in full size.

    *looks* are all the directions from which the block will be seen, *times* how many
    pixels of the picture a pixel of the screen has.  Close it afterwards.
    """

    def __init__(self, path, view, looks, times, progress=lambda done, total: None):
        scene, source = view.scene, view.scene.source
        self._size = source.width, source.height
        block = view.block()
        blocks = [scene.block(look, *view.size) for look in looks]
        zoom = max(look.zoom for look in looks) / view.look.zoom
        self._across = {axis: max(1, math.ceil(block.length(axis) * times * zoom))
                        for axis in "txy"}
        # Twice as many layers as pixels, so that fast changes blend instead of flickering
        self.window = Window.of(*scene.span, most=min(_MOST_LAYERS, 2 * self._across["t"]))
        places = []
        for axis, last, here in (("x", source.width - 1, scene.place[1]),
                                 ("y", source.height - 1, scene.place[2])):
            places.append(sorted({0 if each.is_away(axis) else last for each in blocks})
                          if scene.solid else [here])
        self._film = VideoSource(path)
        try:
            sides = read_sides(self._film.get_frame, self.window, self._size, *places,
                               progress=progress)
        except BaseException:
            self._film.close()
            raise
        self._sides = {(axis, at): self._image(pixels, "t", "y" if axis == "x" else "x")
                       for (axis, at), pixels in sides.items()}
        self._frame = None, None

    def _image(self, pixels, across, down):
        """The pixels, made smaller first if there is less room than that.

        The painter looks only at the nearest pixels, which would make edges flicker.
        """
        height, width = pixels.shape[:2]
        size = min(width, self._across[across]), min(height, self._across[down])
        if size != (width, height):
            pixels = cv2.resize(np.ascontiguousarray(pixels), size, interpolation=cv2.INTER_AREA)
        return image_of(pixels)

    def get(self, axis, at):
        width, height = self._size
        if axis != "t":
            start, end = self.window.start, self.window.frame(self.window.layers)
            return (self._sides[axis, int(at)],
                    QRectF(start, 0, end - start, height if axis == "x" else width))
        if self._frame[0] != at:
            pixels = self._film.get_frame(int(at))
            if pixels is not None or self._frame[1] is None:
                self._frame = at, None if pixels is None else self._image(pixels, "x", "y")
        return self._frame[1], QRectF(0, 0, width, height)

    def close(self):
        self._film.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


# -- the drawing ------------------------------------------------------------------------------

def _legend_places(entries, width):
    """Where each entry goes, in rows that fit into *width*, and how high they all are."""
    if not entries:
        return [], 0
    metrics = QFontMetricsF(style.small(12))
    places, x, y = [], _LEGEND_MARGIN, 6
    for _, meaning in entries:
        wide = min(26 + metrics.horizontalAdvance(meaning) + 18, width - 2 * _LEGEND_MARGIN)
        if x > _LEGEND_MARGIN and x + wide > width - _LEGEND_MARGIN:
            x, y = _LEGEND_MARGIN, y + _LEGEND_ROW
        places.append(QRectF(x, y, wide, _LEGEND_ROW))
        x += wide
    return places, y + _LEGEND_ROW + _LEGEND_MARGIN - 4


def legend_height(entries, width):
    return _legend_places(entries, width)[1]


def _draw_legend(painter, entries, width, top, inks):
    painter.setFont(style.small(12))
    metrics = painter.fontMetrics()
    for (color, meaning), place in zip(entries, _legend_places(entries, width)[0]):
        place = place.translated(0, top)
        painter.fillRect(QRectF(place.x(), place.center().y() - 2, 18, 4), style.color_of(color))
        painter.setPen(inks.ink)
        room = place.adjusted(26, 0, 0, 0)
        painter.drawText(room, Qt.AlignVCenter | Qt.AlignLeft,
                         metrics.elidedText(meaning, Qt.ElideRight, int(room.width())))


def title_height(view):
    return _TITLE_ROOM if view.title.strip() else 0


def _draw_title(painter, view, width):
    font = painter.font()
    font.setPixelSize(_TITLE_SIZE)
    font.setBold(True)
    painter.save()
    painter.setFont(font)
    painter.setPen(view.ground.inks.ink)
    room = QRectF(_MARGIN, _MARGIN / 2, max(1.0, width - 2 * _MARGIN), _TITLE_ROOM - _MARGIN / 2)
    text = painter.fontMetrics().elidedText(view.title.strip(), Qt.ElideRight,
                                            int(room.width()))
    painter.drawText(room, Qt.AlignLeft | Qt.AlignVCenter, text)
    painter.restore()


def draw(view, pixels, times, pictures, entries=()):
    """An image of *pixels* (width, height), and what was drawn in it.

    The title stands above the sheet and the legend below it.  *times*: how large a pixel
    of the screen becomes.
    """
    image = QImage(*pixels, QImage.Format_ARGB32_Premultiplied)
    if image.isNull():
        raise LabError(tr("There isn't enough memory for a picture of this size"))
    image.fill(view.ground.color or Qt.transparent)
    sheet = view.sheet or QRectF(0, 0, *view.size)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.scale(times, times)
        if title_height(view):
            _draw_title(painter, view, sheet.width())
            painter.translate(0, title_height(view))
        painter.translate(-sheet.topLeft())
        painter.setClipRect(sheet)
        drawing = VolumeDrawing(view.scene, view.block(), sheet, view.ground.inks)
        drawing.draw(painter, pictures)
        painter.setClipping(False)
        painter.translate(sheet.topLeft())
        _draw_legend(painter, entries, sheet.width(), sheet.height(), view.ground.inks)
    return image, drawing


def still(view, times):
    """``(view, pixels, legend entries)`` of the figure, cut to what is on it or in shape."""
    view = view.settled()
    entries, sheet = view.legend_entries(), view.needed()
    if view.shape:
        wide = sheet.width()
        for _ in range(3):              # a wider sheet can need fewer rows for the legend
            around = legend_height(entries, wide) + title_height(view)
            wide = max(sheet.width(), (sheet.height() + around) * view.shape)
        sheet = _around(sheet, wide, wide / view.shape - around)
    view, width = replace(view, sheet=sheet), sheet.width()
    pixels = (round(width * times), round(
        (sheet.height() + legend_height(entries, width) + title_height(view)) * times))
    return view, tuple(max(1, side) for side in pixels), entries


def _around(sheet, width, height):
    """A sheet of another size with the same middle."""
    middle = sheet.center()
    return QRectF(middle.x() - width / 2, middle.y() - height / 2, width, height)


def draw_still(view, times, pictures):
    view, pixels, entries = still(view, times)
    return draw(view, pixels, times, pictures, entries)


# -- saving -----------------------------------------------------------------------------------

def describe(scene):
    """What a picture shows, for its file."""
    source, (start, end) = scene.source, scene.span
    return (tr("{title}, frames {start} to {value} ({clock} to {clock2})", title=source.title,
               start=start, value=end - 1, clock=clock(start, source.fps),
               clock2=clock(end, source.fps)))


def save_still(path, folder, name, view, times, progress=lambda done, total: None):
    """Save the view of the film at *path* as a PNG and return its name."""
    view = view.settled()
    with SharpPictures(path, view, [view.look], times, progress) as pictures:
        image, _ = draw_still(view, times, pictures)
    return _write(image, folder, name, times, describe(view.scene))


def _write(image, folder, name, times, about):
    dots = round(_DOTS_PER_INCH * times / 0.0254)
    image.setDotsPerMeterX(dots)
    image.setDotsPerMeterY(dots)
    image.setText("Description", about)
    image.setText("Software", f"{APP_NAME} {APP_VERSION}")
    target = free_name(os.path.join(folder, name + ".png"))
    if not image.save(target, "PNG"):
        if os.path.exists(target):
            os.remove(target)
        raise LabError(tr("The picture can't be written. Is there room on the disk?"))
    return target


@dataclass(frozen=True)
class Move:
    """What moves in a video: the shown frame, the camera, or both."""

    camera: str = STILL
    scan: bool = True
    length: float = 10.0                # seconds
    fps: int = 25

    @property
    def count(self):
        return max(1, round(self.length * self.fps))

    def look(self, look, share):
        """From where one looks after this share of the time, 0 to 1."""
        if self.camera == TURN:
            return replace(look, yaw=look.yaw + 360 * share)
        if self.camera == SWING:
            return replace(look, yaw=look.yaw + _SWING * math.sin(2 * math.pi * share))
        if self.camera == STILL:
            return look
        yaw, pitch = VIEWS[self.camera.partition("“")[2].rstrip("”")]
        share = share * share * (3 - 2 * share)             # begins and ends softly
        turn = (yaw - look.yaw + 180) % 360 - 180
        return replace(look, yaw=look.yaw + turn * share,
                       pitch=look.pitch + (pitch - look.pitch) * share,
                       zoom=look.zoom * (1 / look.zoom) ** share,
                       shift=tuple(side * (1 - share) for side in look.shift))

    def at(self, view, number, faster=1.0):
        """The view in the picture with this number.

        *faster*: how many times sooner than the video the film ends, and waits there.
        """
        last = max(1, self.count - 1)
        # A turn ends one step before its beginning, so that it can be played in a loop
        around = self.camera in (TURN, SWING)
        look = self.look(view.look, number / (self.count if around else last))
        scene = view.scene
        if self.scan:
            start, end = scene.span
            frame = start + round((end - 1 - start) * min(1.0, faster * number / last))
            scene = replace(scene, place=(frame, *scene.place[1:]))
        return replace(view, scene=scene, look=look)

    def looks(self, view):
        return [self.at(view, number).look for number in range(self.count)]


def fitted(view, move, pixels):
    """``(view, times, legend entries)`` for a video of exactly this many *pixels*.

    The sheet has room for everything that is on it at any time of the move.
    """
    view = view.settled()
    entries, count = view.legend_entries(), min(move.count, _MOST_LOOKS)
    numbers = {round(index * (move.count - 1) / max(1, count - 1)) for index in range(count)}
    if move.camera == STILL:
        numbers = {0}
    needed = QRectF()
    for number in sorted(numbers):
        needed = needed.united(move.at(view, number).needed())
    wide = needed.width()
    for _ in range(3):                  # a wider sheet can need fewer rows for the legend
        around = legend_height(entries, wide) + title_height(view)
        times = min(pixels[0] / wide, pixels[1] / (needed.height() + around))
        wide = pixels[0] / times
    around = legend_height(entries, wide) + title_height(view)
    sheet = _around(needed, wide, pixels[1] / times - around)
    return replace(view, sheet=sheet), times, entries


# -- several volumes on one sheet -------------------------------------------------------------

@dataclass(frozen=True)
class Sheet:
    """Several volumes from the same side in the same scale, each with a line of text.

    The views share look, size, ground and the ``reach`` of their scenes.
    """

    views: tuple
    captions: tuple
    columns: int = 0                    # 0: as many as look best
    title: str = ""
    legend: bool = False
    shape: float | None = None

    @property
    def ground(self):
        return self.views[0].ground

    def settled(self):
        """All from as far as the one that needs it most, so that the scale stays common."""
        settled = [view.settled() for view in self.views]
        far = next((view.look for old, view in zip(self.views, settled) if view is not old), None)
        if far is None:
            return self
        return replace(self, views=tuple(replace(view, look=far) for view in self.views))

    def at(self, move, number):
        """All volumes run together; the shorter ones wait at their end."""
        times = [float(seconds(view.scene.span[1] - view.scene.span[0], view.scene.source.fps))
                 for view in self.views]
        longest = max(times)
        return replace(self, views=tuple(
            move.at(view, number, longest / time if time else 1.0)
            for view, time in zip(self.views, times)))

    def legend_entries(self):
        entries = []
        for view in self.views if self.legend else ():
            entries += [entry for entry in view.outline().legend if entry not in entries]
        return entries


@dataclass(frozen=True)
class SheetPlan:
    """Where everything on a sheet goes, in pixels of the screen."""

    cell: QRectF                        # the part of every view that is drawn
    columns: int
    size: tuple
    corner: tuple                       # of the first cell
    entries: tuple                      # of the legend


def plan_sheet(sheet, sheets=None, shape=None):
    """Lay out a sheet; *sheets* are all states of it that must fit, for a video."""
    cell = QRectF()
    for state in sheets or [sheet]:
        for view in state.views:
            cell = cell.united(view.needed())
    wide, high = cell.width() + _GAP, cell.height() + _CAPTION + _GAP
    shape = shape or sheet.shape
    count = len(sheet.views)
    columns = min(sheet.columns, count) or min(
        range(1, count + 1),
        key=lambda number: _unlike(number * wide / (-(-count // number) * high), shape or 1.5))
    rows, entries = -(-count // columns), sheet.legend_entries()
    inner = columns * wide - _GAP, rows * high - _GAP
    width, top = inner[0], title_height(sheet)
    height = inner[1] + top + legend_height(entries, width)
    if shape:
        for _ in range(3):              # a wider sheet can need fewer rows for the legend
            around = top + legend_height(entries, width)
            width = max(inner[0], (inner[1] + around) * shape)
            height = max(width / shape, inner[1] + top + legend_height(entries, width))
    left = (width - inner[0]) / 2
    spare = height - inner[1] - top - legend_height(entries, width)
    return SheetPlan(cell, columns, (width, height), (left, top + spare / 2), tuple(entries))


def _unlike(shape, wanted):
    return abs(math.log(shape / wanted))


def draw_sheet(sheet, plan, pixels, times, pictures):
    """An image of *pixels*.  *pictures* has one entry for each volume, or None."""
    image = QImage(*pixels, QImage.Format_ARGB32_Premultiplied)
    if image.isNull():
        raise LabError(tr("There isn't enough memory for a picture of this size"))
    inks, cell, drawing = sheet.ground.inks, plan.cell, None
    image.fill(sheet.ground.color or Qt.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.scale(times, times)
        if title_height(sheet):
            _draw_title(painter, sheet, plan.size[0])
        for index, (view, caption, planes) in enumerate(
                zip(sheet.views, sheet.captions, pictures)):
            row, column = divmod(index, plan.columns)
            painter.save()
            painter.translate(plan.corner[0] + column * (cell.width() + _GAP),
                              plan.corner[1] + row * (cell.height() + _CAPTION + _GAP))
            painter.setFont(style.small(12, True))
            painter.setPen(inks.ink)
            room = QRectF(_MARGIN / 2, 2, cell.width() - _MARGIN, _CAPTION - 2)
            painter.drawText(room, Qt.AlignVCenter | Qt.AlignLeft, painter.fontMetrics(
                ).elidedText(caption, Qt.ElideRight, int(room.width())))
            painter.translate(-cell.x(), _CAPTION - cell.y())
            painter.setClipRect(cell)
            drawing = VolumeDrawing(view.scene, view.block(), cell, inks)
            drawing.draw(painter, planes)
            painter.restore()
        below = legend_height(plan.entries, plan.size[0])
        _draw_legend(painter, plan.entries, plan.size[0], plan.size[1] - below, inks)
    return image, drawing


def sheet_pixels(plan, times):
    return tuple(max(1, round(side * times)) for side in plan.size)


class _ManyPictures:
    """The planes of all volumes of a sheet; closes what was opened if one can't be read."""

    def __init__(self, paths, sheet, looks, times, progress):
        self.all = []
        try:
            for index, (path, view) in enumerate(zip(paths, sheet.views)):
                self.all.append(SharpPictures(
                    path, view, looks, times, lambda done, total, index=index: progress(
                        index * total + done, total * len(paths))))
        except BaseException:
            self.close()
            raise

    def close(self):
        for pictures in self.all:
            pictures.close()

    def __enter__(self):
        return self.all

    def __exit__(self, *_):
        self.close()


def save_sheet(paths, folder, name, sheet, times, progress=lambda done, total: None):
    """Save several volumes as one PNG and return its name."""
    sheet = sheet.settled()
    plan = plan_sheet(sheet)
    pixels = sheet_pixels(plan, times)
    if max(pixels) > _MOST_PIXELS:
        times *= _MOST_PIXELS / max(pixels)
        pixels = sheet_pixels(plan, times)
    with _ManyPictures(paths, sheet, [sheet.views[0].look], times, progress) as pictures:
        image, _ = draw_sheet(sheet, plan, pixels, times, pictures)
    return _write(image, folder, name, times,
                  "; ".join(describe(view.scene) for view in sheet.views))


def fitted_sheet(sheet, move, pixels):
    """``(sheet, plan, times)`` for a video of exactly this many *pixels*."""
    sheet, count = sheet.settled(), min(move.count, _MOST_LOOKS)
    numbers = {round(index * (move.count - 1) / max(1, count - 1)) for index in range(count)}
    if move.camera == STILL:
        numbers = {0}
    plan = plan_sheet(sheet, [sheet.at(move, number) for number in sorted(numbers)],
                      pixels[0] / pixels[1])
    return sheet, plan, min(pixels[0] / plan.size[0], pixels[1] / plan.size[1])


def save_sheet_video(paths, folder, name, sheet, move, pixels, kind=MP4,
                     progress=lambda done, total: None):
    """A video of several volumes that run together; returns its name."""
    pixels = even(pixels)
    sheet, plan, times = fitted_sheet(sheet, move, pixels)
    looks, reading = move.looks(sheet.views[0]), move.count

    def read(done, count):
        progress(round(reading * done / count), reading + move.count)
    with _ManyPictures(paths, sheet, looks, times, read) as pictures:
        def picture(number):
            return draw_sheet(sheet.at(move, number), plan, pixels, times, pictures)[0]
        return _record(folder, name, pixels, move, kind, picture,
                       lambda number: progress(reading + number, reading + move.count))


def pixels_of(image, transparent):
    """The rows of an image as the recorder wants them."""
    kind, channels = ((QImage.Format_RGBA8888, 4) if transparent else (QImage.Format_RGB888, 3))
    image = image.convertToFormat(kind)
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(
        image.height(), image.bytesPerLine())
    return rows[:, :image.width() * channels].reshape(
        image.height(), image.width(), channels).copy()


def save_video(path, folder, name, view, move, pixels, kind=MP4,
               progress=lambda done, total: None):
    """Draw every picture of a move and save them as a video; returns its name."""
    pixels = even(pixels)
    view, times, entries = fitted(view, move, pixels)
    window = view.scene.span[1] - view.scene.span[0]
    reading = min(window, _MOST_LAYERS)                     # about as many as will be read
    total = reading + move.count

    def read(done, count):
        progress(round(reading * done / count), total)
    with SharpPictures(path, view, move.looks(view), times, read) as pictures:
        def picture(number):
            return draw(move.at(view, number), pixels, times, pictures, entries)[0]
        return _record(folder, name, pixels, move, kind, picture,
                       lambda number: progress(reading + number, total))


def _record(folder, name, pixels, move, kind, picture, progress):
    """Write the pictures that *picture* gives for each number."""
    transparent = is_transparent(kind)
    ending = {MP4: ".mp4", PRORES: ".mov"}.get(kind, "")
    recorder = VideoRecorder(os.path.join(folder, name + ending), pixels, move.fps, kind)
    try:
        for number in range(move.count):
            progress(number)
            recorder.add(pixels_of(picture(number), transparent))
        return recorder.finish()
    except BaseException:
        recorder.cancel()
        raise
