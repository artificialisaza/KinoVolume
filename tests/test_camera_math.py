"""Camera moves: exact at their ends, level, and with the same lens."""

import numpy as np
import pytest

from ui.preview import camera_math as cm

DIMS = (160.0, 90.0, 200.0)
VIEWPORT = (800, 600)


def same(a, b, tolerance=1e-6):
    for name in ("position", "focal", "up"):
        assert np.allclose(getattr(a, name), getattr(b, name), atol=tolerance), name


def on_screen(pose, point):
    """Pixel of *point*, worked out the long way round."""
    right, up, back = pose.axes()
    offset = np.subtract(point, pose.position)
    depth = -(offset @ back)
    scale = VIEWPORT[1] / 2 / np.tan(np.radians(pose.view_angle) / 2) / (
        pose.distance if pose.parallel else depth)
    return np.array([VIEWPORT[0] / 2 + offset @ right * scale,
                     VIEWPORT[1] / 2 - offset @ up * scale])


def test_the_viewer_sees_x_on_the_left_from_the_front():
    right, up, back = cm.view("front", DIMS, cm.home(DIMS), 1.0).axes()
    assert np.allclose(right, (-1, 0, 0)) and np.allclose(up, (0, 1, 0))
    assert np.allclose(back, (0, 0, -1))


def test_home_is_the_view_that_volumes_always_had():
    pose = cm.home(DIMS)
    diagonal = np.linalg.norm(DIMS)
    assert np.allclose(pose.position, (80 + .7 * diagonal, 45 + .5 * diagonal, 100 - 1.2 * diagonal))
    assert pose.focal == (80, 45, 100) and pose.view_angle == 30


@pytest.mark.parametrize("dims", [DIMS, (480, 360, 200), (480, 360, 20), (64, 48, 500)])
@pytest.mark.parametrize("aspect", [0.5, 1.35, 1.8, 3])
def test_a_volume_opens_as_a_whole(dims, aspect):
    near, pose = cm.home(dims), cm.home(dims, aspect)
    assert pose.distance >= near.distance and pose.focal == pytest.approx(near.focal)
    assert np.allclose(pose.axes()[2], near.axes()[2])
    for corner in np.array(np.meshgrid(*[(0, d) for d in dims])).reshape(3, -1).T:
        away = np.abs(on_screen(pose, corner) - (400, 300)) / (300 * aspect, 300)
        assert away.max() < 1


def test_zooming_keeps_the_lens_and_comes_back():
    pose = cm.home(DIMS)
    closer = cm.dolly(pose, 1.3)
    assert closer.view_angle == 30
    assert closer.distance == pytest.approx(pose.distance / 1.3)
    same(cm.dolly(closer, 1 / 1.3), pose)


@pytest.mark.parametrize("parallel", [False, True])
def test_zooming_keeps_the_point_under_the_pointer(parallel):
    from dataclasses import replace
    pose = replace(cm.home(DIMS), parallel=parallel)
    point = cm.point_under(pose, 650, 120, VIEWPORT)
    assert np.allclose(on_screen(pose, point), (650, 120))
    for factor in (0.4, 1.5, 4):
        assert np.allclose(on_screen(cm.dolly(pose, factor, point), point), (650, 120))


def test_panning_follows_the_pointer():
    pose = cm.home(DIMS)
    moved = cm.pan(pose, 30, -12, VIEWPORT)
    assert np.allclose(on_screen(moved, pose.focal), (430, 288))


def test_orbiting_goes_right_and_up():
    pose = cm.view("front", DIMS, cm.home(DIMS), 1.0)
    assert cm.angles(cm.orbit(pose, 25, 0)) == pytest.approx((25, 0, 0))
    assert cm.angles(cm.orbit(pose, 0, 25)) == pytest.approx((0, 25, 0))
    assert cm.angles(cm.orbit(pose, -30, 40)) == pytest.approx((-30, 40, 0))


def test_orbiting_over_the_top_is_continuous():
    pose = cm.home(DIMS)
    steps = [pose]
    for _ in range(80):
        steps.append(cm.orbit(steps[-1], 0, 4.5))
    jumps = [np.linalg.norm(np.subtract(a.up, b.up)) for a, b in zip(steps, steps[1:])]
    assert max(jumps) < 0.1
    same(steps[-1], pose, 1e-6)  # a full turn


@pytest.mark.parametrize("name", cm.VIEWS)
@pytest.mark.parametrize("roll", [0, 35])
def test_angles_and_poses_agree(name, roll):
    yaw, pitch = cm.VIEWS[name]
    pose = cm.from_angles((1, 2, 3), 50, yaw, pitch, roll)
    same(cm.from_angles((1, 2, 3), 50, *cm.angles(pose)), pose)
    assert abs(np.dot(pose.up, pose.axes()[2])) < 1e-9


@pytest.mark.parametrize("name", cm.VIEWS)
@pytest.mark.parametrize("aspect", [0.5, 1, 1.8])
@pytest.mark.parametrize("parallel", [False, True])
def test_every_view_shows_the_whole_volume_and_little_else(name, aspect, parallel):
    from dataclasses import replace
    pose = cm.view(name, DIMS, replace(cm.home(DIMS), parallel=parallel), aspect)
    assert pose.parallel is parallel and np.isfinite(pose.position).all()
    right, up, _ = pose.axes()
    reach = 0
    for corner in np.array(np.meshgrid(*[(0, d) for d in DIMS])).reshape(3, -1).T:
        pixel = on_screen(pose, corner) - (400, 300)
        reach = max(reach, abs(pixel[1]) / 300, abs(pixel[0]) / (300 * aspect))
    assert 0.9 < reach < 1.0


def test_top_and_bottom_have_a_valid_up():
    top = cm.view("top", DIMS, cm.home(DIMS), 1)
    assert np.allclose(top.up, (0, 0, 1))      # later is further up
    bottom = cm.view("bottom", DIMS, cm.home(DIMS), 1)
    assert np.allclose(bottom.up, (0, 0, -1))


@pytest.mark.parametrize("move", [cm.interpolate, cm.approach])
def test_moves_hit_both_ends(move):
    a, b = cm.home(DIMS), cm.view("top", DIMS, cm.home(DIMS), 1)
    assert move(a, b, 0) is a
    assert move(a, b, 1) is b
    same(move(a, b, 1e-9), a, 1e-3)
    same(move(a, b, 1 - 1e-9), b, 1e-3)


def test_travel_keeps_the_horizon_level():
    a, b = cm.home(DIMS), cm.view("back", DIMS, cm.home(DIMS), 1)
    for t in np.linspace(0, 1, 21):
        assert abs(cm.angles(cm.interpolate(a, b, t))[2]) < 1e-6


def test_distance_changes_in_equal_steps_of_size():
    a = cm.home(DIMS)
    b = cm.dolly(a, 16)
    distances = [cm.interpolate(a, b, t, cm.linear).distance for t in (0, .25, .5, .75, 1)]
    assert np.allclose(np.divide(distances[:-1], distances[1:]), 2)


def test_a_point_that_is_zoomed_to_stays_all_the_way():
    a = cm.home(DIMS)
    point = cm.point_under(a, 100, 500, VIEWPORT)
    b = cm.dolly(a, 5, point)
    for t in (.2, .5, .8):
        assert np.allclose(on_screen(cm.approach(a, b, t), point), (100, 500))


def test_half_a_turn_has_a_way():
    a = cm.view("front", DIMS, cm.home(DIMS), 1)
    b = cm.view("back", DIMS, cm.home(DIMS), 1)
    middle = cm.approach(a, b, 0.5)
    assert middle.distance == pytest.approx(a.distance, rel=1e-6)
    assert np.dot(middle.axes()[2], a.axes()[2]) == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("yaw, pitch, wanted", [
    (20, 10, (0, 0)), (70, -20, (90, 0)), (-100, 60, (-90, 90)), (170, 5, (180, 0))])
def test_straighten_finds_the_nearest_view(yaw, pitch, wanted):
    pose = cm.straighten(cm.from_angles((1, 1, 1), 30, yaw, pitch, 12))
    assert cm.angles(pose)[1] == pytest.approx(wanted[1])
    assert np.cos(np.radians(cm.angles(pose)[0] - wanted[0])) == pytest.approx(1)
    assert pose.distance == pytest.approx(30)
