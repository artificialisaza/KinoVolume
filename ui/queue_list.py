"""The button that says how far the queue is, and the list of its volumes."""

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QVBoxLayout,
)

from models.job import CANCELLED, DONE, FAILED, RUNNING, WAITING
from ui.results_list import POPUP_STYLE
from ui.widgets.allow import allow
from ui.widgets.popup_button import PopupButton
from utils.language import counted, tr

_ROW = 44
_MOST_ROWS = 9
_COLORS = {RUNNING: "#ffffff", WAITING: "#c8c8c8", DONE: "#8c8c8c", FAILED: "#e08080",
           CANCELLED: "#8c8c8c"}


def rough_time(seconds):
    """A time to wait, no more exact than it's known."""
    minutes = round(seconds / 60)
    if minutes < 1:
        return tr("less than a minute left")
    if minutes < 60:
        return tr("about {minutes} min left", minutes=minutes)
    return tr("about {value} h {value2:02d} min left", value=minutes // 60,
              value2=5 * round(minutes % 60 / 5))


def describe(job):
    """The two lines about a job."""
    count = job.frames()
    frames = counted(count, "1 frame", "{n:,} frames")
    marks = job.recipe["range"]
    stretch = f"{marks['start']}–{marks['end']}, {frames}"
    details = {
        WAITING: tr("waits · {stretch}", stretch=stretch),
        RUNNING: f"{job.percent()} % · {stretch}",
        DONE: tr("made · {frames}", frames=frames),
        FAILED: tr("not made"),
        CANCELLED: "stopped",
    }[job.state]
    if job.message:
        details += f" · {job.message}"
    return f"{job.title}\n{details}"


class QueueButton(PopupButton):
    """Shown while there is something in the queue.  The queue does what is asked for."""

    chosen = Signal(object)         # a finished job, to be shown
    compare_wanted = Signal(list)   # finished jobs, to be put on a sheet

    def __init__(self, queue, parent=None):
        super().__init__(parent)
        self._queue = queue
        self.setToolTip(tr("Volumes that are made one after another in the background"))

        self.popup = QFrame(self, Qt.Popup | Qt.FramelessWindowHint)
        self.popup.setObjectName("resultsPopup")
        self.popup.setStyleSheet(POPUP_STYLE)
        self.popup.setFixedWidth(560)
        layout = QVBoxLayout(self.popup)
        layout.setContentsMargins(10, 10, 10, 10)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.list = QListWidget()
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(self._on_clicked)
        self.list.currentRowChanged.connect(self._refresh_buttons)
        layout.addWidget(self.hint)
        layout.addWidget(self.list)

        self.up_btn = self._button(tr("Earlier"), lambda job: queue.move(job, -1))
        self.down_btn = self._button(tr("Later"), lambda job: queue.move(job, 1))
        self.again_btn = self._button(tr("Try Again"), queue.again)
        self.remove_btn = self._button(tr("Remove"), queue.remove)
        self.pause_btn = QPushButton(tr("Pause"))
        self.pause_btn.setCheckable(True)
        self.pause_btn.setToolTip(tr("Finish the one that is being made and start no other"))
        self.pause_btn.toggled.connect(queue.pause)
        self.stop_btn = QPushButton(tr("Stop All"))
        self.stop_btn.setToolTip(tr("What is finished already stays"))
        self.stop_btn.clicked.connect(queue.stop_all)
        self.clear_btn = QPushButton(tr("Clear Finished"))
        self.clear_btn.setToolTip(tr("Only the list gets shorter. The results stay under Results"))
        self.clear_btn.clicked.connect(queue.clear_ended)
        self.compare_btn = QPushButton(tr("Compare on a Sheet…"))
        self.compare_btn.setToolTip(tr("Put the pictures of the finished ones on one page"))
        self.compare_btn.clicked.connect(self._compare)
        for buttons in ((self.up_btn, self.down_btn, self.again_btn, self.remove_btn),
                        (self.pause_btn, self.stop_btn, self.clear_btn, self.compare_btn)):
            row = QHBoxLayout()
            for button in buttons:
                row.addWidget(button)
            layout.addLayout(row)

        self.clicked.connect(self.open)
        queue.changed.connect(self._refresh)
        self._refresh()

    def _button(self, text, action):
        button = QPushButton(text)

        def act():
            job = self.selected()
            if job is not None:
                action(job)
        button.clicked.connect(act)
        return button

    def selected(self):
        row = self.list.currentItem()
        return row.data(Qt.UserRole) if row is not None else None

    def open(self):
        """Show the list under the button, inside the screen."""
        self._refresh_list()
        self.popup.adjustSize()
        corner = self.mapToGlobal(QPoint(self.width() - self.popup.width(), self.height() + 4))
        corner.setX(max(self.screen().availableGeometry().left() + 4, corner.x()))
        self.popup.move(corner)
        self.popup.show()
        self.list.setFocus()

    def _on_clicked(self, row):
        job = row.data(Qt.UserRole)
        if job.state == DONE:
            self.popup.hide()
            self.chosen.emit(job)

    def _compare(self):
        self.popup.hide()
        self.compare_wanted.emit(self._made())

    def _made(self):
        return [job for job in self._queue.jobs if job.state == DONE]

    def _refresh(self):
        queue = self._queue
        jobs, current, waiting = queue.jobs, queue.current, len(queue.waiting())
        self.setVisible(bool(jobs))
        made, failed = len(self._made()), sum(job.state == FAILED for job in jobs)
        if current is not None:
            text = tr("Queue: {value} of {value2}, {percent} %", value=made + failed + 1,
                      value2=made + failed + 1 + waiting, percent=current.percent())
        elif waiting:
            text = tr("Queue: {waiting} waiting", waiting=waiting)
        else:
            text = tr("Queue: {made} made", made=made) + (
                tr(", {failed} not", failed=failed) if failed else "")
        self.setText(text)
        if self.popup.isVisible():
            self._refresh_list()

    def _refresh_list(self):
        queue = self._queue
        self.hint.setText(self._hint())
        self._fill(queue.jobs)
        self.pause_btn.blockSignals(True)
        self.pause_btn.setChecked(queue.paused)
        self.pause_btn.blockSignals(False)
        self.pause_btn.setText(tr("Go On") if queue.paused else tr("Pause"))
        allow(self.pause_btn, queue.paused or not queue.is_empty(), tr("Nothing is waiting"))
        allow(self.stop_btn, not queue.is_empty(), tr("Nothing is waiting"))
        allow(self.clear_btn, queue.ended(), tr("Nothing is finished yet"))
        allow(self.compare_btn, self._made(), tr("Nothing is finished yet"))
        self._refresh_buttons()

    def _hint(self):
        queue = self._queue
        left = queue.seconds_left()
        parts = []
        if queue.paused:
            parts.append(tr("Paused. The one that is being made is finished.") if queue.is_busy()
                         else tr("Paused."))
        elif queue.is_empty():
            parts.append(tr("All done. Click one to see it."))
        elif left is not None:
            parts.append(f"{rough_time(left).capitalize()}.")
        else:
            parts.append(tr("Made one after another. You can go on working."))
        return " ".join(parts)

    def _fill(self, jobs):
        """Change the rows that are there; a new list would lose the place while scrolling."""
        rows = [self.list.item(index) for index in range(self.list.count())]
        if [row.data(Qt.UserRole) for row in rows] != jobs:
            chosen = self.selected()
            self.list.blockSignals(True)
            self.list.clear()
            for job in jobs:
                row = QListWidgetItem()
                row.setData(Qt.UserRole, job)
                row.setSizeHint(QSize(0, _ROW))
                self.list.addItem(row)
            if chosen in jobs:
                self.list.setCurrentRow(jobs.index(chosen))
            elif self._queue.current in jobs:
                self.list.scrollToItem(self.list.item(jobs.index(self._queue.current)))
            self.list.blockSignals(False)
            self.list.setFixedHeight(_ROW * max(1, min(_MOST_ROWS, len(jobs))) + 6)
        for index, job in enumerate(jobs):
            row = self.list.item(index)
            text = describe(job)
            if row.text() != text:
                row.setText(text)
                row.setToolTip(text)
                row.setForeground(QColor(_COLORS[job.state]))

    def _refresh_buttons(self, *_):
        job, waiting = self.selected(), self._queue.waiting()
        place = waiting.index(job) if job in waiting else None
        moves = (tr("Choose one of the list first") if job is None
                 else tr("Only what is waiting can be moved") if place is None else "")
        allow(self.up_btn, place, moves or tr("It is the next one already"))
        allow(self.down_btn, place is not None and place < len(waiting) - 1,
              moves or tr("It is the last one already"))
        allow(self.again_btn, job is not None and job.state in (FAILED, CANCELLED),
              tr("Only what failed or was stopped can be made again"))
        allow(self.remove_btn, job is not None, tr("Choose one of the list first"))
        self.remove_btn.setText(
            tr("Stop") if job is not None and job.state == RUNNING else tr("Remove"))
