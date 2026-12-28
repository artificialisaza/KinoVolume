"""Colours and small drawing helpers that the views of the Lab share.

The interface is grey with one accent; other colours belong to the researcher's words
and themes.
"""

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
