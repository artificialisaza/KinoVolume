"""A run leaves nothing behind: no thread object, open decoder or temporary file."""

import glob
import os

import cv2
import numpy as np
import pytest

from models.video_source import VideoSource
from processing import processor_for
from processing.base_processor import BaseProcessor
from tests.conftest import finish_exports, run_interface, wait

SETTINGS = {
    "slice": {"current_mode": "Slice"},
    "orthogonal": {"current_mode": "Slice", "orthogonal_enabled": True},
    "fill": {"current_mode": "Cuboid", "cuboid_fill_mode": "Fill"},
    "slittear": {"current_mode": "Slit-tear", "slittear_lines": [[(10, 10), (200, 90)]]},
    "slitscan": {"current_mode": "Slit-scan"},
}


@pytest.fixture
def window(fake_interactor, monkeypatch, numbered_video, tmp_path):
    from ui.main_window import MainWindow
    window = MainWindow()
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.critical", lambda *args: None)
    window._on_video_loaded(VideoSource(str(numbered_video)))
    window.frame_scrubber.last_spin.setValue(39)
    window.frame_scrubber.commit_pending_edits()
    assert (window.state.initial_frame, window.state.last_frame) == (0, 39)
    window.export_controls.auto_subfolder_check.setChecked(False)
    window.state.output_dir = str(tmp_path / "out")
    yield window
    window.close()


def _choose(window, name):
    for key, value in SETTINGS[name].items():
        setattr(window.state, key, value)
    if name == "slittear":
        window._drawing_canvas._lines = [list(line) for line in SETTINGS[name]["slittear_lines"]]


def _run(window, stop=False):
    window._on_generate()
    processor = window.generate_panel._processor
    assert processor is not None
    if stop:
        processor.cancel()
    wait(lambda: window.generate_panel._processor is None, 20)
    finish_exports(window)


def _left_behind(folder):
    return [name for name in glob.glob(os.path.join(folder, "**", "*"), recursive=True)
            + glob.glob(os.path.join(folder, ".*")) if not name.endswith((".png", ".glb", ".json"))
            and os.path.basename(name) not in ("frames", "display_frames")]


@pytest.mark.parametrize("name", list(SETTINGS))
def test_nothing_stays_after_a_run(window, name):
    _choose(window, name)
    _run(window)
    run_interface(0.02)
    assert os.listdir(window.state.output_dir)
    assert _left_behind(window.state.output_dir) == []
    assert window.findChildren(BaseProcessor) == []


def test_twenty_runs_leave_no_processors(window):
    _choose(window, "orthogonal")
    for number in range(20):
        _run(window, stop=number % 3 == 0)
    run_interface(0.05)
    assert window.findChildren(BaseProcessor) == []
    assert _left_behind(window.state.output_dir) == []


@pytest.mark.parametrize("name", list(SETTINGS))
def test_a_cancelled_run_removes_the_folder_that_it_made(window, name):
    _choose(window, name)
    _run(window, stop=True)
    assert not os.path.exists(window.state.output_dir)


def test_a_folder_that_was_there_stays(window):
    os.makedirs(window.state.output_dir)
    _choose(window, "slitscan")
    _run(window, stop=True)
    assert os.listdir(window.state.output_dir) == []


def test_a_folder_with_files_stays(window):
    os.makedirs(window.state.output_dir)
    keep = os.path.join(window.state.output_dir, "notes.txt")
    open(keep, "w").close()
    _choose(window, "fill")
    _run(window, stop=True)
    assert os.path.exists(keep)
    assert not os.path.exists(os.path.join(window.state.output_dir, "frames"))


@pytest.mark.parametrize("name", list(SETTINGS))
def test_a_failed_run_closes_its_decoder(window, monkeypatch, name):
    _choose(window, name)
    closed, real = [], VideoSource.close
    monkeypatch.setattr(VideoSource, "close",
                        lambda self: (closed.append(self), real(self)))

    def broken(self, *args, **options):
        raise OSError("disk full")
        yield
    monkeypatch.setattr(VideoSource, "get_frame_range", broken)
    monkeypatch.setattr(VideoSource, "get_frames", broken, raising=False)
    _run(window)
    assert len(closed) >= 1
    assert window.state.video_source not in closed
    assert not os.path.exists(window.state.output_dir)
    assert not window.generate_panel.generate_btn.isHidden()


# --- saving pictures ---------------------------------------------------------

def test_the_writer_saves_every_picture_as_it_is(tmp_path):
    from PIL import Image
    from processing.picture_writer import PictureWriter
    noise = np.random.default_rng(3)
    pictures = [noise.integers(0, 256, (30, 40, 3 + n % 2), np.uint8) for n in range(40)]
    with PictureWriter(threads=3) as writer:
        for n, picture in enumerate(pictures):
            writer.save(picture, str(tmp_path / f"{n}.png"))
    for n, picture in enumerate(pictures):
        assert (np.array(Image.open(tmp_path / f"{n}.png")) == picture).all()


def test_the_writer_never_holds_many_pictures(tmp_path, monkeypatch):
    import threading
    import time

    from processing import picture_writer
    waiting, most, lock = [0], [0], threading.Lock()

    def slow(picture, path):
        time.sleep(0.005)
        with lock:
            waiting[0] -= 1
    monkeypatch.setattr(picture_writer, "save_picture", slow)
    with picture_writer.PictureWriter(threads=2) as writer:
        for _ in range(30):
            writer.save(None, "")
            with lock:
                waiting[0] += 1
                most[0] = max(most[0], waiting[0])
    assert waiting[0] == 0 and most[0] <= 5


def test_a_full_disk_is_reported(window, monkeypatch):
    said = []
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.critical",
                        lambda *args: said.append(args[-1]))

    def full(picture, path):
        raise OSError("No space left on device")
    monkeypatch.setattr("processing.picture_writer.save_picture", full)
    _choose(window, "fill")
    _run(window)
    assert said == ["No space left on device"]
    assert not os.path.exists(window.state.output_dir)


@pytest.mark.parametrize("free, answer, asked, starts", [
    (10**12, None, False, True), (3_000_000, True, True, True), (3_000_000, False, True, False),
])
def test_fill_warns_when_the_disk_is_almost_full(
        window, monkeypatch, free, answer, asked, starts):
    from PySide6.QtWidgets import QMessageBox

    questions = []
    monkeypatch.setattr("shutil.disk_usage", lambda folder: type("Usage", (), {"free": free}))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: (
        questions.append(args[2]), QMessageBox.Yes if answer else QMessageBox.No)[1])
    monkeypatch.setattr("ui.sidebar.generate_panel.estimate_disk_bytes",
                        lambda state, read: 2_500_000)
    _choose(window, "fill")
    assert window.generate_panel.warn_disk_space(window.state.output_dir) is starts
    assert bool(questions) is asked


@pytest.mark.parametrize("settings", [{}, {"extraction_mode": "chroma"}, {"image_format": "tiff"}])
def test_the_disk_estimate_is_close(window, settings):
    from processing.cuboid_fill_processor import estimate_disk_bytes
    _choose(window, "fill")
    for key, value in settings.items():
        setattr(window.state, key, value)
    estimate = estimate_disk_bytes(window.state, window.state.video_source.get_frame)
    _run(window)
    folder = os.path.join(window.state.output_dir, "frames")
    real = sum(entry.stat().st_size for entry in os.scandir(folder))
    assert estimate == pytest.approx(real, rel=0.15)


# --- oblique cuts ------------------------------------------------------------

def _oblique(tmp_path, video, points, size, last=119):
    from models.project_state import ProjectState
    state = ProjectState()
    state.video_source = VideoSource(str(video))
    state.initial_frame, state.last_frame, state.sampling_rate = 0, last, 1
    state.current_mode = "Slit-scan"
    state.slitscan_mask_type = "Oblique"
    state.slitscan_oblique_points = points
    state.slitscan_oblique_output_w, state.slitscan_oblique_output_h = size
    from PySide6.QtCore import Qt
    results, errors = [], []
    processor = processor_for(state)(state, str(tmp_path))
    processor.finished.connect(results.append, Qt.DirectConnection)
    processor.error.connect(errors.append, Qt.DirectConnection)
    processor.run()
    assert errors == []
    return cv2.imread(results[0]["image_path"])


@pytest.mark.parametrize("across", [True, False])
def test_an_oblique_cut_through_all_frames_has_no_holes(
        numbered_video, tmp_path, monkeypatch, across):
    """Time runs through 120 frames within every row, or down the picture."""
    def grey(self, start, end, step=1):
        for index in range(start, end + 1, step):
            yield index, np.full((180, 320, 3), 40 + index, np.uint8)
    monkeypatch.setattr(VideoSource, "get_frame_range", grey)
    x, y = 300, 170
    points = ([(0, y, 0), (x, y, 119), (x, 60, 119), (0, 60, 0)] if across
              else [(0, y, 0), (x, y, 0), (x, 60, 119), (0, 60, 119)])
    picture = _oblique(tmp_path, numbered_video, points, (240, 200))
    assert picture.min() >= 39


def test_an_oblique_cut_mixes_neighbouring_frames(tmp_path, monkeypatch, numbered_video):
    """Halfway between two frames, a pixel is halfway between their colours."""
    def grey(self, start, end, step=1):
        for index in range(start, end + 1, step):
            yield index, np.full((180, 320, 3), index * 2, np.uint8)
    monkeypatch.setattr(VideoSource, "get_frame_range", grey)
    points = [(0, 0, 0), (100, 0, 100), (100, 100, 100), (0, 100, 0)]
    picture = _oblique(tmp_path, numbered_video, points, (201, 4))
    wanted = np.linspace(0, 200, 201)
    assert np.abs(picture[0, :, 0] - wanted).max() <= 1
