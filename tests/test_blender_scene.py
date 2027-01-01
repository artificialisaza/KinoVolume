"""Saving a volume and its camera move for Blender."""

import json
import os
import subprocess

import numpy as np
import pytest
from PIL import Image

from export import blender_scene
from export.blender_scene import Moment, Plane, Scene, channel, find_blender, write_parts
from export.time_shape import TimeShape, straight
from processing.visible_parts import Show
from tests.conftest import finish_loading, wait
from tests.test_render_video import H, N, W, pictures, preset, render, volume  # noqa: F401
from ui.preview.blender_job import BLENDER, BlenderJob
from ui.preview.render_dialog import RenderDialog
from ui.preview.render_video import SpinAndScan, VideoSettings
from ui.preview.video_recorder import MP4

SIZE = (320, 180)


@pytest.fixture
def no_blender(monkeypatch):
    monkeypatch.setattr(blender_scene, "find_blender", lambda: None)


@pytest.fixture
def saved(volume, tmp_path, no_blender):  # noqa: F811
    """Saves moves without Blender and gives what is in scene.json."""
    def save(*films, **settings):
        job = BlenderJob(volume, volume.director, list(films) or [SpinAndScan(
            volume, volume.director.pose_in_view(), 0.5, spin=True)],
            VideoSettings(**{"size": SIZE, "fps": 24, "kind": BLENDER, **settings}),
            str(tmp_path / "scenes"))
        job.run()
        assert not job.error and job.by_hand
        with open(os.path.join(job.saved[-1], "scene.json"), encoding="utf-8") as file:
            return json.load(file), job
    return save


def value_at(described, frame):
    """What Blender shows at *frame* (from 1), between two keys on a straight line."""
    if not described["keys"]:
        return np.atleast_1d(described["start"])
    frames, values = zip(*described["keys"])
    values = np.array(values, float).reshape(len(frames), -1)
    return np.array([np.interp(frame, frames, column) for column in values.T])


# --- numbers -----------------------------------------------------------------------------

def test_a_channel_has_keys_only_around_changes():
    assert channel([2, 2, 2]) == {"start": 2.0, "keys": []}
    made = channel([0, 0, 0, 1, 2, 2, 2])
    assert [key[0] for key in made["keys"]] == [3, 4, 5]
    values = [0, 0, 0, 1, 2, 2, 2]
    assert [float(value_at(made, i + 1)[0]) for i in range(7)] == values


@pytest.mark.parametrize("position", [(0, 0, -300), (300, 0, 0), (10, 280, 60), (-200, -90, -80)])
def test_the_camera_looks_the_same_way(preview3d, position):
    """A point of the volume lies at the same place of the picture."""
    from ui.preview.camera_math import CameraPose

    dims = np.array((W, H, N), float)
    pose = CameraPose(position=np.array(position, float) + dims / 2, focal=dims / 2,
                      up=(0, 1, 0.1), view_angle=30.0)
    right, up, back = pose.axes()
    corner = np.array((W, H, 0.0))
    here = corner - pose.position
    there = blender_scene._place(corner, dims, 1 / dims.max()) \
        - blender_scene._place(pose.position, dims, 1 / dims.max())
    w, x, y, z = blender_scene._rotation(pose)
    turn = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
    seen = np.array([here @ right, here @ up, here @ back]) / dims.max()
    np.testing.assert_allclose(turn.T @ there, seen, atol=1e-9)


# --- what is in the scene ------------------------------------------------------------------

def test_every_plane_and_every_picture_of_the_move(volume, saved):  # noqa: F811
    data, job = saved()
    assert data["frames"] == 12 and data["fps"] == 24 and data["size"] == list(SIZE)
    assert len(data["planes"]) == N
    assert [plane["film_frame"] for plane in data["planes"]] == list(range(100, 100 + 2 * N, 2))
    folder = job.saved[0]
    for i, plane in enumerate(data["planes"]):
        with Image.open(os.path.join(folder, plane["picture"])) as picture:
            assert picture.size == (W, H) and picture.getpixel((63, 47))[0] == 60 + 8 * i
    # The longest side is 1 and the first frame looks to the front
    ys = [value_at(plane["location"], 1)[1] for plane in data["planes"]]
    assert ys == sorted(ys) and ys[0] == pytest.approx(
        -volume.dims()[2] / 2 / max(volume.dims()), abs=0.02)
    assert data["parts"] is None and not data["halves"] and data["cuts"] == []
    assert job.done == job.total and job.last is None


def test_spacing_moves_the_planes_and_not_their_pictures(volume, saved):  # noqa: F811
    data, _ = saved(preset(volume, "Accordion", 1.0))
    depth = [value_at(data["volume"]["scale"], frame)[1] for frame in range(1, 25)]
    assert max(depth) > 1.2 * min(depth)
    assert not any(plane["location"]["keys"] for plane in data["planes"])


def test_planes_on_a_bent_line_turn_and_a_move_bends_it(volume, saved):  # noqa: F811
    volume.set_time_shape(TimeShape("arc", 300.0))
    data, _ = saved()
    placed = volume.scan.places()
    scale = 1 / max(volume.dims())
    for number, plane in enumerate(data["planes"]):
        assert np.allclose(plane["location"]["start"], blender_scene._place(
            placed.centres[number], volume.dims(), scale), atol=1e-6)
        w, *axis = plane["rotation"]["start"]
        wanted = np.arctan2(*placed.turns[number][[0, 2], 2]) / 2     # around the upright axis
        assert axis[:2] == [0, 0]
        assert abs(np.dot((w, axis[2]), (np.cos(wanted), np.sin(wanted)))) > 1 - 1e-6
    data, _ = saved(preset(volume, "Roll up", 1.0))
    assert data["volume"]["scale"] == {"start": [1, 1, 1], "keys": []}
    last = data["planes"][-1]["rotation"]
    assert last["start"] == [1, 0, 0, 0] and len(last["keys"]) > 10
    turns = np.array([value for _, value in last["keys"]])
    assert np.all(np.einsum("ij,ij->i", turns[1:], turns[:-1]) > 0)
    assert 2 * np.degrees(np.arccos(turns[:, 0].min())) == pytest.approx(300, abs=3)


def test_a_scan_changes_the_opacity_of_the_planes(volume, saved):  # noqa: F811
    volume.set_scanning(True)
    data, _ = saved(SpinAndScan(volume, volume.director.pose_in_view(), 1.0, spin=False, scan=True))
    seen = np.array([[value_at(plane["opacity"], frame)[0] for plane in data["planes"]]
                     for frame in range(1, 25)])
    assert np.all(seen.max(axis=1) == 1.0)               # there is always a moving frame
    moving = seen.argmax(axis=1)
    assert np.all(np.diff(moving) >= 0) and moving[0] == 0 and moving[-1] == 3


def test_only_what_is_visible_goes_with_its_strength(volume, saved):  # noqa: F811
    volume.set_visible_parts(Show.of("bright"))
    finish_loading(volume)
    data, job = saved()
    assert data["parts"]["least"]["start"] == pytest.approx(volume.least())
    picture = np.array(Image.open(os.path.join(job.saved[0], data["planes"][0]["picture"])))
    assert picture.shape == (H, W, 4) and picture[15, 5, 3] > picture[40, 60, 3]
    assert "Least strength" in open(os.path.join(job.saved[0], "Read me.txt")).read()


def test_background_and_none(volume, saved):  # noqa: F811
    assert saved(background="#ff0000")[0]["background"] == [1.0, 0.0, 0.0]
    assert "background_top" not in saved(background="#ff0000")[0]
    data = saved(background="#ff0000-#0000ff")[0]           # said from the top
    assert data["background_top"] == [1.0, 0.0, 0.0] and data["background"] == [0.0, 0.0, 1.0]
    volume.set_background("#00ff00-#ffffff")
    assert saved(background=None)[0]["background_top"] == [0.0, 1.0, 0.0]
    volume.set_background("clear")
    assert saved(background=None)[0]["background"] is None


def _stack(position_z, opacity=0.5):
    from ui.preview.camera_math import CameraPose

    z = np.arange(4.0) * 10
    pose = CameraPose(position=(5, 5, position_z), focal=(5, 5, 15), up=(0, 1, 0))
    corners = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]], float)
    planes = [Plane(f"Frame {i}", corners + (0, 0, at), corners[:, :2] / 10, [[0, 1, 2, 3]],
                    np.zeros((4, 4, 3), np.uint8), i) for i, at in enumerate(z)]
    moment = Moment(pose, (10, 10, 30), (opacity,) * 4, placed=straight(10, 10, z), pulled=np.zeros(4))
    return Scene("x", 24, SIZE, None, planes, [moment], stack=True)


@pytest.mark.parametrize("position, opacity, mix", [
    (-80, 0.5, "sorted"), (15.5, 0.5, "scattered"), (-80, 1.0, "scattered")])
def test_how_see_through_planes_are_put_together(tmp_path, position, opacity, mix):
    scene = _stack(position, opacity)
    write_parts(str(tmp_path / "x"), scene)
    data = json.load(open(tmp_path / "x" / "scene.json"))
    assert data["mix"] == mix
    grain = "grain" in (tmp_path / "x" / "Read me.txt").read_text()
    assert grain == (mix == "scattered" and opacity < 1)


# --- the job --------------------------------------------------------------------------------

def test_without_blender_the_folder_says_what_to_do(saved):
    _, job = saved()
    assert set(os.listdir(job.saved[0])) == {
        "open_in_blender.py", "pictures", "scene.json", "Read me.txt"}
    text = open(os.path.join(job.saved[0], "Read me.txt"), encoding="utf-8").read()
    assert "Install Blender" in text and "wasn't found" in job.by_hand


def test_a_blender_that_fails_leaves_the_parts(volume, saved, tmp_path, monkeypatch):  # noqa: F811
    broken = tmp_path / "blender"
    broken.write_text("#!/bin/sh\necho 'RuntimeError: no graphics card'\nexit 3\n")
    broken.chmod(0o755)
    monkeypatch.setattr(blender_scene, "find_blender", lambda: str(broken))
    _, job = saved()
    assert "no graphics card" in job.by_hand and os.path.isdir(job.saved[0] + "/pictures")
    assert not os.path.exists(job.saved[0] + "/.blender.log")


def test_two_moves_are_two_scenes(volume, saved):  # noqa: F811
    _, job = saved(preset(volume, "Rise", 0.5), preset(volume, "Rise", 0.5))
    assert len(set(job.saved)) == 2 and job.done == job.total


def test_cancelling_leaves_nothing(volume, tmp_path, monkeypatch):  # noqa: F811
    slow = tmp_path / "blender"
    slow.write_text("#!/bin/sh\nexec sleep 60\n")
    slow.chmod(0o755)
    monkeypatch.setattr(blender_scene, "find_blender", lambda: str(slow))
    before = volume.spacing(), volume.opacity(), volume.camera.goal()
    job = BlenderJob(volume, volume.director, [preset(volume, "Accordion", 0.5)],
                     VideoSettings(size=SIZE, kind=BLENDER), str(tmp_path / "scenes"))
    job.start()
    wait(lambda: job.stage.startswith("Blender"), 20)
    job.cancel()
    assert job.cancelled and not job.running and os.listdir(tmp_path / "scenes") == []
    assert (volume.spacing(), volume.opacity()) == before[:2]


# --- the dialog -----------------------------------------------------------------------------

def test_the_dialog_saves_a_scene(volume, tmp_path, no_blender):  # noqa: F811
    panel = volume.moves_panel
    dialog = RenderDialog(volume, volume.director, panel, True, False, BLENDER)
    assert dialog.windowTitle() == "Save for Blender"
    assert dialog.render_button.text() == "Save scene"
    assert not dialog.title.isEnabled() and "wasn't found" in dialog.status.text()
    dialog.length.setValue(0.3)
    dialog.start()
    wait(lambda: dialog.job is None or not dialog.job.running, 30)
    assert "Read me.txt" in dialog.status.text()
    dialog.kind.setCurrentText(MP4)
    assert dialog.title.isEnabled() and dialog.render_button.text() == "Render"
    dialog.reject()


# --- Blender itself ---------------------------------------------------------------------------

_LOOK = """
import bpy, sys
scene = bpy.context.scene
scene.render.filepath = sys.argv[-1]
scene.render.image_settings.file_format = "PNG"
scene.eevee.taa_render_samples = 8
scene.frame_set(1)
bpy.ops.render.render(write_still=True)
"""


def _as_it_is(volume):  # noqa: F811
    pass


def _bent(volume):  # noqa: F811
    volume.set_time_shape(TimeShape("arc", 300.0))


def _twisted_and_open(volume):  # noqa: F811
    volume.set_time_shape(TimeShape("twist", 120.0))
    volume.clipping.axis = "Height"
    volume.set_clipping(True)


def _pulled_out_and_halved(volume):  # noqa: F811
    volume.set_scanning(True)
    volume.scan.update_look(mode="Whole", front="cut", lift=0.6)
    volume.scan.player.go_to(8)


def _bent_and_halved(volume):  # noqa: F811
    _bent(volume)
    _pulled_out_and_halved(volume)


@pytest.mark.skipif(find_blender() is None, reason="needs Blender")
@pytest.mark.parametrize("prepare, ground", [
    (_as_it_is, "#203040"), (_bent, "#203040"), (_twisted_and_open, "#203040"),
    (_pulled_out_and_halved, "#203040"), (_bent_and_halved, "#203040"),
    (_as_it_is, "#102050-#f0a040")])
def test_blender_shows_the_same_picture(volume, tmp_path, prepare, ground):  # noqa: F811
    prepare(volume)
    film = SpinAndScan(volume, volume.director.pose_in_view(), 0.2, spin=True, scan=False)
    ours = pictures(render(volume, [film], tmp_path / "ours", size=SIZE,
                           background=ground).saved[0])[0]
    job = BlenderJob(volume, volume.director, [film],
                     VideoSettings(size=SIZE, fps=24, kind=BLENDER, background=ground),
                     str(tmp_path / "scenes"))
    job.run()
    assert not job.error and not job.by_hand, job.by_hand
    assert job.saved[0].endswith(".blend")
    assert sorted(os.listdir(os.path.dirname(job.saved[0]))) == [
        "Read me.txt", os.path.basename(job.saved[0])]
    (tmp_path / "look.py").write_text(_LOOK)
    subprocess.run([find_blender(), "-b", job.saved[0], "--python", str(tmp_path / "look.py"),
                    "--", str(tmp_path / "theirs.png")], check=True, capture_output=True)
    theirs = np.array(Image.open(tmp_path / "theirs.png").convert("RGB"), float)
    assert ours.shape == theirs.shape and ours.std() > 10
    assert np.abs(ours - theirs).mean() < 6
    if prepare is _as_it_is:                                # nothing but ground at the side
        assert np.abs(ours[:, :3] - theirs[:, :3]).max() < 6
