"""What the keys do in the Lab, whichever of its views has the keyboard."""

import time

from PySide6.QtCore import Qt

from lab.tools import tool_for_key
from ui.lab import actions
from ui.lab.film_view import zoom_time
from utils.language import tr

_PAUSE = 1.0                    # seconds after which arrows begin a new step to undo
_ARROWS = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}

HELP = tr("V T P L A R S B   the tools (Escape puts them back)\n"
          "Space, J, K   play or pause, play backwards, stop\n"
          ", .   one frame back, on\n"
          "[ ]   previous, next cut\n"
          "I O   mark In and Out;  X  no marks;  Shift: go there\n"
          "C   new cut here\n"
          "1–9, 0   the words of the chosen track\n"
          "Shift + letter   put in a group, or take out\n"
          "G   new group from what is chosen\n"
          "Arrows   move what is chosen, else the crosshair;  Shift: ten times\n"
          "Return   look at what is chosen\n"
          "Delete   delete what is chosen\n"
          "+ −   zoom time;  W  the whole film, and back to the part\n"
          "F   the view with the keyboard fills the space\n"
          "Tab   next view")


class Keys:
    """Called with each key event; says whether it did something."""

    def __init__(self, session, page):
        self.session, self.page = session, page
        self.open_item = None           # called with an item id
        self._moved, self._step = 0.0, 0
        self._plain = {
            Qt.Key_Space: page.player.toggle, Qt.Key_J: lambda: page.player.press("reverse"),
            Qt.Key_K: page.player.pause,
            Qt.Key_Comma: lambda: page.player.step(-1),
            Qt.Key_Period: lambda: page.player.step(1),
            Qt.Key_BracketLeft: lambda: page.player.go_to_cut(-1),
            Qt.Key_BracketRight: lambda: page.player.go_to_cut(1),
            Qt.Key_I: lambda: page.player.press("mark_in"),
            Qt.Key_O: lambda: page.player.press("mark_out"),
            Qt.Key_X: lambda: session.set_marks(None),
            Qt.Key_C: lambda: actions.cut_here(session),
            Qt.Key_G: lambda: actions.new_theme(session),
            Qt.Key_F: page.fill_with_focused,
            Qt.Key_W: session.toggle_whole,
            Qt.Key_Plus: lambda: zoom_time(session, 0.5),
            Qt.Key_Equal: lambda: zoom_time(session, 0.5),
            Qt.Key_Minus: lambda: zoom_time(session, 2),
            Qt.Key_Delete: lambda: actions.delete_chosen(session),
            Qt.Key_Backspace: lambda: actions.delete_chosen(session),
            Qt.Key_Escape: self._escape, Qt.Key_Return: self._open, Qt.Key_Enter: self._open}

    def __call__(self, event):
        key, held = event.key(), event.modifiers()
        if held & (Qt.ControlModifier | Qt.MetaModifier):
            return False
        shift = bool(held & Qt.ShiftModifier)
        if key in _ARROWS:
            return self._arrow(*_ARROWS[key], 10 if shift else 1)
        if Qt.Key_0 <= key <= Qt.Key_9 and not shift:
            digit = chr(key)
            if not actions.key_of_track(self.session, digit):
                self.session.message.emit(tr("No word of the chosen track has the key {digit}",
                                             digit=digit))
            return True
        if Qt.Key_A <= key <= Qt.Key_Z:
            if shift:
                if actions.key_of_theme(self.session, chr(key)):
                    return True
                if key in (Qt.Key_I, Qt.Key_O) and self.session.marks:
                    start, end = self.session.marks
                    self.session.go_to(start if key == Qt.Key_I else end - 1)
                else:
                    self.session.message.emit(tr("No group has the letter {chr}", chr=chr(key)))
                return True
            tool = tool_for_key(chr(key))
            if tool is not None:
                self.page.tools.take(tool.name)
                return True
        if key not in self._plain:
            return False
        if event.isAutoRepeat() and key not in (Qt.Key_Comma, Qt.Key_Period):
            return True
        self._plain[key]()
        return True

    def _arrow(self, across, down, times):
        name = self.page.focused()
        view = {"volume": "timeline"}.get(name, name)
        if view == "timeline" and down:
            return False
        if self.session.source is None:
            return True
        now = time.monotonic()
        if now - self._moved > _PAUSE:
            self._step += 1
        self._moved = now
        self.page.player.pause()
        actions.nudge(self.session, across * times, down * times, view,
                      tr("arrows {step}", step=self._step))
        return True

    def _escape(self):
        """One thing after the other: what is drawn, the tool, what is chosen."""
        if self.page.cancel():
            return
        if self.page.tools.current.name != "select":
            self.page.tools.take("select")
        else:
            self.session.select()

    def _open(self):
        if self.session.selection and self.open_item is not None:
            self.open_item(self.session.selection[-1])
