"""Runs exports one after another in the background."""

import logging
import os
import time

from PySide6.QtCore import QObject, QThread, Signal

from export.export_result import Cancelled

logger = logging.getLogger(__name__)

_REPORT_EVERY = 0.05  # seconds
_REST = 0.001


class ExportJob(QThread):
    """One export.

    *work* is called in the thread with a ``progress`` function and returns
    what :attr:`saved` hands over.  It gets plain data only, never widgets.
    """

    progress = Signal(int)     # percent
    saved = Signal(object)     # what the work returned
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, label, work, parent=None, folder=""):
        super().__init__(parent)
        self.label = label
        self.folder = os.path.abspath(folder) if folder else ""  # of the result it reads
        self._work = work
        self._stop = False
        self._percent = -1
        self._reported = -_REPORT_EVERY

    def cancel(self):
        """Stop at the next step; nothing half-written stays behind."""
        self._stop = True

    def _report(self, done, total):
        if self._stop:
            raise Cancelled
        percent = 100 * done // max(1, total)
        now = time.monotonic()
        if now - self._reported < _REPORT_EVERY and percent < 100:
            return
        self._reported = now
        if percent != self._percent:
            self._percent = percent
            self.progress.emit(percent)
        # Emitting lets go of Python's lock and takes it back at once, which
        # can leave the interface waiting for seconds.  Really step aside.
        time.sleep(_REST)

    def run(self):
        try:
            self._report(0, 1)
            value = self._work(progress=self._report)
        except Cancelled:
            self.cancelled.emit()
        except Exception as error:
            logger.exception("%s export failed", self.label)
            self.failed.emit(str(error) or type(error).__name__)
        else:
            self.saved.emit(value)
        finally:
            self._work = None  # it holds pictures


class ExportQueue(QObject):
    """One job at a time: two would compete for memory and the same files."""

    changed = Signal()  # another job, more progress, or nothing left

    def __init__(self, parent=None):
        super().__init__(parent)
        self._waiting = []
        self.current = None
        self.percent = 0

    def add(self, label, work, saved=None, failed=None, folder=""):
        """Queue an export; *saved* and *failed* are called in this thread.

        *folder* is that of the result, so that it isn't taken away meanwhile.
        """
        job = ExportJob(label, work, self, folder)
        job.progress.connect(self._on_progress)
        if saved is not None:
            job.saved.connect(saved)
        if failed is not None:
            job.failed.connect(failed)
        job.finished.connect(self._on_job_over)  # QThread's own signal
        self._waiting.append(job)
        self._start_next()
        return job

    def is_busy(self):
        return self.current is not None

    def waiting(self):
        """How many jobs come after the current one."""
        return len(self._waiting)

    def is_busy_with(self, folder):
        """Whether an export that reads the result in *folder* runs or waits."""
        folder = os.path.abspath(folder)
        return any(job.folder == folder for job in [self.current, *self._waiting] if job)

    def drop(self, folder):
        """Cancel the exports of the result in *folder* and return when none runs."""
        folder = os.path.abspath(folder)
        for job in [job for job in self._waiting if job.folder == folder]:
            self._waiting.remove(job)
            job.deleteLater()
        job = self.current
        if job is not None and job.folder == folder:
            job.finished.disconnect(self._on_job_over)
            job.cancel()
            job.wait()
            self._on_job_over()

    def cancel_current(self):
        if self.current is not None:
            self.current.cancel()
            self.changed.emit()

    def cancel_all(self):
        for job in self._waiting:
            job.deleteLater()
        self._waiting = []
        self.cancel_current()

    def stop_and_wait(self):
        """Cancel everything and return when the running job has ended."""
        job = self.current
        self.cancel_all()
        if job is not None:
            job.finished.disconnect(self._on_job_over)
            job.wait()
            self._on_job_over()

    def _start_next(self):
        if self.current is None and self._waiting:
            self.current = self._waiting.pop(0)
            self.percent = 0
            self.current.start()
        self.changed.emit()

    def _on_progress(self, percent):
        self.percent = percent
        self.changed.emit()

    def _on_job_over(self):
        job, self.current = self.current, None
        if job is not None:
            job.wait()
            job.deleteLater()
        self._start_next()
