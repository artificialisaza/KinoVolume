"""One setting for many films: jobs, the queue, the dialog and comparison sheets."""

import json
import os
import shutil

import cv2
import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from export import comparison_sheet as sheets
from export.comparison_sheet import Entry, Sheet
from export.export_result import Cancelled
from export.small_pictures import small_picture
from models import job as jobs_of
from models import presets, recipe
from models.job import (
    CANCELLED, DONE, FAILED, RUNNING, SAME_PART, SAME_TIME, WAITING, WHOLE, Film, Stretch, notes,
    plan, skip_for, stretch_of,
)
from models.project_state import ProjectState
from models.sheet_pictures import (
    ACROSS, DOWN, details_of, lasting_of, ordinal, pictures_of, recipe_of,
)
from processing import estimates
from processing.generation import complete, prepare, reason_against, state_for
from processing.generation_queue import GenerationQueue, folder_for
from tests.conftest import finish_exports, run_interface, wait
from ui.batch_dialog import BatchDialog, films_in
from ui.queue_list import describe, rough_time
from ui.sheet_dialog import SheetDialog
from ui.small_reader import SmallReader
from utils import unsaved


def film(path, width=96, height=64, frames=30, fps=25.0):
    """Red says when, green where from left to right, blue where from top to bottom."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    picture = np.zeros((height, width, 3), np.uint8)
    picture[:, :, 1] = np.linspace(20, 230, width)
    picture[:, :, 0] = np.linspace(20, 230, height)[:, None]
    for number in range(frames):
        picture[:, :, 2] = round(20 + 210 * number / max(1, frames - 1))
        writer.write(picture)
    writer.release()
    return str(path)


def a_film(width=320, height=180, fps=25.0, count=1000, name="film"):
    return Film(f"/nowhere/{name}.mp4", width, height, fps, count)


def a_recipe(mode="Slice", size=(320, 180), **settings):
    return {"version": 1, "mode": mode, "size": list(size), "settings": settings}


# --- planning ----------------------------------------------------------------------------

def test_the_same_time_and_the_same_part_of_another_film():
    marked = Stretch(a_film(count=1000), 250, 499)          # second 10 to 20, the second quarter
    faster = a_film(fps=50.0, count=4000, name="faster")
    assert stretch_of(faster, WHOLE, marked) == Stretch(faster, 0, 3999)
    assert stretch_of(faster, SAME_TIME, marked) == Stretch(faster, 500, 999)
    assert stretch_of(faster, SAME_PART, marked) == Stretch(faster, 1000, 1999)
    assert stretch_of(marked.film, SAME_TIME, marked) == marked
    with pytest.raises(ValueError, match="over before"):
        stretch_of(a_film(count=200, name="short"), SAME_TIME, marked)
    with pytest.raises(ValueError, match="how fast"):
        stretch_of(a_film(fps=0.0, name="unknown"), SAME_TIME, marked)
    # What goes on after the end of a film stops there
    assert stretch_of(a_film(count=300, name="shorter"), SAME_TIME, marked).end == 299


@pytest.mark.parametrize("length, most, skip", [
    (1000, 1000, 1), (1001, 1000, 2), (172_800, 1000, 173), (5, 1000, 1), (10, 1, 5)])
def test_at_most_so_many_frames(length, most, skip):
    assert skip_for(length, most) == skip
    assert (length - 1) // skip + 1 <= max(2, most)


def test_a_job_has_the_settings_for_its_own_film():
    made = {**a_recipe(slit_position=160, slit_width=2), "range": {"start": 5, "end": 9, "skip": 3}}
    small = a_film(160, 90, name="small")
    job = plan(made, Stretch(small, 100, 199, "Door"))
    assert job.recipe["settings"]["slit_position"] == pytest.approx(80, abs=1)
    assert job.recipe["settings"]["slit_width"] == 2
    assert job.recipe["range"] == {"start": 100, "end": 199, "skip": 3}
    assert job.title == "small · Door · Slice" and job.frames() == 34
    assert plan(made, Stretch(small, 0, 999), most=100).recipe["range"]["skip"] == 10
    assert made["range"] == {"start": 5, "end": 9, "skip": 3}  # nothing changed in the original


def test_what_the_user_should_know_before():
    whole = Stretch(a_film(), 0, 999)
    assert notes(plan(a_recipe(), whole)) == []
    assert notes(plan(a_recipe(), whole, 100)) == ["only 10 frames"]
    assert "one frame" in reason_against(plan(a_recipe(), whole, 5000))
    assert "lines" in reason_against(plan(a_recipe("Slit-tear"), whole))
    with pytest.raises(ValueError):
        plan({**a_recipe(), "mode": None}, whole)


def test_ai_without_its_model_is_said_before(monkeypatch):
    monkeypatch.setattr("processing.object_detector.is_onnxruntime_available", lambda: True)
    monkeypatch.setattr("processing.object_detector.is_model_available", lambda name: False)
    made = a_recipe("Cuboid", cuboid_fill_mode="Fill", extraction_mode="ai_segment")
    assert "downloaded" in reason_against(plan(made, Stretch(a_film(), 0, 99)))
    made["settings"]["extraction_mode"] = "none"
    assert reason_against(plan(made, Stretch(a_film(), 0, 99))) == ""


def test_what_is_no_film_is_said(tmp_path):
    text = tmp_path / "notes.mp4"
    text.write_text("no film")
    with pytest.raises(ValueError, match="notes.mp4"):
        Film.read(str(text))


def test_folders_have_names_that_say_what_is_inside(tmp_path):
    job = plan(a_recipe(), Stretch(a_film(name="A: film/1"), 0, 99, "Door / night"),
               base=str(tmp_path))
    first = folder_for(job)
    assert os.path.dirname(first) == str(tmp_path) and "Door night_slice_" in first
    os.makedirs(first)
    second = folder_for(job)
    assert second != first and not os.path.exists(second)


# --- the queue ---------------------------------------------------------------------------

def a_job(path, base, mode="Slice", start=0, end=None, skip=1, **values):
    source = Film.read(path)
    made = {**presets.BUILT_IN[mode][presets.STANDARD]}
    if mode == "Slit-tear":
        made = {**made, "settings": {**made["settings"], "slittear_lines": [[(100, 100),
                                                                            (900, 900)]]}}
    end = source.frame_count - 1 if end is None else end
    return plan(made, Stretch(source, start, end), skip, base=str(base), **values)


@pytest.fixture
def queue(qapp):
    queue = GenerationQueue()
    yield queue
    queue.stop_and_wait()


def _pixels(folder):
    found = {}
    for place, _, names in os.walk(folder):
        for name in names:
            if name.endswith((".png", ".tiff")):
                path = os.path.join(place, name)
                found[os.path.relpath(path, folder)] = np.array(Image.open(path))
    return found


@pytest.mark.parametrize("mode", list(presets.BUILT_IN))
def test_a_job_makes_the_same_pictures_as_generate(queue, tmp_path, mode):
    path = film(tmp_path / "film.mp4")
    job = a_job(path, tmp_path / "queue", mode, start=3, end=26, skip=2)
    queue.add([job])
    wait(queue.is_empty, 20)
    assert job.state == DONE, job.message

    state = state_for(job)
    direct = str(tmp_path / "direct")
    processor = prepare(state, direct, wait_to_be_saved=False)
    results = []
    processor.finished.connect(results.append)
    processor.start()
    wait(lambda: results, 20)
    processor.wait()
    complete(results[0], state)
    state.video_source.close()
    one, other = _pixels(job.folder), _pixels(direct)
    assert one.keys() == other.keys() and one
    assert all(np.array_equal(one[name], other[name]) for name in one)
    assert unsaved.is_marked(job.folder) and not unsaved.is_marked(direct)
    said = json.load(open(os.path.join(job.folder, "metadata.json")))
    assert said["sampling"]["start"] == 3 and said["sampling"]["skip"] == 2
    assert recipe.from_metadata(said)["settings"] == recipe.from_metadata(
        json.load(open(os.path.join(direct, "metadata.json"))))["settings"]


def test_one_after_the_other_and_a_failed_one_stops_nothing(queue, tmp_path):
    good = film(tmp_path / "good.mp4")
    gone = film(tmp_path / "gone.mp4")
    jobs = [a_job(good, tmp_path / "out"), a_job(gone, tmp_path / "out"),
            a_job(good, tmp_path / "out", "Rings")]
    os.remove(gone)
    order, emptied = [], []
    queue.made.connect(order.append)
    queue.emptied.connect(lambda: emptied.append(True))
    queue.add(jobs)
    wait(queue.is_empty, 20)
    assert [job.state for job in jobs] == [DONE, FAILED, DONE]
    assert order == [jobs[0], jobs[2]] and emptied == [True]
    assert "place" in jobs[1].message and "place" in describe(jobs[1])
    assert len(os.listdir(tmp_path / "out")) == 2  # nothing of the failed one


def test_a_film_that_was_replaced_isnt_used(queue, tmp_path):
    path = film(tmp_path / "film.mp4")
    job = a_job(path, tmp_path / "out")
    film(path, 64, 48)
    queue.add([job])
    assert job.state == FAILED and "changed" in job.message


def test_a_full_disk_is_said_and_nothing_is_started(queue, tmp_path, monkeypatch):
    path = film(tmp_path / "film.mp4")
    monkeypatch.setattr("shutil.disk_usage", lambda folder: type("Usage", (), {"free": 1000}))
    job = a_job(path, tmp_path / "out")
    queue.add([job])
    assert job.state == FAILED and "full" in job.message
    monkeypatch.undo()
    queue.again(job)
    wait(queue.is_empty, 20)
    assert job.state == DONE and job.message == ""


def test_the_order_can_be_changed_while_nothing_starts(queue, tmp_path):
    path = film(tmp_path / "film.mp4")
    a, b, c = (a_job(path, tmp_path / "out") for _ in range(3))
    queue.pause(True)
    queue.add([a, b])
    queue.add([c], first=True)
    assert queue.jobs == [c, a, b] and not queue.is_busy()
    queue.move(a, 1)
    queue.move(c, -1)  # it is the first already
    assert queue.jobs == [c, b, a]
    queue.remove(b)
    queue.pause(False)
    assert c.state == RUNNING and a.state == WAITING
    wait(queue.is_empty, 20)
    assert (c.state, a.state) == (DONE, DONE)
    queue.clear_ended()
    assert queue.jobs == []


def test_a_stopped_job_leaves_nothing_and_the_next_one_starts(queue, tmp_path):
    long = film(tmp_path / "long.mp4", 320, 240, 400)
    a, b = a_job(long, tmp_path / "out"), a_job(long, tmp_path / "out", end=20)
    queue.add([a, b])
    assert os.path.isdir(a.folder)
    queue.stop(b)  # it isn't the one that runs
    assert a.state == RUNNING
    queue.stop(a)
    wait(queue.is_empty, 20)
    assert (a.state, b.state) == (CANCELLED, DONE)
    assert a.folder == "" and os.listdir(tmp_path / "out") == [os.path.basename(b.folder)]


def test_stopping_all_keeps_what_is_made(queue, tmp_path):
    path = film(tmp_path / "film.mp4")
    long = film(tmp_path / "long.mp4", 320, 240, 400)
    first = a_job(path, tmp_path / "out")
    queue.add([first] + [a_job(long, tmp_path / "out") for _ in range(3)])
    wait(lambda: first.state == DONE, 20)
    queue.stop_all()
    wait(queue.is_empty, 20)
    assert not queue.waiting() and os.listdir(tmp_path / "out") == [os.path.basename(first.folder)]


def test_the_time_that_is_left_is_only_rough():
    assert rough_time(10) == "less than a minute left"
    assert rough_time(61 * 7) == "about 7 min left"
    assert rough_time(3600 * 2 + 660) == "about 2 h 10 min left"


def test_a_guess_of_the_size_is_near_enough(queue, tmp_path):
    path = film(tmp_path / "film.mp4", 160, 120, 40)
    fill = a_job(path, tmp_path, "Cuboid")
    fill.recipe["settings"]["cuboid_fill_mode"] = "Fill"
    void = a_job(path, tmp_path, "Cuboid")
    assert estimates.rough_bytes(fill) == pytest.approx(160 * 120 * 40 * 1.8)
    assert estimates.rough_bytes(void) == pytest.approx(2 * 280 * 40 * 1.8)
    assert all(estimates.rough_bytes(a_job(path, tmp_path, mode)) > 0 for mode in presets.BUILT_IN)


# --- the window --------------------------------------------------------------------------

@pytest.fixture
def window(fake_interactor, monkeypatch, tmp_path):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.state.output_dir = str(tmp_path / "out")
    window.video_panel.open_path(film(tmp_path / "open.mp4", frames=60))
    yield window
    monkeypatch.setattr(type(window.queue_desk), "ask_about_jobs", lambda self: "stop")
    if window._lab is not None:
        window._lab.ask_about_changes = lambda: "discard"
    window.close()


def _done(window):
    wait(window.queue_desk.queue.is_empty, 20)
    finish_exports(window)
    run_interface(0.05)


def test_changing_everything_while_a_job_runs_changes_nothing_in_it(window, tmp_path):
    window.mode_selector.combo.setCurrentText("Slice")
    window.slice_controls.position_spin.setValue(20)
    window.state.initial_frame, window.state.last_frame = 4, 50
    job = window.queue_desk.add_current()
    window.slice_controls.position_spin.setValue(70)
    window.mode_selector.combo.setCurrentText("Rings")
    window.video_panel.open_path(film(tmp_path / "another.mp4", 64, 48))
    _done(window)
    assert job.state == DONE
    said = json.load(open(os.path.join(job.folder, "metadata.json")))
    assert said["mode"] == "Slice" and "open.mp4" in str(said["source_video"])
    assert said["recipe"]["settings"]["slit_position"] == 20
    assert (said["sampling"]["start"], said["sampling"]["end"]) == (4, 50)


def test_a_made_job_waits_under_results_and_leaves_the_view_alone(window):
    before = window.current_view()
    job = window.queue_desk.add_current()
    _done(window)
    item = window.shelf.find(job.folder)
    assert item is not None and not item.saved and window.shelf.current is None
    assert window.current_view() == before
    wait(lambda: item.thumbnail is not None, 5)
    assert os.path.exists(os.path.join(job.folder, "cuboid.glb"))
    window.queue_desk.button.chosen.emit(job)
    assert window.shelf.current is item and window.current_view() == "3d"


def test_the_3d_file_has_the_format_of_the_job(window):
    window.export_controls.mesh_combo.setCurrentText("OBJ (Wavefront)")
    job = window.queue_desk.add_current()
    window.export_controls.mesh_combo.setCurrentText("glTF/GLB")
    _done(window)
    assert any(name.endswith(".obj") for name in os.listdir(job.folder))
    assert not any(name.endswith(".glb") for name in os.listdir(job.folder))


def test_a_3d_file_that_fails_is_said_in_the_list(window, monkeypatch):
    monkeypatch.setattr("ui.main_window.export_result", lambda *a, **k: 1 / 0)
    job = window.queue_desk.add_current()
    _done(window)
    assert job.state == DONE and "3D file" in describe(job)


def test_generate_while_a_job_runs_comes_next_and_opens(window):
    desk = window.queue_desk
    desk.queue.add([a_job(window.state.video_source.file_path, window.state.output_dir)
                    for _ in range(3)])
    assert window.generate_panel.generate_btn.text() == "Generate Next"
    window._on_generate()
    assert not window.is_generating() and window.mode_controls_stack.isEnabled()
    mine = desk.queue.waiting()[0]
    assert mine.show and mine.mode == "Cuboid"
    _done(window)
    wait(lambda: window.shelf.current is not None, 10)       # it is opened after the last job
    assert window.shelf.current.folder == mine.folder and window.current_view() == "3d"
    assert window.generate_panel.generate_btn.text() == "Generate"


def test_the_queue_waits_while_the_window_makes_a_result(window):
    window.queue_desk.queue.pause(True)
    job = window.queue_desk.add_current()
    window._on_generate()
    window.queue_desk.queue.pause(False)
    assert window.is_generating() and job.state == WAITING
    wait(lambda: not window.is_generating(), 20)
    _done(window)
    assert job.state == DONE and len(window.shelf.items) == 2
    # Also when the direct one is stopped
    window.queue_desk.queue.pause(True)
    again = window.queue_desk.add_current()
    window._on_generate()
    window.queue_desk.queue.pause(False)
    window.generate_panel._on_cancel()
    _done(window)
    assert again.state == DONE


def test_nothing_is_added_without_lines(window, monkeypatch):
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: said.append(args[2]))
    window.mode_selector.combo.setCurrentText("Slit-tear")
    assert window.queue_desk.add_current() is None
    assert "lines" in said[0] and not window.queue_desk.queue.jobs


def test_closing_while_jobs_wait(window, monkeypatch, tmp_path):
    desk = window.queue_desk
    answers = iter(["stay", "finish"])
    asked = []
    monkeypatch.setattr(type(desk), "ask_about_jobs",
                        lambda self: (asked.append(True), next(answers))[1])
    long = film(tmp_path / "long.mp4", 320, 240, 300)
    window.show()
    desk.queue.add([a_job(long, window.state.output_dir) for _ in range(2)])
    desk.queue.pause(True)
    assert not window.close() and window.isVisible()
    assert not window.close() and not desk.queue.paused  # finish, then close
    wait(lambda: not window.isVisible(), 30)
    assert len(asked) == 2 and [job.state for job in desk.queue.jobs] == [DONE, DONE]
    # conftest keeps what waits to be saved
    assert all(os.path.isdir(job.folder) for job in desk.queue.jobs)


def test_stopping_and_closing_leaves_nothing_half_made(window, monkeypatch, tmp_path):
    monkeypatch.setattr(type(window.queue_desk), "ask_about_jobs", lambda self: "stop")
    long = film(tmp_path / "long.mp4", 320, 240, 400)
    window.queue_desk.queue.add([a_job(long, window.state.output_dir) for _ in range(2)])
    assert window.close()
    assert os.listdir(window.state.output_dir) == []


def test_the_list_of_the_queue(window):
    desk = window.queue_desk
    assert desk.button.isHidden()
    path = window.state.video_source.file_path
    desk.queue.pause(True)
    a, b = a_job(path, window.state.output_dir), a_job(path, window.state.output_dir, "Rings")
    desk.queue.add([a, b])
    button = desk.button
    assert not button.isHidden() and "2 waiting" in button.text()
    button.open()
    assert button.list.count() == 2 and "waits" in button.list.item(0).text()
    button.list.setCurrentRow(1)
    assert button.up_btn.isEnabled() and not button.down_btn.isEnabled()
    button.up_btn.click()
    assert desk.queue.jobs == [b, a] and button.selected() is b
    button.pause_btn.click()
    _done(window)
    assert "2 made" in button.text() and button.compare_btn.isEnabled()
    button.clear_btn.click()
    assert button.isHidden() and len(window.shelf.items) == 2


# --- the dialog --------------------------------------------------------------------------

@pytest.fixture
def dialog(window):
    made = []

    def make(lab=None, stretch=True):
        desk = window.queue_desk
        found = BatchDialog(desk.current_recipe(), desk.current_stretch() if stretch else None,
                            window.settings_desk.presets, desk.values(), lab, window)
        made.append(found)
        return found
    yield make
    for one in made:
        one.reject()


def _read(dialog):
    wait(lambda: not dialog._reader.isActive(), 20)


def test_films_of_a_folder(tmp_path):
    folder = tmp_path / "films"
    folder.mkdir()
    for name in ("b.mp4", "a.MOV", "notes.txt", ".hidden.mp4"):
        (folder / name).write_text("x")
    names = [os.path.basename(path) for path in films_in([str(folder), str(folder / "b.mp4")])]
    assert names == ["a.MOV", "b.mp4"]


def test_the_dialog_plans_a_volume_of_each_film(dialog, window, tmp_path):
    window.state.initial_frame, window.state.last_frame = 15, 29  # of 60, at 25 a second
    ask = dialog()
    small = film(tmp_path / "small.mp4", 64, 48, 120, 50.0)
    (tmp_path / "broken.mp4").write_text("no film")
    ask.add_films([small, str(tmp_path / "broken.mp4"), small,
                   window.state.video_source.file_path])
    assert not ask.accept_btn.isEnabled()  # they are being read
    _read(ask)
    assert ask.table.rowCount() == 3 and len(ask.jobs()) == 2
    assert "1 can't be made" in ask.summary.text()
    first, second = ask.jobs()
    assert first.film.name == "open" and second.recipe["range"]["end"] == 119
    ask.part_combo.setCurrentIndex(ask.part_combo.findData(SAME_TIME))
    assert ask.jobs()[1].recipe["range"] == {"start": 30, "end": 59, "skip": 1}
    ask.frames_combo.setCurrentIndex(1)
    ask.most_spin.setValue(10)
    assert [job.frames() for job in ask.jobs()] == [8, 10]
    ask.recipe_combo.setCurrentIndex(ask.recipe_combo.findText("Cylinder: Thin core"))
    assert {job.mode for job in ask.jobs()} == {"Cylinder"}
    ask.table.selectRow(0)
    ask.remove_btn.click()
    assert [job.film.name for job in ask.jobs()] == ["small"]


def test_presets_are_offered_without_an_open_film(window, tmp_path):
    ask = BatchDialog(recipe.take(ProjectState()), None, window.settings_desk.presets,
                      window.queue_desk.values(), None, window)
    ask.add_films([film(tmp_path / "one.mp4")])
    _read(ask)
    assert ask.recipe_combo.currentText().startswith("Cuboid: ")
    assert ask.part_combo.count() == 1 and len(ask.jobs()) == 1
    ask.reject()


def test_parts_from_the_lab(window, dialog, tmp_path):
    from lab.model import Group, Member

    paths = [film(tmp_path / f"{name}.mp4", frames=80 + 10 * number)
             for number, name in enumerate(("one", "two"))]
    lab = window.show_lab().session
    first, second = (lab.add_film(path) for path in paths)
    group = Group(name="Doors", members=(
        Member(type="span", source=first, start=10, end=30),
        Member(type="span", source=first, start=40, end=50),
        Member(type="span", source=second, start=5, end=45)))
    lab.history.add(group)
    ask = dialog(lab, stretch=False)
    ask.fill_lab_menu()
    names = [action.text() for action in ask.lab_menu.actions()]
    assert names[0] == "All films (3)" and any(name.startswith("Doors   (3 in 2") for name in names)
    next(action for action in ask.lab_menu.actions() if "Doors" in action.text()).trigger()
    _read(ask)
    planned = [(job.film.name, job.label, job.recipe["range"]["start"], job.recipe["range"]["end"])
               for job in ask.jobs()]
    assert planned == [("one", "Doors 1", 10, 29), ("one", "Doors 2", 40, 49),
                       ("two", "Doors", 5, 44)]
    next(action for action in ask.lab_menu.actions() if "Doors" in action.text()).trigger()
    assert ask.table.rowCount() == 3  # none twice
    ask.add_lab_films()  # the Lab had the open film already
    _read(ask)
    assert ask.table.rowCount() == 6


def test_every_shot_of_a_film(window, dialog, tmp_path):
    from lab.model import Shot

    lab = window.show_lab().session
    first = lab.add_film(film(tmp_path / "one.mp4", frames=80))
    second = lab.add_film(film(tmp_path / "two.mp4", frames=30))
    lab.history.add(*(Shot(source=first, start=start, end=end)
                      for start, end in ((0, 30), (30, 31), (31, 80))),
                    Shot(source=second, start=0, end=30))
    ask = dialog(lab, stretch=False)
    ask.fill_lab_menu()
    names = [action.text() for action in ask.lab_menu.actions()]
    assert "one.mp4   (3 shots)" in names and "two.mp4   (1 shot)" in names
    ask.lab_menu.actions()[names.index("one.mp4   (3 shots)")].trigger()
    _read(ask)
    planned = [(job.label, job.recipe["range"]["start"], job.recipe["range"]["end"])
               for job in ask.jobs()]
    assert planned == [("Shot 1", 0, 29), ("Shot 3", 31, 79)]
    assert "only one frame" in ask.table.item(1, 4).text()


def test_a_film_that_the_lab_lost_is_said_in_the_list(window, dialog, tmp_path):
    from lab.model import Shot

    lab = window.show_lab().session
    lost = lab.add_film(film(tmp_path / "gone.mp4", frames=40))
    lab.history.add(Shot(source=lost, start=0, end=40))
    lab._paths[lost] = None
    ask = dialog(lab, stretch=False)
    ask.add_shots(lost)
    assert "gone" in ask.table.item(0, 0).text()
    assert "doesn't know where" in ask.table.item(0, 4).text() and not ask.jobs()


# --- pictures for a sheet ----------------------------------------------------------------

def _made(queue, path, base, mode, **settings):
    job = a_job(path, base, mode)
    job.recipe["settings"].update(settings)
    queue.add([job])
    wait(queue.is_empty, 20)
    assert job.state == DONE, job.message
    return job


@pytest.mark.parametrize("mode, settings", [
    ("Cuboid", {}), ("Cylinder", {}), ("Slice", {}), ("Slice", {"slit_orientation": "Horizontal"}),
    ("Slice", {"orthogonal_enabled": True}), ("Slice", {"slice_reverse_time": True}),
    ("Slit-scan", {}), ("Slit-scan", {"slitscan_mask_type": "Horizontal",
                                     "slitscan_scan_direction": "T→B"}),
    ("Slit-scan", {"slitscan_sampling_mode": "Fit to frame size", "slitscan_slit_width": 5}),
    ("Slit-tear", {}), ("Rings", {}), ("Cuboid", {"cuboid_fill_mode": "Fill"})])
def test_time_runs_from_left_to_right_on_a_sheet(queue, tmp_path, mode, settings):
    """The red of the test film grows with time, the green from left to right."""
    path = film(tmp_path / "film.mp4", 96, 64, 30)
    job = _made(queue, path, tmp_path / "out", mode, **settings)
    made = recipe_of(job.folder)
    pictures = pictures_of(job.result, made)
    assert pictures and len({picture.key for picture in pictures}) == len(pictures)
    lasting = lasting_of(job.result, made)
    assert (lasting.frames, lasting.seconds) == (30, 1.2)
    if mode in ("Rings",) or settings.get("cuboid_fill_mode") == "Fill":
        assert all(picture.time is None for picture in pictures)
        return
    assert any(picture.time for picture in pictures)
    for picture in pictures:
        if picture.time is None:
            continue
        shown = Entry("", path=picture.path, time=picture.time).read()
        red = shown[:, :, 0].astype(int)
        drawn = red > 5 if mode == "Slit-tear" else np.ones_like(red, bool)
        begin = red[:, :6][drawn[:, :6]].mean()
        end = red[:, -6:][drawn[:, -6:]].mean()
        assert (begin > end + 60) if lasting.backwards else (end > begin + 60), picture.key
        assert ("backwards" in details_of(picture, lasting)) is lasting.backwards
        if picture.time == DOWN and mode in ("Cuboid", "Slice"):
            green = shown[:, :, 1].astype(int)
            assert green[-1].mean() < green[0].mean() - 60  # the left edge is at the bottom


def test_words_about_a_picture():
    result = {"sampling": {"start": 250, "end": 499, "skip": 4}, "source_video": {"fps": 25.0},
              "frames_processed": 63}
    lasting = lasting_of(result)
    picture = type("P", (), {"name": "Top side", "time": ACROSS})
    assert details_of(picture, lasting, True) == "0:10–0:20 · every 4th frame · top side"
    damaged = lasting_of({**result, "frames_processed": 10})
    assert (damaged.start, damaged.end) == (250, 289)
    unknown = lasting_of({**result, "source_video": {}})
    assert unknown.seconds is None and "frames 250–499" in details_of(picture, unknown)
    assert [ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 102, 111)] == [
        "1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "102nd", "111th"]
    assert lasting_of({}) is None and pictures_of({}) == []


# --- sheets ------------------------------------------------------------------------------

def _entry(title="A film", length=10.0, size=(200, 50), color=(200, 30, 30), time=ACROSS, **more):
    picture = np.full((size[1], size[0], 3), color, np.uint8)
    return Entry(title, "0:00–0:10", time=time, length=length, picture=picture, **more)


def _array(image):
    return np.frombuffer(image.constBits(), np.uint8).reshape(
        image.height(), image.bytesPerLine())[:, :3 * image.width()].reshape(
            image.height(), image.width(), 3).copy()    # the image goes, and its memory


def _draw(sheet, width=1200):
    return _array(sheets.draw(sheet, width, sheets.shapes_of(sheet), Entry.read))


def test_one_scale_of_time_is_exact_to_a_pixel(qapp):
    red, blue = (200, 30, 30), (30, 30, 200)
    sheet = Sheet((_entry(length=20.0, color=red), _entry(length=7.0, size=(999, 80), color=blue)))
    picture = _draw(sheet)
    long = (np.abs(picture.astype(int) - red).sum(axis=2) < 9).sum(axis=1).max()
    short = (np.abs(picture.astype(int) - blue).sum(axis=2) < 9).sum(axis=1).max()
    assert long == round(1200 - 2 * 0.028 * 1200)
    assert short == round(long * 7 / 20)
    same = _draw(sheets.replace(sheet, scale=sheets.SAME_LENGTH))
    assert (np.abs(same.astype(int) - blue).sum(axis=2) < 9).sum(axis=1).max() == long


def test_every_row_is_equally_high_and_begins_at_the_same_place(qapp):
    sheet = Sheet(tuple(_entry(length=n, size=(50 * n, 20 * n)) for n in (1, 2, 3)))
    places, ruler, _ = sheets.arrange(sheet, 2000, sheets.shapes_of(sheet))
    assert {place.picture.height() for place in places} == {180}
    assert {place.picture.left() for place in places} == {56}
    assert ruler.top() > places[-1].picture.bottom()


def test_pictures_without_time_have_no_scale(qapp):
    sheet = Sheet((_entry(), _entry(time=None)))
    assert not sheet.has_scale and "Time runs" not in sheet.footer()
    assert sheets.arrange(sheet, 1000, sheets.shapes_of(sheet))[1] is None


@pytest.mark.parametrize("count", [1, 2, 7, 40])
@pytest.mark.parametrize("layout", [sheets.ROWS, sheets.GRID])
def test_any_number_of_results_stays_on_the_page(qapp, count, layout):
    sheet = Sheet(tuple(_entry(f"Film {n}", size=(100 + n, 60 + 7 * n)) for n in range(count)),
                  "Title", "Note", layout)
    places, _, height = sheets.arrange(sheet, 1000, sheets.shapes_of(sheet))
    boxes = [box for place in places for box in (place.picture, place.words)]
    assert len(places) == count
    assert all(box.left() >= 27 and box.right() <= 973 and box.top() > 0
               and box.bottom() < height for box in boxes)
    assert not any(a.intersects(b) for n, a in enumerate(boxes) for b in boxes[n + 1:]
                   if a.adjusted(1, 1, -1, -1).intersects(b.adjusted(1, 1, -1, -1)))
    assert _draw(sheet, 1000).shape == (height, 1000, 3)


def test_a_very_high_picture_doesnt_make_the_page_endless(qapp):
    sheet = Sheet((_entry(size=(10, 5000), time=None), _entry()), layout=sheets.GRID)
    assert sheets.arrange(sheet, 1000, sheets.shapes_of(sheet))[2] < 1000


def test_long_names_are_shortened_and_never_reach_the_details(qapp):
    sheet = Sheet((_entry("A very long name of a film " * 20),))
    plain = Sheet((_entry("A"),))
    long, short = _draw(sheet), _draw(plain)
    assert long.shape == short.shape
    assert (long[:, -20:] == 255).all()  # the margin stays empty


def test_light_and_dark(qapp):
    light, dark = Sheet((_entry(),), "T"), Sheet((_entry(),), "T", dark=True)
    assert _draw(light)[0, 0].tolist() == [255, 255, 255]
    assert _draw(dark)[0, 0].tolist() == [20, 20, 20]


def test_moments_are_repeated_and_never_mixed():
    picture = np.zeros((4, 2, 3), np.uint8)
    picture[:, 1] = 200
    wide = sheets.fitted(picture, 100, 8)
    assert set(np.unique(wide)) == {0, 200} and (wide[:, :50] == 0).all()


def test_the_footer_says_what_was_done(qapp):
    text = Sheet((_entry(), _entry(time=DOWN, backwards=True))).footer()
    assert "One scale of time" in text and "backwards" in text and "turned" in text
    assert "equally long" in Sheet((_entry(),), scale=sheets.SAME_LENGTH).footer()
    assert "proportions" in Sheet((_entry(),), layout=sheets.GRID).footer()


def test_the_steps_on_the_scale():
    assert sheets.ticks(40.0)[-1] == (1.0, "0:40")
    assert [text for _, text in sheets.ticks(2.0)] == [
        "0:00", "0.5 s", "0:01", "1.5 s", "0:02"] or len(sheets.ticks(2.0)) <= 9
    assert sheets.ticks(7200.0)[1][1] == "15:00" and sheets.ticks(7200.0)[-1][1] == "2:00:00"
    assert sheets.ticks(5000, in_seconds=False)[1] == (0.2, "1000")
    assert sheets.ticks(0) == []


def test_lengths_are_in_frames_if_a_film_has_no_rate():
    entries = [_entry(), _entry()]
    found, in_seconds = sheets.with_common_length(entries, [10.0, None], [250, 80])
    assert not in_seconds and [entry.length for entry in found] == [250.0, 80.0]
    found, in_seconds = sheets.with_common_length(entries, [10.0, 4.0], [250, 80])
    assert in_seconds and [entry.length for entry in found] == [10.0, 4.0]


@pytest.mark.parametrize("ending", ["png", "tiff", "pdf"])
def test_a_sheet_is_saved_complete_or_not_at_all(qapp, tmp_path, ending):
    paper = tmp_path / "paper"
    paper.mkdir()
    paths = []
    for number in range(3):
        paths.append(str(paper / f"{number}.png"))
        Image.new("RGB", (300, 80), (40 * number, 90, 120)).save(paths[-1])
    sheet = Sheet(tuple(Entry(f"Film {n}", "d", path, ACROSS, 5.0 + n)
                        for n, path in enumerate(paths)), "A title")
    target = str(paper / f"sheet.{ending}")

    def stop(done, total):
        if done == 2:
            raise Cancelled
    with pytest.raises(Cancelled):
        sheets.save(sheet, target, 900, stop)
    assert sorted(os.listdir(paper)) == ["0.png", "1.png", "2.png"]
    seen = []
    assert sheets.save(sheet, target, 900, lambda done, total: seen.append((done, total))) == target
    assert seen[-1] == (3, 3) and len(os.listdir(paper)) == 4
    if ending == "pdf":
        data = open(target, "rb").read()
        assert data.startswith(b"%PDF") and data.count(b"/Type /Page\n") == 1
    else:
        with Image.open(target) as image:
            assert image.width == 900 and image.mode == "RGB"
            assert np.array_equal(np.array(image), _draw(sheet, 900))


def test_a_sheet_that_is_too_large_is_refused(qapp):
    sheet = Sheet(tuple(_entry() for _ in range(40)), row_height=0.25)
    with pytest.raises(ValueError, match="too large"):
        sheets.draw(sheet, 16000, sheets.shapes_of(sheet), Entry.read)


# --- the dialog for sheets ---------------------------------------------------------------

@pytest.fixture
def three(window, tmp_path):
    """Three results of two modes, in the list of the window."""
    path = window.state.video_source.file_path
    desk = window.queue_desk
    desk.add_all([a_job(path, window.state.output_dir, "Slice", end=29),
                  a_job(path, window.state.output_dir, "Cuboid"),
                  a_job(path, window.state.output_dir, "Slice", end=19, skip=2)])
    _done(window)
    return window


def test_the_sheet_dialog_shows_what_is_ticked_in_its_order(three, tmp_path):
    items = list(three.shelf.items)
    ask = SheetDialog(items, items[:2], str(tmp_path), three)
    assert [entry.length for entry in ask.sheet().entries] == [1.2, 2.4]
    ask._tick(Qt.Checked)
    assert len(ask.sheet().entries) == 3 and ask.save_btn.isEnabled()
    row = ask.list.takeItem(2)
    ask.list.insertItem(0, row)
    row.setText("My name")
    first = ask.sheet().entries[0]
    assert first.title == "My name" and first.length == pytest.approx(0.8)
    assert "every 2nd frame" in first.details
    ask.picture_combo.setCurrentIndex(ask.picture_combo.findData("left"))
    assert os.path.basename(ask.sheet().entries[2].path).startswith("left")
    ask.picture_combo.setCurrentIndex(ask.picture_combo.findData("sides"))
    assert len(ask.sheet().entries) == 2 + 4
    ask.show()
    wait(lambda: all(ask._small.get(entry.path) is not None for entry in ask.sheet().entries), 10)
    run_interface(0.15)
    assert not ask.page._label.pixmap().isNull()
    ask._tick(Qt.Unchecked)
    assert not ask.save_btn.isEnabled()
    run_interface(0.1)
    assert "Nothing" in ask.page._label.text()
    ask.reject()


def test_a_sheet_is_saved_in_the_background(three, monkeypatch, tmp_path):
    target = str(tmp_path / "sheet.png")
    monkeypatch.setattr("ui.sheet_dialog.QFileDialog.getSaveFileName",
                        lambda *args: (target[:-4], ""))
    monkeypatch.setattr(SheetDialog, "exec", lambda self: (self._save(), self.result())[1])
    said = []
    monkeypatch.setattr(three, "_report_export_done", said.append)
    three.compare_results(three.shelf.items[:2])
    finish_exports(three)
    assert said == [target] and Image.open(target).width == 4000


def test_a_missing_picture_is_said_before_saving(three, monkeypatch, tmp_path):
    ask = SheetDialog(three.shelf.items, [], str(tmp_path), three)
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: said.append(args[2]))
    monkeypatch.setattr("ui.sheet_dialog.QFileDialog.getSaveFileName",
                        lambda *args: (str(tmp_path / "s.png"), ""))
    shutil.rmtree(three.shelf.items[0].folder)
    ask._save()
    assert said and not ask.result()
    ask.reject()


def test_a_picture_that_cant_be_read_is_none(qapp, tmp_path):
    reader, got = SmallReader(), {}
    reader.arrived.connect(lambda key, picture: got.__setitem__(key, picture))
    Image.new("RGB", (4000, 10), (9, 9, 9)).save(tmp_path / "long.png")
    reader.read("bad", str(tmp_path / "missing.png"), 100, 100)
    reader.read("shape", str(tmp_path / "long.png"), 100, 100)
    reader.read("sides", str(tmp_path / "long.png"), 100, 100, keep_shape=False)
    wait(lambda: len(got) == 3, 5)
    reader.close()
    assert got["bad"] is None and got["shape"].shape == (1, 100, 3)
    assert got["sides"].shape == (10, 100, 3)


def test_transparent_parts_show_the_paper(qapp, tmp_path):
    picture = np.zeros((200, 200, 4), np.uint8)
    picture[:, 100:] = 200, 100, 50, 255
    Image.fromarray(picture).save(tmp_path / "half.png")
    path = str(tmp_path / "half.png")
    small = small_picture(path, 50, 50, keep_clear=True)
    assert small.shape == (50, 50, 4) and small_picture(path, 50, 50).shape == (50, 50, 3)
    for entry in (Entry("Rings", path=path), Entry("Rings", picture=small)):
        sheet = Sheet((entry,), layout=sheets.GRID)
        box = sheets.arrange(sheet, 1000, [(200, 200)])[0][0].picture.toRect()
        drawn = _array(sheets.draw(sheet, 1000, [(200, 200)], Entry.read))
        middle = drawn[box.center().y()]
        assert middle[box.left() + 20].tolist() == [255] * 3
        assert np.abs(middle[box.right() - 20].astype(int) - (200, 100, 50)).max() <= 1


def test_a_whole_film_in_one_picture_can_be_opened():
    import main  # noqa: F401 - it sets the limit when it's loaded
    assert Image.MAX_IMAGE_PIXELS is None


def test_every_state_of_a_job_has_words():
    job = plan(a_recipe(), Stretch(a_film(), 0, 99))
    for state in (WAITING, RUNNING, DONE, FAILED, CANCELLED):
        job.state = state
        assert describe(job).count("\n") == 1
    assert jobs_of.kind_of(a_recipe("Cuboid", cuboid_fill_mode="Fill")) == "Cuboid, filled"
