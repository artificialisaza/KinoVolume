import os

import pytest

from lab import coding, measure, store
from lab.model import Annotation, Measurement
from lab.units import seconds
from models.video_source import VideoSource
from tests.lab_ui.conftest import settle, with_shots
from ui.lab.cursor import LabCursor
from ui.lab.session import LabSession


def frames_of(path, first, last):
    with VideoSource(path) as video:
        return list(video.get_frame_range(first, last))


class TestCursor:
    def test_stays_in_the_film_and_tells_once(self):
        cursor, moves = LabCursor(), []
        cursor.set_film(100, (64, 48))
        cursor.moved.connect(lambda: moves.append((cursor.frame, cursor.x, cursor.y)))
        assert cursor.set(500, -3, 47.9) and moves == [(99, 0, 47)]
        assert not cursor.set(99) and len(moves) == 1

    def test_a_view_that_answers_changes_nothing(self):
        cursor = LabCursor()
        cursor.set_film(100, (64, 48))
        cursor.moved.connect(lambda: cursor.set(cursor.frame + 1))
        cursor.set(10)
        assert cursor.frame == 10


class TestFilms:
    def test_same_film_is_added_once(self, session, film_files):
        first = session.source_id
        assert session.add_film(film_files[0]) == first and len(session.project.sources) == 1
        second = session.add_film(film_files[1])
        assert session.source_id == second and session.window == (0, 60)
        assert session.file_of(second) == film_files[1]

    def test_undo_of_adding_shows_another_film(self, session, film_files):
        first = session.source_id
        session.add_film(film_files[1])
        session.undo()
        assert session.source_id == first
        session.undo()
        assert session.source is None and session.source_id == ""

    def test_a_file_that_is_no_film(self, session, tmp_path):
        path = tmp_path / "x.mp4"
        path.write_text("no")
        assert session.add_film(str(path)) == "" and session.notes

    def test_volume_is_noted_once(self, session):
        values = dict(mode="Cuboid", start=0, end=100, skip=2)
        first = session.add_volume(session.source_id, **values)
        assert session.add_volume(session.source_id, **values) is first
        assert len(session.project.volumes) == 1


class TestFiles:
    def test_save_and_open(self, session, tmp_path):
        session.view_state = lambda: {"tab": "shots"}
        with_shots(session)
        assert session.has_changes()
        path = str(tmp_path / "p.kvlab")
        assert session.save(path) and not session.has_changes()
        other = LabSession()
        assert other.open(path)
        assert other.project.view_state == {"tab": "shots"}
        assert other.file_of(other.source_id) and len(other.project.shots) == 4
        assert not other.has_changes() and other.title() == "p"
        other.close()

    def test_a_wrong_file_leaves_the_project(self, session, tmp_path):
        path = tmp_path / "p.kvlab"
        path.write_text("{}")
        before = session.project
        assert not session.open(str(path)) and session.project is before and session.notes

    def test_recovered_project_is_unsaved(self, session, tmp_path):
        path = str(tmp_path / "p.kvlab")
        session.save(path)
        other = LabSession()
        assert other.recover(path, path) and other.has_changes()
        other.save()
        assert not other.has_changes()
        other.close()


class TestWindow:
    def test_stays_in_the_film(self, session):
        session.set_window(-50, 10)
        assert session.window == (0, 60)
        session.set_window(100, 200)
        assert session.window == (20, 120)
        session.set_window(50, 51)
        assert session.window == (50, 58)

    def test_follows_the_cursor(self, session):
        session.set_window(0, 30)
        session.go_to(90)
        assert session.cursor.frame == 90 and session.window == (80, 110)

    def test_marks_are_half_open(self, session):
        session.cursor.set(10)
        session.mark("in")
        assert session.marks == (10, 120)
        session.cursor.set(19)
        session.mark("out")
        assert session.marks == (10, 20)

    def test_time_for_a_box(self, session):
        session.set_window(5, 100)
        assert session.time_for_box() == (5, 100)
        with_shots(session)
        session.cursor.set(35)
        assert session.time_for_box() == (30, 60)
        session.set_marks((32, 40))
        assert session.time_for_box() == (32, 40)


class TestMeasuring:
    def test_values_are_those_of_the_lab(self, session, film_files):
        span = session.measure("time_span", {"start": 10, "end": 35})
        expected = measure.time_span(10, 35, session.source.fps, 120)
        assert (span.value, span.unit, span.uncertainty) == (
            expected.value, expected.unit, expected.uncertainty)
        region = session.measure("region", {"frame": 7, "x": 3, "y": 4, "width": 20, "height": 9})
        (_, picture), = frames_of(film_files[0], 7, 7)
        assert region.value == measure.region(picture, 3, 4, 20, 9).value
        assert session.selection == (region.id,)

    def test_a_box_is_measured_in_the_background(self, session, film_files):
        shape = {"start": 20, "end": 50, "x": 3, "y": 4, "width": 20, "height": 9}
        box = session.measure("box", shape)
        assert box.value is None
        settle(session)
        box = session.project.find(box.id)
        rows = measure.region_through_time(frames_of(film_files[0], 20, 49), 3, 4, 20, 9)
        assert box.value == measure.summary(*rows, "box/1").value
        assert len(session.curve_of(box)[0]) == 30

    def test_undo_brings_the_value_back(self, session):
        box = session.measure("box", {"start": 0, "end": 9, "x": 0, "y": 0, "width": 9,
                                      "height": 9})
        settle(session)
        value = session.project.find(box.id).value
        session.reshape(box.id, {"start": 30, "end": 60, "x": 0, "y": 0, "width": 9,
                                 "height": 9})
        assert session.project.find(box.id).value is None
        settle(session)
        assert session.project.find(box.id).value != value
        session.undo()
        assert session.project.find(box.id).value == value
        session.redo()
        assert session.project.find(box.id).value not in (None, value)

    def test_refining_a_time(self, session):
        span = session.measure("time_span", {"start": 10, "end": 35, "step": 5})
        rough = session.project.find(span.id).uncertainty
        session.refine(span.id)
        assert session.project.find(span.id).uncertainty == pytest.approx(rough / 5)

    def test_without_the_film(self, session):
        session._paths[session.source_id] = None
        session._close_readers()
        point = session.measure("point", {"frame": 3, "x": 1, "y": 1})
        assert point.value is None          # blank, not zero


class TestSpans:
    def test_sections_stop_at_their_neighbours(self, session):
        track = coding.add_track(session.history, "Scale")
        first, second = (Annotation(source=session.source_id, track=track.id, start=start,
                                    end=start + 20) for start in (0, 40))
        session.history.add(first, second)
        session.move_span(first.id, 0, 90)
        assert session.project.find(first.id).end == 40

    def test_moving_the_end_of_a_shot_moves_the_cut(self, session):
        first, second, *_ = with_shots(session)
        session.move_span(first.id, 0, 25)
        assert session.project.find(second.id).start == 25
        session.undo()
        assert session.project.find(second.id).start == 30

    def test_what_a_key_applies_to(self, session):
        shots = with_shots(session)
        session.cursor.set(65)
        assert session.selected_spans() == [(session.source_id, 60, 90)]
        session.set_marks((3, 9))
        assert session.selected_spans() == [(session.source_id, 3, 9)]
        session.select(shots[0].id, shots[1].id)
        assert len(session.selected_spans()) == 2
        assert [member.ref for member in session.selected_members()] == [
            shots[0].id, shots[1].id]

    def test_choosing_goes_there(self, session, film_files):
        slope = session.measure("motion_slope", {"axis": "x", "at": 50,
                                                 "points": [[70, 10], [80, 30]]})
        first = session.source_id
        session.add_film(film_files[1])
        session.select(slope.id, go=True)
        assert session.source_id == first
        assert (session.cursor.frame, session.cursor.y) == (70, 50)

    def test_deleted_items_are_no_longer_chosen(self, session):
        span = session.measure("time_span", {"start": 1, "end": 5})
        session.history.delete(span.id)
        assert session.selection == ()


class TestAnalysis:
    def test_finds_the_cuts(self, session, film_files):
        told = []
        session.shots_changed.connect(lambda: told.append(session.cut_frames()))
        session.analyse(session.source_id, then=lambda: session.find_shots(session.source_id))
        settle(session)
        assert session.cut_frames() == (30, 60, 90) and told[-1] == (30, 60, 90)
        assert session.features().done.all()
        assert set(session.series()) == {session.source_id}
        cuts = session.known_cuts()
        assert cuts.frames == (30, 60, 90) and cuts.stretches == ((0, 120),)

    def test_closing_stops_it(self, film_files):
        session = LabSession()
        session.add_film(film_files[0])
        session.analyse(session.source_id, motion=True)
        session.close()
        assert not session.is_analysing()


def test_autosave_can_be_recovered(session):
    session.history.set_project("title", "Kept")
    session._autosave.write(session.project)
    found = store.recoverable()[0]
    other = LabSession()
    assert other.recover(found) and other.title() == "Kept"
    other.close()
    session.discard()
    assert not os.path.exists(found)
