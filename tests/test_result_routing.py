"""An open result is shown and exported as what it is, whatever mode is selected."""

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent

from models.result import (
    result_kind, result_mode, result_views, scene_id, tag_result,
)
from tests.conftest import finish_exports, show_fill

MODES = ["Cuboid", "Cylinder", "Rings", "Slice", "Slit-scan", "Slit-tear"]

RESULTS = {
    "cuboid_void": ("Cuboid", {"face_paths": {"front": "f.png"}, "dimensions": {}}),
    "cuboid_fill": ("Cuboid", {"fill_mode": True, "frames_dir": "frames"}),
    "cylinder": ("Cylinder", {"face_paths": {"surface": "s.png"}, "dimensions": {}}),
    "orthogonal": ("Slice", {"orthogonal": True}),
    "slittear": ("Slit-tear", {"image_path": "i.png", "rasterized_lines": [[(0, 0)]]}),
    "slitscan_planar": ("Slit-scan", {"image_path": "i.png",
                                      "sampling_mode": "Planar cut (3D)"}),
}
# kind -> (method for 2D, method for 3D)
METHODS = {
    "cuboid_void": ("_show_unfolded_preview", "_show_3d_preview"),
    "cuboid_fill": (None, "_show_cuboid_fill_3d"),
    "cylinder": ("_show_slice_preview", "_show_cylinder_3d_preview"),
    "orthogonal": ("_show_orthogonal_2d_preview", "_show_orthogonal_3d_preview"),
    "slittear": ("_show_slice_preview", "_show_slittear_3d_preview"),
    "slitscan_planar": ("_show_slice_preview", "_show_slitscan_3d_from_result"),
}
SHOW_METHODS = sorted({m for pair in METHODS.values() for m in pair if m})


@pytest.fixture
def window(fake_interactor):
    from ui.main_window import MainWindow
    win = MainWindow()
    yield win
    if win._preview_3d is not None:
        win._preview_3d.plotter.close()
    win.deleteLater()


@pytest.fixture
def shown(window, monkeypatch):
    """Record which preview was asked for instead of drawing it."""
    calls = []
    for name in SHOW_METHODS:
        monkeypatch.setattr(window, name, lambda *a, _n=name: calls.append(_n))
    return calls


# --- classification ---------------------------------------------------------

@pytest.mark.parametrize("kind", RESULTS)
def test_untagged_results_are_recognised(kind):
    mode, result = RESULTS[kind]
    assert result_kind(result) == kind
    assert result_mode(result) == mode


def test_unknown_and_plain_results():
    assert result_kind(None) is None and result_mode({}) is None
    assert result_kind({"image_path": "a.png"}) == "image"
    assert result_mode({"image_path": "a.png"}) is None
    assert result_mode({"image_path": "a.png", "sampling_mode": "Sweep"}) == "Slit-scan"
    assert result_views({"image_path": "a.png"}) == {"2d"}


def test_tag_wins_and_does_not_change_the_original():
    original = {"image_path": "a.png"}
    tagged = tag_result(original, "Rings")
    assert result_mode(tagged) == "Rings"
    assert original == {"image_path": "a.png"}


def test_scene_id_tells_results_apart():
    a = {"image_path": "i.png", "output_dir": "/a"}
    assert scene_id(a) == scene_id(dict(a))
    assert scene_id(a) != scene_id({**a, "output_dir": "/b"})


# --- routing ----------------------------------------------------------------

@pytest.mark.parametrize("selected", MODES)
@pytest.mark.parametrize("kind", RESULTS)
def test_every_result_is_drawn_as_itself(window, shown, kind, selected):
    mode, result = RESULTS[kind]
    window._last_result = tag_result(result, mode)
    window.mode_selector.mode_changed.emit(selected)
    for view, method in enumerate(METHODS[kind], start=1):
        if method is None:
            continue
        shown.clear()
        window._on_preview_toggle(view)
        assert shown == [method]


def test_buttons_follow_the_result_not_the_sidebar(window, shown):
    window._last_result = tag_result(RESULTS["cylinder"][1], "Cylinder")
    window.mode_selector.mode_changed.emit("Rings")
    assert window._btn_3d.isEnabled() and not window._btn_3d.isHidden()
    assert "Cylinder" in window._btn_3d.toolTip()

    window._last_result = tag_result({"image_path": "i.png"}, "Rings")
    window.mode_selector.mode_changed.emit("Cuboid")
    assert window._btn_2d.isEnabled()
    assert not window._btn_3d.isEnabled()


def test_generation_is_tagged_with_the_mode_that_started_it(window, shown, monkeypatch):
    monkeypatch.setattr(window, "_export_mesh", lambda result: None)
    window._generating_mode = "Cylinder"
    window.state.current_mode = "Cuboid"
    window._on_generation_finished(RESULTS["cylinder"][1])
    assert result_mode(window._last_result) == "Cylinder"
    assert shown == ["_show_cylinder_3d_preview"]


@pytest.mark.parametrize("kind, exporter", [
    ("cuboid_void", "export_cuboid_pdf"), ("cylinder", "export_cylinder_pdf"),
])
def test_pdf_uses_the_result(window, monkeypatch, tmp_path, kind, exporter):
    calls = []
    for name in ("export_cuboid_pdf", "export_cylinder_pdf"):
        monkeypatch.setattr(f"export.unfold_exporter.{name}",
                            lambda *a, _n=name, **k: calls.append(_n))
    monkeypatch.setattr(window, "_report_export_done", lambda path: None)
    face = tmp_path / "face.png"
    Image.fromarray(np.zeros((4, 4, 3), np.uint8)).save(face)
    mode, result = RESULTS[kind]
    result = {**result, "face_paths": {k: str(face) for k in result["face_paths"]},
              "output_dir": str(tmp_path)}
    window._last_result = tag_result(result, mode)
    window.state.current_mode = "Cylinder" if mode == "Cuboid" else "Cuboid"
    monkeypatch.setattr("ui.paper_dialog.PaperDialog.exec", lambda dialog: 1)
    window._on_export_pdf()
    finish_exports(window)
    assert calls == [exporter]


# --- one drag, one mode -----------------------------------------------------

def _drag_left_edge(window, border_attr):
    viewer = window.frame_viewer
    viewer.resize(640, 360)
    viewer.set_frame(np.zeros((180, 320, 3), np.uint8))
    viewer.repaint()
    window.grab()
    viewer._dragging = border_attr
    pos = QPointF(*viewer.frame_to_widget(40, 90))
    viewer.mouseMoveEvent(QMouseEvent(
        QEvent.MouseMove, pos, pos, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))


@pytest.mark.parametrize("mode, handle, own, other", [
    ("Slit-scan", "slitscan_left", "slitscan_border", "cuboid_border"),
    ("Cuboid", "left", "cuboid_border", "slitscan_border"),
])
def test_dragging_one_mask_leaves_the_other_alone(window, numbered_video, mode,
                                                  handle, own, other):
    from models.video_source import VideoSource
    window._on_video_loaded(VideoSource(numbered_video))
    window.mode_selector.mode_changed.emit(mode)
    sides = ("left", "right", "top", "bottom")
    before = [getattr(window.state, f"{other}_{s}") for s in sides]
    _drag_left_edge(window, handle)
    assert getattr(window.state, f"{own}_left") > 0
    assert [getattr(window.state, f"{other}_{s}") for s in sides] == before


# --- view settings between scenes -------------------------------------------

def _is_wireframe(preview):
    return all(a.GetProperty().GetRepresentation() == 1 for a in preview._fill.actors())


def test_redrawing_the_same_scene_keeps_view_settings(preview3d, make_frames):
    frames_dir, dims = make_frames()
    preview3d.begin_scene("a")
    show_fill(preview3d, frames_dir, dims)
    preview3d._toggle_wireframe()
    preview3d._invert_time()
    assert _is_wireframe(preview3d) and preview3d._time_inverted
    assert preview3d.begin_scene("a") is False
    show_fill(preview3d, frames_dir, dims)
    assert _is_wireframe(preview3d) and preview3d._time_inverted


def test_a_new_scene_starts_clean(preview3d, make_frames):
    frames_dir, dims = make_frames()
    preview3d.begin_scene("a")
    show_fill(preview3d, frames_dir, dims)
    preview3d._toggle_wireframe()
    preview3d._invert_time()
    preview3d.set_spinning(True)
    assert preview3d.begin_scene("b") is True
    show_fill(preview3d, frames_dir, dims)
    assert not _is_wireframe(preview3d)
    assert not preview3d._time_inverted and not preview3d.camera.is_spinning()
    assert not preview3d.camera.is_moving()
