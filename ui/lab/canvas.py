"""The picture and the two slices, with the crosshair and everything drawn on them.

Time runs to the right in both slices, on the same scale as in the timeline.
"""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from lab import coding
from lab.coding import theme_spans
from ui.lab import style
from ui.lab.film_view import FilmView
from utils.language import tr

_MOST_CUTS = 150                # more lines than this would hide the picture
_MAX_ZOOM = 24                  # screen pixels per pixel of the film


def image_of(pixels):
    """RGB rows as a QImage with its own memory."""
    pixels = np.ascontiguousarray(pixels)
    height, width = pixels.shape[:2]
    return QImage(pixels.data, width, height, 3 * width, QImage.Format_RGB888).copy()


class _Canvas(FilmView):
    """Draws a part of an image into an area, and the marks over it."""

    title = ""
    empty = ""

    def __init__(self, session, tools, parent=None):
        super().__init__(session, tools, parent)
        self.setMinimumSize(120, 80)
        self.setAccessibleName(self.title)
        self.message = ""           # instead of a picture

    def paintEvent(self, _event):
        with QPainter(self) as painter:         # ended even if drawing fails
            self._paint(painter)

    def _paint(self, painter):
        painter.fillRect(self.rect(), style.BACKGROUND)
        if self.session.source is None or self.message:
            painter.setPen(style.DIM)
            painter.drawText(self.rect().adjusted(12, 12, -12, -12),
                             Qt.AlignCenter | Qt.TextWordWrap, self.message or self.empty)
            self._draw_name(painter)
            return
        painter.save()
        painter.setClipRect(self.shown_area())
        self.draw_picture(painter)
        self.draw_marks(painter)
        painter.setRenderHint(QPainter.Antialiasing)
        self.draw_crosshair(painter)
        self.draw_items(painter)
        painter.restore()
        self.draw_live(painter)
        self._draw_name(painter)

    def _draw_name(self, painter):
        painter.setFont(style.small(11, True))
        width = painter.fontMetrics().horizontalAdvance(self.title) + 12
        painter.fillRect(QRectF(0, 0, width, 18), style.PANEL)
        painter.setPen(style.TEXT if self.hasFocus() else style.DIM)
        painter.drawText(QRectF(6, 0, width, 18), Qt.AlignVCenter, self.title)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def draw_picture(self, painter):
        raise NotImplementedError

    def draw_marks(self, painter):
        """Cuts, themes and what is faded; under the measurements."""

    def crosshair(self):
        """The middle of the crosshair's pixel."""
        cursor = self.session.cursor
        across, down = {"frame": (cursor.x, cursor.y), "side": (cursor.frame, cursor.y),
                        "top": (cursor.frame, cursor.x)}[self.view]
        return self.to_screen(across + 0.5, down + 0.5)

    def draw_crosshair(self, painter):
        middle, area = self.crosshair(), self.shown_area()
        gap = 9

        def lines():
            for first, second in (
                    (QPointF(area.left(), middle.y()), QPointF(middle.x() - gap, middle.y())),
                    (QPointF(middle.x() + gap, middle.y()), QPointF(area.right(), middle.y())),
                    (QPointF(middle.x(), area.top()), QPointF(middle.x(), middle.y() - gap)),
                    (QPointF(middle.x(), middle.y() + gap), QPointF(middle.x(), area.bottom()))):
                painter.drawLine(first, second)
        painter.setOpacity(0.55)
        style.draw_twice(painter, lines, style.TEXT, 1)
        painter.setOpacity(1)


class PictureView(_Canvas):
    """One frame, as large as fits; ⌘ or Ctrl and scrolling looks closer."""

    view = "frame"
    title = tr("FRAME  x, y")
    empty = tr("Add a film to begin.\nNew here? “Help”, at the top right, shows how")

    def __init__(self, session, tools, player, parent=None):
        super().__init__(session, tools, parent)
        self._player = player
        self._image, self._of = None, None
        self.zoom, self._middle = 1.0, None
        player.picture_changed.connect(self._take)
        session.film_changed.connect(self.whole)

    def _take(self):
        self._image = None
        self.update()

    def whole(self):
        """The whole picture again."""
        self.zoom, self._middle = 1.0, None
        self.update()

    def _area(self):
        """Where the whole picture would be on the screen."""
        source = self.session.source
        if source is None:
            return QRectF(self.rect())
        wide = source.width * float(source.pixel_aspect)
        scale = min((self.width() - 8) / wide, (self.height() - 8) / source.height) * self.zoom
        width, height = wide * scale, source.height * scale
        if self._middle is None or self.zoom == 1:
            return QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)
        return QRectF(self.width() / 2 - self._middle[0] * width,
                      self.height() / 2 - self._middle[1] * height, width, height)

    def shown_area(self):
        return self._area().intersected(QRectF(self.rect()))

    def to_film(self, place):
        area, source = self._area(), self.session.source
        return ((place.x() - area.x()) * source.width / area.width(),
                (place.y() - area.y()) * source.height / area.height())

    def to_screen(self, across, down):
        area, source = self._area(), self.session.source
        return QPointF(area.x() + across * area.width() / source.width,
                       area.y() + (down or 0) * area.height() / source.height)

    def draw_picture(self, painter):
        if self._image is None:
            picture = self._player.picture()
            self._image = None if picture is None else image_of(picture)
        if self._image is not None:
            painter.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom < 4)
            painter.drawImage(self._area(), self._image)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, False)

    def draw_live(self, painter):
        super().draw_live(painter)
        said = coding.said_at(self.session.project, self.session.source_id,
                              self.session.cursor.frame, self.tools.hidden)
        if not said:
            return
        painter.setFont(style.small(13))
        area = self.shown_area()
        room = area.adjusted(14, 24, -14, -8)
        text = "\n".join(said)
        flags = Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap
        box = painter.boundingRect(room, flags, text)
        painter.fillRect(box.adjusted(-7, -3, 7, 3).intersected(area), QColor(0, 0, 0, 170))
        painter.setPen(style.TEXT)
        painter.drawText(room, flags, text)

    def zoom_at(self, factor, place):
        """Look closer, with the pixel at *place* staying there."""
        source = self.session.source
        if source is None:
            return
        across, down = self.to_film(place)
        most = max(1.0, _MAX_ZOOM * source.height / max(1, self.height()))
        self.zoom = min(max(self.zoom * factor, 1.0), most)
        self._middle = self._middle or (0.5, 0.5)
        area = self._area()
        self._look_at((self.width() / 2 - place.x()) / area.width() + across / source.width,
                      (self.height() / 2 - place.y()) / area.height() + down / source.height)

    def _look_at(self, x, y):
        """Put a place of the picture (0 to 1) in the middle, without showing emptiness."""
        area = self._area()
        half = min(0.5, self.width() / 2 / area.width()), min(0.5, self.height() / 2 / area.height())
        self._middle = (min(max(x, half[0]), 1 - half[0]), min(max(y, half[1]), 1 - half[1]))
        self.update()

    def wheelEvent(self, event):
        delta = event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta() / 2
        if event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            self.zoom_at(1.01 ** delta.y(), event.position())
        elif self.zoom > 1:
            area = self._area()
            self._look_at(self._middle[0] - delta.x() / area.width(),
                          self._middle[1] - delta.y() / area.height())
        else:
            event.ignore()
            return
        event.accept()


class SliceView(_Canvas):
    """What one column (side) or row (top) of the picture shows over time."""

    empty = ""

    def __init__(self, view, session, tools, service, parent=None):
        self.view = view
        self.title = tr("SIDE SLICE  time, y") if view == "side" else tr("TOP SLICE  time, x")
        super().__init__(session, tools, parent)
        self._service = service
        self._small, self._sharp = None, None
        service.changed.connect(self._look_again)
        session.window_changed.connect(self.update)
        session.shots_changed.connect(self.update)

    def _look_again(self):
        self._sharp = None
        self._small = None
        self.update()

    def pixels_per_frame(self):
        start, end = self.session.window
        return self.width() / (end - start)

    def step(self):
        volume = self._service.volume
        return volume.window.step if volume is not None else 1

    def _extent(self):
        source = self.session.source
        return source.height if self.view == "side" else source.width

    def to_film(self, place):
        return (self.session.window[0] + place.x() / self.pixels_per_frame(),
                place.y() * self._extent() / max(1, self.height()))

    def to_screen(self, across, down):
        return QPointF((across - self.session.window[0]) * self.pixels_per_frame(),
                       (down or 0) * self.height() / self._extent())

    def _across(self):
        """Where this slice lies in the picture."""
        cursor = self.session.cursor
        return cursor.x if self.view == "side" else cursor.y

    def draw_picture(self, painter):
        """The small slice at once, and over it what is there of the sharp one."""
        volume, slices = self._service.volume, self._service.slices
        if volume is None:
            return
        place, window = self._across(), volume.window
        if self._small is None or self._small[0] != place:
            pixels = volume.side(place) if self.view == "side" else volume.top(place)
            self._small = place, None if pixels is None else image_of(pixels)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        if self._small[1] is not None:
            painter.drawImage(self._place_of(window), self._small[1])
        if slices is not None and place == (slices.x if self.view == "side" else slices.y):
            if self._sharp is None and slices.done.any():
                pixels = slices.side() if self.view == "side" else slices.top()
                if slices.done.all():
                    self._sharp = image_of(pixels)
                else:
                    alpha = np.where(slices.done, 255, 0).astype(np.uint8)
                    alpha = np.broadcast_to(alpha, pixels.shape[:2])
                    rgba = np.ascontiguousarray(np.dstack((pixels, alpha)))
                    self._sharp = QImage(rgba.data, rgba.shape[1], rgba.shape[0],
                                         QImage.Format_RGBA8888).copy()
            if self._sharp is not None:
                painter.drawImage(self._place_of(window), self._sharp)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, False)

    def _place_of(self, window):
        """Where the columns of a window belong now: it may be an older one."""
        left = self.to_screen(window.start, 0).x()
        right = self.to_screen(window.frame(window.layers), 0).x()
        return QRectF(left, 0, right - left, self.height())

    def draw_marks(self, painter):
        session = self.session
        start, end = session.window
        if session.highlight:
            veil(painter, self, session, self.rect())
        cuts = [frame for frame in session.cut_frames() if start < frame < end]
        if len(cuts) <= _MOST_CUTS:
            painter.setPen(QPen(style.OUTLINE, 1))
            for frame in cuts:
                x = self.to_screen(frame, 0).x()
                painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        if session.marks:
            left, right = (self.to_screen(frame, 0).x() for frame in session.marks)
            painter.fillRect(QRectF(left, 0, right - left, 3), style.TEXT)
        line = 4
        levels = []                 # themes that overlap are drawn above each other
        for group, first, last in theme_spans(session.project, session.source_id,
                                              session.highlight or None):
            if group.id in self.tools.hidden:
                continue
            level = next((index for index, until in enumerate(levels) if until <= first), None)
            if level is None:
                level = len(levels)
                levels.append(0)
            levels[level] = last
            left, right = self.to_screen(first, 0).x(), self.to_screen(last, 0).x()
            painter.fillRect(QRectF(left, self.height() - line * (level + 1), max(1, right - left),
                                    line - 1), style.color_of(group.color))


def veil(painter, view, session, area):
    """Darken the time that isn't in a highlighted theme."""
    spans = [(first, last) for _, first, last in theme_spans(
        session.project, session.source_id, session.highlight)]
    here = session.window[0]
    for first, last in [*spans, (session.window[1], session.window[1])]:
        if first > here:
            left, right = view.to_screen(here, 0).x(), view.to_screen(first, 0).x()
            painter.fillRect(QRectF(left, area.top(), right - left, area.height()), style.VEIL)
        here = max(here, last)
