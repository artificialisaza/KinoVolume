"""Grey controls that say what they need."""

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QToolTip, QWidget


def allow(widget, can, why=""):
    """Grey it or not; while it is grey, its tip says what it needs."""
    if widget.property("usualTip") is None:
        widget.setProperty("usualTip", widget.toolTip())
    widget.setEnabled(bool(can))
    widget.setToolTip(widget.property("usualTip") if can or not why else why)


def hold(box, can, why):
    """The same for everything inside *box*, whose tips may change meanwhile."""
    reason = box.findChild(_Reason)
    if reason is None:
        reason = _Reason(box)
    reason.why = why
    box.setEnabled(bool(can))
    if not can:                         # also for what was put inside since the last time
        for widget in (box, *box.findChildren(QWidget)):
            widget.installEventFilter(reason)


class _Reason(QObject):
    """Shows the reason of the box in place of the tips of what is inside."""

    def eventFilter(self, widget, event):
        if event.type() != QEvent.ToolTip or self.parent().isEnabled():
            return False
        QToolTip.showText(event.globalPos(), self.why, widget)
        return True
