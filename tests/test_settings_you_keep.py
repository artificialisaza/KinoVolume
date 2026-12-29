"""Settings that can be taken back, kept, put on another film and opened again."""

import json
import os
import shutil

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest

from models import presets, recipe, session_file
from models.project_state import ProjectState
from models.settings_history import SettingsHistory
from models.video_source import VideoSource
from tests.conftest import finish_exports, run_interface, wait
from ui.session_desk import SessionDesk
from utils import recent

# A value for every setting that isn't the one the app starts with
OTHER = {
    "cuboid_border_left": 21, "cuboid_border_right": 34, "cuboid_border_top": 12,
    "cuboid_border_bottom": 8, "cuboid_fill_mode": "Fill", "cuboid_preview_enabled": False,
    "fill_count": 7, "fill_spacing": 2.5, "fill_lock_length": False, "extraction_mode": "chroma",
    "chroma_color": (10, 200, 30), "chroma_tolerance": 0.3, "chroma_fade": 0.2,
    "edge_canny_low": 60, "edge_canny_high": 170, "edge_dilate": 3, "edge_min_area": 400,
    "ai_model": "u2net", "ai_confidence": 0.7, "extraction_prompt_point": (44, 55),
    "extraction_invert": True, "cylinder_center_x": 100, "cylinder_center_y": 90,
    "cylinder_radius": 40, "cylinder_preview_quality": "Medium", "rings_center_x": 70,
    "rings_center_y": 60, "rings_sampling_mode": "Equal-area", "rings_max_output": 1024,
    "rings_reverse_time": True, "slit_orientation": "Horizontal", "orthogonal_enabled": False,
    "slit_width": 3, "slit_position": 50, "slice_reverse_time": True, "ortho_width": 2,
    "ortho_position": 77, "slitscan_mask_type": "Horizontal",
    "slitscan_sampling_mode": "All frames", "slitscan_scan_direction": "B→T",
    "slitscan_slit_width": 4, "slitscan_border_left": 11, "slitscan_border_right": 13,
    "slitscan_border_top": 15, "slitscan_border_bottom": 17, "slitscan_reverse_time": True,
    "slitscan_plane_position": 66, "slittear_lines": [[(5, 6), (200, 150)]],
    "slittear_line_width": 3, "image_format": "tiff", "mesh_format": "OBJ (Wavefront)",
}


def _film(path, width, height, frames=20):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 25.0, (width, height))
    noise = np.random.default_rng(1)
    for _ in range(frames):
        writer.write(noise.integers(0, 255, (height, width, 3), dtype=np.uint8))
    writer.release()
    return str(path)


def _other(mode="Slice", size=(320, 180)):
    return {"version": 1, "mode": mode, "size": list(size),
            "range": {"start": 5, "end": 60, "skip": 2}, "settings": dict(OTHER)}


@pytest.fixture
def window(fake_interactor, monkeypatch, numbered_video, tmp_path):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.state.output_dir = str(tmp_path / "out")
    names = iter(f"numbers_{number}" for number in range(1, 99))
    monkeypatch.setattr(window.export_controls, "_build_subfolder_name", lambda: next(names))
    window.video_panel.open_path(str(numbered_video))
    yield window
    monkeypatch.setattr(SessionDesk, "ask_about_changes", lambda self: "discard")
    if window._lab is not None:
        window._lab.ask_about_changes = lambda: "discard"
    window.close()


def _generate(window):
    window._on_generate()
    wait(lambda: window.generate_panel._processor is None, 20)
    finish_exports(window)
    return window.shelf.current


def _settle(window):
    window.settings_desk.history.commit()


# --- recipes -----------------------------------------------------------------------------

def test_every_setting_has_a_value_in_this_test():
    assert set(OTHER) == set(recipe._FIELD)


def test_taking_and_putting_back_changes_nothing():
    state = ProjectState()
    recipe.put(recipe.clean(_other()), state)
    taken = recipe.take(state)
    assert taken["settings"] == recipe._plain(list(OTHER.items())) or all(
        taken["settings"][name] == recipe._plain(value) for name, value in OTHER.items())
    again = ProjectState()
    recipe.put(recipe.clean(json.loads(json.dumps(taken))), again)
    assert recipe.take(again)["settings"] == taken["settings"]
    assert again.chroma_enabled


def test_places_follow_the_size_of_the_frame_and_widths_stay():
    made = recipe.fit(_other(), 640, 540, 1000)["settings"]
    assert made["cuboid_border_left"] == 42 and made["cuboid_border_top"] == 36
    assert made["cylinder_center_x"] == 200 and made["cylinder_radius"] == 120
    assert made["slit_position"] == 153  # a lying slit: its middle, 51.5, from the height
    assert made["ortho_position"] == 233 and made["slitscan_plane_position"] == 198
    assert made["slit_width"] == 3 and made["slitscan_slit_width"] == 4
    assert made["slittear_lines"] == [[(10, 18), (400, 450)]]
    assert made["extraction_prompt_point"] == (88, 165)
    assert made["edge_min_area"] == 2400


def test_a_stretch_stays_inside_a_shorter_film():
    marks = recipe.fit(_other(), 320, 180, 30)["range"]
    assert marks == {"start": 5, "end": 29, "skip": 2}
    late = {**_other(), "range": {"start": 500, "end": 900, "skip": 1}}
    marks = recipe.fit(late, 320, 180, 30)["range"]
    assert 0 <= marks["start"] < marks["end"] == 29


def test_borders_always_leave_something():
    settings = {f"{mode}_border_{side}": 5000 for mode in ("cuboid", "slitscan")
                for side in ("left", "right", "top", "bottom")}
    made = recipe.fit({"version": 1, "size": None, "settings": settings}, 320, 180)["settings"]
    for mode in ("cuboid", "slitscan"):
        assert made[f"{mode}_border_left"] + made[f"{mode}_border_right"] <= 310
        assert made[f"{mode}_border_top"] + made[f"{mode}_border_bottom"] <= 170


@pytest.mark.parametrize("name, value", [
    ("slit_width", "wide"), ("slit_width", None), ("slit_width", float("nan")),
    ("cuboid_fill_mode", "Solid"), ("slice_reverse_time", 1), ("chroma_color", [1, 2]),
    ("chroma_color", [1, 2, 900]), ("slittear_lines", "a line"), ("slit_position", []),
    ("rings_center_x", float("inf")), ("no_such_setting", 3), ("cylinder_radius", True),
])
def test_nonsense_is_left_out(name, value):
    made = recipe.clean({"version": 1, "settings": {name: value, "fill_count": 3}})
    assert made["settings"] == {"fill_count": 3}


@pytest.mark.parametrize("damaged", [None, [], {}, {"settings": 3, "version": 1},
                                     {"settings": {}, "version": 99}, {"settings": {}}])
def test_what_is_no_recipe_is_refused(damaged):
    with pytest.raises(ValueError):
        recipe.clean(damaged)


def test_strange_parts_around_the_settings_do_no_harm():
    made = recipe.fit({"version": 1, "mode": ["Slice"][0], "size": [0, "x"], "settings": {},
                       "range": {"start": "a", "end": None}}, 320, 180, 100)
    assert "range" not in made and made["size"] == [320, 180]


def test_changes_are_said_in_words():
    old = recipe.take(ProjectState())
    state = ProjectState()
    state.cuboid_border_left = state.cuboid_border_top = 4
    state.last_frame = 9
    assert recipe.changes(old, recipe.take(state)) == ["Mask borders", "Marks"]


# --- every panel shows what the state says --------------------------------------------------

@pytest.mark.parametrize("mode", list(recipe.FIELDS))
def test_the_panels_show_a_recipe_and_change_nothing_in_it(window, mode):
    window.settings_desk.show(_other(mode))
    shown = recipe.take(window.state)
    assert shown["mode"] == mode and shown["range"] == {"start": 5, "end": 60, "skip": 2}
    assert {name: shown["settings"][name] for name in OTHER} == {
        name: recipe._plain(value) for name, value in OTHER.items()}
    # Every panel writes all it shows when one number changes.
    panel = window.mode_controls_stack.currentWidget()
    getattr(panel, "_sync_to_state", lambda: None)()
    run_interface(0.05)
    assert recipe.take(window.state)["settings"] == shown["settings"]
    assert window.mode_selector.combo.currentText() == mode
    assert window.mode_selector.current_mode() == mode if hasattr(
        window.mode_selector, "current_mode") else True


def test_dragging_the_circle_reaches_the_numbers(window):
    window.mode_selector.combo.setCurrentText("Cylinder")
    window.frame_viewer.cylinder_center_dragged.emit(120, 80)
    window.cylinder_controls.radius_spin.setValue(33)
    assert (window.state.cylinder_center_x, window.state.cylinder_center_y) == (120, 80)
    window.frame_viewer.cylinder_radius_dragged.emit(50)
    window.cylinder_controls.cx_spin.setValue(121)
    assert window.state.cylinder_radius == 50


def test_dragging_the_centre_of_the_rings_reaches_the_numbers(window):
    window.mode_selector.combo.setCurrentText("Rings")
    window.frame_viewer.rings_center_dragged.emit(130, 70)
    window.rings_controls.reverse_check.click()
    assert (window.state.rings_center_x, window.state.rings_center_y) == (130, 70)


# --- undo --------------------------------------------------------------------------------

def test_undo_and_redo_go_through_the_steps(window):
    desk, controls = window.settings_desk, window.slice_controls
    window.mode_selector.combo.setCurrentText("Slice")
    _settle(window)
    controls.position_spin.setValue(40)
    _settle(window)
    controls.width_spin.setValue(5)
    _settle(window)
    assert desk.undo_action.text() == "Undo: Slit width"
    desk.undo()
    assert window.state.slit_width == 1 and controls.width_spin.value() == 1
    assert window.state.slit_position == 40
    desk.undo()
    assert controls.position_spin.value() == window.state.slit_position == 159
    desk.redo()
    desk.redo()
    assert (window.state.slit_position, window.state.slit_width) == (40, 5)
    assert not desk.redo_action.isEnabled()


def test_undo_across_a_change_of_mode_shows_that_mode(window):
    window.mode_selector.combo.setCurrentText("Rings")
    _settle(window)
    window.rings_controls.cx_spin.setValue(20)
    _settle(window)
    window.settings_desk.undo()
    window.settings_desk.undo()
    assert window.state.current_mode == window.mode_selector.combo.currentText() == "Cuboid"
    assert window.mode_controls_stack.currentWidget() is window.cuboid_controls


def test_marks_are_steps_too(window):
    _settle(window)
    window.frame_scrubber.last_spin.setValue(50)
    window.frame_scrubber.commit_pending_edits()
    _settle(window)
    assert window.settings_desk.undo_action.text() == "Undo: Marks"
    window.settings_desk.undo()
    assert window.state.last_frame == 119 and window.frame_scrubber.last_spin.value() == 119


def test_a_drag_is_one_step(qapp):
    state, held = ProjectState(), [True]
    history = SettingsHistory(state, lambda: held[0])
    history._timer.setInterval(5)
    for value in range(1, 40):
        state.slit_position = value
        history.note()
        run_interface(0.002)
    run_interface(0.03)
    assert not history.undo_text()  # the button is still down
    held[0] = False
    wait(history.undo_text)
    recipe.put(recipe.clean(history.undo()), state)
    assert state.slit_position == 0 and history.undo() is None


def test_a_new_change_forgets_what_was_taken_back(qapp):
    state = ProjectState()
    history = SettingsHistory(state)
    for value in (1, 2):
        state.slit_width = value + 1
        history.commit()
    recipe.put(recipe.clean(history.undo()), state)
    state.slit_position = 9
    history.commit()
    assert history.redo() is None
    assert history.undo()["settings"]["slit_width"] == 2


def test_another_film_starts_a_new_history(window, tmp_path):
    window.cuboid_controls.left_spin.setValue(30)
    _settle(window)
    assert window.settings_desk.undo_action.isEnabled()
    window.video_panel.open_path(_film(tmp_path / "other.mp4", 200, 160))
    assert not window.settings_desk.undo_action.isEnabled()


def test_drawn_lines_come_back(window):
    window.mode_selector.combo.setCurrentText("Slit-tear")
    _settle(window)
    window._drawing_canvas.set_lines([[(1, 2), (30, 40)]])
    _settle(window)
    window._drawing_canvas.clear()
    _settle(window)
    window.settings_desk.undo()
    assert window.state.slittear_lines == [[(1, 2), (30, 40)]] == window._drawing_canvas.lines


def test_the_keys_belong_to_the_lab_while_it_is_open(window):
    desk = window.settings_desk
    assert desk.undo_action.shortcut() == QKeySequence(QKeySequence.Undo)
    window.show_lab()
    keyed = [action for action, _ in window.session_desk._keyed]
    assert all(action.shortcut().isEmpty() for action in (desk.undo_action, *keyed))
    window._btn_mask.click()
    assert desk.undo_action.shortcut() == QKeySequence(QKeySequence.Undo)
    assert not any(action.shortcut().isEmpty() for action in keyed)


# --- presets -----------------------------------------------------------------------------

@pytest.mark.parametrize("size", [(320, 120), (120, 320)])
@pytest.mark.parametrize("mode, name", [
    (mode, name) for mode, entries in presets.BUILT_IN.items() for name in entries])
def test_built_in_presets_generate_on_any_shape(tmp_path, monkeypatch, mode, name, size):
    from processing import processor_for
    state = ProjectState()
    state.set_video_source(VideoSource(_film(tmp_path / "film.mp4", *size)))
    made = recipe.fit(presets.BUILT_IN[mode][name], *size, 20)
    assert len(made["settings"]) == len(presets.BUILT_IN[mode][name]["settings"])
    recipe.put(made, state)
    state.current_mode, state.initial_frame, state.last_frame = mode, 0, 19
    folder = tmp_path / "out"
    folder.mkdir()
    if name == presets.STANDARD and mode == "Slit-tear":
        return  # nothing drawn: that is the point of it
    problems, results = [], []
    processor = processor_for(state)(state, str(folder))
    processor.error.connect(problems.append)
    processor.finished.connect(results.append)
    processor.run()
    assert not problems and results and results[0]
    state.video_source.close()


def test_the_standard_preset_is_how_a_film_starts(window):
    started = recipe.take(window.state)["settings"]
    for mode, entries in presets.BUILT_IN.items():
        made = recipe.fit(entries[presets.STANDARD], 320, 180)["settings"]
        for name, value in made.items():
            if name == "edge_min_area":
                continue  # follows the size of the frame
            assert started[name] == recipe._plain(value), name


def test_own_presets_survive_and_leave_the_marks_alone(window, monkeypatch):
    window.settings_desk.show(_other("Slice"))
    monkeypatch.setattr(window.settings_desk, "_ask_name", lambda *args: "Lying")
    window.settings_desk.save_preset()
    window.settings_desk.show({**_other("Slice"), "range": {"start": 1, "end": 9, "skip": 1},
                               "settings": {"slit_width": 1, "slit_position": 3}})
    store = presets.PresetStore()
    assert store.names("Slice") == ["Lying"] and store.names("Rings") == []
    window.settings_desk.use_preset(store.get("Slice", "Lying"))
    assert (window.state.slit_width, window.state.slit_position) == (3, 50)
    assert (window.state.initial_frame, window.state.last_frame) == (1, 9)
    window.settings_desk.undo()
    assert window.state.slit_width == 1


def test_a_damaged_file_of_presets_is_set_aside(qapp, tmp_path):
    store = presets.PresetStore()
    with open(store._path, "w") as file:
        file.write("{ nonsense")
    assert store.names("Slice") == []
    store.save("Slice", "Mine", _other())
    assert store.names("Slice") == ["Mine"] and os.path.exists(store._path + ".damaged")
    store.rename("Slice", "Mine", "Ours")
    store.delete("Slice", "Nobody's")
    assert store.names("Slice") == ["Ours"]
    store.delete("Slice", "Ours")
    assert store.names("Slice") == []


def test_the_menu_offers_built_in_and_own_presets(window):
    window.mode_selector.combo.setCurrentText("Rings")
    window.settings_desk.presets.save("Rings", "My ripples", recipe.take(window.state))
    window.settings_desk._fill_menu()
    texts = [action.text() for action in window.settings_desk.menu.actions()]
    assert presets.STANDARD in texts and "My ripples" in texts and "Delete" in texts
    assert "Crossed slices" not in texts


# --- sessions ----------------------------------------------------------------------------

def _make_session(window, path):
    window.settings_desk.show(_other("Slice"))
    first = _generate(window)
    second = _generate(window)
    window.frame_scrubber.go_to(33)
    window._open_shelved(first, "2d")
    assert window.session_desk._save_to(str(path))
    return first, second


def test_a_session_brings_everything_back(window, tmp_path):
    path = tmp_path / "Mine.kinovolume"
    first, second = _make_session(window, path)
    assert first.saved and second.saved
    assert "Mine" in window.windowTitle() and not window.isWindowModified()
    settings = recipe.take(window.state)
    window.settings_desk.show({**_other("Rings"), "settings": {"slit_width": 9}})
    window.frame_scrubber.go_to(2)
    _settle(window)
    assert window.isWindowModified()
    window.session_desk.path = None  # don't ask
    assert window.session_desk.open(str(path))
    assert recipe.take(window.state) == settings
    assert window.frame_scrubber.playhead() == 33
    assert [item.name for item in window.shelf.items] == ["numbers_1", "numbers_2"]
    assert window.shelf.current.name == "numbers_1" and window.current_view() == "2d"
    assert not window.isWindowModified()
    assert not window.settings_desk.undo_action.isEnabled()
    window._btn_mask.click()
    wait(lambda: window.state.current_frame_index == 33)


def test_a_session_moves_with_its_folder(window, tmp_path, numbered_video):
    old, new = tmp_path / "work", tmp_path / "moved"
    old.mkdir()
    shutil.copy(numbered_video, old / "film.mp4")
    window.video_panel.open_path(str(old / "film.mp4"))
    window.state.output_dir = str(old / "results")
    _make_session(window, old / "s.kinovolume")
    window.session_desk.path = None
    os.rename(old, new)
    assert window.session_desk.open(str(new / "s.kinovolume"))
    assert window.state.video_source.file_path == str(new / "film.mp4")
    assert [item.folder for item in window.shelf.items] == [
        str(new / "results" / name) for name in ("numbers_1", "numbers_2")]
    assert window.shelf.current.name == "numbers_1"


def test_a_missing_film_can_be_skipped(window, tmp_path, numbered_video, monkeypatch):
    film = tmp_path / "elsewhere" / "film.mp4"
    film.parent.mkdir()
    shutil.copy(numbered_video, film)
    window.video_panel.open_path(str(film))
    _make_session(window, tmp_path / "s.kinovolume")
    film.unlink()
    window.session_desk.path = None
    asked = []
    monkeypatch.setattr(SessionDesk, "ask_to_locate",
                        lambda self, note: asked.append(note) or False)
    assert window.session_desk.open(str(tmp_path / "s.kinovolume"))
    assert asked and len(window.shelf.items) == 2 and window.current_view() == "2d"


def test_missing_results_are_counted(window, tmp_path):
    path = tmp_path / "s.kinovolume"
    first, _ = _make_session(window, path)
    window.session_desk.path = None
    shutil.rmtree(first.folder)
    assert window.session_desk.open(str(path))
    assert [item.name for item in window.shelf.items] == ["numbers_2"]
    assert "1 result isn't in its place" in window.statusBar().currentMessage()


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"kinovolume_session": 99}',
                                     '{"kinovolume_session": "1"}'])
def test_a_damaged_session_is_refused(window, tmp_path, monkeypatch, content):
    said = []
    monkeypatch.setattr("ui.session_desk.QMessageBox.warning", lambda *args: said.append(args[2]))
    path = tmp_path / "bad.kinovolume"
    path.write_text(content)
    before = recipe.take(window.state)
    assert not window.session_desk.open(str(path)) and said
    assert recipe.take(window.state) == before


def test_a_session_with_nonsense_inside_opens_what_it_can(window, tmp_path):
    path = tmp_path / "odd.kinovolume"
    path.write_text(json.dumps({
        "kinovolume_session": 1, "film": 7, "lab": [], "results": [3, {"path": 5}, {}],
        "recipe": "none", "frame": "x", "view": "moon", "open": 4}))
    assert window.session_desk.open(str(path))
    assert window.state.video_source is not None and not window.shelf.items


def test_changes_are_asked_about_only_with_a_file(window, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(SessionDesk, "ask_about_changes",
                        lambda self: asked.append(1) or "stay")
    window.cuboid_controls.left_spin.setValue(9)
    assert window.session_desk.may_leave() and not asked
    window.session_desk._save_to(str(tmp_path / "s.kinovolume"))
    window.frame_scrubber.go_to(7)
    assert window.session_desk.may_leave() and not asked  # another frame is no change
    window.cuboid_controls.left_spin.setValue(12)
    assert not window.session_desk.may_leave() and asked


def test_results_nobody_ticked_stay_out_of_the_session(window, tmp_path, monkeypatch):
    window.settings_desk.show(_other("Slice"))
    first, second = _generate(window), _generate(window)
    monkeypatch.setattr(SessionDesk, "ask_for_results", lambda self, items: [items[0]])
    window.session_desk._save_to(str(tmp_path / "s.kinovolume"))
    assert first.saved and not second.saved and os.path.isdir(second.folder)
    document = session_file.read(str(tmp_path / "s.kinovolume"))
    assert [entry["path"] for entry in document["results"]] == [first.folder]


def test_the_next_start_offers_to_go_on(window, tmp_path, fake_interactor):
    from ui.main_window import MainWindow
    window.settings_desk.show(_other("Slice"))
    _generate(window)
    settings = recipe.take(window.state)
    window.close()
    again = MainWindow()
    assert "numbered" in again.start_page.go_on_button.text()
    assert "1 result" in again.start_page.go_on_button.text()
    assert again.start_page.recent_list.count() == 1
    again.start_page.go_on_button.click()
    assert recipe.take(again.state) == settings and len(again.shelf.items) == 1
    again.close()


def test_the_window_closes_even_if_nothing_can_be_remembered(window, monkeypatch, caplog):
    def broken():
        raise RuntimeError("no")
    monkeypatch.setattr(window.session_desk, "capture", broken)
    assert window.close()
    assert "couldn't be kept" in caplog.text


def test_the_lab_project_comes_back_when_the_lab_is_opened(window, tmp_path):
    lab = window.show_lab()
    project = str(tmp_path / "notes.kvlab")
    lab.session.save(project)
    path = tmp_path / "s.kinovolume"
    window.session_desk._save_to(str(path))
    assert session_file.read(str(path))["lab"]["path"] == project
    assert session_file.read(str(path))["view"] == "lab"


# --- files -------------------------------------------------------------------------------

def test_recent_files_are_the_last_ones_first(qapp, tmp_path):
    paths = [_touch(tmp_path / f"{number}.mp4") for number in range(12)]
    for path in (*paths, paths[5]):
        recent.add(recent.FILM, path)
    found = [path for _, path in recent.entries()]
    assert found[0] == paths[5] and found[1] == paths[11] and len(found) == 10
    os.remove(paths[11])
    assert paths[11] not in [path for _, path in recent.entries()]
    recent.clear()
    assert recent.entries() == []


def _touch(path):
    path.write_bytes(b"")
    return str(path)


def test_dropping_opens_what_was_dropped(window, tmp_path, monkeypatch):
    window.settings_desk.show(_other("Slice"))
    item = _generate(window)
    window._save_results([item])
    window.shelf.forget(item)
    window.session_desk.drop([item.folder])
    assert window.shelf.current.folder == item.folder
    film = _film(tmp_path / "dropped.mp4", 200, 160)
    window.session_desk.drop([film])
    assert window.state.video_source.file_path == film


def test_settings_of_a_result_come_back(window):
    window.settings_desk.show(_other("Slice"))
    item = _generate(window)
    window.settings_desk.show({**_other("Cylinder"), "settings": {"slit_width": 1}})
    window._use_settings_of(item)
    assert window.state.current_mode == "Slice" and window.state.slit_width == 3
    assert window.current_view() == "frame"
    window.settings_desk.undo()
    assert window.state.current_mode == "Cylinder"


@pytest.mark.parametrize("mode", list(recipe.FIELDS))
def test_settings_of_results_from_before_recipes(window, mode):
    from utils.export_metadata import _build_state_snapshot
    window.settings_desk.show(_other(mode))
    meta = {"mode": mode, "state_snapshot": _build_state_snapshot(window.state),
            "source_video": {"width": 320, "height": 180},
            "sampling": {"start": 5, "end": 60, "skip": 2}}
    before = recipe.take(window.state)
    window.settings_desk.show({**_other("Cuboid"), "settings": {
        name: made for entries in presets.BUILT_IN.values()
        for name, made in entries[presets.STANDARD]["settings"].items()}})
    window.settings_desk.show(recipe.from_metadata(json.loads(json.dumps(meta))))
    after = recipe.take(window.state)
    assert after["mode"] == mode and after["range"] == before["range"]
    for old, name in recipe._OLD_NAMES[mode].items():
        assert after["settings"][name] == before["settings"][name], old
