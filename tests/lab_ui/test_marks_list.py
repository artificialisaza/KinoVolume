"""The list of everything that can be drawn on a film."""

import pytest
from PySide6.QtCore import Qt

from lab import coding
from lab.model import Annotation, Measurement
from ui.lab.film_view import Tools
from ui.lab.marks_list import MarksButton, MarksList, marks_of
from ui.lab.slices import SliceService
from ui.lab.timeline import Timeline
from ui.lab.volume_drawing import EVERYTHING, measured
from ui.lab.volume_view import VolumeView


@pytest.fixture
def coded(session):
    """A track with two words and a section without one, a group and two measurements."""
    track = coding.add_track(session.history, "size")
    near = coding.add_category(session.history, track.id, "Close")
    far = coding.add_category(session.history, track.id, "Wide")
    session.history.add(
        *[Annotation(source=session.source_id, track=track.id, category=word, start=start,
                     end=start + 10) for word, start in ((near.id, 0), (far.id, 20), ("", 40))],
        Measurement(source=session.source_id, kind="time_span",
                    geometry={"start": 5, "end": 30}),
        Measurement(source=session.source_id, kind="point",
                    geometry={"frame": 20, "x": 10, "y": 10}), text="Marks")
    group = coding.add_theme(session.history, "Walking",
                             [coding.span_member(session.source_id, 60, 80)])
    session.coded = track, near, far, group
    return session


def entry(marks, item_id):
    return next(found for found in marks._entries() if found.data(0, Qt.UserRole) == item_id)


def test_it_has_all_there_is(coded):
    track, near, far, group = coded.coded
    marks = marks_of(coded.project, [coded.source_id])
    (found, name, _, words), = marks["Tracks and words"]
    assert (found, name) == (track.id, "size")
    assert [word[0] for word in words] == [near.id, far.id, coding.no_word(track.id)]
    assert [entry[0] for entry in marks["Groups"]] == [group.id]
    assert [entry[1] for entry in marks["Measurements"]] == ["Time spans", "Points"]


def test_hiding_a_word_hides_it_everywhere(coded):
    track, near, far, _group = coded.coded
    tools = Tools()
    timeline, button = Timeline(coded, tools), MarksButton(coded, tools)
    button.renew()
    entry(button.list, near.id).setCheckState(0, Qt.Unchecked)
    assert tools.hidden == {near.id}
    row = next(row for row in timeline.rows() if row.id == track.id)
    assert [item.category for item in row.items] == [far.id, ""]
    assert "hidden" in button.text()
    button.list.show_all()
    assert not tools.hidden and button.text() == "Marks"


def test_a_kind_of_measurement_ticks_all_of_its_items(coded):
    marks = MarksList()
    marks.fill(marks_of(coded.project, [coded.source_id]))
    entry(marks, "kind:point").setCheckState(0, Qt.Unchecked)
    point = next(item for item in coded.project.measurements.values() if item.kind == "point")
    assert marks.hidden() == {point.id}
    entry(marks, point.id).setCheckState(0, Qt.Checked)
    assert entry(marks, "kind:point").checkState(0) == Qt.Checked


def test_what_another_film_hides_stays_hidden(coded):
    marks = MarksList()
    marks.fill(marks_of(coded.project, [coded.source_id]), EVERYTHING, frozenset(["elsewhere"]))
    marks.hide_all()
    marks.show_all()
    assert marks.hidden() == {"elsewhere"}


@pytest.fixture
def view(coded):
    service = SliceService()
    made = VolumeView(coded, Tools(), service)
    made.canvas.resize(640, 380)
    yield made
    made.close()
    assert service.close()


def drawn(canvas):
    return measured(canvas.scene(), canvas.block())


def test_the_volume_draws_what_is_ticked(coded, view):
    _track, near, _far, group = coded.coded

    def starts():
        return {coded.project.find(item).start for item, _ in drawn(view.canvas).targets}
    view.canvas.tools.show(EVERYTHING - {"measurements"}, [near.id, group.id])
    assert starts() == {20, 40}
    coded.select(next(item.id for item in coded.project.annotations.values()
                      if item.start == 40))
    view.canvas.tools.show(EVERYTHING, [], True)
    assert starts() == {40}


@pytest.mark.parametrize("name", ["Front (x, y)", "Angle"])
def test_fit_shows_everything_as_large_as_it_can(view, name):
    canvas = view.canvas
    canvas.camera.view(name)
    canvas.camera.zoom, canvas.camera.shift = 5.0, (300.0, 40.0)
    canvas.fit()
    box = drawn(canvas).box
    assert canvas.rect().contains(box.toAlignedRect())
    assert box.width() > 500 or box.height() > 300
