"""The scan as numbers: what each plane's opacity is, and when."""

import numpy as np
import pytest

from ui.preview import scan_model as sm
from ui.preview.scan_model import BOUNCE, LOOP, ONCE, Journey, scan_opacities


def covered(opacities):
    """What planes on top of each other hide together."""
    return 1 - np.prod(1 - np.asarray(opacities))


@pytest.mark.parametrize("k", [5, 50, 300])
@pytest.mark.parametrize("mode", ["Spotlight", "Falloff"])
def test_faint_planes_cover_what_ghost_says(k, mode):
    for ghost in (0.1, 0.3, 0.8):
        got = scan_opacities(k + 3, k, mode, ghost, radius=k, front_policy="faint")
        assert got[k] == 1
        assert covered(got[:k]) == pytest.approx(ghost, abs=0.01)


def test_the_viewer_decides_which_side_is_the_front():
    first = scan_opacities(21, 10, "Spotlight", 0.3, front_policy="hide")
    last = scan_opacities(21, 10, "Spotlight", 0.3, front_policy="hide", first_in_front=False)
    assert not first[:10].any() and covered(first[11:]) == pytest.approx(0.3)
    assert np.allclose(first, last[::-1])


@pytest.mark.parametrize("mode", list(sm.MODES))
@pytest.mark.parametrize("policy", ["faint", "hide"])
def test_nothing_flickers(mode, policy):
    """A hundredth of a plane further never changes anything abruptly."""
    n = 40
    looks = np.array([scan_opacities(n, p, mode, 0.3, 6, policy)
                      for p in np.arange(0, n - 1 + 1e-9, 0.01)])
    assert np.abs(np.diff(looks, axis=0)).max() < 0.021
    assert looks.min() >= 0 and looks.max() <= 1


@pytest.mark.parametrize("mode", ["Single", "Spotlight", "Falloff", "Trail"])
def test_the_moving_frame_is_never_see_through(mode):
    for position in np.arange(0, 9, 0.05):
        assert scan_opacities(10, position, mode, 0.3).max() == 1


def test_modes_at_a_plane():
    def shown(mode, **more):
        return np.flatnonzero(scan_opacities(10, 4, mode, 0.3, **more) > sm.HIDDEN).tolist()
    assert shown("Whole") == list(range(10))
    assert shown("Single") == [4]
    assert shown("Build") == [0, 1, 2, 3, 4]
    assert shown("Peel") == [4, 5, 6, 7, 8, 9]
    assert shown("Trail", radius=3) == [2, 3, 4]
    assert shown("Falloff", radius=3) == [2, 3, 4, 5, 6]
    assert shown("Spotlight") == [4, 5, 6, 7, 8, 9]
    assert shown("Spotlight", front_policy="faint") == list(range(10))
    cut = scan_opacities(10, 4, "Spotlight", 0.3, front_policy="cut")
    assert cut[:5].tolist() == [1] * 5
    assert np.flatnonzero(sm.is_cut(10, 4)).tolist() == [0, 1, 2, 3]
    assert np.flatnonzero(sm.is_cut(10, 4, False)).tolist() == [5, 6, 7, 8, 9]


def test_one_plane_or_none():
    for mode in sm.MODES:
        assert scan_opacities(1, 0, mode).tolist() == [1]
        assert len(scan_opacities(0, 0, mode)) == 0
    assert Journey(1).position(5) == 0 and Journey(1).time_of(0) == 0


def test_journeys():
    once = Journey(11, speed=5, repeat=ONCE)
    assert once.seconds == 2
    assert [once.position(t) for t in (0, 1, 2, 9)] == [0, 5, 10, 10]
    assert not once.is_over(1.9) and once.is_over(2)
    loop = Journey(11, 5, LOOP)
    assert [loop.position(t) for t in (0, 1, 2, 3)] == [0, 5, 0, 5]
    there = Journey(11, 5, BOUNCE)
    assert [there.position(t) for t in (0, 1, 2, 3, 4)] == [0, 5, 10, 5, 0]
    assert there.period == 4
    back = Journey(11, 5, ONCE, backwards=True)
    assert [back.position(t) for t in (0, 1, 2)] == [10, 5, 0]


@pytest.mark.parametrize("backwards", [False, True])
@pytest.mark.parametrize("repeat", sm.REPEATS)
def test_a_position_has_a_time(repeat, backwards):
    journey = Journey(31, 7, repeat, backwards)
    for position in (0.0, 0.5, 13.0, 29.0):
        if repeat == LOOP and backwards and not position:
            continue  # the same moment as the start
        assert journey.position(journey.time_of(position)) == pytest.approx(position)


def test_fan_makes_room_and_keeps_the_ends():
    z = np.linspace(0, 100, 51)
    assert np.array_equal(sm.fan(z, 20, 0), z)
    for position in (0, 0.5, 20, 33.3, 50):
        spread = sm.fan(z, position, 0.5)
        assert spread[0] == 0 and spread[-1] == pytest.approx(100)
        assert (np.diff(spread) > 0).all()
    spread = sm.fan(z, 20, 0.5)
    assert spread[20] == z[20] and spread[21] - spread[20] > 4 * 2


def test_lift_and_pulse():
    out = sm.lift(10, 4, 1.0)
    assert out[4] == pytest.approx(1.05) and np.count_nonzero(out) == 1
    assert not sm.lift(10, 4.5, 0).any()
    assert sm.lift(10, 4.5, 1)[4] == sm.lift(10, 4.5, 1)[5] == pytest.approx(0.525)
    assert (sm.pulse(10, 4, 0) == 1).all()
    wave = sm.pulse(11, 5, 1)
    assert wave[5] == 1 and wave.min() >= 0.1 - 1e-9
    assert np.allclose(sm.pulse(11, 0, 1), sm.pulse(11, 10, 1))  # a loop has no seam
