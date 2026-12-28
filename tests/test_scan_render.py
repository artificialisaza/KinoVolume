"""What a scan shows in the 3D view."""

import os
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from models.project_state import ProjectState
from models.video_source import VideoSource
from processing.cuboid_void_processor import CuboidVoidProcessor
from processing.cylinder_processor import CylinderProcessor
from tests.conftest import decode_index, finish_loading, show_fill, wait
from tests.test_orthogonal_frames import generate
from ui.preview import camera_math as cm
from ui.preview.scan_model import MODES

N, W, H = 60, 64, 48
MAIN = np.array([200, 60, 40])
OTHER = np.array([20, 90, 220])


@pytest.fixture
def volume(preview3d, tmp_path):
    """60 blue planes; plane 25 is red."""
    folder = tmp_path / "planes"
    folder.mkdir()
    for index in range(N):
        picture = np.full((H, W, 3), MAIN if index == 25 else OTHER, np.uint8)
        Image.fromarray(picture).save(folder / f"frame_{index:06d}.png")
    preview3d.begin_scene("planes")
    preview3d.scan.set_result({"fill_mode": True, "frames_dir": str(folder)})
    show_fill(preview3d, str(folder), {"width": W, "height": H, "depth": N})
    preview3d.scan.update_look(outline=False, number=False)
    return preview3d


def picture(view):
    view.plotter.render()
    return np.array(view.plotter.screenshot(return_img=True))[..., :3].astype(int)


def look_from(view, side):
    """Straight at the volume, from the first plane's side or from behind."""
    dims = view._dims
    centre = np.array(dims) / 2
    away = -3 if side == "front" else 3
    view.camera.jump(cm.CameraPose(
        tuple(centre + (0, 0, away * dims[2])), tuple(centre), (0.0, 1.0, 0.0)))


def middle(view):
    image = picture(view)
    return image[290:310, 390:410].reshape(-1, 3).mean(axis=0)


@pytest.mark.parametrize("side", ["front", "back"])
def test_hidden_planes_leave_the_moving_frame_as_it_is(volume, side):
    look_from(volume, side)
    volume.set_scanning(True)
    volume.scan.player.go_to(25)
    volume.scan.update_look(mode="Spotlight", front="hide")
    clear = middle(volume)
    assert np.abs(clear - MAIN).max() <= 0.05 * 255

    volume.scan.update_look(front="faint", ghost=0.3)
    mixed = middle(volume)
    assert np.allclose(mixed, 0.7 * MAIN + 0.3 * OTHER, atol=8)


def test_the_front_follows_the_camera(volume):
    """Going round behind the frame must not leave planes in the way."""
    volume.set_scanning(True)
    volume.scan.player.go_to(25)
    for side in ("front", "back", "front"):
        look_from(volume, side)
        assert np.abs(middle(volume) - MAIN).max() <= 0.05 * 255, side


@pytest.mark.parametrize("blend", ["Standard", "Ghost (front)", "Ghost (far)"])
def test_faint_planes_mix_the_same_in_every_blend_order(volume, blend):
    volume._blend_combo.setCurrentText(blend)
    if volume._blend_combo.currentText() != blend:
        pytest.skip("no such blend")
    look_from(volume, "back")
    volume.set_scanning(True)
    volume.scan.player.go_to(25)
    volume.scan.update_look(mode="Spotlight", front="faint", ghost=0.3)
    assert np.allclose(middle(volume), 0.7 * MAIN + 0.3 * OTHER, atol=8)


@pytest.mark.parametrize("opacity", [100, 40])
def test_off_gives_the_picture_from_before(volume, opacity):
    volume._opacity_slider.setValue(opacity)
    before = picture(volume)
    volume.set_scanning(True)
    for mode in MODES:
        volume.scan.update_look(mode=mode, front=None, fan=0.7, lift=0.5, pulse=0.5)
        volume.scan.player.step(7)
    volume.scan.update_look(mode="Spotlight", front="cut")
    assert np.abs(picture(volume) - before).max() > 30
    volume.set_scanning(False)
    assert np.array_equal(picture(volume), before)


def test_fan_lift_and_pulse_at_nothing_are_the_plain_volume(volume):
    volume.set_scanning(True)
    volume.scan.update_look(mode="Whole")
    volume.scan.show_handle(False)
    volume.scan.player.go_to(25)
    volume.scan.show_handle(False)
    before = picture(volume)
    for name in ("fan", "lift", "pulse"):
        volume.scan.update_look(**{name: 1.0})
        assert np.abs(picture(volume) - before).max() > 30, name
        volume.scan.update_look(**{name: 0.0})
        volume.scan.show_handle(False)
        assert np.array_equal(picture(volume), before), name


def test_a_moment_looks_the_same_whatever_came_before(volume):
    scan = volume.scan
    volume.set_scanning(True)
    scan.player.set_time(2.0)
    first = scan.opacities([1.0] * N), scan.player.position, picture(volume)
    scan.player.play(backwards=True)
    scan.player.tick()
    scan.player.pause()
    scan.player.go_to(58)
    scan.player.backwards = False
    scan.player.set_time(2.0)
    assert scan.opacities([1.0] * N) == first[0]
    assert scan.player.position == first[1]
    assert np.array_equal(picture(volume), first[2])


def test_the_plane_count_can_change_during_a_scan(volume):
    volume.set_scanning(True)
    volume.scan.player.go_to(N - 1)
    volume.set_fill_settings(20, 1.0, True)
    volume._show_fill_layout()
    finish_loading(volume)
    assert volume.scan.player.n == 20
    assert volume.scan.player.position == 19
    assert volume.scan_panel.position.maximum() == 190
    assert volume.scan_panel.position.value() == 190


def test_captures_leave_the_handle_out(volume, tmp_path):
    volume.set_output_dir(str(tmp_path))
    volume.set_scanning(True)
    seen = picture(volume)
    volume._capture()
    folder = tmp_path / "Captures"
    saved = np.array(Image.open(folder / os.listdir(folder)[0]).convert("RGB")).astype(int)
    assert np.abs(saved - seen).max() > 30
    assert np.array_equal(picture(volume), seen)
    volume.scan.show_handle(False)
    assert np.array_equal(picture(volume), saved)


# --- volumes without frames inside ------------------------------------------------

def process(processor, video, folder, **settings):
    state = ProjectState()
    state.video_source = VideoSource(video)
    state.initial_frame, state.last_frame, state.sampling_rate = 10, 90, 5
    for name, value in settings.items():
        setattr(state, name, value)
    os.makedirs(folder, exist_ok=True)
    results, errors = [], []
    worker = processor(state, folder)
    worker.finished.connect(results.append)
    worker.error.connect(errors.append)
    worker.run()
    assert not errors
    return results[0]


@pytest.fixture
def film_scan(fake_interactor, tmp_path, numbered_video, request):
    """A result opened in a window, with its film at hand."""
    from ui.main_window import MainWindow
    window = MainWindow()
    folder = str(tmp_path / "out")
    if request.param == "orthogonal":
        window.state.current_mode, window.state.orthogonal_enabled = "Slice", True
        result = generate(numbered_video, folder)[1]
    elif request.param == "void":
        window.state.current_mode = "Cuboid"
        result = process(CuboidVoidProcessor, numbered_video, folder,
                         current_mode="Cuboid", border_left=0, border_right=0,
                         border_top=10, border_bottom=20)
    else:
        window.state.current_mode = "Cylinder"
        result = process(CylinderProcessor, numbered_video, folder,
                         current_mode="Cylinder", cylinder_center_x=160,
                         cylinder_center_y=90, cylinder_radius=80)
    window.state.video_source = VideoSource(numbered_video)
    window._on_generation_finished(result)
    window._present_result(window._last_result, "3d")
    yield SimpleNamespace(window=window, view=window._preview_3d, result=window._last_result,
                          kind=request.param)
    window.close()


def number_on_plane(case):
    """The number in the picture that travels, whatever part of a frame it has."""
    actor = case.view.scan.marks.film_actor()
    shown = actor.texture.to_array()[..., :3]
    whole = np.zeros((180, 320, 3), np.uint8)
    if case.kind == "cylinder":
        whole[10:170, 80:240] = np.array(Image.fromarray(shown).resize((160, 160)))
        return decode_index(whole) & 0b000111111000
    if case.kind == "void":
        whole[10:160] = np.array(Image.fromarray(shown).resize((320, 150)))
        return decode_index(whole)
    return decode_index(np.array(Image.fromarray(shown).resize((320, 180))))


@pytest.mark.parametrize("film_scan", ["orthogonal", "void", "cylinder"], indirect=True)
@pytest.mark.parametrize("inverted", [False, True])
def test_the_travelling_picture_is_the_frame_that_the_label_names(film_scan, inverted):
    view, scan = film_scan.view, film_scan.view.scan
    if inverted:
        view._invert_time()
    view.set_scanning(True)
    assert scan.on
    time_map = scan._part.time_map
    for frame in (time_map.start, time_map.start + 37, time_map.last):
        scan.player.go_to(frame - time_map.start)
        wait(lambda: scan._film_frame == frame)
        assert scan.label().split()[0] == str(frame)
        expected = frame & 0b000111111000 if film_scan.kind == "cylinder" else frame
        assert number_on_plane(film_scan) == expected
        # and it stands where that frame is in the volume
        depth = view._dims[2]
        z = time_map.position_of(frame, depth)
        assert scan.marks.film_actor().GetPosition()[2] == pytest.approx(
            depth - z if inverted else z)


@pytest.mark.parametrize("film_scan", ["orthogonal", "void", "cylinder"], indirect=True)
def test_turning_a_film_scan_off_leaves_nothing(film_scan):
    view = film_scan.view
    if film_scan.kind == "orthogonal":  # its own frame is read from the film too
        wait(lambda: view._frames.actors() and not view._frames.waiting())
    before = picture(view)
    view.set_scanning(True)
    wait(lambda: view.scan._film_frame is not None)
    assert np.abs(picture(view) - before).max() > 30
    view._redraw()  # keeps the scan
    assert view.scan.on and view.scan.marks.film_actor() is not None
    view.set_scanning(False)
    assert np.array_equal(picture(view), before)


@pytest.mark.parametrize("film_scan", ["void"], indirect=True)
def test_loading_is_shown_until_all_pictures_are_there(film_scan):
    view = film_scan.view
    view.set_scanning(True)
    view.scan_panel.refresh()
    assert not view.scan_panel.loading.isHidden()
    wait(lambda: view.scan.loading() is None)
    assert view.scan_panel.loading.isHidden()


@pytest.mark.parametrize("film_scan", ["void"], indirect=True)
def test_a_missing_film_can_be_located(film_scan, numbered_video, monkeypatch, tmp_path):
    view, scan = film_scan.view, film_scan.view.scan
    monkeypatch.setattr("ui.preview.volume_scan.find_video",
                        lambda info, folder: (None, "The film is not there"))
    view.set_scanning(True)
    assert "no film" in scan.label()
    assert not view.scan_panel.locate_button.isHidden()
    monkeypatch.setattr("ui.locate_video.QFileDialog.getOpenFileName",
                        lambda *a, **k: (numbered_video, ""))
    view.scan_panel.locate_button.click()
    wait(lambda: scan._film_frame == 10)
    assert view.scan_panel.locate_button.isHidden()
    assert number_on_plane(film_scan) == 10
