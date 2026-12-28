"""Cuts of a film that was analysed before, on the timelines."""

import time

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent

from lab.features import FeatureCache
from lab.films import describe_film
from models.time_map import TimeMap
from models.video_source import VideoSource
from processing.analysis_job import analyse
from tests.conftest import run_interface, wait
from tests.lab.conftest import write_film
from ui.main_window import MainWindow
from ui.preview.frame_planes import MAX_SHOWN
from ui.preview.frame_strip import FrameStrip
from ui.preview.known_cuts import KnownCuts, cached_cuts
from ui.widgets.range_slider import RangeSlider


@pytest.fixture
def film(tmp_path):
    """Three shots of 30 frames."""
    return write_film(tmp_path / "shots.mp4", [
        np.full((180, 320, 3), level, np.uint8) for level in (20, 220, 120) for _ in range(30)])


@pytest.fixture
def window(fake_interactor):
    win = MainWindow()
    win.show()
    yield win
    win.close()


def test_nearest():
    cuts = KnownCuts((30, 60, 250), ((0, 100), (200, 300)), 300)
    assert cuts.nearest(0, 1) == (30, None)
    assert cuts.nearest(30, 1) == (60, None)
    assert cuts.nearest(60, 1) == (None, 99)        # the film has to be read from here
    assert cuts.nearest(150, 1) == (None, 150)
    assert cuts.nearest(250, 1) == (None, None)
    assert cuts.nearest(60, -1) == (60, None)
    assert cuts.nearest(59, -1) == (30, None)
    assert cuts.nearest(29, -1) == (None, None)
    assert cuts.nearest(249, -1) == (None, 200)
    assert cuts.nearest(-1, -1) == (None, -1)


def test_only_an_analysed_film_has_known_cuts(film):
    assert cached_cuts(film) is None
    analyse(film, describe_film(film), FeatureCache(), end=50)
    assert cached_cuts(film) == KnownCuts((30,), ((0, 50),), 90)


def test_the_buttons_answer_at_once(window, film, monkeypatch):
    analyse(film, describe_film(film), FeatureCache())
    monkeypatch.setattr("processing.scene_detector.find_next_cut",
                        lambda *_, **__: pytest.fail("the film was searched"))
    window._on_video_loaded(VideoSource(film))
    line = window.frame_scrubber
    wait(lambda: line.slider.markers() == [30, 60])
    for name, place in (("next_cut", 30), ("next_cut", 60), ("next_cut", 60),
                        ("previous_cut", 30), ("previous_cut", 30)):
        began = time.perf_counter()
        line.transport.buttons[name].click()
        assert time.perf_counter() - began < 0.05
        assert line.playhead() == place
    assert line.note_label.text() == "No cut found"


def test_outside_the_analysed_part_the_film_is_searched(window, film):
    analyse(film, describe_film(film), FeatureCache(), end=45)
    window._on_video_loaded(VideoSource(film))
    line = window.frame_scrubber
    wait(lambda: line.slider.markers() == [30])
    line.go_to(30)
    line.transport.buttons["next_cut"].click()
    wait(lambda: window.playback._cut_search is None)
    assert line.playhead() == 60
    assert line.slider.markers() == [30, 60]


def test_cuts_do_not_reach_the_next_video(window, film, numbered_video):
    analyse(film, describe_film(film), FeatureCache())
    window._on_video_loaded(VideoSource(film))
    window._on_video_loaded(VideoSource(numbered_video))
    run_interface(0.3)
    assert window.frame_scrubber.slider.markers() == []


@pytest.mark.parametrize("frame, shot", [(5, (0, 29)), (30, (30, 59)), (45, (30, 59)),
                                         (89, (60, 89))])
def test_double_click_selects_exactly_one_shot(frame, shot):
    slider = RangeSlider()
    slider.resize(2 * RangeSlider.MARGIN + 890, slider.height())
    slider.set_range(0, 89)
    slider.set_markers([30, 60])
    chosen = []
    slider.shot_selected.connect(lambda *span: chosen.append(span))
    place = QPointF(slider._val_to_x(frame), 10)
    slider.mouseDoubleClickEvent(QMouseEvent(
        QEvent.MouseButtonDblClick, place, place, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert chosen == [shot]


def test_the_3d_strip_places_frames_at_cuts():
    strip = FrameStrip()
    strip.start(TimeMap(100, 1, 401), 25)       # frames 100 to 500
    assert not strip.cuts_button.isEnabled()
    strip.set_cuts(KnownCuts((50, 150, 300, 700), ((0, 1000),), 1000))
    strip.cuts_button.click()
    assert strip.track.frames() == [100, 150, 300]
    strip.set_cuts(KnownCuts(tuple(range(101, 501)), ((0, 1000),), 1000))
    strip.cuts_button.click()
    frames = strip.track.frames()
    assert len(frames) == MAX_SHOWN and frames[0] == 100 and frames[-1] == 500
    assert "of 401 shots" in strip.note.text()
