"""Puts whole sets of settings into the window: undo, redo, presets and those of a result."""

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QInputDialog, QLineEdit, QMenu, QMessageBox,
)

from models import presets, recipe
from models.settings_history import SettingsHistory
from utils.language import tr


class SettingsDesk(QObject):
    """Works for one main window."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._showing = False
        self.presets = presets.PresetStore()
        self.history = SettingsHistory(
            window.state, lambda: QApplication.mouseButtons() != Qt.NoButton, self)

        self.undo_action = QAction(tr("Undo"), self)
        self.undo_action.triggered.connect(lambda: self._step("undo"))
        self.redo_action = QAction(tr("Redo"), self)
        self.redo_action.triggered.connect(lambda: self._step("redo"))
        self.history.changed.connect(self._refresh)
        self.set_keys(True)
        self._refresh()

        self.menu = QMenu(tr("Presets"), window)
        self.menu.aboutToShow.connect(self._fill_menu)
        window.mode_selector.preset_button.setMenu(self.menu)

    def watch(self):
        """Every way in which the user changes a setting ends here."""
        window = self._window
        for panel in (window.cuboid_controls, window.cylinder_controls, window.rings_controls,
                      window.slice_controls, window.slitscan_controls, window.slittear_controls,
                      window.export_controls):
            panel.settings_changed.connect(self._on_change)
        window.state.settings_changed.connect(self._on_change)
        window.state.mode_changed.connect(self._on_change)
        window.cuboid_controls.fill_sliders.changed.connect(self._on_change)
        window.cylinder_controls.preview_quality_combo.name_changed.connect(self._on_change)
        window.cuboid_controls.preview_check.toggled.connect(self._on_change)
        window._drawing_canvas.lines_changed.connect(self._on_change)
        window.frame_viewer.interaction_ended.connect(self._on_change)

    def set_keys(self, on):
        """The Lab has its own undo under the same keys."""
        self.undo_action.setShortcut(QKeySequence.Undo if on else QKeySequence())
        self.redo_action.setShortcut(QKeySequence.Redo if on else QKeySequence())
        self._refresh()

    def _on_change(self, *_):
        if not self._showing:
            self.history.note()

    def _refresh(self):
        lab = self._lab_on_screen()
        history = self.history if lab is None else lab.session.history
        waits = lab is None and self._window.is_generating()
        for action, verb, text, nothing in (
                (self.undo_action, tr("Undo"), history.undo_text(), tr("Nothing to undo")),
                (self.redo_action, tr("Redo"), history.redo_text(), tr("Nothing to redo"))):
            action.setText(f"{verb}: {text}" if text else verb)
            action.setEnabled(bool(text) and not waits)
            action.setToolTip(
                nothing if not text else action.text() if not waits
                else tr("Wait until the result is finished, or cancel it."))

    def _lab_on_screen(self):
        """The Lab while it is shown: undo is about its project then."""
        window = self._window
        return window.lab_view() if window.current_view() == "lab" else None

    def _step(self, name):
        """Undo or redo, from the menu."""
        lab = self._lab_on_screen()
        if lab is not None:
            lab.do(name)
        elif name == "undo":
            self.undo()
        else:
            self.redo()

    def refresh(self):
        self._refresh()

    # --- showing ----------------------------------------------------------------------

    def undo(self):
        self._go(self.history.undo)

    def redo(self):
        self._go(self.history.redo)

    def _go(self, step):
        made = step() if not self._window.is_generating() else None
        if made is not None:
            self.show(made)

    def show(self, made):
        """Put a recipe into the state and in every panel.

        The settings are fitted to the film that is open.  Raises ValueError for something
        that isn't a recipe.
        """
        window, state = self._window, self._window.state
        film = state.video_source
        if film is not None:
            made = recipe.fit(made, film.width, film.height, film.frame_count)
        else:
            made = recipe.clean(made)
        self._showing = True
        try:
            recipe.put(made, state)
            if film is not None and "range" in made:
                window.frame_scrubber.show_range(**made["range"])
            elif "skip" in made:
                window.frame_scrubber.sampling_spin.setValue(made["skip"])
            window._drawing_canvas.set_lines(state.slittear_lines)
            for panel in (window.cuboid_controls, window.cylinder_controls,
                          window.rings_controls, window.slice_controls,
                          window.slitscan_controls, window.slittear_controls,
                          window.export_controls):
                panel.show_settings()
            if made["mode"]:
                window.mode_selector.choose(made["mode"])
            window.mode_selector.refresh()
            window.export_controls.set_mode(state.current_mode)
            window._refresh_result_buttons()
            window.generate_panel.update_estimate()
            window.frame_viewer.show_mask_overlay(None)
        finally:
            self._showing = False

    def apply(self, made):
        """Like :meth:`show`, as one step that can be undone."""
        self.history.commit()
        self.show(made)
        self.history.commit()

    # --- presets ----------------------------------------------------------------------

    def _fill_menu(self):
        self.menu.clear()
        mode = self._window.state.current_mode
        self._offer((tr(name), made) for name, made in presets.BUILT_IN[mode].items())
        own = self.presets.names(mode)
        if own:
            self.menu.addSeparator()
            self._offer((name, self.presets.get(mode, name)) for name in own)
        self.menu.addSeparator()
        self.menu.addAction(tr("Save These Settings…"), self.save_preset)
        if own:
            rename, delete = self.menu.addMenu(tr("Rename")), self.menu.addMenu(tr("Delete"))
            for name in own:
                rename.addAction(name, lambda name=name: self.rename_preset(mode, name))
                delete.addAction(name, lambda name=name: self.delete_preset(mode, name))

    def _offer(self, entries):
        for name, made in entries:
            self.menu.addAction(name, lambda made=made: self.use_preset(made))

    def use_preset(self, made):
        try:
            self.apply(made)
        except ValueError as error:
            QMessageBox.warning(self._window, tr("Preset not used"), str(error))

    def save_preset(self):
        mode = self._window.state.current_mode
        name = self._ask_name(
            tr("Save settings"), tr("Name of this preset for {mode}:", mode=tr(mode)))
        if not name:
            return
        if self.presets.get(mode, name) is not None and QMessageBox.question(
                self._window, tr("Replace preset"),
                tr("Replace the preset “{name}”?", name=name),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._keep(lambda: self.presets.save(mode, name, recipe.take(self._window.state)))

    def rename_preset(self, mode, name):
        new = self._ask_name(tr("Rename preset"), tr("New name:"), name)
        if new and self.presets.get(mode, new) is None:
            self._keep(lambda: self.presets.rename(mode, name, new))
        elif new and new != name:
            QMessageBox.information(
                self._window, tr("Not renamed"),
                tr("There is already a preset “{new}”.", new=new))

    def delete_preset(self, mode, name):
        if QMessageBox.question(
                self._window, tr("Delete preset"), tr("Delete the preset “{name}”?", name=name),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._keep(lambda: self.presets.delete(mode, name))

    def _ask_name(self, title, question, text=""):
        name, done = QInputDialog.getText(
            self._window, title, question, QLineEdit.Normal, text)
        return " ".join(name.split())[:80] if done else ""

    def _keep(self, work):
        try:
            work()
        except OSError as error:
            QMessageBox.warning(self._window, tr("Not saved"),
                                tr("The presets couldn't be saved.\n\n{error}", error=error))
