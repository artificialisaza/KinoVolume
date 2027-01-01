"""Playback buttons in the order of a film editor."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QToolButton, QWidget

from utils.language import tr

SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0)

# Icons are drawn: the matching text symbols turn into coloured emoji on macOS.
# Coordinates are in a 16 x 16 box.
_LEFT = [(11, 3), (11, 13), (4, 8)]
_RIGHT = [(5, 3), (5, 13), (12, 8)]
_SHAPES = {
    "reverse": ([_LEFT], []),
    "play": ([_RIGHT], []),
    "pause": ([[(4, 3), (7, 3), (7, 13), (4, 13)], [(9, 3), (12, 3), (12, 13), (9, 13)]], []),
    "previous": ([[(13, 4), (13, 12), (7, 8)], [(3, 4), (5, 4), (5, 12), (3, 12)]], []),
    "next": ([[(3, 4), (3, 12), (9, 8)], [(11, 4), (13, 4), (13, 12), (11, 12)]], []),
    "mark_in": ([], [[(10, 2), (6, 2), (6, 14), (10, 14)]]),
    "mark_out": ([], [[(6, 2), (10, 2), (10, 14), (6, 14)]]),
    "go_in": ([[(14, 4), (14, 12), (8, 8)]], [[(6, 2), (3, 2), (3, 14), (6, 14)]]),
    "go_out": ([[(2, 4), (2, 12), (8, 8)]], [[(10, 2), (13, 2), (13, 14), (10, 14)]]),
    "previous_cut": ([[(8, 4), (8, 12), (2, 8)]], [[(12, 2), (12, 14)]]),
    "next_cut": ([[(8, 4), (8, 12), (14, 8)]], [[(4, 2), (4, 14)]]),
    "undo": ([[(7, 1), (7, 9), (2, 5)]],
             [[(7, 5), (11, 5), (13, 7), (13, 11), (11, 13), (5, 13)]]),
    "redo": ([[(9, 1), (9, 9), (14, 5)]],
             [[(9, 5), (5, 5), (3, 7), (3, 11), (5, 13), (11, 13)]]),
    "sound": ([[(1, 6), (4, 6), (8, 2.5), (8, 13.5), (4, 10), (1, 10)]],
              [[(10, 5.5), (11.2, 8), (10, 10.5)], [(12.5, 3.5), (14.5, 8), (12.5, 12.5)]]),
}


def transport_icon(name):
    icon = QIcon()
    for mode, color in ((QIcon.Normal, "#e0e0e0"), (QIcon.Disabled, "#666666")):
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(2, 2)
        pen = QPen(QColor(color), 1.6)
        if name == "loop":
            painter.setPen(pen)
            painter.drawArc(QRectF(3, 3, 10, 10), 60 * 16, 300 * 16)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(9, 0), QPointF(9, 7), QPointF(14, 3.5)]))
        else:
            solids, lines = _SHAPES[name]
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            for points in solids:
                painter.drawPolygon(QPolygonF([QPointF(*point) for point in points]))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(pen)
            for points in lines:
                painter.drawPolyline(QPolygonF([QPointF(*point) for point in points]))
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


class _Readout(QLabel):
    """Keeps the room of the longest text so far: nothing is cut, and the buttons beside it
    don't move with every digit.  Where that room isn't there, it says the short text."""

    def __init__(self):
        super().__init__("")
        self._texts = "", ""
        self._rooms = [0, 0]

    def setText(self, text, short=""):
        self._texts = text, short or text
        for number, said in enumerate(self._texts):
            super().setText(said)
            self._rooms[number] = max(self._rooms[number], super().sizeHint().width())
        self.setMinimumWidth(self._rooms[1])
        self._choose()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._choose()

    def _choose(self):
        super().setText(self._texts[self.width() < self._rooms[0]])


class TransportBar(QWidget):
    """Only buttons and a readout; ``ui.preview.playback`` gives them meaning."""

    pressed = Signal(str)        # name of the button
    speed_changed = Signal(float)
    loop_changed = Signal(bool)

    # name, what it does, shortcut
    _BUTTONS = [
        ("previous_cut", tr("Go to the previous cut"), ""),
        ("go_in", tr("Go to In"), "Shift+I"),
        ("previous", tr("Previous frame"), "Left"),
        ("reverse", tr("Play backwards"), "J"),
        ("play", tr("Play or pause"), "Space"),
        ("next", tr("Next frame"), "Right"),
        ("go_out", tr("Go to Out"), "Shift+O"),
        ("next_cut", tr("Go to the next cut"), ""),
        ("loop", tr("Repeat from In to Out"), ""),
        ("mark_in", tr("Mark In here"), "I"),
        ("mark_out", tr("Mark Out here"), "O"),
        ("sound", tr("Hear the film while it plays forwards"), ""),
    ]

    def __init__(self, parent=None, buttons=None, speeds=True):
        """*buttons* replaces the usual list; without *speeds* there is no speed box."""
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)

        self.readout = _Readout()
        self.readout.setAccessibleName(tr("Current frame"))
        row.addWidget(self.readout, 1)
        row.addSpacing(8)

        # The theme's padding would leave a few pixels for the icon; the list is as high
        # as the buttons beside it
        self.setStyleSheet("QToolButton { padding: 0px; } QComboBox { min-height: 16px; }")
        self.buttons = {}
        for name, text, key in buttons or self._BUTTONS:
            button = QToolButton()
            button.setIcon(transport_icon(name))
            button.setIconSize(QSize(16, 16))
            button.setFixedSize(30, 26)
            # Space would otherwise press the button that was clicked last.
            button.setFocusPolicy(Qt.TabFocus)
            button.setAccessibleName(text)
            button.setToolTip(f"{text} ({key})" if key else text)
            if name in ("loop", "sound"):
                button.setCheckable(True)
                if name == "loop":
                    button.toggled.connect(self.loop_changed)
            else:
                button.clicked.connect(lambda _=False, name=name: self.pressed.emit(name))
            if name in ("loop", "mark_in", "sound"):
                row.addSpacing(8)
            row.addWidget(button)
            self.buttons[name] = button

        if not speeds:
            return
        row.addSpacing(8)
        self.speed_box = QComboBox()
        for speed in SPEEDS:
            self.speed_box.addItem(f"{speed:g}×", speed)
        self.speed_box.setCurrentIndex(SPEEDS.index(1.0))
        self.speed_box.setFocusPolicy(Qt.TabFocus)
        self.speed_box.setToolTip(tr("Playback speed (press J or L again for faster)"))
        self.speed_box.setAccessibleName(tr("Playback speed"))
        self.speed_box.currentIndexChanged.connect(
            lambda index: self.speed_changed.emit(SPEEDS[index]))
        row.addWidget(self.speed_box)
        row.addStretch(1)

    def speed(self):
        return self.speed_box.currentData()

    def set_speed(self, speed):
        self.speed_box.setCurrentIndex(SPEEDS.index(speed))

    def loop(self):
        return self.buttons["loop"].isChecked()

    def set_playing(self, direction):
        """Show a pause sign on the button that is active; 0 = not playing."""
        self.buttons["play"].setIcon(transport_icon("pause" if direction else "play"))
        self.buttons["reverse"].setDown(direction < 0)
