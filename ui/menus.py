"""The menu bar: everything that the program can do, in one place, by its name."""

from PySide6.QtCore import QObject
from PySide6.QtGui import QKeySequence

from ui.command_menu import CommandMenu, StaysHere
from ui.commands import (
    ANALYSE, FROM_LAB, INTO_LAB, LAB_HELP, LOOK_3D, LOOK_FROM, PAGES, PICTURE_2D, PROJECT,
    SIDES_2D, TOOLS_3D, VIEWING, ZOOM,
)
from ui.sidebar.mode_selector import PICTURES, VOLUMES
from ui.top_bar import PLACES
from utils.language import tr


class Menus(QObject):
    """Built once for a main window, when all its desks exist."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self.named = {}                 # "view" -> its menu
        stays = StaysHere(self)
        for name, build, title in (
                ("file", self._file, tr("&File")), ("edit", self._edit, tr("&Edit")),
                ("view", self._view, tr("&View")), ("make", self._make, tr("&Make")),
                ("result", self._result, tr("&Result")), ("lab", self._lab, tr("&Lab")),
                ("help", self._help, tr("&Help"))):
            lines = CommandMenu(window.menuBar().addMenu(title))
            self.named[name] = lines.menu
            stays.watch(lines.menu)
            build(lines)
            lines.refresh()
            lines.free_keys()

    def _file(self, lines):
        self._window.session_desk.build_menu(lines.menu)

    def _edit(self, lines):
        window, menu = self._window, lines.menu
        menu.aboutToShow.connect(window.settings_desk.refresh)      # the Lab may have changed
        menu.addAction(window.settings_desk.undo_action)
        menu.addAction(window.settings_desk.redo_action)
        menu.addSeparator()
        menu.addMenu(window.settings_desk.menu)
        menu.addSeparator()
        menu.addAction(window.preferences_desk.action)

    def _view(self, lines):
        window = self._window
        for number, (name, text, _, tip) in enumerate(PLACES, 1):
            lines.add(text, window.top_bar.places[name].click,
                      lambda name=name: self._may_go(name),
                      lambda name=name: window.current_view() == name, tip,
                      QKeySequence(f"Ctrl+{number}"))
        lines.line()
        lines.add(tr("Settings at the Left"), window.top_bar.sidebar.click,
                  lambda: (window.current_view() != "lab", tr("The Lab has its own panels.")),
                  lambda: window.top_bar.sidebar.isChecked())
        lines.line()
        first, either = (tr("Open the 3D View first."),
                         tr("Open the 2D View or the 3D View first."))

        def result_view():
            return window.volume_view() or window.picture_view()
        sides = CommandMenu(lines.menu.addMenu(tr("Look From")))
        sides.commands(LOOK_FROM, window.volume_view, first)
        lines.commands(VIEWING[:1], result_view, either)        # “Fit”
        lines.commands(ZOOM, result_view, either)
        lines.line()
        lines.commands((*VIEWING[1:], *LOOK_3D), window.volume_view, first)
        lines.line()
        flat = tr("Open the 2D View first.")
        lines.commands(PICTURE_2D[1:], window.picture_view, flat)
        sides = CommandMenu(lines.menu.addMenu(tr("Sides of the Cuboid")))
        sides.commands(SIDES_2D[:4], window.picture_view, flat)
        sides.line()
        sides.commands(SIDES_2D[4:], window.picture_view, flat)

    def _may_go(self, name):
        button = self._window.top_bar.places[name]
        return button.isEnabled(), button.toolTip()

    def _make(self, lines):
        window, picker = self._window, self._window.mode_selector

        def free():
            return not window.is_generating(), tr("Wait until the result is finished, or cancel "
                                                  "it.")
        for kinds in (VOLUMES, PICTURES):
            for kind in kinds:
                lines.add(kind.text, picker.tiles[kind.name].click, free,
                          lambda name=kind.name: picker.kind() == name, kind.says)
            lines.line()
        panel = window.generate_panel
        for button, key in ((panel.generate_btn, QKeySequence("Ctrl+Return")),
                            (panel.queue_btn, None), (panel.many_btn, None)):
            lines.add(button.text(), button.click, lambda button=button: self._may_make(button),
                      tip=button.toolTip(), key=key)

    def _may_make(self, button):
        if self._window.is_generating():
            return False, tr("Wait until the result is finished, or cancel it.")
        return button.isEnabled(), button.toolTip()

    def _result(self, lines):
        window = self._window
        lines.add(tr("Save Result"), lambda: window._save_results([window.shelf.current]),
                  window.may_save, tip=tr("Keep this result"))
        lines.add(tr("Use Its Settings"), lambda: window._use_settings_of(window.shelf.current),
                  window.export_desk._has_result,
                  tip=tr("Put the settings of this result into the sidebar"))
        lines.line()
        lines.commands(TOOLS_3D, window.volume_view, tr("Open the 3D View first."))
        lines.line()
        window.export_desk.fill(lines)

    def _lab(self, lines):
        window = self._window

        def go(name):
            """Open the Lab, and do it there."""
            window.show_lab()
            window.lab_view().do(name)
        lines.commands([page for _, page in PAGES], window.lab_view, does=go)
        lines.line()
        lines.commands(PROJECT, window.lab_view, does=go)
        lines.line()
        lines.commands(INTO_LAB, window.lab_view, does=go)
        lines.line()
        first = tr("Open the Lab first.")
        for title, commands in ((tr("Analyse"), ANALYSE), (tr("Export"), FROM_LAB)):
            CommandMenu(lines.menu.addMenu(title)).commands(commands, window.lab_view, first)

    def _help(self, lines):
        window, menu = self._window, lines.menu
        lines.add(tr("First Steps with an Example Film"), window.session_desk.first_steps)
        lines.add(tr("Guide to KinoVolume"), lambda: window.show_guide("app"))
        lines.line()
        lines.add(tr("Guide to the Lab"), window._show_lab_guide)

        def go(name):
            window.show_lab()
            window.lab_view().do(name)
        lines.commands(LAB_HELP, window.lab_view, does=go)
        lines.line()
        window.preferences_desk.build_menu(menu)
        lines.add(tr("Open Log Folder"), window._open_log_folder)
