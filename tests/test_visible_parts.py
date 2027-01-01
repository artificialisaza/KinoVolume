"""Only what moves, stands out, is bright … stays visible in a Fill volume."""

import json
import os

import cv2
import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from export.fill_mesh import export_fill
from processing.visible_parts import CHOICES, Show, Strengths, cut_out
from tests.conftest import finish_loading, run_interface, show_fill, wait
from ui.preview import camera_math as cm

N, W, H = 24, 160, 120


def scene(index, camera=0, seed=1):
    """A patterned wall, and a ball that crosses it in front."""
    wall = np.random.default_rng(seed).integers(60, 190, (H // 8 + 4, W // 8 + 12), np.uint8)
    wall = cv2.resize(wall, None, fx=8, fy=8, interpolation=cv2.INTER_CUBIC)
    picture = np.dstack([wall[8:8 + H, 8 + camera:8 + camera + W]] * 3).copy()
    cv2.circle(picture, ball(index), 14, (250, 240, 60), -1)
    return picture


def ball(index):
    return 20 + 5 * index, 60


def write(folder, pictures):
    os.makedirs(folder, exist_ok=True)
    paths = []
    for index, picture in enumerate(pictures):
        paths.append(os.path.join(folder, f"frame_{index:06d}.png"))
        Image.fromarray(picture).save(paths[-1])
    return paths


@pytest.fixture
def paths(tmp_path):
    return write(str(tmp_path / "frames"), [scene(i) for i in range(N)])


def strength(paths, index, show):
    with Image.open(paths[index]) as image:
        return Strengths(paths).of(index, show, np.array(image.convert("RGB")))


def inside_and_outside(values, index):
    """Middle of the ball, and the wall well away from it."""
    there = np.zeros(values.shape[:2], np.uint8)
    cv2.circle(there, ball(index), 8, 1, -1)
    around = np.zeros(values.shape[:2], np.uint8)
    cv2.circle(around, ball(index), 34, 1, -1)
    return values[there == 1].mean(), values[around == 0].mean()


# --- the sums ----------------------------------------------------------------------------

@pytest.mark.parametrize("what", ["moves", "new"])
def test_a_moving_ball_is_found(paths, what):
    ball_there, wall = inside_and_outside(strength(paths, 12, Show.of(what)), 12)
    assert ball_there > 200 and wall < 10


def test_a_turning_camera_moves_nothing(tmp_path):
    paths = write(str(tmp_path / "pan"), [scene(i, camera=2 * i) for i in range(N)])
    steady, loose = (strength(paths, 12, Show("moves", steady=on)) for on in (True, False))
    assert inside_and_outside(steady, 12)[0] > 150
    assert inside_and_outside(steady, 12)[1] < 15
    assert inside_and_outside(loose, 12)[1] > 30


def test_a_cut_moves_nothing(tmp_path):
    dark, light = np.full((H, W, 3), 20, np.uint8), np.full((H, W, 3), 220, np.uint8)
    paths = write(str(tmp_path / "cut"), [dark] * 6 + [light] * 6)
    for index in (4, 5, 6, 7):
        assert strength(paths, index, Show.of("moves")).max() == 0
        assert strength(paths, index, Show.of("new")).max() == 0


def test_a_flickering_film_moves_nothing(tmp_path):
    still = scene(0) // 2 + 20
    paths = write(str(tmp_path / "old"), [
        np.uint8(still * (1.0 + 0.1 * (i % 2))) for i in range(8)])
    assert strength(paths, 4, Show.of("moves")).mean() < 12


def test_one_picture_has_no_movement(tmp_path):
    paths = write(str(tmp_path / "one"), [scene(0)])
    assert strength(paths, 0, Show.of("moves")).max() == 0


def test_light_and_colour():
    picture = np.zeros((40, 40, 3), np.uint8)
    picture[:, 20:] = (240, 30, 30)
    strengths = Strengths(["none"])
    light = strengths.of(0, Show.of("bright"), picture)
    colour = strengths.of(0, Show.of("colour"), picture)
    assert light[20, 5] < 5 < light[20, 35] and colour[20, 5] < 5 and colour[20, 35] > 200


@pytest.mark.parametrize("what", [name for name in CHOICES if name != "all"])
def test_the_slider_goes_from_everything_to_nothing(what):
    values = np.arange(256, dtype=np.uint8)
    assert Show(what, least=0.0).opacity(values).min() == 255
    assert Show(what, least=1.0, soft=0.0).opacity(values)[1:-1].max() == 0
    steps = Show(what, least=0.5, soft=0.3).opacity(values).astype(int)
    steps = steps[::-1] if CHOICES[what].inverted else steps
    assert (np.diff(steps) >= 0).all() and steps[0] == 0 and steps[-1] == 255


def test_a_choice_survives_a_file():
    show = Show("new", 0.35, 0.1, 80, False)
    assert Show.from_json(json.loads(json.dumps(show.to_json()))) == show
    for wrong in ({}, {**show.to_json(), "what": "ghosts"}, {**show.to_json(), "least": "x"},
                  {**show.to_json(), "reach": None}):
        with pytest.raises(ValueError):
            Show.from_json(wrong)


# --- the 3D view --------------------------------------------------------------------------

@pytest.fixture
def view(preview3d, paths):
    # Straight from the front, and nothing but the volume
    preview3d.begin_scene("ball")
    preview3d.scan.set_result({"fill_mode": True, "frames_dir": os.path.dirname(paths[0])})
    show_fill(preview3d, os.path.dirname(paths[0]), {"width": W, "height": H, "depth": N})
    return preview3d


def look_straight(view, side=-1):
    centre = np.array(view.dims()) / 2
    view.camera.jump(cm.CameraPose(
        tuple(centre + (0, 0, side * 270)), tuple(centre), (0.0, 1.0, 0.0),
        parallel=True))


def picture_of(plane):
    return np.array(plane.actor.texture.to_array())


def on_screen(view):
    view.plotter.render()
    return np.array(view.plotter.screenshot(return_img=True))[..., :3].astype(int)


def on_white(view, show):
    view._set_bg_color(QColor(Qt.white))
    view.set_visible_parts(show)
    finish_loading(view)
    view._apply_opacity()
    return on_screen(view)


def test_nothing_changes_without_a_choice(view):
    look_straight(view)
    before = on_screen(view)
    actors = [plane.actor for plane in view._fill._planes.values()]
    assert all(plane.shader is None for plane in view._fill._planes.values())
    on_white(view, Show.of("moves"))
    after = on_white(view, Show())
    view._set_bg_color(None)
    assert np.abs(on_screen(view) - before).max() <= 1
    assert [plane.actor for plane in view._fill._planes.values()] == actors
    assert after is not None


def test_only_the_ball_is_left(view):
    look_straight(view)
    whole = (on_white(view, Show()) < 250).any(axis=2).mean()
    parts = on_white(view, Show.of("moves"))
    shown = (parts < 250).any(axis=2).mean()
    # The balls make a band about a third as high as the picture
    assert 0.15 * whole < shown < 0.4 * whole
    # Seen from here the first ball covers the others, and the wall beside it is gone
    yellow = (parts[..., 0] > 200) & (parts[..., 2] < 110)
    assert yellow.mean() > 0.02


def test_the_progress_is_below_what_causes_it(preview3d):
    column = preview3d.column
    assert column.time.body.indexOf(column.loading) >= 0
    column.show_loading(comparing=True)
    assert column.look.body.indexOf(column.loading) == column.look.body.indexOf(column.visible) + 1
    column.show_loading(comparing=False)
    assert column.look.body.indexOf(column.loading) < 0
    assert column.time.body.indexOf(column.loading) == column.time.body.indexOf(column.planes) + 1


def test_the_slider_reads_nothing_again(view):
    look_straight(view)
    finish_loading(view)  # a new distance may ask for sharper pictures
    reads = []
    read = view._fill._read
    view._fill._read = lambda path, limit: reads.append(path) or read(path, limit)
    on_white(view, Show.of("moves"))
    assert len(reads) == N
    reads.clear()
    strict = on_white(view, Show("moves", least=1.0, soft=0.0))
    loose = on_white(view, Show("moves", least=0.0))
    turned = on_white(view, Show("still", least=0.0, reach=2))
    assert not reads
    assert (strict < 250).mean() < 0.02 < (loose < 250).mean()
    assert np.abs(loose - turned).max() <= 1


def test_a_choice_made_while_reading_wins(view):
    for what in ("moves", "bright", "new", "bright", "all", "colour"):
        view.set_visible_parts(Show.of(what))
        run_interface(0.02)
    finish_loading(view)
    wanted = Show.of("colour").measured()
    assert all(plane.measured == wanted for plane in view._fill._planes.values())
    assert view._fill.progress() == (N, N)


def test_stop_and_continue(view):
    view.set_visible_parts(Show.of("moves"))
    view._fill.stop_loading()
    wait(lambda: not view._fill._reading)
    done = view._fill.progress()[0]
    assert done < N and not view.fill_is_loading()
    view._on_loading_clicked()
    finish_loading(view)
    assert view._fill.progress() == (N, N)


@pytest.mark.parametrize("side", [-1, 1])
def test_a_scan_shows_the_moving_frame_whole(view, side):
    look_straight(view, side)
    on_white(view, Show.of("moves"))
    view.set_scanning(True)
    view.scan.player.go_to(12)
    view.scan.update_look(mode="Whole", outline=False, number=False)
    whole = (on_screen(view) < 250).any(axis=2).mean()
    view.scan.update_look(whole=False)
    parts = (on_screen(view) < 250).any(axis=2).mean()
    assert whole > 1.5 * parts
    view.scan.update_look(whole=True)
    view.set_scanning(False)
    assert (on_screen(view) < 250).any(axis=2).mean() == pytest.approx(parts, abs=0.01)


def test_cut_outs_stay_cut_out(preview3d, tmp_path):
    pictures = []
    for index in range(N):
        hole = np.full((H, W, 1), 255, np.uint8)
        hole[:, :W // 2] = 0
        pictures.append(np.dstack([scene(index), hole]))
    paths = write(str(tmp_path / "cut"), pictures)
    preview3d.begin_scene("cut")
    show_fill(preview3d, os.path.dirname(paths[0]), {"width": W, "height": H, "depth": N})
    for least in (0.2, 0.5):  # the second one has to be made anew
        show = Show("moves", least)
        preview3d.set_visible_parts(show)
        finish_loading(preview3d)
        plane = preview3d._fill._planes[18]
        assert plane.cut == show and plane.shader is None
        alpha = picture_of(plane)[..., 3]
        assert alpha[:, :W // 2 - 1].max() == 0 and alpha[:, W // 2 + 1:].max() == 255


def test_controls_remember_each_choice(view):
    controls = view._visible_controls
    assert not controls.isHidden() and controls.least.isHidden()

    def choose(what):
        controls.what.setCurrentIndex(controls.what.findData(what))
        controls.what.activated.emit(controls.what.currentIndex())

    choose("moves")
    assert view.visible_parts() == Show.of("moves") and not controls.least.isHidden()
    assert not controls.reach.isHidden()
    controls.least.setValue(35)
    choose("bright")
    assert controls.reach.isHidden() and view.visible_parts() == Show.of("bright")
    choose("moves")
    assert view.visible_parts().least == 0.35
    choose("all")
    assert not view.visible_parts().on and controls.least.isHidden()


def test_it_stays_for_the_next_fill_and_other_volumes_ignore_it(view, paths):
    view.set_visible_parts(Show.of("moves"))
    finish_loading(view)
    faces = {name: np.full((H, W, 3), 90, np.uint8)
             for name in ("front", "back", "left", "right", "top", "bottom")}
    view.display_cuboid(faces, {"width": W, "height": H, "depth": N})
    assert view._visible_controls.isHidden() and view.least() is None
    show_fill(view, os.path.dirname(paths[0]), {"width": W, "height": H, "depth": N})
    assert view.visible_parts() == Show.of("moves") and not view._visible_controls.isHidden()


# --- moves ----------------------------------------------------------------------------------

def test_a_move_from_everything_to_what_moves(view):
    panel = view.moves_panel
    from ui.preview import move_presets
    assert move_presets.PRESETS["Dissolve"].missing(panel.scene())
    view.set_visible_parts(Show.of("moves"))
    finish_loading(view)
    panel.use_preset("Dissolve")
    assert view.least() == 0.0
    panel.seek(5.0)
    assert view.least() == pytest.approx(0.2)
    panel.seek(2.0)
    assert 0 < view.least() < 0.2
    view.director.release()
    assert view.visible_parts() == Show.of("moves")


# --- files ----------------------------------------------------------------------------------

def test_the_file_shows_what_the_view_shows(view, paths, tmp_path):
    import pygltflib
    show = Show("moves", 0.3, 0.3)
    view.set_visible_parts(show)
    finish_loading(view)
    _, layout, _ = view.fill_view()
    path = export_fill(str(tmp_path / "a.glb"), paths, layout, show=show)
    gltf = pygltflib.GLTF2().load(path)
    blob = gltf.binary_blob()
    for index in (0, 11, N - 1):
        part = gltf.bufferViews[gltf.images[index].bufferView]
        data = np.frombuffer(blob[part.byteOffset:part.byteOffset + part.byteLength], np.uint8)
        saved = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
        plane = view._fill._planes[index]
        shown = show.opacity(picture_of(plane)[..., 3])
        assert saved.shape == (H, W, 4)
        assert np.abs(saved[..., 3].astype(int) - shown).max() <= 2
        visible = saved[..., 3] > 0
        assert (saved[..., 2::-1][visible] == scene(index)[visible]).all()
        assert (saved[..., :3][cv2.dilate(saved[..., 3], np.ones((9, 9))) == 0] == 0).all()
    assert {material.alphaMode for material in gltf.materials} == {"BLEND"}
    assert os.path.getsize(path) < 0.7 * sum(map(os.path.getsize, paths))


def test_smaller_textures_and_cut_outs_in_a_file(tmp_path):
    from export.fill_scene import build_layout
    hole = np.full((H, W, 1), 255, np.uint8)
    hole[:, :W // 2] = 0
    paths = write(str(tmp_path / "cut"), [np.dstack([scene(i), hole]) for i in range(N)])
    layout = build_layout(W, H, N, 4)
    path = export_fill(str(tmp_path / "a.obj"), paths, layout, max_texture=80,
                       show=Show.of("bright"))
    masks = sorted(name for name in os.listdir(tmp_path / "a_textures") if "alpha" in name)
    assert len(masks) == 4 and path.endswith(".obj")
    mask = np.array(Image.open(tmp_path / "a_textures" / masks[-1]))
    assert mask.shape == (60, 80) and mask[:, :38].max() <= 1 and mask[:, 42:].max() > 200


def test_cut_out_keeps_the_colours():
    picture = scene(3)
    cut = cut_out(picture, np.full((H, W), 255, np.uint8), Show.of("moves"))
    assert (cut[..., :3] == picture).all() and cut[..., 3].min() == 255
