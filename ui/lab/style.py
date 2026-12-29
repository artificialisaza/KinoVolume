"""Colours and small drawing helpers that the views of the Lab share.

The interface is grey with one accent; other colours belong to the researcher's words
and themes.
"""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QPen

BACKGROUND = QColor("#1e1e1e")
PANEL = QColor("#2b2b2b")
LINE = QColor("#3c3c3c")
TEXT = QColor("#e0e0e0")
DIM = QColor("#999999")
ACCENT = QColor("#c05050")          # the theme's red, light enough for a thin line
SHOT = QColor("#555555")
MARKED = QColor(255, 255, 255, 38)
VEIL = QColor(20, 20, 20, 190)      # over what isn't highlighted
OUTLINE = QColor(0, 0, 0, 170)
NAME = QColor(20, 20, 20, 200)      # behind words over a picture
NO_COLOR = "#808080"
TICKS = """
QTreeView::indicator { width: 12px; height: 12px; border: 1px solid #808080;
                       border-radius: 2px; background: #333333 }
QTreeView::indicator:checked { background: #c05050; border-color: #e0e0e0 }
"""                                 # boxes that can be seen on the dark lists
DOTS = """
QRadioButton::indicator { width: 11px; height: 11px; border: 1px solid #808080;
                          border-radius: 6px; background: #333333 }
QRadioButton::indicator:checked { background: #c05050; border-color: #e0e0e0 }
"""
_STEPS = (0.04, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600)


def digits(size=12):
    """A font in which all digits are equally wide."""
    font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    font.setPixelSize(size)
    return font


def small(size=11, bold=False):
    font = QFont()
    font.setPixelSize(size)
    font.setBold(bold)
    return font


def color_of(text, alpha=255):
    color = QColor(text or NO_COLOR)
    color.setAlpha(alpha)
    return color


def text_on(color):
    """Black or white, whichever can be read on *color*."""
    color = QColor(color)
    light = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    return QColor("#101010") if light > 140 else QColor("#ffffff")


def ruler(first, last, room):
    """``(seconds, text)`` for round times that are at least *room* seconds apart."""
    step = next((tick for tick in _STEPS if tick >= room), _STEPS[-1])
    for index in range(math.ceil(first / step), math.floor(last / step) + 1):
        minutes, rest = divmod(abs(round(index * step * 100)), 6000)
        text = f"{'−' if index < 0 else ''}{minutes // 60}:{minutes % 60:02d}:{rest // 100:02d}"
        yield index * step, text if step >= 1 else f"{text}.{rest % 100:02d}"


def draw_twice(painter, draw, color, width=1.4, style=Qt.SolidLine):
    """Thin lines with a dark edge, so that they are seen on any picture."""
    painter.setPen(QPen(OUTLINE, width + 2))
    draw()
    painter.setPen(QPen(QColor(color), width, style))
    draw()


def draw_note(painter, place, lines, bounds):
    """A few words in a dark box beside *place*, inside *bounds*."""
    font = digits(12)
    metrics = QFontMetricsF(font)
    width = max(metrics.horizontalAdvance(line) for line in lines) + 12
    height = metrics.height() * len(lines) + 8
    x = place.x() + 14 if place.x() + 14 + width < bounds.right() else place.x() - 14 - width
    y = place.y() + 14 if place.y() + 14 + height < bounds.bottom() else place.y() - 14 - height
    box = QRectF(max(bounds.left(), x), max(bounds.top(), y), width, height)
    painter.setPen(QPen(LINE, 1))
    painter.setBrush(QColor(20, 20, 20, 225))
    painter.drawRect(box)
    painter.setFont(font)
    painter.setPen(TEXT)
    for index, line in enumerate(lines):
        painter.drawText(QPointF(box.x() + 6, box.y() + 4 + metrics.ascent()
                                 + index * metrics.height()), line)
    painter.setBrush(Qt.NoBrush)
