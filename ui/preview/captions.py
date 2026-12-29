"""Text, a time ruler and fades drawn into the pictures of a video.

Everything is measured in parts of the picture's shorter side, so a test picture
and the 4K video look alike.
"""

from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from ui.preview.frame_scrubber import timecode
from utils.language import tr

_MARGIN = 0.05
_TITLE, _SMALL = 0.05, 0.026  # height of the letters
_TEXT = QColor(255, 255, 255)
_EDGE = QColor(0, 0, 0, 170)  # keeps white text readable on a white picture
_MARK = QColor(224, 112, 80)


@dataclass(frozen=True)
class FilmPlace:
    """Which frame of the source film is seen, and between which it travels."""

    frame: int
    first: int
    last: int
    fps: float


@dataclass(frozen=True)
class Captions:
    title: str = ""
    credit: str = ""
    number: bool = False     # of the source frame
    timecode: bool = False   # of the source frame
    ruler: bool = False      # where it is in the film
    fade_in: float = 0.0     # seconds
    fade_out: float = 0.0

    def needs_film(self):
        """Whether something here only makes sense while a frame travels."""
        return self.number or self.timecode or self.ruler

    def lines(self, place):
        """``(top left, bottom left, bottom right)`` as text."""
        here = []
        if place is not None:
            if self.number:
                here.append(tr("Frame {frame}", frame=place.frame))
            if self.timecode:
                here.append(timecode(place.frame, place.fps))
        return self.title.strip(), "   ".join(here), self.credit.strip()

    def brightness(self, t, length):
        """From 0 to 1 at a moment of a video, which ends at *length*."""
        level = 1.0
        if self.fade_in > 0:
            level = min(level, t / self.fade_in)
        if self.fade_out > 0:
            level = min(level, (length - t) / self.fade_out)
        level = min(max(level, 0.0), 1.0)
        return level * level * (3 - 2 * level)


def draw(picture, captions, place, t=0.0, length=1.0):
    """*picture* (RGB or RGBA) with everything on it.  May change the array given."""
    title, here, credit = captions.lines(place)
    ruler = captions.ruler and place is not None
    if title or here or credit or ruler:
        picture = np.ascontiguousarray(picture)
        height, width, channels = picture.shape
        image = QImage(picture.data, width, height, channels * width,
                       QImage.Format_RGB888 if channels == 3 else QImage.Format_RGBA8888)
        painter = QPainter(image)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        _paint(painter, width, height, title, here, credit, place if ruler else None)
        painter.end()
    return fade(picture, captions.brightness(t, length))


def fade(picture, level):
    """Darker, or with less of a transparent picture's opacity."""
    if level < 1:
        picture = picture.copy()
        faded = picture[..., 3:] if picture.shape[2] == 4 else picture
        faded[...] = np.rint(faded * level)
    return picture


def _paint(painter, width, height, title, here, credit, ruler):
    side = min(width, height)
    margin = _MARGIN * side
    small = _SMALL * side
    if title:
        _write(painter, title, margin, margin, width - 2 * margin, _TITLE * side, bold=True)
    bottom = height - margin
    if ruler is not None:
        _paint_ruler(painter, ruler, margin, bottom, width - 2 * margin, small)
        bottom -= 2.6 * small
    # The two share the line, and the credit gives way
    left = 0.0
    if here:
        left = _write(painter, here, margin, bottom - 1.3 * small,
                      width - 2 * margin, small) + small
    if credit:
        _write(painter, credit, margin + left, bottom - 1.3 * small,
               width - 2 * margin - left, small, right=True)


def _write(painter, text, x, y, room, size, bold=False, right=False):
    """One line with its top at *y*.  Returns how wide it is."""
    font = QFont()
    font.setPixelSize(max(1, round(size)))
    font.setBold(bold)
    metrics = QFontMetricsF(font)
    if metrics.horizontalAdvance(text) > room:
        text = metrics.elidedText(text, Qt.ElideRight, max(0.0, room))
    wide = metrics.horizontalAdvance(text)
    path = QPainterPath()
    path.addText(x + room - wide if right else x, y + metrics.ascent(), font, text)
    painter.strokePath(path, _pen(_EDGE, 0.16 * size))
    painter.fillPath(path, _TEXT)
    return wide


def _pen(color, width):
    return QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def _paint_ruler(painter, place, x, bottom, wide, size):
    """The part of the film as a line, with its ends and the present frame."""
    share = (place.frame - place.first) / max(1, place.last - place.first)
    start, end = timecode(place.first, place.fps), timecode(place.last, place.fps)
    line = bottom - 1.6 * size
    thick = max(1.0, 0.12 * size)
    bar = QRectF(x, line - thick / 2, wide, thick)
    painter.fillRect(bar.adjusted(-1, -1, 1, 1), _EDGE)
    painter.fillRect(bar, _TEXT)
    painter.setPen(_pen(_EDGE, 0.1 * size))
    painter.setBrush(_MARK)
    at = x + share * wide
    painter.drawRoundedRect(
        QRectF(at - 0.2 * size, line - 0.6 * size, 0.4 * size, 1.2 * size),
        0.15 * size, 0.15 * size)
    text = 0.8 * size
    left = _write(painter, start, x, bottom - text, wide, text)
    _write(painter, end, x + left + text, bottom - text, wide - left - text, text, right=True)
