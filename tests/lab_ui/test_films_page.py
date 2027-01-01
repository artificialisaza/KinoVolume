"""The page Films: topics in all films, bands between them, the table, zoom, words."""

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDropEvent, QWheelEvent
from PySide6.QtTest import QTest

from lab import coding, topics
from lab.model import Annotation, Measurement
from tests.lab_ui.conftest import with_shots
from ui.lab.on_volume import WORD
from ui.lab.strips import StripsView, _NAMES


@pytest.fixture
def films(session, film_files):
    """"Close" twice in the first film and once in the second, "Wide" only in the first."""
    session.first = session.source_id
    session.shots_there = with_shots(session)
    session.second = session.add_film(film_files[1])
    session.track = coding.add_track(session.history, "Scale")
    session.near = coding.add_category(session.history, session.track.id, "Close")
    session.far = coding.add_category(session.history, session.track.id, "Wide")
    session.history.add(*[
        Annotation(source=source, track=session.track.id, category=word.id, start=start,
                   end=start + 10)
        for source, word, start in ((session.first, session.near, 20),
                                    (session.first, session.near, 60),
                                    (session.first, session.far, 90),
                                    (session.second, session.near, 5))], text="Words")
    session.show_film(session.first)
    return session


@pytest.fixture
def view(films):
    view = StripsView(films)
    view.resize(1000, 700)
    view.show()
    view.canvas.grab()
    yield view
    view.close()
    view.deleteLater()


def place(canvas, topic, source_id, number=0):
    areas = [area for area, entry, section in canvas._areas()
             if entry.id == topic and section.source == source_id]
    return areas[number].center()


def test_a_word_has_its_colour_in_both_films_and_a_band(films, view):
    canvas = view.canvas
    names = {topic.name: topic for topic in canvas.topics}
    assert names["Close"].color == films.near.color
    (topic, above, below), = canvas.bands()
    assert topic.name == "Close" and above.bottom() < below.top()
    view.how.setCurrentIndex(view.how.findData(topics.EVERY))
    assert len(canvas.bands()) == 2
    view.how.setCurrentIndex(2)
    assert not canvas.bands()


def test_a_row_brings_its_topic_into_focus_and_the_canvas_the_row(films, view):
    names = [topic.name for topic in view.canvas.topics]
    view.table.selectRow(names.index("Wide"))
    assert view.canvas.focus == view.canvas.topics[names.index("Wide")].id
    assert not view.canvas.bands() and view.all.isEnabled()
    close = view.canvas.topics[names.index("Close")].id
    QTest.mouseClick(view.canvas, Qt.LeftButton, Qt.NoModifier,
                     place(view.canvas, close, films.second).toPoint())
    assert view.table.selectionModel().selectedRows()[0].row() == names.index("Close")
    assert films.source_id == films.second and films.cursor.frame == 5
    view.all.click()
    assert view.canvas.focus == "" and not view.table.selectedItems()


def test_the_table_counts(films, view):
    row = [topic.name for topic in view.canvas.topics].index("Close")

    def texts(measure):
        view.measure.setCurrentIndex(view.measure.findData(measure))
        return [view.table.item(row, column).text() for column in (1, 2)]
    assert texts("count") == ["2", "1"]
    assert texts("share") == ["16.7 %", "16.7 %"]
    assert [text.split()[0] for text in texts("mean")] == ["0.4000", "1.000"]


def test_labels_and_tracks_can_be_shown_alone(films, view):
    films.history.add(Measurement(source=films.second, kind="time_span", label="wide",
                                  geometry={"start": 20, "end": 30}), text="Note")
    wide = next(topic for topic in view.canvas.topics if topic.name == "Wide")
    assert wide.sources() == [films.first, films.second]
    view.what.setCurrentIndex(view.what.findData(topics.LABELS))
    view.what.activated.emit(view.what.currentIndex())
    assert [topic.name for topic in view.canvas.topics] == ["wide"]
    view.what.setCurrentIndex(view.what.findData(films.track.id))
    view.what.activated.emit(view.what.currentIndex())
    assert [topic.id for topic in view.canvas.topics] == [films.near.id, films.far.id]


def test_zooming_keeps_what_is_under_the_pointer(films, view):
    canvas, source = view.canvas, films.source
    at = place(canvas, next(t.id for t in canvas.topics if t.name == "Wide"), films.first)
    frame = canvas._frame_at(source, at)
    canvas.wheelEvent(QWheelEvent(at, canvas.mapToGlobal(at), QPoint(), QPoint(0, 600),
                                  Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False))
    assert canvas.zoom > 2 and canvas._frame_at(source, at) == pytest.approx(frame, abs=1)
    assert view.whole.isEnabled()
    canvas.grab()
    canvas.move_by(1e9)
    canvas.grab()                               # the short film is out of sight: no error
    canvas.move_by(-1e9)
    assert canvas.left == 0
    view.whole.click()
    assert canvas.zoom == 1 and not view.whole.isEnabled()


def test_zoom_to_a_topic(films, view):
    topic = next(topic for topic in view.canvas.topics if topic.name == "Wide")
    view.canvas.look_at(topic.id)
    view.near.click()
    area, = [area for area, entry, _ in view.canvas._areas() if entry.id == topic.id]
    assert view.canvas.zoom > 1
    assert area.left() >= _NAMES - 1 and area.right() <= view.canvas.width()


def test_lined_up_films_share_the_first_section(films, view):
    close = next(topic for topic in view.canvas.topics if topic.name == "Close")
    view.canvas.look_at(close.id)
    view.lined.click()
    view.canvas.grab()
    left = [next(area.left() for area, topic, section in view.canvas._areas()
                 if topic.id == close.id and section.source == source)
            for source in (films.first, films.second)]
    assert left[0] == pytest.approx(left[1])
    view.lined.click()
    assert view.canvas._shift(films.source) == 0


def test_dragging_marks_a_stretch(films, view):
    canvas = view.canvas
    row = next(y for source, y in canvas._rows() if source.id == films.first) + 5
    begin = canvas._origin(films.source)
    scale = canvas._scale(films.source)
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, QPoint(round(begin + 30 * scale), row))
    for frame in (40, 80):
        QTest.mouseMove(canvas, QPoint(round(begin + frame * scale), row))
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, QPoint(round(begin + 80 * scale), row))
    assert films.marks == pytest.approx((30, 81), abs=1)


def test_a_word_is_dropped_on_the_other_film(films, view):
    canvas = view.canvas
    other = films.project.sources[films.second]
    y = next(y for source, y in canvas._rows() if source.id == other.id) + 5
    at = QPointF(canvas._origin(other) + 40 * canvas._scale(other), y)
    data = QMimeData()
    data.setData(WORD, films.far.id.encode())
    canvas.dropEvent(QDropEvent(at, Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier))
    new = [item for item in films.project.in_source("annotations", films.second)
           if item.category == films.far.id]
    assert len(new) == 1 and new[0].start <= 40 < new[0].end


def test_state_is_kept(films, view):
    view.scale.setCurrentIndex(1)
    view.measure.setCurrentIndex(2)
    state = view.state()
    other = StripsView(films)
    other.restore(state)
    assert other.canvas.in_percent and other.table.measure == "share"
    other.canvas.grab()
    other.deleteLater()


def test_nothing_to_show(session):
    view = StripsView(session)
    view.canvas.grab()
    assert not view.chart.isEnabled() and "compare" in view.words.text()
    view.deleteLater()
