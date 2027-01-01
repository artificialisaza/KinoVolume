import math

import numpy as np
import pytest

from lab import LabError
from lab import measure as m
from tests.lab.conftest import SQUARE_SPEED


def test_time_span():
    result = m.time_span(100, 350, 25, 1000)
    assert (result.value, result.unit, result.uncertainty) == (10.0, "s", 0.08)
    assert result.more["frames"] == [250, "frames", 2]
    assert result.more["share"] == [25.0, "% of film", 0.2]
    # Both ends read from a volume with skip 10
    assert m.time_span(100, 350, 25, 1000, (10, 10)).uncertainty == 0.8
    with pytest.raises(LabError):
        m.time_span(5, 5, 25, 100)


def test_line():
    result = m.line((10, 50), (40, 10), (200, 100))
    assert result.value == 50 and result.unit == "px"
    assert result.more["share_of_width"][0] == 25
    assert result.more["angle"][0] == pytest.approx(math.degrees(math.atan2(40, 30)))
    assert m.line((0, 0), (10, 0), (100, 100)).more["angle"][0] == 0
    assert m.line((0, 0), (0, 10), (100, 100)).more["angle"][0] == -90
    with pytest.raises(LabError):
        m.line((1, 1), (1, 1), (9, 9))


def test_pixels_that_arent_square():
    """PAL DVD: 720 x 576 with pixels 16/15 wide.  45 degrees on screen."""
    result = m.line((0, 160), (150, 0), (720, 576), 16 / 15)
    assert result.more["angle"][0] == pytest.approx(45)
    assert result.more["share_of_width"][0] == pytest.approx(100 * math.hypot(160, 160) / 768)


@pytest.mark.parametrize("first, second, value", [
    ((10, 0), (0, -10), 90), ((10, 0), (-10, 0), 180), ((10, 0), (20, 0), 0),
    ((10, 0), (-10, -10), 135), ((10, 0), (-10, 10), 135)])
def test_angle(first, second, value):
    assert m.angle(first, (0, 0), second).value == pytest.approx(value, abs=1e-9)


def test_how_far_a_line_can_turn():
    """No pair of points inside the same pixels gives an angle beyond the uncertainty."""
    chance = np.random.default_rng(1)
    result = m.line((0, 0), (12, 5), (100, 100))
    for _ in range(500):
        moves = chance.uniform(-0.5, 0.5, 4)
        other = m.line(moves[:2], (12 + moves[2], 5 + moves[3]), (100, 100))
        assert abs(other.value - result.value) <= result.uncertainty
        assert abs(other.more["angle"][0] - result.more["angle"][0]) <= result.more["angle"][2]


def test_speed_of_a_square_in_a_film(square_film):
    """Its edge, read from the top slice as a researcher would."""
    slice_ = np.stack([picture[40] for picture in square_film])        # time, x
    edges = (slice_[..., 0] > 128).argmax(axis=1)
    result = m.motion_slope((10, float(edges[10])), (90, float(edges[90])), "x", (320, 80), 25)
    assert result.more["per_frame"][0] == pytest.approx(SQUARE_SPEED, abs=0.05)
    assert result.value == pytest.approx(75, abs=1.25) and result.unit == "px/s"
    assert result.more["share_of_width"][0] == pytest.approx(100 * 75 / 320, abs=0.4)
    assert m.direction(result) == "to the right"


def test_direction_and_order_of_a_slope():
    down = m.motion_slope((0, 10), (10, 30), "y", (100, 50), 25)
    assert m.direction(down) == "down" and "share_of_height" in down.more
    assert m.motion_slope((10, 30), (0, 10), "y", (100, 50), 25) == down
    assert m.direction(m.motion_slope((0, 9), (10, 9), "x", (100, 50), 25)) == "still"
    with pytest.raises(LabError):
        m.motion_slope((5, 0), (5, 9), "x", (100, 50), 25)


@pytest.mark.parametrize("step", [1, 10])
def test_how_wrong_a_slope_can_be(step):
    chance = np.random.default_rng(2)
    result = m.motion_slope((0, 20), (100, 140), "x", (320, 80), 25, step)
    for _ in range(500):
        t1, t2 = chance.uniform(-step / 2, step / 2, 2)
        x1, x2 = chance.uniform(-0.5, 0.5, 2)
        speed = 25 * (120 + x2 - x1) / (100 + t2 - t1)
        assert abs(speed - result.value) <= result.uncertainty
    # Two neighbouring layers say nothing about speed
    assert m.motion_slope((0, 20), (step, 25), "x", (320, 80), 25, step).uncertainty is None


def test_a_known_colour_is_exact():
    picture = np.full((60, 80, 3), (200, 100, 50), np.uint8)
    picture[:, 40:] = 0
    result = m.region(picture, 10, 5, 30, 20)
    assert [result.more[name][0] for name in ("red", "green", "blue")] == [200, 100, 50]
    assert result.value == pytest.approx((0.2126 * 200 + 0.7152 * 100 + 0.0722 * 50) / 255)
    assert result.more["contrast"][0] == pytest.approx(0, abs=1e-12)
    assert result.more["area"][0] == 600 and result.more["share_of_picture"][0] == 12.5
    half = m.region(np.where(picture > 0, 255, 0).astype(np.uint8), 30, 0, 20, 60)
    assert half.value == pytest.approx(0.5) and half.more["contrast"][0] == pytest.approx(0.5)


@pytest.mark.parametrize("place", [(-1, 0, 5, 5), (76, 0, 5, 5), (0, 0, 0.2, 5)])
def test_regions_outside_are_refused(place):
    with pytest.raises(LabError):
        m.region(np.zeros((60, 80, 3), np.uint8), *place)


def test_point():
    picture = np.zeros((10, 10, 3), np.uint8)
    picture[4:7, 4:7] = 90
    assert m.point(picture, 5, 5).more["red"][0] == 90
    assert m.point(picture, 5.9, 5.9).more["red"][0] == 90    # still the same pixel
    assert m.point(picture, 0, 0).more["red"][0] == 0         # at the edge there are fewer
    assert m.point(picture, 10, 10).value == 0                # the very edge


def test_a_region_through_time():
    pictures = [(frame, np.full((8, 8, 3), value, np.uint8))
                for frame, value in ((10, 0), (12, 51), (14, 51))]
    frames, rows = m.region_through_time(pictures, 0, 0, 8, 8)
    assert frames.tolist() == [10, 12, 14]
    assert rows[:, 0] == pytest.approx([0, 0.2, 0.2])
    assert math.isnan(rows[0, 5]) and rows[1:, 5] == pytest.approx([0.2, 0])
    result = m.summary(frames, rows, "box/1")
    assert result.value == pytest.approx(0.4 / 3) and result.method == "box/1"
    assert result.more["activity"][0] == pytest.approx(0.1)   # the blank one doesn't count
    assert (result.more["darkest"][0], result.more["brightest"][0]) == pytest.approx((0, 0.2))
    single = m.summary(*m.region_through_time(pictures[:1], 0, 0, 8, 8))
    assert single.more["activity"][0] is None


def test_overlaps_count_once():
    assert m.merged([(5, 9), (0, 3), (3, 4), (8, 12)]) == [(0, 4), (5, 12)]
    assert m.covered([(0, 10), (5, 15), (5, 15)]) == 15
    assert m.common([(0, 10), (20, 30)], [(5, 25)]) == [(5, 10), (20, 25)]
    result = m.coverage([(0, 50), (25, 75)], 25, 1000)
    assert result.value == 3.0 and result.more["share"][0] == 7.5
    both = m.overlap([(0, 100)], [(50, 100), (200, 250)], 25)
    assert both.value == 2.0
    assert [both.more[n][0] for n in ("of_first", "of_second", "of_either")] == [
        50, 50, pytest.approx(100 / 3)]
    assert m.overlap([], [(0, 5)], 25).more["of_first"][0] is None


def test_overlap_agrees_with_counting_frames():
    chance = np.random.default_rng(3)
    for _ in range(50):
        lists = []
        for _ in range(2):
            starts = chance.integers(0, 90, 6)
            lists.append([(int(s), int(s + chance.integers(1, 20))) for s in starts])
        sets = [{f for a, b in spans for f in range(a, b)} for spans in lists]
        assert m.covered(lists[0]) == len(sets[0])
        assert m.covered(m.common(*lists)) == len(sets[0] & sets[1])


def test_events_per_minute():
    assert m.rate(12, 0, 25 * 120, 25).value == 6


def test_every_result_says_how():
    result = m.line((0, 0), (3, 4), (10, 10))
    assert set(result.fields()) == {"value", "unit", "uncertainty", "method", "more"}
    assert result.method == "line/1"
