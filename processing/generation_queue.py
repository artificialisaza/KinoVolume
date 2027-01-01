"""Makes one volume after another in the background, while the window stays free."""

import logging
import os
import time
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from models.job import CANCELLED, DONE, FAILED, RUNNING, WAITING
from processing import estimates
from processing.generation import complete, prepare, reason_against, state_for
from utils import unsaved
from utils.captures import clean_name
from utils.language import tr

logger = logging.getLogger(__name__)

_LEAST_FREE = 300_000_000   # bytes: below this nothing is started


class GenerationQueue(QObject):
    """One job at a time: two would compete for memory and the disk.

    It never asks.  A job that can't be done says why, and the next one starts.
    """

    changed = Signal()          # another job, more progress, or another order
    made = Signal(object)       # a job with its result
    emptied = Signal()          # the last job of several has ended

    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs = []
        self.paused = False
        self._held = False
        self._processor = self._state = None
        self._shown = -1
        self._began = 0.0

    # --- looking ----------------------------------------------------------------------

    @property
    def current(self):
        return next((job for job in self.jobs if job.state == RUNNING), None)

    def waiting(self):
        return [job for job in self.jobs if job.state == WAITING]

    def ended(self):
        return [job for job in self.jobs if not job.is_open]

    def is_busy(self):
        return self._processor is not None

    def is_empty(self):
        """Whether nothing runs and nothing waits."""
        return not self.is_busy() and not self.waiting()

    def seconds_left(self):
        """Roughly, from the speed of the running job; None while that isn't known."""
        job = self.current
        passed = time.monotonic() - self._began
        if job is None or not job.done or passed < 2:
            return None
        frames = job.total - job.done + sum(other.frames() for other in self.waiting())
        return frames * passed / job.done

    # --- changing ---------------------------------------------------------------------

    def add(self, jobs, first=False):
        """Put jobs at the end, or before all others that wait."""
        if first:
            place = next((index for index, job in enumerate(self.jobs)
                          if job.state == WAITING), len(self.jobs))
            self.jobs[place:place] = jobs
        else:
            self.jobs += jobs
        self._go_on()

    def remove(self, job):
        """Take a job off the list; a running one is stopped first."""
        if job.state == RUNNING:
            self.stop(job)
        elif job in self.jobs:
            self.jobs.remove(job)
            self.changed.emit()

    def move(self, job, by):
        """Let a waiting job change places with the one before or after it."""
        waiting = self.waiting()
        if job not in waiting:
            return
        other = waiting.index(job) + by
        if 0 <= other < len(waiting):
            a, b = self.jobs.index(job), self.jobs.index(waiting[other])
            self.jobs[a], self.jobs[b] = self.jobs[b], self.jobs[a]
            self.changed.emit()

    def again(self, job):
        """Try one more time what failed or was stopped."""
        if job.state in (FAILED, CANCELLED):
            job.state, job.message, job.done, job.folder = WAITING, "", 0, ""
            self.jobs.remove(job)
            self.jobs.append(job)
            self._go_on()

    def clear_ended(self):
        self.jobs = [job for job in self.jobs if job.is_open]
        self.changed.emit()

    def pause(self, on):
        """Start no other job; the running one is finished."""
        self.paused = on
        self._go_on()

    def hold(self, on):
        """The same, while the window makes a result itself."""
        self._held = on
        self._go_on()

    def stop(self, job=None):
        """Cancel the running job; it leaves nothing behind."""
        if self._processor is not None and job in (None, self.current):
            self._processor.cancel()
            self.changed.emit()

    def stop_all(self):
        self.jobs = [job for job in self.jobs if job.state != WAITING]
        self.stop()
        self.changed.emit()

    def stop_and_wait(self, timeout_ms=10000):
        """End everything before the window closes."""
        self.jobs = [job for job in self.jobs if job.state != WAITING]
        processor = self._processor
        if processor is None:
            return
        for signal in (processor.finished, processor.error, processor.cancelled,
                       processor.progress):
            signal.disconnect()
        processor.cancel()
        processor.wait(timeout_ms)
        self._end(CANCELLED)

    # --- running ----------------------------------------------------------------------

    def _go_on(self):
        while self._processor is None and not self.paused and not self._held:
            job = next(iter(self.waiting()), None)
            if job is None or self._start(job):
                break
        self.changed.emit()

    def _start(self, job):
        """Whether *job* runs now.  If not, it says why."""
        try:
            message = reason_against(job)
            if message:
                raise ValueError(message)
            folder = folder_for(job)
            if estimates.free_bytes(folder) < _LEAST_FREE:
                raise ValueError(tr("The disk is almost full."))
            self._state = state_for(job)
            lacking = estimates.lacks_room(self._state, folder)
            if lacking:
                raise ValueError(tr("It needs about {:.1f} GB, and {:.1f} GB are free.").format(
                    *(size / 1e9 for size in lacking)))
            processor = prepare(self._state, folder, job.unsaved, self)
        except (ValueError, OSError) as error:
            logger.warning("A job of the queue couldn't start: %s", type(error).__name__)
            self._close_state()
            job.state, job.message = FAILED, str(error)
            return False
        job.state, job.folder = RUNNING, folder
        job.done = job.total = 0
        self._processor, self._shown = processor, -1
        self._began = time.monotonic()
        processor.progress.connect(self._on_progress)
        processor.finished.connect(self._on_finished)
        processor.error.connect(self._on_error)
        processor.cancelled.connect(self._on_cancelled)
        processor.start()
        return True

    # Signals of a run arrive in order, and the last one ends it: they belong to the current job.

    def _on_progress(self, done, total):
        job = self.current
        if job is None:
            return
        job.done, job.total = done, total
        if job.percent() != self._shown:
            self._shown = job.percent()
            self.changed.emit()

    def _on_finished(self, result):
        job = self.current
        if job is None:
            return
        if not result:
            self._on_error(tr("Nothing came out."))
            return
        job.result = complete(result, self._state, label=job.label)
        self._end(DONE)
        self.made.emit(job)
        self._after()

    def _on_error(self, message):
        self._end(FAILED, message)
        self._after()

    def _on_cancelled(self):
        self._end(CANCELLED)
        self._after()

    def _after(self):
        self._go_on()
        if self.is_empty():
            self.emptied.emit()

    def _end(self, how, message=""):
        job = self.current
        processor, self._processor = self._processor, None
        if processor is not None:
            processor.wait()  # it only has to close its decoder and files
            processor.deleteLater()
        self._close_state()
        if job is None:
            return
        job.state, job.message = how, message
        if how == DONE:
            return
        if unsaved.is_marked(job.folder):
            unsaved.throw_away(job.folder)  # half of a volume is of no use
        job.folder = ""  # the next job may get the same name

    def _close_state(self):
        state, self._state = self._state, None
        if state is not None:
            state.video_source.close()
            state.deleteLater()


def folder_for(job, now=None):
    """A new path such as ``film_Door_cuboid_20260102_101500`` in the folder for results."""
    parts = [clean_name(job.film.name)[:80], clean_name(job.label)[:40], job.mode.lower(),
             (now or datetime.now()).strftime("%Y%m%d_%H%M%S")]
    name = "_".join(part.strip() for part in parts if part.strip())
    path, number = os.path.join(job.base, name), 2
    while os.path.exists(path):  # jobs can begin in the same second
        path = os.path.join(job.base, f"{name}_{number}")
        number += 1
    return path
