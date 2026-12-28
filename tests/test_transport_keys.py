"""Keyboard control, and playback through the whole window."""

import cv2
import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from models.frame_service import FORWARD, REVERSE
from models.video_source import VideoSource
from tests.conftest import run_interface, wait
from ui.main_window import MainWindow


@pytest.fixture
def window(fake_interactor, numbered_video):
    win = MainWindow()
    win.show()
    win.activateWindow()
    wait(win.isActiveWindow)
    win._on_video_loaded(VideoSource(numbered_video))
    wait(win.frame_viewer.hasFocus)
    yield win
    win.close()
    assert not win.playback.service._thread.is_alive()


def press(window, key, modifier=Qt.NoModifier):
    QTest.keyClick(QApplication.focusWidget() or window, key, modifier)


def marks(window):
    return window.state.initial_frame, window.state.last_frame


def test_stepping_and_marking(window):
    line = window.frame_scrubber
    press(window, Qt.Key_Right)
    press(window, Qt.Key_Right)
    press(window, Qt.Key_Right, Qt.ShiftModifier)
    press(window, Qt.Key_Left)
    assert line.playhead() == 11
    wait(lambda: window.state.current_frame_index == 11)
    press(window, Qt.Key_I)
    press(window, Qt.Key_End)
    assert line.playhead() == 119
    press(window, Qt.Key_Left, Qt.ShiftModifier)
    press(window, Qt.Key_O)
    assert marks(window) == (11, 109)
    press(window, Qt.Key_Home)
    assert line.playhead() == 0
    press(window, Qt.Key_I, Qt.ShiftModifier)
    assert line.playhead() == 11
    press(window, Qt.Key_O, Qt.ShiftModifier)
    assert line.playhead() == 109
    assert marks(window) == (11, 109)


def test_space_plays_and_pauses(window):
    press(window, Qt.Key_Space)
    assert window.playback.is_playing()
    wait(lambda: window.frame_scrubber.playhead() > 3)
    press(window, Qt.Key_Space)
    assert not window.playback.is_playing()
    assert marks(window) == (0, 119)


def test_space_after_a_button_click_toggles_once(window):
    QTest.mouseClick(window.frame_scrubber.transport.buttons["play"], Qt.LeftButton)
    assert window.playback.is_playing()
    press(window, Qt.Key_Space)
    assert not window.playback.is_playing()


def test_j_k_l(window):
    window.frame_scrubber.go_to(60)
    press(window, Qt.Key_L)
    assert (window.playback._direction, window.frame_scrubber.transport.speed()) == (FORWARD, 1)
    press(window, Qt.Key_L)
    press(window, Qt.Key_L)
    press(window, Qt.Key_L)
    assert window.frame_scrubber.transport.speed() == 4
    press(window, Qt.Key_J)
    assert (window.playback._direction, window.frame_scrubber.transport.speed()) == (REVERSE, 1)
    press(window, Qt.Key_K)
    assert not window.playback.is_playing()


def test_typing_in_a_box_controls_nothing(window):
    box = window.frame_scrubber.initial_spin
    box.setFocus()
    box.selectAll()
    for key in (Qt.Key_1, Qt.Key_0, Qt.Key_Left, Qt.Key_Space, Qt.Key_I, Qt.Key_L):
        press(window, key)
    assert window.frame_scrubber.playhead() == 0
    assert not window.playback.is_playing()
    assert marks(window) == (0, 119)
    box.setValue(10)
    press(window, Qt.Key_Return)
    wait(window.frame_viewer.hasFocus)
    press(window, Qt.Key_Right)
    assert window.frame_scrubber.playhead() == 11


def test_play_at_the_end_starts_again(window):
    press(window, Qt.Key_End)
    press(window, Qt.Key_Space)
    wait(lambda: 0 < window.frame_scrubber.playhead() < 60)


def test_loop_uses_the_marks_and_follows_them(window):
    window.frame_scrubber._set_range(20, 30)
    window.frame_scrubber.transport.buttons["loop"].click()
    seen = []
    window.playback.frame_shown.connect(seen.append)
    press(window, Qt.Key_Space)
    wait(lambda: len(seen) > 25)
    assert set(seen) <= set(range(20, 31))
    window.frame_scrubber._set_range(50, 60)
    seen.clear()
    wait(lambda: len(seen) > 5)
    assert set(seen) <= set(range(50, 61))


def test_touching_the_picture_pauses(window):
    press(window, Qt.Key_Space)
    QTest.mouseClick(window.frame_viewer, Qt.LeftButton)
    assert not window.playback.is_playing()


def test_view_mode_and_video_changes_stop_playback(window, numbered_video):
    play = window.playback
    play.toggle()
    window._on_mode_changed("Volume (fill)")
    window._on_video_loaded(VideoSource(numbered_video))
    assert not play.is_playing()
    assert window.frame_scrubber.playhead() == 0
    play.toggle()
    window.preview_stack.setCurrentIndex(0)
    assert not play.is_playing()
    before = window.frame_scrubber.playhead()
    press(window, Qt.Key_Right)
    assert window.frame_scrubber.playhead() == before
    window.preview_stack.setCurrentWidget(window.frame_viewer)
    window.frame_viewer.setFocus()
    press(window, Qt.Key_Right)
    assert window.frame_scrubber.playhead() == before + 1


def test_generate_pauses(window, monkeypatch):
    window.playback.toggle()
    monkeypatch.setattr(window.generate_panel, "validate", lambda: False)
    window._on_generate()
    assert not window.playback.is_playing()


def test_controls_are_off_while_generating(window):
    window._set_controls_enabled(False)
    press(window, Qt.Key_Right)
    assert window.frame_scrubber.playhead() == 0


@pytest.fixture
def three_shots(tmp_path):
    path = str(tmp_path / "shots.mp4")
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25.0, (320, 180))
    for level in (20, 220, 120):
        for _ in range(30):
            writer.write(np.full((180, 320, 3), level, np.uint8))
    writer.release()
    return path


def test_cut_buttons_move_the_playhead_only(window, three_shots):
    window._on_video_loaded(VideoSource(three_shots))
    buttons, line = window.frame_scrubber.transport.buttons, window.frame_scrubber
    for name, cut in (("next_cut", 30), ("next_cut", 60), ("previous_cut", 30)):
        buttons[name].click()
        wait(lambda: window.playback._cut_search is None)
        assert line.playhead() == cut
    assert line.slider.markers() == [30, 60]
    assert marks(window) == (0, 89)


def test_cut_search_does_not_reach_the_next_video(window, three_shots, numbered_video):
    window._on_video_loaded(VideoSource(three_shots))
    window.playback._find_cut(1)
    window._on_video_loaded(VideoSource(numbered_video))
    run_interface(0.2)
    assert window.frame_scrubber.playhead() == 0
    assert window.frame_scrubber.slider.markers() == []
