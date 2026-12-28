"""The Lab as a whole: projects, keys, panels and what comes from the other views."""

import json
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lab import store
from lab.model import Category, Group, Member, Track
from lab.results import volume_values
from tests.conftest import run_interface, wait
from tests.lab_ui.conftest import settle, with_shots


@pytest.fixture
def make(monkeypatch):
    """Creates workspaces and closes them.  Questions fail the test unless answered."""
    from ui.lab.workspace import LabWorkspace
    made = []

    def create(width=1440, height=900):
        lab = LabWorkspace()
        made.append(lab)
        lab.answers = []
        lab.ask_about_changes = lambda: lab.answers.pop(0)
        lab.resize(width, height)
        lab.show()
        lab.activateWindow()
        run_interface(0.05)
        return lab
    yield create
    for lab in made:
        lab.shut()
        lab.close()
        lab.deleteLater()
    run_interface(0.05)


@pytest.fixture
def lab(make, film_files):
    lab = make()
    lab.session.add_film(film_files[0])
    run_interface(0.05)
    return lab


def press(lab, key, held=Qt.NoModifier, view=None):
    view = view or lab.page.picture
    view.setFocus()
    QTest.keyClick(view, key, held)


# -- results ------------------------------------------------------------------------------


def test_the_stretch_of_a_result_ends_after_its_last_layer():
    values = volume_values({"result_mode": "Cuboid", "source_start": 10, "source_step": 3,
                            "frames_processed": 4, "output_dir": "/x"})
    assert (values["start"], values["end"], values["skip"]) == (10, 20, 3)
    sampled = volume_values({"result_mode": "Rings", "sampling": {
        "start": 5, "end": 24, "skip": 1, "reversed": True}})
    assert (sampled["start"], sampled["end"], sampled["reversed"]) == (5, 25, True)
    assert volume_values({"image_path": "x.png"}) is None
    assert volume_values(None) is None


def test_a_result_brings_its_film_and_volume_once(make, film_files):
    lab = make()
    result = {"result_mode": "Cuboid", "source_start": 20, "source_step": 1,
              "frames_processed": 40}
    lab.bring(result, film_files[0])
    session = lab.session
    assert [volume.start for volume in session.project.volumes.values()] == [20]
    assert session.window == (20, 60) and session.cursor.frame == 20
    session.set_window(0, 120)
    lab.bring(result, film_files[0])
    assert session.window == (0, 120), "coming back changes nothing"
    session.undo()
    assert not session.project.sources and not session.project.volumes


def test_another_film_is_only_added_when_wanted(lab, film_files):
    lab.bring(None, film_files[1])
    assert len(lab.session.project.sources) == 1
    assert "second.mp4" in lab.notice.words.text()
    lab.notice.buttons[0].click()
    assert len(lab.session.project.sources) == 2


def test_a_film_that_is_missing_can_be_shown(make, film_files, monkeypatch):
    lab = make()
    monkeypatch.setattr("ui.lab.workspace.ask_for_video", lambda *_: (film_files[0], True))
    lab.bring({"result_mode": "Rings", "source_video": {"filename": "gone.mp4"},
               "sampling": {"start": 0, "end": 9, "skip": 1}})
    assert "gone.mp4" in lab.notice.words.text()
    lab.notice.buttons[0].click()
    assert [volume.end for volume in lab.session.project.volumes.values()] == [10]


# -- keys -----------------------------------------------------------------------------------


def test_letters_take_tools_and_escape_goes_back(lab):
    press(lab, Qt.Key_L)
    assert lab.page.tools.current.key == "L"
    press(lab, Qt.Key_Escape)
    assert lab.page.tools.current.name == "select"


def test_marks_cut_and_undo_by_keyboard(lab):
    session = lab.session
    with_shots(session)
    session.go_to(10)
    press(lab, Qt.Key_I)
    session.go_to(19)
    press(lab, Qt.Key_O)
    assert session.marks == (10, 20)
    session.go_to(15)
    press(lab, Qt.Key_C)
    assert 15 in session.cut_frames()
    press(lab, Qt.Key_Z, Qt.ControlModifier)
    assert 15 not in session.cut_frames()
    press(lab, Qt.Key_I, Qt.ShiftModifier)
    assert session.cursor.frame == 10


def test_words_and_groups_have_keys(lab):
    session = lab.session
    shots = with_shots(session)
    word = Category(name="Street", key="1")
    track = Track(name="Place", categories=(word.id,))
    group = Group(name="Walls", key="W")
    session.history.add(word, track, group, text="Words")
    session.track_id = track.id
    session.select(shots[0].id)
    press(lab, Qt.Key_1)
    assert len(session.project.in_source("annotations", session.source_id)) == 1
    session.select(shots[1].id)
    press(lab, Qt.Key_W, Qt.ShiftModifier)
    assert [member.ref for member in session.project.groups[group.id].members] == [shots[1].id]


def test_arrows_move_the_crosshair_of_the_view_with_the_keyboard(lab):
    cursor = lab.session.cursor
    frame, x = cursor.frame, cursor.x
    press(lab, Qt.Key_Right)
    assert (cursor.frame, cursor.x) == (frame, x + 1)
    press(lab, Qt.Key_Right, Qt.ShiftModifier, view=lab.page.timeline)
    assert (cursor.frame, cursor.x) == (frame + 10, x + 1)


def test_no_key_fails_without_a_film(make):
    lab = make()
    for page in range(3):
        lab.show_page(page)
        for key in (*range(Qt.Key_A, Qt.Key_Z + 1), Qt.Key_1, Qt.Key_Space, Qt.Key_Left,
                    Qt.Key_Down, Qt.Key_Delete, Qt.Key_Return, Qt.Key_Escape, Qt.Key_Plus,
                    Qt.Key_Minus, Qt.Key_BracketLeft, Qt.Key_Comma):
            view = (lab.page.picture, lab.strips.canvas, lab.sections.canvas)[page]
            if key != Qt.Key_G:         # asks for a name
                press(lab, Qt.Key(key), view=view)
    lab.analyse()
    lab.find_shots()
    assert "film" in lab._words.text()


def test_f_fills_and_goes_back(lab):
    lab.page.side.setFocus()
    press(lab, Qt.Key_F, view=lab.page.side)
    assert lab.page.side.isVisible() and not lab.page.picture.isVisible()
    press(lab, Qt.Key_F, view=lab.page.side)
    assert lab.page.picture.isVisible()


# -- projects -------------------------------------------------------------------------------


def test_reopening_puts_the_views_back(make, lab, film_files, tmp_path):
    session = lab.session
    session.add_film(film_files[1])
    first = next(iter(session.project.sources))
    session.show_film(first)
    shots = with_shots(session)
    group = Group(name="Walls", members=(Member("shot", first, ref=shots[1].id),))
    session.history.add(group, text="Group")
    session.set_window(20, 90)
    session.set_marks((30, 50))
    session.select(shots[1].id)
    session.set_highlight([group.id])
    session.cursor.set(33, 12, 13)
    lab.page.timeline.show_curves(["contrast"])
    lab._panels["left"][0].setChecked(False)
    lab.page.show_view("top")
    path = str(tmp_path / "work.kvlab")
    assert lab._save_to(path) and not session.has_changes()
    assert "*" not in lab.title.text()

    other = make()
    assert other.open(path)
    seen = other.session
    assert (seen.source_id, seen.window, seen.marks) == (first, (20, 90), (30, 50))
    assert seen.selection == (shots[1].id,) and seen.highlight == {group.id}
    assert (seen.cursor.frame, seen.cursor.x, seen.cursor.y) == (33, 12, 13)
    assert other.page.timeline.features == ["contrast"]
    assert not other._left.isVisible() and other.page.top.isVisible()
    assert not other.page.picture.isVisible()
    assert not seen.has_changes(), "opening isn't a change"
    from utils.settings import load_setting
    assert load_setting("lab_recent", []) == [path]


@pytest.mark.parametrize("view_state", [
    [], {"window": "x", "selection": 5, "panels": 3, "splitters": {"across": ["a"]}},
    {"film": 3, "page": 99, "right": -4, "cursor": [1], "marks": [9, 2], "tables": {"tab": 77}},
])
def test_a_damaged_view_state_still_opens(make, lab, tmp_path, view_state):
    path = tmp_path / "work.kvlab"
    assert lab._save_to(str(path))
    document = json.loads(path.read_text())
    document["view_state"] = view_state
    path.write_text(json.dumps(document))
    other = make()
    assert other.open(str(path)) and other.session.source is not None


def test_leaving_asks_about_changes(lab, tmp_path):
    lab.answers = ["stay"]
    lab.new()
    assert lab.session.project.sources, "still there"
    lab.save_as = lambda: False
    lab.answers = ["save"]
    assert not lab.may_leave(), "saving was cancelled"
    lab.answers = ["discard"]
    lab.new()
    assert not lab.session.project.sources and not lab.answers


def test_unsaved_work_comes_back_after_a_crash(make, lab):
    session = lab.session
    assert session._autosave.write(session.project, None)
    other = make()
    assert other.notice.isVisible()
    other.notice.buttons[0].click()
    assert len(other.session.project.sources) == 1 and other.session.has_changes()
    assert len(store.recoverable()) == 1, "kept until it is saved"
    other.answers = ["discard"]
    assert other.may_leave()


def test_a_newer_autosave_of_a_file_is_offered(make, lab, tmp_path):
    path = str(tmp_path / "work.kvlab")
    lab._save_to(path)
    with_shots(lab.session)
    assert lab.session._autosave.write(lab.session.project, path)
    newer = store.autosave_path(None, path)
    os.utime(newer, (os.path.getmtime(path) + 9,) * 2)
    other = make()
    other.ask_newer = lambda _: True
    assert other.open(path)
    assert len(other.session.project.shots) == 4 and other.session.has_changes()
    assert other.session.path == path
    third = make()
    third.ask_newer = lambda _: False
    assert third.open(path)
    assert not third.session.project.shots and not os.path.exists(newer)


# -- panels, pages, work ----------------------------------------------------------------------


def test_a_narrow_window_shows_one_view_and_a_drawer(lab):
    lab.resize(1000, 700)
    run_interface(0.05)
    assert lab.page.picture.isVisible() and not lab.page.side.isVisible()
    assert not lab._right.isVisible()
    lab._panels["right"][0].setChecked(True)
    run_interface(0.05)
    assert lab._right.isVisible() and lab._right.geometry().right() == lab.width() - 1
    lab.resize(1440, 900)
    run_interface(0.05)
    assert lab.page.side.isVisible() and lab._across.indexOf(lab._right) == 2


def test_analysing_finds_the_cuts(lab):
    seen = []
    lab.cuts_changed.connect(lambda: seen.append(1))
    lab.analyse()
    settle(lab.session)
    wait(lambda: len(lab.session.project.shots) == 4)
    assert lab.session.cut_frames() == (0, 30, 60, 90) or lab.session.cut_frames() == (30, 60, 90)
    assert seen


def test_opening_a_shot_shows_the_time_around_it(lab):
    shots = with_shots(lab.session)
    lab.show_page(2)
    lab.open_item(shots[2].id)
    assert lab.pages.currentIndex() == 0 and lab.session.window == (45, 105)
    lab.open_item("no such thing")


def test_everything_can_be_reached_and_has_a_name(lab):
    from PySide6.QtWidgets import QAbstractButton, QComboBox
    nameless = [widget for widget in lab.findChildren(QAbstractButton) + lab.findChildren(QComboBox)
                if widget.isVisible() and not (widget.accessibleName() or widget.toolTip()
                                               or getattr(widget, "text", str)())]
    assert not [widget for widget in nameless
                if not widget.objectName().startswith("qt_")]
    assert QApplication.focusWidget() is not None
