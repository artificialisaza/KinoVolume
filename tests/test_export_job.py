"""Exports run in the background, one at a time, and can be stopped."""

import os
import threading
import time

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QTimer

from export.export_result import Cancelled, export_result, save_fill
from export.fill_scene import layout_from_settings, list_frames
from export.loaded_pictures import LoadedPictures
from processing.export_job import ExportQueue
from tests.conftest import finish_exports, run_interface, wait

DIMENSIONS = {"width": 64, "height": 48, "depth": 32}


@pytest.fixture
def cuboid(tmp_path):
    """A finished cuboid whose faces are noise, so that writing takes a while."""
    folder = tmp_path / "result"
    folder.mkdir()
    noise = np.random.default_rng(1)
    paths = {}
    for name in ("front", "back", "top", "bottom", "left", "right"):
        paths[name] = str(folder / f"{name}.png")
        Image.fromarray(noise.integers(0, 256, (48, 64, 3), np.uint8)).save(paths[name])
    return {"result_mode": "Cuboid", "output_dir": str(folder), "face_paths": paths,
            "dimensions": DIMENSIONS}


@pytest.fixture
def window(fake_interactor, monkeypatch):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.said = []
    monkeypatch.setattr(window, "_report_export_done", window.said.append)
    monkeypatch.setattr(window, "_report_export_failure",
                        lambda error, folder, what="": window.said.append(f"failed: {error}"))
    yield window
    window.close()


def _slow(progress, seconds=1.0):
    """Python work that never waits, the hardest case for the interface."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        progress(int(100 * (1 - left / seconds)), 100)
        sum(range(1000))
    return "path"


# --- the queue ---------------------------------------------------------------

@pytest.mark.parametrize("seconds", [0.3, 1.0])  # reports every 3 and 10 ms
def test_the_interface_keeps_running(qapp, seconds):
    queue, moments, saved = ExportQueue(), [], []
    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(lambda: moments.append(time.monotonic()))
    timer.start()
    queue.add("GLB", lambda progress: _slow(progress, seconds), saved=saved.append)
    wait(lambda: not queue.is_busy())
    timer.stop()
    assert saved == ["path"]
    assert len(moments) > 20 * seconds
    assert max(np.diff(moments)) < 0.2


def test_one_job_at_a_time_in_order(qapp):
    queue, running, order = ExportQueue(), [], []

    def work(name, progress):
        assert not running
        running.append(name)
        time.sleep(0.02)
        running.remove(name)
        order.append(name)
    for name in "abc":
        queue.add(name, lambda progress, name=name: work(name, progress))
    assert queue.waiting() == 2
    wait(lambda: not queue.is_busy())
    assert order == ["a", "b", "c"]


def test_a_failure_is_told_and_the_next_job_runs(qapp):
    queue, said = ExportQueue(), []

    def broken(progress):
        raise ValueError("no room")
    queue.add("GLB", broken, saved=said.append, failed=said.append)
    queue.add("PDF", lambda progress: "fine", saved=said.append)
    wait(lambda: not queue.is_busy())
    assert said == ["no room", "fine"]


def test_results_arrive_in_the_interface_thread(qapp):
    queue, threads = ExportQueue(), []

    def broken(progress):
        raise ValueError
    note = lambda _: threads.append(threading.current_thread())  # noqa: E731
    queue.add("GLB", lambda progress: None, saved=note)
    queue.add("GLB", broken, failed=note)
    wait(lambda: not queue.is_busy())
    assert threads == [threading.main_thread()] * 2


def test_cancel_stops_only_the_current_job(qapp):
    queue, said = ExportQueue(), []
    queue.add("GLB", lambda progress: _slow(progress, 30), saved=said.append,
              failed=said.append)
    queue.add("PDF", lambda progress: "second", saved=said.append)
    run_interface(0.05)
    queue.cancel_current()
    wait(lambda: not queue.is_busy())
    assert said == ["second"]


def test_jobs_go_when_they_are_over(qapp):
    from processing.export_job import ExportJob
    queue = ExportQueue()
    for _ in range(20):
        queue.add("GLB", lambda progress: None)
    wait(lambda: not queue.is_busy())
    run_interface(0.05)
    assert queue.findChildren(ExportJob) == []


# --- files -------------------------------------------------------------------

@pytest.mark.parametrize("extension", ["glb", "obj", "pdf"])
def test_a_stopped_export_changes_nothing(cuboid, extension):
    folder = cuboid["output_dir"]
    existing = os.path.join(folder, f"cuboid.{extension}")
    with open(existing, "w") as file:
        file.write("the last one")
    before = sorted(os.listdir(folder))

    def stop_at_the_end(done, total):
        if done == total:
            raise Cancelled
    with pytest.raises(Cancelled):
        export_result(cuboid, extension, progress=stop_at_the_end)
    assert sorted(os.listdir(folder)) == before
    with open(existing) as file:
        assert file.read() == "the last one"


@pytest.mark.parametrize("extension", ["glb", "obj"])
def test_a_stopped_fill_export_changes_nothing(make_frames, tmp_path, extension):
    frames_dir, dimensions = make_frames(count=12)
    paths = list_frames(frames_dir, dimensions["depth"])
    layout = layout_from_settings(dimensions, len(paths), 0, 1.0, True)

    def stop_halfway(done, total):
        if done == total // 2:
            raise Cancelled
    target = tmp_path / "out"
    target.mkdir()
    with pytest.raises(Cancelled):
        save_fill({"output_dir": str(target)}, str(target / f"fill.{extension}"),
                  paths, layout, progress=stop_halfway)
    assert os.listdir(target) == []


def test_pdfs_get_a_free_name(cuboid):
    names = [os.path.basename(export_result(cuboid, "pdf")) for _ in range(3)]
    assert names == ["cuboid_unfold.pdf", "cuboid_unfold_1.pdf", "cuboid_unfold_2.pdf"]


# --- pictures ----------------------------------------------------------------

def test_a_picture_is_read_once_by_two_threads(cuboid, monkeypatch):
    opened, real = [], Image.open

    def slow_open(path, *args):
        opened.append(path)
        time.sleep(0.05)
        return real(path, *args)
    monkeypatch.setattr("export.loaded_pictures.Image.open", slow_open)
    pictures, read = LoadedPictures(), []
    threads = [threading.Thread(target=lambda: read.append(
        pictures.read(cuboid["face_paths"]["front"]))) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(opened) == 1
    assert read[0] is read[1] is read[2]


def test_preview_and_export_read_each_face_once(window, cuboid, monkeypatch):
    opened, real = [], Image.open

    def count(path, *args, **options):
        if isinstance(path, str):  # not a PNG in memory on its way to a file
            opened.append(path)
        return real(path, *args, **options)
    monkeypatch.setattr("PIL.Image.open", count)
    window._generating_mode = "Cuboid"
    window._on_generation_finished(cuboid)
    monkeypatch.setattr("ui.paper_dialog.PaperDialog.exec", lambda dialog: 1)
    window._on_export_pdf()
    window._on_preview_toggle(1)
    window._on_preview_toggle(2)
    finish_exports(window)
    assert sorted(opened) == sorted(cuboid["face_paths"].values())


def test_a_new_result_lets_the_old_pictures_go(window, cuboid):
    window._last_result = cuboid
    first = window._pictures
    first.read(cuboid["face_paths"]["front"])
    window._last_result = dict(cuboid)
    assert window._pictures is not first
    assert window._pictures._pictures == {}


# --- in the window -----------------------------------------------------------

def test_the_status_bar_shows_the_export_and_can_cancel_it(window):
    from ui.widgets.export_status import ExportStatus
    status = window.findChild(ExportStatus)
    assert status.isHidden() and window.statusBar().isHidden()
    halfway = threading.Event()

    def work(progress):
        progress(40, 100)
        while True:
            progress(40, 100)
            halfway.set()
            time.sleep(0.001)
    window.exports.add("GLB", work, saved=window.said.append)
    wait(lambda: status.label.text() == "Exporting GLB 40%")
    assert not status.isHidden() and not window.statusBar().isHidden()
    window.exports.add("PDF", lambda progress: None)
    assert status.label.text() == "Exporting GLB 40% (1 more waiting)"
    status.cancel_btn.click()
    finish_exports(window)
    assert status.isHidden() and window.statusBar().isHidden()
    assert window.said == []


@pytest.mark.parametrize("answer", ["stop", "finish", "stay"])
def test_closing_during_an_export(window, monkeypatch, answer):
    monkeypatch.setattr(window, "_ask_about_exports", lambda: answer)
    window.show()
    window.exports.add("GLB", lambda progress: _slow(progress, 0.3), saved=window.said.append)
    run_interface(0.02)
    closed = window.close()
    assert closed == (answer == "stop")
    assert window.exports.is_busy() == (answer != "stop")
    if answer != "stop":
        finish_exports(window)
        assert window.said == ["path"]
    run_interface(0.02)
    assert window.isHidden() == (answer != "stay")
