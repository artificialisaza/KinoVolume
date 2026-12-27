"""Base for panels that float over a preview."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget


class FloatingPanel(QWidget):
    """Dark panel drawn over a 2D or 3D preview.

    The 3D view is drawn by the graphics card outside Qt, so Qt can't put it
    behind a see-through corner; whatever was on screen before would show
    there.  Over 3D the panel is therefore a full rectangle and paints every
    pixel.  Over an ordinary widget the corners are rounded and Qt draws the
    widget behind them.
    """

    FILL = QColor(30, 30, 30)
    BORDER = QColor(70, 70, 70)
    RADIUS = 8.0

    def __init__(self, parent=None, over_3d=False):
        super().__init__(parent)
        self._over_3d = over_3d
        self.setAutoFillBackground(False)
        # A promise to Qt: paintEvent covers every pixel
        self.setAttribute(Qt.WA_OpaquePaintEvent, over_3d)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.BORDER)
        border = self.rect().adjusted(0, 0, -1, -1)
        if self._over_3d:
            painter.fillRect(self.rect(), self.FILL)
            painter.drawRect(border)
        else:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(self.FILL)
            painter.drawRoundedRect(border, self.RADIUS, self.RADIUS)
