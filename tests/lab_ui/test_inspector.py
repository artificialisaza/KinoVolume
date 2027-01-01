import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QLineEdit, QPushButton, QSpinBox

from lab import coding, stats
from tests.lab_ui.conftest import settle, with_shots
from ui.lab.inspector import Inspector, _Note


@pytest.fixture
def panel(session):
    widget = Inspector(session)
    widget.resize(300, 800)
    widget.show()
    yield widget
    widget.close()


def field(panel, name, kind=QSpinBox):
    return next(widget for widget in panel.widget().findChildren(kind)
                if widget.accessibleName() == name)


def words(panel):
    return "\n".join(getattr(label, "plain", label.text)()
                     for label in panel.widget().findChildren(QLabel))


def button(panel, text):
    return next(widget for widget in panel.widget().findChildren(QPushButton)
                if widget.text() == text)


def type_in(line, text):
    line.setText(text)
    line.setModified(True)
    line.editingFinished.emit()


def test_the_film_and_its_rhythm(session, panel):
    assert "160 × 90 px" in words(panel) and "none yet" in words(panel)
    with_shots(session)
    assert "ASL (mean): 1.200 s" in words(panel)
    type_in(field(panel, "Director", QLineEdit), "Dziga Vertov")
    type_in(field(panel, "Year", QLineEdit), "1929")
    assert (session.source.director, session.source.year) == ("Dziga Vertov", 1929)
    type_in(field(panel, "Year", QLineEdit), "long ago")
    assert session.source.year == 1929 and "number" in session.notes[-1]


def test_numbers_can_be_typed(session, panel):
    item = session.measure("region", {"frame": 3, "x": 10, "y": 10, "width": 20, "height": 20})
    field(panel, "Left, top, first").setValue(50)
    assert session.project.measurements[item.id].geometry["x"] == 50
    field(panel, "Size, first").setValue(150)          # pushes the left edge
    shape = session.project.measurements[item.id].geometry
    assert (shape["x"], shape["width"]) == (10, 150)
    assert field(panel, "Left, top, first").value() == 10
    session.undo()
    assert field(panel, "Left, top, first").value() == 50


def test_a_slope_without_time_is_refused(session, panel):
    session.measure("motion_slope", {"axis": "x", "at": 40, "points": [[10, 10], [20, 60]]})
    field(panel, "To (frame, x), first").setValue(10)
    assert field(panel, "To (frame, x), first").value() == 20 and "moments" in session.notes[-1]


def test_a_span_is_moved_by_typing(session, panel):
    shots = with_shots(session)
    session.select(shots[1].id)
    field(panel, "Start, frame").setValue(25)
    assert [(shot.start, shot.end) for shot in session.project.in_source(
        "shots", session.source_id)][:2] == [(0, 25), (25, 60)]
    assert "Shot 2" in words(panel) and "35 frames" in words(panel)


def test_note_tags_and_word(session, panel):
    track = coding.add_track(session.history, "Scale")
    word = coding.add_category(session.history, track.id, "Close")
    made, = coding.code_spans(session.history, track.id, [(session.source_id, 0, 10)])
    session.select(made.id)
    box = panel.widget().findChild(QComboBox)
    box.setCurrentIndex(1)
    box.activated.emit(1)
    note = panel.widget().findChild(_Note)
    note.setPlainText("Look at her hands")
    note.document().setModified(True)
    note.left.emit()
    type_in(field(panel, "Tags", QLineEdit), "hands; ; light")
    item = session.project.annotations[made.id]
    assert (item.category, item.note, item.tags) == (word.id, "Look at her hands",
                                                     ("hands", "light"))


def test_text_that_is_being_typed_survives_a_change_elsewhere(session, panel):
    item = session.measure("point", {"frame": 3, "x": 1, "y": 1})
    line = field(panel, "Label", QLineEdit)
    line.setText("half a wo")
    line.setModified(True)
    session.reshape(item.id, {"frame": 4, "x": 1, "y": 1})
    assert field(panel, "Label", QLineEdit).text() == "half a wo"


def test_several_items_use_the_numbers_of_lab(session, panel):
    shots = with_shots(session)
    session.select(shots[0].id, shots[1].id)
    asl = stats.describe(stats.lengths(session.project, shots[:2])).asl
    assert "2 items chosen" in words(panel) and f"ASL (mean length): {asl:.3f} s" in words(panel)
    button(panel, "Join").click()
    assert len(session.project.shots) == 3


def test_themes_are_ticked(session, panel):
    shots = with_shots(session)
    group = coding.add_theme(session.history, "Eyes", [coding.member_for(shots[0])])
    session.select(shots[0].id, shots[1].id)
    box = panel.widget().findChild(QCheckBox)
    assert box.checkState() == Qt.PartiallyChecked
    box.click()
    assert len(session.project.groups[group.id].members) == 2
    assert panel.widget().findChild(QCheckBox).checkState() == Qt.Checked


def test_a_region_says_what_it_waits_for(session, panel):
    item = session.measure("region_time", {"start": 0, "end": 40, "x": 10, "y": 10, "width": 30,
                                      "height": 30})
    assert "Measuring every frame" in words(panel)
    settle(session)
    from tests.conftest import wait
    wait(lambda: session.project.measurements[item.id].value is not None)
    assert "Measuring" not in words(panel) and "Brightness" in words(panel)
