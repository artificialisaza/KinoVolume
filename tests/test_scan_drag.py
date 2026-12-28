"""Moving a scan by hand, by keys and by the clock."""

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tests.conftest import run_interface, show_fill
from ui.preview import camera_math as cm
from ui.preview.scan_drag import AxisDrag
from ui.preview.scan_model import BOUNCE, LOOP, ONCE
from ui.preview.scan_player import ScanPlayer
from utils.export_metadata import restore_crop

N = 60
VIEWPORT = 800, 600


@pytest.fixture
def view(preview3d, make_frames):
    folder, dims = make_frames(N)
    preview3d.resize(*VIEWPORT)
    preview3d.plotter.interactor.resize(*VIEWPORT)
    preview3d.begin_scene("a")
    preview3d.scan.set_result({"fill_mode": True, "frames_dir": folder})
    show_fill(preview3d, folder, dims)
    preview3d.set_scanning(True)
    return preview3d


def mouse(view, kind, at, held=Qt.LeftButton):
    button = Qt.NoButton if kind == QMouseEvent.MouseMove else Qt.LeftButton
    QApplication.sendEvent(view.plotter.interactor, QMouseEvent(
        kind, QPointF(*at), QPointF(*at), button, held, Qt.NoModifier))


def pixel(view, point):
    pixels, away = cm.project(view.camera.pose(), point, VIEWPORT)
    assert away[0] > 0
    return pixels[0]


def handle(view):
    return pixel(view, view.scan.marks.handle_point(view.scan._moving_z()))


def turned(view, yaw, pitch):
    pose = cm.home(view._dims)
    view.camera.jump(cm.orbit(pose, yaw, pitch))


@pytest.mark.parametrize("yaw, pitch", [(0, 0), (-60, 20), (100, -40)])
def test_a_drag_along_the_axis_crosses_the_volume(view, yaw, pitch):
    turned(view, yaw, pitch)
    player, marks = view.scan.player, view.scan.marks
    player.go_to(0)
    start, end = (pixel(view, marks.handle_point(z)) for z in view.scan._z[[0, -1]])
    pose = view.camera.pose()
    mouse(view, QMouseEvent.MouseButtonPress, start)
    for part in np.linspace(0, 1, 9)[1:]:
        at = start + part * (end - start)
        mouse(view, QMouseEvent.MouseMove, at)
        assert np.hypot(*(handle(view) - at)) < 2  # it stays under the hand
    mouse(view, QMouseEvent.MouseButtonRelease, end, Qt.NoButton)
    assert player.position == pytest.approx(N - 1, abs=1)
    assert view.camera.pose() == pose
    mouse(view, QMouseEvent.MouseMove, start, Qt.NoButton)
    assert player.position == pytest.approx(N - 1, abs=1)  # let go


def test_moving_up_goes_away_when_the_axis_points_at_the_viewer():
    pose = cm.CameraPose((32, 24, -500), (32, 24, 30), (0.0, 1.0, 0.0))
    drag = AxisDrag(pose, VIEWPORT, (32, 24, 10), 60.0, 400, 300)
    assert drag.is_vertical
    assert drag.z(400, 300) == 10
    assert drag.z(400, 250) > drag.z(400, 280) > 10
    assert drag.z(400, -900) == 60 and drag.z(400, 900) == 0


def test_the_frame_itself_can_be_dragged_and_the_rest_orbits(view):
    view.scan.player.go_to(30)
    view.scan.update_look(mode="Single")
    width, height = view._dims[:2]
    centre = pixel(view, (width / 2, height / 2, view.scan._moving_z()))
    interactor = view.plotter.interactor
    mouse(view, QMouseEvent.MouseMove, centre, Qt.NoButton)
    assert interactor.cursor().shape() == Qt.OpenHandCursor
    mouse(view, QMouseEvent.MouseButtonPress, centre)
    assert interactor.cursor().shape() == Qt.ClosedHandCursor
    mouse(view, QMouseEvent.MouseButtonRelease, centre, Qt.NoButton)
    assert view.scan.player.position == pytest.approx(30, abs=0.01)  # no jump

    pose = view.camera.pose()
    mouse(view, QMouseEvent.MouseMove, (5, 5), Qt.NoButton)
    assert interactor.cursor().shape() == Qt.ArrowCursor
    mouse(view, QMouseEvent.MouseButtonPress, (5, 5))
    mouse(view, QMouseEvent.MouseMove, (60, 20))
    mouse(view, QMouseEvent.MouseButtonRelease, (60, 20), Qt.NoButton)
    view.camera.finish()
    assert view.camera.pose() != pose
    assert view.scan.player.position == pytest.approx(30, abs=0.01)


def test_a_covered_frame_cannot_be_grabbed(view):
    """In Whole, solid planes hide it, so a drag there turns the volume."""
    view.scan.update_look(mode="Whole", front=None)
    view.scan.player.go_to(30)
    width, height = view._dims[:2]
    centre = pixel(view, (width / 2, height / 2, view.scan._moving_z()))
    assert view.scan.hover(*centre, VIEWPORT) is None
    assert view.scan.hover(*handle(view), VIEWPORT) == Qt.OpenHandCursor


def test_keys_work_only_during_a_scan(view):
    view.show()
    view.activateWindow()
    assert QTest.qWaitForWindowActive(view)
    player = view.scan.player
    view.setFocus()
    for key, modifier, expected in (
            (Qt.Key_End, Qt.NoModifier, N - 1), (Qt.Key_Left, Qt.NoModifier, N - 2),
            (Qt.Key_Left, Qt.ShiftModifier, N - 12), (Qt.Key_Home, Qt.NoModifier, 0),
            (Qt.Key_Right, Qt.ShiftModifier, 10), (Qt.Key_Right, Qt.NoModifier, 11)):
        QTest.keyClick(view, key, modifier)
        assert player.position == expected
    QTest.keyClick(view, Qt.Key_Space)
    assert player.is_playing()
    QTest.keyClick(view, Qt.Key_Space)
    assert not player.is_playing()
    view.set_scanning(False)
    stopped = player.position
    QTest.keyClick(view, Qt.Key_End)
    QTest.keyClick(view, Qt.Key_Space)
    assert player.position == stopped and not player.is_playing()


def test_hiding_the_view_pauses(view):
    view.show()
    run_interface(0.02)
    view.scan.player.play()
    view.hide()
    assert not view.scan.player.is_playing()


# --- the player ---------------------------------------------------------------------

class Clock:
    now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def player(qapp):
    player = ScanPlayer(clock=Clock())
    player.set_count(61)
    yield player
    player.pause()


def after(player, seconds):
    player._clock.now += seconds
    player.tick()
    return player.position


def test_time_and_not_ticks_moves_the_scan(player):
    player.play()
    assert after(player, 1.5) == pytest.approx(15)  # one late tick
    for _ in range(15):
        after(player, 0.1)
    assert player.position == pytest.approx(30)


def test_controls_take_effect_on_the_next_tick(player):
    player.set_repeat(BOUNCE)
    player.play()
    after(player, 2)
    player.set_speed(30)
    assert player.position == pytest.approx(20)  # no jump
    assert after(player, 0.5) == pytest.approx(35)
    after(player, 1.0)  # turned round at 60
    assert player.position == pytest.approx(55)
    player.set_repeat(LOOP)
    assert after(player, 0.1) == pytest.approx(58)
    assert after(player, 0.1) == pytest.approx(1)
    player.set_repeat(ONCE)
    assert after(player, 10) == 60
    assert not player.is_playing()


def test_speed_changes_keep_the_way_back(player):
    player.play()
    after(player, 7)  # on the way back
    assert player.position == pytest.approx(50)
    player.set_speed(20)
    assert after(player, 1) == pytest.approx(30)


def test_play_again_from_the_end(player):
    player.set_repeat(ONCE)
    player.go_to(60)
    player.play()
    assert after(player, 1) == pytest.approx(10)
    player.play(backwards=True)
    assert after(player, 0.5) == pytest.approx(5)


# --- old results ----------------------------------------------------------------------

def test_the_crop_of_old_results_comes_from_their_settings():
    size = {"width": 100, "height": 50, "depth": 9}
    result = {"dimensions": size, "face_paths": {"front": "f"}}
    restore_crop(result, {"start": 5, "end": 45, "skip": 5},
                 {"border_left": 12, "border_top": 7})
    assert result["crop"] == {"x": 12, "y": 7, "width": 100, "height": 50}
    assert (result["initial_frame"], result["sampling_rate"]) == (5, 5)

    tube = {"dimensions": {"width": 80, "height": 80}, "face_paths": {"surface": "s"}}
    restore_crop(tube, {"start": 0}, {"center_x": 50, "center_y": 60, "radius": 40})
    assert tube["crop"] == {"x": 10, "y": 20, "width": 80, "height": 80}

    for unknown in ({"face_paths": {"front": "f"}, "dimensions": size},
                    {"image_path": "x"}):
        restore_crop(unknown, {"start": 0}, {})
        assert "crop" not in unknown
