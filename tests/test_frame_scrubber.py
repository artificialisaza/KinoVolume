"""Typed frame numbers: boxes, slider and project state must always agree."""

import random

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from models.project_state import ProjectState
from ui.preview.frame_scrubber import FrameScrubber
from ui.widgets.frame_spin_box import parse_frame


@pytest.fixture
def scrubber():
    widget = FrameScrubber()
    widget.configure(3000, 30.0)
    widget.emitted = []
    widget.range_changed.connect(lambda a, b: widget.emitted.append((a, b)))
    yield widget
    widget.deleteLater()


def type_into(spin, text, confirm=True):
    """Real key presses, so validation runs for every character."""
    spin.selectAll()
    QTest.keyClicks(spin, text)
    if confirm:
        QTest.keyClick(spin, Qt.Key_Return)


def boxes(widget):
    return widget.initial_spin.value(), widget.last_spin.value()


def slider(widget):
    return widget.slider.low(), widget.slider.high()


@pytest.mark.parametrize("before, box, text, expected", [
    ((0, 500), "initial", "1200", (1200, 1201)),   # reproduced fault
    ((0, 2999), "initial", "2999", (2998, 2999)),  # used to give an empty range
    ((100, 2999), "last", "0", (0, 1)),
    ((0, 2999), "last", "50", (0, 50)),
    ((100, 2999), "last", "50", (49, 50)),
    ((0, 100), "last", "99999", (0, 2999)),
    ((0, 2999), "initial", "00:00:10", (300, 2999)),
    ((0, 2999), "initial", "00:00:10:05", (305, 2999)),
    ((7, 2999), "initial", "::", (7, 2999)),       # nonsense keeps the value
])
def test_typed_entry(scrubber, before, box, text, expected):
    scrubber._set_range(*before)
    type_into(getattr(scrubber, f"{box}_spin"), text)
    assert boxes(scrubber) == slider(scrubber) == expected
    assert getattr(scrubber, f"{box}_spin").text() == str(
        expected[0] if box == "initial" else expected[1])


def test_too_large_entry_is_explained(scrubber):
    type_into(scrubber.last_spin, "99999")  # already at the last frame
    assert scrubber.note_label.text() == "Last frame is 2999"
    assert scrubber.last_spin.text() == "2999"


def test_enter_then_focus_loss_announces_once(scrubber):
    type_into(scrubber.initial_spin, "100")
    scrubber.initial_spin.editingFinished.emit()
    assert scrubber.emitted == [(100, 2999)]


def test_arrow_step_reaches_the_project(scrubber):
    scrubber.initial_spin.stepUp()
    assert scrubber.emitted == [(1, 2999)]


def test_unconfirmed_text_is_used_by_generate(scrubber):
    type_into(scrubber.initial_spin, "250", confirm=False)
    assert scrubber.emitted == []
    scrubber.commit_pending_edits()
    assert scrubber.emitted == [(250, 2999)]


@pytest.mark.parametrize("frames, expected", [(0, (0, 0)), (1, (0, 0)), (2, (0, 1))])
def test_very_short_videos(frames, expected):
    widget = FrameScrubber()
    widget.configure(frames, 25.0)
    assert boxes(widget) == slider(widget) == expected
    type_into(widget.initial_spin, "5")
    assert boxes(widget) == slider(widget) == expected


def test_new_video_announces_only_its_own_range(scrubber):
    scrubber._set_range(2000, 2500)
    scrubber.emitted.clear()
    frames = []
    scrubber.frame_requested.connect(frames.append)
    scrubber.configure(100, 25.0)
    assert scrubber.emitted == [(0, 99)]
    assert frames == [0]
    assert scrubber.playhead() == 0


def test_dragging_cannot_make_an_empty_range(scrubber):
    scrubber.slider.resize(600, 24)
    scrubber.slider._dragging = "low"
    scrubber.slider._move_handle(600)
    assert boxes(scrubber) == slider(scrubber) == (2998, 2999)


def test_random_edits_never_disagree(scrubber):
    state = ProjectState()
    state.initial_frame, state.last_frame = 0, 2999
    scrubber.range_changed.connect(
        lambda a, b: (setattr(state, "initial_frame", a), setattr(state, "last_frame", b)))
    rng = random.Random(1)
    for _ in range(200):
        spin = rng.choice([scrubber.initial_spin, scrubber.last_spin])
        action = rng.choice(["type", "time", "step"])
        if action == "type":
            type_into(spin, str(rng.choice([0, 1, 2998, 2999, rng.randrange(12000)])))
        elif action == "time":
            type_into(spin, f"00:0{rng.randrange(3)}:{rng.randrange(60):02d}")
        else:
            spin.stepBy(rng.choice([-10, -1, 1, 10]))
        assert boxes(scrubber) == slider(scrubber) == (state.initial_frame, state.last_frame)
        assert 0 <= state.initial_frame < state.last_frame <= 2999


@pytest.mark.parametrize("text, fps, frame", [
    ("12", 25, 12), (" 12 ", 25, 12), ("00:00:10", 30, 300), ("1:00:00", 25, 90000),
    ("00:00:10", 23.976, 240), ("00:00:01:24", 25, 49), ("00:00:01:25", 25, None),
    ("00:61:00", 25, None), ("", 25, None), ("-3", 25, None), ("9" * 30, 25, 2**31 - 1),
])
def test_parse_frame(text, fps, frame):
    assert parse_frame(text, fps) == frame
