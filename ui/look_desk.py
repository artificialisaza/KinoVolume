"""Looks: how volumes are shown, kept for each result, under a name, or the same for all."""

from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox,
    QVBoxLayout,
)

from models.result import result_kind, scene_id
from ui.preview import look as looks
from ui.widgets.allow import allow
from utils import preferences
from utils.language import tr
from utils.named_store import NamedStore

_SAME, _START = "same_look", "start_look"
_GROUP = "3d"


class LookDesk(QObject):
    """Works for one main window.  Its 3D view asks :meth:`wanted` and tells :meth:`left`."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._view = None
        self._shared = None     # the look of the volume that was on screen last
        self.paused = False     # somebody else is using the view for a while
        self.same = preferences.get(_SAME)
        self.store = NamedStore(".kinovolume_looks.json", "looks")
        self.menu = QMenu(tr("Looks"), window)
        self.menu.setToolTipsVisible(True)

    def serve(self, view):
        self._view = view
        view.looks = self
        view.looks_clicked.connect(self._open_menu)

    # --- for each result ----------------------------------------------------------------

    def _item(self, scene):
        return next((item for item in self._window.shelf.items
                     if item.result is not None and scene_id(item.result) == scene), None)

    def left(self, scene, look):
        """The volume of *scene* goes; it looked like this."""
        if self.paused:
            return
        self._shared = look
        item = self._item(scene)
        if item is not None:
            item.look = look

    def wanted(self, scene):
        """The look for a volume that is about to be drawn; None for the usual one.

        A result that was open before comes back as it was left; a new one begins as the
        settings of the app say.
        """
        if self.paused:
            return None
        if self.same and self._shared is not None:
            # How far apart the planes are is a setting of the sidebar, the same for all anyway
            return looks.without(self._shared, looks.PLANES)
        item = self._item(scene)
        found = item.look if item is not None else None
        if found is None:
            result = item.result if item is not None else self._window._last_result
            found = self._at_start(result_kind(result) == "cuboid_fill")
        return found

    def _at_start(self, is_fill):
        """The look that new volumes begin with, or None for the usual one."""
        place, _, name = preferences.get(_START).partition(":")
        found = None
        if place == "app" and (is_fill or name not in looks.NEED_FILL):
            found = looks.BUILT_IN.get(name)
        elif place == "own":
            try:
                found = looks.clean(self.store.get(_GROUP, name))
            except ValueError:          # another program wrote in the file, or it is gone
                found = None
        return None if found is None else looks.without(found, looks.PLANES)

    def start_choices(self):
        """``(name, value)`` for the settings of the app, the usual one first.

        That one isn't a look: the camera, cut and scan are as at the start, and everything
        else stays as the volume before it had it, for somebody who tries a crop again.
        """
        found = [(tr(name), f"app:{name}") for name, look in looks.BUILT_IN.items()
                 if looks.PLANES not in look]       # those are a setting of the sidebar
        own = [(name, f"own:{name}") for name in self.store.names(_GROUP)]
        return [(tr("Keep colours and shape"), ""), *found, *own]

    def remember(self):
        """Note how the volume on screen looks now, without changing anything."""
        view = self._view
        if view is not None and view.scene() is not None and not view.director.active:
            self.left(view.scene(), view.look())

    def set_same(self, on):
        self.same = on
        preferences.put(_SAME, on)

    # --- the menu -------------------------------------------------------------------------

    def _open_menu(self, corner):
        self.fill_menu()
        self.menu.popup(corner)

    def fill_menu(self):
        """Offer what fits the volume on screen."""
        menu, is_fill = self.menu, self._view.is_fill()
        menu.clear()
        for name, look in looks.BUILT_IN.items():
            action = menu.addAction(tr(name), lambda look=look: self.use(look))
            if name in looks.NEED_FILL and not is_fill:
                action.setEnabled(False)
                action.setToolTip(tr("Needs the frames inside a filled Cuboid"))
        own = self.store.names(_GROUP)
        if own:
            menu.addSeparator()
            for name in own:
                menu.addAction(name, lambda name=name: self.use_own(name))
        menu.addSeparator()
        menu.addAction(tr("Save This Look…"), self.save)
        others = [item for item in self._window.shelf.items
                  if item.look and item is not self._item(self._view.scene())]
        if others:
            take = menu.addMenu(tr("As in Another Result"))
            for item in others:
                take.addAction(f"{item.title}  ({item.name})",
                               lambda look=item.look: self.use(look))
        same = menu.addAction(tr("Same Look for Every Volume"))
        same.setCheckable(True)
        same.setChecked(self.same)
        same.setToolTip(tr("Volumes that you open next are shown like the one before them.\n"
                           "Off: each one comes back as you left it"))
        same.toggled.connect(self.set_same)
        if own:
            menu.addSeparator()
            rename, delete = menu.addMenu(tr("Rename")), menu.addMenu(tr("Delete"))
            for name in own:
                rename.addAction(name, lambda name=name: self.rename(name))
                delete.addAction(name, lambda name=name: self.delete(name))

    def use(self, look):
        self._view.set_look(look)

    def use_own(self, name):
        try:
            self.use(looks.clean(self.store.get(_GROUP, name)))
        except ValueError as error:
            QMessageBox.warning(self._window, tr("Look not used"), str(error))

    def named(self):
        """``(name, look)`` of all that can be chosen: the built-in ones, then the user's."""
        found = list(looks.BUILT_IN.items())
        for name in self.store.names(_GROUP):
            try:
                found.append((name, looks.clean(self.store.get(_GROUP, name))))
            except ValueError:
                continue
        return found

    def save(self):
        look = self._view.look()
        chosen = self.ask_what_to_save(look)
        if chosen is None:
            return
        name, parts = chosen
        if not self._may_replace(name):
            return
        kept = {part: look[part] for part in parts}
        self._keep(lambda: self.store.save(_GROUP, name, kept))

    def ask_what_to_save(self, look):
        """``(name, parts)``, or None."""
        dialog = SaveLookDialog(look, self._window)
        return dialog.chosen() if dialog.exec() else None

    def _may_replace(self, name):
        return self.store.get(_GROUP, name) is None or QMessageBox.question(
            self._window, tr("Replace look"), tr("Replace the look “{name}”?", name=name),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def rename(self, name):
        new, done = QInputDialog.getText(
            self._window, tr("Rename look"), tr("New name:"), QLineEdit.Normal, name)
        new = " ".join(new.split())[:80]
        if done and new and new != name and self._may_replace(new):
            self._keep(lambda: self.store.rename(_GROUP, name, new))
            if preferences.get(_START) == f"own:{name}":
                preferences.put(_START, f"own:{new}")

    def delete(self, name):
        if QMessageBox.question(
                self._window, tr("Delete look"), tr("Delete the look “{name}”?", name=name),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._keep(lambda: self.store.delete(_GROUP, name))

    def _keep(self, work):
        try:
            work()
        except OSError as error:
            QMessageBox.warning(self._window, tr("Not saved"),
                                tr("The looks couldn't be saved.\n\n{error}", error=error))


class SaveLookDialog(QDialog):
    """A name, and which parts of the look belong to it."""

    def __init__(self, look, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Save this look"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Name:")))
        self.name = QLineEdit()
        self.name.setMaxLength(80)
        layout.addWidget(self.name)
        layout.addWidget(QLabel(tr("What belongs to it? The rest stays as it is when you use it.")))
        self.parts = {}
        for part, text in looks.PARTS.items():
            if part in look:
                box = self.parts[part] = QCheckBox(text)
                box.setChecked(True)
                box.toggled.connect(self._refresh)
                layout.addWidget(box)
        buttons = QDialogButtonBox()
        self.save_btn = buttons.addButton(tr("Save"), QDialogButtonBox.AcceptRole)
        buttons.addButton(QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name.textChanged.connect(self._refresh)
        self._refresh()

    def _refresh(self, *_):
        name, parts = self.chosen()
        allow(self.save_btn, name and parts,
              tr("Give it a name first") if not name else tr("Tick at least one part"))

    def chosen(self):
        return (" ".join(self.name.text().split()),
                [part for part, box in self.parts.items() if box.isChecked()])
