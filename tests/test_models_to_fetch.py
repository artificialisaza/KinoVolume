"""Models are fetched once, whole, and only the one that is meant.

Nothing here uses the internet.
"""

import hashlib
import http.server
import os
import threading

import pytest
from PySide6.QtWidgets import QMessageBox, QProgressDialog

from export.export_result import Cancelled
from lab import LabError
from processing import models, object_detector
from tests.conftest import wait
from utils.paths import resource_path

CONTENT = bytes(range(256)) * 2000


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "DETECTION_MODEL_CACHE_DIR", str(tmp_path / "models"))
    return tmp_path / "models"


def model(url="nowhere", content=CONTENT):
    return models.Model("Small", "small.onnx", url, "https://example.org/small",
                        hashlib.sha256(content).hexdigest(), len(content), "MIT")


@pytest.fixture
def site():
    """A site on this computer; its paths: /good, /missing, /broken (ends too early)."""
    class Answers(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404 if self.path == "/missing" else 200)
            self.send_header("Content-Length", str(len(CONTENT)))
            self.end_headers()
            self.wfile.write(CONTENT if self.path == "/good" else CONTENT[:1000])

        def log_message(self, *_):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answers)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    thread.join()
    server.server_close()


def in_a_thread(qapp, work):
    """The result of *work*, or what it raised, while the interface goes on."""
    found = []

    def run():
        try:
            found.append(work())
        except Exception as error:
            found.append(error)
    thread = threading.Thread(target=run)
    thread.start()
    wait(lambda: not thread.is_alive())
    return found[0]


def test_it_is_fetched_once(qapp, folder, site):
    wanted, seen = model(f"{site}/good"), []
    assert not models.is_here(wanted)
    path = in_a_thread(qapp, lambda: models.fetch(wanted, lambda *at: seen.append(at)))
    assert open(path, "rb").read() == CONTENT and models.is_here(wanted)
    assert seen[-1] == (len(CONTENT), len(CONTENT))
    assert os.listdir(folder) == ["small.onnx"]
    assert models.fetch(model("another place")) == path


@pytest.mark.parametrize("page", ["missing", "broken"])
def test_nothing_stays_of_what_didnt_arrive(qapp, folder, site, page):
    error = in_a_thread(qapp, lambda: models.fetch(model(f"{site}/{page}")))
    assert isinstance(error, LabError)
    assert os.listdir(folder) == []


def test_something_else_is_refused(folder, monkeypatch):
    monkeypatch.setattr(models, "download", lambda url: (at for at in [(b"other", 5, 5)]))
    with pytest.raises(LabError, match="isn't Small.*example.org"):
        models.fetch(model())
    assert os.listdir(folder) == []


def test_cancelling_leaves_nothing(folder, monkeypatch):
    monkeypatch.setattr(models, "download", lambda url: (piece for piece in [(b"a", 1, 9)] * 9))

    def stop(done, total):
        raise Cancelled
    with pytest.raises(Cancelled):
        models.fetch(model(), stop)
    assert os.listdir(folder) == []


def test_every_model_is_pinned():
    for entry in (models.YAMNET, models.U2NETP, models.U2NET, models.YOLOX):
        assert len(entry.sha256) == 64 and entry.size > 1e6
        assert entry.url.startswith("https://") and entry.host in ("huggingface.co", "github.com")


@pytest.mark.parametrize("entry", [models.YUNET, models.NANODET], ids=lambda entry: entry.name)
def test_small_models_come_with_the_app(folder, entry):
    assert models.is_here(entry) and str(folder) not in models.path_of(entry)
    with open(models.path_of(entry), "rb") as file:
        content = file.read()
    assert (len(content), hashlib.sha256(content).hexdigest()) == (entry.size, entry.sha256)
    with open(resource_path("models", "LICENCES.txt"), encoding="utf-8") as file:
        assert entry.file in file.read()


def test_the_models_for_cut_outs_come_the_same_way(folder, monkeypatch):
    assert not object_detector.is_model_available("u2net")
    monkeypatch.setattr(models, "download", lambda url: (at for at in [(b"other", 5, 5)]))
    with pytest.raises(LabError, match="isn't u2net,"):
        object_detector.download_model("u2net")
    (folder / "u2net.onnx").write_bytes(b"x")
    assert object_detector.is_model_available("u2net")


@pytest.fixture
def window(folder, monkeypatch):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.said = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda _, title, text: window.said.append((title, text)))
    monkeypatch.setattr(QMessageBox, "critical",
                        lambda _, title, text: window.said.append((title, text)))
    yield window
    window.close()


def waiting(window):
    return [entry for entry in window.findChildren(QProgressDialog) if entry.isVisible()]


def test_the_main_window_fetches_a_model(window, folder, monkeypatch):
    def fetch(name, progress):
        progress(5, 10)
        folder.mkdir()
        (folder / f"{name}.onnx").write_bytes(b"x")
        return str(folder / f"{name}.onnx")
    monkeypatch.setattr(object_detector, "download_model", fetch)
    window.cuboid_controls.ai_model_combo.setCurrentIndex(1)
    assert not window.cuboid_controls.ai_download_btn.isHidden()
    window.cuboid_controls.ai_download_btn.click()
    wait(lambda: window.said)
    assert window.said[0][0] == "Download Complete" and "u2net.onnx" in window.said[0][1]
    assert window.cuboid_controls.ai_download_btn.isHidden()
    assert not waiting(window) and window._model_job is None


def test_a_download_that_fails_says_why(window, monkeypatch):
    def fetch(name, progress):
        raise LabError("The site doesn't answer")
    monkeypatch.setattr(object_detector, "download_model", fetch)
    window._on_download_model("u2net")
    wait(lambda: window.said)
    assert window.said == [("Download Failed", "The site doesn't answer")]
    assert not waiting(window) and window._model_job is None


def test_a_download_can_be_stopped(window, monkeypatch):
    begun = threading.Event()

    def fetch(name, progress):
        begun.set()
        while True:
            progress(1, 100)
    monkeypatch.setattr(object_detector, "download_model", fetch)
    window._on_download_model("u2net")
    window._on_download_model("u2net")                  # one at a time
    wait(begun.is_set)
    (progress,) = waiting(window)
    progress.canceled.emit()
    wait(lambda: window._model_job is None)
    assert not waiting(window) and not window.said


def test_closing_the_window_stops_it(window, monkeypatch):
    begun = threading.Event()

    def fetch(name, progress):
        begun.set()
        while True:
            progress(1, 100)
    monkeypatch.setattr(object_detector, "download_model", fetch)
    window._on_download_model("u2net")
    wait(begun.is_set)
    job = window._model_job
    window.close()
    assert job._stop
