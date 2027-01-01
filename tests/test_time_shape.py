"""Time that isn't a straight line: where the frames stand, and what follows from it."""

import math
from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from export import time_shape
from export.fill_scene import build_layout
from export.time_shape import (
    ARC, KINDS, PATH, SNAIL, STAIRS, STRAIGHT, TWIST, WAVE, TimeShape, bounds, drawn, placed,
)
from tests.conftest import show_fill
from ui.preview import camera_math as cm
from ui.preview.look import clean, put, take
from ui.preview.scan_drag import LineDrag
from ui.widgets.shape_controls import ShapeControls

W, H, D = 160.0, 120.0, 64.0
BENT = [TimeShape.of(kind, upwards=upwards, other_way=other)
        for kind in KINDS if kind != STRAIGHT
        for upwards, other in ((False, False), (True, False), (False, True))]
NAMES = [f"{s.kind}{'-up' * s.upwards}{'-other' * s.other_way}" for s in BENT]


def z(n=60):
    return np.linspace(0, D, n)


# --- the line -------------------------------------------------------------------------

@pytest.mark.parametrize("shape", BENT, ids=NAMES)
def test_frames_keep_their_size_and_fill_the_box(shape):
    frames = placed(shape, W, H, D, z(300))
    assert np.allclose(np.einsum("nji,njk->nik", frames.turns, frames.turns), np.eye(3))
    assert np.allclose(np.linalg.det(frames.turns), 1)  # turned, never mirrored
    corners = frames.corners(W, H).reshape(-1, 3)
    assert corners.min(axis=0) == pytest.approx([0, 0, 0], abs=0.6)
    assert corners.max(axis=0) == pytest.approx(bounds(shape, W, H, D), abs=0.6)


@pytest.mark.parametrize("shape", BENT, ids=NAMES)
def test_neighbours_never_cut_through_each_other(shape):
    """Every corner of a frame is behind the frame before."""
    frames = placed(shape, W, H, D, z(200))
    ways = np.einsum("nkj,nj->nk", frames.corners(W, H)[1:] - frames.centres[:-1, None],
                     frames.turns[:-1, :, 2])
    assert ways.min() > 0


@pytest.mark.parametrize("shape", BENT, ids=NAMES)
def test_the_first_frame_looks_as_ever_and_no_bend_is_straight(shape):
    if shape.kind not in (WAVE, PATH, STAIRS):
        assert np.allclose(placed(shape, W, H, D, [0]).turns[0], np.eye(3), atol=1e-6)
    none = replace(shape, amount=0.0)
    assert none.is_straight and bounds(none, W, H, D) == (W, H, D)
    assert np.allclose(placed(none, W, H, D, z()).centres,
                       time_shape.straight(W, H, z()).centres)


def test_a_full_circle_comes_back_and_a_spiral_keeps_its_rounds_apart():
    ring = placed(TimeShape(ARC, 360.0), W, H, D, [0, D / 2, D])
    assert np.allclose(ring.centres[0], ring.centres[2], atol=0.01 * W)
    assert ring.turns[1][:, 2] == pytest.approx([0, 0, -1], abs=1e-6)
    snail = placed(TimeShape(SNAIL, 1080.0), W, H, D, z(3000)).centres
    along = np.arange(len(snail))
    turned = placed(TimeShape(SNAIL, 1080.0), W, H, D, z(3000)).turns[:, :, 2]
    angle = np.unwrap(np.arctan2(turned[:, 0], turned[:, 2]))
    later = np.interp(np.abs(angle) + 2 * np.pi, np.abs(angle), along)
    first = np.abs(angle) < np.abs(angle[-1]) - 2 * np.pi - 0.01
    apart = np.linalg.norm(snail[later[first].astype(int)] - snail[first], axis=1)
    assert apart.min() > W


def test_a_drawn_line_is_followed_whatever_its_size():
    line = [(0, 0), (0, 50), (50, 50)]     # away, then to the right
    path = drawn(line)
    assert len(path) == 64 and path == drawn(np.array(line) * 7 + 3)
    way = placed(TimeShape(PATH, 100.0, path=path), W, H, D, z()).turns[:, :, 2]
    assert way[0] == pytest.approx([0, 0, 1], abs=0.05)
    # The viewer of the first frame has +x on the left
    assert way[-1] == pytest.approx([-1, 0, 0], abs=0.05)
    assert drawn([(1, 1)]) == drawn([(2, 2), (2, 2)]) == ()


def test_damaged_shapes_of_a_file():
    good = TimeShape(WAVE, 40.0, True, True, 5)
    assert time_shape.from_json(good.to_json()) == good
    own = TimeShape.of(PATH)
    assert time_shape.from_json(own.to_json()).kind == PATH
    assert time_shape.from_json({"kind": ARC, "amount": 9999}).amount == 360
    for bad in (None, [], {}, {"kind": "knot"}, {"kind": []}, {"kind": ARC, "amount": "x"},
                {"kind": ARC, "amount": math.nan}, {"kind": PATH, "path": [1, 2]},
                {"kind": PATH, "path": [[0, math.inf], [1, 1]]}):
        with pytest.raises(ValueError):
            time_shape.from_json(bad)


@pytest.mark.parametrize("shape", BENT, ids=NAMES)
def test_quaternions_turn_the_same_way(shape):
    for turn in placed(shape, W, H, D, z(20)).turns:
        w, x, y, q = time_shape.quaternion(turn)
        assert np.allclose(np.array([
            [1 - 2 * (y * y + q * q), 2 * (x * y - q * w), 2 * (x * q + y * w)],
            [2 * (x * y + q * w), 1 - 2 * (x * x + q * q), 2 * (y * q - x * w)],
            [2 * (x * q - y * w), 2 * (y * q + x * w), 1 - 2 * (x * x + y * y)]]), turn)


# --- in the 3D view -----------------------------------------------------------------------

@pytest.fixture
def view(preview3d, make_frames):
    folder, dims = make_frames(count=24)
    preview3d.begin_scene("a")
    preview3d.scan.set_result({"fill_mode": True, "frames_dir": folder})
    show_fill(preview3d, folder, dims, spacing=2.0)
    return preview3d


def corners_on_screen(view):
    """Of the real planes on the graphics card, by frame."""
    found = {}
    for index, z_ in view._fill._z.items():
        actor, = view._fill.actors_of([index])
        low, high = np.array(actor.GetBounds()).reshape(3, 2).T
        found[index] = low, high
    return found


@pytest.mark.parametrize("shape", BENT[::3] + [TimeShape()], ids=lambda s: s.kind)
def test_planes_and_box_are_where_the_layout_says(view, shape):
    view.set_time_shape(shape)
    layout = view.fill_view()[1]
    assert layout.shape == shape and view.dims() == layout.box
    wanted = layout.placed().corners(layout.width, layout.height)
    for (low, high), corners in zip(corners_on_screen(view).values(), wanted):
        assert low == pytest.approx(corners.min(axis=0), abs=1e-3)
        assert high == pytest.approx(corners.max(axis=0), abs=1e-3)


def test_a_bend_and_back_leaves_the_same_picture(view):
    def picture():
        view.update_planes()
        view.plotter.render()
        return view.plotter.screenshot(return_img=True)
    before, pose = picture(), view.camera.pose()
    view.set_time_shape(TimeShape.of(TWIST))
    assert np.abs(picture().astype(int) - before).max() > 50
    view.set_time_shape(TimeShape())
    assert cm.is_close(view.camera.pose(), pose)
    assert np.array_equal(picture(), before)


@pytest.mark.parametrize("shape", BENT[::3], ids=lambda s: s.kind)
def test_see_through_frames_are_drawn_from_far_to_near(view, shape):
    view.set_time_shape(shape)
    view.set_opacity(0.5)
    for yaw in (0, 80, 200):
        view.camera.jump(cm.orbit(cm.home(view.dims()), yaw, 15))
        view.update_planes()
        assert not view.is_peeling()
        props = [prop for prop in view.plotter.renderer.GetViewProps()]
        frames = view._fill_layout.frame_indices
        order = sorted(frames, key=lambda i: props.index(view._fill.actors_of([i])[0]))
        away = np.linalg.norm(view._fill_layout.placed().centres
                              - view.camera.pose().position, axis=1)
        assert all(np.diff(away[order]) <= 1e-6)


@pytest.mark.parametrize("shape", BENT[::3], ids=lambda s: s.kind)
@pytest.mark.parametrize("yaw", [0, 130])
def test_the_travelling_frame_follows_the_mouse_along_the_line(view, shape, yaw):
    view.set_time_shape(shape)
    view.set_scanning(True)
    scan, size = view.scan, (800, 600)
    scan.player.go_to(0)
    view.camera.jump(cm.orbit(cm.home(view.dims()), yaw, 20))

    def pixel(place):
        return cm.project(view.camera.pose(), scan.handle_at(place), size)[0][0]
    way = [pixel(place) for place in np.linspace(0, view._fill_layout.depth, 80)]
    assert scan.grab(*way[0], size)
    for at in way:
        scan.drag(*at)
        assert np.hypot(*(pixel(scan._moving_z()) - at)) < 2
    scan.release()
    assert scan.player.position == pytest.approx(scan.player.n - 1, abs=0.2)


def test_a_line_towards_the_viewer_is_moved_up_and_down():
    pose = cm.CameraPose((0, 0, -500), (0, 0, 0), (0.0, 1.0, 0.0))
    places = np.linspace(0, 60, 50)
    points = np.column_stack([0 * places, 0 * places, places])
    drag = LineDrag(pose, (800, 600), points, places, 10.0, 400, 300)
    assert drag.is_vertical and drag.z(400, 300) == 10
    assert 10 < drag.z(400, 280) < drag.z(400, 250)
    assert drag.z(400, -900) == 60 and drag.z(400, 900) == 0


def test_half_a_frame_is_cut_through_its_own_middle(view):
    view.set_time_shape(TimeShape(ARC, 180.0))
    view.set_scanning(True)
    view.scan.update_look(mode="Whole", front="cut")
    view.scan.player.go_to(20)
    layout, halves = view.fill_view()[1], view.scan.halved()
    frames = layout.placed()
    assert halves
    for actor, (point, normal) in halves.items():
        plane = next(i for i in layout.frame_indices if actor in view._fill.actors_of([i]))
        assert point == pytest.approx(frames.centres[plane])
        assert normal == pytest.approx(-frames.turns[plane][:, 0])


@pytest.mark.parametrize("shape, name", [
    (TimeShape(ARC, 360.0), "top"), (TimeShape(ARC, 360.0), "bottom"),
    (TimeShape(ARC, 360.0, upwards=True), "left"), (TimeShape(TWIST, 90.0), "right")])
@pytest.mark.parametrize("parallel", [False, True])
def test_no_view_shows_only_edges(view, shape, name, parallel):
    view.set_time_shape(shape)
    view.camera.set_parallel(parallel)
    view.camera.finish()
    view.camera.jump(cm.view(name, view.dims(), view.camera.goal(), 4 / 3, view.pictures()))
    view.update_planes()
    view.plotter.render()
    picture = view.plotter.screenshot(return_img=True).astype(int)
    assert (np.abs(picture - picture[0, 0]).max(-1) > 40).mean() > 0.05


# --- looks and moves --------------------------------------------------------------------------

def test_a_look_carries_the_shape(view):
    view.set_time_shape(TimeShape(WAVE, 30.0, waves=4))
    look = take(view)
    assert clean(look) == look
    view.set_time_shape(TimeShape())
    put(view, {"shape": look["shape"]})
    assert view.time_shape() == TimeShape(WAVE, 30.0, waves=4)
    assert "shape" not in clean({**look, "shape": {"kind": "knot"}})


def test_a_move_can_bend_time_and_gives_it_back(view):
    view.set_time_shape(TimeShape(ARC, 200.0))
    dims, pose = view.dims(), view.camera.goal()
    view.set_moves(True)
    panel = view.moves_panel
    panel.use_preset("Roll up")
    panel.seek(0.0)
    assert view.bend() == 0 and view.dims()[0] == view._fill_layout.width
    panel.seek(4.0)
    assert view.bend() == pytest.approx(200)
    assert view.dims() == pytest.approx(dims)
    view.set_moves(False)
    assert view.time_shape() == TimeShape(ARC, 200.0) and view.dims() == dims
    assert cm.is_close(view.camera.goal(), pose)


def test_another_shape_during_a_move_stays(view):
    view.set_moves(True)
    panel = view.moves_panel
    panel.use_preset("Turntable")
    before = panel.move_now
    view._shape_controls.changed.emit(TimeShape(SNAIL, 700.0))
    assert panel.move_now.dims == pytest.approx(view.dims())
    far, near = panel.move_now.keyframes[0].pose, before.keyframes[0].pose
    assert far.distance > 1.5 * near.distance
    panel.seek(3.0)
    view.set_moves(False)
    assert view.time_shape() == TimeShape(SNAIL, 700.0)


def test_keyframes_remember_the_bend(view):
    view.set_moves(True)
    panel = view.moves_panel
    panel.add_keyframe()
    view._shape_controls.changed.emit(TimeShape(ARC, 90.0))
    panel.add_keyframe()
    assert [k.bend for k in panel.move_now.keyframes] == [0.0, 90.0]
    panel.seek(panel.move_now.keyframes[1].t / 2)
    assert 0 < view.bend() < 90


@pytest.mark.parametrize("shape", [TimeShape(ARC, 300.0), TimeShape(ARC, 300.0, upwards=True),
                                   TimeShape.of(TWIST), TimeShape.of(STAIRS)],
                         ids=["arc", "up", "twist", "stairs"])
def test_the_flight_follows_the_line_and_looks_ahead(view, shape):
    view.set_time_shape(shape)
    move = view.moves_panel
    view.set_moves(True)
    move.use_preset("Fly through time")
    flight = move.move_now
    frames = view._fill_layout.placed(np.linspace(0, view._fill_layout.depth, 2000))
    size = max(view._fill_layout.width, view._fill_layout.height)
    poses = [flight.evaluate(t).pose for t in np.linspace(0, flight.length, 200)]
    into = frames.turns[0][:, 2]
    entered = next(i for i, pose in enumerate(poses)
                   if (pose.position - frames.centres[0]) @ into > 0)
    for pose in poses[entered:]:
        away = np.linalg.norm(frames.centres - pose.position, axis=1)
        nearest = int(np.argmin(away))
        assert away[nearest] < 0.06 * size
        assert -pose.axes()[2] @ frames.turns[nearest][:, 2] > 0.95
        assert pose.axes()[1] @ frames.turns[nearest][:, 1] > 0.9
    assert entered < 140
    # Never a jump, not even over the top of a loop
    steps = [np.degrees(np.arccos(np.clip(a.axes()[2] @ b.axes()[2], -1, 1)))
             for a, b in zip(poses, poses[1:])]
    assert max(steps) < 15


# --- the controls ---------------------------------------------------------------------------------

@pytest.fixture
def controls(qapp):
    widget = ShapeControls()
    widget.show()
    yield widget
    widget.details.hide()
    widget.close()


def choose(controls, kind):
    controls.kind.setCurrentIndex(controls.kind.findData(kind))
    controls.kind.activated.emit(controls.kind.currentIndex())


def test_choosing_a_shape_starts_with_its_usual_bend(controls):
    seen = []
    controls.changed.connect(seen.append)
    assert controls.value().is_straight and not controls.amount.isVisible()
    choose(controls, ARC)
    assert seen == [TimeShape.of(ARC)] and controls.amount.isVisible()
    controls.amount.setValue(77)
    controls.other_way.setChecked(True)
    choose(controls, TWIST)
    assert controls.value() == TimeShape(TWIST, 180.0, other_way=True)
    choose(controls, ARC)
    assert controls.value() == TimeShape(ARC, 77.0, other_way=True)  # as it was left
    QTest.mouseDClick(controls.amount, Qt.LeftButton)
    assert controls.value().amount == KINDS[ARC].usual
    count = len(seen)
    controls.set_value(TimeShape.of(WAVE, waves=5))
    assert len(seen) == count and controls.waves.value() == 5


def test_a_line_drawn_with_the_mouse(controls):
    choose(controls, PATH)
    assert controls.details.isVisible() and controls.pad.isVisibleTo(controls.details)
    pad = controls.pad

    def draw(*points):
        QTest.mousePress(pad, Qt.LeftButton, pos=QPointF(*points[0]).toPoint())
        for point in points[1:]:
            QTest.mouseMove(pad, QPointF(*point).toPoint())
        QTest.mouseRelease(pad, Qt.LeftButton, pos=QPointF(*points[-1]).toPoint())
    draw((20, 200), (20, 110), (20, 20), (110, 20), (200, 20))
    path = controls.value().path
    assert path[0] == (0, 0) and path[-1] == (1, 1)      # up on the sheet is away
    assert max(p[1] - p[0] for p in path) == pytest.approx(1, abs=0.05)
    draw((50, 50), (52, 51))
    assert controls.value().path == path                 # that was only a click


def test_a_layout_without_a_shape_is_what_it_was():
    layout = build_layout(W, H, 30, 30)
    assert layout.box == (W, H, layout.depth)
    assert np.allclose(layout.placed().matrices(W, H)[:, :3, 3],
                       [(0, 0, z_) for z_ in layout.z])
