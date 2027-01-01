import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFormLayout

from lab import charts, coding
from lab.model import Shot
from tests.conftest import wait
from tests.lab_ui.conftest import with_shots
from ui.lab.charts_panel import ChartsPanel


@pytest.fixture
def panel(session):
    widget = ChartsPanel(session)
    widget.resize(1000, 620)
    widget.show()
    yield widget
    widget.close()


def fresh(panel):
    wait(lambda: not panel._old and not panel._timer.isActive())


def cut_at(session, *cuts):
    session.history.add(*[Shot(source=session.source_id, start=a, end=b)
                          for a, b in zip(cuts, cuts[1:])], text="Shots")
    return session.project.in_source("shots", session.source_id)


def point_of(panel, item_id):
    canvas = panel.canvas
    index = next(i for i, mark in enumerate(canvas.marks()) if item_id in mark.items)
    return canvas.box_of(index).center().toPoint()


def test_clicking_the_bar_of_shot_5_chooses_shot_5(session, panel):
    shots = cut_at(session, 0, 10, 30, 35, 60, 62, 120)     # shot 5 has two frames
    fresh(panel)
    QTest.mouseClick(panel.canvas, Qt.LeftButton, pos=point_of(panel, shots[4].id))
    assert session.selection == (shots[4].id,)
    assert session.cursor.frame == 60
    QTest.mouseClick(panel.canvas, Qt.LeftButton, Qt.ShiftModifier,
                     point_of(panel, shots[1].id))
    assert set(session.selection) == {shots[4].id, shots[1].id}
    QTest.mouseClick(panel.canvas, Qt.LeftButton, Qt.ShiftModifier,
                     point_of(panel, shots[1].id))
    assert session.selection == (shots[4].id,)
    QTest.mouseClick(panel.canvas, Qt.LeftButton, pos=QPoint(3, 3))
    assert session.selection == ()


def test_choosing_elsewhere_marks_the_chart(session, panel):
    shots = with_shots(session)
    fresh(panel)
    before = panel.canvas.grab().toImage()
    session.select(shots[2].id)
    assert [panel.canvas.marks()[index].items for index in panel.canvas.chosen()] == [
        (shots[2].id,)]
    box = panel.canvas.box_of(panel.canvas.chosen()[0])
    after = panel.canvas.grab().toImage()
    ratio = after.devicePixelRatio()
    edge = (box.topLeft() * ratio).toPoint()
    assert after.pixelColor(edge) != before.pixelColor(edge)
    middle = (box.center() * ratio).toPoint()       # its colour can be what it is about
    assert after.pixelColor(middle) == before.pixelColor(middle)


def test_opening_by_double_click_and_by_keys(session, panel):
    shots = with_shots(session)
    fresh(panel)
    opened = []
    panel.opened.connect(opened.append)
    QTest.mouseDClick(panel.canvas, Qt.LeftButton, pos=point_of(panel, shots[1].id))
    assert opened[-1].item == shots[1].id and opened[-1].span == (session.source_id, 30, 60)
    QTest.mouseClick(panel.canvas, Qt.LeftButton, pos=point_of(panel, shots[1].id))
    QTest.keyClick(panel.canvas, Qt.Key_Right)
    assert session.selection == (shots[2].id,)
    QTest.keyClick(panel.canvas, Qt.Key_Return)
    assert opened[-1].item == shots[2].id


def test_a_mark_in_another_film_shows_that_film(session, panel, film_files):
    first = session.source_id
    with_shots(session)
    second = session.add_film(film_files[1])
    shots = with_shots(session)
    session.show_film(first)
    fresh(panel)
    QTest.mouseClick(panel.canvas, Qt.LeftButton, pos=point_of(panel, shots[1].id))
    assert session.source_id == second and session.cursor.frame == 30


def test_a_bar_of_many_shots_chooses_them_all(session, panel):
    shots = with_shots(session)
    panel.show_kind("lengths")
    fresh(panel)
    canvas = panel.canvas
    bar = next(mark for mark in canvas.marks() if mark.is_bar)
    canvas.choose(bar)
    assert set(session.selection) == {shot.id for shot in shots}
    assert "4 shots" in canvas.words_of(bar)


@pytest.mark.parametrize("kind", charts.KINDS)
def test_every_kind_has_its_fields_and_can_be_drawn(session, panel, kind):
    with_shots(session)
    coding.add_theme(session.history, "one", [coding.span_member(session.source_id, 5, 40)])
    panel.show_kind(kind)
    fresh(panel)
    assert list(panel._fields) == [option.name for option in charts.KINDS[kind].options]
    assert panel.question.text() == charts.KINDS[kind].question
    assert panel.canvas.accessibleDescription()
    for option in charts.KINDS[kind].options:               # each entry can be taken
        field = panel._fields[option.name]
        if option.choices is None:
            field.setChecked(not field.isChecked())
            assert panel.spec[option.name] == field.isChecked()
        else:
            field.setCurrentIndex(field.count() - 1)
            field.activated.emit(field.count() - 1)
            assert panel.spec[option.name] == field.currentData()
    panel.renew()


def test_a_kept_chart_is_changed_with_undo(session, panel):
    with_shots(session)
    panel.set_option("window", 5)
    panel.keep()
    chart, = session.project.charts.values()
    assert panel.chart_id == chart.id and panel.list.count() == 2
    panel.set_option("title", "Editing")
    panel.set_option("look", "grey")
    assert session.project.charts[chart.id].spec["look"] == "grey"
    assert panel.list.item(1).text() == "Editing"
    session.undo()
    session.undo()
    fresh(panel)
    assert panel.spec["look"] == "color" and panel.title.text() == ""
    assert panel.spec["window"] == 5
    session.undo()                                          # keeping it
    fresh(panel)
    assert panel.chart_id == "" and panel.spec["window"] == 5
    session.redo()
    panel.show_chart(chart.id)
    panel.delete()
    assert not session.project.charts and panel.spec["window"] == 5


@pytest.mark.parametrize("kind", charts.KINDS)
def test_no_two_rows_have_the_same_name(panel, kind):
    panel._on_kind(kind)
    names = [form.itemAt(row, QFormLayout.LabelRole).widget().text()
             for form in (panel.form, panel.about, panel._looks) for row in range(form.rowCount())
             if form.isRowVisible(row) and form.itemAt(row, QFormLayout.LabelRole)]
    named = [name for name in names if name]
    assert named and len(named) == len(set(named))


def test_the_stretch_belongs_to_one_film(session, panel, film_files):
    shots = with_shots(session)
    session.set_window(30, 90)
    panel._on_span("window")
    fresh(panel)
    assert panel.spec["span"] == [30, 90] and panel.spec["sources"] == [session.source_id]
    assert {mark.items for mark in panel.canvas.marks()} == {(shots[1].id,), (shots[2].id,)}
    panel._on_span("marks")                                 # nothing is marked
    assert "marked" in session.notes[-1] and panel.spec["span"] == [30, 90]
    other = session.add_film(film_files[1])
    panel._on_film(other)
    assert panel.spec["span"] is None and panel.spec["sources"] == [other]


def test_a_chart_of_a_later_version_is_left_alone(session, panel):
    spec = {"kind": "spiral", "version": 9, "turns": 3}
    chart = charts.new_chart(spec, "From tomorrow")
    session.history.add(chart, text="Chart")
    panel.show_chart(chart.id)
    fresh(panel)
    assert "another version" in panel.canvas.accessibleDescription().replace("\n", " ")
    assert not panel.kind.isEnabled()
    assert session.project.charts[chart.id].spec == spec
    panel.show_chart("")
    assert panel.is_known() and panel.kind.isEnabled()


def test_what_was_shown_comes_back(session, panel):
    panel.show_kind("rhythm")
    panel.set_option("parts", 10)
    state = panel.state()
    other = ChartsPanel(session)
    other.restore(state)
    assert other.spec == panel.spec and other.kind.currentData() == "rhythm"
    other.restore({"spec": {"kind": "nonsense"}, "chart": "gone"})
    assert other.spec["kind"] == "shot_lengths"
    other.close()


def test_the_side_shows_whole_fields(session, panel):
    from PySide6.QtWidgets import QScrollArea
    for kind in charts.KINDS:
        panel.show_kind(kind)
        side = panel.findChild(QScrollArea)
        assert side.widget().minimumSizeHint().width() <= side.viewport().width(), kind
