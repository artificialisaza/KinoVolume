"""The Lab inside the main window: opening results, cuts on the timeline, closing."""

import pytest
from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QCloseEvent

from models.result import sampling_of
from models.video_source import VideoSource
from tests.conftest import run_interface, wait


@pytest.fixture
def window(fake_interactor):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.show()
    yield window
    if window._lab is not None:
        window._lab.ask_about_changes = lambda: "discard"
    window.close()
    window.deleteLater()


def open_video(window, path):
    window.video_panel.video_loaded.emit(VideoSource(path))


def test_the_lab_opens_without_a_film_and_the_old_views_come_back(window, numbered_video):
    assert window._lab is None, "nothing is made before it is wanted"
    window._btn_lab.click()
    assert window.preview_stack.currentWidget() is window._lab
    assert not window.frame_scrubber.isVisible() and not window.playback._active
    window._btn_mask.click()
    assert window.preview_stack.currentIndex() == 0
    assert not window.frame_scrubber.isVisible(), "without a film there is no time to show"
    open_video(window, str(numbered_video))
    window._btn_lab.click()
    assert window._lab.session.source.frame_count == 120
    window._btn_mask.click()
    assert window.preview_stack.currentWidget() is window.frame_viewer
    assert window.playback._active and window.frame_scrubber.isVisible()


class Widths(QObject):
    """Every width that a widget gets."""

    def __init__(self, watched):
        super().__init__(watched)
        self.seen = []
        watched.installEventFilter(self)

    def eventFilter(self, _watched, event):
        if event.type() == QEvent.Resize:
            self.seen.append(event.size().width())
        return False


def test_going_to_the_lab_and_back_lays_it_out_once(window):
    window.resize(1280, 860)
    window._btn_lab.click()
    run_interface(0.03)
    widths = Widths(window._lab)
    window._btn_mask.click()
    run_interface(0.03)
    window._btn_lab.click()
    run_interface(0.03)
    assert set(widths.seen) <= {window._lab.width()}, "never as narrow as beside the settings"


def test_a_generated_result_arrives_with_its_frames(window, numbered_video, monkeypatch):
    open_video(window, str(numbered_video))
    monkeypatch.setattr(window, "_open_result", lambda *_: None)
    window.state.initial_frame, window.state.last_frame = 10, 49
    window.state.sampling_rate = 2
    window.state.rings_reverse_time = True
    window._generating_mode = "Rings"
    window._on_generation_finished({"image_path": "x.png"})
    assert window._last_result["sampling"] == {
        "start": 10, "end": 49, "skip": 2, "reversed": True}
    window._btn_lab.click()
    volume, = window._lab.session.project.volumes.values()
    assert (volume.mode, volume.start, volume.end, volume.skip, volume.reversed) == (
        "Rings", 10, 50, 2, True)


def test_only_modes_that_can_reverse_say_so(window):
    window.state.slice_reverse_time = True
    assert sampling_of(window.state, "Slice")["reversed"]
    assert not sampling_of(window.state, "Cuboid")["reversed"]


def test_corrected_cuts_show_on_the_timeline_of_the_same_film(window, numbered_video):
    from tests.lab_ui.conftest import with_shots
    open_video(window, str(numbered_video))
    window._btn_lab.click()
    with_shots(window._lab.session, 40)
    wait(lambda: window.playback._cuts is not None)
    assert window.playback._cuts.frames == (40, 80)
    open_video(window, str(numbered_video))
    assert window.playback._cuts.frames == (40, 80), "also when it is opened again"


def test_closing_can_be_stopped_by_unsaved_work(window, numbered_video):
    open_video(window, str(numbered_video))
    window._btn_lab.click()
    window._lab.ask_about_changes = lambda: "stay"
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and window.playback._closed is False
