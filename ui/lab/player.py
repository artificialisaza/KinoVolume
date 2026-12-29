"""Playing and stepping in the Lab: one decoder, one set of buttons, one cursor."""

from PySide6.QtCore import QObject, QTimer, Signal

from lab.units import clock, timecode
from models.frame_service import FORWARD, REVERSE, FrameService
from ui.lab import style
from ui.widgets.film_sound import FilmSound
from ui.widgets.transport_bar import SPEEDS, TransportBar
from utils.language import tr

_SLICES_AFTER_MS = 200          # the crosshair or the window has been still so long


class LabPlayer(QObject):
    """Shows the frame at the cursor and moves the cursor while playing."""

    picture_changed = Signal()

    def __init__(self, session, slices, parent=None):
        super().__init__(parent)
        self.session, self.slices = session, slices
        self.service = FrameService(self)
        self.bar = TransportBar()
        self.sound = FilmSound(self.bar, "lab", self)
        self.sound.silent.connect(session.message)
        self.bar.readout.setFont(style.digits(12))
        self.bar.layout().setContentsMargins(6, 0, 0, 0)    # as the row above the timeline
        self._direction = 0
        self._arriving = False
        self._path = None
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(_SLICES_AFTER_MS)
        self._wait.timeout.connect(self.read_slices)
        self.service.frame_ready.connect(self._arrived)
        self.service.stopped.connect(lambda _: self._set_direction(0))
        self.service.failed.connect(
            lambda frame: session.message.emit(tr("Frame {frame} can't be read", frame=frame)))
        session.film_changed.connect(self._open)
        session.cursor.moved.connect(self._on_cursor)
        session.window_changed.connect(self._wait.start)
        slices.changed.connect(self._on_slices)
        self.bar.pressed.connect(self.press)
        self.bar.speed_changed.connect(lambda _: self._restart())
        self.bar.loop_changed.connect(lambda _: self._restart())
        self._open()

    # -- the picture ------------------------------------------------------------------

    def _open(self):
        self.pause()
        self._path = self.session.file_of(self.session.source_id)
        self.session.shown = None
        self.service.set_video(self._path)
        self.sound.set_film(self._path, self.session.source.fps if self._path else 0)
        self._on_cursor()
        self.read_slices()
        self.picture_changed.emit()

    def picture(self):
        """The frame at the cursor, or a small one until it is there."""
        shown, cursor = self.session.shown, self.session.cursor
        if shown is not None and shown[:2] == (self.session.source_id, cursor.frame):
            return shown[2]
        volume = self.slices.volume
        if volume is not None and self._path:
            start, end = volume.window.start, volume.window.end
            small = volume.nearest(cursor.frame) if start <= cursor.frame < end else None
            if small is not None:
                return small
        return shown[2] if shown is not None and shown[0] == self.session.source_id else None

    def _arrived(self, frame, picture):
        self.session.shown = (self.session.source_id, frame, picture)
        if self._direction:
            self.sound.follow(frame)
            self._arriving = True
            try:
                self.session.go_to(frame)
            finally:
                self._arriving = False
        self.picture_changed.emit()

    def _on_cursor(self):
        cursor, source = self.session.cursor, self.session.source
        if source is not None:
            self.bar.readout.setText(tr("{timecode}  {clock}  frame {frame}",
                                        timecode=timecode(cursor.frame, source.fps),
                                        clock=clock(cursor.frame, source.fps), frame=cursor.frame))
        else:
            self.bar.readout.setText("")
        if self._arriving:
            return
        if self._direction:
            self.pause()
        shown = self.session.shown
        if self._path and (shown is None or shown[1] != cursor.frame):
            self.service.request(cursor.frame)
        slices = self.slices.slices
        if slices is not None and (slices.x, slices.y) != (cursor.x, cursor.y):
            self._wait.start()
        self.picture_changed.emit()

    def _on_slices(self):
        shown = self.session.shown
        if shown is None or shown[1] != self.session.cursor.frame:
            self.picture_changed.emit()

    def read_slices(self):
        """Cut the film open at the crosshair, for the time that is shown."""
        self._wait.stop()
        source, cursor = self.session.source, self.session.cursor
        if source is None or self._path is None:
            self.slices.show(None, None, None, 0, 0)
        else:
            self.slices.show(self._path, (source.width, source.height), self.session.window,
                             cursor.x, cursor.y)

    # -- moving -----------------------------------------------------------------------

    def is_playing(self):
        return self._direction != 0

    def _range(self):
        count = self.session.source.frame_count
        if self.bar.loop() and self.session.marks:
            return self.session.marks[0], self.session.marks[1] - 1
        return 0, count - 1

    def play(self, direction=FORWARD):
        if self._path is None or self.session.source is None:
            return
        low, high = self._range()
        position = self.session.cursor.frame
        first, last = (low, high) if direction == FORWARD else (high, low)
        if not low <= position <= high or position == last:
            position = first
        self._set_direction(direction)
        self.service.play(position, low, high, direction, self.bar.speed(), self.bar.loop())
        self.sound.play(position, self.bar.speed(), direction == FORWARD)

    def toggle(self):
        if self._direction:
            self.pause()
        else:
            self.play()

    def pause(self):
        self.service.pause()
        self._set_direction(0)

    def step(self, frames):
        self.pause()
        self.session.go_to(self.session.cursor.frame + frames)

    def go_to_cut(self, direction):
        """The next cut in a direction, among the known ones."""
        self.pause()
        cuts, here = self.session.cut_frames(), self.session.cursor.frame
        ahead = [cut for cut in cuts if (cut - here) * direction > 0]
        if ahead:
            self.session.go_to(min(ahead) if direction > 0 else max(ahead))
        else:
            self.session.message.emit(tr("No cut is known there") if cuts
                                      else tr("No cuts are known yet. Analyse the film first"))

    def press(self, name):
        """What a button of the bar does."""
        marks = self.session.marks
        actions = {
            "previous_cut": lambda: self.go_to_cut(-1), "next_cut": lambda: self.go_to_cut(1),
            "previous": lambda: self.step(-1), "next": lambda: self.step(1),
            "play": self.toggle,
            "reverse": lambda: self.pause() if self._direction < 0 else self.play(REVERSE),
            "mark_in": lambda: self.session.mark("in"),
            "mark_out": lambda: self.session.mark("out"),
            "go_in": lambda: self.session.go_to(marks[0] if marks else 0),
            "go_out": lambda: self.session.go_to(marks[1] - 1 if marks else
                                                 self.session.source.frame_count - 1)}
        if self.session.source is not None:
            actions[name]()

    def faster(self, by):
        place = min(max(SPEEDS.index(self.bar.speed()) + by, 0), len(SPEEDS) - 1)
        self.bar.set_speed(SPEEDS[place])

    def _restart(self):
        if self._direction:
            self.play(self._direction)

    def _set_direction(self, direction):
        self._direction = direction
        if not direction:
            self.sound.pause()
        self.bar.set_playing(direction)

    def close(self):
        """End the threads.  Returns whether they ended in time."""
        self._wait.stop()
        self.sound.close()
        ended = self.service.close()
        return self.slices.close() and ended
