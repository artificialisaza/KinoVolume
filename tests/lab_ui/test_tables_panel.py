import time

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication, QComboBox

from lab import coding, tables
from lab.model import Annotation, Shot
from tests.conftest import wait
from tests.lab_ui.conftest import with_shots
from ui.lab.tables_panel import TablesPanel


@pytest.fixture
def panel(session):
    widget = TablesPanel(session)
    widget.resize(900, 260)
    widget.show()
    yield widget
    widget.close()


def cells(table, name):
    column = table.model.columns.index(name)
    return [table.model.index(row, column).data() for row in range(table.model.rowCount())]


def fresh(table):
    wait(lambda: not table._timer.isActive() and not table._old)


def test_the_tables_are_those_of_lab(session, panel):
    with_shots(session)
    panel.setCurrentIndex(1)
    table = panel.current()
    fresh(table)
    assert table.model.total == len(tables.shots(session.project).rows) == 4
    assert cells(table, "duration_s") == ["1.200"] * 4
    assert table.model.headerData(table.model.columns.index("duration_s"),
                                  Qt.Horizontal) == "Duration (s)"


def test_choosing_a_row_moves_the_cursor_and_back(session, panel):
    shots = with_shots(session)
    panel.setCurrentIndex(1)
    table = panel.current()
    fresh(table)
    table.view.selectRow(2)
    assert session.selection == (shots[2].id,) and session.cursor.frame == 60
    session.select(shots[0].id, shots[1].id)
    assert [index.row() for index in table.view.selectionModel().selectedRows()] == [0, 1]
    table.view.selectionModel().select(
        table.model.index(3, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
    assert set(session.selection) == {shots[0].id, shots[1].id, shots[3].id}


def test_the_table_speaks_like_the_rest_of_the_lab(session, panel):
    session.measure("time_span", {"start": 0, "end": 50})
    track = coding.add_track(session.history, "T")
    word = coding.add_category(session.history, track.id, "Car")
    session.history.add(Annotation(source=session.source_id, track=track.id, category=word.id,
                                   start=0, end=30), text="A word")
    table = panel.current()
    fresh(table)
    assert set(cells(table, "type")) == {"section", "time span"}
    assert table.model.headerData(table.model.columns.index("category"), Qt.Horizontal) == "Word"
    table.search.setText("section")
    assert table.model.rowCount() == 1                  # one finds what one reads
    table.view.selectRow(0)
    table.copy()
    text = QApplication.clipboard().text()
    assert "category" in text and "annotation" in text  # programs find what is in the files


def test_a_word_with_its_colour_fits_in_its_column(session, panel):
    track = coding.add_track(session.history, "T")
    word = coding.add_category(session.history, track.id, "Machine")
    session.history.add(Annotation(source=session.source_id, track=track.id, category=word.id,
                                   start=0, end=30), text="A word")
    table = panel.current()
    fresh(table)
    column = table.model.columns.index("category")
    assert table.view.columnWidth(column) >= table.view.sizeHintForColumn(column)


def test_sorting_puts_unknown_last_both_ways(session, panel):
    session.measure("time_span", {"start": 0, "end": 50})
    session.measure("time_span", {"start": 10, "end": 20})
    track = coding.add_track(session.history, "T", "text")
    coding.code_spans(session.history, track.id, [(session.source_id, 30, 40)], label="A text")
    table = panel.current()
    fresh(table)
    column = table.model.columns.index("value")
    header = table.view.horizontalHeader()
    header.setSortIndicator(column, Qt.AscendingOrder)
    assert cells(table, "value") == ["0.4000", "2.000", ""]
    header.setSortIndicator(column, Qt.DescendingOrder)
    assert cells(table, "value") == ["2.000", "0.4000", ""]


def test_filtering(session, panel):
    shots = with_shots(session)
    session.history.change(shots[1].id, label="Hands", note="light from the left")
    panel.setCurrentIndex(1)
    table = panel.current()
    fresh(table)
    table.search.setText("LEFT hands")
    assert cells(table, "label") == ["Hands"] and table.count.text() == "1 of 4"
    table.view.selectRow(0)
    assert session.selection == (shots[1].id,)


def test_cells_are_edited_in_place(session, panel):
    track = coding.add_track(session.history, "Scale")
    words = [coding.add_category(session.history, track.id, name) for name in ("Close", "Wide")]
    made, = coding.code_spans(session.history, track.id, [(session.source_id, 0, 30)], words[0].id)
    table = panel.current()
    fresh(table)

    def cell(name):
        return table.model.index(0, table.model.columns.index(name))
    assert table.model.setData(cell("label"), "Hands ")
    assert table.model.setData(cell("tags"), "a; b")
    assert not table.model.setData(cell("start_s"), "3")
    table.view.setCurrentIndex(cell("category"))
    table.view.edit(cell("category"))
    box = table.view.findChild(QComboBox)
    assert [box.itemText(index) for index in range(box.count())] == ["—", "Close", "Wide"]
    box.setCurrentIndex(2)
    box.activated.emit(2)
    item = session.project.annotations[made.id]
    assert (item.label, item.tags, item.category) == ("Hands", ("a", "b"), words[1].id)
    fresh(table)
    assert cells(table, "category") == ["Wide"]
    session.undo()
    fresh(table)
    assert cells(table, "category") == ["Close"]


def test_one_row_for_an_item_or_all_its_values(session, panel):
    session.measure("line", {"frame": 3, "points": [[10, 10], [20, 30]]})
    table = panel.current()
    fresh(table)
    assert table.model.total == 1
    panel.every_value.setChecked(True)
    assert table.model.total == len(tables.observations(session.project).rows) > 1


def test_columns_are_chosen_and_kept(session, panel):
    session.measure("point", {"frame": 3, "x": 10, "y": 10})
    table = panel.current()
    fresh(table)
    assert "x" not in table.shown_columns()
    table.show_column("x", True)
    table.show_column("note", False)
    assert "x" in table.shown_columns() and "note" not in table.shown_columns()
    state = panel.state()
    table.reset_columns()
    panel.restore(state)
    assert "x" in table.shown_columns() and "note" not in table.shown_columns()


def test_copying_gives_what_a_spreadsheet_takes(session, panel):
    with_shots(session)
    panel.setCurrentIndex(1)
    table = panel.current()
    fresh(table)
    table.view.selectRow(1)
    table.copy()
    lines = QApplication.clipboard().text().split("\r\n")
    assert len(lines) == 3 and lines[0].split("\t")[0] == "film_title"


def test_the_matrix_has_a_row_for_each_unit(session, panel):
    with_shots(session)
    track = coding.add_track(session.history, "Scale")
    word = coding.add_category(session.history, track.id, "Close")
    coding.code_spans(session.history, track.id, [(session.source_id, 0, 15),
                                                  (session.source_id, 60, 90)], word.id)
    panel.setCurrentIndex(3)
    table = panel.current()
    fresh(table)
    assert table.model.total == 4 and cells(table, "Scale=Close")[0] == "0.5000"
    panel.unit.setCurrentIndex(panel.unit.findData(track.id))
    panel.unit.activated.emit(1)
    panel.yes_no.setChecked(True)
    assert cells(table, "Scale=Close") == ["yes", "yes"]


def test_10000_rows_scroll_smoothly(session, panel):
    track = coding.add_track(session.history, "T")
    source = session.project.sources[session.source_id]
    big = session.history.change(source.id, frame_count=60_000)
    session.history.add(*[Annotation(source=big.id, track=track.id, start=index * 6,
                                     end=index * 6 + 6, label=f"Number {index}")
                          for index in range(10_000)], text="Many")
    table = panel.current()
    fresh(table)
    assert table.model.total == 10_000
    bar, times = table.view.verticalScrollBar(), []
    for step in range(20):
        bar.setValue(bar.maximum() * step // 20)
        began = time.perf_counter()
        table.view.grab()
        times.append(time.perf_counter() - began)
    assert sorted(times)[10] < 0.033
    began = time.perf_counter()
    table.search.setText("number 9999")
    assert time.perf_counter() - began < 0.5 and table.model.rowCount() == 1


def test_shots_of_a_film_that_is_gone_are_gone(session, panel):
    session.history.add(Shot(source=session.source_id, start=0, end=20))
    panel.setCurrentIndex(1)
    session.history.delete(session.source_id)
    fresh(panel.current())
    assert panel.current().model.total == 0


def test_the_matrix_is_scaled_and_coloured(session, panel):
    source = session.source_id
    session.history.add(*[Shot(source=source, start=a, end=b)
                          for a, b in ((0, 10), (10, 40), (40, 90))], text="Shots")
    panel.setCurrentIndex(3)
    table = panel.current()
    table.show_column("start_s", False)
    panel.scale.setCurrentIndex(panel.scale.findData("0-1"))
    panel.scale.activated.emit(1)
    fresh(table)
    assert cells(table, "duration_s") == ["0.000", "0.5000", "1.000"]
    assert "start_s" not in table.shown_columns()           # stays hidden
    place = table.model.columns.index("duration_s")
    assert table.model.headerData(place, Qt.Horizontal) == "Duration (s) (0-1)"
    table.copy()
    assert "duration_s (0-1)" in QApplication.clipboard().text().splitlines()[0]
    ground = [table.model.index(row, place).data(Qt.BackgroundRole) for row in range(3)]
    assert ground == [None] * 3
    panel.heat.setChecked(True)
    ground = [table.model.index(row, place).data(Qt.BackgroundRole).red() for row in range(3)]
    assert ground[0] < ground[1] < ground[2]
    number = table.model.columns.index("number")
    assert table.model.index(0, number).data(Qt.BackgroundRole) is None
    state = panel.state()
    panel.restore({})
    assert panel.scale.currentData() == "none" and not panel.heat.isChecked()
    panel.restore(state)
    fresh(table)
    assert panel.scale.currentData() == "0-1" and cells(table, "duration_s")[1] == "0.5000"
