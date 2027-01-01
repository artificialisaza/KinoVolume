"""Small things that all parts of the Lab are made of, so that they look and sit alike."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLayout, QToolButton

from ui import icons
from ui.widgets.info_button import InfoButton
from ui.widgets.view_bar import ViewBar


class ControlRow(ViewBar):
    """A row of controls above or below a view: choices at the left, how it looks at the right.

    Like the bar above a volume it does without words when it must; what was put in last goes
    without them first.
    """

    def __init__(self, below=False, parent=None):
        super().__init__(parent)
        self.setObjectName("controlsBelow" if below else "controls")
        self._row.setSpacing(4)

    def put(self, *widgets):
        """Controls of our own.  Those with an icon and a word can lose the word."""
        for widget in widgets:
            self.add_widget(widget)
            if isinstance(widget, QToolButton) and not widget.icon().isNull() and (
                    widget.toolButtonStyle() == Qt.ToolButtonTextBesideIcon):
                self._groups.append([widget])

    def _fit(self):
        """Words go before a list is cut; what stretches takes only what is left."""
        for wordless in range(len(self._groups) + 1):
            self._show_words(wordless)
            items = [self._row.itemAt(index) for index in range(self._row.count())]
            items = [(item, self._row.stretch(index)) for index, item in enumerate(items)
                     if item.spacerItem() or not item.isEmpty()]
            wide = sum((item.minimumSize() if stretch else item.sizeHint()).width()
                       for item, stretch in items)
            margins = self._row.contentsMargins()
            if (wide + self._row.spacing() * (len(items) - 1) + margins.left()
                    + margins.right()) <= self.width():
                return


def tool_button(text, icon="", tip="", work=None, checks=False, menu=None, words=True):
    """A flat button; *words* False: the icon alone, with *text* as its name and in its tip."""
    button = QToolButton()
    button.setObjectName("viewTool")
    button.setText(text)
    button.setToolTip(tip or text)
    button.setAccessibleName(text)
    button.setCheckable(checks)
    if icon:
        icons.put(button, icon, 17)
        button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if words else Qt.ToolButtonIconOnly)
    if menu is not None:
        button.setMenu(menu)
        button.setPopupMode(QToolButton.InstantPopup)
    if work is not None:
        button.clicked.connect(lambda _=False: work())
    return button


def label(text):
    """The name of the control beside it."""
    words = QLabel(text)
    words.setObjectName("controlName")
    return words


def head(title, about="", *buttons):
    """The heading of a panel, with its “i”, and small *buttons* at the right."""
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(4)
    words = QLabel(title)
    words.setObjectName("panelHead")
    row.addWidget(words)
    if about:
        row.addWidget(InfoButton(about))
    row.addStretch(1)
    for button in buttons:
        row.addWidget(button)
    return row


class FlowRow(QLayout):
    """Buttons beside each other, which go on in the next line when the panel is narrow."""

    def __init__(self, *widgets, gap=4):
        super().__init__()
        self._items, self._gap = [], gap
        self.setContentsMargins(0, 0, 0, 0)
        for widget in widgets:
            self.addWidget(widget)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._lay_out(0, 0, width)

    def setGeometry(self, area):
        super().setGeometry(area)
        self._lay_out(area.x(), area.y(), area.width(), place=True)

    def _lay_out(self, left, top, width, place=False):
        x, y, high = left, top, 0
        for item in self._items:
            if item.isEmpty():          # hidden
                continue
            size = item.sizeHint()
            if x > left and x + size.width() > left + width:
                x, y, high = left, y + high + self._gap, 0
            if place:
                item.widget().setGeometry(x, y, min(size.width(), width), size.height())
            x += size.width() + self._gap
            high = max(high, size.height())
        return y + high - top

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        wide = max((item.minimumSize().width() for item in self._items), default=0)
        return QSize(wide, max((item.sizeHint().height() for item in self._items), default=0))
