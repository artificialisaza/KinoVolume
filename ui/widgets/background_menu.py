"""The colours behind a picture or a volume, as a menu with small samples."""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QColorDialog, QMenu

from export import backdrop
from utils.language import tr

_PLAIN = (
    (tr("Default"), None), (tr("Black"), "#000000"), (tr("White"), "#ffffff"),
    (tr("Transparent"), backdrop.CLEAR),
)
_GRADIENTS = ((tr("Dark gradient"), backdrop.DARK), (tr("Light gradient"), backdrop.LIGHT))
_SIZE = 16


class BackgroundMenu(QMenu):
    """Says ``chosen`` with a name as in :mod:`export.backdrop`, or with a QColor.

    *gradients*: two colours as well, which only a volume can have.
    """

    chosen = Signal(object)             # str | QColor | None
    two_colors_wanted = Signal()

    def __init__(self, gradients=False, parent=None):
        super().__init__(parent)
        for text, name in _PLAIN + (_GRADIENTS if gradients else ()):
            self.addAction(sample(name), text, lambda name=name: self.chosen.emit(name))
        self.addSeparator()
        self.addAction(tr("Custom colour…"), self._ask)
        if gradients:
            # Queued: the question shows its colours in the view, so the menu goes first
            self.addAction(tr("Two colours…")).triggered.connect(
                self.two_colors_wanted, Qt.QueuedConnection)

    def _ask(self):
        dialog = QColorDialog(self.parentWidget())
        dialog.setOption(QColorDialog.ShowAlphaChannel, True)
        if dialog.exec():
            self.chosen.emit(dialog.selectedColor())
        dialog.deleteLater()


def title(name):
    """What the menu calls the background *name*."""
    known = {value: text for text, value in _PLAIN + _GRADIENTS}
    if name in known:
        return known[name]
    return tr("Two colours") if backdrop.is_gradient(name) else name


def sample(name):
    """A small square of the background *name*; clear ones are a chequerboard."""
    pixmap = QPixmap(_SIZE * 2, _SIZE * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    square = QRectF(1, 1, _SIZE - 2, _SIZE - 2)
    painter = QPainter(pixmap)
    if name == backdrop.CLEAR:
        half = square.width() / 2
        painter.fillRect(square, QColor("#e0e0e0"))
        for x, y in ((0, 0), (half, half)):
            painter.fillRect(QRectF(square.x() + x, square.y() + y, half, half),
                             QColor("#999999"))
    else:
        top, bottom = backdrop.colors(name)
        fade = QLinearGradient(square.topLeft(), square.bottomLeft())
        fade.setColorAt(0, QColor(top))
        fade.setColorAt(1, QColor(bottom))
        painter.fillRect(square, fade)
    painter.setPen(QColor("#999999"))
    painter.drawRect(square)
    painter.end()
    return QIcon(pixmap)
