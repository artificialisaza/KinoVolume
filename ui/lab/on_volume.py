"""What one can do on a volume besides turning it: mark a stretch and put a word on it."""

import math

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtWidgets import QMenu, QToolButton

from lab import coding
from ui import icons
from ui.lab.boxes import plane_under
from utils.language import tr

FIT = "Fit"
LOOKS = ((FIT, tr("Fit")), ("Angle", tr("Angle")), ("Front (x, y)", tr("Front (x, y)")),
         ("Side (time, y)", tr("Side (time, y)")), ("Top (time, x)", tr("Top (time, x)")))
WORD = "application/x-kinovolume-word"      # a word that is dragged: its id


def word_in(event):
    data = event.mimeData()
    return bytes(data.data(WORD)).decode() if data.hasFormat(WORD) else ""


class WordTarget:
    """Mixin for a widget on which words can be dropped.

    It needs a ``session`` and :meth:`stretch_under`.  ``ghost`` is what a word that is being
    dragged would become, ``(word id, (source id, start, end))``, to be drawn.
    """

    ghost = None

    def stretch_under(self, word_id, place):
        """Where the word would go: ``(source id, start, end)`` or None."""
        raise NotImplementedError

    def dragEnterEvent(self, event):
        if word_in(event):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        word = word_in(event)
        span = self.stretch_under(word, event.position()) if word else None
        self.ghost = (word, span) if span else None
        self.update()
        event.setAccepted(span is not None)

    def dragLeaveEvent(self, _event):
        self.ghost = None
        self.update()

    def dropEvent(self, event):
        word, self.ghost = word_in(event), None
        span = self.stretch_under(word, event.position()) if word else None
        if span is not None:
            put_word(self.session, word, span)
            event.acceptProposedAction()
        self.update()


def put_word(session, word_id, span):
    """Make a section with this word and choose it."""
    made = session.attempt(coding.code_spans, session.history,
                           session.project.track_of(word_id).id, [span], word_id)
    if made:
        if span[0] != session.source_id:
            session.show_film(span[0])
        session.select(*(item.id for item in made))
    return made


class Marker:
    """Marks a stretch by dragging along the film.  A ``grabber`` for the navigation.

    The canvas has ``volume_at(place)``, which gives ``(source id, block, planes)`` or None.
    """

    def __init__(self, canvas, tools):
        self._canvas, self._tools = canvas, tools
        self._held = None               # source id, block, axis, position and first frame

    def _at(self, x, y):
        """What a press here would take; None where no time can be read off."""
        found = self._canvas.volume_at(QPointF(x, y))
        plane = plane_under(found[1], found[2], QPointF(x, y)) if found else None
        if plane is None or plane[0] == "t":
            return None
        return (*found[:2], *plane[:2])

    def hover(self, x, y, _viewport):
        return Qt.SplitHCursor if self._tools.marking and self._at(x, y) else None

    def grab(self, x, y, _viewport):
        found = self._at(x, y) if self._tools.marking else None
        if found is None:
            return False
        source_id, block, axis, at = found
        self._held = source_id, block, axis, at, self._frame(block, axis, at, x, y)
        return True

    @staticmethod
    def _frame(block, axis, at, x, y):
        frame = math.floor(block.locate(axis, at, QPointF(x, y), beyond=True)[0])
        return min(max(frame, block.span[0]), block.span[1] - 1)

    def drag(self, x, y):
        source_id, block, axis, at, first = self._held
        last, session = self._frame(block, axis, at, x, y), self._canvas.session
        if last != first or session.marks:
            if source_id != session.source_id:
                session.show_film(source_id)
            session.set_marks((min(first, last), max(first, last) + 1))

    def release(self):
        self._held = None


class LookFrom(QToolButton):
    """A menu with the fixed sides from which a volume can be seen."""

    wanted = Signal(str)                # a name from ``boxes.VIEWS``, or :data:`FIT`

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("viewTool")
        self.setText(tr("Look From"))
        self.setAccessibleName(tr("Look From"))
        self.setToolTip(tr("Look at the volume from a fixed side.\n"
                           "Fit: as near as possible with everything in sight"))
        icons.put(self, "views", 17)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        menu = QMenu(self)
        for name, title in LOOKS:
            menu.addAction(title, lambda name=name: self.wanted.emit(name))
        self.setMenu(menu)
        self.setPopupMode(QToolButton.InstantPopup)


class MarkingButton(QToolButton):
    """The switch for the marker; all volumes share it."""

    def __init__(self, tools, parent=None):
        super().__init__(parent)
        self.setObjectName("viewTool")
        self.setText(tr("Mark Time"))
        self.setAccessibleName(tr("Mark Time"))
        icons.put(self, "marks", 17)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setCheckable(True)
        self.setToolTip(tr("On: drag along the film in a volume to mark a stretch, then give it a "
                           "word.\nOff: dragging turns the volume"))
        self._tools = tools
        self.toggled.connect(tools.set_marking)
        tools.changed.connect(self._show_state)

    def _show_state(self):
        self.setChecked(self._tools.marking)
