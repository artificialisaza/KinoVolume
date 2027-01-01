"""The playhead looks around; only the marks decide what is generated."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from ui.preview.frame_scrubber import FrameScrubber, timecode
from ui.widgets.frame_spin_box import parse_frame
from ui.widgets.range_slider import RangeSlider


@pytest.fixture
def slider():
    widget = RangeSlider()
    widget.resize(832, widget.height())
    widget.set_range(0, 800)
    widget.set_values(200, 600)
    widget.moved = []
    widget.playhead_moved.connect(widget.moved.append)
    return widget


def track(slider, value):
    return QPoint(slider._val_to_x(value), slider.TRACK_Y + 2)


@pytest.mark.parametrize("value", [0, 50, 200, 201, 400, 600, 799, 800])
def test_track_click_moves_only_the_playhead(slider, value):
    QTest.mouseClick(slider, Qt.LeftButton, Qt.NoModifier, track(slider, value))
    assert slider.playhead() == value
    assert slider.moved == [value]
    assert (slider.low(), slider.high()) == (200, 600)


def test_marks_can_be_grabbed_with_everything_on_one_place(slider):
    slider.set_values(400, 401)
    slider.set_playhead(400)
    assert slider._part_at(*track(slider, 400).toTuple()) == "playhead"
    for which in ("low", "high"):
        centre = slider._tab_rect(which).center()
        assert slider._part_at(centre.x(), centre.y()) == which


def test_grabbing_a_mark_does_not_move_it(slider):
    centre = slider._tab_rect("low").center()
    QTest.mouseClick(slider, Qt.LeftButton, Qt.NoModifier, centre)
    assert (slider.low(), slider.high(), slider.playhead()) == (200, 600, 0)


def test_dragging_a_mark(slider):
    start = slider._tab_rect("low").center()
    QTest.mousePress(slider, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(slider, start + QPoint(100, 0))
    QTest.mouseRelease(slider, Qt.LeftButton, Qt.NoModifier, start + QPoint(100, 0))
    assert (slider.low(), slider.high()) == (300, 600)


@pytest.fixture
def scrubber():
    widget = FrameScrubber()
    widget.configure(1000, 25.0)
    widget.notes = []
    widget.show_note = widget.notes.append
    return widget


def marks(widget):
    return widget.slider.low(), widget.slider.high()


def test_marking_at_the_playhead(scrubber):
    scrubber.go_to(300)
    scrubber.mark_in()
    scrubber.go_to(500)
    scrubber.mark_out()
    assert marks(scrubber) == (300, 500)
    assert (scrubber.initial_spin.value(), scrubber.last_spin.value()) == (300, 500)
    assert scrubber.playhead() == 500
    assert scrubber.notes == []


def test_marking_past_the_other_mark(scrubber):
    scrubber._set_range(300, 500)
    scrubber.go_to(700)
    scrubber.mark_in()
    assert marks(scrubber) == (700, 999)
    scrubber.go_to(100)
    scrubber.mark_out()
    assert marks(scrubber) == (0, 100)
    assert len(scrubber.notes) == 2


def test_playhead_follows_a_typed_mark(scrubber):
    scrubber.initial_spin.setValue(250)
    assert scrubber.playhead() == 250


@pytest.mark.parametrize("fps", [23.976, 24, 25, 29.97, 30, 59.94])
def test_timecode_can_be_typed_back(fps):
    for frame in [0, 1, 23, 24, 29, 30, 1000, 1798, 1799, 107892, 200000]:
        assert parse_frame(timecode(frame, fps), fps) == frame


def test_all_buttons_say_what_they_do(scrubber):
    bar = scrubber.transport
    for name, _, key in bar._BUTTONS:
        button = bar.buttons[name]
        assert button.accessibleName()
        assert key in button.toolTip()
        assert button.focusPolicy() == Qt.TabFocus      # a click leaves Space to the film
