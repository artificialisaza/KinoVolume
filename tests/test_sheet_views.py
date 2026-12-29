"""Volumes in space on a comparison sheet."""

import os

import numpy as np
import pytest
from PIL import Image

from export import comparison_sheet as sheets
from export.comparison_sheet import Entry, Sheet
from models import recipe
from tests.conftest import finish_exports, wait
from tests.test_settings_you_keep import _generate, window  # noqa: F401 - a fixture
from ui.preview import camera_math as cm
from ui.preview import look as looks
from ui.sheet_dialog import SheetDialog
from ui.sheet_views import OPEN, OWN, WHOLE, SheetViews, View, common_box


@pytest.fixture
def three(window):  # noqa: F811
    """A hollow volume, a filled one and a flat picture; the hollow one is open."""
    window.state.current_mode = "Cuboid"
    hollow = _generate(window)
    window.state.cuboid_fill_mode = "Fill"
    filled = _generate(window)
    window.state.current_mode = "Slice"
    flat = _generate(window)
    window._open_shelved(hollow, "3d")
    return window, hollow, filled, flat


def ready(ask):
    wait(lambda: not ask._views.left(), 20)
    return ask.sheet()


def choose(combo, data):
    combo.setCurrentIndex(combo.findData(data))


def test_every_volume_gets_a_picture_and_the_window_its_view_back(three, tmp_path):
    window, hollow, filled, flat = three
    view = window._preview_3d
    view.set_look(looks.BUILT_IN["On white paper"])
    view.camera.orbit(25, 5)
    view.camera.finish()
    before, settings = view.look(), recipe.take(window.state)
    views = SheetViews(window)
    ask = SheetDialog(window.shelf.items, [], str(tmp_path), window, views)
    assert not views.taken and ask.look_combo.isHidden()    # nothing is done unasked
    choose(ask.picture_combo, "3d view")
    assert "Taking picture 1 of 2" in ask.size_label.text() and not ask.save_btn.isEnabled()
    sheet = ready(ask)
    assert sheet.layout == sheets.GRID and ask.save_btn.isEnabled()
    volumes = [entry for entry in sheet.entries if entry.volume]
    assert len(volumes) == 2 and len(sheet.entries) == 3
    assert {entry.paper for entry in volumes} == {"#ffffff", None}
    assert "can't be compared" in sheet.footer()
    choose(ask.look_combo, "name:Frames far apart")         # changes the planes of one of them
    sheet = ready(ask)
    assert {entry.paper for entry in sheet.entries if entry.volume} == {"#000000"}
    assert "equally large" in sheet.footer()
    taken = dict(views.taken)
    choose(ask.look_combo, OWN)
    assert views.taken == taken and not views.left()        # kept, not taken again
    ask.reject()
    views.close()
    assert not os.path.exists(views.folder.name)
    assert not window.look_desk.paused and window.current_view() == "3d"
    assert view.background() == "#ffffff"
    assert cm.is_close(view.camera.goal(), cm.CameraPose(**{
        name: value for name, value in before["camera"].items() if name != "dims"}))
    assert recipe.take(window.state) == settings and filled.look is not None
    window._open_shelved(filled, "3d")
    assert view.background() is None and view.is_fill()


def test_no_volume_is_cut_off_and_all_have_the_same_shape(three, tmp_path):
    window = three[0]
    views = SheetViews(window)
    ask = SheetDialog(window.shelf.items, [], str(tmp_path), window, views)
    choose(ask.picture_combo, "3d view")
    for look in ("own", "name:As at the start", "name:On white paper", "name:Flat from the side"):
        choose(ask.look_combo, look)
        sheet = ready(ask)
        volumes = [entry for entry in sheet.entries if entry.volume]
        assert len(set(sheets.shapes_of(Sheet(tuple(volumes))))) == 1
        boxes = [view.box for (_, name), view in views.taken.items() if name == look]
        assert all(0 < left < right < 1 and 0 < top < bottom < 1
                   for left, top, right, bottom in boxes), (look, boxes)
    choose(ask.look_combo, "name:Glass")
    ready(ask)
    assert "Only filled Cuboids" in ask.size_label.text()
    ask.reject()
    views.close()


def test_all_like_the_open_one(three, tmp_path):
    window, hollow, filled, flat = three
    window._preview_3d.set_look(looks.BUILT_IN["Opened in the middle"])
    views = SheetViews(window)
    ask = SheetDialog(window.shelf.items, [filled], str(tmp_path), window, views)
    choose(ask.picture_combo, "3d view")
    choose(ask.look_combo, OPEN)
    assert len(ready(ask).entries) == 1
    assert window._preview_3d.clipping.on and window._preview_3d.is_fill()
    ask.reject()
    views.close()
    window._open_shelved(filled, "3d")
    assert not window._preview_3d.clipping.on


def test_without_a_volume_open_the_3d_view_is_empty_again(three, tmp_path):
    window, hollow, filled, flat = three
    window._open_shelved(flat, "2d")
    page = window.preview_stack.currentWidget()
    views = SheetViews(window)
    ask = SheetDialog(window.shelf.items, [], str(tmp_path), window, views)
    choose(ask.picture_combo, "3d view")
    ready(ask)
    ask.reject()
    views.close()
    assert window.preview_stack.currentWidget() is page and window.current_view() == "2d"


def test_closing_in_the_middle(three, tmp_path):
    window = three[0]
    views = SheetViews(window)
    ask = SheetDialog(window.shelf.items, [], str(tmp_path), window, views)
    choose(ask.picture_combo, "3d view")
    wait(lambda: views._now is not None, 5)
    ask.reject()
    views.close()
    assert not views._timer.isActive() and not window.look_desk.paused


def test_a_volume_without_its_files_is_named(three, tmp_path, monkeypatch):
    window, hollow, filled, flat = three
    present = window._present_result

    def fail(result, view):
        if result is hollow.result:
            raise OSError("gone")
        present(result, view)
    monkeypatch.setattr(window, "_present_result", fail)
    views = SheetViews(window)
    ask = SheetDialog(window.shelf.items, [], str(tmp_path), window, views)
    choose(ask.picture_combo, "3d view")
    ready(ask)
    assert "can't be drawn" in ask.size_label.text() and not ask.save_btn.isEnabled()
    monkeypatch.setattr(window, "_present_result", present)
    ask.reject()
    views.close()


def test_it_is_saved_with_volumes(three, tmp_path, monkeypatch):
    window = three[0]
    target = str(tmp_path / "volumes.png")
    monkeypatch.setattr("ui.sheet_dialog.QFileDialog.getSaveFileName",
                        lambda *args: (target, ""))
    kept = []

    def run(ask):
        choose(ask.picture_combo, "3d view")
        choose(ask.look_combo, "name:On white paper")
        ready(ask)
        kept.append(ask._views.folder.name)
        ask._save()
        return ask.result()
    monkeypatch.setattr(SheetDialog, "exec", run)
    said = []
    monkeypatch.setattr(window, "_report_export_done", said.append)
    window.compare_results()
    finish_exports(window)
    assert said == [target] and not os.path.exists(kept[0])
    with Image.open(target) as image:
        assert np.array(image).std() > 20


# --- one part of all pictures --------------------------------------------------------------

def test_all_pictures_are_cut_alike():
    views = [View("a", (0.3, 0.2, 0.6, 0.9), None), None, View("b", (0.1, 0.4, 0.5, 0.99), None),
             View("c", None, None)]
    assert common_box(views) == pytest.approx((0.08, 0.18, 0.62, 1.0))
    assert common_box([None]) == common_box([]) == WHOLE


def test_a_part_of_a_picture_on_its_paper(tmp_path):
    picture = np.zeros((100, 200, 4), np.uint8)
    picture[40:60, 50:150] = 200, 100, 0, 128
    Image.fromarray(picture).save(tmp_path / "a.png")
    entry = Entry("", path=str(tmp_path / "a.png"), box=(0.2, 0.3, 0.8, 0.7), paper="#0000ff")
    assert sheets.shapes_of(Sheet((entry,))) == [(120, 40)]
    read = entry.read()
    assert read.shape == (40, 120, 3) and read[0, 0].tolist() == [0, 0, 255]
    assert np.abs(read[20, 60].astype(int) - (100, 50, 127)).max() <= 1
    assert sheets.cut((0.5, 0.5, 0.5, 0.5), 10, 10) == (5, 5, 6, 6)
    assert sheets.cut((1.0, 1.0, 1.0, 1.0), 10, 10) == (9, 9, 10, 10)
