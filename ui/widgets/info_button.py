"""The small “i” beside a thing: a few sentences, and the way to its part of the guide."""

from dataclasses import dataclass

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QToolButton, QVBoxLayout

from ui import icons
from utils.language import tr

_WIDE = 320


@dataclass(frozen=True)
class Explanation:
    title: str
    text: str                   # a few sentences; an empty line begins a new paragraph
    guide: str = "app"          # or "lab"
    part: str = ""              # the heading in the English guide


class InfoButton(QToolButton):
    """Opens the explanation with the name *about*, from ``ui/explanations.py``."""

    def __init__(self, about, parent=None):
        super().__init__(parent)
        self.setObjectName("infoButton")
        icons.put(self, "info", 15, "#8a8a8a")
        self.setFixedSize(20, 20)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setToolTip(tr("What is this?"))
        self.set_about(about)
        self.clicked.connect(self.explain)

    def set_about(self, about):
        """For a place that shows different things."""
        from ui.explanations import EXPLANATIONS

        self.about = EXPLANATIONS[about]
        self.setAccessibleName(tr("About: {title}", title=self.about.title))

    def explain(self):
        bubble = Bubble(self.about, self)
        bubble.show_at(self)
        return bubble


class Bubble(QFrame):
    """A few sentences in front of everything, until the next click."""

    def __init__(self, about, parent):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setObjectName("bubble")
        self._about = about
        column = QVBoxLayout(self)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(8)
        title = QLabel(about.title)
        title.setObjectName("bubbleTitle")
        title.setWordWrap(True)
        column.addWidget(title)
        for part in about.text.split("\n\n"):
            label = QLabel(part)
            label.setObjectName("bubbleText")
            label.setWordWrap(True)
            label.setFixedWidth(_WIDE)
            column.addWidget(label)
        self.more = None
        if about.part:
            self.more = QPushButton(tr("More in the guide"))
            self.more.setObjectName("linkButton")
            self.more.setCursor(Qt.PointingHandCursor)
            self.more.clicked.connect(self._open_guide)
            column.addWidget(self.more, 0, Qt.AlignLeft)

    def show_at(self, widget):
        """Below *widget*, or above it, and always whole on the screen."""
        self.adjustSize()
        place = widget.mapToGlobal(QPoint(0, widget.height() + 4))
        screen = (QGuiApplication.screenAt(place) or QGuiApplication.primaryScreen())
        room = screen.availableGeometry()
        if place.y() + self.height() > room.bottom():
            place.setY(widget.mapToGlobal(QPoint(0, 0)).y() - self.height() - 4)
        place.setX(max(room.left(), min(place.x(), room.right() - self.width())))
        self.move(place)
        self.show()

    def _open_guide(self):
        about, keeper = self._about, self.parentWidget()
        self.close()
        while keeper is not None and not hasattr(keeper, "show_guide_part"):
            keeper = keeper.parentWidget()
        if keeper is not None:
            keeper.show_guide_part(about.guide, about.part)
