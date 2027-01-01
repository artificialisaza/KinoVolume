"""The window that shows where subtitles would come, and where they are seen afterwards."""

import pytest
from PySide6.QtWidgets import QMessageBox, QPushButton

from lab import coding
from tests.conftest import run_interface, wait
from tests.lab_ui.test_workspace import lab, make  # noqa: F401

SRT = "1\n00:00:01,000 --> 00:00:02,000\nGood evening\n\n2\n00:00:03,000 --> 00:00:04,000\nRain\n"


@pytest.fixture
def file(tmp_path):
    path = tmp_path / "second.es.srt"
    path.write_text(SRT, encoding="utf-8")
    return str(path)


@pytest.fixture
def two(lab, film_files):  # noqa: F811
    first = lab.session.source_id
    lab.session.add_film(film_files[1])
    lab.session.show_film(first)
    return lab


def test_the_film_and_the_language_come_from_the_name(two, file):
    two.import_files([file])
    dialog = two.dialog
    assert dialog.film.currentText() == "second.mp4" and dialog.name.text() == "Subtitles es"
    assert dialog.preview.rowCount() == 2
    assert dialog.preview.item(0, 2).text() == "Good evening"
    assert dialog.words.text() == "2 subtitles, from 0:00:01 to 0:00:04 of 0:00:06."
    dialog.accept()
    assert two.dialog is None and two.session.source.title == "second.mp4"
    assert [(item.start, item.end, item.label) for item in two.session.project.in_source(
        "annotations", two.session.source_id)] == [(10, 20, "Good evening"), (30, 40, "Rain")]
    two.import_files([file])
    assert not two.dialog.take.isEnabled() and "same" in two.dialog.words.text()


def test_they_are_moved_until_they_fit(two, file):
    two.import_files([file])
    dialog, session = two.dialog, two.session
    dialog._show(1, 0)                                  # a click shows its frame
    assert session.source.title == "second.mp4" and session.cursor.frame == 30
    session.go_to(15)
    next(entry for entry in dialog.findChildren(QPushButton)
         if entry.text() == "First One Here").click()
    assert dialog.shift.value() == pytest.approx(0.5)
    assert dialog.preview.item(0, 0).text().startswith("0:00:01.5")
    dialog.shift.setValue(100)
    assert not dialog.take.isEnabled() and "inside the film" in dialog.words.text()
    assert dialog.preview.rowCount() == 0
    dialog.shift.setValue(3)                            # the second one is partly outside
    assert dialog.take.isEnabled()
    dialog.shift.setValue(4)
    assert dialog.problems.isVisibleTo(dialog) and "outside" in dialog.problems.toPlainText()


def test_a_track_needs_a_name(two, file):
    two.import_files([file])
    two.dialog.name.setText(" ")
    assert not two.dialog.take.isEnabled()
    two.dialog.accept()                                 # Return in the field does nothing
    assert not two.session.project.tracks


def test_what_cant_be_read_is_said(lab, make, file, tmp_path, monkeypatch):  # noqa: F811
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _, title, text: said.append(text))
    lab.import_files([file, file])
    empty = tmp_path / "empty.vtt"
    empty.write_text("WEBVTT\n")
    lab.import_files([str(empty)])
    make().import_files([file])                         # a project without a film
    assert ["one file at a time" in said[0], "empty.vtt has no" in said[1],
            "Add the film first" in said[2]] == [True] * 3
    assert lab.dialog is None


def test_they_are_seen_in_the_picture_and_the_table(lab, file):  # noqa: F811
    lab.import_files([file])
    lab.dialog.accept()
    session, view = lab.session, lab.page.picture
    wait(lambda: view.grab() is not None)

    def lower_part():
        run_interface(0.1)
        picture = view.grab().toImage().convertToFormat(view.grab().toImage().Format.Format_RGB32)
        height = picture.height()
        return picture.copy(0, height * 3 // 4, picture.width(), height // 4)
    session.go_to(30)
    said = lower_part()
    (track,) = session.project.tracks.values()
    session.history.delete(*[item.id for item in session.project.annotations.values()])
    assert lower_part() != said
    session.undo()
    assert lower_part() == said
    assert track.tags == (coding.SUBTITLES,)
    table = lab.tables.current()
    wait(lambda: not table._timer.isActive() and not table._old)
    shown = [name for index, name in enumerate(table.model.columns)
             if not table.view.isColumnHidden(index)]
    assert "label" in shown and "category" in shown     # that one can be filled in
    assert "origin" not in shown and "measure" not in shown
