"""The dialog "Save for 3D printing": preview, facts, and the file at the end."""

import os
from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialogButtonBox

import ui.print_dialog
from export.print_solid import NOTHING, SUPPORTS
from export.time_shape import TimeShape
from processing.visible_parts import Show
from tests.conftest import finish_exports, run_interface, wait
from tests.test_print_solid import COUNT, HIGH, WIDE, cut_out, layout, save
from ui.print_dialog import PrintDialog
from ui.print_preview import BodyView


@pytest.fixture
def paths(tmp_path):
    folder = tmp_path / "frames"
    folder.mkdir()
    return save(folder, [cut_out([(25 + index, 40)]) for index in range(COUNT)])


@pytest.fixture
def open_dialog(monkeypatch):
    monkeypatch.setattr(ui.print_dialog, "_REST", 10)
    opened = []

    def open_it(paths, show=Show(), the_layout=None):
        dialog = PrintDialog(paths, the_layout or layout(len(paths)), show)
        dialog.show()
        opened.append(dialog)
        return dialog
    yield open_it
    for dialog in opened:
        dialog.reject()


def _save_button(dialog):
    return dialog.buttons.button(QDialogButtonBox.Save)


def _ready(dialog):
    wait(_save_button(dialog).isEnabled, 20)


def test_it_shows_the_body_and_its_size(open_dialog, paths):
    dialog = open_dialog(paths)
    assert not _save_button(dialog).isEnabled()
    _ready(dialog)
    assert dialog.view.picture is not None
    text = dialog.about.text()
    assert "In one piece" in text and "cm³" in text and "MB" in text
    assert dialog.solid.what.currentText() == "What was cut out"


def test_a_change_makes_another_body(open_dialog, paths):
    dialog = open_dialog(paths)
    _ready(dialog)
    before, picture = dialog.about.text(), dialog.view.picture
    dialog.size.setValue(60)
    assert not _save_button(dialog).isEnabled()     # the old one isn't what would be saved
    _ready(dialog)
    assert dialog.about.text() != before and dialog.view.picture is not picture
    assert dialog.how().size == 60


def test_only_the_last_wish_is_shown(open_dialog, paths):
    dialog = open_dialog(paths)
    shown = []
    dialog._maker.made.connect(lambda wanted, *_: shown.append(wanted.how.size))
    for size in (50, 70, 90, 110):
        dialog.size.setValue(size)
        dialog._timer.stop()
        dialog._ask()
    _ready(dialog)
    run_interface(0.1)
    assert shown == [110]


def test_it_says_why_nothing_can_be_printed(open_dialog, tmp_path):
    plain = save(tmp_path, [np.full((HIGH, WIDE, 3), 90, np.uint8)] * 6)
    dialog = open_dialog(plain)
    # A block is of no use, so it starts with what moves; here nothing does.
    assert dialog.show_parts().what == "moves"
    wait(lambda: dialog.view._note, 20)
    assert "Nothing is left" in dialog.view._note
    assert not _save_button(dialog).isEnabled()
    dialog.solid.what.setCurrentIndex(0)
    dialog.solid.what.activated.emit(0)
    wait(lambda: "plain block" in dialog.view._note, 20)
    assert not dialog.about.text()


def test_the_choices(open_dialog, paths):
    dialog = open_dialog(paths, Show.of("bright"))
    assert dialog.show_parts() == Show.of("bright")
    files = []
    for index in range(dialog.file.count()):
        dialog.file.setCurrentIndex(index)
        files.append((dialog.extension(), dialog.colors()))
    assert files == [("stl", False), ("3mf", False), ("3mf", True)]
    dialog.size.setValue(1000)
    dialog.detail.setCurrentIndex(2)
    assert dialog.how().detail > 0.35       # as fine as the memory allows
    dialog.solid.set_value(Show())
    _ready(dialog)
    assert "the finest that fit in memory" in dialog.about.text()


def test_no_floor_for_time_that_climbs(open_dialog, paths):
    ring = replace(layout(COUNT), shape=TimeShape("arc", 200.0))
    dialog = open_dialog(paths, the_layout=ring)
    assert dialog.stand.isEnabled() and dialog.how().stand == SUPPORTS
    dialog = open_dialog(paths, the_layout=replace(ring, shape=TimeShape("twist", 200.0)))
    assert not dialog.stand.isEnabled() and dialog.how().stand == NOTHING
    assert "printer" in dialog.stand.toolTip()


def test_closing_ends_the_thread_at_once(open_dialog, paths):
    dialog = open_dialog(paths)
    run_interface(0.02)
    dialog.reject()
    assert not dialog._maker._thread.is_alive()


# --- the view ----------------------------------------------------------------------------

class _Drawn:
    """Notes from where it was drawn."""

    def __init__(self):
        self.calls = []

    def draw(self, wide, high, turn, tilt, back, zoom):
        self.calls.append((wide, high, turn, tilt, zoom))
        return np.full((high, wide, 3), 200, np.uint8)


@pytest.fixture
def view():
    view = BodyView(start=(10.0, 20.0))
    view.resize(400, 300)
    view.show()
    view.show_body(_Drawn())
    view.grab()
    yield view
    view.close()


def test_dragging_turns_and_the_rest_is_drawn_finely(view):
    calls = view.picture.calls
    assert calls[-1] == (400, 300, 10.0, 20.0, 1.0)
    QTest.mousePress(view, Qt.LeftButton, pos=QPoint(200, 150))
    QTest.mouseMove(view, QPoint(160, 170))
    view.grab()
    assert calls[-1] == (400, 300, 30.0, 30.0, 1.0)
    run_interface(0.25)
    view.grab()
    assert calls[-1][:2] == (400, 300)          # still held: it may go on at any moment
    QTest.mouseRelease(view, Qt.LeftButton, pos=QPoint(160, 170))
    run_interface(0.25)
    view.grab()
    assert calls[-1][:2] == (800, 600)


def test_wheel_keys_and_double_click(view):
    for _ in range(40):
        view.wheelEvent(QWheelEvent(
            QPointF(100, 100), QPointF(100, 100), QPoint(0, 0), QPoint(0, 240), Qt.NoButton,
            Qt.NoModifier, Qt.NoScrollPhase, False))
    assert view.zoom == 6.0
    QTest.keyClick(view, Qt.Key_Left)
    for _ in range(12):
        QTest.keyClick(view, Qt.Key_Up)
    assert (view.turn, view.tilt) == (25.0, 89.0)
    QTest.mouseDClick(view, Qt.LeftButton)
    assert (view.turn, view.tilt, view.zoom) == (10.0, 20.0, 1.0)


# --- in the window -----------------------------------------------------------------------

@pytest.fixture
def window(fake_interactor, monkeypatch, tmp_path, make_frames):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.said = []
    monkeypatch.setattr(window, "_report_export_failure",
                        lambda error, folder, what="": window.said.append(str(error)))
    monkeypatch.setattr(window, "_report_export_done", window.said.append)
    frames_dir, dims = make_frames(count=30, alpha=True)
    window._last_result = {
        "result_mode": "Cuboid", "fill_mode": True, "frames_dir": frames_dir,
        "output_dir": str(tmp_path), "dimensions": dims}
    yield window
    window.close()


def test_from_the_menu_to_the_file(window, monkeypatch, tmp_path):
    asked = []
    window._save_for_printing()
    assert "First open a Cuboid Fill" in window.statusBar().currentMessage()
    window._btn_3d.setChecked(True)
    window._on_preview_toggle(2)
    view = window._preview_3d
    wait(lambda: not view.fill_is_loading(), 20)

    def accept(dialog):
        asked.append((dialog.view.turn, dialog.view.tilt))
        dialog.size.setValue(50)
        wait(_save_button(dialog).isEnabled, 20)
        dialog.accept()
        return 1
    monkeypatch.setattr(PrintDialog, "exec", accept)
    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                        lambda parent, title, path, kind: (path, kind))
    window._save_for_printing()
    finish_exports(window, 30)
    path = os.path.join(str(tmp_path), "print_01.stl")
    assert asked, window.statusBar().currentMessage()
    assert window.said == [path] and os.path.getsize(path) > 1000
    assert 0 < asked[0][1] < 60


def test_the_menu_has_it(window):
    texts = [action.text() for menu in window.menuBar().actions()
             for action in menu.menu().actions()]
    assert "Save for 3D Printing…" in texts
