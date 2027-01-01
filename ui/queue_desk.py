"""Volumes made in the background, for one window: what goes in and what comes out."""

import logging

import numpy as np
from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from models import recipe
from models.job import DONE, Film, Stretch, plan
from models.project_state import ProjectState
from models.result import picture_of
from processing.generation import reason_against
from processing.generation_queue import GenerationQueue
from ui.queue_list import QueueButton
from ui.results_list import THUMBNAIL
from ui.small_reader import SmallReader
from utils import unsaved
from utils.captures import default_output
from utils.language import counted, tr

logger = logging.getLogger(__name__)


class QueueDesk(QObject):
    """The queue never touches the window; this puts its results where they belong."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self.queue = GenerationQueue(self)
        self.button = QueueButton(self.queue)
        self.small = SmallReader(self)
        self.small.arrived.connect(self._put_thumbnail)
        self._closing = False  # as soon as all is done
        self.queue.made.connect(self._on_made)
        self.queue.emptied.connect(self._on_emptied)
        self.queue.changed.connect(self._on_changed)
        self.button.chosen.connect(self._show_made)
        self.button.compare_wanted.connect(self._compare)
        window.generate_panel.queue_btn.clicked.connect(lambda: self.add_current())
        window.generate_panel.many_btn.clicked.connect(self.ask_for_films)

    # --- what goes in -----------------------------------------------------------------

    def values(self):
        """What a job takes from the export panel, as it is now."""
        window = self._window
        return {
            "base": window.state.output_dir or default_output(),
            "keep_path": window.state.include_video_path,
            "unsaved": window.export_controls.keep_combo.currentData() != "keep",
        }

    def current_recipe(self):
        """The settings in the sidebar, with the lines as they are drawn now."""
        window = self._window
        window.state.slittear_lines = window._drawing_canvas.lines
        return recipe.take(window.state)

    def current_stretch(self):
        """What is marked in the open film, or None."""
        state = self._window.state
        if state.video_source is None or state.video_source.frame_count < 2:
            return None
        return Stretch(Film.of(state.video_source), state.initial_frame, state.last_frame)

    def add_current(self, show=False):
        """Put what the sidebar says in the queue.  *show*: next, and open when it's made."""
        window = self._window
        window.playback.pause()
        window.frame_scrubber.commit_pending_edits()
        panel = window.generate_panel
        if not panel.validate() or not panel.warn_memory():
            return None
        job = plan(self.current_recipe(), self.current_stretch(), show=show, **self.values())
        reason = reason_against(job)
        if reason:
            QMessageBox.warning(window, tr("Not added"), reason)
            return None
        if not panel.warn_disk_space(job.base):
            return None
        running = self.queue.current
        self.queue.add([job], first=show)
        if show and running is not None:
            said = tr("Next in line, after {title}. It opens when it's made.", title=running.title)
        elif self.queue.current is job:
            said = tr("{title} is made in the background. You can go on working.", title=job.title)
        else:
            said = tr("{title} is in the queue.", title=job.title)
        window.statusBar().showMessage(said, 8000)
        return job

    def ask_for_films(self):
        from ui.batch_dialog import BatchDialog

        window = self._window
        window.playback.pause()
        window.frame_scrubber.commit_pending_edits()
        lab = window._lab.session if window._lab is not None else None
        dialog = BatchDialog(self.current_recipe(), self.current_stretch(),
                             window.settings_desk.presets, self.values(), lab, window)
        if dialog.exec():
            self.add_all(dialog.jobs())
        dialog.deleteLater()

    def add_all(self, jobs):
        self.queue.add(jobs)
        if jobs:
            self._window.statusBar().showMessage(
                counted(len(jobs),
                        "1 volume is made in the background. The button “Queue” shows how far "
                        "it is.",
                        "{n} volumes are made in the background. The button “Queue” shows how "
                        "far they are."), 12000)

    # --- what comes out ---------------------------------------------------------------

    def _on_made(self, job):
        window = self._window
        item = window.shelf.add(job.result, job.folder, not unsaved.is_marked(job.folder))
        path = picture_of(job.result)
        if path:
            self.small.read(item, path, 2 * THUMBNAIL.width(), 2 * THUMBNAIL.height())
        made = ProjectState()
        recipe.put(job.recipe, made)
        window._export_mesh(job.result, made, failed=lambda error: self._mesh_failed(job, error))
        made.deleteLater()
        if job.show and QApplication.activeModalWidget() is None:
            window.playback.pause()
            window._last_result = job.result
            window.shelf.show(item)
            window._open_result(
                job.result, window._preferred_view(job.result, respect_opt_out=True))
        else:
            window.statusBar().showMessage(tr("Made {title}. It is under Results.",
                                              title=job.title), 6000)

    def _mesh_failed(self, job, error):
        """Nobody may be there to answer a question: the list says it."""
        logger.warning("The 3D file of a job wasn't saved")
        job.message = tr("its 3D file wasn't saved: {error}", error=error)
        self.queue.changed.emit()

    def _put_thumbnail(self, item, picture):
        shelf = self._window.shelf
        if picture is not None and item in shelf.items and item.thumbnail is None:
            item.thumbnail = np.array(picture)
            shelf.changed.emit()

    def _on_emptied(self):
        jobs = self.queue.jobs
        made = sum(job.state == DONE for job in jobs)
        if len(jobs) > 1:
            text = tr("The queue is done: {made} of {jobs} made.", made=made, jobs=len(jobs))
            if made < len(jobs):
                text += tr(" The list says why the others weren't.")
            self._window.statusBar().showMessage(text, 15000)
        QApplication.alert(self._window)
        if self._closing:
            self._closing = False
            if self._window.exports.is_busy():  # the 3D file of the last one
                self._window._closing_after_exports = True
            else:
                QTimer.singleShot(0, self._window.close)

    def _on_changed(self):
        """Generate means something else while a job runs."""
        busy = self.queue.is_busy()
        self._window.generate_panel.generate_btn.setText(
            tr("Generate Next") if busy else tr("Generate"))

    def _show_made(self, job):
        item = self._window.shelf.find(job.folder)
        if item is not None:
            self._window._open_shelved(item)
        else:
            self._window.statusBar().showMessage(
                tr("{title} isn't among the results any more.", title=job.title), 6000)

    def _compare(self, jobs):
        items = [self._window.shelf.find(job.folder) for job in jobs]
        self._window.compare_results([item for item in items if item is not None])

    # --- leaving ----------------------------------------------------------------------

    def may_leave(self):
        """Before the window closes.  True if nothing is left to do for the queue."""
        if self.queue.is_empty():
            return True
        answer = self.ask_about_jobs()
        if answer == "stop":
            self.queue.stop_and_wait()
            return True
        self._closing = answer == "finish"
        if self._closing:
            self.queue.pause(False)
        return False

    def ask_about_jobs(self):
        """``finish``, ``stop`` or ``stay``."""
        count = self.queue.is_busy() + len(self.queue.waiting())
        box = QMessageBox(self._window)
        box.setText(tr("A volume is still being made.") if count == 1
                    else tr("{count} volumes are still in the queue.", count=count))
        box.setInformativeText(
            tr("Stopping leaves nothing half-made behind. What is finished stays "
               "under Results."))
        finish = box.addButton(tr("Finish, Then Close"), QMessageBox.AcceptRole)
        stop = box.addButton(tr("Stop and Close"), QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        return {finish: "finish", stop: "stop"}.get(box.clickedButton(), "stay")

    def shut(self):
        self.queue.stop_and_wait()
        self.small.close()
