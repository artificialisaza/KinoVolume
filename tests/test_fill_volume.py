"""Live sliders: planes are kept and moved, and pictures stay within a budget."""

import json
import threading
import time

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from ui.preview.fill_volume import budget_limit, fit_size, loading_order
from tests.conftest import finish_loading, show_fill, wait


# --- arithmetic --------------------------------------------------------------

@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1920), (4096, 100), (64, 48)])
@pytest.mark.parametrize("planes", [1, 30, 300, 5000])
@pytest.mark.parametrize("budget", [2e7, 1.5e9])
def test_the_budget_is_used_but_never_exceeded(size, planes, budget):
    width, height = fit_size(*size, budget_limit(*size, planes, budget))
    assert width * height * 4 * planes <= budget
    if (width, height) != size:
        wider = fit_size(*size, budget_limit(*size, planes, budget) + 2)
        assert wider[0] * wider[1] * 4 * planes > budget


def test_a_spread_is_read_before_the_gaps():
    indices = list(range(0, 600, 2))
    order = loading_order(indices)
    assert sorted(order) == indices
    assert order[0] == 0 and order[23] == 598
    assert np.diff(order[:24]).max() <= 28
    assert loading_order([3, 5]) == [3, 5]


# --- planes are reused -------------------------------------------------------

def _count_reads(preview):
    reads = []
    original = preview._fill._read
    preview._fill._read = lambda path, limit: reads.append(path) or original(path, limit)
    return reads


def test_sliders_reuse_actors_and_pictures(preview3d, make_frames):
    frames_dir, dims = make_frames(count=30)
    show_fill(preview3d, frames_dir, dims)
    reads = _count_reads(preview3d)
    actors = preview3d._fill.actors()
    textures = [actor.texture for actor in actors]
    sliders = preview3d._fill_sliders
    for count, spacing in ((10, 1.0), (2, 4.0), (30, 0.5)):
        sliders.set_values(count, spacing, True)
        preview3d._show_fill_layout()
        shown = preview3d._fill.actors()
        assert len(shown) == count and set(shown) <= set(actors)
        assert [a.GetPosition()[2] for a in shown] == pytest.approx(
            list(preview3d.fill_view()[1].z))
        assert sum(bool(a.GetVisibility()) for a in actors) == count
    assert preview3d._fill.actors() == actors
    assert [actor.texture for actor in actors] == textures
    assert reads == []


def test_showing_the_same_frames_again_reads_nothing(preview3d, make_frames):
    frames_dir, dims = make_frames(count=12)
    show_fill(preview3d, frames_dir, dims)
    reads = _count_reads(preview3d)
    show_fill(preview3d, frames_dir, dims, count=6)
    assert reads == [] and len(preview3d._fill.actors()) == 6


@pytest.mark.parametrize("blend, front_to_back", [
    ("Standard", False), ("Ghost (front)", False), ("Ghost (far)", True)])
def test_drawing_order_follows_z_for_late_planes(preview3d, make_frames, blend,
                                                 front_to_back):
    frames_dir, dims = make_frames(count=40)
    preview3d._blend_combo.setCurrentText(blend)
    show_fill(preview3d, frames_dir, dims, count=5)
    preview3d._fill_sliders.count_spin.setValue(40)
    wait(lambda: len(preview3d._fill.actors()) == 40)
    finish_loading(preview3d)
    props = preview3d.plotter.renderer.GetViewProps()
    drawn = [props.GetItemAsObject(i).GetPosition()[2]
             for i in range(props.GetNumberOfItems())]
    assert len(drawn) == 40
    assert drawn == sorted(drawn, reverse=not front_to_back)


def test_late_planes_get_opacity_and_wireframe(preview3d, make_frames):
    frames_dir, dims = make_frames(count=20)
    show_fill(preview3d, frames_dir, dims, count=4)
    preview3d._toggle_wireframe()
    preview3d._opacity_slider.setValue(40)
    preview3d._blend_combo.setCurrentText("Depth fade (front)")
    preview3d._fill_sliders.count_spin.setValue(20)
    wait(lambda: len(preview3d._fill.actors()) == 20)
    finish_loading(preview3d)
    actors = preview3d._fill.actors()
    assert {a.GetProperty().GetRepresentation() for a in actors} == {1}
    assert [a.GetProperty().GetOpacity() for a in actors] == pytest.approx(
        preview3d.fill_view()[2])


# --- drawing -----------------------------------------------------------------

def test_dragging_draws_once_per_tick(preview3d, make_frames, monkeypatch):
    frames_dir, dims = make_frames(count=30)
    show_fill(preview3d, frames_dir, dims)
    renders = []
    monkeypatch.setattr(preview3d.plotter, "render", lambda *a, **k: renders.append(1))
    for count in range(2, 31):
        preview3d._fill_sliders.count_slider.setValue(count)
    assert renders == []
    wait(lambda: renders)
    assert len(renders) == 1
    assert len(preview3d.fill_view()[1].z) == 30


def test_the_view_stays_while_the_volume_changes(preview3d, make_frames):
    frames_dir, dims = make_frames(count=30)
    show_fill(preview3d, frames_dir, dims)
    preview3d.plotter.camera.zoom(1.5)
    position, focus, up = (np.array(v) for v in preview3d.plotter.camera_position)
    angle, depth = preview3d.plotter.camera.view_angle, preview3d._dims[2]
    preview3d._fill_sliders.spacing_spin.setValue(6.0)
    wait(lambda: preview3d._dims[2] != depth)
    preview3d._invert_time()
    after = [np.array(v) for v in preview3d.plotter.camera_position]
    assert after[0] - after[1] == pytest.approx(position - focus)
    assert after[1] - focus == pytest.approx([0, 0, (preview3d._dims[2] - depth) / 2])
    assert after[2] == pytest.approx(up)
    assert preview3d.plotter.camera.view_angle == angle


# --- loading -----------------------------------------------------------------

def test_planes_appear_while_others_are_still_read(preview3d, make_frames):
    frames_dir, dims = make_frames(count=60)
    gate = threading.Event()
    done = []
    original = preview3d._fill._read

    def slow(path, limit):
        if len(done) >= 10:
            gate.wait(5)
        done.append(path)
        return original(path, limit)
    preview3d._fill._read = slow
    preview3d.set_fill_settings(60, 1.0, True)
    preview3d.display_cuboid_fill(frames_dir, dims)
    wait(lambda: len(preview3d._fill.actors()) >= 10)
    assert preview3d.fill_is_loading()
    wait(lambda: preview3d._loading_label.text().startswith("Loading 1"))
    assert not preview3d._loading_row.isHidden()

    preview3d._loading_btn.click()
    gate.set()
    wait(lambda: not preview3d.fill_is_loading())
    loaded = len(preview3d._fill.actors())
    assert loaded < 20
    preview3d._draw_loaded_planes()
    assert preview3d._loading_btn.text() == "Continue"
    preview3d._loading_btn.click()
    finish_loading(preview3d)
    assert len(preview3d._fill.actors()) == 60 and preview3d._loading_row.isHidden()


def test_nothing_appears_after_clearing(preview3d, make_frames):
    frames_dir, dims = make_frames(count=30)
    original = preview3d._fill._read
    preview3d._fill._read = lambda *a: time.sleep(0.05) or original(*a)
    preview3d.display_cuboid_fill(frames_dir, dims)
    preview3d._fill.clear()
    end = time.monotonic() + 0.4
    wait(lambda: time.monotonic() > end)
    assert preview3d._fill.actors(hidden=True) == []
    assert preview3d.plotter.renderer.GetViewProps().GetNumberOfItems() == 0


def test_an_unreadable_frame_is_an_empty_plane(preview3d, make_frames):
    frames_dir, dims = make_frames(count=5)
    with open(f"{frames_dir}/frame_000002.png", "wb") as file:
        file.write(b"broken")
    show_fill(preview3d, frames_dir, dims)
    assert len(preview3d._fill.actors()) == 5


def test_memory_stays_in_budget_and_detail_returns(preview3d, make_frames, monkeypatch):
    frames_dir, dims = make_frames(count=40, width=160, height=120)
    fill = preview3d._fill
    fill._budget = 10 * 4 * 160 * 120
    most = []
    original = fill._on_decoded
    monkeypatch.setattr(fill, "_on_decoded", None, raising=False)
    fill._decoded.disconnect()
    fill._decoded.connect(lambda *a: (original(*a), most.append(fill.loaded_bytes())))
    show_fill(preview3d, frames_dir, dims, count=10)
    assert fill.detail() == ((160, 120), (160, 120), False)
    preview3d._fill_sliders.count_spin.setValue(40)
    wait(lambda: len(fill.actors()) == 40)
    finish_loading(preview3d)
    assert fill.detail()[2] is True
    preview3d._fill_sliders.count_spin.setValue(10)
    wait(lambda: fill.detail()[1] == (160, 120))
    finish_loading(preview3d)
    assert "full" in preview3d._quality_note.text()
    assert max(most) <= fill._budget


def test_quality_changes_reload_every_plane(preview3d, make_frames):
    frames_dir, dims = make_frames(count=6, width=800, height=600)
    show_fill(preview3d, frames_dir, dims)
    actors = preview3d._fill.actors()
    preview3d._quality_combo.setCurrentText("Low (512)")
    finish_loading(preview3d)
    assert preview3d._fill.detail()[1] == (512, 512)
    preview3d._quality_combo.setCurrentText("Full")
    finish_loading(preview3d)
    assert preview3d._fill.detail()[1] == (800, 600)
    assert preview3d._fill.actors() == actors


# --- the sliders -------------------------------------------------------------

def test_slider_labels_lock_and_reset(preview3d):
    sliders = preview3d._fill_sliders
    sliders.set_total(77)
    assert sliders.values() == (0, 1.0, True) and sliders.count_spin.value() == 8
    sliders.count_slider.setValue(24)
    assert sliders.count_label.text() == "24 of 77, every 3.3 frames"
    sliders.spacing_slider.setValue(1000)
    assert sliders.spacing_spin.value() == 20.0
    slider = sliders.spacing_slider
    press = QMouseEvent(QEvent.MouseButtonDblClick, QPointF(5, 5), QPointF(5, 5),
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(slider, press)
    assert sliders.values() == (24, 1.0, True)
    sliders.lock_check.setChecked(False)
    count, spacing, keep = sliders.values()
    assert keep is False and spacing == pytest.approx(7 / 23)
    # A count for a longer film survives showing a shorter one.
    sliders.set_total(10)
    assert sliders.count_spin.value() == 10 and sliders.values()[0] == 24


# --- settings in metadata ----------------------------------------------------

@pytest.fixture
def window(fake_interactor):
    from ui.main_window import MainWindow
    window = MainWindow()
    yield window
    window.close()


@pytest.mark.parametrize("old_file", [False, True])
def test_settings_are_saved_and_older_files_open(window, make_frames, tmp_path, old_file):
    from utils.export_metadata import save_export_metadata
    frames_dir, dims = make_frames(count=60)
    window.cuboid_controls.show_fill_settings(25, 2.5, False)
    save_export_metadata(str(tmp_path), window.state, {
        "result_mode": "Cuboid", "fill_mode": True, "frames_dir": frames_dir,
        "output_dir": str(tmp_path), "dimensions": dims})
    if old_file:
        path = tmp_path / "metadata.json"
        meta = json.loads(path.read_text())
        for name in ("fill_count", "fill_spacing", "fill_lock_length"):
            del meta["state_snapshot"]["mode_settings"][name]
        path.write_text(json.dumps(meta))
    window.cuboid_controls.show_fill_settings(0, 1.0, True)
    window._load_preview_from_metadata(str(tmp_path))
    layout = window._preview_3d.fill_view()[1]
    assert len(layout.z) == (6 if old_file else 25)
    assert window.cuboid_controls.fill_sliders.values() == (
        (0, 1.0, True) if old_file else (25, 2.5, False))


@pytest.mark.slow
def test_moving_120_planes_is_quick(preview3d, make_frames):
    frames_dir, dims = make_frames(count=120)
    show_fill(preview3d, frames_dir, dims)
    layouts = []
    for spacing in (2.0, 3.0, 4.0):
        preview3d._fill_sliders.set_values(120, spacing, True)
        start = time.perf_counter()
        preview3d._show_fill_layout(render=False)
        layouts.append(time.perf_counter() - start)
    assert min(layouts) < 0.05


def test_the_column_has_room_for_every_row(preview3d, make_frames):
    frames_dir, dims = make_frames()
    preview3d.resize(900, 700)
    preview3d.show()
    show_fill(preview3d, frames_dir, dims)
    column = preview3d.column
    assert column.widget().height() >= column.widget().sizeHint().height()
    assert column.geometry().bottom() == preview3d.height() - 1
    assert preview3d._fill_sliders.height() >= preview3d._fill_sliders.sizeHint().height()


def test_planes_that_load_late_are_not_cut_off(preview3d, make_frames):
    frames_dir, dims = make_frames(width=640, height=360)
    show_fill(preview3d, frames_dir, dims)
    camera = preview3d.plotter.camera
    near, far = camera.clipping_range
    towards = np.array(camera.focal_point) - camera.position
    towards /= np.linalg.norm(towards)
    width, height, depth = preview3d._dims
    for corner in np.ndindex(2, 2, 2):
        away = (np.array(corner) * (width, height, depth) - camera.position) @ towards
        assert near < away < far
