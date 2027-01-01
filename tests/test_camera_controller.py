"""The camera moves by time, not by steps, and rests when nothing happens."""

import numpy as np
import pytest

from ui.preview import camera_math as cm
from ui.preview.camera_controller import CameraController

DIMS = (160.0, 90.0, 200.0)


class Rig:
    """A camera and a clock without a window."""

    def __init__(self):
        self.now, self.camera, self.drawn = 0.0, cm.home(DIMS), 0
        self.control = CameraController(
            lambda: self.camera, self._place, self._draw, clock=lambda: self.now)
        self.control.set_dims(DIMS)

    def _place(self, pose):
        self.camera = pose

    def _draw(self):
        self.drawn += 1

    def run(self, seconds, rate=60):
        for _ in range(round(seconds * rate)):
            self.now += 1 / rate
            if self.control.is_moving():
                self.control.tick()


@pytest.fixture
def rig(qapp):
    rig = Rig()
    yield rig
    rig.control.stop()


def test_the_way_doesnt_depend_on_the_frame_rate(qapp):
    seen = []
    for rate in (30, 60, 240):
        rig = Rig()
        rig.control.orbit(40, 20)
        rig.control.zoom_by(2, (100, 80), (800, 600))
        rig.run(0.1, rate)
        seen.append(rig.camera)
        rig.control.stop()
    for pose in seen[1:]:
        assert np.allclose(pose.position, seen[0].position, atol=1e-6)
        assert np.allclose(pose.focal, seen[0].focal, atol=1e-6)


def test_it_arrives_exactly_and_the_timer_stops(rig):
    goal = cm.orbit(rig.camera, 30, -10)
    rig.control.orbit(30, -10)
    assert rig.control.is_moving()
    rig.run(1.5)
    assert np.allclose(rig.camera.position, goal.position, atol=1e-9)
    assert not rig.control.is_moving()
    drawn = rig.drawn
    rig.run(1)
    assert rig.drawn == drawn


def test_a_camera_moved_by_someone_else_is_the_start(rig):
    rig.camera = cm.view("top", DIMS, rig.camera, 1)
    rig.control.zoom_by(1.1)
    rig.run(1.5)
    assert np.allclose(rig.camera.axes()[2], (0, 1, 0))


def test_distance_has_limits(rig):
    diagonal = np.linalg.norm(DIMS)
    for factor, limit in ((1.5, 0.05), (1 / 1.5, 20)):
        for _ in range(60):
            rig.control.zoom_by(factor)
        rig.run(3)
        assert rig.camera.distance == pytest.approx(limit * diagonal, rel=1e-3)
        assert rig.camera.view_angle == 30


def test_a_view_takes_its_time_and_input_takes_over(rig):
    rig.control.view("top", 1.0)
    rig.run(0.3)
    halfway = rig.camera
    assert 5 < cm.angles(halfway)[1] < 89
    rig.control.orbit(1, 0)
    rig.run(2)
    assert np.allclose(rig.camera.position, cm.orbit(halfway, 1, 0).position, atol=1e-3)


def test_reset_restores_everything(rig):
    home = cm.home(DIMS, 1.0)
    rig.control.set_parallel(True)
    rig.control.orbit(100, 70)
    rig.control.zoom_by(3)
    rig.run(2)
    rig.control.view("home", 1.0)
    rig.run(2)
    assert rig.camera == home


def test_a_full_turn_comes_back(rig):
    start = rig.camera
    rig.control.spin_speed = 20
    assert rig.control.turn_seconds() == 18
    rig.control.set_spinning(True)
    rig.run(9)
    assert np.dot(rig.camera.axes()[2] * (1, 0, 1), start.axes()[2] * (1, 0, 1)) < 0
    rig.run(9)
    assert np.allclose(rig.camera.position, start.position, atol=1e-6)
    assert rig.control.is_moving()


@pytest.mark.parametrize("axis", ["Vertical", "Horizontal", "Time", "Tilted"])
def test_negative_speed_goes_the_other_way(qapp, axis):
    ways = []
    for speed in (30, -30):
        rig = Rig()
        start = np.array(rig.camera.position)
        rig.control.spin_axis, rig.control.spin_speed = axis, speed
        rig.control.set_spinning(True)
        rig.run(0.1)
        ways.append(rig.camera.position - start)
        rig.control.stop()
    assert np.dot(*ways) < 0
    assert np.linalg.norm(ways[0]) > 1


def test_swinging_stays_within_its_angle(rig):
    rig.camera = cm.view("front", DIMS, rig.camera, 1)
    rig.control.swing, rig.control.spin_speed = 30, 60
    rig.control.set_spinning(True)
    seen = []
    for _ in range(240):  # two swings
        rig.run(1 / 60)
        seen.append(cm.angles(rig.camera)[0])
    assert rig.control.turn_seconds() == 2
    assert max(seen) == pytest.approx(30, abs=0.1) and min(seen) == pytest.approx(-30, abs=0.1)
    assert seen[-1] == pytest.approx(0, abs=1e-6)


def test_holding_the_volume_pauses_the_spin(rig):
    rig.control.set_spinning(True)
    rig.run(0.5)
    rig.control.hold(True)
    rig.run(0.1)
    held = rig.camera
    rig.run(1)
    assert rig.camera == held
    assert not rig.control.is_moving()
    rig.control.hold(False)
    rig.run(0.5)
    assert cm.angles(rig.camera)[0] != pytest.approx(cm.angles(held)[0], abs=1)


def test_zooming_while_spinning(rig):
    distance = rig.camera.distance
    rig.control.set_spinning(True)
    rig.control.zoom_by(2)
    rig.run(2)
    assert rig.camera.distance == pytest.approx(distance / 2, rel=1e-3)
