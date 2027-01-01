"""Shared test fixtures.

Qt must use its offscreen platform, and the user's own settings file and output
folder must never be touched by a test run.
"""

import os
import shutil
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# KINOVOLUME_LANGUAGE=es runs all of this in Spanish.  What then fails and isn't about texts
# is a place where a shown text is used as a name.  Before anything of the app is imported.
from utils import language

language.use(os.environ.get("KINOVOLUME_LANGUAGE", "en"))

import cv2
import matplotlib.font_manager  # it keeps its list of fonts at home, which the tests move
import numpy as np
import pytest
import pyvista as pv
from PIL import Image
from PySide6.QtWidgets import QApplication, QWidget

from ui import appearance

VIDEO_WIDTH, VIDEO_HEIGHT, VIDEO_FRAMES = 320, 180, 120
_INDEX_BITS = 12


def pytest_terminal_summary(terminalreporter):
    """In another language: the texts that were asked for and have no translation."""
    if language.missing:
        terminalreporter.write_line(f"without a translation: {sorted(language.missing)}")


@pytest.fixture(scope="session", autouse=True)
def qapp():
    """One application for the whole run; Qt allows only one per process."""
    app = QApplication.instance() or QApplication([])
    appearance.dress(app)
    return app


@pytest.fixture(scope="session", autouse=True)
def garbage(qapp):
    """As in the program: no thread in the background takes windows apart."""
    from ui.garbage import GarbageCollector

    return GarbageCollector(qapp)


@pytest.fixture(autouse=True)
def tidy_up(garbage):
    yield
    garbage.check()


@pytest.fixture(autouse=True)
def isolated_user_files(tmp_path, monkeypatch):
    """Send anything written to the home folder to a temporary one."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(
        "utils.settings.SETTINGS_FILE", str(home / ".kinovolume_settings.json"),
    )
    return home


@pytest.fixture(autouse=True)
def close_without_asking(monkeypatch):
    """Windows closed at the end of a test stop their exports and keep all results.

    The Trash of whoever runs the tests stays as it is, too.
    """
    monkeypatch.setattr("ui.main_window.MainWindow._ask_about_exports", lambda self: "stop")
    monkeypatch.setattr("ui.main_window.MainWindow._ask_what_to_keep",
                        lambda self, items, question, go_on: items)
    monkeypatch.setattr("ui.session_desk.SessionDesk.ask_for_results", lambda self, items: items)
    monkeypatch.setattr("utils.unsaved._to_trash", lambda folder: not shutil.rmtree(folder))


@pytest.fixture(autouse=True)
def no_question_stays_open(qapp):
    """A dialog that a test left behind would hold back what later tests wait for."""
    yield
    for _ in range(10):
        left = QApplication.activeModalWidget()
        if left is None:
            return
        left.close()
        left.setParent(None)
        left.deleteLater()


def finish_exports(window, timeout=20.0):
    """Let the background exports of *window* end."""
    wait(lambda: not window.exports.is_busy(), timeout)


def wait(condition, timeout=20.0):
    """Let the interface run until *condition* holds; fail after *timeout* s."""
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "waited too long"
        run_interface(0.001)


def run_interface(seconds):
    """Like ``QTest.qWait``, which keeps Python's other threads from running."""
    end = time.monotonic() + seconds
    while True:
        QApplication.processEvents()
        if time.monotonic() >= end:
            return
        time.sleep(0.001)


def encode_index(index, width=VIDEO_WIDTH, height=VIDEO_HEIGHT):
    """A picture whose 12 vertical bars spell *index* in binary (black/white)."""
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    edges = np.linspace(0, width, _INDEX_BITS + 1).astype(int)
    for bit in range(_INDEX_BITS):
        if index >> bit & 1:
            frame[:, edges[bit]:edges[bit + 1]] = 255
    return frame


def decode_index(frame):
    """Read back the number written by :func:`encode_index`."""
    height, width = frame.shape[:2]
    edges = np.linspace(0, width, _INDEX_BITS + 1).astype(int)
    index = 0
    for bit in range(_INDEX_BITS):
        centre = (edges[bit] + edges[bit + 1]) // 2
        if frame[height // 2, centre].mean() > 127:
            index |= 1 << bit
    return index


@pytest.fixture
def numbered_video(tmp_path):
    """A 120-frame video in which every frame states its own index."""
    path = str(tmp_path / "numbered.mp4")
    size = (VIDEO_WIDTH, VIDEO_HEIGHT)
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25.0, size)
    if not writer.isOpened():
        path = str(tmp_path / "numbered.avi")
        writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 25.0, size)
    for index in range(VIDEO_FRAMES):
        writer.write(encode_index(index))
    writer.release()
    return path


@pytest.fixture
def make_frames(tmp_path):
    """Write numbered fill frames: red left half, green right half.

    With ``alpha=True`` the middle of every frame is a transparent hole.
    """
    def _make(count=10, width=64, height=48, alpha=False, ext="png", folder="frames"):
        frames_dir = tmp_path / folder
        frames_dir.mkdir(parents=True, exist_ok=True)
        for index in range(count):
            img = np.zeros((height, width, 4 if alpha else 3), dtype=np.uint8)
            img[:, :width // 2, 0] = 255
            img[:, width // 2:, 1] = 255
            if alpha:
                img[..., 3] = 255
                img[height // 4:-height // 4, width // 4:-width // 4, 3] = 0
            Image.fromarray(img).save(frames_dir / f"frame_{index:06d}.{ext}")
        return str(frames_dir), {"width": width, "height": height, "depth": count}
    return _make


def show_fill(preview, frames_dir, dims, count=None, spacing=1.0, keep_length=True):
    """Show a Fill volume (all frames unless *count*) and wait for its pictures."""
    preview.set_fill_settings(count or dims["depth"], spacing, keep_length)
    preview.display_cuboid_fill(frames_dir, dims)
    finish_loading(preview)


def finish_loading(preview):
    wait(lambda: not preview.fill_is_loading())
    run_interface(0.12)  # new planes are drawn in batches


class FakeInteractor(pv.Plotter):
    """Off-screen stand-in: a real QtInteractor segfaults without a display."""

    render_timer = None             # the real one draws five times a second

    def __init__(self, parent=None, **_kwargs):
        super().__init__(off_screen=True, window_size=(800, 600))
        self.interactor = QWidget(parent)


@pytest.fixture
def fake_interactor(monkeypatch):
    monkeypatch.setattr("ui.preview.preview_3d.QtInteractor", FakeInteractor)


@pytest.fixture
def preview3d(fake_interactor):
    from ui.preview.preview_3d import Preview3D
    widget = Preview3D()
    yield widget
    widget.close()  # also stops its timers
