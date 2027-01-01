"""The icons of the interface: one set, drawn with lines.

Each is a few strokes on a field of 24 × 24, so that all have the same weight and are sharp on
every screen.  One meaning has one icon, wherever it appears.
"""

import math
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

NORMAL = "#c8c8c8"
CHOSEN = "#ffffff"
OFF = "#5c5c5c"

_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{shape}</svg>')


def _gear():
    """A ring with eight teeth."""
    points = []
    for tooth in range(8):
        middle = tooth * math.pi / 4
        for turn, far in ((-0.27, 7.0), (-0.17, 9.4), (0.17, 9.4), (0.27, 7.0)):
            points.append(f"{12 + far * math.sin(middle + turn):.2f} "
                          f"{12 - far * math.cos(middle + turn):.2f}")
    return f'<path d="M{"L".join(points)}z"/><circle cx="12" cy="12" r="2.9"/>'


_FRAME = '<rect x="3" y="4.5" width="18" height="15" rx="1.5"/>'
_CUBE = '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>'
_SOLID = 'fill="{color}" stroke="none"'

SHAPES = {
    # the four places of the window
    "setup": _FRAME + '<path d="M7.5 10.5V8.5h2.5M14 8.5h2.5v2M16.5 13.5v2H14M10 15.5H7.5v-2"/>',
    "flat": _FRAME + '<path d="M7.5 4.5v15M12 4.5v15M16.5 4.5v15"/>',
    "volume": _CUBE,
    "lab": '<path d="M4 4v16h16"/><path d="M7.5 15.5l3.5-5 3.5 2.5 5-7"/>',

    # what can be made
    "cuboid_void": '<path d="M3 8.5h12v12H3zM3 8.5l6-5h12l-6 5M21 3.5v12l-6 5"/>',
    "cuboid_fill": '<path d="M3 9.5h11v11H3z"/><path d="M6.5 9.5v-3h11v11h-3.5"/>'
                   '<path d="M10 6.5v-3h11v11h-3.5"/>',
    "cylinder": '<ellipse cx="12" cy="6" rx="7" ry="3"/>'
                '<path d="M5 6v12c0 1.66 3.13 3 7 3s7-1.34 7-3V6"/>',
    "rings": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5.5"/>'
             '<circle cx="12" cy="12" r="2"/>',
    "slice": _FRAME + '<path d="M12 4.5v15" stroke-width="3"/>',
    "slit_scan": _FRAME + '<path d="M5.5 18L18.5 6" stroke-width="2.6"/>',
    "slit_tear": _FRAME + '<path d="M6 14.5c1.5-7 4-7 6-2.5s4.5 4.5 6-2.5" stroke-width="2.2"/>',

    # looking at a volume
    "views": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/>'
             '<circle cx="12" cy="12" r="2.8"/>',
    "spin": '<path d="M12 2.5v5M12 18.5v3"/><path d="M8 7.7C4.9 8.4 3 9.6 3 11.2c0 2.3 4 4 '
            '9 4s9-1.7 9-4c0-1.6-1.9-2.8-5-3.5"/><path d="M14.5 12.5l-2.7 2.7 2.7 2.7"/>',
    "cut": '<path d="M12 3l8 4.5v9L12 21z"/><path d="M8.8 4.8L4 7.5v9l4.8 2.7" '
           'stroke-dasharray="2 2.8"/>',
    "scan": '<rect x="9" y="4" width="6" height="16" rx="1"/>'
            '<path d="M5.5 9l-3 3 3 3M18.5 9l3 3-3 3"/>',
    "moves": '<rect x="3" y="4.5" width="11" height="8" rx="1.5"/>'
             '<path d="M14 8l5.5-2.5v6L14 9.5"/>'
             '<path d="M4 18.5c3.5 2.5 5.5-2 8.5-.3s4.5 1.3 7.5-1.2"/>',
    "record": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.8" ' + _SOLID + '/>',
    "sound": '<path d="M4 10v4M8 6.5v11M12 9v6M16 4v16M20 9.5v5"/>',
    "looks": '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.6 0 2.2-1.1 1.7-2.3-.6-1.5.3-2.7 '
             '1.9-2.7h2c1.7 0 2.9-1.3 2.9-3C20.5 7.3 16.7 3.5 12 3.5z"/>'
             '<path d="M7.8 11.5h.01M10.5 7.7h.01M15 8.3h.01" stroke-width="2.6"/>',
    "background": '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/>'
                  '<path d="M20.5 3.5v15a2 2 0 0 1-2 2h-15z" ' + _SOLID + '/>',
    "wireframe": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/>'
                 '<path d="M4 7.5l8 4.5 8-4.5M12 3v18M4 16.5l8-4.5 8 4.5"/>',
    "straighten": '<rect x="6" y="5" width="12" height="11"/><path d="M2.5 20h19"/>',
    "flip_time": '<path d="M12 3.5v17" stroke-dasharray="2 2.8"/>'
                 '<path d="M8.5 7v10h-6zM15.5 7v10h6z"/>',
    "home": '<path d="M3.5 11.5L12 4l8.5 7.5"/><path d="M6 9.8V20h12V9.8"/>',
    "fit": '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>',
    "camera": '<path d="M4 8h3.5L9 5.5h6L16.5 8H20a1 1 0 0 1 1 1v9.5'
              'a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9'
              'a1 1 0 0 1 1-1z"/><circle cx="12" cy="13.5" r="3.5"/>',
    "time": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
    "zoom_in": '<circle cx="10.5" cy="10.5" r="6.5"/>'
               '<path d="M15.5 15.5L21 21M10.5 7.5v6M7.5 10.5h6"/>',
    "zoom_out": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M7.5 10.5h6"/>',
    "turn_left": '<path d="M4 4v5h5"/><path d="M4.6 9A8.3 8.3 0 1 1 4 14"/>',
    "turn_right": '<path d="M20 4v5h-5"/><path d="M19.4 9A8.3 8.3 0 1 0 20 14"/>',

    # the window and its files
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "settings": _gear(),
    "save": '<path d="M12 3.5v11M7.5 10.5l4.5 4.5 4.5-4.5"/><path d="M4 15.5v4.5h16v-4.5"/>',
    "export": '<path d="M12 15V3.5M7.5 8L12 3.5 16.5 8"/><path d="M4 13.5V20h16v-6.5"/>',
    "results": '<path d="M12 3.5l9 4.5-9 4.5L3 8z"/>'
               '<path d="M3 12.2l9 4.5 9-4.5M3 16.4l9 4.5 9-4.5"/>',
    "queue": '<path d="M10 6h10.5M10 12h10.5M10 18h10.5"/><path d="M3.5 3.5v5L7 6z" '
             + _SOLID + '/><path d="M4.5 12h.01M4.5 18h.01" stroke-width="2.6"/>',
    "folder": '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9a1.5 1.5 0 0 1'
              '-1.5 1.5h-15A1.5 1.5 0 0 1 3 18z"/>',
    "film": _FRAME + '<path d="M7 4.5v15M17 4.5v15M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4"/>',
    "films": '<path d="M3 8.5h14v11H3z"/><path d="M6.5 8.5V4.5H21v11h-4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "right": '<path d="M9 5.5l6.5 6.5L9 18.5"/>',
    "left": '<path d="M15 5.5L8.5 12l6.5 6.5"/>',
    "down": '<path d="M5.5 9l6.5 6.5L18.5 9"/>',
    "up": '<path d="M5.5 15L12 8.5l6.5 6.5"/>',
    "more": '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="2.8"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
    "undo": '<path d="M8 4.5L3.5 9 8 13.5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H9"/>',
    "redo": '<path d="M16 4.5L20.5 9 16 13.5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H15"/>',
    "trash": '<path d="M4 6.5h16M9 6.5v-3h6v3M6 6.5l1 14h10l1-14M10 10.5v6M14 10.5v6"/>',
    "pencil": '<path d="M4 20l1-4.5L16 4.5l3.5 3.5L8.5 19z"/><path d="M13.5 7l3.5 3.5"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11.5v5"/>'
            '<path d="M12 7.8h.01" stroke-width="2.4"/>',
    "print": '<path d="M7 8.5v-5h10v5M7 16.5H3.5v-8h17v8H17"/><path d="M7 13.5h10v7H7z"/>',
    "paper": '<path d="M8 3.5h6v5.5H8zM2.5 9h17v6h-17zM8 15h6v5.5H8zM8 9v6M14 9v6"/>',
    "video": '<rect x="3" y="6" width="12" height="12" rx="1.5"/><path d="M15 10.5l6-3v9l-6-3"/>',
    "picture": _FRAME + '<path d="M3.5 16.5l5-5 4 4 2.5-2.5 5.5 5"/>'
                        '<circle cx="15.5" cy="9" r="1.4"/>',
    "scene": '<path d="M12 9l6 3.3v5.4L12 21l-6-3.3v-5.4z"/>'
             '<path d="M6 12.3l6 3.2 6-3.2M12 15.5V21"/>'
             '<path d="M12 2.5v3M4 5l2 2M20 5l-2 2"/>',
    "compare": '<path d="M3 5h7.5v14H3zM13.5 5H21v14h-7.5z"/>',

    # the Lab
    "select": '<path d="M5.5 3.5l13 8-5.8 1.2L9.8 19z"/>',
    "time_span": '<path d="M4 5v14M20 5v14M7 12h10"/>'
                 '<path d="M9.5 9L6.8 12l2.7 3M14.5 9l2.7 3-2.7 3"/>',
    "point": '<circle cx="12" cy="12" r="5.5"/><path d="M12 2.5v5M12 16.5v5M2.5 12h5M16.5 12h5"/>',
    "line": '<path d="M6.5 17.5l11-11"/><circle cx="5" cy="19" r="2"/>'
            '<circle cx="19" cy="5" r="2"/>',
    "angle": '<path d="M18 4.5L4 19h16.5"/><path d="M13.5 19a9 9 0 0 0-3-6.7"/>',
    "region": '<rect x="4" y="5.5" width="16" height="13" stroke-dasharray="2.6 2.8"/>',
    "motion_slope": _FRAME + '<path d="M6.5 15.5l9.5-6.5"/><path d="M12 8.5h4.5v4"/>',
    "box": '<path d="M3.5 9.5h11v10h-11z"/><path d="M3.5 9.5l5.5-5h11l-5.5 5M20 4.5v10l-5.5 5" '
           'stroke-dasharray="2.2 2.6"/>',
    "sections": '<path d="M3 5h18v14H3zM9 5v14M15 5v14"/>',
    "charts": '<path d="M4 4v16h16"/><path d="M8.5 16v-4M13 16V7M17.5 16v-6.5"/>',
    "pictures": '<path d="M3.5 4.5h7v6.5h-7zM13.5 4.5h7v6.5h-7zM3.5 14h7v6h-7zM13.5 14h7v6h-7z"/>',
    "table": '<path d="M3.5 5h17v14h-17zM3.5 10h17M3.5 14.5h17M10 5v14"/>',
    "marks": '<path d="M6.5 3.5h11v17L12 16l-5.5 4.5z"/>',
    "tracks": '<path d="M3 6h9M15 6h6M3 12h4M10 12h11M3 18h12M18 18h3" stroke-width="3"/>',
    "details": '<path d="M4 6h16M4 12h10M4 18h13"/>',
    "project": '<path d="M5 3.5h9l5 5v12H5z"/><path d="M14 3.5v5h5"/>',
    "analyse": '<path d="M2.5 12H7l2.5-6.5 4.5 13 2.5-6.5h5"/>',
    "snap": '<path d="M5.5 4v8a6.5 6.5 0 0 0 13 0V4h-4v8a2.5 2.5 0 0 1-5 0V4zM5.5 8h4M14.5 8h4"/>',
    "panel_left": _FRAME + '<path d="M9 4.5v15"/>',
    "panel_right": _FRAME + '<path d="M15 4.5v15"/>',
    "panel_bottom": _FRAME + '<path d="M3 14h18"/>',
    "views_four": _FRAME + '<path d="M12 4.5v15M3 12h18"/>',
}


def picture(name, size=18, color=NORMAL, width=1.7, scale=2):
    """One icon as a pixmap of *size* points, for a screen with *scale* pixels in a point."""
    shape = SHAPES[name].replace("{color}", color)
    data = _SVG.format(color=color, width=width, shape=shape)
    pixmap = QPixmap(round(size * scale), round(size * scale))
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(data.encode())).render(painter, QRectF(pixmap.rect()))
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


@lru_cache(maxsize=None)
def icon(name, color=NORMAL, size=18):
    """One icon for a button: brighter while it is on, darker while it can't be used."""
    made = QIcon()
    for scale in (1, 2, 3):
        for mode, state, shade in (
                (QIcon.Normal, QIcon.Off, color), (QIcon.Normal, QIcon.On, CHOSEN),
                (QIcon.Active, QIcon.Off, CHOSEN), (QIcon.Active, QIcon.On, CHOSEN),
                (QIcon.Disabled, QIcon.Off, OFF), (QIcon.Disabled, QIcon.On, OFF)):
            made.addPixmap(picture(name, size, shade, scale=scale), mode, state)
    return made


def put(button, name, size=18, color=NORMAL):
    """Show an icon on a button, at its own size."""
    button.setIcon(icon(name, color, size))
    button.setIconSize(QSize(size, size))
