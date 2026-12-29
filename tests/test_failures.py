"""What happens when something goes wrong: the app recovers and leaves a trace."""

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from processing.base_processor import BaseProcessor
from utils.crash_log import redact

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def window(monkeypatch, tmp_path):
    from ui.main_window import MainWindow
    monkeypatch.setattr(
        "ui.sidebar.generate_panel.QMessageBox.critical", lambda *args: None)
    window = MainWindow()
    window.state.output_dir = str(tmp_path / "out")
    yield window
    window.close()


class _Failing(BaseProcessor):
    def run(self):
        self.error.emit("No frames were processed.")


class _Endless(BaseProcessor):
    def run(self):
        while not self.is_cancelled():
            self.msleep(5)
        self.cancelled.emit()


def _start(window, processor):
    window._set_controls_enabled(False)
    window.generate_panel.start_with_processor(processor)


def test_controls_return_after_a_failed_generation(window, qapp):
    processor = _Failing(None, "", parent=window)
    _start(window, processor)
    assert processor.wait(5000)
    qapp.processEvents()
    assert window.mode_controls_stack.isEnabled()
    assert window.frame_scrubber.isEnabled()


def test_closing_stops_a_running_generation(window):
    processor = _Endless(None, "", parent=window)
    _start(window, processor)
    window.close()
    assert processor.isFinished()


def test_generate_is_off_for_a_single_frame(window):
    class OneFrame:
        frame_count, width, height, fps, file_path = 1, 32, 32, 25.0, ""

        def close(self):
            pass
    window.state.set_video_source(OneFrame())
    assert not window.generate_panel.generate_btn.isEnabled()
    assert "one frame" in window.generate_panel.status_label.text()


# --- crash log ---------------------------------------------------------------

def _run(code, folder):
    env = {"KINOVOLUME_LOG_DIR": str(folder), "PATH": "/usr/bin:/bin", "HOME": str(folder)}
    done = subprocess.run([sys.executable, "-B", "-c", textwrap.dedent(code)],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    return done, (folder / "crash.log").read_text()


def test_hard_crash_is_logged(tmp_path):
    done, log = _run("""
        from utils import crash_log
        crash_log.install()
        import faulthandler
        faulthandler._sigsegv()
    """, tmp_path)
    assert done.returncode != 0
    assert "KinoVolume" in log and "Python" in log
    assert "Segmentation fault" in log


def test_uncaught_errors_are_logged_without_video_names(tmp_path):
    done, log = _run("""
        import threading
        from utils import crash_log
        crash_log.install()
        def fail():
            raise ValueError("Cannot open video file: /Users/someone/My Secret Film.mp4")
        t = threading.Thread(target=fail, name="reader"); t.start(); t.join()
        raise RuntimeError("plain message 1/2")
    """, tmp_path)
    assert "thread reader" in log
    assert "ValueError: Cannot open video file: <path>" in log
    assert "Secret" not in log
    assert "RuntimeError: plain message 1/2" in log
    assert "RuntimeError" in done.stderr  # still visible in a terminal


def test_errors_in_qt_slots_are_logged(tmp_path):
    _, log = _run("""
        import os; os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from utils import crash_log
        crash_log.install()
        from PySide6.QtCore import QCoreApplication, QTimer
        app = QCoreApplication([])
        def slot(): raise KeyError("in a slot")
        QTimer.singleShot(0, slot); QTimer.singleShot(50, app.quit)
        app.exec()
    """, tmp_path)
    assert "KeyError: 'in a slot'" in log


def test_large_log_is_rotated(tmp_path):
    (tmp_path / "crash.log").write_text("x" * 1_000_001)
    _, log = _run("from utils import crash_log; crash_log.install()", tmp_path)
    assert len(log) < 2000
    assert (tmp_path / "crash.log.1").exists()


@pytest.mark.parametrize("message, expected", [
    ("[Errno 2] No such file: '/a b/c.mp4'", "[Errno 2] No such file: '<path>"),
    (r"Cannot open C:\Films\x.mov", "Cannot open <path>"),
    ("Cannot open ~/x.mov", "Cannot open <path>"),
    ("ratio 3/4 and/or 5", "ratio 3/4 and/or 5"),
])
def test_redact(message, expected):
    assert redact(message) == expected
