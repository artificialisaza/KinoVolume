"""Undo and redo for settings.  A step is what the user would call one change."""

from PySide6.QtCore import QObject, QTimer, Signal

from models import recipe
from utils.language import tr

_PAUSE_MS = 600  # a pause this long ends a change: typing "250" isn't three
_MOST = 200


class SettingsHistory(QObject):
    """Watches a :class:`~models.project_state.ProjectState`; call :meth:`note` on every change."""

    changed = Signal()

    def __init__(self, state, still_busy=lambda: False, parent=None):
        super().__init__(parent)
        self._state = state
        self._still_busy = still_busy  # whether a mouse button is down, for drags
        self._steps = []               # recipes, oldest first
        self._at = -1                  # the one that is in use
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_PAUSE_MS)
        self._timer.timeout.connect(self._on_pause)
        self.begin()

    def begin(self):
        """Start again from what is there now, for a new film."""
        self._timer.stop()
        self._steps, self._at = [recipe.take(self._state)], 0
        self.changed.emit()

    def note(self, *_):
        """Something may have changed; it becomes a step after a pause."""
        self._timer.start()

    def commit(self):
        """Make a step of what has changed, now."""
        self._timer.stop()
        now = recipe.take(self._state)
        if now == self._steps[self._at]:
            return
        if not recipe.changes(self._steps[self._at], now):
            self._steps[self._at] = now
            return
        self._steps = (self._steps[:self._at + 1] + [now])[-_MOST:]
        self._at = len(self._steps) - 1
        self.changed.emit()

    def _on_pause(self):
        if self._still_busy():
            self._timer.start()
        else:
            self.commit()

    def undo(self):
        """The recipe to go back to, or None."""
        self.commit()
        return self._go(-1)

    def redo(self):
        self.commit()
        return self._go(1)

    def _go(self, way):
        if not 0 <= self._at + way < len(self._steps):
            return None
        self._at += way
        self.changed.emit()
        return self._steps[self._at]

    def undo_text(self):
        """What undo would take back; empty if there is nothing."""
        return self._text(self._at - 1, self._at)

    def redo_text(self):
        return self._text(self._at, self._at + 1)

    def _text(self, first, second):
        if first < 0 or second >= len(self._steps):
            return ""
        said = recipe.changes(self._steps[first], self._steps[second])
        return said[0] if len(said) == 1 else tr("{said} and more", said=said[0])
