"""Words on marked stretches, dragged words, and sections that are pulled with the mouse."""

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest

from lab import coding
from lab.model import Annotation
from tests.lab_ui.conftest import with_shots
from ui.lab import actions
from ui.lab.film_view import Tools
from ui.lab.on_volume import WORD
from ui.lab.side_panel import TrackList
from ui.lab.timeline import GUTTER, Timeline


@pytest.fixture
def words(session):
    session.its_shots = with_shots(session)
    track = coding.add_track(session.history, "size")
    session.track_id = track.id
    session.near = coding.add_category(session.history, track.id, "Close", key="1")
    session.far = coding.add_category(session.history, track.id, "Wide", key="2")
    session.track = track.id
    return session


@pytest.fixture
def timeline(words):
    tools = Tools()
    tools.set_snapping(False)
    made = Timeline(words, tools)
    made.resize(GUTTER + 480, 240)          # 4 pixels a frame
    yield made
    made.close()


def sections(session):
    names = {session.near.id: "Close", session.far.id: "Wide", "": ""}
    return [(item.start, item.end, names[item.category])
            for item in session.project.in_source("annotations", session.source_id)]


def spot(timeline, frame, kind="track"):
    row = next(row for row in timeline.rows() if row.kind == kind)
    return QPoint(GUTTER + frame * 4, row.top + row.height // 2)


def drag(timeline, first, last, kind="track", held=Qt.NoModifier):
    QTest.mousePress(timeline, Qt.LeftButton, held, spot(timeline, first, kind))
    for frame in (first + (last - first) // 2, last):
        QTest.mouseMove(timeline, spot(timeline, frame, kind))
    QTest.mouseRelease(timeline, Qt.LeftButton, held, spot(timeline, last, kind))


def drop(timeline, word, frame, kind="track"):
    data = QMimeData()
    data.setData(WORD, word.id.encode())
    place = QPointF(spot(timeline, frame, kind))
    move = QDragMoveEvent(place.toPoint(), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
    timeline.dragMoveEvent(move)
    ghost = timeline.ghost and (timeline.ghost[0], timeline.ghost[1][1:])
    timeline.grab()                         # with the word that is being dragged
    timeline.dropEvent(QDropEvent(place, Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier))
    assert timeline.ghost is None
    return ghost and ghost[1]


class TestTheNewestCounts:
    def test_marks_after_choosing(self, words):
        words.select(words.its_shots[0].id)
        words.set_marks((20, 75))
        assert words.goal() == ("marks", (20, 75))
        actions.code(words, words.near.id)
        assert sections(words) == [(20, 75, "Close")]
        assert words.selected_members() == [coding.span_member(words.source_id, 20, 75)]

    def test_choosing_after_marks(self, words):
        words.set_marks((20, 75))
        words.select(words.its_shots[0].id)
        actions.code(words, words.near.id)
        assert sections(words) == [(0, 30, "Close")]
        words.select()
        assert words.goal()[0] == "marks"

    def test_the_same_thing_again_makes_it_the_newest(self, words):
        words.select(words.its_shots[1].id)
        words.set_marks((20, 75))
        words.select(words.its_shots[1].id)
        assert words.goal()[0] == "chosen"
        words.set_marks((20, 75))
        assert words.goal()[0] == "marks"

    def test_the_panel_says_it(self, words):
        panel = TrackList(words, Tools())
        assert panel.goal.text().endswith("shot 1, the one at the current frame")
        words.set_marks((25, 75))
        assert "marked stretch, 0:00:01.0 to 0:00:03.0 (2.0 s)" in panel.goal.text()
        words.select(words.its_shots[2].id)
        assert panel.goal.text().endswith("the chosen shot 3")
        words.select(*(shot.id for shot in words.its_shots))
        assert panel.goal.text().endswith("4 chosen shots")
        panel.close()


class TestDroppingAWord:
    def test_between_the_marks(self, words, timeline):
        words.set_marks((20, 75))
        assert drop(timeline, words.near, 40) == (20, 75)
        assert sections(words) == [(20, 75, "Close")]
        assert len(words.selection) == 1

    def test_on_a_shot(self, words, timeline):
        drop(timeline, words.far, 40, "shots")
        assert sections(words) == [(30, 60, "Wide")]

    def test_on_a_section_it_changes_the_word(self, words, timeline):
        drop(timeline, words.far, 40, "shots")
        drop(timeline, words.near, 45)
        assert sections(words) == [(30, 60, "Close")]

    def test_in_free_room_it_touches_no_other(self, words, timeline):
        drop(timeline, words.far, 40, "shots")
        assert drop(timeline, words.near, 28) == (20, 30)
        assert sections(words) == [(20, 30, "Close"), (30, 60, "Wide")]
        words.history.undo()
        assert sections(words) == [(30, 60, "Wide")]

    def test_not_on_the_names_of_the_rows(self, words, timeline):
        assert drop(timeline, words.near, -10) is None
        assert sections(words) == []


class TestPulling:
    def test_an_edge_without_choosing_first(self, words, timeline):
        words.history.add(Annotation(source=words.source_id, track=words.track, start=30, end=60,
                                     category=words.near.id), text="A section")
        drag(timeline, 59, 80)
        assert sections(words)[0][:2] == (30, 81) or sections(words)[0][:2] == (30, 80)
        words.select()
        drag(timeline, 30, 10)
        assert sections(words)[0][0] == 10

    def test_a_cut_stays_where_it_is(self, words, timeline):
        drag(timeline, 30, 40, "shots")
        assert [shot.start for shot in words.project.in_source("shots", words.source_id)] == [
            0, 30, 60, 90]

    def test_dragging_over_an_empty_track_marks(self, words, timeline):
        drag(timeline, 70, 20)
        assert words.marks == (20, 70) and words.goal()[0] == "marks"
        QTest.mouseClick(timeline, Qt.LeftButton, pos=spot(timeline, 100))
        assert words.marks == (20, 70) and words.cursor.frame == 100

    def test_the_ruler_scrubs_and_marks_with_shift(self, words, timeline):
        drag(timeline, 10, 50, "ruler")
        assert words.marks is None and words.cursor.frame == 50
        drag(timeline, 10, 50, "ruler", Qt.ShiftModifier)
        assert words.marks == (10, 50)
        drag(timeline, 50, 90, "ruler")             # the end of the marks
        assert words.marks == (10, 90)
        drag(timeline, 10, 100, "ruler")            # over the other end
        assert words.marks == (90, 100)


def test_only_words_can_be_dragged(words):
    panel = TrackList(words, Tools())
    track = panel.tree.topLevelItem(0)
    assert panel.tree.mimeData([track]) is None
    assert bytes(panel.tree.mimeData([track.child(0)]).data(WORD)).decode() == words.near.id
    panel.close()
