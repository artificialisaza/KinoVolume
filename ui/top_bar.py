"""The line at the top of the window: the four places at the left, what comes out at the right."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QSizePolicy, QToolButton, QWidget

from ui import icons
from ui.results_list import ResultsButton
from ui.widgets.focus_ring import one_stop
from utils.language import tr

#: Name, number, text, icon and key of each place.  The names are those of ``current_view``.
PLACES = (
    ("frame", tr("Set Up"), "setup", tr("The film, and what is made of it")),
    ("2d", tr("2D View"), "flat", tr("The result as a flat picture")),
    ("3d", tr("3D View"), "volume", tr("The result as a volume that you can turn")),
    ("lab", tr("Lab"), "lab", tr("Measure films, describe them and compare them")),
)


class TopBar(QWidget):
    """Buttons only; the window does what they say."""

    def __init__(self, shelf, parent=None):
        super().__init__(parent)
        self.setObjectName("topBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(8, 6, 8, 6)
        self.row.setSpacing(5)

        self.sidebar = self._tool("menu", tr("Show or hide the settings at the left"))
        self.sidebar.setCheckable(True)
        self.sidebar.setChecked(True)
        self.row.addWidget(self.sidebar)
        self.row.addSpacing(4)

        self.group = QButtonGroup(self)
        self.places = {}
        line = QHBoxLayout()
        line.setSpacing(0)
        for number, (name, text, picture, tip) in enumerate(PLACES):
            button = self.places[name] = QToolButton()
            button.setObjectName("place")
            button.setProperty("end", {0: "left", len(PLACES) - 1: "right"}.get(number, ""))
            button.setText(text)
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            icons.put(button, picture, 16)
            button.setCheckable(True)
            self.say(name, tip)
            self.group.addButton(button, number)
            line.addWidget(button)
        self.places["frame"].setChecked(True)
        one_stop(self.group)
        self.row.addLayout(line)
        self.row.addStretch(1)

        self.results = ResultsButton(shelf)
        self.save = self._tool("save", "", tr("Save Result"))
        self.export = self._tool("export", "", tr("Export"))
        self.export.setPopupMode(QToolButton.InstantPopup)
        self.settings = self._tool(
            "settings", tr("Settings: language, folders, 3D View, video, storage"))
        self.settings.setAccessibleName(tr("Settings"))
        for button in (self.results, self.save, self.export, self.settings):
            self.row.addWidget(button)
        icons.put(self.results, "results", 16)
        self.results.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.results.setObjectName("topTool")

    @staticmethod
    def _tool(picture, tip, text=""):
        button = QToolButton()
        button.setObjectName("topTool")
        icons.put(button, picture, 16)
        button.setIconSize(QSize(16, 16))
        button.setToolTip(tip)
        button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        if text:
            button.setText(text)
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        else:
            button.setAccessibleName(tip)
        return button

    def say(self, name, tip, more=""):
        """The tip of a place, with its key."""
        number = [place[0] for place in PLACES].index(name) + 1
        key = QKeySequence(f"Ctrl+{number}").toString(QKeySequence.NativeText)
        self.places[name].setToolTip(f"{tip} ({key}){more}")

    def add_queue(self, button):
        """What is being made in the background, while there is something."""
        button.setObjectName("topTool")
        icons.put(button, "queue", 16)
        button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.row.insertWidget(self.row.indexOf(self.results), button)

    def show_place(self, name):
        """In the Lab the settings and the results of the volumes have nothing to say."""
        in_lab = name == "lab"
        self.sidebar.setVisible(not in_lab)
        self.results.setVisible(not in_lab)
        self.save.setText(tr("Save Project") if in_lab else tr("Save Result"))
