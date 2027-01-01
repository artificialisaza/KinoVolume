"""A ring around the control that the Tab key went to.

After a click nobody needs it: the pointer is there already.  Who works with the keyboard has to
see where they are, on every kind of control, so this is one ring for all of them.
"""

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QMenu, QWidget

_COLOR = QColor("#e0e0e0")
_TABS = Qt.Key_Tab, Qt.Key_Backtab
_ARROWS = Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down


def came_by_key(widget):
    """Whether the keyboard brought the focus to *widget*."""
    rings = QApplication.instance().findChild(FocusRings)
    return rings is not None and rings.around is widget


def one_stop(group):
    """Tab goes to the chosen button of *group*, and arrows from there to the others."""
    def follow(*_):
        for button in group.buttons():
            button.setFocusPolicy(Qt.TabFocus if button.isChecked() else Qt.NoFocus)
    group.idToggled.connect(follow)
    follow()


class FocusRings(QObject):
    """One for the whole program; only the control with the focus is watched."""

    def __init__(self, app):
        super().__init__(app)
        self.around = None              # the control that has the ring
        self._ring = None
        self._tab = False               # the Tab key is being handled
        self._watched = app.focusWidget()
        if self._watched is not None:
            self._watched.installEventFilter(self)
        app.focusChanged.connect(self._on_focus)

    @classmethod
    def begin(cls):
        app = QApplication.instance()
        return app.findChild(cls) or cls(app)

    def _on_focus(self, _old, new):
        tab, self._tab = self._tab, False
        if new is self._watched:
            return
        if self._watched is not None:
            try:
                self._watched.removeEventFilter(self)
                if self._ring is not None:
                    self._ring.deleteLater()
            except RuntimeError:        # it went, and the ring with it
                pass
        self._watched, self.around, self._ring = new, None, None
        if new is None:
            return
        new.installEventFilter(self)
        if tab and not isinstance(new, QMenu) and not new.isWindow():
            self.around, self._ring = new, _Ring(new)

    def eventFilter(self, widget, event):
        kind = event.type()
        if kind == QEvent.KeyPress and (event.key() in _TABS or (
                widget is self.around and event.key() in _ARROWS)):     # in a group of buttons
            self._tab = True
            QTimer.singleShot(0, self._forget)      # a text that takes the tab keeps the focus
        elif kind == QEvent.Resize and self._ring is not None and widget is self.around:
            self._ring.resize(event.size())
        return False

    def _forget(self):
        self._tab = False


class _Ring(QWidget):
    """Lies on the control and lets everything through."""

    def __init__(self, control):
        super().__init__(control)
        self.setObjectName("focusRing")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.resize(control.size())
        self.raise_()
        self.show()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(_COLOR, 1.5))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 3, 3)
