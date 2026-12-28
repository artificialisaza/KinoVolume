"""Cutting the 3D view open."""

import numpy as np
import pytest

from tests.conftest import finish_loading, show_fill
from ui.preview.clipping import Clipping

DIMS = (160.0, 90.0, 100.0)


def picture(view):
    view.plotter.render()
    return view.plotter.screenshot(return_img=True)


def lit(image):
    """Pixels that show something."""
    return np.abs(image.astype(int) - image[0, 0]).max(axis=2) > 12


@pytest.fixture
def view(preview3d):
    faces = {side: np.full((90, 160, 3), (220, 60, 60), np.uint8)
             for side in ("front", "back")}
    faces["left"] = faces["right"] = np.full((90, 100, 3), (60, 220, 60), np.uint8)
    faces["top"] = faces["bottom"] = np.full((100, 160, 3), (80, 80, 230), np.uint8)
    preview3d.begin_scene("a")
    preview3d.display_cuboid(faces, {"width": 160, "height": 90, "depth": 100})
    return preview3d


def test_cuts_stand_where_the_settings_say():
    clip = Clipping()
    clip.position = 0.25
    (point, normal), = clip.cuts(DIMS)
    assert np.allclose(point, (0, 0, 25)) and normal == (0, 0, 1)
    clip.flip = True
    assert clip.cuts(DIMS)[0][1] == (0, 0, -1)
    clip.axis, clip.flip = "Width", False
    (point, normal), = clip.cuts(DIMS)
    assert np.dot(point, normal) == pytest.approx(-120)  # a quarter from +X
    clip.axis = "Height"
    (point, normal), = clip.cuts(DIMS)
    assert np.dot(point, normal) == pytest.approx(-67.5)
    clip.axis, clip.position, clip.slab, clip.thickness = "Time", 0.5, True, 0.2
    cuts = clip.cuts(DIMS)
    assert [round(point[2]) for point, _ in cuts] == [40, 60]
    assert cuts[0][1] == (0, 0, 1) and cuts[1][1] == (0, 0, -1)


def test_cutting_empties_the_picture_and_closing_restores_it(view):
    view.show_view("left")
    view.camera.finish()
    whole = picture(view)
    view._toolbar._clip_plane_btn.click()
    assert not view._clip_panel.isHidden()
    cut = picture(view)
    # From the left (+X) time runs across the picture: half of it is gone
    assert lit(cut).sum() == pytest.approx(lit(whole).sum() / 2, rel=0.08)
    halves = lit(cut)[:, :400].sum(), lit(cut)[:, 400:].sum()
    view._clip_panel.flip.setChecked(True)
    other = picture(view)
    flipped = lit(other)[:, :400].sum(), lit(other)[:, 400:].sum()
    assert np.sign(halves[0] - halves[1]) == -np.sign(flipped[0] - flipped[1])
    view._toolbar._clip_plane_btn.click()
    assert view._clip_panel.isHidden()
    assert np.array_equal(picture(view), whole)


def test_a_slab_is_as_thick_as_asked(view):
    view.show_view("left")
    view.camera.finish()
    whole = lit(picture(view)).sum()
    view.set_clipping(True)
    view._clip_panel.slab.setChecked(True)
    view._clip_panel.thickness.setValue(200)
    assert lit(picture(view)).sum() == pytest.approx(whole / 5, rel=0.15)
    assert not view._clip_panel.flip.isEnabled()


@pytest.mark.parametrize("axis", ["Width", "Height", "Free"])
def test_every_axis_cuts(view, axis):
    whole = picture(view)
    view.set_clipping(True)
    view._clip_panel.axis.setCurrentText(axis)
    assert not np.array_equal(picture(view), whole)
    view.set_clipping(False)
    assert np.array_equal(picture(view), whole)


def test_width_starts_at_the_viewers_left(view):
    view.show_view("front")
    view.camera.finish()
    view.set_clipping(True)
    view._clip_panel.axis.setCurrentText("Width")
    image = lit(picture(view))
    assert image[:, 420:].sum() > 1000
    # Left of the middle only the inside of the box is seen, never the front
    red = view.plotter.screenshot(return_img=True)[300, 420:600]
    assert (red[:, 0] > red[:, 2]).mean() > 0.9


def test_free_faces_the_viewer(view):
    view.show_view("right")
    view.camera.finish()
    view.set_clipping(True)
    view._clip_panel.axis.setCurrentText("Free")
    assert np.allclose(view._clipping.direction, (1, 0, 0), atol=1e-6)


def test_the_cut_survives_a_redraw_and_ends_with_the_scene(view):
    view.set_clipping(True)
    view._clip_panel.position.setValue(300)
    cut = picture(view)
    view._redraw()
    assert np.array_equal(picture(view), cut)
    _, args, kwargs = view._last_display_call
    view.begin_scene("b")
    view.display_cuboid(*args, **kwargs)
    assert view._clip_panel.isHidden()
    assert all(not actor.GetMapper().GetClippingPlanes()
               or actor.GetMapper().GetClippingPlanes().GetNumberOfItems() == 0
               for actor in view._mesh_actors)
    view.set_clipping(True)
    assert view._clipping.position == 0.5


def test_planes_that_load_later_are_cut_too(preview3d, make_frames):
    folder, dims = make_frames(40)
    preview3d.begin_scene("fill")
    show_fill(preview3d, folder, dims, count=5)
    preview3d.set_clipping(True)
    preview3d._fill_sliders.count_spin.setValue(40)
    preview3d._show_fill_layout()
    finish_loading(preview3d)
    actors = preview3d._fill.actors()
    assert len(actors) == 40
    assert all(a.GetMapper().GetClippingPlanes().GetNumberOfItems() == 1 for a in actors)
