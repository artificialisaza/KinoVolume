"""Moves a scan through a volume: playing, stepping and jumping.

The position comes from the clock, not from counting ticks, so a slow scene shows
fewer steps of the same movement.
"""

import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from ui.preview.scan_model import BOUNCE, Journey

_TICK_MS = 16
_SECONDS = 6.0           # to cross a volume, unless told otherwise
_SHORTEST, _LONGEST = 0.05, 3600.0


class ScanPlayer(QObject):
    """Where the scan is.  Positions run from 0 to *n* - 1."""

    moved = Signal()            # the position is another one
    playing_changed = Signal()  # started, stopped or turned round

    def __init__(self, parent=None, clock=time.perf_counter):
        super().__init__(parent)
        self._clock = clock
        self.position = 0.0
        self.n = 1
        self.seconds = _SECONDS  # to cross the volume once
        self.repeat = BOUNCE
        self.backwards = False
        self._began = 0.0        # when the running journey started
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self.tick)

    # --- what the journey is like ----------------------------------------------

    def journey(self):
        return Journey(self.n, self.speed(), self.repeat, self.backwards)

    def speed(self):
        """Planes per second."""
        return max(1, self.n - 1) / self.seconds

    def set_speed(self, speed):
        """Goes on from the same place, on the same way."""
        seconds = min(_LONGEST, max(_SHORTEST, max(1, self.n - 1) / speed))
        now = self._clock()
        self._began = now - (now - self._began) * seconds / self.seconds
        self.seconds = seconds

    def set_repeat(self, repeat):
        self.repeat = repeat
        self._start_from(self.position)

    def set_count(self, n):
        """Another number of planes: the same part of the volume, the same time."""
        n = max(1, n)
        if n == self.n:
            return False
        self.position *= (n - 1) / max(1, self.n - 1)
        self.n = n
        return True

    # --- moving ------------------------------------------------------------------

    def is_playing(self):
        return self._timer.isActive()

    def play(self, backwards=False):
        self.backwards = backwards
        if self.n < 2:
            return
        journey = self.journey()
        end = 0 if backwards else self.n - 1
        self._start_from(journey.position(0) if self.position == end else self.position)
        self._timer.start()
        self.playing_changed.emit()

    def pause(self):
        if self._timer.isActive():
            self._timer.stop()
            self.playing_changed.emit()

    def toggle(self):
        self.pause() if self.is_playing() else self.play()

    def go_to(self, position):
        """Jump there and stay."""
        self.pause()
        self._move(min(max(float(position), 0.0), self.n - 1))

    def step(self, planes):
        """To a whole plane, *planes* further."""
        self.go_to(round(self.position) + planes)

    def set_time(self, seconds):
        """Be where a journey from the start is after *seconds*, and stay.

        The same moment always gives the same position, whatever came before.
        """
        self.pause()
        self._move(self.journey().position(seconds))

    def tick(self):
        seconds = self._clock() - self._began
        journey = self.journey()
        self._move(journey.position(seconds))
        if journey.is_over(seconds):
            self.pause()

    def _start_from(self, position):
        self._began = self._clock() - self.journey().time_of(position)

    def _move(self, position):
        if position != self.position:
            self.position = position
            self.moved.emit()
