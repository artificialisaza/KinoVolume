"""The page Sections: which films, one at a time, marks and words in the volumes, saving."""

import cv2
import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDropEvent, QImage
from PySide6.QtTest import QTest

from lab import coding
from lab.model import Measurement
from tests.conftest import wait
from tests.lab_ui.conftest import with_shots
from ui.lab import figure, figure_dialog
from ui.lab.choices import CHOSEN, FILMS, MARKED, SHOTS
from ui.lab.figure_dialog import EACH, ONE, SHEET
from ui.lab.on_volume import WORD
from ui.lab.sections_view import SectionsView


@pytest.fixture
def films(session, film_files):
    """Two films, the first in four shots, with two words in a track."""
    session.first = session.source_id
    session.shots_there = with_shots(session)
    session.second = session.add_film(film_files[1])
    session.track = coding.add_track(session.history, "Scale")
    session.near = coding.add_category(session.history, session.track.id, "Close")
    session.far = coding.add_category(session.history, session.track.id, "Wide")
    session.show_film(session.first)
    return session


@pytest.fixture
def view(films):
    view = SectionsView(films)
    view.resize(900, 700)
    view.show()
    view.canvas.grab()
    yield view
    view.close_reader()
    view.close()
    view.deleteLater()


def read(view):
    view.canvas.grab()
    wait(lambda: not view.loader.is_reading())
    view.canvas.grab()


def middle_of(canvas, index, frame):
    """A place on the film in a cell, at this frame, on a side one sees."""
    drawing = canvas._drawn[index]
    axis, at, part = next(plane for plane in drawing.planes if plane[0] == "x")
    return drawing.block.place(frame + 0.5, at, part.center().y())


def drop(canvas, word, place):
    data = QMimeData()
    data.setData(WORD, word.id.encode())
    canvas.dropEvent(QDropEvent(QPointF(place), Qt.CopyAction, data, Qt.LeftButton,
                                Qt.NoModifier))


class TestWhichFilms:
    def test_one_whole_film_alone(self, films, view):
        view.show_key(FILMS)
        assert [section.source for section in view.canvas.sections] == [films.first, films.second]
        view.films.only(films.second)
        assert [section.source for section in view.canvas.sections] == [films.second]
        assert view.films.text() == films.project.sources[films.second].title
        view.films.leave_out(())
        assert len(view.canvas.sections) == 2 and view.films.text() == "All films"

    def test_the_ticks_do_the_same(self, films, view):
        view.show_key(SHOTS)
        view.films.list.item(0).setCheckState(Qt.Unchecked)
        assert view.canvas.sections == [] and view.films.takes(films.second)

    def test_from_all_shots_to_the_chosen_ones(self, films, view):
        view.show_key(SHOTS)
        films.select(films.shots_there[1].id, films.shots_there[3].id)
        view.show_key(CHOSEN)
        assert [section.start for section in view.canvas.sections] == [30, 90]
        films.select(films.shots_there[3].id)       # as a click on it does
        assert len(view.canvas.sections) == 2
        view.films.leave_out((films.first,))
        assert view.canvas.sections == []
        view.films.leave_out(())
        assert len(view.canvas.sections) == 2

    def test_the_same_word_in_all_films(self, films, view):
        for source, start in ((films.first, 10), (films.second, 5)):
            coding.code_spans(films.history, films.track.id, [(source, start, start + 20)],
                              films.near.id)
        view.show_key(films.near.id)
        assert [section.span for section in view.canvas.sections] == [
            (films.first, 10, 30), (films.second, 5, 25)]
        view.show_key(films.track.id)
        assert len(view.canvas.sections) == 2

    def test_the_marked_stretch_follows(self, films, view):
        view.show_key(MARKED)
        assert view.canvas.sections == []
        films.set_marks((20, 80))
        assert view.canvas.sections[0].span == (films.first, 20, 80)
        films.set_marks((20, 60))
        assert view.canvas.sections[0].end == 60

    def test_all_is_kept(self, films, view):
        view.show_key(SHOTS)
        view.films.only(films.first)
        view.single.setChecked(True)
        state = view.state()
        view.films.leave_out(())
        view.single.setChecked(False)
        view.show_key(FILMS)
        view.restore(state)
        assert view.canvas.key == SHOTS and view.canvas.single
        assert view.films.without == {films.second}


class TestOneAtATime:
    def test_going_through_the_shots(self, films, view):
        view.show_key(SHOTS)
        view.single.setChecked(True)
        view.canvas.grab()
        assert view.canvas.shown() == [0] and view.count.text() == "1 / 4"
        assert len(view.loader._wanted) == 1
        assert view.loader._wanted[0].volume.window.layers == 30
        view.next.click()
        assert films.selection == (films.shots_there[1].id,) and view.count.text() == "2 / 4"
        QTest.keyClick(view.canvas, Qt.Key_Right)
        assert view.canvas.at == 2 and films.cursor.frame == 60
        view.back.click()
        assert view.canvas.shown() == [1]
        view.single.setChecked(False)
        assert view.canvas.shown() == [0, 1, 2, 3] and view.canvas.current() == 1

    def test_it_fills_the_page(self, films, view):
        view.show_key(SHOTS)
        small = view.canvas.cell(0).width()
        view.single.setChecked(True)
        assert view.canvas.cell(0).width() == view.canvas.width() > small


class TestMarksInTheVolumes:
    def test_a_section_is_drawn_and_can_be_hidden(self, films, view):
        made, = coding.code_spans(films.history, films.track.id, [(films.first, 35, 50)],
                                  films.near.id)
        view.show_key(SHOTS)
        read(view)
        targets = [[item for item, _ in view.canvas._drawn[index].targets] for index in range(4)]
        assert targets == [[], [made.id], [], []]
        view.canvas.tools.hide({films.near.id})
        view.canvas.grab()
        assert view.canvas._drawn[1].targets == []

    def test_a_click_takes_the_mark(self, films, view):
        made, = coding.code_spans(films.history, films.track.id, [(films.first, 35, 50)],
                                  films.near.id)
        view.show_key(SHOTS)
        read(view)
        _, points = view.canvas._drawn[1].targets[0]
        QTest.mouseClick(view.canvas, Qt.LeftButton, Qt.NoModifier,
                         QPoint(*map(round, (points[1] + points[2]) / 2)))
        assert films.selection == (made.id,)

    def test_a_click_in_the_film_goes_there(self, films, view):
        view.show_key(SHOTS)
        read(view)
        QTest.mouseClick(view.canvas, Qt.LeftButton, Qt.NoModifier,
                         middle_of(view.canvas, 2, 75).toPoint())
        assert abs(films.cursor.frame - 75) <= 1
        assert films.selection == (films.shots_there[2].id,)

    def test_marks_are_only_in_their_film(self, films, view):
        films.set_marks((5, 15))
        view.show_key(FILMS)
        assert view.canvas.scene(0).marks == (5, 15) and view.canvas.scene(1).marks is None


class TestMarkingAndWords:
    def test_dragging_marks_a_stretch(self, films, view):
        view.show_key(FILMS)
        read(view)
        first, last = (middle_of(view.canvas, 0, frame).toPoint() for frame in (20, 90))
        angle = view.canvas.camera.yaw
        view.marking.setChecked(True)
        QTest.mousePress(view.canvas, Qt.LeftButton, Qt.NoModifier, first)
        QTest.mouseMove(view.canvas, last)
        QTest.mouseRelease(view.canvas, Qt.LeftButton, Qt.NoModifier, last)
        start, end = films.marks
        assert abs(start - 20) <= 1 and abs(end - 91) <= 1
        assert view.canvas.camera.yaw == angle

    def test_without_the_switch_it_turns(self, films, view):
        view.show_key(FILMS)
        read(view)
        first, last = (middle_of(view.canvas, 0, frame).toPoint() for frame in (20, 90))
        angle = view.canvas.camera.yaw
        QTest.mousePress(view.canvas, Qt.LeftButton, Qt.NoModifier, first)
        QTest.mouseMove(view.canvas, last)
        QTest.mouseRelease(view.canvas, Qt.LeftButton, Qt.NoModifier, last)
        assert films.marks is None and view.canvas.camera.yaw != angle

    def test_a_word_goes_on_the_whole_section(self, films, view):
        view.show_key(SHOTS)
        read(view)
        drop(view.canvas, films.near, middle_of(view.canvas, 1, 40))
        made = list(films.project.annotations.values())
        assert [(item.start, item.end, item.category) for item in made] == [
            (30, 60, films.near.id)]

    def test_or_on_the_marks_in_it(self, films, view):
        films.set_marks((10, 50))
        view.show_key(FILMS)
        read(view)
        drop(view.canvas, films.far, middle_of(view.canvas, 0, 30))
        assert [(item.start, item.end) for item in films.project.annotations.values()] == [
            (10, 50)]

    def test_a_word_on_a_film_that_is_not_open(self, films, view):
        films.set_marks((0, 60))
        view.show_key(FILMS)
        read(view)
        drop(view.canvas, films.near, middle_of(view.canvas, 1, 30))
        item, = films.project.annotations.values()
        assert (item.source, item.start, item.end) == (films.second, 0, 60)
        assert films.source_id == films.second and films.selection == (item.id,)


class TestSaving:
    @pytest.fixture
    def dialog(self, films, view, tmp_path, monkeypatch):
        monkeypatch.setattr(figure_dialog, "save_setting", lambda *_: None)
        coding.code_spans(films.history, films.track.id, [(films.first, 35, 50)], films.near.id)
        films.history.add(Measurement(source=films.first, kind="time_span",
                                      geometry={"start": 62, "end": 80}))
        view.show_key(SHOTS)
        read(view)
        dialog = view.figure_dialog(view)
        dialog.paths = []
        dialog.saved = lambda title, paths: dialog.paths.extend(paths)
        dialog.failed = lambda title, error: pytest.fail(str(error))
        yield dialog
        dialog.close()
        dialog.deleteLater()

    def test_side_by_side_offers_the_sheet(self, view, dialog):
        assert dialog.is_sheet() and len(dialog.sheet().views) == 4
        view.single.setChecked(True)
        assert not view.figure_dialog(view).is_sheet()

    def test_a_second_is_equally_long_everywhere(self, dialog):
        sheet = dialog.sheet().settled()
        lengths = []
        for view in sheet.views:
            start, end = view.scene.span
            block = view.block()
            along = block.place(end, 0, 0) - block.place(start, 0, 0)
            lengths.append(along.manhattanLength() / (end - start))
        assert lengths == pytest.approx([lengths[0]] * 4)

    def test_a_sheet_as_a_picture(self, films, dialog, tmp_path):
        dialog.columns.setValue(2)
        dialog.times.setCurrentIndex(0)
        dialog.save(str(tmp_path))
        wait(lambda: not films.exports.is_busy(), 20)
        path, = dialog.paths
        plan = figure.plan_sheet(dialog.sheet().settled())
        image = QImage(path)
        assert plan.columns == 2
        assert (image.width(), image.height()) == figure.sheet_pixels(plan, dialog.scale())
        assert image.text("Description").count("first.mp4") == 4

    def test_nothing_of_a_cell_is_cut(self, dialog):
        sheet = dialog.sheet().settled()
        plan = figure.plan_sheet(sheet)
        for view in sheet.views:
            assert plan.cell.contains(view.outline().box)

    def test_each_in_a_file(self, films, dialog, tmp_path):
        dialog.which.setCurrentIndex(dialog.which.findData(EACH))
        dialog.times.setCurrentIndex(0)
        dialog.save(str(tmp_path))
        wait(lambda: not films.exports.is_busy(), 20)
        assert len(set(dialog.paths)) == 4 and len(list(tmp_path.glob("*.png"))) == 4

    def test_only_the_one_in_hand(self, films, dialog, tmp_path):
        dialog.which.setCurrentIndex(dialog.which.findData(ONE))
        dialog.times.setCurrentIndex(0)
        dialog.save(str(tmp_path))
        wait(lambda: not films.exports.is_busy(), 20)
        assert len(dialog.paths) == 1

    def test_a_sheet_as_a_video(self, films, dialog, tmp_path):
        dialog.kinds.setCurrentIndex(1)
        dialog.length.setValue(0.5)
        dialog._draw()
        dialog.save(str(tmp_path))
        wait(lambda: not films.exports.is_busy(), 30)
        path, = dialog.paths
        film = cv2.VideoCapture(path)
        assert film.get(cv2.CAP_PROP_FRAME_COUNT) == round(0.5 * dialog.rate.currentData())
        film.release()

    def test_the_shorter_ones_wait_at_their_end(self, films, view):
        view.show_key(FILMS)
        read(view)
        dialog = view.figure_dialog(view)
        assert dialog.which.currentData() == SHEET
        move = figure.Move(length=4.0, fps=25)
        last = dialog.sheet().at(move, move.count - 1)
        half = dialog.sheet().at(move, (move.count - 1) // 2)
        assert [each.scene.place[0] for each in last.views] == [119, 59]
        # 4.8 s and 6 s: after half of the longer one
        assert half.views[0].scene.place[0] == pytest.approx(74, abs=2)
        dialog.close()
