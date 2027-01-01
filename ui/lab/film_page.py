"""One film: the picture, the volume, both slices, the timeline and the tools."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QMenu, QScrollArea, QSplitter, QVBoxLayout, QWidget)

from lab.tools import TOOL_GROUPS, TOOLS
from ui import icons
from ui.lab.canvas import PictureView, SliceView
from ui.lab.film_view import Tools
from ui.lab.parts import ControlRow, tool_button
from ui.lab.player import LabPlayer
from ui.lab.slices import SliceService
from ui.lab.stretch_bar import StretchBar
from ui.lab.timeline import Timeline
from ui.lab.volume_drawing import EVERYTHING
from ui.lab.volume_view import VolumeView
from ui.widgets.info_button import InfoButton
from ui.widgets.short_label import ShortLabel
from utils.language import tr

LAYOUTS = ((tr("All views"), "all"), (tr("Picture"), "frame"), (tr("3D volume"), "volume"),
           (tr("Side slice"), "side"), (tr("Top slice"), "top"))


class FilmPage(QWidget):
    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.tools = Tools(self)
        self.slices = SliceService(self)
        self.player = LabPlayer(session, self.slices, self)
        self.picture = PictureView(session, self.tools, self.player)
        self.volume = VolumeView(session, self.tools, self.slices)
        self.side = SliceView("side", session, self.tools, self.slices)
        self.top = SliceView("top", session, self.tools, self.slices)
        self.timeline = Timeline(session, self.tools)
        self.views = {"frame": self.picture, "volume": self.volume, "side": self.side,
                      "top": self.top}
        for name, view in self.views.items():
            view.setMinimumHeight(90)
            if view is not self.volume:                     # it knows itself what its buttons need
                view.setMinimumWidth(120)
        self._alone = False             # there is only room for one view

        self._upper, self._lower = QSplitter(Qt.Horizontal), QSplitter(Qt.Horizontal)
        self._upper.addWidget(self.picture)
        self._upper.addWidget(self.volume)
        self._lower.addWidget(self.side)
        self._lower.addWidget(self.top)
        self._upper.setSizes([500, 400])
        self._views = QSplitter(Qt.Vertical)
        self._views.addWidget(self._upper)
        self._views.addWidget(self._lower)
        self._views.setStretchFactor(0, 3)
        self._views.setStretchFactor(1, 2)
        times = QScrollArea()
        times.setWidget(self.timeline)
        times.setWidgetResizable(True)
        times.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        times.setFocusPolicy(Qt.NoFocus)
        times.setMinimumHeight(70)
        self._all = QSplitter(Qt.Vertical)
        self._all.addWidget(self._views)
        self.stretch = StretchBar(session, self.timeline)
        below, column = QWidget(), QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.stretch)
        column.addWidget(times, 1)
        below.setLayout(column)
        self._all.addWidget(below)
        self._all.setStretchFactor(0, 1)
        self._all.setSizes([500, 150])
        self.splitters = {"upper": self._upper, "lower": self._lower, "views": self._views,
                          "film": self._all}
        for splitter in self.splitters.values():
            splitter.setChildrenCollapsible(False)

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._tool_row())
        column.addWidget(self._all, 1)
        column.addWidget(self.player.bar)
        self.tools.changed.connect(self._show_tool)
        self.tools.stepped.connect(self._show_tool)

    def _tool_row(self):
        row = ControlRow()
        self.tool_menu = QMenu(self)
        self.tool_menu.setToolTipsVisible(True)
        self._takes = {}                # name -> its line in the menu
        for title, names in TOOL_GROUPS:
            if title:
                self.tool_menu.addSeparator()
                self.tool_menu.addAction(title).setEnabled(False)
            for name in names:
                tool = TOOLS[name]
                action = self.tool_menu.addAction(
                    icons.icon(name), f"{tool.title}: {tool.use}\t{tool.key}",
                    lambda name=name: self.tools.take(name))
                action.setToolTip(tool.help)
                self._takes[name] = action
        self.tool_button = tool_button(tr("Select"), "select", menu=self.tool_menu, checks=True)
        self.tool_button.setObjectName("toolInHand")
        self.tool_button.setMinimumWidth(max(
            self.tool_button.fontMetrics().horizontalAdvance(tool.title)
            for tool in TOOLS.values()) + 58)       # so that nothing beside it moves
        self.hint = ShortLabel(least=40)
        self.hint.setObjectName("quiet")
        self.snap = tool_button(
            tr("Snap"), "snap",
            tr("Times snap to cuts, sections, marks and the crosshair.\n"
               "Hold Alt to turn it off for a moment"), checks=True)
        self.snap.setChecked(True)
        self.snap.toggled.connect(self.tools.set_snapping)
        self.layout_box = QComboBox()
        self.layout_box.setAccessibleName(tr("Views to show"))
        self.layout_box.setToolTip(tr("F: the view with the keyboard fills the space, and back"))
        for title, name in LAYOUTS:
            self.layout_box.addItem(title, name)
        self.layout_box.currentIndexChanged.connect(lambda _: self._lay_out())
        row.add_widget(self.tool_button)    # never without its name
        row.put(InfoButton("tools"))
        row.add_widget(self.hint, 1)
        row.put(self.snap, self.layout_box, InfoButton("one_film"))
        self._show_tool()
        return row

    def _show_tool(self):
        """Which tool is in hand, and what it waits for."""
        tool = self.tools.current
        measures = tool.name != "select"
        self.tool_button.setText(tool.title)
        self.tool_button.setChecked(measures)
        icons.put(self.tool_button, tool.name)
        self.tool_button.setToolTip(
            tr("{tool} ({key}): {help}", tool=tool.title, key=tool.key, help=tool.help))
        for name, action in self._takes.items():
            font = action.font()
            font.setBold(name == tool.name)
            action.setFont(font)
        words = self.tools.waits_for()
        self.hint.setText(tr("{step}   (Escape: back to “Select”)", step=words)
                          if measures else words)
        self.hint.setToolTip(self.hint.text())

    # -- which views are shown ----------------------------------------------------------

    def _lay_out(self):
        name = self.layout_box.currentData()
        if self._alone and name == "all":
            name = "frame"
        for other, view in self.views.items():
            view.setVisible(name in ("all", other))
        self._upper.setVisible(name in ("all", "frame", "volume"))
        self._lower.setVisible(name in ("all", "side", "top"))

    def show_view(self, name):
        self.layout_box.setCurrentIndex(self.layout_box.findData(name))

    def set_alone(self, alone):
        """Whether there is only room for one view at a time."""
        if alone != self._alone:
            self._alone = alone
            self._lay_out()

    def focused(self):
        """The name of the view with the keyboard; the timeline if it is none of them."""
        now = QApplication.focusWidget()
        return next((name for name, view in self.views.items() if now is not None
                     and (view is now or view.isAncestorOf(now))), "timeline")

    def fill_with_focused(self):
        name = self.focused()
        if self.layout_box.currentData() != "all":
            self.show_view("all")
        elif name in self.views:
            self.show_view(name)
        if name in self.views:
            (self.volume.canvas if name == "volume" else self.views[name]).setFocus()

    def canvases(self):
        """Everything here that takes keys."""
        return self.picture, self.volume.canvas, self.side, self.top, self.timeline

    def cancel(self):
        """Forget what is being drawn.  Returns whether there was something."""
        return any([view.cancel() for view in (self.picture, self.side, self.top,
                                               self.timeline)])

    def state(self):
        return {"layout": self.layout_box.currentData(), "snap": self.snap.isChecked(),
                "hidden": sorted(self.tools.hidden), "shows": sorted(self.tools.shows),
                "only": self.tools.only, "volume": self.volume.state()}

    def restore(self, state):
        self.show_view(state.get("layout") if state.get("layout") in dict(
            (name, title) for title, name in LAYOUTS) else "all")
        self.snap.setChecked(bool(state.get("snap", True)))
        shows = state.get("shows")
        self.tools.show(EVERYTHING if shows is None else EVERYTHING & set(map(str, shows)),
                        map(str, state.get("hidden") or ()), state.get("only", False))
        self.volume.restore(state.get("volume") or {})

    def close_threads(self):
        return self.player.close()
