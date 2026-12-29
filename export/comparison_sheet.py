"""Results of several films on one sheet, with what is needed to read them.

Works from plain data, so that it can run beside the window.  All lengths are parts of the
width of the sheet: a small preview and a large file look alike.
"""

import math
import os
from dataclasses import dataclass, replace

import cv2
import numpy as np
from PIL import Image
from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPageLayout, QPageSize, QPainter,
    QPdfWriter, QPen,
)

from config import APP_NAME, APP_VERSION
from export import backdrop
from export.export_result import Cancelled
from export.small_pictures import read_clear
from models.sheet_pictures import DOWN
from utils.language import tr

ROWS, GRID = "rows", "grid"
TRUE_TIME, SAME_LENGTH = "true", "same"
ALIKE, AS_LEFT = "alike", "as left"     # how the volumes of a sheet are looked at
MOST_PIXELS = 250_000_000
PDF_MM = 420.0              # width of a PDF, that of an A3 page lying on its side

_MARGIN = 0.028
_TITLE, _NAME, _SMALL = 0.021, 0.0125, 0.0104
_GAP = 0.013                # between two results
_LIGHT = {"paper": "#ffffff", "text": "#1a1a1a", "soft": "#6a6a6a", "line": "#b9b9b9"}
_DARK = {"paper": "#141414", "text": "#f0f0f0", "soft": "#9a9a9a", "line": "#4a4a4a"}


@dataclass(frozen=True)
class Entry:
    """One result on the sheet.

    *time* says which way time runs in the picture, *length* how long it lasts: in seconds, or
    in frames if one of the films doesn't say how fast it runs.
    """

    title: str
    details: str = ""
    path: str = ""
    time: str | None = None
    length: float = 0.0
    backwards: bool = False     # the last moment comes first
    picture: object = None      # an array as from read_clear, instead of a file
    box: tuple | None = None    # left, top, right, bottom of the part to show, 0 to 1
    paper: str | None = None    # behind a picture that is partly clear, as export.backdrop
    volume: str = ""            # a view of a volume in space: ALIKE or AS_LEFT

    def read(self):
        """The picture as it is, with time from left to right if it has any."""
        picture = read_clear(self.path) if self.picture is None else self.picture
        if self.box is not None:
            left, top, right, bottom = cut(self.box, picture.shape[1], picture.shape[0])
            picture = picture[top:bottom, left:right]
        if self.paper is not None and picture.shape[2] == 4:
            picture = _on_paper(picture, self.paper)
        # As in the flat view: the left edge of the frame comes to lie at the bottom
        return np.rot90(picture) if self.time == DOWN else picture


def cut(box, width, height):
    """The pixels ``(left, top, right, bottom)`` of a part of a picture, at least one."""
    left, right = round(box[0] * width), round(box[2] * width)
    top, bottom = round(box[1] * height), round(box[3] * height)
    left, top = min(left, width - 1), min(top, height - 1)
    return left, top, max(left + 1, right), max(top + 1, bottom)


def _on_paper(picture, name):
    """An RGB copy; the colours of *picture* are multiplied by its opacity already."""
    top, bottom = (QColor(color) for color in backdrop.colors(name))
    clear = 255 - picture[:, :, 3]
    if top != bottom:
        rows = np.linspace(top.getRgb()[:3], bottom.getRgb()[:3], len(picture))[:, None]
        behind = np.rint(rows * (clear[:, :, None] / 255))
        return np.minimum(picture[:, :, :3] + behind, 255).astype(np.uint8)
    color = top
    return np.dstack([cv2.add(picture[:, :, channel], cv2.multiply(clear, value, scale=1 / 255))
                      for channel, value in enumerate(
                          (color.red(), color.green(), color.blue()))])


@dataclass(frozen=True)
class Sheet:
    entries: tuple
    title: str = ""
    note: str = ""
    layout: str = ROWS
    scale: str = TRUE_TIME      # of time, for rows
    in_seconds: bool = True
    row_height: float = 0.09    # for rows
    columns: int = 0            # for a grid; 0 finds a number
    dark: bool = False
    bar: tuple | None = None    # colours (RGB rows) and the words at both ends of their scale

    @property
    def has_scale(self):
        """Whether time can be read along the rows."""
        return self.layout == ROWS and all(
            entry.time is not None and entry.length > 0 for entry in self.entries)

    def footer(self):
        """What a reader has to know about the way the pictures were changed."""
        lines = []
        if self.has_scale:
            lines.append(tr("Time runs from left to right")
                         + (tr(", except where it says “backwards”.")
                            if any(entry.backwards for entry in self.entries) else ".")
                         + (tr(" One scale of time for all.") if self.scale == TRUE_TIME else
                            tr(" Every picture is drawn equally long, whatever it lasts.")))
            lines.append(tr("All rows are equally high, whatever the size of the frame."))
        elif self.layout == ROWS:
            lines.append(tr("All rows are equally high."))
        else:
            lines.append(tr("Every picture keeps its proportions."))
        if any(entry.volume == ALIKE for entry in self.entries):
            lines.append(tr("Volumes are drawn equally large, whatever they last."))
        if any(entry.volume == AS_LEFT for entry in self.entries):
            lines.append(tr("Every volume has a view of its own: their sizes can't be compared."))
        if any(entry.time == DOWN for entry in self.entries):
            lines.append(tr("Pictures of lying cuts are turned: the left edge of the frame is at "
                            "the bottom."))
        lines.append(f"{APP_NAME} {APP_VERSION}")
        return " ".join(lines[:-1]) + "  ·  " + lines[-1]


# --- placing ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Place:
    entry: Entry
    picture: QRectF
    words: QRectF


def grid_columns(sheet):
    if sheet.columns > 0:
        return min(sheet.columns, max(1, len(sheet.entries)))
    return max(1, math.ceil(math.sqrt(len(sheet.entries))))


def arrange(sheet, width, shapes):
    """``(places, ruler, height)`` in pixels; *shapes* are the (width, height) of the pictures.

    *ruler* is where the scale of time goes, or None.
    """
    margin, gap = _MARGIN * width, _GAP * width
    inner = round(width - 2 * margin)
    top = margin
    if sheet.title:
        top += _TITLE * width * 1.4
    if sheet.note:
        top += _NAME * width * 1.4
    if sheet.title or sheet.note:
        top += gap * 0.6
    name = 1.45 * _NAME * width
    places, ruler = [], None
    if sheet.layout == ROWS:
        high = max(2, round(sheet.row_height * width))
        longest = max((entry.length for entry in sheet.entries), default=0)
        for entry, (w, h) in zip(sheet.entries, shapes, strict=True):
            if not sheet.has_scale:
                wide = min(inner, high * w / h)
            elif sheet.scale == TRUE_TIME:
                wide = inner * entry.length / longest
            else:
                wide = inner
            words = QRectF(margin, top, inner, name)
            places.append(Place(entry, QRectF(
                round(margin), round(top + name), max(1, round(wide)), high), words))
            top += name + high + gap
        if sheet.has_scale:
            ruler = QRectF(round(margin), top - 0.3 * gap, inner, 2.4 * _SMALL * width)
            top = ruler.bottom() + gap * 0.4
    else:
        count = grid_columns(sheet)
        cell = (inner - (count - 1) * gap) / count
        lines = name + 1.35 * _SMALL * width * any(entry.details for entry in sheet.entries)
        for first in range(0, len(shapes), count):
            row = list(zip(sheet.entries, shapes, strict=True))[first:first + count]
            # A row is as high as its highest picture, but never much higher than wide
            high = min(max(cell * h / w for _, (w, h) in row), 1.5 * cell)
            for index, (entry, (w, h)) in enumerate(row):
                left, factor = margin + index * (cell + gap), min(cell / w, high / h)
                places.append(Place(
                    entry, QRectF(round(left), round(top + high - h * factor),
                                  max(1, round(w * factor)), max(1, round(h * factor))),
                    QRectF(left, top + high + 0.2 * name, cell, lines)))
            top += high + lines + gap * 1.4
    return places, ruler, math.ceil(top + 1.8 * _SMALL * width + margin)


def ticks(length, in_seconds=True, most=9):
    """Round steps along *length* as ``(place from 0 to 1, text)``."""
    if length <= 0:
        return []
    steps = ((1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400) if in_seconds
             else [base * 10 ** power for power in range(8) for base in (1, 2, 5)])
    if in_seconds and length < 4:
        steps = (0.1, 0.2, 0.5, 1)
    step = next((step for step in steps if length / step <= most), steps[-1])
    return [(index * step / length, _said(index * step, in_seconds))
            for index in range(int(length / step + 1e-6) + 1)]


def _said(value, in_seconds):
    if not in_seconds:
        return f"{value:.0f}"
    if value != int(value):
        return f"{value:.1f} s"
    minutes, seconds = divmod(int(value), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


# --- drawing ----------------------------------------------------------------------------------

def fitted(picture, width, height):
    """*picture* in another size.  Moments that aren't there are repeated, never mixed."""
    if picture.shape[1] != width:
        smaller = width < picture.shape[1]
        picture = cv2.resize(picture, (width, picture.shape[0]),
                             interpolation=cv2.INTER_AREA if smaller else cv2.INTER_NEAREST)
    if picture.shape[0] != height:
        smaller = height < picture.shape[0]
        picture = cv2.resize(picture, (width, height),
                             interpolation=cv2.INTER_AREA if smaller else cv2.INTER_LINEAR)
    return picture


def _image(picture):
    picture = np.ascontiguousarray(picture)
    height, width, channels = picture.shape
    form = QImage.Format_RGB888 if channels == 3 else QImage.Format_RGBA8888_Premultiplied
    return QImage(picture.data, width, height, channels * width, form).copy()


def _font(size, bold=False):
    font = QFont("Helvetica Neue")
    font.setPixelSize(max(1, round(size)))
    font.setBold(bold)
    return font


def paint(painter, sheet, width, shapes, read, progress=lambda done, total: None, ratio=1.0):
    """Draw the sheet *width* wide.  *read(entry)* gives its picture, turned already.

    *ratio*: pixels of the pictures for one of the painter, for paper.
    """
    colors = _DARK if sheet.dark else _LIGHT
    places, ruler, height = arrange(sheet, width, shapes)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                           | QPainter.LosslessImageRendering)
    painter.fillRect(QRectF(0, 0, width, height), QColor(colors["paper"]))
    margin, top = _MARGIN * width, _MARGIN * width
    inner = width - 2 * margin
    for text, size, color, bold in ((sheet.title, _TITLE, "text", True),
                                    (sheet.note, _NAME, "soft", False)):
        if text:
            _line(painter, QRectF(margin, top, inner, 1.4 * size * width), text,
                  _font(size * width, bold), colors[color])
            top += 1.4 * size * width

    for index, place in enumerate(places):
        progress(index, len(places))
        box = place.picture
        picture = fitted(read(place.entry), max(1, round(box.width() * ratio)),
                         max(1, round(box.height() * ratio)))
        painter.drawImage(box, _image(picture))
        _words(painter, sheet, place, width, colors)
    if ruler is not None:
        _ruler(painter, sheet, ruler, width, colors)
    foot = QRectF(margin, height - margin - 1.5 * _SMALL * width, inner, 1.5 * _SMALL * width)
    if sheet.bar is not None:
        foot.setRight(_bar(painter, sheet.bar, foot, width, colors) - _GAP * width)
    _line(painter, foot, sheet.footer(), _font(_SMALL * width), colors["soft"])
    progress(len(places), len(places))


def _bar(painter, bar, foot, width, colors):
    """A scale of colours at the right end of the last line.  Returns where it begins."""
    rows, first, last = bar
    font = _font(_SMALL * width)
    metrics, space = QFontMetricsF(font), 0.5 * _SMALL * width
    end = foot.right() - metrics.horizontalAdvance(last) - 1
    _line(painter, QRectF(end, foot.top(), foot.right() - end, foot.height()), last, font,
          colors["soft"])
    high = 0.75 * _SMALL * width
    box = QRectF(end - space - 0.14 * width, foot.center().y() - high / 2, 0.14 * width, high)
    shades = QLinearGradient(box.topLeft(), box.topRight())
    for place, color in enumerate(rows):
        shades.setColorAt(place / (len(rows) - 1), QColor(*map(int, color)))
    painter.fillRect(box, shades)
    start = box.left() - space - metrics.horizontalAdvance(first) - 1
    _line(painter, QRectF(start, foot.top(), box.left() - start, foot.height()), first, font,
          colors["soft"])
    return start


def _line(painter, box, text, font, color, align=Qt.AlignLeft):
    painter.setFont(font)
    painter.setPen(QColor(color))
    text = QFontMetricsF(font).elidedText(text, Qt.ElideMiddle, box.width())
    painter.drawText(box, align | Qt.AlignVCenter | Qt.TextSingleLine, text)


def _words(painter, sheet, place, width, colors):
    entry, box = place.entry, place.words
    name, small = _font(_NAME * width, True), _font(_SMALL * width)
    if sheet.layout == ROWS:
        details = QFontMetricsF(small).horizontalAdvance(entry.details) if entry.details else 0
        details = min(details + 2, 0.6 * box.width())
        room = box.width() - details - _GAP * width
        _line(painter, QRectF(box.left(), box.top(), room, box.height()),
              entry.title, name, colors["text"])
        shown = min(QFontMetricsF(name).horizontalAdvance(entry.title), room)
        _line(painter, QRectF(box.left() + shown + _GAP * width, box.top(), details,
                              box.height()), entry.details, small, colors["soft"])
        return
    high = 1.45 * _NAME * width
    _line(painter, QRectF(box.left(), box.top(), box.width(), high), entry.title, name,
          colors["text"])
    if entry.details:
        _line(painter, QRectF(box.left(), box.top() + 0.9 * high, box.width(),
                              1.35 * _SMALL * width), entry.details, small, colors["soft"])


def _ruler(painter, sheet, box, width, colors):
    """The scale of time under the rows."""
    if sheet.scale == TRUE_TIME:
        marks = ticks(max(entry.length for entry in sheet.entries), sheet.in_seconds)
        if not sheet.in_seconds:
            marks = [(at, tr("{words} frames", words=text) if at else text) for at, text in marks]
    else:
        marks = [(part / 4, f"{25 * part} %") for part in range(5)]
    painter.setPen(QPen(QColor(colors["line"]), max(1.0, width / 1800)))
    painter.drawLine(box.topLeft(), box.topRight())
    font = _font(_SMALL * width)
    half = 0.05 * width
    for at, text in marks:
        x = box.left() + at * box.width()
        painter.setPen(QPen(QColor(colors["line"]), max(1.0, width / 1800)))
        painter.drawLine(QRectF(x, box.top(), 0, 0.5 * _SMALL * width).topLeft(),
                         QRectF(x, box.top(), 0, 0.5 * _SMALL * width).bottomLeft())
        # The first and the last text stay inside the sheet
        align, left = Qt.AlignHCenter, x - half
        if at < 0.02:
            align, left = Qt.AlignLeft, x
        elif at > 0.98:
            align, left = Qt.AlignRight, x - 2 * half
        _line(painter, QRectF(left, box.top() + 0.6 * _SMALL * width, 2 * half,
                              1.5 * _SMALL * width), text, font, colors["soft"], align)


def draw(sheet, width, shapes, read, progress=lambda done, total: None):
    """The sheet as a picture."""
    height = arrange(sheet, width, shapes)[2]
    if width * height > MOST_PIXELS:
        raise ValueError(
            tr("The sheet would have {width} × {height} pixels, which is too large. Choose a "
               "smaller width, or fewer results.", width=width, height=height))
    image = QImage(width, height, QImage.Format_RGB888)
    painter = QPainter(image)
    try:
        paint(painter, sheet, width, shapes, read, progress)
    finally:
        painter.end()
    return image


# --- saving -----------------------------------------------------------------------------------

def save(sheet, path, width, progress=lambda done, total: None):
    """Write the sheet as PNG, TIFF or PDF and return the path.

    An unfinished file never stays behind.
    """
    shapes = shapes_of(sheet)
    partial = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.partial")
    try:
        if path.lower().endswith(".pdf"):
            _save_pdf(sheet, partial, width, shapes, progress)
        else:
            image = draw(sheet, width, shapes, Entry.read, progress)
            pixels = np.frombuffer(image.constBits(), np.uint8).reshape(
                image.height(), image.bytesPerLine())[:, :3 * image.width()]
            picture = Image.fromarray(pixels.reshape(image.height(), image.width(), 3))
            tiff = path.lower().endswith((".tif", ".tiff"))
            picture.save(partial, "TIFF" if tiff else "PNG",
                         **({"compression": "tiff_lzw"} if tiff else {}))
        os.replace(partial, path)
    except (Cancelled, Exception):
        if os.path.exists(partial):
            os.remove(partial)
        raise
    return path


def shapes_of(sheet):
    """The (width, height) of every picture as it will be drawn, without reading them."""
    shapes = []
    for entry in sheet.entries:
        if entry.picture is not None:
            size = entry.picture.shape[1], entry.picture.shape[0]
        else:
            with Image.open(entry.path) as image:
                size = image.size
        if entry.box is not None:
            left, top, right, bottom = cut(entry.box, *size)
            size = right - left, bottom - top
        shapes.append(size[::-1] if entry.time == DOWN else size)
    return shapes


def _save_pdf(sheet, path, width, shapes, progress):
    """One page of exactly the size of the sheet; the words stay words."""
    dots = 1200  # pixels of the painter across the page
    height = arrange(sheet, dots, shapes)[2]
    writer = QPdfWriter(path)
    writer.setTitle(sheet.title or tr("Comparison"))
    writer.setCreator(f"{APP_NAME} {APP_VERSION}")
    writer.setPageLayout(QPageLayout(
        QPageSize(QSizeF(PDF_MM, PDF_MM * height / dots), QPageSize.Millimeter, tr("Sheet"),
                  QPageSize.ExactMatch), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    writer.setResolution(600)
    painter = QPainter()
    if not painter.begin(writer):
        raise OSError(tr("The PDF can't be written there."))
    try:
        factor = writer.width() / dots
        painter.scale(factor, factor)
        paint(painter, sheet, dots, shapes, Entry.read, progress, ratio=width / dots)
    finally:
        painter.end()


def with_common_length(entries, seconds, frames):
    """The entries with their lengths in seconds, or in frames if a film has no rate.

    Returns ``(entries, whether they are in seconds)``.
    """
    in_seconds = all(value is not None for value in seconds)
    return tuple(replace(entry, length=float(value)) for entry, value in zip(
        entries, seconds if in_seconds else frames, strict=True)), in_seconds
