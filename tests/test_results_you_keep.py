"""Results wait for a decision, and what nobody wants doesn't pile up."""

import json
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent

from models.result_shelf import ResultShelf, moved
from models.video_source import VideoSource
from tests.conftest import finish_exports, run_interface, wait
from ui.results_list import KeepDialog
from utils import unsaved
from utils.captures import capture_path, captures_dir


@pytest.fixture
def window(fake_interactor, monkeypatch, numbered_video, tmp_path):
    from ui.main_window import MainWindow
    window = MainWindow()
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.critical", lambda *args: None)
    window._on_video_loaded(VideoSource(str(numbered_video)))
    window.frame_scrubber.last_spin.setValue(9)
    window.frame_scrubber.commit_pending_edits()
    window.state.output_dir = str(tmp_path / "out")
    window.mode_selector.combo.setCurrentText("Slice")
    names = iter(f"numbers_{number}" for number in range(1, 99))
    monkeypatch.setattr(window.export_controls, "_build_subfolder_name", lambda: next(names))
    yield window
    window.close()


def _generate(window, stop=False):
    before = window.generate_panel._processor
    window._on_generate()
    if window.generate_panel._processor is before:
        return None
    if stop:
        window.generate_panel._processor.cancel()
    wait(lambda: window.generate_panel._processor is None, 20)
    finish_exports(window)
    return window.shelf.current


def _folder(tmp_path, name, marked=True):
    folder = tmp_path / name
    folder.mkdir(parents=True)
    (folder / "picture.png").write_bytes(b"x" * 100)
    if marked:
        unsaved.mark(str(folder))
    return str(folder)


# --- folders -----------------------------------------------------------------------------

def test_only_a_marked_folder_can_be_thrown_away(tmp_path):
    kept, tried = _folder(tmp_path, "kept", marked=False), _folder(tmp_path, "tried")
    assert not unsaved.throw_away(kept) and os.path.exists(kept)
    assert unsaved.throw_away(tried) and not os.path.exists(tried)
    assert unsaved.throw_away(tried)  # gone is gone


def test_a_saved_folder_cannot_be_thrown_away(tmp_path):
    folder = _folder(tmp_path, "one")
    unsaved.keep(folder)
    unsaved.keep(folder)  # twice is fine
    assert not unsaved.throw_away(folder) and os.listdir(folder) == ["picture.png"]


def test_folders_of_a_running_app_are_left_alone(tmp_path):
    mine, other, gone = (_folder(tmp_path, name) for name in ("mine", "other", "gone"))
    _folder(tmp_path, "saved", marked=False)
    for folder, process in ((other, os.getppid()), (gone, 2 ** 22 + 7)):
        with open(os.path.join(folder, unsaved.MARK), "w") as file:
            json.dump({"process": process}, file)
    assert set(unsaved.left_behind(str(tmp_path))) == {mine, gone}
    assert not unsaved.throw_away(other) and os.path.exists(other)
    assert unsaved.left_behind(str(tmp_path / "nowhere")) == []


def test_the_size_of_a_folder(tmp_path):
    folder = _folder(tmp_path, "one", marked=False)
    os.mkdir(os.path.join(folder, "frames"))
    with open(os.path.join(folder, "frames", "a.png"), "wb") as file:
        file.write(b"y" * 50)
    assert unsaved.size_of(folder) == 150


# --- the shelf ---------------------------------------------------------------------------

def test_a_folder_is_on_the_shelf_once(qapp, tmp_path):
    shelf, folder = ResultShelf(), _folder(tmp_path, "one")
    first = shelf.add({"image_path": "a"}, folder, saved=False)
    assert shelf.add({"image_path": "b"}, folder + "/", saved=True) is first
    assert shelf.items == [first] and first.saved and first.result == {"image_path": "b"}


def test_renaming_keeps_every_path_right(qapp, tmp_path):
    shelf, folder = ResultShelf(), _folder(tmp_path, "one")
    result = {"output_dir": folder, "image_path": f"{folder}/picture.png",
              "display_frames": {3: f"{folder}/display_frames/3.png"},
              "elsewhere": f"{folder}_2/picture.png", "count": 3}
    item = shelf.add(result, folder, saved=False)
    shelf.rename(item, " my / cut: ")
    target = str(tmp_path / "my cut")
    assert item.folder == target and item.result is result
    assert os.path.exists(result["image_path"])
    assert result["display_frames"] == {3: f"{target}/display_frames/3.png"}
    assert result["elsewhere"] == f"{folder}_2/picture.png"  # another folder


def test_a_name_that_is_taken_is_refused(qapp, tmp_path):
    shelf, folder = ResultShelf(), _folder(tmp_path, "one")
    _folder(tmp_path, "two")
    item = shelf.add({}, folder, saved=False)
    for name in ("two", "///", " . "):
        with pytest.raises(ValueError):
            shelf.rename(item, name)
    assert item.folder == folder
    shelf.rename(item, "One")  # another case only


def test_moved_leaves_other_values_alone():
    assert moved({"a": ["/x/y", "/x", "/xy", 3, None]}, "/x", "/z") == {
        "a": ["/z/y", "/z", "/xy", 3, None]}


# --- captures ----------------------------------------------------------------------------

def test_captures_never_replace_each_other(tmp_path):
    folder = captures_dir(str(tmp_path))
    paths = []
    for _ in range(3):
        paths.append(capture_path(folder, "a/b: film_cuboid", "3d", "png"))
        open(paths[-1], "w").close()
    assert len(set(paths)) == 3
    assert all(os.path.basename(path).startswith("a b film_cuboid_3d_") for path in paths)


def test_every_view_saves_beside_the_results(window, tmp_path):
    item = _generate(window)
    window._on_preview_toggle(1)
    window._slice_preview._save_preview()
    captures = tmp_path / "out" / "Captures"
    (name,) = os.listdir(captures)
    assert name.startswith("numbered_slice_2d_") and "Captures" not in os.listdir(item.folder)
    assert name in window.statusBar().currentMessage()

    window.mode_selector.combo.setCurrentText("Cylinder")
    _generate(window)
    assert window._preview_3d.captures_dir() == str(captures)
    assert window._preview_3d._capture_name == "numbered_cylinder"


# --- in the window -----------------------------------------------------------------------

def test_a_new_result_waits_for_a_decision(window):
    item = _generate(window)
    assert not item.saved and unsaved.is_marked(item.folder)
    assert not window._btn_save.isHidden() and window._btn_results.text() == "Results: 1 ▾"
    assert item.thumbnail is not None and item.size > 1000
    window._btn_save.click()
    assert item.saved and not unsaved.is_marked(item.folder)
    assert window._btn_save.isHidden() and window._btn_results.list.count() == 1


@pytest.mark.parametrize("change", ["policy", "folder"])
def test_saved_at_once_if_the_user_wants_that(window, change):
    controls = window.export_controls
    if change == "policy":
        controls.keep_combo.setCurrentIndex(controls.keep_combo.findData("keep"))
    else:
        controls.auto_subfolder_check.setChecked(False)
        assert not controls.keep_combo.isEnabled()
    item = _generate(window)
    assert item.saved and unsaved.MARK not in os.listdir(item.folder)


def test_a_cancelled_run_leaves_no_folder(window):
    window.mode_selector.combo.setCurrentText("Cuboid")
    window.state.cuboid_fill_mode = "Fill"
    _generate(window, stop=True)
    assert os.listdir(window.state.output_dir) == [] and window.shelf.items == []


def test_going_back_to_an_earlier_result(window):
    first = _generate(window)
    window.mode_selector.combo.setCurrentText("Cylinder")
    second = _generate(window)
    assert window._btn_3d.isChecked() and window.shelf.current is second

    results = window._btn_results
    results._refresh()
    assert [results.list.item(row).data(Qt.UserRole) for row in range(2)] == [second, first]
    results._on_clicked(results.list.item(1))
    assert window._last_result is first.result and window.shelf.current is first
    assert window._btn_2d.isChecked()  # a slice has no volume
    results._on_clicked(results.list.item(0))
    assert window._last_result is second.result and window._btn_2d.isChecked()


def test_deleting_the_open_result_shows_the_one_before(window):
    first, second = _generate(window), _generate(window)
    window._btn_results.discard_wanted.emit([second])
    assert not os.path.exists(second.folder) and os.path.exists(first.folder)
    assert window._last_result is first.result
    window._btn_results.discard_wanted.emit([first])
    assert window._last_result is None and window._btn_mask.isChecked()
    assert window._btn_results.isHidden() and window._btn_save.isHidden()
    assert not window._btn_2d.isEnabled()


@pytest.mark.parametrize("mode", ["Cylinder", "Cuboid", "Slice"])
def test_deleting_a_volume_empties_the_view(window, mode):
    window.mode_selector.combo.setCurrentText(mode)
    window.state.cuboid_fill_mode = "Fill"
    window.slice_controls.orthogonal_check.setChecked(True)
    item = _generate(window)
    assert window._btn_3d.isChecked()
    window._discard_results([item])
    run_interface(0.05)
    assert window._preview_3d._mesh_actors == [] and not window._preview_3d._fill.active
    assert not os.path.exists(item.folder)
    assert _generate(window) is not None  # and it still works
    assert window._preview_3d._mesh_actors or window._preview_3d._fill.active


def test_renaming_the_open_result(window, monkeypatch):
    window.slice_controls.orthogonal_check.setChecked(True)
    item = _generate(window)
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText",
                        lambda *args, **options: ("The good one", True))
    window._rename_result(item)
    assert os.path.basename(item.folder) == "The good one"
    assert window._last_result is item.result
    window._on_preview_toggle(1)
    window._on_preview_toggle(2)
    assert "The good one" in window._last_result["vertical_path"]


def test_the_lab_follows_a_renamed_result(window):
    item = _generate(window)
    window._btn_lab.click()
    (volume,) = window._lab.session.project.volumes.values()
    assert volume.result_folder == item.folder
    old = item.folder
    window.shelf.rename(item, "better name")
    window._lab.result_moved(old, item.folder)
    (volume,) = window._lab.session.project.volumes.values()
    assert volume.result_folder == item.folder
    window._btn_mask.click()
    window._btn_lab.click()
    assert len(window._lab.session.project.volumes) == 1
    window._lab.ask_about_changes = lambda: "discard"


def test_exporting_into_the_folder_saves_the_result(window, monkeypatch, tmp_path):
    monkeypatch.setattr(window, "_report_export_done", lambda path: None)
    window.mode_selector.combo.setCurrentText("Cylinder")
    item = _generate(window)
    window._run_view_export(str(tmp_path / "else.glb"), lambda progress: None)
    assert not item.saved  # it went somewhere else
    window._run_view_export(item.folder + "_2/a.glb", lambda progress: None)
    assert not item.saved
    window._on_export_pdf()
    assert item.saved
    finish_exports(window)


def test_deleting_stops_the_export_of_that_result_only(window):
    item = _generate(window)
    done = []

    def slowly(progress):
        for step in range(2000):
            progress(step, 2000)
    window.exports.add("GLB", slowly, saved=done.append, folder=item.folder)
    window.exports.add("PDF", lambda progress: "other", saved=done.append, folder="/other")
    assert window.exports.is_busy_with(item.folder)
    window._discard_results([item])
    finish_exports(window)
    run_interface(0.02)
    assert done == ["other"] and not os.path.exists(item.folder)


# --- the question ------------------------------------------------------------------------

def _answer(monkeypatch, window, answer):
    asked = []

    def ask(items, question, go_on):
        asked.append(question)
        return answer(items)
    monkeypatch.setattr(window, "_ask_what_to_keep", ask)
    return asked


def test_closing_keeps_what_was_ticked(window, monkeypatch):
    first, second, third = (_generate(window) for _ in range(3))
    window._save_results([third])
    asked = _answer(monkeypatch, window, lambda items: [first])
    assert window.close()
    assert len(asked) == 1 and "2 results" in asked[0]
    assert os.path.exists(first.folder) and not unsaved.is_marked(first.folder)
    assert not os.path.exists(second.folder) and os.path.exists(third.folder)


def test_cancel_keeps_the_window_and_everything(window, monkeypatch):
    item = _generate(window)
    _answer(monkeypatch, window, lambda items: None)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    assert os.path.exists(item.folder) and not item.saved


def test_not_asked_twice_when_an_export_has_to_finish(window, monkeypatch):
    keep, drop = _generate(window), _generate(window)
    asked = _answer(monkeypatch, window, lambda items: [keep])
    monkeypatch.setattr(window, "_ask_about_exports", lambda: "finish")
    window.show()

    def work(progress):
        import time
        for step in range(30):
            progress(step, 30)
            time.sleep(0.005)
    window.exports.add("GLB", work, folder=keep.folder)
    assert not window.close()
    assert os.path.exists(drop.folder)
    finish_exports(window)
    run_interface(0.05)
    assert window.isHidden() and len(asked) == 1
    assert not os.path.exists(drop.folder) and os.path.exists(keep.folder)


def test_asking_before_each_new_one(window, monkeypatch):
    combo = window.export_controls.keep_combo
    combo.setCurrentIndex(combo.findData("next"))
    first = _generate(window)
    asked = _answer(monkeypatch, window, lambda items: None)
    assert _generate(window) is None and len(asked) == 1  # changed their mind
    _answer(monkeypatch, window, lambda items: [])
    second = _generate(window)
    assert not os.path.exists(first.folder) and window.shelf.items == [second]


def test_asking_when_the_disk_fills(window, monkeypatch):
    asked = _answer(monkeypatch, window, lambda items: items)
    first = _generate(window)
    _generate(window)
    assert asked == []
    monkeypatch.setattr(unsaved, "size_of", lambda folder: 3_000_000_000)
    _generate(window)
    assert len(asked) == 1 and "6.0 GB" in asked[0]
    assert first.saved


def test_results_of_a_crash_come_back(window, numbered_video, monkeypatch):
    base = window.state.output_dir
    item = _generate(window)
    half = os.path.join(base, "half")
    os.mkdir(half)
    for folder in (item.folder, half):
        with open(os.path.join(folder, unsaved.MARK), "w") as file:
            json.dump({"process": 2 ** 22 + 7}, file)

    from ui.main_window import MainWindow
    after = MainWindow()
    after.state.output_dir = base
    after._look_for_unsaved()
    assert "2 results" in after.statusBar().currentMessage()
    found = {each.folder: each for each in after.shelf.items}
    assert found[half].title == "half (unfinished)"
    again = found[item.folder]
    assert "numbered" in again.title and not again.saved
    after._open_shelved(found[half])  # nothing to see, and no crash
    after._open_shelved(again)
    assert after.shelf.current is again and after._last_result["output_dir"] == item.folder
    after.close()


def test_the_dialog_says_what_will_happen(qapp, tmp_path):
    shelf = ResultShelf()
    items = [shelf.add({}, _folder(tmp_path, name), saved=False) for name in ("a", "b", "c")]
    dialog = KeepDialog(items, "Keep these?")
    assert dialog.accept_btn.text() == "Save 3 and Close" and len(dialog.kept()) == 3
    dialog._toggle(dialog.list.item(0))
    assert dialog.kept() == items[:2]  # the newest is at the top
    assert dialog.accept_btn.text() == "Save 2, Trash 1 and Close"
    row = dialog.list.item(1)  # a click on the box itself has changed it already
    row.setCheckState(Qt.Unchecked)
    dialog._toggle(row)
    assert dialog.kept() == items[:1]
    dialog.none_btn.click()
    assert dialog.accept_btn.text() == "Trash 3 and Close"
