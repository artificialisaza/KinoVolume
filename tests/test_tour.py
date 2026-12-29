"""The first steps lead from an example film to a volume and into the Lab, and never lie."""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from models.video_source import VideoSource
from tests.conftest import finish_exports, run_interface, wait
from ui.session_desk import SessionDesk
from ui.tour import Pointer, example_film, was_seen
from utils.language import tr


@pytest.fixture
def window(fake_interactor, monkeypatch, tmp_path):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.resize(1280, 860)
    window.state.output_dir = str(tmp_path / "out")
    window.show()
    yield window
    window.tour.end()
    monkeypatch.setattr(SessionDesk, "ask_about_changes", lambda self: "discard")
    if window._lab is not None:
        window._lab.ask_about_changes = lambda: "discard"
    window.close()


def _title(window):
    return window.tour.strip.title.text()


def _is_done(window):
    window.tour.look()
    return window.tour.strip.done.text() == tr("Done.")


def _to_step(window, title):
    """Every step before the one with *title*, done by the tour."""
    window.tour.start()
    while _title(window) != tr(title):
        if window.tour.strip.do_button.isEnabled():
            window.tour.strip.do_button.click()
        wait(lambda: _is_done(window), 60)
        window.tour.strip.next_button.click()


def test_the_example_is_what_the_text_says(window):
    with VideoSource(example_film()) as film:
        assert film.frame_count == 615
    assert "615 pictures" in window.tour.steps[0].text
    assert os.path.getsize(example_film()) < 4_000_000


def test_the_whole_tour_done_by_the_app(window):
    assert not was_seen()
    window.start_page.first_button.click()
    assert window.tour.is_running() and was_seen()
    assert window.state.video_source.frame_count == 615
    steps, titles = window.tour.steps, []
    for number, step in enumerate(steps[:-1]):
        assert window.tour.number == number
        titles.append(_title(window))
        assert not _is_done(window), titles[-1]
        window.tour.strip.do_button.click()
        wait(lambda: _is_done(window), 90)
        window.tour.strip.next_button.click()
    assert len(set(titles)) == len(steps) - 1
    # what the text promised is there
    assert (window.state.initial_frame, window.state.last_frame) == (0, 199)
    assert len(os.listdir(window._last_result["frames_dir"])) == 200
    assert window.shelf.current.saved
    assert list(window._lab.session.cut_frames()) == [200, 360, 485]
    assert window.tour.strip.next_button.text() == tr("Finish")
    assert not window.tour.strip.guide_button.isHidden()
    window.tour.strip.next_button.click()
    assert not window.tour.is_running() and window.tour.strip.isHidden()
    finish_exports(window)


def test_what_one_does_by_hand_counts(window):
    window.tour.start()
    assert window.tour.pointer.target is window.frame_scrubber.transport.buttons["play"]
    window.playback.play(1)
    wait(lambda: _is_done(window))
    window.playback.pause()
    assert window.tour.pointer.target is None
    window.tour.strip.next_button.click()
    window.frame_scrubber.go_to(150)
    window.frame_scrubber.mark_out()
    assert _is_done(window)
    window.tour.strip.next_button.click()
    window.mode_selector.combo.setCurrentText("Slice")
    assert not _is_done(window)
    assert window.tour.pointer.target is window.mode_selector.combo
    window.mode_selector.combo.setCurrentText("Cuboid")
    window.tour.look()
    assert window.tour.pointer.target is window.cuboid_controls.fill_combo
    window.cuboid_controls.fill_combo.setCurrentIndex(1)
    assert _is_done(window)


def test_only_the_volume_has_to_be_made_before_going_on(window):
    strip = window.tour.strip
    window.tour.start()
    assert not strip.back_button.isEnabled()
    for _ in range(3):
        assert strip.next_button.isEnabled()
        strip.next_button.click()
    assert _title(window) == tr("Make the volume")
    assert not strip.next_button.isEnabled()
    strip.back_button.click()
    assert _title(window) == tr("Choose how to cut it")


def test_leaving_and_coming_back(window):
    window.tour.start()
    window.tour.strip.next_button.click()
    window.tour.strip.leave_button.click()
    assert not window.tour.is_running() and window.tour.strip.isHidden()
    assert window.tour.pointer.target is None
    run_interface(0.4)                              # nothing goes on behind it
    window.session_desk.first_steps()
    assert window.tour.number == 0 and not window.tour.strip.isHidden()


def test_the_film_can_be_changed_or_closed_meanwhile(window, numbered_video):
    _to_step(window, "Make the volume")
    window.video_panel.open_path(str(numbered_video))
    window.tour.look()
    assert window.tour.is_running()


def test_the_start_page_tells_newcomers(window):
    assert not window.start_page.first_hint.isHidden()
    window.tour.start()
    window.session_desk.refresh_start_page()
    assert window.start_page.first_hint.isHidden()
    assert not window.start_page.first_button.isHidden()


def test_the_space_bar_goes_on_playing(window):
    window.tour.start()
    for button in (window.tour.strip.next_button, window.tour.strip.do_button):
        assert button.focusPolicy() == Qt.TabFocus
    QTest.mouseClick(window.tour.strip.next_button, Qt.LeftButton)
    assert not window.tour.strip.next_button.hasFocus()


def test_the_frame_follows_and_survives_its_widget(qapp):
    around = QWidget()
    layout = QVBoxLayout(around)
    first, second = QLabel("first"), QLabel("second")
    layout.addWidget(first)
    layout.addWidget(second)
    around.resize(300, 200)
    around.show()
    pointer = Pointer()
    pointer.show(second)
    lines = list(pointer._lines)
    assert all(line.isVisible() for line in lines)
    assert abs(lines[0].y() - (second.y() - 3)) <= 1
    around.resize(300, 400)
    qapp.processEvents()
    pointer.follow()
    assert abs(lines[0].y() - (second.y() - 3)) <= 1
    second.hide()
    pointer.follow()
    assert not any(line.isVisible() for line in lines)
    around.close()
    around.deleteLater()
    run_interface(0.05)
    pointer.follow()                                # no error
    pointer.hide()


def test_the_built_app_has_the_example():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "macos.spec"), encoding="utf-8") as file:
        assert "resources/example" in file.read()
