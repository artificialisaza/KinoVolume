"""Carries out in the main window what is chosen in the settings of the app."""

from dataclasses import replace

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QMessageBox

from ui.preferences_window import PreferencesWindow
from utils import language, preferences
from utils.language import tr

_NAVIGATION = "zoom_speed", "invert_zoom", "scroll_zooms"
_VIDEO = {"video_size": "size", "video_rate": "fps", "video_kind": "kind"}


class PreferencesDesk(QObject):
    """Works for one main window."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._dialog = None
        self._languages = {}            # code -> its line in the Help menu
        self.restart_wanted = False     # when the window has closed
        window._on_preview_quality_changed(preferences.get("preview_quality"))
        window.start_page.settings_wanted.connect(self.open)
        window.start_page.language_wanted.connect(self.choose_language)

        self.action = QAction(tr("Settings…"), self)
        self.action.setShortcut(QKeySequence.Preferences)
        self.action.setMenuRole(QAction.PreferencesRole)     # where people look on a Mac
        self.action.triggered.connect(lambda: self.open())

    def open(self, page=None):
        """Show the settings beside the work."""
        if self._dialog is None:
            window = self._window
            self._dialog = PreferencesWindow(
                window.state, window.look_desk.start_choices, window)
            self._dialog.changed.connect(self.follow)
            self._dialog.output_folder_chosen.connect(window.export_controls.set_output_dir)
            self._dialog.restart_wanted.connect(self.restart)
            self._dialog.logs_wanted.connect(window._open_log_folder)
            self._dialog.recent_cleared.connect(window.session_desk.refresh_start_page)
        if page is not None:
            self._dialog.open_page(page)
        self._dialog.show()
        self._dialog.raise_()
        self._dialog.activateWindow()
        return self._dialog

    def follow(self, name):
        """The preference *name* was changed: let it count where it can."""
        window, view = self._window, self._window._preview_3d
        window.export_controls.follow(name)
        if name == language.SETTING:
            self._show_language()
        elif name == "same_look":
            window.look_desk.same = preferences.get(name)
        elif name == "preview_quality":
            quality = preferences.get(name)
            if view is None:
                window._on_preview_quality_changed(quality)
            else:
                view.choose_quality(quality)
        elif name in _NAVIGATION:
            from ui.preview.navigation import NavigationSettings

            NavigationSettings.follow()
            if view is not None:
                view.show_navigation()
        elif name == "fill_memory" and view is not None:
            view.set_memory()
        elif name in _VIDEO and view is not None:
            from ui.preview.render_video import VideoSettings

            field = _VIDEO[name]
            view.moves_panel.settings = replace(
                view.moves_panel.settings, **{field: getattr(VideoSettings.at_start(), field)})

    # --- the language -----------------------------------------------------------------

    def build_menu(self, menu):
        """Named in every language, so that nobody is lost in a foreign one."""
        languages, group = menu.addMenu("Language · Idioma"), QActionGroup(self)
        for code, name in (*language.LANGUAGES.items(), ("", tr("Like the computer"))):
            action = self._languages[code] = languages.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, code=code: self.choose_language(code))
            group.addAction(action)
        self._show_language()

    def _show_language(self):
        self._languages[preferences.get(language.SETTING)].setChecked(True)

    def choose_language(self, code):
        """From the menu or the start page: note it, and offer to begin again with it."""
        preferences.put(language.SETTING, code)
        self._show_language()
        if self._dialog is not None:
            self._dialog.refresh()
        waiting = language.waiting(code)
        if waiting and self.ask_to_restart(waiting):
            self.restart()

    def ask_to_restart(self, code):
        """Asked in the language that was chosen."""
        def said(text):
            return language.said_in(code, text)
        box = QMessageBox(self._window)
        box.setText(said("KinoVolume opens again to speak {language}.").format(
            language=language.LANGUAGES[code]))
        if self._window.shelf.items or self._window.state.video_source is not None:
            box.setInformativeText(said("What is open now comes back."))
        now = box.addButton(said("Restart Now"), QMessageBox.AcceptRole)
        box.addButton(said("Later"), QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is now

    def restart(self):
        """Close as usual, with the usual questions, and open again; ``main.py`` does that."""
        window = self._window
        if window.is_generating():
            window.statusBar().showMessage(
                tr("Wait until the result is finished, or cancel it."), 5000)
            return
        self.restart_wanted = window.close() or window.is_closing()
