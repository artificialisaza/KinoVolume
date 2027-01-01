"""Mouse, wheel, trackpad and keys over the 3D view."""

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import (
    QKeyEvent, QMouseEvent, QNativeGestureEvent, QPointingDevice, QWheelEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSpinBox

from tests.conftest import wait
from ui.preview import camera_math as cm
from utils import preferences

NONE = Qt.NoModifier


@pytest.fixture
def view(preview3d):
    preview3d.resize(800, 600)
    preview3d.plotter.interactor.resize(800, 600)
    faces = {side: np.full((90, 160, 3), 200, np.uint8) for side in ("front", "back")}
    faces["left"] = faces["right"] = np.full((90, 100, 3), 120, np.uint8)
    faces["top"] = faces["bottom"] = np.full((100, 160, 3), 60, np.uint8)
    preview3d.begin_scene("a")
    preview3d.display_cuboid(faces, {"width": 160, "height": 90, "depth": 100})
    return preview3d


def pose(view):
    return view._camera_pose()


def show(view):
    """Shown and active: the first try can get lost behind a window that has just closed."""
    view.show()
    wait(lambda: view.activateWindow() or view.isActiveWindow())


def rest(view):
    """Let the camera arrive at its goal at once."""
    view.camera.finish()
    return pose(view)


def send(view, event):
    QApplication.sendEvent(view.plotter.interactor, event)
    return event


def wheel(view, x=400, y=300, angle=(0, 0), pixels=(0, 0), modifiers=NONE,
          phase=Qt.NoScrollPhase):
    at = QPointF(x, y)
    return send(view, QWheelEvent(
        at, at, QPoint(*pixels), QPoint(*angle), Qt.NoButton, modifiers, phase, False))


def pinch(view, value, x=400, y=300):
    at = QPointF(x, y)
    return send(view, QNativeGestureEvent(
        Qt.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(), 2, at, at, at,
        value, QPointF()))


def drag(view, dx, dy, button=Qt.LeftButton, modifiers=NONE, release=True):
    def mouse(kind, at, held):
        send(view, QMouseEvent(kind, at, at, button, held, modifiers))
    mouse(QMouseEvent.MouseButtonPress, QPointF(400, 300), button)
    mouse(QMouseEvent.MouseMove, QPointF(400 + dx, 300 + dy), button)
    if release:
        mouse(QMouseEvent.MouseButtonRelease, QPointF(400 + dx, 300 + dy), Qt.NoButton)


def test_a_notch_zooms_eight_percent_with_the_same_lens(view):
    before = pose(view)
    assert wheel(view, angle=(0, 120)).isAccepted()
    assert view.camera.is_moving()       # not in one jump
    after = rest(view)
    assert after.distance == pytest.approx(before.distance / 1.08)
    assert after.view_angle == 30
    wheel(view, angle=(0, -120))
    assert np.allclose(rest(view).position, before.position)


def test_pinching_zooms_towards_the_pointer(view):
    before = pose(view)
    point = cm.point_under(before, 650, 150, (800, 600))
    for _ in range(5):
        pinch(view, 0.1, 650, 150)
    after = rest(view)
    assert after.distance == pytest.approx(before.distance / 1.1 ** 5)
    assert np.allclose(cm.point_under(after, 650, 150, (800, 600)), point)
    assert after.view_angle == 30


def test_two_fingers_turn_the_volume(view):
    before = pose(view)
    wheel(view, pixels=(40, 0), angle=(320, 0), phase=Qt.ScrollUpdate)
    after = rest(view)
    assert after.distance == pytest.approx(before.distance)
    assert cm.angles(after)[0] == pytest.approx(cm.angles(before)[0] - 10)


def test_scrolling_moves_with_shift_and_zooms_with_control(view):
    before = pose(view)
    wheel(view, pixels=(40, 10), phase=Qt.ScrollUpdate, modifiers=Qt.ShiftModifier)
    moved = rest(view)
    assert np.allclose(moved.axes()[2], before.axes()[2]) and moved.focal != before.focal
    wheel(view, pixels=(0, 40), phase=Qt.ScrollUpdate, modifiers=Qt.ControlModifier)
    assert rest(view).distance < moved.distance


def test_momentum_is_ignored(view):
    before = pose(view)
    wheel(view, pixels=(900, 300), phase=Qt.ScrollMomentum)
    assert not view.camera.is_moving() and pose(view) == before


def test_settings_change_zooming_and_are_remembered(view):
    from ui.preview.navigation import NavigationSettings

    def choose(**values):                                   # as the settings do
        for name, value in values.items():
            preferences.put(name, value)
        NavigationSettings.follow()

    before = pose(view).distance
    choose(invert_zoom=True)
    wheel(view, angle=(0, 120))
    assert rest(view).distance == pytest.approx(before * 1.08)
    choose(invert_zoom=False, scroll_zooms=True, zoom_speed=2.0)
    middle = pose(view).distance
    wheel(view, pixels=(0, 20), phase=Qt.ScrollUpdate)
    assert rest(view).distance == pytest.approx(middle / np.exp(0.2))
    again = NavigationSettings()
    assert (again.zoom_speed, again.invert_zoom, again.scroll_zooms) == (2.0, False, True)


@pytest.mark.parametrize("button, modifiers, changes", [
    (Qt.LeftButton, NONE, "direction"), (Qt.LeftButton, Qt.ShiftModifier, "focal"),
    (Qt.MiddleButton, NONE, "focal"), (Qt.RightButton, NONE, "distance"),
    (Qt.LeftButton, Qt.ControlModifier, "roll")])
def test_dragging(view, button, modifiers, changes):
    before = pose(view)
    drag(view, 40, 20, button, modifiers)
    after = rest(view)
    changed = {
        "direction": not np.allclose(after.axes()[2], before.axes()[2]),
        "focal": not np.allclose(after.focal, before.focal),
        "distance": after.distance != pytest.approx(before.distance),
        "roll": abs(cm.angles(after)[2]) > 1,
    }
    assert [name for name, yes in changed.items() if yes] == [changes]
    assert after.view_angle == 30


def test_the_volume_follows_the_hand(view):
    view.show_view("front")
    rest(view)
    drag(view, 40, 20)
    yaw, pitch, _ = cm.angles(rest(view))
    assert yaw == pytest.approx(-10) and pitch == pytest.approx(5)


def test_double_click_centres_on_what_is_there(view):
    view.show_view("front")
    before = rest(view)
    at = QPointF(500, 260)
    send(view, QMouseEvent(QMouseEvent.MouseButtonDblClick, at, at, Qt.LeftButton,
                           Qt.LeftButton, NONE))
    after = rest(view)
    wanted = cm.point_under(before, 500, 260, (800, 600))
    # The front face is nearer than the focal point, so it's a little less far
    assert after.focal[2] == pytest.approx(0, abs=0.1)
    offset = np.subtract(wanted, before.focal)[:2]
    share = np.subtract(after.focal, before.focal)[:2] / offset
    assert share[0] == pytest.approx(share[1], abs=0.02) and 0.7 < share[0] < 1

    send(view, QMouseEvent(QMouseEvent.MouseButtonDblClick, QPointF(5, 5), QPointF(5, 5),
                           Qt.LeftButton, Qt.LeftButton, NONE))
    assert not view.camera.is_moving()


def test_keys_dont_reach_vtk(view):
    seen = []
    view.plotter.interactor.keyPressEvent = seen.append
    for key, text in ((Qt.Key_Q, "q"), (Qt.Key_W, "w")):
        send(view, QKeyEvent(QKeyEvent.KeyPress, key, NONE, text))
    assert not seen


@pytest.mark.parametrize("key, name", [("1", "front"), ("2", "back"), ("3", "left"),
                                       ("4", "right"), ("5", "top"), ("6", "bottom")])
def test_number_keys_choose_a_view(view, key, name):
    show(view)
    QTest.keyClick(view, key)
    yaw, pitch, roll = cm.angles(rest(view))
    assert pitch == pytest.approx(cm.VIEWS[name][1], abs=1e-3)
    if abs(pitch) < 80:
        assert np.cos(np.radians(yaw - cm.VIEWS[name][0])) == pytest.approx(1)
    assert roll == pytest.approx(0, abs=1e-3)


def test_reset_brings_everything_back(view):
    show(view)
    start = pose(view)
    drag(view, 90, 60, Qt.LeftButton, Qt.ControlModifier)
    drag(view, 90, 60)
    pinch(view, 0.7, 100, 100)
    QTest.keyClick(view, "P")
    changed = rest(view)
    assert changed.parallel and view.is_on("parallel")
    QTest.keyClick(view, "0")
    after = rest(view)
    assert np.allclose(after.position, start.position) and np.allclose(after.up, start.up)
    assert not after.parallel and after.view_angle == start.view_angle
    assert not view.is_on("parallel")


def test_an_untouched_volume_stays_whole_in_another_window(view):
    show(view)
    picture = view.plotter.interactor
    for width, height in ((1000, 300), (300, 600), (800, 600)):
        picture.resize(width, height)
        assert cm.is_close(pose(view), cm.home(view.dims(), width / height))
    view.camera.jump(cm.dolly(pose(view), 2))
    nearer = pose(view)
    picture.resize(300, 600)
    assert pose(view) == nearer


def test_digits_in_a_box_stay_there(view):
    show(view)
    box = QSpinBox(view)
    box.show()
    box.setFocus()
    before = pose(view)
    QTest.keyClick(box.lineEdit() if hasattr(box, "lineEdit") else box, "5")
    assert not view.camera.is_moving() and pose(view) == before


def test_nothing_runs_while_the_view_is_still(view):
    assert not view.camera.is_moving()
    view.set_spinning(True)
    assert view.camera.is_moving()
    view.set_spinning(False)
    view.camera.finish()
    view.camera.tick()
    assert not view.camera.is_moving()


def test_dragging_holds_a_spinning_volume(view):
    view.set_spinning(True)
    drag(view, 0, 0, release=False)
    view.camera.tick()
    assert not view.camera.is_moving()
    drag(view, 0, 0)
    assert view.camera.is_moving()


def test_spin_panel(view):
    panel = view._spin_panel
    view.bar.buttons["spin"].click()
    assert not panel.isHidden() and view.camera.is_spinning()
    assert panel.duration.text() == "One turn in 18 s"
    panel.speed.setValue(-20)
    assert view.camera.spin_speed == -20
    panel.speed.setValue(0)
    assert panel.duration.text() == "Standing still"
    panel.speed.setValue(60)
    panel.swing.setChecked(True)
    assert panel.duration.text() == "There and back in 2 s"
    panel.play.click()
    assert not view.camera.is_spinning() and not panel.isHidden()
    panel.closed.emit()
    assert panel.isHidden() and not view.bar.buttons["spin"].isChecked()


def test_a_redraw_keeps_the_whole_pose(view):
    view.camera.set_parallel(True)
    drag(view, 50, 20)
    pinch(view, 0.5)
    before = rest(view)
    view._invert_time()
    after = pose(view)
    assert np.allclose(before.position, after.position) and after.parallel


def test_another_scene_starts_as_usual(view):
    start = pose(view)
    view.camera.set_parallel(True)
    view.set_spinning(True)
    _, args, kwargs = view._last_display_call
    view.begin_scene("b")
    view.display_cuboid(*args, **kwargs)
    assert pose(view) == start and not view.camera.is_moving()
