"""Everything that leaves the program, in one menu: what is on screen, and what is made of it."""

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QMenu

from models.result import result_kind, result_mode, result_views
from ui.command_menu import CommandMenu, ask
from ui.commands import FROM_LAB, OUT_3D
from utils.language import tr

_PICTURE, _RECORD = OUT_3D


class ExportDesk(QObject):
    """Works for one main window."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self.menu = QMenu(window)
        lines = CommandMenu(self.menu)
        self._of_result = self.fill(lines)
        self._of_lab = lines.commands(FROM_LAB, window.lab_view)
        self.menu.aboutToShow.connect(self._show_what_belongs)
        window.top_bar.export.setMenu(self.menu)
        window.shelf.changed.connect(self.refresh)
        self.refresh()

    def fill(self, lines):
        """The lines for a result, in this menu and in the menu bar."""
        window = self._window
        first = len(lines.menu.actions())
        lines.add(tr("Picture of This View"), lambda: self._view().do("picture"),
                  lambda: self._can("picture"), tip=_PICTURE.tip)
        lines.add(tr("Video or Camera Move…"), self._moves, lambda: self._can("moves", solid=True),
                  tip=tr("Let the camera travel, and render that as a video or as pictures"))
        lines.add(tr("Record What I Do"), lambda: self._view().do("record"),
                  lambda: self._can("record", solid=True), lambda: self._is_on("record"),
                  tip=_RECORD.tip)
        lines.line()
        lines.add(tr("3D File of This View…"), lambda: self._view().do("export_view"),
                  self._view_file, tip=tr("As it is on screen: the frames, their spacing and "
                                          "the shape of time"))
        lines.add(tr("For Blender…"), window._save_for_blender, lambda: self._can(solid=True),
                  tip=tr("A scene with the volume, its light and the camera move"))
        lines.add(tr("For 3D Printing…"), window._save_for_printing, self._solid_body,
                  tip=tr("What moves through a filled volume, as one solid body"))
        lines.add(tr("Paper Model (PDF)…"), window._on_export_pdf, self._paper,
                  tip=tr("A page to cut out, fold and glue"))
        lines.line()
        lines.add(tr("Comparison Sheet…"), window.compare_results, self._several,
                  tip=tr("Put pictures of several results on one page"))
        lines.add(tr("Show in Folder"), lambda: window._reveal(window.shelf.current.folder),
                  self._has_result)
        return lines.menu.actions()[first:]

    # -- what can be done now -------------------------------------------------------------

    def _view(self):
        """The 2D or the 3D view, if it is on screen."""
        return self._window.volume_view() or self._window.picture_view()

    def _is_on(self, name):
        view = self._window.volume_view()
        return view is not None and view.is_on(name)

    def _has_result(self):
        return self._window.shelf.current is not None, tr("There is no result yet.")

    def _can(self, name="", solid=False):
        """*solid*: only in the 3D view."""
        if not self._has_result()[0]:
            return self._has_result()
        window = self._window
        view = window.volume_view() if solid else self._view()
        if view is None:
            if solid and "3d" not in result_views(window._last_result):
                return False, self.flat_reason()
            return False, (tr("Open the 3D View first.") if solid
                           else tr("Open the 2D View or the 3D View first."))
        return ask(view, name) if name else (True, "")

    def flat_reason(self):
        """Why this result has nothing to turn."""
        kind = result_mode(self._window._last_result)
        return (tr("{kind} gives a picture, not a volume.", kind=tr(kind)) if kind
                else tr("This result is a picture, not a volume."))

    def _view_file(self):
        able, reason = self._can(solid=True)
        if not able:
            return able, reason
        able, reason = ask(self._window.volume_view(), "export_view")
        return able, reason or tr("The 3D file of this result is already in its folder.")

    def _solid_body(self):
        able, reason = self._can(solid=True)
        if able and result_kind(self._window._last_result) != "cuboid_fill":
            return False, tr("Only the frames of a Cuboid Fill can become a solid body.")
        return able, reason

    def _paper(self):
        if not self._has_result()[0]:
            return self._has_result()
        return ("pdf" in result_views(self._window._last_result),
                tr("Only a Cuboid Void and a Cylinder can be folded from paper."))

    def _several(self):
        count = sum(item.result is not None for item in self._window.shelf.items)
        return count > 0, tr("There is no result yet.")

    def _moves(self):
        view = self._window.volume_view()
        if not view.is_on("moves"):
            view.do("moves")

    # -- the button -----------------------------------------------------------------------

    def refresh(self):
        """Grey while there is nothing that could be exported."""
        window = self._window
        in_lab = window.current_view() == "lab"
        able, reason = (True, "") if in_lab else self._has_result()
        window.top_bar.export.setEnabled(able)
        window.top_bar.export.setToolTip(
            tr("Charts, tables, pictures and the whole project") if in_lab
            else tr("Pictures, videos, 3D files, paper and a sheet of several results")
            if able else reason + " " + tr("“Generate” makes one."))

    def _show_what_belongs(self):
        in_lab = self._window.current_view() == "lab"
        for action in self._of_result:
            action.setVisible(not in_lab)
        for action in self._of_lab:
            action.setVisible(in_lab)
