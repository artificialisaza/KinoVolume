"""The windows that export and import, and the pages about the numbers."""

import json
import os

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QDialogButtonBox, QMessageBox

from lab import coding, methods, store, tables
from lab.model import Shot
from tests.conftest import run_interface, wait
from tests.lab_ui.conftest import settle, with_shots
from tests.lab_ui.test_workspace import make  # noqa: F401
from ui.lab.export_dialog import CHARTS, PACKAGE, TABLES


@pytest.fixture
def lab(make, film_files):  # noqa: F811
    lab = make()
    lab.session.add_film(film_files[0])
    with_shots(lab.session)
    run_interface(0.05)
    return lab


def export(lab, folder, kind, change=lambda dialog: None):
    """Open the dialog, change it, save, and return the paths that were made."""
    lab.export(kind)
    dialog = lab.dialog
    change(dialog)
    dialog.ask_for_folder = lambda: str(folder)
    done, before = [], dialog.saved
    dialog.saved = lambda title, paths: (before(title, paths), done.append(paths))
    dialog.failed = lambda title, error: pytest.fail(error)
    dialog.buttons.button(QDialogButtonBox.Save).click()
    wait(lambda: done)
    assert lab.dialog is None
    return done[0]


# -- charts and tables --------------------------------------------------------------------


def test_the_chart_that_is_shown_is_saved(lab, tmp_path):
    lab.show_page(3)
    lab.charts.set_option("title", "Tempo: Teil 1")
    lab.charts.export_wanted.emit()
    lab.dialog.reject()
    paths = export(lab, tmp_path, CHARTS)
    assert sorted(map(os.path.basename, paths)) == ["Tempo Teil 1.png", "Tempo Teil 1.svg"]
    with open(tmp_path / "Tempo Teil 1.svg", encoding="utf-8") as file:
        assert "Tempo: Teil 1" in file.read()
    assert "Saved 2 files" in lab.notice.words.text()


def test_all_kept_charts(lab, tmp_path):
    lab.show_page(3)
    for kind in ("shot_lengths", "lengths"):
        lab.charts.show_kind(kind)
        lab.charts.keep()

    def every(dialog):
        dialog.which.setCurrentIndex(1)
        dialog.formats["svg"].setChecked(False)
        dialog.dpi.setCurrentIndex(1)
    paths = export(lab, tmp_path, CHARTS, every)
    assert len(paths) == 2 and all(path.endswith(".png") for path in paths)
    from PySide6.QtGui import QImage
    assert abs(QImage(paths[0]).dotsPerMeterX() - 600 / 0.0254) < 2


def test_without_a_format_nothing_can_be_saved(lab):
    lab.export(CHARTS)
    save = lab.dialog.buttons.button(QDialogButtonBox.Save)
    for box in lab.dialog.formats.values():
        box.setChecked(False)
    assert not save.isEnabled()
    lab.dialog.show_kind(TABLES)
    assert save.isEnabled()
    lab.dialog.reject()


@pytest.mark.parametrize("ending", ["csv", "tsv", "json"])
def test_tables_and_the_matrix_as_it_is_set(lab, tmp_path, ending):
    lab.analyse()
    settle(lab.session)
    lab.tables.combine.setCurrentIndex(lab.tables.combine.findData("median"))
    lab.tables.scale.setCurrentIndex(lab.tables.scale.findData("0-1"))
    lab.tables.unit.setCurrentIndex(lab.tables.unit.findData(1))
    paths = export(lab, tmp_path, TABLES, lambda dialog: dialog.ending.setCurrentIndex(
        dialog.ending.findData(ending)))
    assert {os.path.basename(path) for path in paths} == {
        f"{name}.{ending}" for name in ("observations", "shots", "groups", "matrix", "codebook")}
    matrix = tables.read(str(tmp_path / f"matrix.{ending}"))
    assert len(matrix.rows) == 5                        # 120 frames at 25 per second
    name = next(name for name in matrix.columns if name.startswith("brightness"))
    values = [float(value) for value in matrix.column(name)]
    assert name != "brightness" and min(values) == 0 and max(values) == 1


def test_a_second_export_keeps_the_first(lab, tmp_path):
    first = export(lab, tmp_path, TABLES)
    second = export(lab, tmp_path, TABLES)
    assert not set(first) & set(second) and os.path.exists(tmp_path / "shots 2.csv")


def test_leaving_the_choice_of_a_folder_goes_back(lab):
    lab.export(TABLES)
    dialog = lab.dialog
    dialog.ask_for_folder = lambda: ""
    dialog.accept()
    assert lab.dialog is dialog and dialog.isVisible() and not lab.session.exports.is_busy()
    dialog.reject()


def test_without_a_film_there_is_nothing_to_export(make):  # noqa: F811
    lab = make()
    lab.export(TABLES)
    assert lab.dialog is None and "Add a film" in lab._words.text()


# -- the package ----------------------------------------------------------------------------


def test_the_package_opens_with_its_charts_and_panels(lab, make, tmp_path):  # noqa: F811
    lab.analyse()
    settle(lab.session)
    lab.show_page(3)
    lab.charts.show_kind("ribbon")
    lab.charts.keep()
    lab.charts.set_option("look", "dark")
    lab.tables.setCurrentIndex(3)
    lab.tables.heat.setChecked(True)
    folder, = export(lab, tmp_path, PACKAGE)
    assert os.path.isdir(folder)
    own = next(name for name in os.listdir(folder) if name.endswith(store.SUFFIX))
    other = make()
    assert other.open(os.path.join(folder, own))
    run_interface(0.3)
    assert other.pages.currentIndex() == 3 and other.tables.currentIndex() == 3
    assert other.tables.heat.isChecked()
    chart, = other.session.project.charts.values()
    assert other.charts.chart_id == chart.id and chart.spec["look"] == "dark"
    assert other.session.features().done.all()          # it came with the project
    assert other.charts.canvas.marks()


def test_a_folder_in_a_note_is_pointed_out(lab, tmp_path):
    shot = lab.session.project.in_source("shots", lab.session.source_id)[0]
    lab.session.history.change(shot.id, note="see /Users/somebody/films")
    export(lab, tmp_path, PACKAGE)
    assert "/Users/somebody" in lab.notice.words.text()


def test_the_project_can_change_while_it_is_saved(lab, tmp_path):
    lab.export(PACKAGE)
    dialog = lab.dialog
    done = []
    dialog.saved = lambda title, paths: done.append(paths[0])
    dialog.save(str(tmp_path))
    shots = lab.session.project.in_source("shots", lab.session.source_id)
    lab.session.history.delete(*[shot.id for shot in shots])
    wait(lambda: done)
    dialog.reject()
    assert len(tables.read(os.path.join(done[0], "tables", "shots.csv")).rows) == 4


# -- import -----------------------------------------------------------------------------------


def written(lab, tmp_path, name, table):
    path = str(tmp_path / name)
    tables.write(table, path)
    return path


def test_corrected_shots_come_back(lab, tmp_path):
    session = lab.session
    path = written(lab, tmp_path, "shots.csv", tables.shots(session.project))
    shot = session.project.in_source("shots", session.source_id)[1]
    session.history.change(shot.id, label="Mine")
    lab.import_files([path])
    dialog = lab.dialog
    assert not dialog.take.isEnabled() and len(dialog.plan.conflicts) == 1
    dialog.differences.topLevelItem(0).setCheckState(0, Qt.Checked)
    assert dialog.take.isEnabled() and dialog.every.isChecked()
    dialog.take.click()
    assert session.project.find(shot.id).label == "" and lab.dialog is None
    assert "1 changed" in lab._words.text()
    session.undo()
    assert session.project.find(shot.id).label == "Mine"


def test_an_unknown_film_is_asked_for(lab, make, film_files, tmp_path):  # noqa: F811
    path = written(lab, tmp_path, "shots.csv", tables.shots(lab.session.project))
    text = open(path, encoding="utf-8-sig").read().replace("first", "The same film")
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)
    other = make()
    other.session.add_film(film_files[0])
    other.import_files([path])
    dialog = other.dialog
    assert len(dialog._films) == 1 and not dialog.take.isEnabled()
    box, = dialog._films.values()
    box.setCurrentIndex(1)
    box.activated.emit(1)
    assert dialog.plan.counts()["Shot"] == 4 and len(dialog._films) == 1
    dialog.take.click()
    assert len(other.session.project.shots) == 4


def test_all_tables_of_a_package_at_once(lab, tmp_path):
    session = lab.session
    coding.add_theme(session.history, "Hands", [coding.span_member(session.source_id, 5, 25)])
    folder, = export(lab, tmp_path, PACKAGE)
    paths = [os.path.join(place, name) for place, _, names in os.walk(folder)
             for name in names if name.endswith(".csv")]
    assert len(paths) == 8
    lab.import_files(paths)
    assert "already" in lab.dialog.words.text() and "matrix" in lab.dialog.words.text()
    assert "topics" in lab.dialog.words.text()
    assert not lab.dialog.take.isEnabled()
    lab.dialog.reject()


def test_a_shot_list_of_another_program(lab, tmp_path):
    path = tmp_path / "cinemetrics.csv"
    path.write_text("Name,Length\nOne,10\nTwo,20.5\nThree,17.5\n")
    lab.import_files([str(path)])
    dialog = lab.dialog
    assert dialog.is_list and dialog.length.currentData() == "Length"
    dialog.unit.setCurrentIndex(dialog.unit.findData("tenths"))
    dialog.unit.activated.emit(0)
    assert dialog.preview.rowCount() == 3 and dialog.preview.item(1, 2).text().startswith("2.0")
    assert not dialog.take.isEnabled()          # the film has shots; they must be given up
    dialog.differences.topLevelItem(0).setCheckState(0, Qt.Checked)
    dialog.take.click()
    shots = lab.session.project.in_source("shots", lab.session.source_id)
    assert [(shot.start, shot.end) for shot in shots] == [(0, 25), (25, 76), (76, 120)]


def test_an_edl(lab, tmp_path):
    lab.session.history.delete(*lab.session.project.shots)
    path = tmp_path / "cut.edl"
    path.write_text("TITLE: x\n"
                    "001  AX V C 00:00:00:00 00:00:02:00 01:00:00:00 01:00:02:00\n"
                    "002  AX V C 00:00:00:00 00:00:02:20 01:00:02:00 01:00:04:20\n")
    lab.import_files([str(path)])
    assert lab.dialog.plan.counts()["Shot"] == 2
    lab.dialog.take.click()
    assert len(lab.session.project.shots) == 2


def test_nonsense_in_a_field_is_explained_and_can_be_corrected(lab, tmp_path):
    path = tmp_path / "list.csv"
    path.write_text("start,end\n0,2\n2,4\n")
    lab.import_files([str(path)])
    dialog = lab.dialog
    dialog.first.setText("nonsense")
    dialog.first.editingFinished.emit()
    assert dialog.plan is None and not dialog.take.isEnabled() and dialog.words.text()
    dialog.first.setText("")
    dialog.first.editingFinished.emit()
    assert dialog.plan is not None
    dialog.reject()


@pytest.mark.parametrize("name, content", [
    ("a.json", json.dumps({"rows": []})), ("b.csv", ""), ("c.edl", "nothing here")])
def test_files_that_cannot_be_read(lab, tmp_path, monkeypatch, name, content):
    told = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *words: told.append(words[-1]))
    path = tmp_path / name
    path.write_text(content)
    lab.import_files([str(path)])
    if lab.dialog is not None:                          # told in the dialog
        assert lab.dialog.words.text() and not lab.dialog.take.isEnabled()
        lab.dialog.reject()
    else:
        assert told


def test_shots_that_arrive_while_the_dialog_is_open(lab, tmp_path):
    session = lab.session
    path = written(lab, tmp_path, "shots.csv", tables.shots(session.project))
    session.history.delete(*session.project.shots)
    lab.import_files([path])
    assert lab.dialog.take.isEnabled()
    session.history.add(Shot(source=session.source_id, start=0, end=120))
    assert not lab.dialog.take.isEnabled() and lab.dialog.plan.conflicts
    lab.dialog.reject()


def test_a_dropped_table_is_imported(lab, tmp_path):
    path = written(lab, tmp_path, "shots.csv", tables.shots(lab.session.project))
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(path)])
    lab.dropEvent(QDropEvent(QPointF(5, 5), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier))
    run_interface(0.1)
    assert lab.dialog is not None and len(lab.session.project.sources) == 1
    lab.dialog.reject()


# -- what the numbers mean ----------------------------------------------------------------------


def test_every_kind_of_chart_opens_its_page(lab):
    from lab import charts
    for kind in charts.KINDS:
        lab.charts.method_wanted.emit(kind)
        assert methods.page(kind).title in lab._methods.words.toPlainText()
    lab._methods.search.setText("optical farneb")
    shown = [entry.text(0) for section, entries in lab._methods._entries()
             for entry in entries if not entry.isHidden()]
    assert len(shown) <= 2
    lab._methods.show_page("asl")
    assert not lab._methods.search.text()
    lab._methods.close()
