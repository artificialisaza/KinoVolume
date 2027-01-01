"""The bar and the column of the 3D view, and the bar of the 2D view."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QSlider

from tests.conftest import FakeInteractor, run_interface, show_fill
from ui import commands
from ui.explanations import EXPLANATIONS
from ui.preview.slice_preview import SlicePreview
from ui.widgets.info_button import InfoButton
from utils.settings import load_setting

ROOT = Path(__file__).resolve().parents[1]
IN_3D = [command.name for group in (
    commands.LOOK_FROM, commands.VIEWING, commands.ZOOM, commands.TOOLS_3D, commands.OUT_3D,
    commands.LOOK_3D) for command in group]
IN_2D = [command.name for group in (commands.PICTURE_2D, commands.ZOOM, commands.SIDES_2D)
         for command in group]
SWITCHES = "spin", "clip", "scan", "moves", "sound"

_RUN = """
import os, sys, tempfile
os.environ["HOME"] = tempfile.mkdtemp()
sys.path.insert(0, {root!r})
from utils import language
language.use({code!r})
import tests.test_view_interface as views
views.report()
"""


@pytest.fixture
def filled(preview3d, make_frames):
    frames_dir, dims = make_frames(count=12)
    preview3d.resize(1000, 700)
    preview3d.show()
    show_fill(preview3d, frames_dir, dims)
    return preview3d


@pytest.fixture
def flat(qapp):
    view = SlicePreview()
    view.resize(900, 600)
    view.show()
    yield view
    view.close()


def cuboid(view):
    side = np.full((120, 60, 3), 200, np.uint8)
    view.load_cuboid_faces({name: side for name in ("right", "top", "left", "bottom")})


# -- the 3D view ------------------------------------------------------------------------


def test_every_command_answers_without_a_volume(preview3d):
    for name in (*IN_3D, "export_view"):
        assert not preview3d.can(name) and preview3d.why_not(name)
        preview3d.do(name)                                  # does nothing, and says nothing
        assert preview3d.is_on(name) in (True, False)
    for name, button in preview3d.bar.buttons.items():
        if name != "views":
            assert not button.isEnabled() and preview3d.why_not(name) in button.toolTip()


def test_every_command_can_be_done_with_a_volume(filled, tmp_path):
    filled.set_output_dir(str(tmp_path))
    told = []
    filled.export_view_clicked.connect(lambda: told.append("export"))
    for name in (*IN_3D, "export_view"):
        if not filled.can(name):
            # Nobody has said which film and moments these frames are from
            assert name in ("scan", "sound") and filled.why_not(name)
            continue
        before = filled.is_on(name)
        filled.do(name)
        if name in (*SWITCHES, "record", "parallel", "wireframe", "look"):
            assert filled.is_on(name) != before, name
            filled.do(name)
            assert filled.is_on(name) == before, name
    assert told == ["export"]


def test_the_bar_has_every_tool_and_says_what_is_on(filled):
    buttons = filled.bar.buttons
    assert set(buttons) == {"views", "fit", "zoom_in", "zoom_out", *SWITCHES, "picture",
                            "record", "look"}
    shown = {action.text().split("\t")[0] for action in buttons["views"].menu().actions()}
    assert {command.text for command in (*commands.LOOK_FROM, *commands.VIEWING[1:])} <= shown
    filled.set_clipping(True)
    assert buttons["clip"].isChecked()
    filled.set_clipping(False)
    assert not buttons["clip"].isChecked()


@pytest.mark.parametrize("name, panel", [("spin", "spin"), ("clip", "clip")])
def test_tools_open_and_close_alike_from_everywhere(filled, name, panel):
    section = getattr(filled.column, panel)
    for on, off in ((filled.bar.buttons[name].click, filled.bar.buttons[name].click),
                    (lambda: filled.do(name), section.closed.emit),
                    (filled.bar.buttons[name].click, lambda: filled.do(name))):
        on()
        assert section.isVisible() and section.is_open() and filled.is_on(name)
        assert filled.bar.buttons[name].isChecked()
        off()
        assert section.isHidden() and not filled.is_on(name)
        assert not filled.bar.buttons[name].isChecked()


def test_a_tool_brings_the_folded_column_back(filled):
    filled.show_column(False, keep=True)
    filled.column.spin.set_open(False)
    filled.do("spin")
    assert filled.column.isVisible() and filled.column.spin.is_open()
    top = filled.column.spin.mapTo(filled.column.viewport(), QPoint(0, 0)).y()
    assert 0 <= top < 20
    filled.do("spin")
    assert load_setting("volume_column", True) is False     # nobody asked to keep it open


def test_the_fold_is_remembered(preview3d, fake_interactor):
    from ui.preview.preview_3d import Preview3D
    preview3d.show_column(False, keep=True)
    preview3d.column.look.set_open(False, keep=True)
    again = Preview3D()
    assert again.column.isHidden() and not again.column.look.is_open()
    assert not again.is_on("look")
    again.show_column(True, keep=True)
    assert load_setting("volume_column", None) is True
    again.close()


def test_a_narrow_window_folds_the_column_and_forgets_nothing(filled):
    filled.resize(500, 600)
    run_interface(0.02)
    assert filled.column.isHidden() and load_setting("volume_column", True) is True
    filled.resize(1000, 600)
    run_interface(0.02)
    assert filled.column.isVisible()


def test_only_what_this_volume_has_is_in_the_column(filled, make_frames):
    column = filled.column
    assert column.visible.isVisible() and column.blend.isVisible() and column.shape.isVisible()
    assert not column.frames.isVisible()
    faces = {name: np.full((40, 60, 3), 200, np.uint8)
             for name in ("front", "back", "left", "right", "top", "bottom")}
    filled.begin_scene("other")
    filled.display_cuboid(faces, {"width": 60, "height": 40, "depth": 60})
    for gone in (column.visible, column.blend, column.shape, column.planes):
        assert not gone.isVisible()
    assert column.opacity.isVisible() and column.flip.isVisible()


def test_folded_sections_say_what_is_set(filled):
    column = filled.column
    column.look.set_open(False)
    column.time.set_open(False)
    column.opacity.setValue(40)
    filled.stands_changed.emit()
    assert "40 %" in column.look._line.text() and "Standard" in column.look._line.text()
    assert "Straight" in column.time._line.text()


def test_the_wheel_over_the_column_changes_no_value(filled):
    for control in (*filled.column.findChildren(QSlider), *filled.column.findChildren(QComboBox)):
        before = control.value() if isinstance(control, QSlider) else control.currentIndex()
        event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120),
                            Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        QApplication.sendEvent(control, event)
        after = control.value() if isinstance(control, QSlider) else control.currentIndex()
        assert after == before


def test_clicks_leave_the_keys_to_the_volume(filled):
    filled.activateWindow()
    for widget in (*filled.bar.buttons.values(), filled.column.opacity, filled.column.blend,
                   filled.column.wireframe, filled.column.flip, filled.column.looks_button,
                   filled.column.look.title):
        assert not widget.focusPolicy() & Qt.ClickFocus, widget
    QTest.keyClick(filled, "P")
    assert filled.is_on("parallel")


def test_explanations_are_at_every_tool(filled):
    explained = [button.about for button in filled.findChildren(InfoButton)]
    for name in ("look", "time", "spin", "clip", "scan", "moves", "sound", "record"):
        assert EXPLANATIONS[name] in explained


def test_the_volume_describes_itself(filled):
    filled.column.about.set_open(True)
    assert "64 × 48" in filled.column._facts.text()


# -- the 2D view ------------------------------------------------------------------------


def test_every_command_answers_without_a_picture(flat):
    for name in (*IN_2D, "picture"):
        assert not flat.can(name) and flat.why_not(name)
        flat.do(name)
        assert flat.is_on(name) in (True, False)
    assert flat.sides.isHidden()


def test_every_command_can_be_done_with_a_cuboid(flat, tmp_path):
    cuboid(flat)
    flat.set_output_dir(str(tmp_path))
    told = []
    flat.stands_changed.connect(lambda: told.append(1))
    for name in (*IN_2D, "picture"):
        assert flat.can(name), name
        told.clear()
        flat.do(name)
        assert told
    assert list(tmp_path.rglob("*.png"))
    assert set(flat.bar.buttons) | set(flat.sides.buttons) == {*IN_2D, "picture", "background"}


def test_sides_are_words_that_show_what_is_on(flat):
    cuboid(flat)
    buttons = flat.sides.buttons
    assert [button.text() for button in buttons.values()] == [
        "Right", "Top", "Left", "Bottom", "Flip"]
    assert all(button.isChecked() for button in buttons.values())
    buttons["side_top"].click()
    assert [name for name in buttons if buttons[name].isChecked()] == ["side_top", "flip_sides"]
    buttons["side_top"].click()
    buttons["flip_sides"].click()
    assert [name for name in buttons if not buttons[name].isChecked()] == ["flip_sides"]


def test_a_picture_has_no_sides(flat, tmp_path):
    Image.new("RGB", (300, 200), "red").save(tmp_path / "slice.png")
    flat.load_image(str(tmp_path / "slice.png"))
    assert flat.sides.isHidden() and flat.why_not("side_top") == "Only a cuboid has sides"
    flat.do("actual")
    assert flat.shown_scale() == 1 and flat._percent.text() == "100 %"
    flat.do("zoom_in")
    assert flat.shown_scale() > 1 and not flat.is_on("actual")
    before = QPointF(flat._offset)
    QTest.keyClick(flat._canvas, Qt.Key_Left)
    assert flat._offset != before
    QTest.keyClick(flat._canvas, Qt.Key_F)
    assert flat.is_on("fit") and flat.bar.buttons["fit"].isChecked()


# -- room for the words ------------------------------------------------------------------


@pytest.mark.parametrize("code", ["en", "es"])
def test_nothing_is_cut_off_in_a_small_window(code):
    done = subprocess.run(
        [sys.executable, "-B", "-c", _RUN.format(root=str(ROOT), code=code)],
        capture_output=True, text=True, timeout=180, cwd=ROOT,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, check=False)
    assert done.returncode == 0, done.stderr[-3000:]
    said = json.loads(done.stdout.strip().splitlines()[-1])
    assert said["cut"] == {}
    assert said["widest"] <= 1100 and said["sideways"] == []


def report():
    """Every state of the two views in a small window; prints what has too little room."""
    from processing.visible_parts import CHOICES, Show
    from tests.test_fits import cut_off
    from ui.preview import preview_3d
    preview_3d.QtInteractor = FakeInteractor
    app = QApplication([])
    app.setStyleSheet((ROOT / "resources/styles/theme.qss").read_text(encoding="utf-8"))
    view, flat, found, sideways, widest = preview_3d.Preview3D(), SlicePreview(), {}, [], 0
    size = 1100, 654                                        # what 1100 × 750 leaves of a window

    def look(name):
        nonlocal widest
        for _ in range(5):
            app.processEvents()
        if texts := cut_off(view):
            found[name] = texts
        widest = max(widest, view.minimumSizeHint().width())
        column = view.column
        if column.widget().width() > column.viewport().width():
            sideways.append(name)

    faces = {name: np.full((90, 160, 3), 200, np.uint8)
             for name in ("front", "back", "left", "right", "top", "bottom")}
    view.begin_scene("a")
    view.display_cuboid(faces, {"width": 160, "height": 90, "depth": 160})
    view.resize(*size)
    view.show()
    column = view.column
    column.about.set_open(True)
    look("about")
    column.about.set_open(False)
    column.show_kind("orthogonal")
    look("orthogonal")
    folder = tempfile.mkdtemp()
    for index in range(200):
        Image.new("RGB", (32, 24), (index, 60, 90)).save(f"{folder}/frame_{index:06d}.png")
    view.begin_scene("b")
    show_fill(view, folder, {"width": 32, "height": 24, "depth": 200}, count=19)
    look("fill")
    for what in CHOICES:
        column.visible.set_value(Show.of(what))
        look(f"visible: {what}")
    for index in range(column.blend.count()):
        column.blend.blockSignals(True)
        column.blend.setCurrentIndex(index)
        column.blend.blockSignals(False)
        look(f"blend {index}")
    for section in column.tools:
        section.setVisible(True)
        look(section.title.text())
    view.scan_panel.setVisible(True)
    view.moves_panel.setVisible(True)
    look("strips")
    flat.resize(*size)
    cuboid(flat)
    flat.show()
    for _ in range(5):
        app.processEvents()
    if texts := cut_off(flat):
        found["2D"] = texts
    widest = max(widest, flat.minimumSizeHint().width())
    print(json.dumps({"cut": found, "widest": widest, "sideways": sideways}))
    sys.stdout.flush()
    os._exit(0)
