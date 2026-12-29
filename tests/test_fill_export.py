"""The exported Fill volume is the one on screen."""

import json
import os
import shutil

import cv2
import numpy as np
import pygltflib
import pytest
import pyvista as pv
import trimesh
from PIL import Image

from export.fill_mesh import HARD_EDGES, export_fill
from export.fill_scene import build_layout, list_frames
from export.time_shape import TimeShape
from tests.conftest import finish_exports, finish_loading, show_fill, wait


def _layout(frames_dir, dims, count=None, **options):
    paths = list_frames(frames_dir, dims["depth"])
    return paths, build_layout(dims["width"], dims["height"], len(paths),
                               count or len(paths), **options)


def _planes(path):
    """Exported planes by name: (vertices, uv, picture, front triangles)."""
    scene = trimesh.load(path, force="scene")
    planes = {}
    for node in scene.graph.nodes_geometry:
        matrix, name = scene.graph[node]
        mesh = scene.geometry[name]
        planes[node] = (trimesh.transform_points(mesh.vertices, matrix), mesh.visual.uv,
                        getattr(mesh.visual.material, "baseColorTexture", None)
                        or mesh.visual.material.image, mesh.faces[:2])
    return planes


# --- the look the user wants, which must not change --------------------------

def _colour_order(preview):
    """Which colour is on the left of the screen, seen from the front."""
    W, H, D = preview._dims
    preview.plotter.camera_position = [(W / 2, H / 2, -5 * W), (W / 2, H / 2, D / 2), (0, 1, 0)]
    row = preview.plotter.screenshot(return_img=True)[300].astype(int)
    red = np.flatnonzero(row[:, 0] > row[:, 1] + 60).mean()
    green = np.flatnonzero(row[:, 1] > row[:, 0] + 60).mean()
    return "red left" if red < green else "green left"


def test_first_frame_is_nearest_and_mirrored(preview3d, make_frames):
    frames_dir, dims = make_frames(count=5)  # red is on the left in the film
    show_fill(preview3d, frames_dir, dims)
    camera_z = preview3d.plotter.camera_position[0][2]
    depths = [abs(actor.GetBounds()[4] - camera_z) for actor in preview3d._fill.actors()]
    assert depths == sorted(depths)
    assert _colour_order(preview3d) == "green left"
    preview3d._invert_time()
    assert _colour_order(preview3d) == "red left"
    depths = [actor.GetBounds()[4] for actor in preview3d._fill.actors()]
    assert depths == sorted(depths)  # the order never changes


# --- GLB ---------------------------------------------------------------------

@pytest.mark.parametrize("alpha, options, mode", [
    (True, {}, "BLEND"), (True, {"edges": HARD_EDGES}, "MASK"), (False, {}, "OPAQUE"),
])
def test_glb_states_transparency_and_both_sides(tmp_path, make_frames, alpha, options, mode):
    paths, layout = _layout(*make_frames(count=12, alpha=alpha), count=5)
    path = export_fill(str(tmp_path / "a.glb"), paths, layout, **options)
    document = pygltflib.GLTF2().load(path)
    assert len(document.materials) == 5
    for material in document.materials:
        assert material.alphaMode == mode
        assert material.doubleSided is True
        if mode == "MASK":
            assert material.alphaCutoff == 0.5
    for mesh in document.meshes:
        for primitive in mesh.primitives:
            counts = {document.accessors[a].count for a in (
                primitive.attributes.POSITION, primitive.attributes.NORMAL,
                primitive.attributes.TEXCOORD_0)}
            assert counts == {4}


def test_glb_container_is_well_formed(tmp_path, make_frames):
    paths, layout = _layout(*make_frames(count=3, alpha=True))
    path = export_fill(str(tmp_path / "a.glb"), paths, layout)
    document = pygltflib.GLTF2().load(path)
    blob = document.binary_blob()
    assert int.from_bytes(open(path, "rb").read()[8:12], "little") == os.path.getsize(path)
    assert document.buffers[0].byteLength == len(blob)
    for view in document.bufferViews:
        assert view.byteOffset % 4 == 0
        assert view.byteOffset + view.byteLength <= len(blob)
    # Pictures are stored exactly as generated.
    view = document.bufferViews[document.images[1].bufferView]
    stored = blob[view.byteOffset:view.byteOffset + view.byteLength]
    assert stored == open(paths[1], "rb").read()


def test_first_and_last_frame_are_named_after_the_film(tmp_path, make_frames):
    paths, layout = _layout(*make_frames(count=77), count=8)
    path = export_fill(str(tmp_path / "a.glb"), paths, layout,
                       source_start=100, source_step=3)
    nodes = pygltflib.GLTF2().load(path).nodes
    assert nodes[0].name == "frame_000100" and nodes[-1].name == f"frame_{100 + 76 * 3:06d}"
    assert nodes[-1].extras == {"layer": 76, "film_frame": 328}
    z = [node.translation[2] for node in nodes]
    assert z[0] == pytest.approx(0.4) and z[-1] == 0  # first nearest to a +Z viewer


def test_opacity_is_exported(tmp_path, make_frames):
    paths, layout = _layout(*make_frames(count=3))
    path = export_fill(str(tmp_path / "a.glb"), paths, layout, edges=HARD_EDGES,
                       opacities=[1.0, 0.5, 0.25])
    materials = pygltflib.GLTF2().load(path).materials
    assert [m.alphaMode for m in materials] == ["OPAQUE", "BLEND", "BLEND"]
    assert materials[2].pbrMetallicRoughness.baseColorFactor == [1, 1, 1, 0.25]


@pytest.mark.parametrize("extension", ["glb", "obj"])
def test_smaller_textures(tmp_path, make_frames, extension):
    paths, layout = _layout(*make_frames(count=2, alpha=True))
    path = export_fill(str(tmp_path / f"a.{extension}"), paths, layout, max_texture=32)
    assert {picture.size for _, _, picture, _ in _planes(path).values()} == {(32, 24)}


# --- OBJ ---------------------------------------------------------------------

@pytest.mark.parametrize("extension", ["png", "tiff"])
def test_obj_can_be_moved(tmp_path, make_frames, extension):
    paths, layout = _layout(*make_frames(count=6, alpha=True, ext=extension), count=4)
    folder = tmp_path / "Año nuevo 2"
    path = export_fill(str(folder / "mi película.obj"), paths, layout)
    shutil.rmtree(os.path.dirname(paths[0]))
    moved = tmp_path / "elsewhere"
    shutil.move(folder, moved)
    material_file = [p for p in moved.iterdir() if p.suffix == ".mtl"][0]
    used = [line.split(" ", 1)[1] for line in material_file.read_text().splitlines()
            if line.startswith("map_")]
    assert len(used) == 8  # colour and transparency
    assert all((moved / name).exists() and name.isascii() and " " not in name for name in used)
    alpha = np.array(Image.open(moved / used[1]))
    assert alpha.ndim == 2 and alpha[0, 0] == 255 and alpha[24, 32] == 0
    assert len(trimesh.load(moved / os.path.basename(path), force="scene").geometry) == 4


def test_obj_replaces_its_own_older_textures_only(tmp_path, make_frames):
    paths, layout = _layout(*make_frames(count=6))
    path = str(tmp_path / "a.obj")
    export_fill(path, paths, layout)
    (tmp_path / "a_textures" / "mine.png").write_text("keep")
    _, smaller = _layout(os.path.dirname(paths[0]), {"width": 64, "height": 48, "depth": 6}, 2)
    export_fill(path, paths, smaller)
    assert sorted(p.name for p in (tmp_path / "a_textures").iterdir()) == [
        "layer_000000.png", "layer_000005.png", "mine.png"]


# --- failures ----------------------------------------------------------------

@pytest.mark.parametrize("extension", ["glb", "obj"])
def test_a_failed_export_leaves_the_old_file(tmp_path, make_frames, extension):
    paths, layout = _layout(*make_frames(count=3))
    path = tmp_path / "out" / f"a.{extension}"
    path.parent.mkdir()
    path.write_text("older export")
    os.remove(paths[2])
    with pytest.raises(OSError):
        export_fill(str(path), paths, layout)
    assert path.read_text() == "older export"
    assert [p.name for p in path.parent.iterdir()] == [path.name]


def test_glb_size_limit_is_explained(tmp_path, make_frames, monkeypatch):
    monkeypatch.setattr("export.glb_file._MAX_BYTES", 500)
    paths, layout = _layout(*make_frames(count=3))
    with pytest.raises(ValueError, match="4 GB"):
        export_fill(str(tmp_path / "a.glb"), paths, layout)


# --- the same picture as the preview -----------------------------------------

BENT = [TimeShape("arc", 250.0), TimeShape("arc", 200.0, upwards=True),
        TimeShape("twist", 100.0, other_way=True), TimeShape("stairs", 500.0),
        TimeShape("path", 100.0, path=((0, 0), (0.3, 0.6), (1, 1)))]


@pytest.mark.parametrize("extension", ["glb", "obj"])
@pytest.mark.parametrize("flipped, alpha, shape", [
    (False, False, TimeShape()), (False, True, TimeShape()), (True, False, TimeShape()),
    (True, True, TimeShape()), *((i % 2 > 0, False, shape) for i, shape in enumerate(BENT))])
def test_file_looks_like_the_preview(preview3d, tmp_path, make_frames,
                                     alpha, flipped, shape, extension):
    if alpha and extension == "obj":
        pytest.skip("trimesh ignores map_d; test_obj_can_be_moved checks it")
    frames_dir, dims = make_frames(count=9, alpha=alpha)
    if flipped:
        preview3d._time_inverted = True
    show_fill(preview3d, frames_dir, dims, count=3 if shape.is_straight else 9, spacing=2.0)
    preview3d.set_time_shape(shape)
    preview3d.update_planes()
    paths, layout, _ = preview3d.fill_view()
    path = export_fill(str(tmp_path / f"a.{extension}"), paths, layout)

    for actor in preview3d._fill.actors():
        actor.prop.lighting = False
    shown = preview3d.plotter.screenshot(return_img=True).astype(int)
    camera, focus, up = (np.array(v) for v in preview3d.plotter.camera_position)

    # Any other program looks at the turned object from the opposite side.
    W, H, D = preview3d._dims
    scale = max(W, H, D)
    turn = lambda p: ((W - p[0]) / scale, p[1] / scale, (D - p[2]) / scale)
    other = pv.Plotter(off_screen=True, window_size=(800, 600))
    other.set_background("#1e1e1e")
    planes = sorted(_planes(path).values(), key=lambda plane: plane[0][0, 2])
    for vertices, uv, image, faces in planes:
        corners = pv.PolyData(vertices, np.insert(faces, 0, 3, axis=1))
        corners.active_texture_coordinates = np.asarray(uv, np.float32)
        other.add_mesh(
            corners, texture=pv.numpy_to_texture(np.array(image)), lighting=False)
    other.camera_position = [turn(camera), turn(focus), tuple(up)]
    other.reset_camera_clipping_range()
    exported = other.screenshot(return_img=True).astype(int)
    other.close()

    a, b = (np.abs(p - p[0, 0]).max(-1) > 8 for p in (shown, exported))
    assert a.sum() > 5000
    assert (a & b).sum() / (a | b).sum() > 0.98
    different = (np.abs(shown - exported).max(-1) > 40).astype(np.uint8)
    if not shape.is_straight:   # has more edges, each a pixel of difference wide
        different = cv2.erode(different, np.ones((3, 3), np.uint8))
        assert different.sum() / a.sum() < 0.001
    assert different.sum() / a.sum() < 0.02


# --- in the window -----------------------------------------------------------

@pytest.fixture
def window(fake_interactor, monkeypatch, tmp_path, make_frames):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.said = []
    monkeypatch.setattr(window, "_report_export_failure",
                        lambda error, folder, what="": window.said.append(str(error)))
    monkeypatch.setattr(window, "_report_export_done", window.said.append)
    frames_dir, dims = make_frames(count=60, alpha=True)
    window._last_result = {
        "result_mode": "Cuboid", "fill_mode": True, "frames_dir": frames_dir,
        "output_dir": str(tmp_path), "dimensions": dims,
        "source_start": 10, "source_step": 2}
    from utils.export_metadata import save_export_metadata
    save_export_metadata(str(tmp_path), window.state, window._last_result)
    yield window
    window.close()


def _export_view(window, monkeypatch, path, **choices):
    from ui.fill_export_dialog import FillExportDialog

    def accept(dialog):
        for name, index in choices.items():
            getattr(dialog, f"_{name}").setCurrentIndex(index)
        return True
    monkeypatch.setattr(FillExportDialog, "exec", accept)
    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                        lambda *args: (str(path), ""))
    window._preview_3d._export_btn.click()
    finish_exports(window)


def test_exports_what_the_sliders_show(window, monkeypatch, tmp_path):
    window._on_preview_toggle(2)
    view = window._preview_3d
    view._fill_sliders.count_spin.setValue(20)
    view._fill_sliders.spacing_spin.setValue(3.0)
    wait(lambda: len(view.fill_view()[1].z) == 20)
    view._invert_time()
    view._opacity_slider.setValue(50)
    _export_view(window, monkeypatch, tmp_path / "view.glb")
    assert window.said == [str(tmp_path / "view.glb")]
    document = pygltflib.GLTF2().load(str(tmp_path / "view.glb"))
    assert len(document.nodes) == 20
    # depth 0.4 * 64 * 3 = 76.8 is now the longest side
    assert document.nodes[0].translation[2] == pytest.approx(1.0)
    assert document.accessors[0].max[0] == pytest.approx(64 / 76.8, abs=1e-4)
    assert document.materials[0].pbrMetallicRoughness.baseColorFactor[3] == 0.5
    note = json.loads((tmp_path / "metadata.json").read_text())["mesh_exports"][0]
    assert note["file"] == "view.glb" and note["planes"] == 20
    assert note["picture_flipped"] is True and note["opacity"] == [0.5]
    assert note["source_start"] == 10 and note["layers"][-1] == 59


def test_all_frames_keep_the_depth(window, monkeypatch, tmp_path):
    window._on_preview_toggle(2)
    window._preview_3d._blend_combo.setCurrentText("Depth fade (front)")
    _export_view(window, monkeypatch, tmp_path / "all.glb", planes=1, texture=2)
    document = pygltflib.GLTF2().load(str(tmp_path / "all.glb"))
    assert len(document.nodes) == 60
    assert document.nodes[0].translation[2] == pytest.approx(0.4)
    fade = [m.pbrMetallicRoughness.baseColorFactor[3] if m.pbrMetallicRoughness.baseColorFactor
            else 1.0 for m in document.materials]
    assert fade == sorted(fade, reverse=True)
    assert fade[0] == 1.0 and fade[-1] == pytest.approx(0.15)


def test_panel_settings_survive_leaving_3d(window):
    window._on_preview_toggle(2)
    view = window._preview_3d
    view._fill_sliders.count_spin.setValue(15)
    view._fill_sliders.spacing_spin.setValue(5.0)
    assert window.cuboid_controls.fill_sliders.values() == (15, 5.0, True)
    assert (window.state.fill_count, window.state.fill_spacing) == (15, 5.0)
    window._on_preview_toggle(0)
    window._on_preview_toggle(2)
    assert len(view.fill_view()[1].z) == 15
    assert view._fill_sliders.spacing_spin.value() == 5.0


def test_plane_order_is_ready_before_the_page_is_shown(window):
    window._on_preview_toggle(2)  # the window itself was never shown
    finish_loading(window._preview_3d)
    assert len(window._preview_3d._fill.actors()) == 6
    window._preview_3d._blend_combo.setCurrentText("X-ray (far)")
    assert window._preview_3d._fill.order() == "asc"
    assert window._preview_3d.fill_view()[2] == [0.4] * 6


def test_automatic_export_uses_the_sidebar_and_reports_problems(window, tmp_path):
    window.state.fill_count = 3
    window._export_mesh(window._last_result)
    finish_exports(window)
    assert len(pygltflib.GLTF2().load(str(tmp_path / "cuboid_fill.glb")).nodes) == 3
    window._last_result["frames_dir"] = str(tmp_path / "gone")
    window._export_mesh(window._last_result)
    finish_exports(window)
    assert window.said == ["There are no frame images to export."]


def test_full_quality_keeps_to_the_memory_budget(preview3d, make_frames, monkeypatch):
    monkeypatch.setattr(preview3d, "_ask_full", lambda gb: pytest.fail("asked"))
    frames_dir, dims = make_frames(count=20, width=640, height=480)
    preview3d.set_quality("Full")
    preview3d._fill._budget = 20 * 4 * 320 * 240
    show_fill(preview3d, frames_dir, dims)
    assert preview3d._quality_note.text().endswith("px to fit in memory")
    assert preview3d._fill.loaded_bytes() <= preview3d._fill._budget
    assert preview3d.quality() == "Full"
