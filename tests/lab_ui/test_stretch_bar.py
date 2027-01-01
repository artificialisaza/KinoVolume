"""Moving between the whole film and a part of it."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.lab_ui.conftest import with_shots
from ui.lab.film_view import Tools
from ui.lab.stretch_bar import StretchBar
from ui.lab.timeline import GUTTER, Timeline


@pytest.fixture
def bar(session):
    with_shots(session)
    rows = Timeline(session, Tools())
    made = StretchBar(session, rows)
    yield made
    made.close()
    rows.close()


@pytest.fixture
def timeline(session):
    made = Timeline(session, Tools())
    made.resize(GUTTER + 480, 200)          # 4 pixels a frame in the overview
    yield made
    made.close()


def write(field, text):
    field.setText(text)
    field.setModified(True)
    field.editingFinished.emit()


def test_to_a_shot_and_back_and_there_again(session, bar):
    assert bar.whole.isChecked() and not bar.whole.isEnabled()
    session.go_to(40)
    bar.shot.click()
    assert session.window == (30, 60)
    assert not bar.whole.isChecked() and bar.long.text() == "1.2 s"
    bar.whole.click()
    assert session.window == (0, 120) and bar.whole.isChecked()
    session.cursor.set(100)
    bar.whole.click()
    assert session.window == (30, 60) and session.cursor.frame == 30


def test_each_film_has_its_own_part(session, bar, film_files):
    session.set_window(30, 60)
    first = session.source_id
    second = session.add_film(film_files[1])
    second = getattr(second, "id", second) or next(
        entry for entry in session.project.sources if entry != first)
    session.show_film(second)
    assert session.fragment is None
    session.show_film(first)
    session.toggle_whole()
    assert session.window == (30, 60)


def test_marks_and_what_is_chosen(session, bar):
    assert not bar.marked.isEnabled() and not bar.chosen.isEnabled()
    session.set_marks((10, 50))
    bar.marked.click()
    assert session.window == (10, 50)
    shots = session.project.in_source("shots", session.source_id)
    session.select(shots[1].id, shots[2].id)
    bar.chosen.click()
    assert session.window == (30, 90)


def test_the_next_stretch_is_as_long(session, bar):
    session.set_window(0, 50)
    assert not bar.back.isEnabled()
    bar.on.click()
    assert session.window == (50, 100)
    bar.on.click()
    assert session.window == (70, 120) and not bar.on.isEnabled()


def test_typed_times(session, bar):
    write(bar.start, "2")
    assert session.window == (50, 120)
    write(bar.end, "0:00:04")
    assert session.window == (50, 100)
    write(bar.start, "4.4")                 # after the end: the stretch moves there
    assert session.window == (70, 120)
    for text in ("nonsense", "99:00"):
        write(bar.end, text)
        assert session.window == (70, 120) and bar.end.text() == "0:00:04.800"
    assert len(session.notes) >= 2


def test_leaving_a_field_changes_nothing(session, bar):
    session.set_window(33, 77)
    bar.start.editingFinished.emit()
    assert session.window == (33, 77)


def test_the_edges_of_the_box_in_the_overview(session, timeline):
    y = timeline.rows()[1].top + 10

    def drag(first, last, held=Qt.NoModifier):
        QTest.mousePress(timeline, Qt.LeftButton, held, QPoint(GUTTER + first * 4, y))
        QTest.mouseMove(timeline, QPoint(GUTTER + last * 4, y))
        QTest.mouseRelease(timeline, Qt.LeftButton, held, QPoint(GUTTER + last * 4, y))
    drag(120, 80)
    assert session.window == (0, 80)
    drag(0, 20)
    assert session.window == (20, 80)
    drag(20, 95)                            # past the other edge: it stays open
    assert session.window == (72, 80)
    session.set_window(20, 60)
    drag(40, 70)
    assert session.window == (50, 90)       # the box itself is moved
    drag(10, 45, Qt.ShiftModifier)
    assert session.window == (10, 45)
