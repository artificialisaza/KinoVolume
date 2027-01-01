"""The window comes to rest: when nobody does anything, the program does nothing either.

A layout that changes something while it is being measured is asked again, and again.  Everything
looks right then and answers to clicks, but one core of the computer is busy until the end.
"""

import pytest
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication

from models.video_source import VideoSource
from tests.conftest import run_interface
from tests.test_menus import _make, window  # noqa: F401
from ui import commands
from ui.widgets.view_bar import ViewBar

_ROUNDS = 20


class _Requests(QObject):
    """Counts who wants to be laid out again."""

    def __init__(self):
        super().__init__()
        self.seen = {}

    def eventFilter(self, watched, event):
        if event.type() == QEvent.LayoutRequest:
            name = type(watched).__name__
            self.seen[name] = self.seen.get(name, 0) + 1
        return False


def _asked():
    """Who asks for a new layout from now on, and how often."""
    app, requests = QApplication.instance(), _Requests()
    app.installEventFilter(requests)
    for _ in range(_ROUNDS):
        app.processEvents()
    app.removeEventFilter(requests)
    return requests.seen


def restless():
    """Who still asks for a new layout, after everything had its time."""
    _asked()
    return {name: times for name, times in _asked().items() if times >= _ROUNDS // 2}


@pytest.mark.parametrize("width, height", [(1000, 700), (1280, 800), (1700, 1000)])
def test_every_view_comes_to_rest(window, numbered_video, width, height):  # noqa: F811
    window.resize(width, height)
    window.show()
    assert not restless()
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    for kind in window.mode_selector.tiles:
        window.mode_selector.choose(kind)
        assert not restless(), kind
    for kind in ("rings", "cuboid_void", "cuboid_fill"):
        _make(window, kind)
        run_interface(0.1)
        for button in (window._btn_2d, window._btn_3d):
            if button.isVisible() and button.isEnabled():
                button.click()
                assert not restless(), (kind, button.text())
    view = window.volume_view()
    for command in commands.TOOLS_3D:
        if view.can(command.name):
            view.do(command.name)
            assert not restless(), command.name
            view.do(command.name)
    window.show_lab()
    for page in range(5):
        window._lab.show_page(page)
        run_interface(0.05)
        assert not restless(), page


def test_the_volume_is_drawn_again_only_while_it_is_seen(preview3d):
    timer = preview3d.plotter.render_timer = QTimer()       # as pyvistaqt has it
    timer.start(200)
    preview3d.show()
    assert timer.isActive() and timer.interval() == 200
    preview3d.hide()
    assert not timer.isActive()
    preview3d.show()
    assert timer.isActive() and timer.interval() == 200


def test_a_bar_says_how_narrow_it_can_be_without_trying(qapp):
    bar = ViewBar()
    bar.add(commands.TOOLS_3D)
    bar.add(commands.ZOOM, words=False)
    bar.show()
    for width in (1400, 500, 320):
        bar.resize(width, bar.sizeHint().height())
        _asked()
        said = bar.minimumSizeHint().width(), bar.sizeHint().width()
        assert not _asked(), "the question itself changed something"
        bar.resize(1, bar.height())                 # all words are gone now
        assert said == (bar._row.minimumSize().width(),) * 2
    font = bar.font()
    font.setPointSize(font.pointSize() * 2)
    bar.setFont(font)
    bar.resize(1400, bar.height())
    wide = bar.minimumSizeHint().width()
    bar.resize(1, bar.height())
    assert wide == bar._row.minimumSize().width(), "a larger font has longer words"
    bar.close()
