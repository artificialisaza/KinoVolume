"""A line of text that is cut with … where the room ends."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QLabel, QStyle, QStyleOption


class ShortLabel(QLabel):
    """Takes *least* pixels at the minimum, so a long text never pushes other things away.

    The whole text is in the tooltip, unless something else was put there.  *cut* says where the
    … goes; the end of a path says more than its beginning.
    """

    def __init__(self, text="", least=40, parent=None, cut=Qt.ElideRight):
        super().__init__(text, parent)
        self._least, self._cut = least, cut

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        return QSize(min(self._least, size.width()), size.height())

    def is_cut(self):
        return self.contentsRect().width() < self.sizeHint().width() - self._around()

    def _around(self):
        return self.sizeHint().width() - self.fontMetrics().horizontalAdvance(self.text())

    def paintEvent(self, event):
        if not self.is_cut():
            super().paintEvent(event)
            return
        painter, option = QPainter(self), QStyleOption()
        option.initFrom(self)
        self.style().drawPrimitive(QStyle.PE_Widget, option, painter, self)
        room = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), self._cut, room.width())
        self.style().drawItemText(painter, room, int(self.alignment()), self.palette(),
                                  self.isEnabled(), text, self.foregroundRole())
