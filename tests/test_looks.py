"""How a volume is looked at can be kept, and used for volumes of another size."""

import json

import numpy as np
import pytest
from PySide6.QtWidgets import QMessageBox

from models import session_file
from processing.visible_parts import Show
from tests.conftest import finish_loading, run_interface, show_fill
from tests.test_settings_you_keep import _generate, window  # noqa: F401 - a fixture
from ui.look_desk import SaveLookDialog
from ui.preview import camera_math as cm
from ui.preview import look as looks
from utils import settings
from utils.named_store import NamedStore


@pytest.fixture
def fill(preview3d, make_frames):
    draw(preview3d, "fill", *make_frames(count=12))
    return preview3d


def draw(view, scene, folder, dims):
    view.begin_scene(scene)
    view.scan.set_result({"fill_mode": True, "frames_dir": folder})
    show_fill(view, folder, dims)


def same(look, other):
    """Whether two looks are alike but for rounding."""
    if isinstance(look, dict):
        return set(look) == set(other) and all(same(look[name], other[name]) for name in look)
    if isinstance(look, (tuple, list)):
        return np.allclose(look, other)
    return look == pytest.approx(other) if isinstance(look, float) else look == other


def seen(view):
    view.plotter.render()
    return view.plotter.screenshot(return_img=True).astype(int)


def change_everything(view):
    view.set_background("#203040")
    view.set_opacity(0.37)
    view.set_blend("X-ray (far)")
    view.set_wireframe(True)
    view.set_planes(6, 2.5, False)
    view.set_visible_parts(Show("bright", 0.4, 0.1, 3, False))
    view.clipping.axis, view.clipping.position, view.clipping.slab = "Width", 0.3, True
    view.set_clipping(True)
    view.scan.update_look(mode="Trail", ghost=0.2, radius=3.0, fan=0.5, outline=False)
    view.scan.player.set_repeat("Loop")
    view.set_scanning(True)
    view.scan.go_to_part(0.4)
    view.camera.jump(cm.from_angles((10, 20, 5), 300, 35, 12, 4, parallel=True))


# --- a look by itself ---------------------------------------------------------------------

def test_a_look_brings_everything_back(fill):
    change_everything(fill)
    look = json.loads(json.dumps(fill.look()))
    fill.set_look(looks.BUILT_IN["As at the start"])
    fill.set_planes(0, 1.0, True)
    assert not fill.scan.on and not fill.clipping.on and fill.opacity() == 1
    fill.set_look(looks.clean(look))
    finish_loading(fill)
    assert same(fill.look(), looks.clean(look))
    assert fill.scan.on and fill.clipping.on and fill.planes() == (6, 2.5, False)
    assert fill.visible_parts() == Show("bright", 0.4, 0.1, 3, False)
    assert fill.background() == "#203040" and fill.is_wireframe()


def test_the_camera_fits_a_volume_of_another_size(fill, make_frames):
    fill.set_look(looks.BUILT_IN["Only what moves"])
    fill.set_visible_parts(Show())
    fill.camera.orbit(20, 10)
    fill.camera.finish()
    look, before = fill.look(), seen(fill)
    draw(fill, "larger", *make_frames(count=24, width=128, height=96, folder="larger"))
    fill.set_look(look)
    finish_loading(fill)
    assert np.abs(seen(fill) - before).mean() < 2


def test_a_missing_part_leaves_the_view_alone(fill):
    change_everything(fill)
    before = fill.look()
    fill.set_look({"colours": {"background": "#ffffff"}})
    after = fill.look()
    assert after["colours"] == {**before["colours"], "background": "#ffffff"}
    assert looks.without(after, "colours") == looks.without(before, "colours")


def test_a_look_of_a_filled_volume_on_one_without_frames(fill, make_frames):
    change_everything(fill)
    look = fill.look()
    red = np.full((40, 60, 3), (200, 20, 20), np.uint8)
    faces = {name: red for name in ("front", "back", "top", "bottom", "left", "right")}
    fill.begin_scene("hollow")
    fill.scan.set_result(None)
    fill.display_cuboid(faces, {"width": 60, "height": 40, "depth": 200})
    fill.set_look(look)
    assert fill.background() == "#203040" and fill.opacity() == pytest.approx(0.37)
    assert fill.is_wireframe() and fill.clipping.on and not fill.scan.on
    assert "visible" not in fill.look() and "planes" not in fill.look()


@pytest.mark.parametrize("name", looks.BUILT_IN)
def test_built_in_looks_are_whole_and_show_something(fill, name):
    look = looks.BUILT_IN[name]
    assert json.loads(json.dumps(looks.clean(look))) == json.loads(json.dumps(look))
    fill.set_look(look)
    finish_loading(fill)
    picture = seen(fill)
    if name != "Only what moves":  # nothing does in these frames
        assert np.abs(picture - picture[0, 0]).max() > 60
    fill.set_look(looks.BUILT_IN["As at the start"])
    assert fill.background() is None and not fill.scan.on and not fill.clipping.on


def test_built_in_looks_put_time_from_left_to_right():
    pose = cm.view(looks.BUILT_IN["Flat from the side"]["camera"]["view"], (64, 48, 500),
                   cm.home((64, 48, 500)), 1.5)
    assert np.allclose(pose.axes()[0], (0, 0, 1))


@pytest.mark.parametrize("name", ["left", "right", "top", "bottom"])
def test_flat_side_views_of_a_filled_volume_are_not_empty(fill, name):
    fill.camera.set_parallel(True)
    fill.show_view(name)
    fill.camera.jump(fill.camera.goal())
    picture = seen(fill)
    lit = np.abs(picture - picture[0, 0]).max(axis=2) > 60
    rows, columns = np.where(lit)
    box = lit[rows.min():rows.max() + 1, columns.min():columns.max() + 1]
    assert box.mean() > 0.95  # no gaps between the frames
    assert max(np.abs(np.subtract(cm.angles(fill.camera.goal())[:2], cm.VIEWS[name]))) < 5.1
    fill.camera.set_parallel(False)
    fill.show_view(name)
    fill.camera.jump(fill.camera.goal())
    assert np.allclose(cm.angles(fill.camera.goal())[:2], cm.VIEWS[name])


@pytest.mark.parametrize("nonsense", [
    None, [], {}, {"camera": {"position": (1, 2, 3)}}, {"colours": {"opacity": "thick"}},
    {"camera": {"position": (1, 2, 3), "focal": (1, 2, 3), "up": (0, 1, 0), "dims": (1, 1, 1)}},
    {"camera": {"position": (1, 2, 3), "focal": (0, 0, 0), "up": (0, 1, 0), "dims": (0, 1, 1)}},
    {"visible": {"what": "ghosts"}}, {"scan": {"mode": "Teleport"}}, {"made up": {"a": 1}},
])
def test_nonsense_is_refused(nonsense):
    with pytest.raises(ValueError):
        looks.clean(nonsense)


def test_what_is_good_in_a_damaged_look_is_used():
    look = looks.clean({"colours": {"opacity": 7, "blend": "Fog", "background": "#zzzzzz"},
                        "cut": {"on": True, "axis": "Sideways"}, "camera": 5})
    assert look == {"colours": {"opacity": 1.0}, "cut": {"on": True}}


# --- in the window ------------------------------------------------------------------------

def test_each_result_comes_back_as_it_was_left(window):  # noqa: F811
    window.state.current_mode = "Cuboid"
    first = _generate(window)
    view = window._preview_3d
    view.set_look(looks.BUILT_IN["On white paper"])
    view.camera.orbit(30, 5)
    view.camera.finish()
    pose = view.camera.goal()
    second = _generate(window)
    assert view.background() == "#ffffff"           # as ever, the background stays
    assert not cm.is_close(view.camera.goal(), pose)
    view.set_background("#000000")
    view.set_inverted(True)
    window._open_shelved(first)
    assert view.background() == "#ffffff" and cm.is_close(view.camera.goal(), pose)
    assert not view.is_inverted()
    window._open_shelved(second)
    assert view.is_inverted() and view.background() == "#000000"


def test_one_look_for_every_volume(window):  # noqa: F811
    window.state.current_mode = "Cuboid"
    first = _generate(window)
    view = window._preview_3d
    window.look_desk.set_same(True)
    assert settings.load_setting("same_look") is True
    view.set_look(looks.BUILT_IN["Opened in the middle"])
    _generate(window)
    assert view.clipping.on
    view.set_clipping(False)
    window._open_shelved(first)
    assert not view.clipping.on
    window.look_desk.set_same(False)


def test_a_new_name_for_the_folder_keeps_the_look(window, monkeypatch):  # noqa: F811
    window.state.current_mode = "Cuboid"
    item = _generate(window)
    view = window._preview_3d
    view.set_look(looks.BUILT_IN["On white paper"])
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText",
                        lambda *a, **k: ("another name", True))
    window._rename_result(item)
    assert item.name == "another name"
    assert view.background() == "#ffffff" and view.camera.goal().parallel


def test_a_session_remembers_looks(window, tmp_path, monkeypatch):  # noqa: F811
    window.state.current_mode = "Cuboid"
    item = _generate(window)
    window._save_results([item])
    view = window._preview_3d
    view.set_look(looks.BUILT_IN["On white paper"])
    path = str(tmp_path / "with looks.kinovolume")
    assert window.session_desk._save_to(path)
    view.set_look(looks.BUILT_IN["Opened in the middle"])
    assert not window.session_desk._is_changed()    # looking around isn't a change
    assert window.session_desk.open(path)
    assert view.background() == "#ffffff" and view.camera.goal().parallel
    assert not view.clipping.on

    with open(path, encoding="utf-8") as file:
        document = json.load(file)
    document["results"][0]["look"] = {"camera": "upside down"}
    with open(path, "w", encoding="utf-8") as file:
        json.dump(document, file)
    assert session_file.read(path) and window.session_desk.open(path)
    assert window.shelf.current is not None


def test_saving_renaming_and_deleting(window, monkeypatch):  # noqa: F811
    window.state.current_mode = "Cuboid"
    _generate(window)
    desk, view = window.look_desk, window._preview_3d
    view.set_look(looks.BUILT_IN["On white paper"])
    monkeypatch.setattr(desk, "ask_what_to_save", lambda look: ("Mine", ["colours"]))
    desk.save()
    view.set_look(looks.BUILT_IN["As at the start"])
    desk.use_own("Mine")
    assert view.background() == "#ffffff" and not view.camera.goal().parallel
    monkeypatch.setattr("ui.look_desk.QInputDialog.getText", lambda *a, **k: ("Yours", True))
    desk.rename("Mine")
    desk.fill_menu()
    texts = [action.text() for action in desk.menu.actions()]
    assert "Yours" in texts and "Mine" not in texts
    glass = next(a for a in desk.menu.actions() if a.text() == "Glass")
    assert not glass.isEnabled()                    # this volume is hollow
    monkeypatch.setattr("ui.look_desk.QMessageBox.question",
                        lambda *a, **k: QMessageBox.Yes)
    desk.delete("Yours")
    assert desk.store.names("3d") == []


def test_the_dialog_needs_a_name_and_a_part(fill):
    dialog = SaveLookDialog(fill.look())
    assert set(dialog.parts) == set(looks.PARTS) and not dialog.save_btn.isEnabled()
    dialog.name.setText("  Dark   room ")
    assert dialog.save_btn.isEnabled()
    for box in dialog.parts.values():
        box.setChecked(False)
    assert not dialog.save_btn.isEnabled()
    dialog.parts["camera"].setChecked(True)
    assert dialog.chosen() == ("Dark room", ["camera"])


def test_a_damaged_file_is_set_aside(tmp_path):
    store = NamedStore(".kinovolume_looks.json", "looks")
    store.save("3d", "A", {"cut": {"on": True}})
    with open(store._path, "w", encoding="utf-8") as file:
        file.write("{broken")
    assert store.names("3d") == []
    store.save("3d", "B", {"cut": {"on": True}})
    assert store.names("3d") == ["B"]
    with open(store._path + ".damaged", encoding="utf-8") as file:
        assert file.read() == "{broken"
    run_interface(0.01)
