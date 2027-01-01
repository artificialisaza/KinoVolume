"""A row of controls that goes on below when there isn't room for all of it."""

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLayout, QSizePolicy, QSlider, QSpacerItem, QStyle, QWidget,
)


class WrapRow(QLayout):
    """Like a ``QHBoxLayout``, but it never makes a window wider than its widest control."""

    def __init__(self, gap=8):
        super().__init__()
        self._items, self._stretch, self._gap = [], [], gap
        self.setContentsMargins(0, 0, 0, 0)

    # -- what goes in --------------------------------------------------------------------

    def addWidget(self, widget, stretch=0):
        super().addWidget(widget)               # which calls addItem
        self._stretch[-1] = stretch

    def addStretch(self, stretch=1):
        """What comes after this goes to the right, as far as there is room."""
        self.addItem(QSpacerItem(0, 0, QSizePolicy.Expanding, QSizePolicy.Minimum))
        self._stretch[-1] = stretch

    def addItem(self, item):
        self._items.append(item)
        self._stretch.append(0)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            self._stretch.pop(index)
            return self._items.pop(index)
        return None

    # -- its size --------------------------------------------------------------------------

    def expandingDirections(self):
        return Qt.Horizontal

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QRect(0, 0, width, 0), really=False)

    def sizeHint(self):
        items = [item for item in self._items if _is_there(item)]
        return QSize(sum(item.sizeHint().width() + self._gap for item in items),
                     max((item.sizeHint().height() for item in items), default=0))

    def minimumSize(self):
        items = [item for item in self._items if _is_there(item)]
        return QSize(max((_width(item) for item in items), default=0),
                     max((item.sizeHint().height() for item in items), default=0))

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, really=True)

    def _lines(self, width):
        """The controls of each line, with how much they want of what is left."""
        line, used = [], 0
        for item, stretch in zip(self._items, self._stretch):
            if item.spacerItem() is None and not _is_there(item):
                continue
            wide = _width(item)
            if line and used + wide > width:
                yield line, width - used + self._gap
                line, used = [], 0
            line.append((item, stretch))
            used += wide + self._gap if item.spacerItem() is None else 0
        if line:
            yield line, width - used + self._gap

    def _place(self, rect, really):
        y = rect.y()
        for line, left in self._lines(rect.width()):
            high = max(_height(item) for item, _ in line)
            shares = sum(stretch for _, stretch in line)
            x = rect.x()
            for item, stretch in line:
                extra = max(0, left) * stretch // shares if stretch else 0
                wide = min(_width(item) + extra, item.maximumSize().width())
                if really:
                    tall = high if item.hasHeightForWidth() else _height(item)
                    place = QRect(x, y + (high - tall) // 2, wide, tall)
                    item.setGeometry(QStyle.visualRect(
                        self.parentWidget().layoutDirection(), rect, place))
                x += wide + (self._gap if item.spacerItem() is None else 0)
            y += high + self._gap
        return max(0, y - self._gap - rect.y())


def _is_there(item):
    return item.spacerItem() is None and not item.isEmpty()


def _width(item):
    """What an item needs; one that can become smaller says so with its minimum."""
    if item.spacerItem() is not None:
        return 0
    widget = item.widget()
    if widget is not None and widget.sizePolicy().horizontalPolicy() in (
            QSizePolicy.Expanding, QSizePolicy.Ignored):
        return max(widget.minimumSizeHint().width(), widget.minimumWidth())
    return item.sizeHint().width()


def _height(item):
    return 0 if item.spacerItem() is not None else item.sizeHint().height()


def named(text, widget):
    """A control and its label in one box, so that they stay together and can be hidden."""
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    row.addWidget(QLabel(text))
    row.addWidget(widget, 1)
    if isinstance(widget, QSlider):
        box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        widget.setMinimumWidth(90)
        box.setMaximumWidth(260)            # alone on a line it needn't be as long as that
    return box
