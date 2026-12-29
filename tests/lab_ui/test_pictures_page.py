"""The page Pictures: what is shown, in which order, choosing many, words, saving."""

import csv

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QPointF, Qt
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest

from export.comparison_sheet import Sheet
from lab import LabError, coding, pictures
from tests.conftest import wait
from tests.lab_ui.conftest import with_shots
from ui.lab import picture_files
from ui.lab.choices import CHOSEN, FILMS, MARKED, SHOTS
from ui.lab.on_volume import WORD
from ui.lab.pictures_dialog import EACH
from ui.lab.pictures_view import OWN_SCALE, PicturesView


@pytest.fixture
def films(session, film_files):
    """Two films, the first in four shots, with a word in a track."""
    session.first = session.source_id
    session.shots_there = with_shots(session)
    session.second = session.add_film(film_files[1])
    session.track = coding.add_track(session.history, "Scale")
    session.near = coding.add_category(session.history, session.track.id, "Close")
    session.show_film(session.first)
    return session


@pytest.fixture
def view(films):
    view = PicturesView(films)
    view.resize(900, 700)
    view.show()
    view.show_key(SHOTS)
    ready(view)
    yield view
    view.close_reader()
    view.close()
    view.deleteLater()


def ready(view):
    view.canvas.grab()
    wait(lambda: not view.loader.is_working())
    view.canvas.grab()


def spans(view):
    return [cell.section.span for cell in view.canvas.cells]


def names(view):
    return [cell.name for cell in view.canvas.cells]


def pixel(view, index):
    """The colour in the middle of the upper left quarter of a picture."""
    box, image = view.canvas.cell(index), view.canvas.grab().toImage()
    ratio = image.devicePixelRatio()
    color = image.pixelColor(int((box.x() + box.width() / 4) * ratio),
                             int((box.y() + box.height() / 4) * ratio))
    return color.red(), color.green(), color.blue()


def click(view, index, held=Qt.NoModifier):
    QTest.mouseClick(view.canvas, Qt.LeftButton, held, view.canvas.cell(index).center().toPoint())


def known(films, name, values):
    """Give the shots of the first film a measure, as if it had been analysed."""
    light = np.concatenate([np.full(30, value) for value in values])
    films.series = lambda: {films.first: {name: light}}
    films.features_changed.emit()


class TestWhatIsShown:
    def test_shots_with_their_numbers(self, films, view):
        assert view.what.currentData() == SHOTS
        assert spans(view) == [(films.first, start, start + 30) for start in (0, 30, 60, 90)]
        assert names(view) == ["Shot 1", "Shot 2", "Shot 3", "Shot 4"]
        assert view.count.text() == "4 pictures"

    def test_each_is_a_picture_of_its_shot(self, films, view):
        shades = [max(pixel(view, index)) for index in range(4)]
        assert np.abs(np.subtract(shades, (40, 200, 90, 240))).max() < 12

    def test_whole_films_say_which(self, films, view):
        view.show_key(FILMS)
        assert names(view) == ["first", "second"]
        view.films.only(films.second)
        assert names(view) == ["second"]
        view.films.leave_out((films.first, films.second))
        ready(view)
        assert view.canvas.cells == [] and not view.loader.is_working()

    def test_the_marked_stretch_follows(self, films, view):
        view.show_key(MARKED)
        films.set_marks((20, 80))
        assert spans(view) == [(films.first, 20, 80)]

    def test_what_is_chosen_stays_when_one_is_clicked(self, films, view):
        films.select(films.shots_there[1].id, films.shots_there[3].id)
        view.show_key(CHOSEN)
        assert len(spans(view)) == 2
        click(view, 1)
        assert len(films.selection) == 1 and len(spans(view)) == 2
        view.films.leave_out((films.first,))
        assert spans(view) == []
        view.films.leave_out(())
        assert len(spans(view)) == 2

    def test_all_kinds_can_be_made(self, films, view):
        for kind in pictures.KINDS:
            view.kind.setCurrentIndex(view.kind.findData(kind))
            ready(view)
            for index in range(4):
                tried, made = view.loader.made(view.canvas.wanted(index))
                assert tried and made.kind == kind

    def test_movement_has_one_scale_or_each_its_own(self, films, view):
        view.kind.setCurrentIndex(view.kind.findData(pictures.MOVEMENT))
        ready(view)
        wait(lambda: view.canvas._strongest)
        assert view.canvas.has_scale() and view.bar.isVisible()
        assert view.canvas.scale_end() > 0.05
        view.scale.setCurrentIndex(view.scale.findData(OWN_SCALE))
        view.grab()
        assert not view.canvas.has_scale() and not view.bar.isVisible()

    def test_a_film_that_isnt_there(self, films, view):
        films._paths[films.first] = None
        view.canvas.renew()
        view.grab()
        assert view.canvas.wanted(0) is None and view.dialog(view) is None

    def test_only_what_is_near_is_made(self, films, view):
        cells = view.canvas.cells
        view.canvas.cells = cells * 200
        view.canvas._lay_out()
        view.canvas.grab()
        assert len(view.canvas._places) < 100

    def test_all_is_kept(self, films, view):
        view.kind.setCurrentIndex(view.kind.findData(pictures.AVERAGE))
        view.sort.setCurrentIndex(view.sort.findData(pictures.LENGTH))
        view.falling.setChecked(True)
        view.size.setValue(300)
        view.show_key(FILMS)
        view.films.only(films.second)
        state = view.state()
        view.films.leave_out(())
        for box in (view.kind, view.sort):
            box.setCurrentIndex(0)
        view.falling.setChecked(False)
        view.size.setValue(150)
        view.show_key(SHOTS)
        view.restore(state)
        assert view.state() == state
        assert names(view) == ["second"] and view.canvas.kind == pictures.AVERAGE
        view.restore({"kind": "?", "size": 5, "what": "?", "without": 3})


class TestTheOrder:
    def test_by_a_measure_with_its_value(self, films, view):
        known(films, "brightness", (0.4, 0.1, 0.9, 0.2))
        view.sort.setCurrentIndex(view.sort.findData("brightness"))
        view._on_sort()
        assert names(view) == ["Shot 2", "Shot 4", "Shot 1", "Shot 3"]
        assert view.canvas.cells[0].value == "0.100"
        view.falling.setChecked(True)
        assert names(view)[0] == "Shot 3"

    def test_a_measure_that_goes_away(self, films, view):
        known(films, "brightness", (0.4, 0.1, 0.9, 0.2))
        view.sort.setCurrentIndex(view.sort.findData("brightness"))
        view._on_sort()
        films.series = dict
        films.features_changed.emit()
        assert view.canvas.measure == pictures.TIME and names(view)[0] == "Shot 1"

    def test_by_word(self, films, view):
        coding.code_spans(films.history, films.track.id, [(films.first, 60, 90)], films.near.id)
        view.sort.setCurrentIndex(view.sort.findData(pictures.NAME))
        view._on_sort()
        assert names(view)[0] == "Shot 3"


class TestWords:
    def test_what_applies_to_half_of_it_is_shown(self, films, view):
        coding.code_spans(films.history, films.track.id, [(films.first, 14, 74)], films.near.id)
        assert [bool(cell.colors) for cell in view.canvas.cells] == [True, True, False, False]
        assert view.canvas.cells[0].colors == ((films.near.color, "Close"),)

    def test_many_get_a_word_at_once(self, films, view):
        click(view, 0)
        click(view, 2, Qt.ShiftModifier)
        assert [item.start for item in films.selected()] == [0, 30, 60]
        assert view.count.text() == "3 chosen of 4 pictures"
        click(view, 1, Qt.ControlModifier)
        assert [item.start for item in films.selected()] == [0, 60]
        data = QMimeData()
        data.setData(WORD, films.near.id.encode())
        view.canvas.dropEvent(QDropEvent(
            QPointF(view.canvas.cell(2).center()), Qt.CopyAction, data, Qt.LeftButton,
            Qt.NoModifier))
        assert sorted(item.start for item in films.project.annotations.values()) == [0, 60]
        assert len(films.selection) == 2        # so that a second word can follow

    def test_on_one_that_isnt_chosen(self, films, view):
        click(view, 0)
        data = QMimeData()
        data.setData(WORD, films.near.id.encode())
        view.canvas.dropEvent(QDropEvent(
            QPointF(view.canvas.cell(3).center()), Qt.CopyAction, data, Qt.LeftButton,
            Qt.NoModifier))
        item, = films.project.annotations.values()
        assert (item.start, item.end) == (90, 120)

    def test_all_and_none(self, films, view):
        QTest.keyClick(view.canvas, Qt.Key_A, Qt.ControlModifier)
        assert len(films.selection) == 4
        QTest.mouseClick(view.canvas, Qt.LeftButton, Qt.NoModifier,
                         view.canvas.rect().bottomRight())
        assert not films.selection


class TestMouseAndKeys:
    def test_a_click_goes_to_the_film(self, films, view):
        click(view, 2)
        assert films.selection == (films.shots_there[2].id,) and films.cursor.frame == 60

    def test_a_double_click_opens(self, films, view):
        opened = []
        view.opened.connect(opened.append)
        QTest.mouseDClick(view.canvas, Qt.LeftButton, Qt.NoModifier,
                          view.canvas.cell(1).center().toPoint())
        assert [section.start for section in opened] == [30]

    def test_the_arrows(self, films, view):
        click(view, 0)
        QTest.keyClick(view.canvas, Qt.Key_Right)
        assert films.cursor.frame == 30
        QTest.keyClick(view.canvas, Qt.Key_Right, Qt.ShiftModifier)
        assert [item.start for item in films.selected()] == [30, 60]

    def test_beside_a_picture_there_is_nothing(self, films, view):
        canvas = view.canvas
        gap = canvas.cell(0).right() + 3, canvas.cell(0).center().y()
        assert canvas._index_at(QPointF(*gap)) is None
        for index in range(4):
            assert canvas._index_at(canvas.cell(index).center()) == index

    def test_larger_keeps_the_place_and_one_always_fits(self, films, view):
        view.canvas.cells = view.canvas.cells * 40
        view.canvas._lay_out()
        view.size.setValue(150)
        view.canvas._show(100)
        view.size.setValue(400)
        seen = view.canvas._visible()
        first = view.canvas._between(seen.top() + 1, seen.bottom())
        assert 60 < first.start < 110
        view.size.setValue(640)
        view.resize(900, 320)
        assert view.canvas.cell(0).height() <= view.area.viewport().height()

    def test_what_is_known_of_one(self, films, view):
        known(films, "brightness", (0.4, 0.1, 0.9, 0.2))
        lines = view.canvas.about(1)
        assert lines[0] == "Shot 2" and "frames 30 to 59" in lines[1]
        assert "Brightness: 0.100" in lines


class TestSaving:
    def test_a_sheet(self, films, view, tmp_path):
        view.kind.setCurrentIndex(view.kind.findData(pictures.MOVEMENT))
        dialog = view.dialog(view)
        assert dialog.heading.text() == "first.mp4: shots" and "4" in dialog.which.itemText(0)
        done = []
        dialog.saved = lambda title, paths: done.append(paths)
        dialog.failed = lambda title, error: done.append(error)
        dialog.save(str(tmp_path / "sheet.png"))
        wait(lambda: done)
        assert done == [[str(tmp_path / "sheet.png")]]
        with Image.open(tmp_path / "sheet.png") as image:
            assert image.width == 4000 and f"{image.width} × {image.height}" in dialog.words.text()

    def test_the_unit_is_said_once(self, films, view):
        known(films, "motion", (12.3456, 1, 2, 3))
        view.sort.setCurrentIndex(view.sort.findData("motion"))
        view.falling.setChecked(True)
        view._on_sort()
        dialog = view.dialog(view)
        assert dialog.note.text() == \
            "Still: the middle. Sorted by: movement (% of width/s), the largest first"
        assert dialog.parts()[0].details.startswith("12.3 % · 1.20 s · ")
        assert view.canvas.cells[0].value == "12.3 % of width/s"

    def test_each_with_a_table(self, films, view, tmp_path):
        coding.code_spans(films.history, films.track.id, [(films.first, 30, 60)], films.near.id)
        known(films, "brightness", (0.4, 0.1, 0.9, 0.2))
        films.select(films.shots_there[1].id, films.shots_there[2].id)
        view.kind.setCurrentIndex(view.kind.findData(pictures.AVERAGE))
        dialog = view.dialog(view)
        dialog.which.setCurrentIndex(1)
        dialog.how.button(EACH).setChecked(True)
        assert dialog.words.text().startswith("A folder with 2 pictures")
        done = []
        dialog.saved = lambda title, paths: done.extend(paths)
        for _ in range(2):
            dialog.save(str(tmp_path))
        wait(lambda: len(done) == 2)
        assert done[0] != done[1]               # nothing is written over
        folder = tmp_path / done[0]
        assert sorted(path.name for path in folder.iterdir()) == [
            "01 Shot 2.png", "02 Shot 3.png", "pictures.csv"]
        with open(folder / "pictures.csv", encoding="utf-8-sig", newline="") as file:
            first, second = csv.DictReader(file)
        assert (first["start_frame"], first["end_frame"], first["words"]) == ("30", "59", "Close")
        assert float(second["brightness"]) == pytest.approx(0.9)
        with Image.open(folder / "01 Shot 2.png") as image:
            assert image.size == (160, 90) and "frames 30 to 59" in image.info["Description"]

    def test_movement_as_files_has_one_scale(self, films, view, tmp_path):
        view.kind.setCurrentIndex(view.kind.findData(pictures.MOVEMENT))
        parts, _ = view.canvas.parts()
        folder = picture_files.save_each(parts, str(tmp_path), "All")
        with open(f"{folder}/pictures.csv", encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        assert len({row["scale_end"] for row in rows}) == 1
        assert all(float(row["strongest_change"]) > float(row["mean_change"]) for row in rows)

    def test_nothing_half_done_stays(self, films, view, tmp_path):
        folder = tmp_path / "there"
        folder.mkdir()
        parts, _ = view.canvas.parts()

        def stop(done, total):
            if done > 1:
                raise RuntimeError("stopped")
        with pytest.raises(RuntimeError):
            picture_files.save_each(parts, str(folder), "All", progress=stop)
        assert not list(folder.iterdir())

    def test_a_section_that_cant_be_read(self, films, view, tmp_path, monkeypatch):
        parts, _ = view.canvas.parts()
        monkeypatch.setattr(picture_files.VideoSource, "get_frame", lambda *_: None)
        with pytest.raises(LabError, match="Shot 1"):
            picture_files.save_sheet(parts, str(tmp_path / "a.png"), Sheet(()), 500)
        assert not list(tmp_path.glob("*.png*"))

    def test_too_large_a_sheet_cant_be_saved(self, films, view):
        dialog = view.dialog(view)
        dialog.columns.setValue(1)
        dialog.width_.setCurrentIndex(dialog.width_.count() - 1)
        assert "too large" in dialog.words.text()
        assert not dialog.buttons.buttons()[0].isEnabled()


def test_the_loader_ends_quickly_in_the_middle_of_work(films):
    view = PicturesView(films)
    view.resize(900, 700)
    view.show()
    view.show_key(FILMS)
    view.kind.setCurrentIndex(view.kind.findData(pictures.AVERAGE))
    view.canvas.grab()
    assert view.close_reader()
    view.close()
    view.deleteLater()
