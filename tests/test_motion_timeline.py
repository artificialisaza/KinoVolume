"""Moves as data: exact at keyframes, smooth between them, the same after saving."""

import json
from dataclasses import replace

import numpy as np
import pytest

from tests.test_camera_math import same
from ui.preview import camera_math as cm
from ui.preview.camera_controller import CameraController
from ui.preview.motion_timeline import (
    EASINGS, FLOW, Keyframe, Move, MoveShelf, State, from_json, to_json,
)
from ui.preview.move_presets import PRESETS, Scene, make

DIMS = (160.0, 90.0, 200.0)


def look(yaw, pitch=20.0, size=300.0, focal=(80, 45, 100), roll=0.0):
    return cm.from_angles(focal, size, yaw, pitch, roll)


def some_move(easing, loop=False):
    return Move(length=10, loop=loop, dims=DIMS, keyframes=(
        Keyframe(0, look(0), 0.0, 1.0, 1.0, easing),
        Keyframe(2, look(170, 40, 200), 0.4, None, 0.5, easing),
        Keyframe(5, look(-150, 60, 500, (90, 40, 20), 10), 0.7, 4.0, 0.5, easing),
        Keyframe(8, look(-60, -10), 0.2, 0.5, None, easing)))


@pytest.mark.parametrize("loop", [False, True])
@pytest.mark.parametrize("easing", EASINGS)
def test_keyframes_are_met_exactly(easing, loop):
    move = some_move(easing, loop)
    for keyframe in move.keyframes:
        state = move.evaluate(keyframe.t)
        assert state.pose is keyframe.pose
        for name in ("scan", "spacing", "opacity"):
            if getattr(keyframe, name) is not None:
                assert getattr(state, name) == getattr(keyframe, name)


def numbers(state):
    pose = state.pose
    return np.array([*np.array(pose.position) / 100, *np.array(pose.focal) / 100, *pose.up,
                     state.scan, state.spacing, state.opacity])


@pytest.mark.parametrize("loop", [False, True])
@pytest.mark.parametrize("easing", [name for name in EASINGS if name != "Hold"])
def test_there_are_no_jumps(easing, loop):
    move = some_move(easing, loop)
    end = 10 if loop else 9.99
    fine = [numbers(move.evaluate(t)) for t in np.linspace(0, end, 4001)]
    assert np.abs(np.diff(fine, axis=0)).max() < 0.03
    if loop:
        assert np.allclose(fine[0], fine[-1])


def test_hold_stays_and_jumps():
    move = some_move("Hold")
    assert move.evaluate(1.999).scan == 0 and move.evaluate(2).scan == 0.4
    same(move.evaluate(1.999).pose, move.keyframes[0].pose)


def test_flow_does_not_stop_at_keyframes_nor_overshoot():
    def speed(easing, t):
        move = Move(length=6, keyframes=tuple(
            Keyframe(2 * i, look(30.0 * i), i / 3, easing=easing) for i in range(4)))
        a, b = move.evaluate(t - 0.01), move.evaluate(t + 0.01)
        return (np.linalg.norm(np.subtract(a.pose.position, b.pose.position)),
                b.scan - a.scan)
    assert min(speed(FLOW, 2)) > 10 * min(speed("Smooth", 2))
    move = Move(length=9, keyframes=tuple(
        Keyframe(3 * i, scan=s, easing=FLOW) for i, s in enumerate((0, 1, 1, 0))))
    scans = [move.evaluate(t).scan for t in np.linspace(0, 9, 400)]
    assert min(scans) >= 0 and max(scans) <= 1


def test_a_flowing_loop_keeps_turning_across_its_seam():
    move = Move(length=8, loop=True, keyframes=tuple(
        Keyframe(2 * i, look(90.0 * i), easing=FLOW) for i in range(4)))
    yaws = np.unwrap([cm.angles(move.evaluate(t).pose)[0] for t in np.linspace(0, 8, 81)],
                     period=360)
    assert yaws[-1] - yaws[0] == pytest.approx(360)
    assert np.allclose(np.diff(yaws), 4.5, atol=1e-6)


def test_a_turn_goes_the_short_way():
    move = Move(length=1, keyframes=(Keyframe(0, look(170), easing="Linear"),
                                     Keyframe(1, look(-170))))
    assert abs(cm.angles(move.evaluate(0.5).pose)[0]) == pytest.approx(180)


def test_the_subject_keeps_its_size_while_the_lens_changes():
    near = cm.from_angles((0, 0, 0), 100, 20, 10, view_angle=60)
    far = cm.from_angles((0, 0, 0), 100 * np.tan(np.radians(30)) / np.tan(np.radians(4)),
                         20, 10, view_angle=8)
    for easing in ("Linear", FLOW):
        move = Move(length=1, keyframes=(Keyframe(0, near, easing=easing), Keyframe(1, far)))
        for t in np.linspace(0, 1, 9):
            pose = move.evaluate(t).pose
            assert pose.parallel_scale == pytest.approx(near.parallel_scale)
            assert 8 <= pose.view_angle <= 60


def test_what_a_move_does_not_say_stays_free():
    assert Move(keyframes=(Keyframe(1, scan=0.3),)).evaluate(5) == State(scan=0.3)
    assert Move().evaluate(3) == State()
    assert not Move().uses("scan") and some_move("Linear").uses("scan")


def test_video_frames_of_a_move():
    move = some_move("Linear", loop=True)
    times = move.times(30)
    assert len(times) == 300 and times[0] == 0 and times[-1] == pytest.approx(10 - 1 / 30)
    times = replace(move, loop=False).times(25)
    assert len(times) == 250 and times[-1] == 10


def test_changing_keyframes():
    move = Move(length=10).with_keyframe(Keyframe(4, scan=0.1)).with_keyframe(
        Keyframe(1, scan=0.2)).with_keyframe(Keyframe(4, scan=0.9))
    assert [(k.t, k.scan) for k in move.keyframes] == [(1, 0.2), (4, 0.9)]
    assert move.moved(0, 4) is move  # not onto another one
    assert [k.scan for k in move.moved(0, 99).keyframes] == [0.9, 0.2]
    assert move.moved(0, 99).keyframes[1].t == 10
    assert [k.t for k in move.stretched(5).keyframes] == [0.5, 2]
    assert [k.scan for k in move.without(0).keyframes] == [0.9]
    assert move.eased(1, "Hold").keyframes[1].easing == "Hold"


def test_another_volume_gets_the_same_view():
    move = some_move("Smooth")
    bigger = tuple(3 * d for d in DIMS)
    other = move.fitted_to(bigger)
    for a, b in zip(move.keyframes, other.keyframes):
        corners = np.array([[0, 0, 0], [160, 90, 200], [80, 45, 100]])
        assert np.allclose(cm.project(a.pose, corners, (800, 600))[0],
                           cm.project(b.pose, 3 * corners, (800, 600))[0])
    assert move.fitted_to(DIMS) == move


# --- files ---

def test_a_file_gives_the_same_move(tmp_path):
    path = str(tmp_path / "moves.json")
    move = replace(some_move(FLOW, True), name="Vuelta al río 川", look={"mode": "Peel"})
    MoveShelf(path).save(move)
    MoveShelf(path).save(replace(move, name="b", dims=None))
    shelf = MoveShelf(path)
    assert shelf.names() == ["b", "Vuelta al río 川"]
    assert shelf.get(move.name) == move
    shelf.delete("b")
    assert MoveShelf(path).names() == [move.name]


@pytest.mark.parametrize("content", ["{", "[]", '{"format": "other"}', json.dumps(
    {"format": "kinovolume-moves", "version": 99, "moves": []})])
def test_an_unreadable_file_is_kept(tmp_path, content):
    path = tmp_path / "moves.json"
    path.write_text(content)
    shelf = MoveShelf(str(path))
    assert shelf.names() == []
    shelf.save(Move(name="new"))
    assert (tmp_path / "moves.json.unreadable").read_text() == content
    assert MoveShelf(str(path)).names() == ["new"]


def test_nonsense_is_not_a_move():
    good = to_json(some_move("Linear"))
    assert from_json(json.loads(json.dumps(good))) == some_move("Linear")
    for change in ({"length": 0}, {"length": "x"}, {"keyframes": 3}, {"look": None},
                   {"keyframes": [{"t": 0, "easing": "Wobble"}]},
                   {"keyframes": [{"t": 0, "easing": "Hold", "pose": {"position": [1, 2]}}]}):
        with pytest.raises(ValueError):
            from_json({**good, **change})


def test_moves_are_not_saved_in_the_real_home(isolated_user_files):
    MoveShelf().save(Move(name="x"))
    assert (isolated_user_files / ".kinovolume_moves.json").exists()


# --- ready-made moves ---

def scene(aspect=16 / 9, **changes):
    return replace(Scene(DIMS, cm.home(DIMS), aspect, True, 1.0, 0.3, 180.0), **changes)


@pytest.mark.parametrize("aspect", [16 / 9, 1.0, 9 / 16])
@pytest.mark.parametrize("name", PRESETS)
def test_every_preset_moves_all_the_time(name, aspect):
    move = make(name, scene(aspect))
    assert move.name == name and move.dims == DIMS
    assert all(0 <= k.t <= move.length for k in move.keyframes)
    states = [move.evaluate(t) for t in np.linspace(0, move.length, 25)]
    still = sum(a == b for a, b in zip(states, states[1:]))
    assert still <= 8  # a rest at the start or the end
    if move.loop:
        same(states[0].pose, states[-1].pose, 1e-3)
        assert replace(states[0], pose=None) == replace(states[-1], pose=None)
    from_json(json.loads(json.dumps(to_json(move))))


@pytest.mark.parametrize("aspect", [16 / 9, 9 / 16])
@pytest.mark.parametrize("name", ["Turntable", "Orbit with scan", "Rise", "Accordion", "Swing",
                                  "Face to volume"])
def test_the_whole_volume_stays_in_the_picture(name, aspect):
    move = make(name, scene(aspect))
    size = (1600 * aspect, 1600)
    for t in np.linspace(0, move.length, 60):
        state = move.evaluate(t)
        depth = DIMS[2] * (state.spacing or 1)
        z = DIMS[2] / 2 + np.array([-depth, depth]) / 2
        corners = np.array(np.meshgrid((0, DIMS[0]), (0, DIMS[1]), z)).reshape(3, -1).T
        pixels, away = cm.project(state.pose, corners, size)
        assert away.min() > 0
        assert pixels.min() >= 0 and (pixels <= size).all(), t


def test_presets_say_what_they_need():
    plain = scene(can_scan=False, spacing=None, least=None, bend=None)
    assert {n for n, p in PRESETS.items() if p.missing(plain)} == {
        "Scan through", "Orbit with scan", "Accordion", "Build up", "Peel", "Dissolve",
        "Roll up"}
    with pytest.raises(ValueError, match="Fill"):
        make("Peel", plain)


def test_flying_through_time_ends_inside_the_volume():
    move = make("Fly through time", scene())
    assert move.evaluate(0).pose.position[2] < 0
    assert 0.9 * DIMS[2] < move.evaluate(move.length).pose.position[2] < DIMS[2]


def test_the_spin_can_be_asked_for_any_moment():
    """What the camera does live, worked out at once."""
    now = [0.0]
    place = [cm.home(DIMS)]
    for swing in (0.0, 30.0):
        camera = CameraController(lambda: place[0], lambda p: place.__setitem__(0, p),
                                  lambda: None, clock=lambda: now[0])
        camera.set_spin(40.0, "Tilted", swing)
        start = place[0]
        camera.set_spinning(True)
        for _ in range(100):
            now[0] += 0.05
            camera.tick()
        same(camera.pose(), camera.spun(start, 5.0), 1e-6)
        camera.stop()
