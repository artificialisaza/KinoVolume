"""Opening and saving: films, results, sessions and what was open the last time."""

import logging
import os

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QFileDialog, QMessageBox

from config import APP_NAME
from models import recipe, session_file
from ui.locate_video import ask_for_video
from ui.preview import look
from ui.results_list import KeepDialog
from ui.tour import was_seen
from utils import preferences, recent, unsaved
from utils.export_metadata import load_result
from utils.find_video import find_video
from utils.language import counted, tr
from utils.settings import load_setting, save_setting

logger = logging.getLogger(__name__)

_FILES = tr("KinoVolume sessions (*{suffix})", suffix=session_file.SUFFIX)
_LAB = ".kvlab"
_GOING_ON = "going_on"      # while what was open the last time comes back
_SETTLED = 5000             # ms until that surely worked


class SessionDesk(QObject):
    """Works for one main window."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self.path = None        # of the session file that is open
        self.lab_path = None    # a Lab project that is opened when the Lab is
        self._saved = None      # what was in the file
        self._keyed = []        # (action, its key): off while the Lab is open
        self.remembered = False     # what was open is kept for the next start

        page = window.start_page
        page.film_wanted.connect(window.video_panel.ask_open)
        page.session_wanted.connect(self.ask_open)
        page.go_on_wanted.connect(self.go_on)
        page.recent_wanted.connect(self.open_recent)
        page.first_steps_wanted.connect(self.first_steps)
        self.refresh_start_page()

    def build_menu(self, menu):
        """Fill the File menu."""
        self._add(menu, tr("Open Film…"), self._window.video_panel.ask_open, QKeySequence.Open)
        self._add(menu, tr("Open Result Folder…"), self._window.video_panel.ask_result)
        self._add(menu, tr("Open Session…"), self.ask_open, QKeySequence("Ctrl+Shift+O"))
        self.recent_menu = menu.addMenu(tr("Open Recent"))
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        menu.addSeparator()
        self._add(menu, tr("Save Session"), self.save, QKeySequence.Save)
        self._add(menu, tr("Save Session As…"), self.save_as, QKeySequence("Ctrl+Shift+S"))

        # The same beside the name of the film
        more = self._window.video_panel.more_menu
        self._add(more, tr("Open Result Folder…"), self._window.video_panel.ask_result)
        self._add(more, tr("Open Session…"), self.ask_open)
        more.addMenu(self.recent_menu)

    def _add(self, menu, text, action, key=None):
        made = QAction(text, self)
        made.triggered.connect(lambda: self._when_free(action))
        if key is not None:
            made.setShortcut(QKeySequence(key))
            self._keyed.append((made, QKeySequence(key)))
        menu.addAction(made)

    def set_keys(self, on):
        """The Lab opens and saves its own project under the same keys."""
        for action, key in self._keyed:
            action.setShortcut(key if on else QKeySequence())

    def _when_free(self, action):
        if self._window.is_generating():
            self._window.statusBar().showMessage(
                tr("Wait until the result is finished, or cancel it."), 5000)
        else:
            action()

    def first_steps(self):
        self._when_free(self._window.tour.start)

    # --- recent files -----------------------------------------------------------------

    def _fill_recent(self):
        self.recent_menu.clear()
        entries = recent.entries()
        for kind, path in entries:
            action = self.recent_menu.addAction(
                os.path.basename(path),
                lambda kind=kind, path=path: self._when_free(
                    lambda: self.open_recent(kind, path)))
            action.setToolTip(path)
        if entries:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction(tr("Clear the List"), self._clear_recent)
        else:
            self.recent_menu.addAction(tr("Nothing yet")).setEnabled(False)

    def _clear_recent(self):
        recent.clear()
        self.refresh_start_page()

    def open_recent(self, kind, path):
        if kind == recent.SESSION:
            self.open(path)
        else:
            self._window.video_panel.open_path(path)

    def drop(self, paths):
        """Something was dropped on the window."""
        path = next((path for path in paths if path), None)
        if path is None:
            return
        if path.endswith(session_file.SUFFIX):
            self.open(path)
        elif path.endswith(_LAB):
            self._window.show_lab().open(path)
        elif os.path.isdir(path):
            self._window._on_preview_loaded(path)
        else:
            self._window.video_panel.open_path(path)

    # --- sessions ---------------------------------------------------------------------

    def capture(self):
        """Everything that a session remembers.  Results nobody saved aren't in it."""
        window = self._window
        lab = window._lab.session.path if window._lab is not None else self.lab_path
        shelf = window.shelf
        window.look_desk.remember()
        return {
            "film": session_file.describe(window.state),
            "recipe": recipe.take(window.state),
            "frame": int(window.frame_scrubber.playhead()),
            "view": window.current_view(),
            "results": [{"path": item.folder, **({"look": item.look} if item.look else {})}
                        for item in shelf.items if item.saved and item.result is not None],
            "open": shelf.current.folder if shelf.current and shelf.current.saved else None,
            "lab": {"path": lab} if lab else None,
        }

    def _is_changed(self):
        """Whether the file is behind.  Another view, look or frame isn't a change."""
        if self.path is None:
            return False

        def what_counts(document):
            return (document["film"], document["recipe"], document["lab"],
                    [entry["path"] for entry in document["results"]])
        return what_counts(self.capture()) != what_counts(self._saved)

    def refresh_title(self):
        """The name of the session and of the film in the title of the window."""
        film = self._window.state.video_source
        parts = [os.path.splitext(os.path.basename(self.path))[0]] if self.path else []
        if film is not None:
            parts.append(os.path.basename(film.file_path))
        self._window.setWindowTitle(
            f"{' · '.join(parts)}[*] — {APP_NAME}" if parts else f"{APP_NAME}[*]")
        self._window.setWindowModified(self._is_changed())

    def save(self):
        return self._save_to(self.path) if self.path else self.save_as()

    def save_as(self):
        film = self._window.state.video_source
        name = os.path.splitext(os.path.basename(film.file_path))[0] if film else tr("Session")
        start = self.path or os.path.join(
            self._window.state.output_dir or os.path.expanduser("~"), name + session_file.SUFFIX)
        path, _ = QFileDialog.getSaveFileName(self._window, tr("Save the session"), start, _FILES)
        if not path:
            return False
        return self._save_to(
            path if path.endswith(session_file.SUFFIX) else path + session_file.SUFFIX)

    def _save_to(self, path):
        """Write the file.  What belongs to a session is saved: only that is still there later."""
        window = self._window
        waiting = window.shelf.unsaved()
        if waiting:
            kept = self.ask_for_results(waiting)
            if kept is None:
                return False
            window._save_results(kept)
        document = self.capture()
        try:
            session_file.write(path, document)
        except OSError as error:
            QMessageBox.warning(window, tr("Not saved"),
                                tr("The session couldn't be saved.\n\n{error}", error=error))
            return False
        self.path, self._saved = path, document
        recent.add(recent.SESSION, path)
        self.refresh_title()
        window.statusBar().showMessage(tr("Saved {basename}",
                                          basename=os.path.basename(path)), 5000)
        return True

    def ask_for_results(self, waiting):
        """Which of the results that aren't saved belong to the session; None to stop."""
        dialog = KeepDialog(waiting, tr("Which of these results belong to the session?"),
                            self._window, tr("Save the Session"), trash=False)
        return dialog.kept() if dialog.exec() else None

    def ask_open(self):
        path, _ = QFileDialog.getOpenFileName(
            self._window, tr("Open a session"),
            os.path.dirname(self.path) if self.path else self._window.state.output_dir, _FILES)
        if path:
            self.open(path)

    def open(self, path):
        """Bring back what is in the file.  Returns whether that worked."""
        if not self.may_leave():
            return False
        try:
            document = session_file.read(path)
        except ValueError as error:
            QMessageBox.warning(self._window, tr("Session not opened"), str(error))
            return False
        self.path = None
        self._restore(document, os.path.dirname(path))
        self.path, self._saved = path, self.capture()
        recent.add(recent.SESSION, path)
        self.refresh_title()
        return True

    def begin(self, go_on=False):
        """The window is there: go on with the last time, if that is wanted.

        Not if the app ended while it did so the last time: then it would never open again.
        """
        if not go_on and preferences.get("at_start") != preferences.GO_ON:
            return
        failed = load_setting(_GOING_ON, False)
        save_setting(_GOING_ON, not failed)
        if failed:
            self._window.statusBar().showMessage(
                tr("KinoVolume ended when it opened what was there the last time, so it begins "
                   "with the start page now."), 15000)
        elif self._last_said():
            self.go_on()
        QTimer.singleShot(_SETTLED, self._went_on)

    @staticmethod
    def _went_on():
        if load_setting(_GOING_ON, False):
            save_setting(_GOING_ON, False)

    def go_on(self):
        """Bring back what was open when the window closed the last time."""
        try:
            document = session_file.read(session_file.last_path())
        except ValueError:
            self.refresh_start_page()
            return
        if document["session"]:  # it had a file
            self.open(document["session"])
            return
        self._restore(document, self._window.state.output_dir)
        self.refresh_title()

    def _restore(self, document, folder):
        window = self._window
        window.playback.pause()
        window._leave_result()
        for item in [item for item in window.shelf.items if item.saved]:
            window.shelf.forget(item)
        window.shelf.show(None)

        notes = []
        if document["film"]:
            path, note = self._find_film(document["film"], folder)
            if path is not None:
                window.video_panel.open_path(path)
            notes += [note] if note else []
        if document["recipe"]:
            try:
                window.settings_desk.show(document["recipe"])
            except ValueError as error:
                notes.append(str(error))
            window.settings_desk.history.begin()
        missing = 0
        for entry in document["results"]:
            missing += not self._bring_back(entry)
        if missing:
            notes.append(tr("1 result isn't in its place any more") if missing == 1 else
                         tr("{missing} results aren't in their place any more", missing=missing))
        self._open_lab_project((document["lab"] or {}).get("path"), notes)
        if window.state.video_source is not None:
            window.frame_scrubber.go_to(document["frame"])
        self._open_view(document)
        if notes:
            window.statusBar().showMessage(". ".join(notes), 15000)

    def _find_film(self, info, folder):
        """The film where it was, beside the session, or where the user finds it."""
        path, note = find_video(info, folder)
        if path is not None:
            return path, note
        if self.ask_to_locate(note):
            return ask_for_video(self._window, info, folder)
        return None, note

    def ask_to_locate(self, note):
        box = QMessageBox(self._window)
        box.setIcon(QMessageBox.Question)
        box.setText(note + ".")
        box.setInformativeText(tr("The results can be opened without the film."))
        locate = box.addButton(tr("Locate…"), QMessageBox.AcceptRole)
        box.addButton(tr("Open Without It"), QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is locate

    def _bring_back(self, entry):
        """Put a result on the shelf again.  Returns whether it is still there."""
        folder = entry["path"]
        try:
            result, _ = load_result(folder)
        except (OSError, ValueError, KeyError, TypeError):
            return False
        item = self._window.shelf.add(result, folder, not unsaved.is_marked(folder),
                                      made=os.path.getmtime(folder))
        try:
            item.look = look.clean(entry["look"]) if "look" in entry else None
        except ValueError:
            pass
        return True

    def _open_lab_project(self, path, notes):
        self.lab_path = path or None
        if not path:
            return
        if not os.path.isfile(path):
            notes.append(tr("The Lab project {basename} wasn't found",
                            basename=os.path.basename(path)))
            self.lab_path = None
        elif self._window._lab is not None:
            self._window._lab.open(path)

    def _open_view(self, document):
        window, view = self._window, document["view"]
        shown = window.shelf.find(document["open"])
        if shown is None and document["open"]:
            # The folder moved together with the file: its name is still the same.
            name = os.path.basename(document["open"])
            shown = next((item for item in window.shelf.items if item.name == name), None)
        if shown is not None:
            window._open_shelved(shown, view if view in ("2d", "3d") else None)
        if view == "lab":
            window.show_lab()
        elif view == "frame" or shown is None:
            window._btn_mask.click()

    def may_leave(self):
        """Ask about changes of a session that has a file."""
        if not self._is_changed():
            return True
        answer = self.ask_about_changes()
        return self.save() if answer == "save" else answer == "discard"

    def ask_about_changes(self):
        """``save``, ``discard`` or ``stay``."""
        name = os.path.splitext(os.path.basename(self.path))[0]
        answer = QMessageBox.question(
            self._window, tr("Session changed"), tr("Save the changes in the session “{name}”?",
                                                name=name),
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return {QMessageBox.Save: "save", QMessageBox.Discard: "discard"}.get(answer, "stay")

    # --- the last time ----------------------------------------------------------------

    def remember_last(self):
        """Keep the state for the next start, if there is anything to go on with.

        This runs while the window closes, so nothing that goes wrong may stop it.
        """
        self._went_on()
        try:
            document = {**self.capture(), "session": self.path}
            if document["film"] is not None or document["results"]:
                session_file.write(session_file.last_path(), document)
                self.remembered = True
        except Exception:  # noqa: BLE001 - closing matters more
            logger.exception("The state of this session couldn't be kept")

    def refresh_start_page(self):
        self._window.start_page.refresh(self._last_said(), new=not was_seen())

    def _last_said(self):
        """The film and the mode of the last time, if it can be opened."""
        path = session_file.last_path()
        if not os.path.exists(path):
            return ""
        try:
            document = session_file.read(path)
        except ValueError:
            return ""
        if document["session"]:
            return os.path.splitext(os.path.basename(document["session"]))[0]
        film = document["film"] or {}
        count = sum(os.path.isdir(entry["path"]) for entry in document["results"])
        if not count and not os.path.isfile(film.get("path") or ""):
            return ""
        mode = document["recipe"].get("mode") if isinstance(document["recipe"], dict) else None
        parts = [film.get("filename"), mode if isinstance(mode, str) else None,
                 counted(count, "1 result", "{n} results") if count else None]
        return " · ".join(part for part in parts if part)
