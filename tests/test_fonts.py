"""The list of fonts is made once on a computer, and never while the window waits."""

import os
import sys
import threading

import pytest

from tests.conftest import wait
from tests.lab_ui.conftest import film_files, session  # noqa: F401
from utils import fonts


@pytest.fixture
def new_computer(monkeypatch):
    """Nothing has drawn a chart here yet."""
    monkeypatch.setattr(fonts, "_reader", None)
    monkeypatch.setitem(sys.modules, "matplotlib.font_manager", None)
    monkeypatch.delitem(sys.modules, "matplotlib.font_manager")
    monkeypatch.setattr("matplotlib.get_cachedir", lambda: "/nowhere")


def test_from_the_source_nothing_changes(monkeypatch):
    monkeypatch.delenv("MPLCONFIGDIR", raising=False)
    fonts.keep_the_list()
    assert "MPLCONFIGDIR" not in os.environ


def test_the_packaged_app_has_one_folder(monkeypatch, isolated_user_files):
    monkeypatch.setenv("MPLCONFIGDIR", "/tmp/another-at-each-start")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    fonts.keep_the_list()
    assert os.environ["MPLCONFIGDIR"] == str(isolated_user_files / ".cache/kinovolume/charts")
    assert os.path.isdir(os.environ["MPLCONFIGDIR"])


def test_a_list_that_is_there_is_enough(new_computer, monkeypatch, tmp_path):
    assert not fonts.are_listed()
    monkeypatch.setattr("matplotlib.get_cachedir", lambda: str(tmp_path))
    assert not fonts.are_listed()
    (tmp_path / "fontlist-v390.json").write_text("{}")
    assert fonts.are_listed()


def test_the_first_chart_waits_without_stopping_the_window(
        new_computer, monkeypatch, session):  # noqa: F811
    from ui.lab.charts_panel import ChartsPanel
    ready = threading.Event()
    monkeypatch.setattr(fonts, "_read", ready.wait)
    panel = ChartsPanel(session)
    panel.show()
    try:
        wait(lambda: panel.canvas.waits)
        assert panel.canvas.figure is None and not panel.canvas.grab().isNull()
        ready.set()
        wait(lambda: panel.canvas.figure is not None)
        assert not panel.canvas.waits
    finally:
        ready.set()
        panel.close()
