"""Number box for a frame, which also accepts a time."""

import re

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QSpinBox

_MAX_INT = 2**31 - 1


def parse_frame(text: str, fps: float) -> int | None:
    """Read a frame number, ``HH:MM:SS`` or ``HH:MM:SS:FF``.  None if neither.

    ``FF`` counts frames within the second.
    """
    text = text.strip()
    if re.fullmatch(r"\d+", text):
        return min(int(text), _MAX_INT)
    match = re.fullmatch(r"(\d+):([0-5]?\d):([0-5]?\d)(?::(\d+))?", text)
    if not match:
        return None
    hours, minutes, seconds, frames = (int(part or 0) for part in match.groups())
    if frames >= max(1, round(fps)):
        return None
    total = round((hours * 3600 + minutes * 60 + seconds) * fps) + frames
    return min(total, _MAX_INT)


class FrameSpinBox(QSpinBox):
    """A box for one frame index of a video.

    A normal number box silently refuses digits beyond its maximum, so typing
    99999 for a 3000-frame video became 9999.  This one accepts the entry, uses
    the last frame, and remembers that it did (see :meth:`take_overflow`).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fps = 30.0
        self._overflow = False
        self.setRange(0, 0)
        self.setKeyboardTracking(False)

    def set_limits(self, last_frame: int, fps: float):
        """Use the length and speed of a video."""
        self._fps = fps
        self._overflow = False
        self.setRange(0, last_frame)

    def take_overflow(self) -> bool:
        """Whether the last entry was beyond the last frame.  Resets."""
        overflow, self._overflow = self._overflow, False
        return overflow

    def validate(self, text, position):
        if parse_frame(text, self._fps) is not None:
            return QValidator.State.Acceptable, text, position
        if re.fullmatch(r"[\d:\s]*", text):
            return QValidator.State.Intermediate, text, position
        return QValidator.State.Invalid, text, position

    def valueFromText(self, text):
        frame = parse_frame(text, self._fps)
        if frame is None:
            return self.value()
        if frame > self.maximum():
            self._overflow = True
            return self.maximum()
        return frame
