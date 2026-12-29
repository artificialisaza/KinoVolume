"""The look of charts, the choice of films and words, and charts made from the page Films."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton

import ui.lab.chart_style
from lab import charts, coding
from tests.conftest import wait
from tests.lab.conftest import write_film
from tests.lab_ui.conftest import scenes
from tests.lab_ui.test_charts_panel import fresh, panel            # noqa: F401 (a fixture)
from tests.lab_ui.test_films_page import films, view               # noqa: F401 (fixtures)
from tests.lab_ui.test_workspace import make                       # noqa: F401 (a fixture)
from ui.lab.charts_panel import ChartsPanel, image_of
from ui.lab.chart_style import TickButton
from utils.settings import load_setting


@pytest.fixture
def bars(films, panel):                                            # noqa: F811
    panel.show_kind("amounts", of=films.track.id)
    fresh(panel)
    return panel


def entries(button):
    button.menu().aboutToShow.emit()
    return {action.text(): action for action in button.menu().actions() if action.text()}


def color_button(panel, name):                                     # noqa: F811
    return next(button for button in panel.style_fields.findChildren(QToolButton)
                if button.accessibleName() == f"Colour of {name}")


def answer(monkeypatch, color):
    asked = []
    monkeypatch.setattr(ui.lab.chart_style, "ask_for_color",
                        lambda parent, before: asked.append(before) or color)
    return asked


def test_ticking_keeps_the_order_and_never_ends_with_nothing(qapp):
    button, said = TickButton("Films", "All films", "films"), []
    button.ticked.connect(said.append)
    button.offer([("One", "a"), ("Two & a half", "b"), ("Three", "c")], ["c", "a", "gone"])
    assert button.text() == "2 of 3 films" and button.toolTip() == "One, Three"
    entries(button)["Two && a half"].trigger()
    assert said.pop() == ["a", "b", "c"] and button.text() == "All films"
    for title in ("One", "Three"):
        entries(button)[title].trigger()
    assert said.pop() == ["b"] and button.text() == "Two & a half"
    said.clear()
    last = entries(button)["Two && a half"]
    last.trigger()
    assert not said and last.isChecked()
    entries(button)["All films"].trigger()
    assert said == [["a", "b", "c"]]


def test_a_word_is_ticked_off(films, bars):                        # noqa: F811
    assert bars.words.text() == "All of them" and bars.words.isVisible()
    entries(bars.words)["Wide"].trigger()
    fresh(bars)
    assert "Wide" not in bars.canvas.accessibleDescription()
    assert "Close" in bars.canvas.accessibleDescription()
    assert bars.words.text() == "Close"
    entries(bars.words)["All of them"].trigger()
    assert bars.spec["without"] == []


def test_several_films(films, bars, tmp_path):                     # noqa: F811
    third = films.add_film(write_film(tmp_path / "third.mp4", scenes(40, 10)))
    fresh(bars)
    assert not bars.some.isVisible()
    bars.film.setCurrentIndex(bars.film.findData("some"))
    bars.film.activated.emit(bars.film.currentIndex())
    assert bars.some.isVisible() and bars.some.text() == "All films"
    entries(bars.some)["second.mp4"].trigger()
    assert bars.spec["sources"] == [films.first, third]
    assert bars.some.text() == "2 of 3 films" and bars.film.currentData() == "some"
    entries(bars.some)["first.mp4"].trigger()           # one is left: said as one film
    assert bars.spec["sources"] == [third] and bars.film.currentData() == third
    assert not bars.some.isVisible()


def test_a_colour_of_its_own_and_back(films, bars, monkeypatch):    # noqa: F811
    bars.more.click()
    bars.set_options(bars="stacked")                    # so that words have the colours
    fresh(bars)
    asked = answer(monkeypatch, "#123456")
    color_button(bars, "Close").click()
    assert asked == [films.near.color] and bars.spec["colors"] == {"Close": "#123456"}
    fresh(bars)
    assert bars.canvas.figure.colors["Close"] == "#123456"
    assert films.project.categories[films.near.id].color == films.near.color
    color_button(bars, "Close").customContextMenuRequested.emit(QPoint())
    assert bars.spec["colors"] == {}
    fresh(bars)
    assert bars.canvas.figure.colors["Close"] == films.near.color
    answer(monkeypatch, None)                           # the dialog was closed
    color_button(bars, "Wide").click()
    assert bars.spec["colors"] == {}


def test_the_ground(bars, monkeypatch):
    bars.more.click()
    box = bars.style_fields.ground
    box.setCurrentIndex(1)
    box.activated.emit(1)
    assert bars.spec["ground"] == charts.CLEAR
    assert image_of(bars.draw(bars.spec), 50).pixelColor(48, 1).alpha() == 0
    bars.canvas.grab()
    answer(monkeypatch, None)
    box.setCurrentIndex(2)
    box.activated.emit(2)
    assert box.currentIndex() == 1 and bars.spec["ground"] == charts.CLEAR
    asked = answer(monkeypatch, "#ffeedd")
    box.setCurrentIndex(2)
    box.activated.emit(2)
    assert bars.spec["ground"] == "#ffeedd" and "#ffeedd" in box.currentText()
    assert image_of(bars.draw(bars.spec), 50).pixelColor(48, 1) == QColor("#ffeedd")
    box.activated.emit(2)
    assert asked[-1] == "#ffeedd"                       # begins with the one it has


def test_every_field_of_the_style_is_used(bars):
    bars.more.click()
    fields = bars.style_fields
    assert fields.font_box.count() > 2
    assert not fields.across.isVisible()
    bars.set_options(size="own")
    assert fields.across.isVisible()
    fields.across.setValue(20)
    fields.up.setValue(10)
    fields.letters.setValue(150)
    fields.lines.setValue(200)
    for field, text in ((fields.x_title, " Sekunden "), (fields.y_title, "Wörter"),
                        (fields.low, "0"), (fields.high, "12,5")):
        field.setText(text)
        field.editingFinished.emit()
    fields.ticks["headed"].click()
    fields.note.setPlainText("My own words")
    spec = bars.spec
    assert spec["cm"] == [20, 10] and spec["letters"] == 1.5 and spec["lines"] == 2
    assert spec["x_title"] == "Sekunden" and spec["limits"] == [0, 12.5]
    assert spec["headed"] is False and spec["note"] == "My own words"
    fresh(bars)
    assert "My own words" in bars.canvas.accessibleDescription()
    assert "Sekunden" in bars.canvas.accessibleDescription()
    fields.high.setText("nonsense")
    fields.high.editingFinished.emit()
    assert bars.spec["limits"] == [0, None]


def test_typing_a_note_is_one_step_and_keeps_the_place(films, bars):  # noqa: F811
    bars.keep()
    bars.more.click()
    note = bars.style_fields.note
    QTest.keyClicks(note, "abc")
    QTest.keyClick(note, Qt.Key_Left)
    QTest.keyClicks(note, "x")
    assert note.toPlainText() == "abxc"
    assert films.project.charts[bars.chart_id].spec["note"] == "abxc"
    films.history.undo()
    assert films.project.charts[bars.chart_id].spec["note"] == ""


def test_the_usual_style(films, bars):                             # noqa: F811
    bars.set_options(palette="warm", letters=1.3, title="Only here", colors={"Close": "#111111"})
    bars.keep_style()
    assert load_setting("lab_chart_style")["palette"] == "warm"
    bars.show_kind("values")
    assert bars.spec["palette"] == "warm" and bars.spec["letters"] == 1.3
    assert bars.spec["title"] == "" and bars.spec["colors"] == {}
    other = ChartsPanel(films)
    assert other.spec["palette"] == "warm"
    bars.plain_style()
    assert bars.spec["palette"] == "" and bars.spec["letters"] == 1
    bars.show_kind("amounts")
    assert bars.spec["palette"] == ""
    other.close()


def test_one_style_for_all_kept_charts_is_one_step(films, bars):    # noqa: F811
    bars.keep()
    bars.show_kind("connected", title="Two films")
    bars.keep()
    bars.show_kind("values")
    bars.set_options(palette="cold", font="Georgia")
    before = {chart.id: chart.spec for chart in films.project.charts.values()}
    bars.style_all()
    assert "2 charts" in films.notes[-1]
    for chart in films.project.charts.values():
        assert chart.spec["palette"] == "cold" and chart.spec["font"] == "Georgia"
        assert chart.spec["title"] == before[chart.id]["title"]
        assert chart.spec["kind"] == before[chart.id]["kind"]
    films.history.undo()
    assert {chart.id: chart.spec for chart in films.project.charts.values()} == before


def test_the_picture_can_be_pasted(bars):
    QApplication.clipboard().clear()
    bars.copy()
    image = QApplication.clipboard().image()
    assert image.width() > 1000
    figure = bars.draw(bars.spec)
    assert image.width() / image.height() == pytest.approx(
        figure.get_figwidth() / figure.get_figheight(), rel=0.01)


def test_the_state_comes_back(films, bars):                        # noqa: F811
    bars.more.click()
    bars.set_options(palette="soft", without=["x"], ground=charts.CLEAR)
    state = bars.state()
    other = ChartsPanel(films)
    other.restore(state)
    assert other.spec == bars.spec and other.more.isChecked()
    other.restore({"spec": {"kind": "from the future"}, "more": "nonsense"})
    assert other.spec["kind"] == "shot_lengths" and not other.more.isChecked()
    other.close()


@pytest.mark.parametrize("kind", ("amounts", "connected", "values"))
def test_a_chart_of_what_is_seen_on_films(films, view, kind):       # noqa: F811
    said = []
    view.chart_wanted.connect(lambda *found: said.append(found))
    view.make_chart(kind)
    assert said[-1][0] == kind and said[-1][1]["without"] == []
    wide = next(topic.id for topic in view.canvas.topics if topic.name == "Wide")
    view.canvas.look_at(wide)
    view.scale.setCurrentIndex(view.scale.findData(True))
    view.scale.activated.emit(view.scale.currentIndex())
    view.make_chart(kind)
    values = said[-1][1]
    spec = charts.complete(charts.new_spec(kind, **values))
    assert {name: spec[name] for name in values} == values      # nothing had to be repaired
    assert set(values["without"]) == {topic.id for topic in view.canvas.topics} - {wide}
    if kind == "connected":
        assert values["scale"] == "percent" and values["near"] is False
        view.canvas.show_topic()
        view.make_chart(kind)
        assert said[-1][1]["near"] is True


def test_from_films_to_charts_in_the_window(make, film_files):      # noqa: F811
    lab = make()
    first = lab.session.add_film(film_files[0])
    second = lab.session.add_film(film_files[1])
    coding.add_theme(lab.session.history, "Hands", [
        coding.span_member(first, 5, 25), coding.span_member(second, 3, 13)])
    lab.show_page(1)
    lab.strips.make_chart("connected")
    assert lab.pages.currentIndex() == 3 and lab.charts.spec["kind"] == "connected"
    wait(lambda: lab.charts.canvas.figure is not None and not lab.charts._old)
    assert "Hands" in lab.charts.canvas.accessibleDescription()
