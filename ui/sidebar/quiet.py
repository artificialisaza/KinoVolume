"""Show values in widgets without announcing a change."""

from contextlib import contextmanager


@contextmanager
def quiet(*widgets):
    """The signals of these widgets are held back meanwhile."""
    before = [(widget, widget.blockSignals(True)) for widget in widgets]
    try:
        yield
    finally:
        for widget, blocked in before:
            widget.blockSignals(blocked)
