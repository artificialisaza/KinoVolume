"""Whole frames in the orthogonal 3D view: chosen live, found again, exported."""

import json
import os
import shutil

import numpy as np
import pytest
import trimesh
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from models.project_state import ProjectState
from models.time_map import TimeMap
from models.video_source import VideoSource
from processing.slice_processor import SliceProcessor
from tests.conftest import decode_index, finish_exports, run_interface, wait
from ui.preview.frame_planes import MAX_SHOWN
from ui.preview.frame_strip import FrameStrip
from utils.export_metadata import load_export_metadata
from utils.find_video import describe_video, find_video

W, H = 320, 180


def generate(video, folder, **settings):
    """Run the real processor on frames 0 to 110, every 10th."""
    state = ProjectState()
    state.video_source = VideoSource(video)
    state.current_mode, state.orthogonal_enabled = "Slice", True
    state.initial_frame, state.last_frame, state.sampling_rate = 0, 110, 10
    state.slit_position, state.ortho_position = 40, 100
    for name, value in settings.items():
        setattr(state, name, value)
    os.makedirs(folder, exist_ok=True)
    results, errors = [], []
    processor = SliceProcessor(state, folder)
    processor.finished.connect(results.append, Qt.DirectConnection)
    processor.error.connect(errors.append, Qt.DirectConnection)
    processor.run()
    assert not errors
    return state, results[0]


@pytest.fixture
def window(fake_interactor, monkeypatch, tmp_path, numbered_video):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.said = []
    monkeypatch.setattr(window, "_report_export_failure",
                        lambda error, folder, what="": window.said.append(str(error)))
    monkeypatch.setattr(window, "_report_export_done", window.said.append)
    state, result = generate(numbered_video, str(tmp_path / "out"))
    for name in ("video_source", "initial_frame", "last_frame", "sampling_rate",
                 "orthogonal_enabled", "current_mode"):
        setattr(window.state, name, getattr(state, name))
    window._on_generation_finished(result)
    finish_exports(window)
    yield window
    window.close()


def shown(window):
    """The frames with a picture, by what their pictures really are."""
    found = {}
    for frame, actor in window._preview_3d._frames.actors().items():
        assert actor.GetVisibility()
        picture = actor.texture.to_array()
        found[frame] = decode_index(np.array(Image.fromarray(picture).resize((W, H))))
    return found


def choose(window, frames):
    window._preview_3d.frame_strip.track.set_frames(frames)
    wait(lambda: sorted(shown(window)) == sorted(frames))


# --- generating ---------------------------------------------------------------

def test_generation_saves_only_the_central_frame(numbered_video, tmp_path):
    _, result = generate(numbered_video, str(tmp_path / "out"))
    assert list(result["display_frames"]) == [55]  # between two samples
    assert os.listdir(tmp_path / "out" / "display_frames") == ["frame_000055.png"]
    assert decode_index(np.array(Image.open(result["display_frames"][55]))) == 55


def test_the_second_slit_has_its_own_width(numbered_video, tmp_path):
    _, result = generate(numbered_video, str(tmp_path / "out"), slit_width=2, ortho_width=5)
    assert Image.open(result["horizontal_path"]).size == (W, 12 * 5)
    assert Image.open(result["vertical_path"]).size == (12 * 2, H)
    assert (result["slit_width"], result["ortho_width"]) == (2, 5)


def test_slits_stay_inside_the_frame(window):
    controls = window.slice_controls
    controls.orthogonal_check.setChecked(True)
    controls.orthogonal_check.setChecked(False)
    controls._on_video_changed()
    controls.orientation_combo.setCurrentText("Horizontal")
    assert controls.position_slider.maximum() == H - 1
    controls.orthogonal_check.setChecked(True)  # the first slit is vertical now
    controls.width_spin.setValue(20)
    controls.ortho_width_spin.setValue(30)
    assert controls.position_slider.maximum() == W - 20
    assert controls.ortho_slider.maximum() == H - 30
    assert window.state.ortho_width == 30


# --- in the volume --------------------------------------------------------------

@pytest.mark.parametrize("reverse", [False, True])
def test_a_frame_stands_at_its_own_column_of_the_slit_picture(
        numbered_video, tmp_path, preview3d, reverse):
    _, result = generate(numbered_video, str(tmp_path / "out"), slice_reverse_time=reverse)
    time_map = TimeMap.from_result(result)
    vertical = np.array(Image.open(result["vertical_path"]))
    preview3d.display_orthogonal(
        vertical, np.array(Image.open(result["horizontal_path"])), 40, 100, W, H, 12,
        time_map=time_map)
    with VideoSource(numbered_video) as video:
        for frame in (0, 40, 110):
            preview3d.set_display_frames([frame])
            preview3d.show_frame(frame, video.get_frame(frame))
            z = preview3d._frames.actors()[frame].GetPosition()[2]
            np.testing.assert_array_equal(
                vertical[:, int(z)], video.get_frame(frame)[:, 40])


def test_changing_the_list_leaves_slits_and_camera_alone(window):
    view = window._preview_3d
    wait(lambda: shown(window) == {55: 55})
    slits = list(view._mesh_actors)
    view.plotter.camera_position = [(900, 400, -700), (100, 80, 5), (0, 1, 0)]
    camera = view.plotter.camera_position
    before = sorted(os.listdir(window._last_result["output_dir"] + "/display_frames"))
    choose(window, [0, 37, 110])
    assert shown(window) == {0: 0, 37: 37, 110: 110}
    assert view._mesh_actors == slits
    assert view.plotter.camera_position == camera
    assert sorted(os.listdir(
        window._last_result["output_dir"] + "/display_frames")) == before


def test_a_missing_picture_is_an_outline_with_its_number(preview3d):
    slit = np.zeros((H, 12, 3), np.uint8)
    asked = []
    preview3d.frames_needed.connect(asked.append)
    preview3d.display_orthogonal(slit, np.zeros((12, W, 3), np.uint8), 40, 100, W, H, 12)
    preview3d.set_display_frames([3, 7])
    assert asked[-1] == [3, 7]
    assert preview3d._frames.waiting() == [3, 7]
    assert preview3d._frames._outlines[7][1].GetInput() == "7"
    preview3d.show_frame(3, np.zeros((H, W, 3), np.uint8))
    preview3d.show_frame(7, None)
    assert preview3d._frames.waiting() == [7]
    assert "can't be read" in preview3d._frames._outlines[7][1].GetInput()
    preview3d.set_display_frames([3])
    assert preview3d._frames.waiting() == []


def test_frames_survive_a_quality_change_but_not_a_new_scene(window):
    choose(window, [10, 20])
    view = window._preview_3d
    view._quality_combo.setCurrentText("Low (512)")
    wait(lambda: shown(window) == {10: 10, 20: 20})
    window._on_preview_toggle(1)
    window._on_preview_toggle(2)
    wait(lambda: shown(window) == {10: 10, 20: 20})
    view.begin_scene("another")
    assert view.display_frames() == []


def test_frames_have_their_own_opacity_and_follow_wireframe(window):
    choose(window, [10])
    view = window._preview_3d
    view._frames_slider.setValue(40)
    assert view._frames.actors()[10].GetProperty().GetOpacity() == pytest.approx(0.4)
    assert view._mesh_actors[0].GetProperty().GetOpacity() == 1.0
    assert view._depth_peeling_active
    view._toggle_wireframe()
    choose(window, [10, 20])
    new = view._frames.actors()[20].GetProperty()
    assert new.GetRepresentationAsString() == "Wireframe"
    assert new.GetOpacity() == pytest.approx(0.4)


# --- the strip -------------------------------------------------------------------

@pytest.fixture
def strip(qapp):
    strip = FrameStrip()
    strip.resize(1020, 90)
    strip.start(TimeMap(0, 10, 101), 25)  # frames 0 to 1000, one per pixel
    strip.show()
    yield strip
    strip.close()


def at(strip, frame):
    return QPoint(round(strip.track._x_of(frame)), 14)


def test_click_adds_drag_moves_delete_removes(strip):
    track = strip.track
    seen = []
    strip.changed.connect(lambda: seen.append((track.frames(), track.moving())))
    QTest.mouseClick(track, Qt.LeftButton, pos=at(strip, 300))
    first, = track.frames()
    assert abs(first - 300) <= 2 and track.selected() == first
    QTest.mousePress(track, Qt.LeftButton, pos=at(strip, 302))  # takes the marker
    for frame in (350, 420, 500):
        QTest.mouseMove(track, at(strip, frame))
    assert track.frames() == [] and abs(track.moving() - 500) <= 4
    QTest.mouseRelease(track, Qt.LeftButton, pos=at(strip, 500))
    moved, = track.frames()
    assert abs(moved - 500) <= 4 and track.moving() is None
    QTest.keyClick(track, Qt.Key_Right)
    QTest.keyClick(track, Qt.Key_Left, Qt.ShiftModifier)
    assert track.frames() == [moved - 9]
    QTest.keyClick(track, Qt.Key_Delete)
    assert track.frames() == []
    assert ([], None) == seen[-1]


def test_typing_distribute_and_every(strip):
    track = strip.track
    QTest.mouseClick(track, Qt.LeftButton, pos=at(strip, 300))
    strip.frame_box.setValue(777)
    assert track.frames() == [777]
    strip.count_slider.setValue(5)
    assert track.frames() == [0, 250, 500, 750, 1000]
    strip.every_box.setValue(200)
    strip.every_button.click()
    assert track.frames() == [0, 200, 400, 600, 800, 1000]
    assert strip.count_slider.value() == 6
    strip.every_box.setValue(1)  # would hide the volume behind 1001 frames
    strip.every_button.click()
    assert len(track.frames()) <= MAX_SHOWN and track.frames()[-1] > 990
    strip.count_slider.setValue(0)
    assert track.frames() == []


def test_follow_shows_one_extra_frame_until_it_is_kept(strip):
    track = strip.track
    track.set_frames([100])
    strip.follow_check.setChecked(True)
    QTest.mousePress(track, Qt.LeftButton, pos=at(strip, 600))
    QTest.mouseRelease(track, Qt.LeftButton, pos=at(strip, 600))
    assert track.frames() == [100] and abs(track.moving() - 600) <= 2
    QTest.mouseDClick(track, Qt.LeftButton, pos=at(strip, 600))
    kept = track.moving()
    assert track.frames() == [100, kept]
    strip.follow_check.setChecked(False)
    assert track.frames() == [100, kept] and track.moving() is None


def test_a_drag_ends_on_the_newest_frame(window):
    strip = window._preview_3d.frame_strip
    strip.resize(1000, 90)
    strip.track.resize(900, 28)
    strip.track.set_frames([])
    QTest.mousePress(strip.track, Qt.LeftButton, pos=at(strip, 10))
    for frame in range(12, 100, 4):
        QTest.mouseMove(strip.track, at(strip, frame))
        run_interface(0.005)
    QTest.mouseRelease(strip.track, Qt.LeftButton, pos=at(strip, 96))
    end, = strip.track.frames()
    wait(lambda: shown(window) == {end: end})
    assert window._preview_3d._frames.waiting() == []


# --- finding the film again ----------------------------------------------------------

def test_the_film_is_found_beside_the_results(numbered_video, tmp_path):
    folder = tmp_path / "project" / "out"
    folder.mkdir(parents=True)
    with VideoSource(numbered_video) as video:
        info = describe_video(video)
    assert find_video(info, str(folder)) == (os.path.abspath(numbered_video), "")
    moved = tmp_path / "project" / os.path.basename(numbered_video)
    shutil.move(numbered_video, moved)
    assert find_video(info, str(folder)) == (str(moved), "")
    path, note = find_video({**info, "size_bytes": 5}, str(folder))
    assert path == str(moved) and "another size" in note
    path, note = find_video({**info, "frame_count": 99}, str(folder))
    assert path is None and "120 frames instead of 99" in note
    path, note = find_video({"filename": info["filename"]}, str(folder))
    assert path == str(moved)  # an old folder that only knows the name
    moved.unlink()
    path, note = find_video(info, str(folder))
    assert path is None and "wasn't found" in note


def test_metadata_names_the_film_only_if_allowed(numbered_video, tmp_path):
    from utils.export_metadata import save_export_metadata
    state, result = generate(numbered_video, str(tmp_path / "out"))
    result["source_video"] = describe_video(state.video_source)
    save_export_metadata(str(tmp_path / "out"), state, result)
    data = load_export_metadata(str(tmp_path / "out"))
    assert data["schema_version"] == 2
    assert data["source_video"]["path"] == os.path.abspath(numbered_video)
    assert data["source_video"]["size_bytes"] == os.path.getsize(numbered_video)
    assert data["display_frames"] == [55]
    assert "source_video" not in data["preview_result"]
    state.include_video_path = False
    save_export_metadata(str(tmp_path / "out"), state, result)
    assert str(tmp_path) not in json.dumps(load_export_metadata(str(tmp_path / "out")))


def test_metadata_has_the_settings_of_every_mode(tmp_path):
    from utils.export_metadata import save_export_metadata
    state = ProjectState()
    for mode in ("Slice", "Cuboid", "Cylinder", "Rings", "Slit-scan", "Slit-tear"):
        state.current_mode = mode
        state.slittear_lines = [[(np.int64(1), 2), (3, 4.5)]]
        save_export_metadata(str(tmp_path), state, {"output_dir": str(tmp_path)})
        assert load_export_metadata(str(tmp_path))["state_snapshot"]["mode_settings"], mode


def test_without_the_film_saved_frames_still_work(window, numbered_video, monkeypatch, tmp_path):
    folder = window._last_result["output_dir"]
    hidden = str(tmp_path / "elsewhere.mp4")
    shutil.move(numbered_video, hidden)
    window._load_preview_from_metadata(folder)
    strip = window._preview_3d.frame_strip
    wait(lambda: shown(window) == {55: 55})
    assert "wasn't found" in strip.note.text()
    assert not strip.locate_button.isHidden()
    strip.count_slider.setValue(9)
    assert strip.track.frames() == [55]  # nothing else can be shown
    monkeypatch.setattr("ui.preview.orthogonal_frames.QFileDialog.getOpenFileName",
                        lambda *args: (hidden, ""))
    strip.locate_button.click()
    assert strip.locate_button.isHidden()
    choose(window, [0, 55, 110])
    assert shown(window) == {0: 0, 55: 55, 110: 110}
    assert load_export_metadata(folder)["source_video"]["path"] == hidden


def test_a_version_1_folder_still_opens(window):
    folder = window._last_result["output_dir"]
    data = load_export_metadata(folder)
    data["schema_version"] = 1
    data.pop("display_frames")
    for key in ("path", "size_bytes"):
        data["source_video"].pop(key)
    for key in ("reverse_time", "slit_width", "ortho_width"):
        data["preview_result"].pop(key)
    data["state_snapshot"]["mode_settings"].update(
        display_frames_mode="Every N frames", display_frames_n=100, display_frames_list="")
    with open(os.path.join(folder, "metadata.json"), "w") as file:
        json.dump(data, file)
    window._load_preview_from_metadata(folder)
    wait(lambda: shown(window) == {55: 55})


# --- exporting ----------------------------------------------------------------------

@pytest.mark.parametrize("extension", ["glb", "obj"])
def test_the_export_has_exactly_the_shown_frames(window, monkeypatch, extension):
    folder = window._last_result["output_dir"]
    window.state.mesh_format = "OBJ (Wavefront)" if extension == "obj" else "glTF/GLB"
    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                        lambda parent, title, path, kind: (path, ""))
    choose(window, [0, 37, 110])
    window._preview_3d._export_btn.click()
    finish_exports(window)
    path = os.path.join(folder, f"orthogonal_view_01.{extension}")
    assert window.said == [path]

    time_map = TimeMap(0, 10, 12)
    found = []
    for mesh in trimesh.load(path, force="scene").dump():
        if np.ptp(mesh.vertices[:, 2]) > 1e-6:
            continue  # a slit
        material = mesh.visual.material
        picture = getattr(material, "baseColorTexture", None) or material.image
        frame = decode_index(np.array(picture.convert("RGB")))
        found.append(frame)
        assert mesh.vertices[0, 2] * W == pytest.approx(time_map.position_of(frame, 12), abs=1e-3)
        # u grows towards -x, as seen from the camera
        across = np.polyfit(mesh.vertices[:, 0], mesh.visual.uv[:, 0], 1)[0]
        assert across < 0
    assert sorted(found) == [0, 37, 110]
    # The older picture isn't deleted, but it isn't listed as shown
    assert sorted(os.listdir(os.path.join(folder, "display_frames"))) == [
        f"frame_{n:06d}.png" for n in (0, 37, 55, 110)]
    data = load_export_metadata(folder)
    assert data["display_frames"] == [0, 37, 110]
    assert data["mesh_exports"][-1]["frames"] == [0, 37, 110]
    window._load_preview_from_metadata(folder)
    wait(lambda: shown(window) == {0: 0, 37: 37, 110: 110})


def test_the_first_export_after_generating_has_the_central_frame(window):
    meshes = trimesh.load(os.path.join(window._last_result["output_dir"], "orthogonal.glb"),
                          force="scene").dump()
    assert len(meshes) == 3


def test_settings_keep_each_other():
    from utils.settings import load_last_output_dir, load_setting, save_last_output_dir, save_setting
    save_setting("include_video_path", False)
    save_last_output_dir("/somewhere")
    assert load_setting("include_video_path", True) is False
    assert load_last_output_dir() == "/somewhere"
