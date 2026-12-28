"""An error here would make every measurement wrong."""

import numpy as np
import pytest

from models.time_map import TimeMap


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("skip", [1, 7, 10])
@pytest.mark.parametrize("start", [0, 13])
def test_every_sample_makes_the_round_trip(start, skip, reverse):
    time = TimeMap(start, skip, 25, reverse)
    for order in range(25):
        frame = start + order * skip
        layer = 24 - order if reverse else order
        assert time.index_of(frame) == layer
        assert time.frame_at(layer) == frame
        position = time.position_of(frame, 640)
        assert layer * 640 / 25 < position < (layer + 1) * 640 / 25
        assert time.frame_at_position(position, 640) == frame


@pytest.mark.parametrize("reverse", [False, True])
def test_every_frame_between_samples_makes_the_round_trip(reverse):
    time = TimeMap(5, 10, 8, reverse)
    for frame in range(5, 76):
        assert time.frame_at_position(time.position_of(frame, 3.7), 3.7) == frame
    assert time.index_of(10) == (6.5 if reverse else 0.5)


def test_both_ends():
    time = TimeMap(100, 7, 11)
    assert (time.start, time.last) == (100, 170)
    assert time.clamp(5) == 100 and time.clamp(999) == 170
    assert time.frame_at_position(0, 9) == 100
    assert time.frame_at_position(9, 9) == 170
    assert time.frame_at_position(-5, 9) == 100
    backwards = TimeMap(100, 7, 11, reverse=True)
    assert backwards.frame_at_position(0, 9) == 170
    assert backwards.position_of(100, 11) == 10.5


def test_the_position_is_the_column_of_the_slit_picture():
    """Column i of a slit picture covers i to i + 1 of the depth."""
    picture = np.arange(40)
    time = TimeMap(3, 2, 40)
    for order in range(40):
        column = int(time.position_of(3 + 2 * order, 40))
        assert picture[column] == order


def test_choices_of_frames():
    time = TimeMap(10, 10, 11)  # 10 to 110
    assert time.spread(0) == []
    assert time.spread(1) == [60]
    assert time.spread(2) == [10, 110]
    assert time.spread(5) == [10, 35, 60, 85, 110]
    assert time.spread(5000) == list(range(10, 111))
    assert time.every(25) == [10, 35, 60, 85, 110]
    assert TimeMap(4, 1, 1).spread(3) == [4]


def test_from_a_result():
    result = {"initial_frame": 5, "sampling_rate": 3, "frames_processed": 9}
    assert TimeMap.from_result(result) == TimeMap(5, 3, 9)
    assert TimeMap.from_result({**result, "reverse_time": True}).reverse
