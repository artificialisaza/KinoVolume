"""What KinoVolume makes of the film: seven kinds, as pictures with their names."""

from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QLabel, QSizePolicy, QToolButton,
)

from ui import icons
from ui.widgets.focus_ring import one_stop
from ui.widgets.section import Section
from utils.language import tr


@dataclass(frozen=True)
class Kind:
    name: str           # also of its icon and its explanation
    mode: str           # as settings, recipes and results call it
    text: str
    says: str


#: In the order of the sidebar.  The cuboid is one mode with two kinds: a surface, or everything.
VOLUMES = (
    Kind("cuboid_void", "Cuboid", tr("Cuboid Void"),
         tr("The border of the picture through time: a hollow block of six sides.")),
    Kind("cuboid_fill", "Cuboid", tr("Cuboid Fill"),
         tr("All pictures one behind the other: a block that you can look into.")),
    Kind("cylinder", "Cylinder", tr("Cylinder"),
         tr("A circle of the picture through time: a tube.")),
)
PICTURES = (
    Kind("rings", "Rings", tr("Rings"),
         tr("Each frame becomes a ring, from the middle outwards.")),
    Kind("slice", "Slice", tr("Slice"),
         tr("One line of the picture, from every frame, side by side.")),
    Kind("slit_scan", "Slit-scan", tr("Slit-scan"),
         tr("A slanted cut: the line travels over the picture while time passes.")),
    Kind("slit_tear", "Slit-tear", tr("Slit-tear"),
         tr("Lines that you draw on the picture, through time.")),
)
KINDS = {kind.name: kind for kind in (*VOLUMES, *PICTURES)}


def kind_of(mode, fill="Void"):
    """The name of the kind for what the settings call *mode* and ``cuboid_fill_mode``."""
    if mode == "Cuboid":
        return "cuboid_fill" if fill == "Fill" else "cuboid_void"
    return next((kind.name for kind in KINDS.values() if kind.mode == mode), "cuboid_void")


class ModeSelector(Section):
    """The kinds to choose from, and what the chosen one is."""

    mode_changed = Signal(str)
    fill_chosen = Signal(bool)      # the cuboid is filled, or only its surface
    picked = Signal()               # somebody clicked a kind, also the one it is already

    def __init__(self, project_state, parent=None):
        super().__init__(tr("What to Make"), about="cuboid_void", parent=parent)
        self._state = project_state
        self._kind = KINDS[kind_of(project_state.current_mode, project_state.cuboid_fill_mode)]
        self.body.setSpacing(4)

        # The menu comes from ui/settings_desk.py
        self.preset_button = QToolButton()
        self.preset_button.setObjectName("viewTool")
        self.preset_button.setText(tr("Presets"))
        self.preset_button.setPopupMode(QToolButton.InstantPopup)
        self.preset_button.setToolTip(
            tr("Settings of this kind under a name: use some, or save those you have now"))
        self.add_to_head(self.preset_button)

        self.tiles = {}
        self._group = QButtonGroup(self)
        for title, kinds in ((tr("Volumes"), VOLUMES), (tr("Pictures"), PICTURES)):
            head = QLabel(title)
            head.setObjectName("groupLabel")
            self.body.addWidget(head)
            row = QHBoxLayout()
            row.setSpacing(5)
            for kind in kinds:
                row.addWidget(self._tile(kind), 1)
            self.body.addLayout(row)
        one_stop(self._group)
        self.description_label = QLabel()
        self.description_label.setWordWrap(True)
        self.description_label.setObjectName("infoLabel")
        self.description_label.setContentsMargins(0, 4, 0, 0)
        self.body.addWidget(self.description_label)
        self.refresh()

    def _tile(self, kind):
        tile = self.tiles[kind.name] = QToolButton()
        tile.setObjectName("kindTile")
        tile.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        icons.put(tile, kind.name, 24)
        tile.setText(kind.text)
        tile.setToolTip(kind.says)
        tile.setCheckable(True)
        tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        tile.setIconSize(QSize(24, 24))
        tile.clicked.connect(lambda _=False, name=kind.name: self._on_click(name))
        self._group.addButton(tile)
        return tile

    def _on_click(self, name):
        self.choose(name)
        self.picked.emit()

    def kind(self):
        """The name of the chosen kind."""
        return self._kind.name

    def current_mode(self):
        return self._kind.mode

    def choose(self, name):
        """A kind by its name, or a mode: the cuboid is then the one that the settings say."""
        kind = KINDS.get(name) or KINDS[kind_of(name, self._state.cuboid_fill_mode)]
        before, self._kind = self._kind, kind
        if kind.mode == "Cuboid":
            fill = kind.name == "cuboid_fill"
            if fill != (self._state.cuboid_fill_mode == "Fill"):
                self.fill_chosen.emit(fill)
        self._show()
        if kind.mode != before.mode:
            self.mode_changed.emit(kind.mode)

    def refresh(self):
        """Show the cuboid that the settings say."""
        self._kind = KINDS[kind_of(self._kind.mode, self._state.cuboid_fill_mode)]
        self._show()

    def _show(self):
        self.tiles[self._kind.name].setChecked(True)
        self.description_label.setText(self._kind.says)
        self.info.set_about(self._kind.name)
