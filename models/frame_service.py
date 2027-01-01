"""Decodes video frames in the background, for looking around and playing.

One worker thread owns its own ``VideoSource``.  The interface asks for a frame
or for playback and gets pictures back through :attr:`FrameService.frame_ready`.
Two rules keep it responsive:

- a newer request replaces an older one that hasn't been served.  A picture
  that was already being decoded is still shown, so a fast drag never freezes;
- at most one picture waits for the interface.  If it is busy, pictures are
  skipped, never queued, so playback keeps its speed.

Frames named with :meth:`FrameService.want` are different: every one of them is
decoded, but only when nothing else is asked for.
"""

import logging
import threading
import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal, Slot

from models.video_source import VideoSource

logger = logging.getLogger(__name__)

FORWARD, REVERSE = 1, -1

_REVERSE_BLOCK = 32                 # frames decoded at once when going back
_REVERSE_BYTES = 512 * 1024 * 1024  # for the block shown and the one before it
_MAX_LAG = 0.5  # seconds; beyond this, playback slows down instead of skipping
_JOIN_SECONDS = 2.0
_MAX_UNREAD = 3  # wanted pictures waiting for the interface; then decoding waits


@dataclass(frozen=True)
class _Show:
    index: int


@dataclass(frozen=True)
class _Play:
    position: int
    low: int
    high: int
    direction: int
    rate: float
    loop: bool


@dataclass(frozen=True)
class _Open:
    path: str | None


@dataclass(frozen=True)
class _Pause:
    pass


class _ReverseReader:
    """Serves frames in falling order from blocks decoded in rising order."""

    def __init__(self, source):
        self._source = source
        frame_bytes = max(1, source.width * source.height * 3)
        self._size = max(2, min(_REVERSE_BLOCK, _REVERSE_BYTES // 2 // frame_bytes))
        self._block = {}
        self._earlier = {}
        self._todo = []

    def get(self, index):
        if index not in self._block and self._covers_earlier(index):
            while self._todo:
                self.prepare()
            self._block, self._earlier = self._earlier, {}
            self._plan_before(min(self._block, default=0))
        if index not in self._block:
            self._block, self._earlier = {}, {}
            for i in range(max(0, index - self._size + 1), index + 1):
                self._block[i] = self._source.get_frame(i)
            self._plan_before(min(self._block))
        frame = self._block[index]
        for used in [i for i in self._block if i > index]:
            del self._block[used]
        return frame

    def prepare(self):
        """Decode one frame of the block before.  False if nothing is left."""
        if not self._todo:
            return False
        index = self._todo.pop(0)
        self._earlier[index] = self._source.get_frame(index)
        return True

    def _covers_earlier(self, index):
        return index in self._earlier or index in self._todo

    def _plan_before(self, first):
        self._todo = list(range(max(0, first - self._size), first))


class _Playback:
    """The state of one run of playback, used only by the worker."""

    def __init__(self, source, order):
        self.order = order
        self.position = min(max(order.position, order.low), order.high)
        self.shown = False
        self._source = source
        self._reverse = _ReverseReader(source) if order.direction == REVERSE else None
        self._rate = max(0.01, order.rate) * (source.fps if source.fps > 0 else 25.0)
        self._start_clock(self.position)
        self.due = self._time_zero

    def _start_clock(self, index):
        self._zero, self._time_zero = index, time.perf_counter()

    def next_frame(self):
        """The frame to show now: ``(index, picture)``, or None at the end."""
        order, now = self.order, time.perf_counter()
        if self.shown and now - self.due > _MAX_LAG:
            # Go on from the next frame, as if it were due just now
            self._start_clock(self.position)
            self._time_zero -= 1 / self._rate
        steps = int((now - self._time_zero) * self._rate + 1e-6)
        target = self._zero + order.direction * steps
        last = order.high if order.direction == FORWARD else order.low
        if (target - last) * order.direction > 0:
            if self.position != last:
                target = last  # always end on the last frame itself
            elif order.loop:
                target = order.low if order.direction == FORWARD else order.high
                self._start_clock(target)
            else:
                return None
        read = self._reverse.get if self._reverse else self._source.get_frame
        picture = read(target)
        self.position = target
        self.shown = True
        done = abs(target - self._zero)
        self.due = self._time_zero + (done + 1) / self._rate
        return target, picture

    def prepare(self):
        return self._reverse is not None and self._reverse.prepare()


class FrameService(QObject):
    """The interface's side of the worker.  Use it from the main thread only."""

    frame_ready = Signal(int, object)  # frame index, RGB array
    stopped = Signal(str)              # playback ended by itself: "end" or "error"
    failed = Signal(int)               # this frame can't be decoded

    wanted_ready = Signal(int, object)  # frame index, RGB array or None

    _arrived = Signal()
    _wanted_arrived = Signal(int, int, object)
    _ended = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._condition = threading.Condition()
        self._order = None    # newest order not yet taken: (generation, order)
        self._opening = None  # a change of video is never replaced by a request
        self._generation = 0
        self._mail = None     # newest picture not yet shown
        self._closed = False
        self._playing = False
        self._scrubbing = False  # the newest order was a request too
        self._wanted = []        # frames to decode when idle, ascending
        self._in_hand = set()    # wanted frames decoded or being decoded
        self._film = 0           # counts changes of video
        self._wanted_arrived.connect(self._deliver_wanted, Qt.QueuedConnection)
        self._arrived.connect(self._deliver, Qt.QueuedConnection)
        self._ended.connect(self._on_ended, Qt.QueuedConnection)
        self._thread = threading.Thread(
            target=self._run, name="FrameService", daemon=True)
        self._thread.start()

    # --- orders (main thread) ---

    def set_video(self, path):
        """Work on another file; ``None`` closes the current one."""
        with self._condition:
            self._opening = _Open(path)
            self._film += 1
            self._wanted, self._in_hand = [], set()
        self._give(_Pause())

    def request(self, index):
        """Show one frame.  Stops playback."""
        with self._condition:
            if self._scrubbing:
                self._order = (self._generation, _Show(int(index)))
                self._condition.notify()
                return
        self._give(_Show(int(index)))
        self._scrubbing = True

    def want(self, indices):
        """Decode exactly these frames when idle; earlier wishes are dropped.

        Each arrives once through :attr:`wanted_ready`.
        """
        with self._condition:
            self._wanted = sorted({int(i) for i in indices} - self._in_hand)
            self._condition.notify()

    def play(self, position, low, high, direction=FORWARD, rate=1.0, loop=False):
        """Play from *position* towards *high* or *low*, both included."""
        self._give(_Play(int(position), int(low), int(high), direction, rate, loop))
        self._playing = True

    def pause(self):
        """Stop where the interface is.  Pictures on their way are dropped."""
        if self._playing:
            self._give(_Pause())

    def is_playing(self):
        return self._playing

    def close(self):
        """End the thread.  Returns whether it ended in time."""
        with self._condition:
            self._closed = True
            self._generation += 1
            self._mail = None
            self._condition.notify()
        self._playing = False
        self._thread.join(_JOIN_SECONDS)
        return not self._thread.is_alive()

    def _give(self, order):
        with self._condition:
            self._generation += 1
            self._order = (self._generation, order)
            self._mail = None
            self._condition.notify()
        self._playing = False
        self._scrubbing = False

    # --- results (main thread) ---

    @Slot()
    def _deliver(self):
        with self._condition:
            mail, self._mail = self._mail, None
        if mail is None or mail[0] != self._generation:
            return
        _, index, picture = mail
        if picture is None:
            self.failed.emit(index)
        else:
            self.frame_ready.emit(index, picture)

    @Slot(int, int, object)
    def _deliver_wanted(self, film, index, picture):
        with self._condition:
            if film != self._film or self._closed:
                return
            self._in_hand.discard(index)
            self._condition.notify()
        self.wanted_ready.emit(index, picture)

    @Slot(int, str)
    def _on_ended(self, generation, reason):
        if generation == self._generation:
            self._playing = False
            self.stopped.emit(reason)

    # --- worker thread ---

    def _post(self, generation, index, picture):
        with self._condition:
            if generation != self._generation or self._closed:
                return
            waiting = self._mail is not None
            self._mail = (generation, index, picture)
        if not waiting:
            self._arrived.emit()

    def _take_order(self, timeout):
        """Wait for an order; ``timeout`` None means as long as it takes."""
        with self._condition:
            if (self._order is None and not self._closed and timeout != 0
                    and not (timeout is None and self._may_serve_wanted())):
                self._condition.wait(timeout)
            opening, self._opening = self._opening, None
            order, self._order = self._order, None
            return opening, order

    def _may_serve_wanted(self):
        return bool(self._wanted) and len(self._in_hand) < _MAX_UNREAD

    def _serve_wanted(self):
        """Decode one wanted frame: the next one ahead, or else the first."""
        source = self._source
        with self._condition:
            if not self._may_serve_wanted() or self._opening is not None:
                return
            here = source.position() if source is not None else 0
            index = next((i for i in self._wanted if i >= here), self._wanted[0])
            self._wanted.remove(index)
            self._in_hand.add(index)
            film = self._film
        picture = None
        try:
            picture = source.get_frame(index) if source is not None else None
        finally:
            self._wanted_arrived.emit(film, index, picture)

    def _run(self):
        self._source, self._playback = None, None
        generation = 0
        while not self._closed:
            try:
                generation = self._work(generation)
            except Exception:
                # One bad frame must not end every later request.
                logger.exception("The frame decoder failed")
                self._playback = None
                self._ended.emit(self._generation, "error")
        if self._source is not None:
            self._source.close()

    def _work(self, generation):
        """One round: wait, then serve an order or show the next frame."""
        playback = self._playback
        timeout = None
        if playback is not None:
            timeout = max(0.0, playback.due - time.perf_counter())
            if timeout > 0.002 and playback.prepare():
                timeout = 0  # used the pause to decode ahead
        opening, order = self._take_order(timeout)
        if opening is not None:
            self._playback = None
            self._source = self._reopen(self._source, opening.path)
        if order is None:
            if self._playback is not None and time.perf_counter() >= self._playback.due:
                self._playback = self._advance(self._playback, generation)
            elif self._playback is None:
                self._serve_wanted()
            return generation
        generation, order = order
        self._playback = None
        source = self._source
        if isinstance(order, _Play):
            if source is None:
                self._ended.emit(generation, "error")
            else:
                self._playback = _Playback(source, order)
        elif isinstance(order, _Show) and source is not None:
            self._post(generation, order.index, source.get_frame(order.index))
        return generation

    def _advance(self, playback, generation):
        shown = playback.next_frame()
        if shown is None:
            self._ended.emit(generation, "end")
            return None
        index, picture = shown
        if picture is None:
            # The file is shorter than it says, or damaged here.
            logger.warning("Frame %d can't be decoded; playback stopped", index)
            self._ended.emit(generation, "error")
            return None
        self._post(generation, index, picture)
        return playback

    @staticmethod
    def _reopen(source, path):
        if source is not None:
            source.close()
        if path is None:
            return None
        try:
            return VideoSource(path)
        except ValueError:
            logger.exception("The frame decoder can't open the video")
            return None
