"""Quality is remembered, long faces keep their detail, reductions are stated."""

import numpy as np
import pytest

from ui.preview.texture_tiles import split_for_texture


@pytest.fixture
def window(fake_interactor):
    from ui.main_window import MainWindow
    window = MainWindow()
    yield window
    window.close()


# --- remembering the choice --------------------------------------------------

def _cuboid(tmp_path, name="a"):
    from PIL import Image
    folder = tmp_path / name
    folder.mkdir()
    paths = {}
    for face, (h, w) in dict(front=(20, 30), back=(20, 30), left=(20, 40),
                             right=(20, 40), top=(40, 30), bottom=(40, 30)).items():
        paths[face] = str(folder / f"{face}.png")
        Image.fromarray(np.full((h, w, 3), 128, np.uint8)).save(paths[face])
    return {"result_mode": "Cuboid", "output_dir": str(folder), "face_paths": paths,
            "dimensions": {"width": 30, "height": 20, "depth": 40}}


def test_full_stays_full_for_other_views(window, tmp_path):
    window._last_result = _cuboid(tmp_path)
    window._on_preview_toggle(2)
    window._preview_3d._quality_combo.setCurrentText("Full")
    window._on_preview_toggle(1)
    window._on_preview_toggle(2)
    assert window._preview_3d.quality() == "Full"
    window._last_result = _cuboid(tmp_path, "b")
    window._on_preview_toggle(2)
    assert window._preview_3d.quality() == "Full"
    assert window._preview_3d._current_max_tex == 0
    assert window.cylinder_controls.preview_quality_combo.currentText() == "Full"


def test_cylinder_setting_is_the_same_setting(window, tmp_path):
    combo = window.cylinder_controls.preview_quality_combo
    combo.setCurrentText("Low")
    combo.setCurrentText("No preview")
    window._last_result = _cuboid(tmp_path)
    window._on_preview_toggle(2)
    assert window._preview_3d.quality() == "Low"
    window._preview_3d._quality_combo.setCurrentText("Ultra (4096)")
    assert window.state.preview_quality == "Ultra"
    assert combo.currentText() == "No preview"  # still opted out


# --- tiles -------------------------------------------------------------------

@pytest.mark.parametrize("height, width, limit", [
    (10, 10, 16), (16, 16, 16), (17, 5, 16), (5, 100, 16), (61, 47, 7), (3, 1000, 3),
])
def test_tiles_rejoin_to_the_original(height, width, limit):
    image = np.random.default_rng(1).integers(0, 255, (height, width, 3), np.uint8)
    rebuilt = np.zeros_like(image)
    covered = np.zeros((height, width), int)
    for tile in split_for_texture(image, limit):
        h, w = tile.image.shape[:2]
        assert h <= limit and w <= limit
        cols = np.arange(round(tile.u_range[0] * width), round(tile.u_range[1] * width))
        rows = np.arange(round((1 - tile.v_range[1]) * height),
                         round((1 - tile.v_range[0]) * height))
        # Look up every pixel centre through the tile's own coordinates.
        tu = tile.texture_coordinates((cols + 0.5) / width, np.zeros(len(cols)))[:, 0]
        tv = tile.texture_coordinates(np.zeros(len(rows)), 1 - (rows + 0.5) / height)[:, 1]
        c = np.floor(tu * w + 1e-6).astype(int)
        r = np.floor((1 - tv) * h + 1e-6).astype(int)
        rebuilt[np.ix_(rows, cols)] = tile.image[np.ix_(r, c)]
        covered[np.ix_(rows, cols)] += 1
    assert (covered == 1).all()
    assert (rebuilt == image).all()


def _view_strip(preview, start, end, height):
    """Look straight at columns start..end of a flat picture; return its render."""
    camera = preview.plotter.camera
    camera.parallel_projection = True
    middle = (start + end) / 2
    camera.position, camera.focal_point = (middle, height / 2, 100), (middle, height / 2, 0)
    camera.up = (0, 1, 0)
    window_w, window_h = preview.plotter.window_size
    camera.parallel_scale = (end - start) * window_h / window_w / 2
    preview.plotter.reset_camera_clipping_range()
    return preview.plotter.screenshot(return_img=True).astype(int)


def _flat(preview, image):
    h, w = image.shape[:2]
    preview._start_scene([image])
    preview._add_textured_quad([(0, 0, 0), (w, 0, 0), (w, h, 0), (0, h, 0)],
                               [(0, 0), (1, 0), (1, 1), (0, 1)], image)


def test_graphics_limit_is_known(preview3d):
    preview3d.plotter.render()
    assert preview3d._texture_limit() >= 2048


@pytest.mark.parametrize("start", [0, 9990, 14980, 29960])
def test_long_picture_keeps_single_pixel_stripes(preview3d, start):
    """Beyond the limit this used to fade to flat grey without a message."""
    image = np.zeros((40, 30000, 3), np.uint8)
    image[:, ::2] = 255
    preview3d.set_quality("Full")
    _flat(preview3d, image)
    assert len(preview3d._mesh_actors) > 1
    row = _view_strip(preview3d, start, start + 40, 40)[300, :, 0]
    assert row.max() - row.min() > 150


def test_no_visible_joint_between_tiles(preview3d):
    preview3d._gpu_texture_limit = 128
    ramp = np.linspace(0, 255, 500).round().astype(np.uint8)
    image = np.repeat(np.tile(ramp, (40, 1))[..., None], 3, axis=2)
    preview3d.set_quality("Full")
    _flat(preview3d, image)
    tiled = _view_strip(preview3d, 100, 400, 40)
    assert len(preview3d._mesh_actors) == 4
    preview3d._gpu_texture_limit = 16384
    _flat(preview3d, image)
    whole = _view_strip(preview3d, 100, 400, 40)
    assert np.abs(tiled - whole).max() <= 2


def test_long_cylinder_is_drawn_in_tiles(preview3d):
    preview3d._gpu_texture_limit = 100
    preview3d.set_quality("Full")
    face = np.zeros((40, 40, 3), np.uint8)
    preview3d.display_cylinder(
        {"surface": np.zeros((250, 90, 3), np.uint8), "cap_front": face, "cap_back": face},
        {"radius": 20, "depth": 250, "circumference": 90})
    tubes = preview3d._mesh_actors[:-2]
    assert len(tubes) == 3
    spans = sorted(actor.GetBounds()[4:6] for actor in tubes)
    assert spans[0][0] == 0 and spans[-1][1] == 250
    assert [a[1] for a in spans[:-1]] == pytest.approx([b[0] for b in spans[1:]])


# --- saying what is shown ----------------------------------------------------

def test_each_side_is_limited_separately(preview3d):
    """A long face used to be shrunk across as well, to a few pixels."""
    preview3d.set_quality("High")
    assert preview3d._fit(np.zeros((5000, 300, 3), np.uint8)).shape == (2048, 300, 3)


@pytest.mark.parametrize("quality, text", [
    ("Full", "Showing 5000 × 40 (full)"),
    ("High", "Reduced from 5000 to 2048 px"),
])
def test_note_states_what_is_shown(preview3d, quality, text):
    preview3d.set_quality(quality)
    face = np.zeros((40, 40, 3), np.uint8)
    long = np.zeros((40, 5000, 3), np.uint8)
    faces = dict(front=face, back=face, left=long, right=long, top=face, bottom=face)
    preview3d.display_cuboid(faces, {"width": 40, "height": 40, "depth": 5000})
    assert preview3d._quality_note.text() == text
    assert not preview3d._quality_note.isHidden()


@pytest.mark.parametrize("accepts, expected", [(True, "Full"), (False, "Ultra")])
def test_very_large_scene_asks_once(preview3d, monkeypatch, accepts, expected):
    asked, chosen = [], []
    monkeypatch.setattr(preview3d, "_ask_full", lambda gb: asked.append(gb) or accepts)
    preview3d.quality_changed.connect(chosen.append)
    huge = np.broadcast_to(np.zeros(1, np.uint8), (30000, 30000, 3))  # takes no memory
    preview3d.set_quality("Full")
    preview3d._start_scene([huge])
    preview3d._start_scene([huge])
    assert len(asked) == 1 and asked[0] == pytest.approx(3.35, abs=0.01)
    assert preview3d.quality() == expected
    assert chosen == ([] if accepts else ["Ultra"])


def test_no_visible_joint_when_translucent(preview3d):
    preview3d.set_quality("Full")
    image = np.full((40, 500, 3), 200, np.uint8)
    preview3d._gpu_texture_limit = 128
    _flat(preview3d, image)
    assert len(preview3d._mesh_actors) == 4
    for actor in preview3d._mesh_actors:
        actor.prop.opacity = 0.5
    # A joint drawn twice (or not at all) would stand out from the flat colour.
    picture = _view_strip(preview3d, 100, 400, 40)[290:310, 5:-5]
    assert picture.max() - picture.min() <= 2
